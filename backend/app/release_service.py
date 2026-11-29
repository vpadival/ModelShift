import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import ValidationError

from app.experiment_analysis import calculate_tradeoffs, read_experiment_results
from app.experiment_store import ExperimentStore
from app.inference_models import GenerationRequest, InferenceError, InferenceSettings
from app.providers import build_provider
from app.release_flagsmith import FlagsmithRelease
from app.release_models import AnalystRecommendation, ReleaseEvidence, ReleaseProposal
from app.release_store import ReleaseStore, wrong_status


def read_evidence(experiments: ExperimentStore, experiment_id: UUID) -> ReleaseEvidence:
    return calculate_tradeoffs(*read_experiment_results(experiments, experiment_id))


def _models_match(settings: InferenceSettings, evidence: ReleaseEvidence) -> bool:
    return all(
        active.provider == snapshot.provider and active.model_id == snapshot.model_id
        for active, snapshot in (
            (settings.baseline, evidence.baseline_model),
            (settings.candidate, evidence.candidate_model),
        )
    )


def _interpret(
    settings: InferenceSettings, evidence: ReleaseEvidence
) -> AnalystRecommendation:
    # Send calculated evidence only. Task text and outputs stay local.
    data = evidence.model_dump(
        mode="json", exclude={"experiment_id", "baseline_model", "candidate_model"}
    )
    prompt = (
        "Interpret the synthetic support benchmark below. Discuss sample sizes, "
        "success, latency, cost, errors and uncertainty. Report missing data. Treat "
        "the benchmark as limited evidence about the demo environment. "
        "Return one JSON object without Markdown, with exactly these keys: "
        "recommendation (retain_baseline, controlled_rollout, promote_candidate, or "
        "collect_more_data), rationale (1–1600 characters), and uncertainties "
        "(1–5 strings, each at most 400 characters). Only recommend promotion when all "
        f"promotion blockers are absent. Evidence: {json.dumps(data)}"
    )
    result = build_provider(settings).generate(
        GenerationRequest(prompt=prompt, temperature=None, max_output_tokens=2048),
        settings.baseline,
    )
    try:
        return AnalystRecommendation.model_validate_json(result.output)
    except ValidationError:
        raise InferenceError(
            502,
            "invalid_analyst_output",
            "The analyst did not return a valid recommendation.",
        ) from None


class ReleaseService:
    def __init__(self, experiments: ExperimentStore, store: ReleaseStore):
        self.experiments = experiments
        self.store = store

    def create_release_proposal(self, experiment_id: UUID) -> ReleaseProposal:
        evidence = read_evidence(self.experiments, experiment_id)
        settings = InferenceSettings.from_env()
        if settings.baseline.provider == "mock":
            raise InferenceError(
                409, "mock_analyst_disabled", "Use a real analyst provider."
            )
        target = FlagsmithRelease().read_flagsmith_state()
        blockers = list(evidence.promotion_blockers)
        if target.state.value != "baseline":
            blockers.append(
                "The Demo Release default must be baseline before promotion."
            )
        if not _models_match(settings, evidence):
            blockers.append(
                "The configured model IDs and provider must match the benchmark."
            )
        evidence = evidence.model_copy(update={"promotion_blockers": blockers})
        interpretation = _interpret(settings, evidence)
        recommendation = interpretation.recommendation
        desired = target.state
        if recommendation == "promote_candidate":
            if blockers:
                recommendation = "collect_more_data"
            else:
                desired = desired.model_copy(update={"value": "candidate"})
        diff = (
            "Demo Release / active_model · value: baseline → candidate · enabled: true"
            if desired != target.state
            else f"Demo Release / active_model · {target.state.value} · no change"
        )
        now = datetime.now(UTC)
        return self.store.create(
            ReleaseProposal(
                id=uuid4(),
                experiment_id=experiment_id,
                created_at=now,
                updated_at=now,
                evidence=evidence,
                analyst_model_id=settings.baseline.model_id,
                interpretation=interpretation,
                recommendation=recommendation,
                target=target,
                previous=target.state,
                desired=desired,
                diff=diff,
            )
        )

    @staticmethod
    def _validate_write(proposal: ReleaseProposal) -> None:
        if (
            proposal.recommendation != "promote_candidate"
            or proposal.interpretation.recommendation != "promote_candidate"
            or proposal.evidence.promotion_blockers
            or proposal.previous != proposal.target.state
            or proposal.previous.value != "baseline"
            or proposal.desired
            != proposal.previous.model_copy(update={"value": "candidate"})
        ):
            raise InferenceError(
                409,
                "proposal_not_actionable",
                "This proposal has no approved model change.",
            )

    def decide(self, proposal_id: UUID, *, approve: bool) -> ReleaseProposal:
        proposal = self.store.get(proposal_id)
        if proposal.status != "proposed":
            raise wrong_status()
        if approve:
            self._validate_write(proposal)
        return self.store.transition(
            proposal,
            "approved" if approve else "rejected",
            "approved" if approve else "rejected",
        )

    def change(self, proposal_id: UUID, *, rollback: bool) -> ReleaseProposal:
        proposal = self.store.get(proposal_id)
        if proposal.status != ("applied" if rollback else "approved"):
            raise wrong_status()
        self._validate_write(proposal)
        verb = "rollback" if rollback else "apply"
        working = self.store.transition(
            proposal,
            "rolling_back" if rollback else "applying",
            f"{verb}_started",
            acquire=True,
        )
        try:
            management = FlagsmithRelease()
            if not rollback and not _models_match(
                InferenceSettings.from_env(), proposal.evidence
            ):
                raise _stale()
            current = management.read_flagsmith_state(verify_unlocked=True)
            previous = (
                (proposal.applied_state or proposal.desired)
                if rollback
                else proposal.previous
            )
            desired = proposal.previous if rollback else proposal.desired
            revision = (
                proposal.applied_revision if rollback else proposal.target.revision
            )
            if (
                current.fingerprint != proposal.target.fingerprint
                or current.versioning != proposal.target.versioning
                or current.state != previous
                or current.revision != revision
            ):
                raise _stale()
            verified = management.write(current, desired.value)
        except InferenceError as exc:
            code = exc.detail.code
            stale = code in {
                "release_stale",
                "release_flag_invalid",
                "release_versioning_unsupported",
                "release_change_requests_enabled",
            }
            self.store.transition(
                working,
                "stale" if stale else "failed",
                f"{verb}_failed",
                error_code=code,
                release=code != "release_write_uncertain",
            )
            raise
        return self.store.transition(
            working,
            "rolled_back" if rollback else "applied",
            "rolled_back" if rollback else "applied",
            release=True,
            applied_target=verified if not rollback else None,
        )


def _stale() -> InferenceError:
    return InferenceError(
        409,
        "release_stale",
        "The configuration changed since review. Read the current state again.",
    )
