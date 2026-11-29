from collections import defaultdict
from math import comb, sqrt
from uuid import UUID

from app.experiment_models import BenchmarkAttempt, Experiment
from app.experiment_store import ExperimentStore
from app.inference_models import InferenceError, ModelConfig
from app.metrics_engine import summarize
from app.release_models import ReleaseEvidence


def read_experiment_results(
    store: ExperimentStore, experiment_id: UUID
) -> tuple[Experiment, list[BenchmarkAttempt]]:
    experiment = store.get(experiment_id)
    if (
        not experiment.snapshot
        or experiment.snapshot.is_mock
        or experiment.state != "completed"
    ):
        raise InferenceError(
            409,
            "experiment_ineligible",
            "Analysis requires a completed real experiment.",
        )
    attempts = store.results(experiment_id)
    if not attempts or any(row.status == "running" for row in attempts):
        raise InferenceError(
            409, "experiment_incomplete", "Verified attempts are required."
        )
    return experiment, attempts


def read_model_configurations(
    experiment: Experiment,
) -> tuple[ModelConfig, ModelConfig]:
    assert experiment.snapshot is not None
    return experiment.snapshot.baseline, experiment.snapshot.candidate


def _interval(successes: int, total: int) -> tuple[float, float] | None:
    if not total:
        return None
    z = 1.95996398454
    observed = successes / total
    scale = 1 + z**2 / total
    center = (observed + z**2 / (2 * total)) / scale
    radius = z * sqrt(observed * (1 - observed) / total + z**2 / (4 * total**2)) / scale
    return round(max(0, center - radius), 6), round(min(1, center + radius), 6)


def _paired(attempts: list[BenchmarkAttempt]) -> tuple[int, float | None]:
    tasks = defaultdict(list)
    for attempt in attempts:
        tasks[attempt.task_id].append(attempt)
    pairs = [
        rows
        for rows in tasks.values()
        if len(rows) == 2 and {row.model for row in rows} == {"baseline", "candidate"}
    ]
    wins = {model: 0 for model in ("baseline", "candidate")}
    for rows in pairs:
        successful = [row.model for row in rows if row.score.success]
        if len(successful) == 1:
            wins[successful[0]] += 1
    discordant = sum(wins.values())
    if not pairs or not discordant:
        return len(pairs), 1.0 if pairs else None
    probability = sum(comb(discordant, i) for i in range(min(wins.values()) + 1))
    return len(pairs), min(1.0, 2 * probability / 2**discordant)


def _delta(baseline: float | None, candidate: float | None) -> float | None:
    return (
        round(candidate - baseline, 8)
        if baseline is not None and candidate is not None
        else None
    )


def calculate_tradeoffs(
    experiment: Experiment, attempts: list[BenchmarkAttempt]
) -> ReleaseEvidence:
    baseline, candidate, unassigned = (
        summarize([row for row in attempts if row.model == model])
        for model in ("baseline", "candidate", None)
    )
    baseline_model, candidate_model = read_model_configurations(experiment)
    matched, p_value = (
        _paired(attempts) if experiment.config.mode == "paired" else (0, None)
    )
    success_delta = _delta(baseline.task_success_rate, candidate.task_success_rate)
    error_delta = _delta(baseline.error_rate, candidate.error_rate)
    blockers = []
    if experiment.config.mode != "paired" or matched < 20:
        blockers.append("Promotion requires at least 20 matched paired tasks.")
    if len(attempts) != experiment.progress.planned or unassigned.attempted:
        blockers.append("Every planned attempt must be finished and assigned.")
    if matched * 2 != len(attempts):
        blockers.append(
            "Promotion requires one result from each model on the same tasks."
        )
    if (
        success_delta is None
        or success_delta < 0.05
        or p_value is None
        or p_value > 0.05
    ):
        blockers.append(
            "Success must improve by at least 5 points with a paired p-value ≤ 0.05."
        )
    if error_delta is None or error_delta > 0.02:
        blockers.append("Candidate error rate cannot rise by more than 2 points.")
    for label, previous, proposed in (
        ("Mean latency", baseline.average_latency_ms, candidate.average_latency_ms),
        ("P95 latency", baseline.p95_latency_ms, candidate.p95_latency_ms),
        (
            "Cost per success",
            baseline.cost_per_success_usd,
            candidate.cost_per_success_usd,
        ),
    ):
        if previous is None or proposed is None or proposed * 4 > previous * 5:
            blockers.append(f"{label} must be known and within 25% of baseline.")
    if baseline_model.model_id == candidate_model.model_id:
        blockers.append("The benchmark must compare two different model IDs.")
    model_ids = {
        "baseline": baseline_model.model_id,
        "candidate": candidate_model.model_id,
    }
    if any(row.model and row.model_id != model_ids[row.model] for row in attempts):
        blockers.append("Recorded attempts must match the benchmark model snapshot.")
    left_cost, right_cost = (
        baseline.estimated_total_cost_usd,
        candidate.estimated_total_cost_usd,
    )
    left_cps, right_cps = baseline.cost_per_success_usd, candidate.cost_per_success_usd
    return ReleaseEvidence(
        experiment_id=experiment.id,
        mode=experiment.config.mode,
        planned=experiment.progress.planned,
        unassigned=unassigned.attempted,
        baseline_model=baseline_model,
        candidate_model=candidate_model,
        baseline=baseline,
        candidate=candidate,
        matched_tasks=matched,
        paired_p_value=p_value,
        success_difference_pp=round(success_delta * 100, 5)
        if success_delta is not None
        else None,
        error_rate_difference_pp=round(error_delta * 100, 5)
        if error_delta is not None
        else None,
        baseline_success_interval=_interval(baseline.successful, baseline.attempted),
        candidate_success_interval=_interval(candidate.successful, candidate.attempted),
        average_latency_difference_ms=_delta(
            baseline.average_latency_ms, candidate.average_latency_ms
        ),
        p95_latency_difference_ms=_delta(
            baseline.p95_latency_ms, candidate.p95_latency_ms
        ),
        total_cost_difference_usd=right_cost - left_cost
        if left_cost is not None and right_cost is not None
        else None,
        cost_per_success_difference_usd=right_cps - left_cps
        if left_cps is not None and right_cps is not None
        else None,
        limitations=[
            "Related synthetic single-turn tasks may overstate generalization.",
            "Wilson intervals and the exact paired test are descriptive. "
            "Similar tasks weaken independence.",
            "A/B task coverage can differ. Tail latency is noisy for small samples.",
            "Prices are estimates. Missing usage or rates make cost unknown.",
        ],
        promotion_blockers=blockers,
    )
