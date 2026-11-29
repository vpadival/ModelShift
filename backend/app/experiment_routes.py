from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel

from app.benchmark_runner import snapshot
from app.experiment_models import BenchmarkAttempt, Experiment, ExperimentConfig
from app.experiment_store import ExperimentStore
from app.inference_models import InferenceError
from app.metrics_engine import Metrics, summarize

router = APIRouter(prefix="/api/experiments", tags=["experiments"])


class ExperimentReport(BaseModel):
    experiment: Experiment
    data_kind: Literal["real", "mock", "unbound"]
    overall: Metrics
    by_model: dict[str, Metrics]
    attempts: list[BenchmarkAttempt]


def experiment_store(request: Request) -> ExperimentStore:
    store = request.app.state.benchmark_worker.runner.store
    store.prepare()
    return store


Store = Annotated[ExperimentStore, Depends(experiment_store)]


@router.post("", status_code=201)
def create_experiment(config: ExperimentConfig, store: Store) -> Experiment:
    return store.create(config)


@router.get("")
def list_experiments(
    store: Store,
    data_kind: Literal["all", "real", "mock"] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Experiment]:
    return store.list(data_kind, limit, offset)


@router.get("/{experiment_id}")
def get_experiment(experiment_id: UUID, store: Store) -> Experiment:
    return store.get(experiment_id)


@router.put("/{experiment_id}")
def edit_experiment(
    experiment_id: UUID,
    config: ExperimentConfig,
    store: Store,
) -> Experiment:
    return store.edit(experiment_id, config)


@router.delete("/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: UUID, store: Store) -> Response:
    store.remove(experiment_id)
    return Response(status_code=204)


@router.post("/{experiment_id}/run", status_code=202)
def run_experiment(experiment_id: UUID, store: Store, request: Request) -> Experiment:
    draft = store.get(experiment_id)
    if draft.state != "draft":
        raise InferenceError(409, "experiment_not_draft", "Only drafts can be queued.")
    try:
        configuration = snapshot(draft.config)
    except (OSError, ValueError):
        raise InferenceError(
            503,
            "benchmark_dataset_invalid",
            "The benchmark dataset could not be validated.",
        ) from None
    queued = store.queue(draft, configuration)
    request.app.state.benchmark_worker.wake.set()
    return queued


@router.post("/{experiment_id}/cancel")
def cancel_experiment(experiment_id: UUID, store: Store) -> Experiment:
    return store.cancel(experiment_id)


@router.get("/{experiment_id}/results")
def experiment_results(experiment_id: UUID, store: Store) -> ExperimentReport:
    experiment = store.get(experiment_id)
    rows = store.results(experiment_id)
    kind: Literal["real", "mock", "unbound"] = "unbound"
    if experiment.snapshot is not None:
        kind = "mock" if experiment.snapshot.is_mock else "real"
    return ExperimentReport(
        experiment=experiment,
        data_kind=kind,
        overall=summarize(rows),
        by_model={
            "baseline": summarize([row for row in rows if row.model == "baseline"]),
            "candidate": summarize([row for row in rows if row.model == "candidate"]),
            "unassigned": summarize([row for row in rows if row.model is None]),
        },
        attempts=rows,
    )


@router.get("/{experiment_id}/export")
def export_experiment(
    experiment_id: UUID, store: Store, response: Response
) -> ExperimentReport:
    response.headers["Content-Disposition"] = (
        f'attachment; filename="modelshift-{experiment_id}.json"'
    )
    return experiment_results(experiment_id, store)
