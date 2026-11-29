from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.flagsmith_service import ModelName
from app.inference_models import ModelConfig, Price, TokenUsage

Category = Literal[
    "account_login",
    "billing_refunds",
    "technical_troubleshooting",
    "product_information",
    "orders_deliveries",
]
ExperimentState = Literal[
    "draft", "queued", "running", "completed", "failed", "cancelled"
]
ExperimentMode = Literal["paired", "flagsmith_ab"]


class BenchmarkTask(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    id: str
    category: Category
    difficulty: Literal["easy", "medium", "hard"]
    prompt: str = Field(min_length=1)
    expected_intent: str
    expected_action: str
    expected_escalation: bool


class ExperimentConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    mode: ExperimentMode = "paired"
    task_limit: int = Field(default=100, ge=1, le=100, strict=True)
    ab_repetitions: int = Field(default=2, ge=1, le=10, strict=True)
    temperature: float | None = Field(default=None, ge=0, le=2, allow_inf_nan=False)
    max_output_tokens: int = Field(default=1024, ge=1, le=4096, strict=True)
    max_requests: int = Field(default=200, ge=1, le=1000, strict=True)
    request_interval_seconds: float = Field(
        default=0, ge=0, le=120, allow_inf_nan=False
    )
    max_estimated_usd: Price | None = None
    native_experiment_id: int | None = Field(default=None, gt=0, strict=True)

    @property
    def planned_requests(self) -> int:
        return self.task_limit * (2 if self.mode == "paired" else self.ab_repetitions)

    @model_validator(mode="after")
    def validate_plan(self) -> "ExperimentConfig":
        if self.planned_requests > self.max_requests:
            raise ValueError("The task plan exceeds max_requests.")
        if self.native_experiment_id is not None and self.mode != "flagsmith_ab":
            raise ValueError("A native experiment ID requires flagsmith_ab mode.")
        if self.max_estimated_usd is not None and self.max_estimated_usd == 0:
            raise ValueError("An estimated spending limit must be positive.")
        return self


class ExperimentSnapshot(BaseModel):
    baseline: ModelConfig
    candidate: ModelConfig
    timeout_seconds: float
    is_mock: bool
    policy_sha256: str
    dataset_sha256: str
    evaluator_version: str
    task_ids: list[str]
    flagsmith_target_sha256: str | None = None


class Progress(BaseModel):
    planned: int
    attempted: int = 0
    finished: int = 0


class Experiment(BaseModel):
    id: UUID
    config: ExperimentConfig
    state: ExperimentState
    created_at: datetime
    queued_at: datetime | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    cancel_requested: bool = False
    stop_reason: str | None = None
    snapshot: ExperimentSnapshot | None = None
    progress: Progress


class TaskScore(BaseModel):
    format_compliant: bool = False
    intent_correct: bool = False
    action_correct: bool = False
    escalation_correct: bool = False
    success: bool = False


class BenchmarkAttempt(BaseModel):
    sequence: int
    task_id: str
    category: Category
    identifier: str | None = None
    model: ModelName | None = None
    model_id: str | None = None
    variant_key: str | None = None
    native_experiment_id: int | None = None
    provider_called: bool = False
    status: Literal["running", "completed", "failed"] = "running"
    score: TaskScore = Field(default_factory=TaskScore)
    latency_ms: float | None = None
    usage: TokenUsage | None = None
    output: str | None = None
    estimated_cost_usd: Decimal | None = None
    error_code: str | None = None
    exposure_queued: bool = False
    conversion_queued: bool = False
