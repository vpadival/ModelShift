from contextlib import contextmanager
from os import getenv

from flagsmith import EventProcessorConfig, Flagsmith

from app.experiment_models import BenchmarkAttempt
from app.flagsmith_service import FlagsmithService, FlagsmithSettings
from app.inference_models import InferenceError


def native_events_allowed(settings: FlagsmithSettings) -> None:
    if getenv("MODELSHIFT_BENCHMARK_NATIVE_EVENTS") != "1":
        raise InferenceError(
            409, "native_events_disabled", "Native events require explicit opt-in."
        )
    if not settings.sdk_key or settings.sdk_key != settings.management_environment_key:
        raise InferenceError(
            409,
            "native_environment_unverified",
            "Use the same public environment key for SDK and warehouse checks.",
        )
    if settings.sdk_api_url and not getenv("FLAGSMITH_EVENTS_API_URL", "").strip():
        raise InferenceError(
            409,
            "native_events_url_missing",
            "Configure the Flagsmith events URL override.",
        )


@contextmanager
def native_events(settings: FlagsmithSettings):
    native_events_allowed(settings)
    if FlagsmithService(settings).status().native_warehouse_ready is not True:
        raise InferenceError(
            409, "native_warehouse_not_ready", "Warehouse readiness is unknown."
        )
    url = getenv("FLAGSMITH_EVENTS_API_URL", "").strip()
    config = EventProcessorConfig(events_api_url=url) if url else EventProcessorConfig()
    sdk = Flagsmith(
        environment_key=settings.sdk_key,
        api_url=settings.sdk_api_url,
        enable_analytics=False,
        enable_events=True,
        event_processor_config=config,
    )
    try:
        yield sdk
    finally:
        # close() drains the buffer within its deadline, including on cancellation.
        # It exposes no acknowledgement that the events reached the warehouse.
        try:
            sdk.close(timeout_seconds=10)
        finally:
            sdk.session.close()


def record_events(sdk: Flagsmith, attempt: BenchmarkAttempt) -> None:
    if (
        attempt.status != "completed"
        or attempt.native_experiment_id is None
        or not attempt.identifier
        or not attempt.variant_key
    ):
        return
    sdk.track_exposure_event(
        "ai_model_variant",
        identifier=attempt.identifier,
        value=attempt.variant_key,
    )
    attempt.exposure_queued = True
    if attempt.score.success:
        sdk.track_event("task_success", identifier=attempt.identifier)
        attempt.conversion_queued = True
