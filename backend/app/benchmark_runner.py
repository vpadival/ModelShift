import logging
from contextlib import nullcontext
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
from os import getenv
from threading import Event, Thread
from time import monotonic, perf_counter
from uuid import UUID

from pydantic import ValidationError

from app.evaluator import EVALUATOR_VERSION, Dataset, evaluate, load_dataset
from app.experiment_events import native_events, native_events_allowed, record_events
from app.experiment_models import (
    BenchmarkAttempt,
    BenchmarkTask,
    Experiment,
    ExperimentConfig,
    ExperimentSnapshot,
)
from app.experiment_store import ExperimentStore
from app.flagsmith_service import (
    FlagsmithService,
    FlagsmithSettings,
    FlagsmithUnavailable,
    ModelName,
)
from app.inference_models import GenerationRequest, InferenceError, InferenceSettings
from app.inference_service import estimated_cost
from app.providers import Provider, build_provider

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Slot:
    task: BenchmarkTask
    model: ModelName | None = None
    identifier: str | None = None


def plan(experiment: Experiment, tasks: list[BenchmarkTask]):
    if experiment.config.mode == "paired":
        for i, task in enumerate(tasks):
            first, second = (
                ("baseline", "candidate") if i % 2 == 0 else ("candidate", "baseline")
            )
            yield Slot(task, first)
            yield Slot(task, second)
    else:
        for repetition in range(experiment.config.ab_repetitions):
            for task in tasks:
                digest = sha256(
                    f"{experiment.id}:{task.id}:{repetition}".encode()
                ).hexdigest()
                yield Slot(task, identifier=f"modelshift-benchmark-{digest}")


def _flagsmith_target(settings: FlagsmithSettings, native: bool) -> str:
    events_url = getenv("FLAGSMITH_EVENTS_API_URL", "").strip() if native else ""
    return sha256(
        f"{settings.sdk_api_url}\n{settings.sdk_key}\n{events_url}".encode()
    ).hexdigest()


def snapshot(config: ExperimentConfig) -> ExperimentSnapshot:
    settings = InferenceSettings.from_env()
    dataset = load_dataset()
    is_mock = settings.baseline.provider == "mock"
    native = config.native_experiment_id is not None
    target = None
    if config.mode == "flagsmith_ab":
        flagsmith = FlagsmithSettings.from_env()
        if not flagsmith.sdk_key:
            raise InferenceError(
                503, "flagsmith_not_configured", "A/B requires a Flagsmith SDK key."
            )
        if native:
            if is_mock:
                raise InferenceError(
                    409, "native_events_mock", "Native events require a real provider."
                )
            native_events_allowed(flagsmith)
        target = _flagsmith_target(flagsmith, native)
    if config.max_estimated_usd is not None and (
        is_mock
        or any(
            model.input_usd_per_million is None or model.output_usd_per_million is None
            for model in (settings.baseline, settings.candidate)
        )
    ):
        raise InferenceError(
            422, "benchmark_pricing_missing", "The spending limit needs model pricing."
        )
    return ExperimentSnapshot(
        baseline=settings.baseline,
        candidate=settings.candidate,
        timeout_seconds=settings.timeout_seconds,
        is_mock=is_mock,
        policy_sha256=dataset.policy_sha256,
        dataset_sha256=dataset.dataset_sha256,
        evaluator_version=EVALUATOR_VERSION,
        task_ids=[task.id for task in dataset.tasks[: config.task_limit]],
        flagsmith_target_sha256=target,
    )


def _run_settings(config: ExperimentSnapshot) -> InferenceSettings:
    try:
        return InferenceSettings(
            baseline=config.baseline,
            candidate=config.candidate,
            timeout_seconds=config.timeout_seconds,
            app_env=getenv("MODELSHIFT_APP_ENV", "production").strip(),
            openai_api_key=getenv("OPENAI_API_KEY", "").strip(),
            groq_api_key=getenv("GROQ_API_KEY", "").strip(),
        )
    except ValidationError:
        raise InferenceError(
            503, "benchmark_provider_unavailable", "Provider settings are invalid."
        ) from None


