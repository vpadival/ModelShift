from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from app.flagsmith_routes import Service as FlagsmithDependency
from app.inference_models import (
    ComparisonResponse,
    GenerationRequest,
    InferenceError,
    InferenceMetadata,
    InferenceRequest,
    InferenceResponse,
    InferenceSettings,
    ModelListing,
)
from app.inference_service import InferenceService
from app.inference_store import InferenceStore
from app.providers import GroqProvider, MockProvider, OpenAIProvider, Provider

router = APIRouter(prefix="/api", tags=["inference"])


def inference_store() -> InferenceStore:
    return InferenceStore.from_env()


Store = Annotated[InferenceStore, Depends(inference_store)]


def inference_service(store: Store) -> InferenceService:
    settings = InferenceSettings.from_env()
    provider: Provider
    match settings.baseline.provider:
        case "groq":
            provider = GroqProvider(
                settings.groq_api_key.get_secret_value(), settings.timeout_seconds
            )
        case "openai":
            provider = OpenAIProvider(
                settings.openai_api_key.get_secret_value(), settings.timeout_seconds
            )
        case "mock":
            provider = MockProvider()
    return InferenceService(settings, provider, store)


Service = Annotated[InferenceService, Depends(inference_service)]


def inference_error_handler(request: Request, error: InferenceError) -> JSONResponse:
    detail = error.detail.model_dump()
    if error.inference_id is not None:
        detail["inference_id"] = str(error.inference_id)
    headers = {}
    if error.detail.retry_after_seconds is not None:
        headers["Retry-After"] = str(error.detail.retry_after_seconds)
    return JSONResponse({"detail": detail}, status_code=error.status, headers=headers)


@router.get("/models")
def list_models(service: Service) -> list[ModelListing]:
    return service.list_models()


@router.post("/inference")
def generate(
    request: InferenceRequest, service: Service, flagsmith: FlagsmithDependency
) -> InferenceResponse:
    return service.generate(request, flagsmith)


@router.post("/inference/compare")
def compare(request: GenerationRequest, service: Service) -> ComparisonResponse:
    return service.compare(request)


@router.get("/inference/{inference_id}")
def get_inference(inference_id: UUID, store: Store) -> InferenceMetadata:
    return store.get(inference_id)
