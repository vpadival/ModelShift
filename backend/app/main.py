from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

from app.flagsmith_routes import router as flagsmith_router
from app.inference_models import InferenceError
from app.inference_routes import inference_error_handler
from app.inference_routes import router as inference_router


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["modelshift-api"]


app = FastAPI(title="ModelShift API", version="0.1.0")
app.include_router(flagsmith_router)
app.include_router(inference_router)
app.add_exception_handler(InferenceError, inference_error_handler)


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Report liveness for the API process."""
    return HealthResponse(status="ok", service="modelshift-api")