class BenchmarkRunner:
    def __init__(self, store: ExperimentStore):
        self.store = store
        self.stopping = Event()

    def run(self, experiment: Experiment) -> None:
        try:
            reason = self._run(experiment)
        except InferenceError as error:
            reason = error.detail.code
        except Exception as error:
            logger.error("Benchmark worker failed (%s)", type(error).__name__)
            reason = "benchmark_worker_error"
        self.store.finish(experiment.id, "failed" if reason else "completed", reason)

    def _run(self, experiment: Experiment) -> str | None:
        config = experiment.config
        saved = experiment.snapshot
        if saved is None:
            return "benchmark_snapshot_missing"
        dataset = load_dataset()
        if (
            dataset.policy_sha256 != saved.policy_sha256
            or dataset.dataset_sha256 != saved.dataset_sha256
            or EVALUATOR_VERSION != saved.evaluator_version
        ):
            return "benchmark_dataset_changed"
        if self.stopping.is_set() or self.store.cancelled(experiment.id):
            return "worker_stopping"
        tasks = {task.id: task for task in dataset.tasks}
        selected = [tasks[task_id] for task_id in saved.task_ids]
        provider = build_provider(_run_settings(saved))
        native = config.native_experiment_id is not None
        flags_settings = FlagsmithSettings.from_env()
        flagsmith = None
        if config.mode == "flagsmith_ab":
            if (
                _flagsmith_target(flags_settings, native)
                != saved.flagsmith_target_sha256
            ):
                return "flagsmith_target_changed"
            flagsmith = FlagsmithService(flags_settings)
        budget = config.max_estimated_usd
        spent = Decimal(0)
        next_request_at = 0.0
        completed_attempt = False

        with native_events(flags_settings) if native else nullcontext() as events:
            for sequence, slot in enumerate(plan(experiment, selected), start=1):
                if sequence > config.max_requests or (
                    budget is not None and spent >= budget
                ):
                    return "benchmark_budget_exhausted"
                if not self._ready(experiment.id, next_request_at):
                    return "worker_stopping"
                attempt = self._execute(
                    experiment, dataset, provider, flagsmith, slot, sequence
                )
                completed_attempt = completed_attempt or attempt.status == "completed"
                if attempt.provider_called:
                    next_request_at = monotonic() + config.request_interval_seconds
                if events is not None:
                    record_events(events, attempt)
                    if attempt.exposure_queued:
                        self.store.save_attempt(experiment.id, attempt)
                if budget is not None and attempt.provider_called:
                    if attempt.estimated_cost_usd is None:
                        return "benchmark_cost_unknown"
                    spent += attempt.estimated_cost_usd
                    if spent > budget:
                        return "benchmark_budget_exhausted"
        return None if completed_attempt else "benchmark_no_completed_attempts"

    def _ready(self, experiment_id: UUID, deadline: float) -> bool:
        while not self.stopping.is_set() and not self.store.cancelled(experiment_id):
            remaining = deadline - monotonic()
            if remaining <= 0:
                return True
            self.stopping.wait(min(remaining, 0.25))
        return False

    def _execute(
        self,
        experiment: Experiment,
        dataset: Dataset,
        provider: Provider,
        flagsmith: FlagsmithService | None,
        slot: Slot,
        sequence: int,
    ) -> BenchmarkAttempt:
        started = perf_counter()
        attempt = BenchmarkAttempt(
            sequence=sequence,
            task_id=slot.task.id,
            category=slot.task.category,
            identifier=slot.identifier,
            model=slot.model,
        )
        self.store.save_attempt(experiment.id, attempt, new=True)
        models = {
            "baseline": experiment.snapshot.baseline,
            "candidate": experiment.snapshot.candidate,
        }
        usage = None
        try:
            if flagsmith is not None and slot.identifier is not None:
                assignment = flagsmith.evaluate(slot.identifier)
                if assignment.source != "multivariate":
                    raise InferenceError(
                        503,
                        "no_ab_assignment",
                        "A/B slot has no multivariate assignment.",
                    )
                attempt.variant_key = assignment.flags["ai_model_variant"].variant_key
                attempt.native_experiment_id = assignment.native_experiment_id
                expected = experiment.config.native_experiment_id
                if expected is not None and (
                    attempt.native_experiment_id != expected or not attempt.variant_key
                ):
                    raise InferenceError(
                        409,
                        "native_assignment_mismatch",
                        "Native enrollment did not match.",
                    )
                attempt.model = assignment.model
            model = models.get(attempt.model)
            if model is None:
                raise InferenceError(
                    503, "no_ab_assignment", "A/B slot has no valid model."
                )
            attempt.model_id = model.model_id
            attempt.provider_called = True
            self.store.save_attempt(experiment.id, attempt)
            request = GenerationRequest(
                prompt=dataset.prompt(slot.task),
                temperature=experiment.config.temperature,
                max_output_tokens=experiment.config.max_output_tokens,
            )
            output = provider.generate(request, model)
            usage = output.usage
            attempt.output = output.output
            attempt.score = evaluate(output.output, slot.task)
            attempt.status = "completed"
        except FlagsmithUnavailable as error:
            attempt.status = "failed"
            attempt.error_code = error.code
        except InferenceError as error:
            attempt.status = "failed"
            attempt.error_code = error.detail.code
            usage = error.usage
        if attempt.provider_called and model.provider != "mock":
            attempt.usage = usage
            attempt.estimated_cost_usd = estimated_cost(model, usage)
        attempt.latency_ms = round((perf_counter() - started) * 1000, 3)
        self.store.save_attempt(experiment.id, attempt)
        return attempt


class BenchmarkWorker:
    def __init__(self, store: ExperimentStore):
        self.runner = BenchmarkRunner(store)
        self.wake = Event()
        self.thread = Thread(
            target=self._loop, name="modelshift-benchmarks", daemon=True
        )

    def _loop(self) -> None:
        store = self.runner.store
        recovering = True
        while not self.runner.stopping.is_set():
            try:
                if store.path.is_file():
                    if recovering:
                        store.prepare()
                        store.recover()
                        recovering = False
                    experiment_id = store.claim()
                    if experiment_id is not None:
                        self.runner.run(store.get(experiment_id))
                        continue
            except Exception as error:
                logger.error("Benchmark queue unavailable (%s)", type(error).__name__)
            self.wake.wait(1)
            self.wake.clear()

    def close(self) -> None:
        self.runner.stopping.set()
        self.wake.set()
        self.thread.join(timeout=15)
