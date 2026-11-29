from datetime import UTC, datetime
from decimal import Decimal
from time import perf_counter
from uuid import uuid4

from app.flagsmith_service import FlagsmithService, FlagsmithUnavailable, ModelName
from app.inference_models import (
    ComparisonOptions,
    ComparisonRequest,
    ComparisonResponse,
    GenerationRequest,
    InferenceError,
    InferenceMetadata,
    InferenceRequest,
    InferenceResponse,
    InferenceResult,
    InferenceSettings,
    ModelConfig,
    ModelListing,
    ProviderName,
    RoutingSource,
    TokenUsage,
)
from app.inference_store import InferenceStore
from app.providers import Provider

COMPARISON_MODELS: dict[ProviderName, tuple[str, ...]] = {
    "groq": ("openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
    "openai": ("gpt-6-luna", "gpt-6.1-terra", "gpt-6-sol"),
    "mock": (),
}


def _elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 3)


def estimated_cost(config: ModelConfig, usage: TokenUsage | None) -> Decimal | None:
    if (
        usage is None
        or usage.input_tokens is None
        or usage.output_tokens is None
        or config.input_usd_per_million is None
        or config.output_usd_per_million is None
    ):
        return None
    return (
        usage.input_tokens * config.input_usd_per_million
        + usage.output_tokens * config.output_usd_per_million
    ) / 1_000_000


class InferenceService:
    def __init__(
        self, settings: InferenceSettings, provider: Provider, store: InferenceStore
    ):
        self._models = {"baseline": settings.baseline, "candidate": settings.candidate}
        self._comparison_ids = list(
            dict.fromkeys(
                (
                    settings.baseline.model_id,
                    settings.candidate.model_id,
                    *COMPARISON_MODELS[settings.baseline.provider],
                    *settings.comparison_model_ids,
                )
            )
        )
        self._provider = provider
        self._store = store

    def list_models(self) -> list[ModelListing]:
        return [
            ModelListing(**config.model_dump(), is_mock=config.provider == "mock")
            for config in self._models.values()
        ]

    def comparison_options(self) -> ComparisonOptions:
        return ComparisonOptions(
            provider=self._models["baseline"].provider,
            baseline_model_id=self._models["baseline"].model_id,
            candidate_model_id=self._models["candidate"].model_id,
            model_ids=self._comparison_ids,
        )

    def _comparison_model(self, alias: ModelName, model_id: str | None) -> ModelConfig:
        default = self._models[alias]
        if model_id is None or model_id == default.model_id:
            return default
        if model_id not in self._comparison_ids:
            raise InferenceError(
                422,
                "unsupported_comparison_model",
                f"Select an approved model for the {alias} slot.",
            )
        for configured in self._models.values():
            if configured.model_id == model_id:
                return configured.model_copy(update={"alias": alias})
        return ModelConfig(alias=alias, model_id=model_id, provider=default.provider)

    def generate(
        self, request: InferenceRequest, flagsmith: FlagsmithService
    ) -> InferenceResponse:
        started = perf_counter()
        try:
            assignment = flagsmith.evaluate(request.identifier)
        except FlagsmithUnavailable as error:
            raise InferenceError(
                503,
                error.code,
                "Flagsmith could not resolve a configured model.",
                retryable=error.code == "flagsmith_unavailable",
            ) from None
        model = self._models.get(assignment.model)
        if model is None:
            raise InferenceError(503, "invalid_model_value", "Unknown model alias.")
        self._store.prepare()
        result = self._generate(
            request,
            model,
            assignment.source,
            started,
            variant_key=(
                assignment.flags["ai_model_variant"].variant_key
                if assignment.source == "multivariate"
                else None
            ),
            native_assignment=assignment.native_experiment_assignment,
        )
        return InferenceResponse(result=result, request_latency_ms=_elapsed_ms(started))

    def compare(self, request: ComparisonRequest) -> ComparisonResponse:
        started = perf_counter()
        models = (
            self._comparison_model("baseline", request.baseline_model_id),
            self._comparison_model("candidate", request.candidate_model_id),
        )
        self._store.prepare()
        results = [
            self._generate(request, model, "comparison", perf_counter())
            for model in models
        ]
        return ComparisonResponse(
            results=results, request_latency_ms=_elapsed_ms(started)
        )

    def _generate(
        self,
        request: GenerationRequest,
        model: ModelConfig,
        source: RoutingSource,
        started: float,
        *,
        variant_key: str | None = None,
        native_assignment: bool = False,
    ) -> InferenceResult:
        created_at = datetime.now(UTC)
        failure = None
        output = None
        provider_model_id = None
        usage = None
        try:
            generated = self._provider.generate(request, model)
            output = generated.output
            provider_model_id = generated.provider_model_id
            usage = generated.usage
        except InferenceError as error:
            failure = error
            provider_model_id = error.provider_model_id
            usage = error.usage

        is_mock = model.provider == "mock"
        if is_mock:
            usage = None
        eligible = not is_mock and failure is None
        metadata = InferenceMetadata(
            id=uuid4(),
            created_at=created_at,
            model=model.alias,
            model_id=model.model_id,
            provider_model_id=provider_model_id,
            provider=model.provider,
            source=source,
            variant_key=variant_key,
            is_mock=is_mock,
            benchmark_eligible=eligible,
            experimental_assignment=eligible and source == "multivariate",
            native_experiment_assignment=eligible and native_assignment,
            status="failed" if failure else "succeeded",
            latency_ms=_elapsed_ms(started),
            temperature=request.temperature,
            max_output_tokens=request.max_output_tokens,
            usage=usage,
            estimated_cost_usd=estimated_cost(model, usage),
            error=failure.detail if failure else None,
        )
        self._store.save(metadata)
        if failure and source != "comparison":
            failure.inference_id = metadata.id
            raise failure
        return InferenceResult(**metadata.model_dump(), output=output)
