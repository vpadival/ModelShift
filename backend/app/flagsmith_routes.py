from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.flagsmith_service import (
    FlagEvaluation,
    FlagsmithService,
    FlagsmithSettings,
    FlagsmithUnavailable,
    FlagSnapshot,
    IntegrationStatus,
)

router = APIRouter(prefix="/api", tags=["flagsmith"])
NO_STORE = {"Cache-Control": "no-store"}


def flagsmith_service() -> FlagsmithService:
    return FlagsmithService(FlagsmithSettings.from_env())


Service = Annotated[FlagsmithService, Depends(flagsmith_service)]


@router.get("/integrations/status")
def integration_status(service: Service, response: Response) -> IntegrationStatus:
    response.headers.update(NO_STORE)
    return service.status()


@router.get("/flags")
def list_flags(service: Service, response: Response) -> FlagSnapshot:
    response.headers.update(NO_STORE)
    try:
        return service.get_flags()
    except FlagsmithUnavailable as error:
        raise HTTPException(
            status_code=503, detail={"code": error.code}, headers=NO_STORE
        ) from None


@router.get("/flags/evaluate")
def evaluate_flags(
    service: Service,
    response: Response,
    identifier: Annotated[
        str, Query(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")
    ],
) -> FlagEvaluation:
    response.headers.update(NO_STORE)
    try:
        return service.evaluate(identifier)
    except FlagsmithUnavailable as error:
        raise HTTPException(
            status_code=503, detail={"code": error.code}, headers=NO_STORE
        ) from None
