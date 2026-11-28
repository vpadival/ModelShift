from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["modelshift-api"]


app = FastAPI(title="ModelShift API", version="0.1.0")


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Report liveness for the API process."""
    return HealthResponse(status="ok", service="modelshift-api")
