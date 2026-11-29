from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.experiment_models import ExperimentMode
from app.flagsmith_service import ModelName
from app.inference_models import ModelConfig
from app.metrics_engine import Metrics

Recommendation = Literal[
    "retain_baseline",
    "controlled_rollout",
    "promote_candidate",
    "collect_more_data",
]
ReleaseStatus = Literal[
    "proposed",
    "approved",
    "applying",
    "applied",
    "rejected",
    "stale",
    "failed",
    "rolling_back",
    "rolled_back",
]


class AnalystRecommendation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    recommendation: Recommendation
    rationale: str = Field(min_length=1, max_length=1600)
    uncertainties: list[Annotated[str, Field(min_length=1, max_length=400)]] = Field(
        min_length=1, max_length=5
    )


class ReleaseEvidence(BaseModel):
    experiment_id: UUID
    mode: ExperimentMode
    planned: int
    unassigned: int
    baseline_model: ModelConfig
    candidate_model: ModelConfig
    baseline: Metrics
    candidate: Metrics
    success_difference_pp: float | None
    baseline_success_interval: tuple[float, float] | None
    candidate_success_interval: tuple[float, float] | None
    matched_tasks: int
    paired_p_value: float | None
    average_latency_difference_ms: float | None
    p95_latency_difference_ms: float | None
    error_rate_difference_pp: float | None
    total_cost_difference_usd: Decimal | None
    cost_per_success_difference_usd: Decimal | None
    limitations: list[str]
    promotion_blockers: list[str]


class ReleaseFlag(BaseModel):
    feature_id: int = Field(gt=0, strict=True)
    state_id: int = Field(gt=0, strict=True)
    enabled: Literal[True]
    value: ModelName


class ReleaseTarget(BaseModel):
    environment: Literal["Demo Release"] = "Demo Release"
    flag: Literal["active_model"] = "active_model"
    fingerprint: str
    state: ReleaseFlag
    revision: str
    versioning: Literal["legacy", "v2"] = "legacy"


class ReleaseProposal(BaseModel):
    id: UUID
    experiment_id: UUID
    created_at: datetime
    updated_at: datetime
    status: ReleaseStatus = "proposed"
    evidence: ReleaseEvidence
    analyst_model_id: str
    interpretation: AnalystRecommendation
    recommendation: Recommendation
    target: ReleaseTarget
    previous: ReleaseFlag
    desired: ReleaseFlag
    diff: str
    error_code: str | None = None
    applied_revision: str | None = None
    applied_state: ReleaseFlag | None = None


class CreateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    experiment_id: UUID


class ConfirmRelease(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Literal[True]

    @field_validator("confirmed", mode="before")
    @classmethod
    def explicit_confirmation(cls, value):
        if value is not True:
            raise ValueError("Confirmation must be JSON true.")
        return value


class ApprovalRequest(ConfirmRelease):
    decision: Literal["approve", "reject"]


class ReleaseAuditEvent(BaseModel):
    sequence: int
    proposal_id: UUID
    at: datetime
    action: str
    status: ReleaseStatus
    error_code: str | None = None
