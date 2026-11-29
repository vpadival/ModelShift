from datetime import datetime
from decimal import Decimal
from os import getenv
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationError,
    model_validator,
)

from app.flagsmith_service import ModelName

ProviderName = Literal["openai", "groq", "mock"]
RoutingSource = Literal["multivariate", "active_model", "comparison"]
Identity = Annotated[
    str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
]
Price = Annotated[
    Decimal, Field(ge=0, max_digits=16, decimal_places=8, allow_inf_nan=False)
]
ModelId = Annotated[
    str,
    Field(
        min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._:-]+(?:/[A-Za-z0-9._-]+)?$"
    ),
]


class ErrorDetail(BaseModel):
    code: str
    message: str
    retryable: bool = False
    retry_after_seconds: int | None = None


class InferenceError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        retry_after_seconds: int | None = None,
    ):
        super().__init__(code)
        self.status = status
        self.detail = ErrorDetail(
            code=code,
            message=message,
            retryable=retryable,
            retry_after_seconds=retry_after_seconds,
        )
        self.inference_id: UUID | None = None
        self.usage: TokenUsage | None = None
        self.provider_model_id: str | None = None


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    prompt: str = Field(min_length=1, max_length=32768, pattern=r"\S")
    temperature: float | None = Field(default=0.2, ge=0, le=2, allow_inf_nan=False)
    max_output_tokens: int = Field(default=256, ge=1, le=4096, strict=True)


class InferenceRequest(GenerationRequest):
    identifier: Identity


class ComparisonRequest(GenerationRequest):
    baseline_model_id: ModelId | None = None
    candidate_model_id: ModelId | None = None


class ModelConfig(BaseModel):
    alias: ModelName
    model_id: ModelId
    provider: ProviderName
    input_usd_per_million: Price | None = None
    output_usd_per_million: Price | None = None


class InferenceSettings(BaseModel):
    baseline: ModelConfig
    candidate: ModelConfig
    app_env: Literal["development", "test", "production"] = "production"
    openai_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    comparison_model_ids: list[ModelId] = Field(default_factory=list)
    timeout_seconds: float = Field(default=30, ge=1, le=120, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_provider(self) -> "InferenceSettings":
        if self.baseline.alias != "baseline" or self.candidate.alias != "candidate":
            raise ValueError("Model aliases must match their configuration slots.")
        if self.baseline.provider != self.candidate.provider:
            raise ValueError("Both models must use the same configured provider.")
        if self.baseline.provider == "mock" and self.app_env == "production":
            raise ValueError("Mock inference requires development or test mode.")
        if (
            self.baseline.provider == "openai"
            and not self.openai_api_key.get_secret_value()
        ):
            raise ValueError("OpenAI API key is required.")
        if (
            self.baseline.provider == "groq"
            and not self.groq_api_key.get_secret_value()
        ):
            raise ValueError("Groq API key is required.")
        return self

    @classmethod
    def from_env(cls) -> "InferenceSettings":
        provider = getenv("MODELSHIFT_INFERENCE_PROVIDER", "openai").strip()
        configs = {}
        for alias in ("baseline", "candidate"):
            prefix = f"MODELSHIFT_{alias.upper()}"
            configs[alias] = {
                "alias": alias,
                "provider": provider,
                "model_id": getenv(f"{prefix}_MODEL_ID", "").strip(),
                "input_usd_per_million": getenv(f"{prefix}_INPUT_USD_PER_MILLION")
                or None,
                "output_usd_per_million": getenv(f"{prefix}_OUTPUT_USD_PER_MILLION")
                or None,
            }
        try:
            return cls.model_validate(
                {
                    **configs,
                    "app_env": getenv("MODELSHIFT_APP_ENV", "production").strip(),
                    "openai_api_key": getenv("OPENAI_API_KEY", "").strip(),
                    "groq_api_key": getenv("GROQ_API_KEY", "").strip(),
                    "comparison_model_ids": [
                        model
                        for item in getenv("MODELSHIFT_COMPARISON_MODEL_IDS", "").split(
                            ","
                        )
                        if (model := item.strip())
                    ],
                    "timeout_seconds": getenv(
                        "MODELSHIFT_PROVIDER_TIMEOUT_SECONDS", "30"
                    ),
                }
            )
        except ValidationError as exc:
            fields = ", ".join(
                sorted(
                    {
                        ".".join(map(str, error["loc"])) or "provider configuration"
                        for error in exc.errors(include_input=False)
                    }
                )
            )
            raise InferenceError(
                503, "invalid_inference_configuration", f"Check {fields}."
            ) from None


class TokenUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0, strict=True)
    output_tokens: int | None = Field(default=None, ge=0, strict=True)


class InferenceMetadata(BaseModel):
    id: UUID
    created_at: datetime
    model: ModelName
    model_id: str
    provider_model_id: str | None = None
    provider: ProviderName
    source: RoutingSource
    variant_key: str | None = None
    is_mock: bool
    benchmark_eligible: bool
    experimental_assignment: bool
    native_experiment_assignment: bool
    status: Literal["succeeded", "failed"]
    latency_ms: float
    temperature: float | None
    max_output_tokens: int
    usage: TokenUsage | None = None
    estimated_cost_usd: Decimal | None = None
    error: ErrorDetail | None = None


class InferenceResult(InferenceMetadata):
    output: str | None = None


class InferenceResponse(BaseModel):
    result: InferenceResult
    request_latency_ms: float


class ComparisonResponse(BaseModel):
    results: list[InferenceResult]
    request_latency_ms: float


class ModelListing(ModelConfig):
    is_mock: bool


class ComparisonOptions(BaseModel):
    provider: ProviderName
    baseline_model_id: str
    candidate_model_id: str
    model_ids: list[str]
