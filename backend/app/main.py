from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.benchmark_runner import BenchmarkWorker
from app.experiment_routes import router as experiment_router
from app.experiment_store import ExperimentStore
from app.flagsmith_routes import router as flagsmith_router
from app.inference_models import InferenceError
from app.inference_routes import inference_error_handler
from app.inference_routes import router as inference_router
from app.release_routes import router as release_router
from app.release_store import ReleaseStore


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: Literal["modelshift-api"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    store = ExperimentStore.from_env()
    app.state.releases = ReleaseStore(store.engine)
    worker = BenchmarkWorker(store)
    app.state.benchmark_worker = worker
    worker.thread.start()
    try:
        yield
    finally:
        worker.close()
        if not worker.thread.is_alive():
            store.engine.dispose()


app = FastAPI(title="ModelShift API", version="0.1.0", lifespan=lifespan)
app.include_router(flagsmith_router)
app.include_router(inference_router)
app.include_router(experiment_router)
app.include_router(release_router)
app.add_exception_handler(InferenceError, inference_error_handler)


@app.middleware("http")
async def protect_api(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        expected = f"{request.url.scheme}://{request.url.netloc}"
        if (origin is not None and origin != expected) or request.headers.get(
            "sec-fetch-site"
        ) in {"cross-site", "same-site"}:
            return JSONResponse(
                {
                    "detail": {
                        "code": "cross_origin_write",
                        "message": "Use the ModelShift origin.",
                    }
                },
                status_code=403,
            )
    response = await call_next(request)
    if path.startswith("/api/releases/"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"], www_redirect=False
)


@app.exception_handler(RequestValidationError)
async def invalid_request(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    return JSONResponse(
        {
            "detail": [
                {"loc": field["loc"], "msg": field["msg"], "type": field["type"]}
                for field in error.errors()
            ]
        },
        status_code=422,
    )


@app.get("/api/health", response_model=HealthResponse, tags=["health"])
def health() -> HealthResponse:
    """Report liveness for the API process."""
    return HealthResponse(status="ok", service="modelshift-api")
