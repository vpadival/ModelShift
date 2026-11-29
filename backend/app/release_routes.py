from os import getenv
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request

from app.inference_models import InferenceError
from app.release_flagsmith import FlagsmithRelease
from app.release_models import (
    ApprovalRequest,
    ConfirmRelease,
    CreateProposal,
    ReleaseAuditEvent,
    ReleaseEvidence,
    ReleaseProposal,
    ReleaseTarget,
)
from app.release_service import ReleaseService, read_evidence

router = APIRouter(prefix="/api", tags=["release analysis"])


def require_operator(
    credential: Annotated[str | None, Header(alias="X-ModelShift-Operator")] = None,
) -> None:
    configured = getenv("MODELSHIFT_OPERATOR_KEY", "").strip()
    if not configured:
        raise InferenceError(
            503, "operator_not_configured", "Configure a backend operator key."
        )
    if not credential or not compare_digest(credential.encode(), configured.encode()):
        raise InferenceError(
            401, "operator_required", "A valid ModelShift operator key is required."
        )


operator = [Depends(require_operator)]


def service(request: Request) -> ReleaseService:
    return ReleaseService(
        request.app.state.benchmark_worker.runner.store, request.app.state.releases
    )


@router.get("/experiments/{experiment_id}/analysis")
def evidence(experiment_id: UUID, request: Request) -> ReleaseEvidence:
    return read_evidence(request.app.state.benchmark_worker.runner.store, experiment_id)


@router.get("/releases/state", dependencies=operator)
def release_state() -> ReleaseTarget:
    return FlagsmithRelease().read_flagsmith_state()


@router.get("/releases/proposals", dependencies=operator)
def list_proposals(request: Request) -> list[ReleaseProposal]:
    return service(request).store.list()


@router.post("/releases/proposals", status_code=201, dependencies=operator)
def create_proposal(body: CreateProposal, request: Request) -> ReleaseProposal:
    return service(request).create_release_proposal(body.experiment_id)


@router.post("/releases/proposals/{proposal_id}/decision", dependencies=operator)
def decide_proposal(
    proposal_id: UUID, body: ApprovalRequest, request: Request
) -> ReleaseProposal:
    return service(request).decide(proposal_id, approve=body.decision == "approve")


@router.post("/releases/proposals/{proposal_id}/apply", dependencies=operator)
def apply_proposal(
    proposal_id: UUID, body: ConfirmRelease, request: Request
) -> ReleaseProposal:
    return service(request).change(proposal_id, rollback=False)


@router.post("/releases/proposals/{proposal_id}/rollback", dependencies=operator)
def rollback_proposal(
    proposal_id: UUID, body: ConfirmRelease, request: Request
) -> ReleaseProposal:
    return service(request).change(proposal_id, rollback=True)


@router.get("/releases/audit", dependencies=operator)
def release_audit(request: Request) -> list[ReleaseAuditEvent]:
    return service(request).store.events()
