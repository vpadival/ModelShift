from datetime import UTC, datetime
from os import getenv
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    case,
    create_engine,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.engine import URL, Connection
from sqlalchemy.schema import CreateTable

from app.experiment_models import (
    BenchmarkAttempt,
    Experiment,
    ExperimentConfig,
    ExperimentSnapshot,
    ExperimentState,
    Progress,
)
from app.inference_models import InferenceError
from app.inference_store import BACKEND_DIR

schema = MetaData()
jobs = Table(
    "experiments",
    schema,
    Column("id", String(36), primary_key=True),
    Column("state", String, nullable=False, index=False),
    Column("config", JSON, nullable=False),
    Column("snapshot", JSON(none_as_null=True)),
    Column("is_mock", Boolean),
    Column("created_at", String, nullable=False),
    Column("queued_at", String),
    Column("started_at", String),
    Column("finished_at", String),
    Column("cancel_requested", Boolean, nullable=False, default=False),
    Column("stop_reason", String),
)
attempts = Table(
    "benchmark_attempts",
    schema,
    Column("experiment_id", String(36), primary_key=True),
    Column("sequence", Integer, primary_key=True),
    Column("status", String, nullable=False),
    Column("data", JSON, nullable=False),
)
MAX_QUEUED = 5


def _now() -> str:
    return datetime.now(UTC).isoformat()


class ExperimentStore:
    def __init__(self, path: Path):
        self.path = path
        self.engine = create_engine(URL.create("sqlite", database=str(path)))

    @classmethod
    def from_env(cls) -> "ExperimentStore":
        path = getenv("MODELSHIFT_EXPERIMENT_DB", "").strip() or "experiments.sqlite3"
        return cls(BACKEND_DIR / path)

    def prepare(self) -> None:
        with self.engine.begin() as db:
            for table in (jobs, attempts):
                db.execute(CreateTable(table, if_not_exists=True))

    def create(self, config: ExperimentConfig) -> Experiment:
        experiment_id = uuid4()
        with self.engine.begin() as db:
            db.execute(
                jobs.insert().values(
                    id=str(experiment_id),
                    state="draft",
                    created_at=_now(),
                    config=config.model_dump(mode="json"),
                )
            )
        return self.get(experiment_id)

    def _experiment(self, db: Connection, row) -> Experiment:
        count, finished = db.execute(
            select(
                func.count(), func.count().filter(attempts.c.status != "running")
            ).where(attempts.c.experiment_id == row.id)
        ).one()
        configuration = ExperimentConfig.model_validate(row.config)
        return Experiment.model_validate(
            {
                **row._mapping,
                "progress": Progress(
                    planned=configuration.planned_requests,
                    attempted=count,
                    finished=finished,
                ),
            }
        )

    def get(self, experiment_id: UUID) -> Experiment:
        with self.engine.connect() as db:
            row = db.execute(
                select(jobs).where(jobs.c.id == str(experiment_id))
            ).first()
            if row is None:
                raise InferenceError(
                    404, "experiment_not_found", "Experiment ID was not found."
                )
            return self._experiment(db, row)

    def list(self, kind: str, limit: int, offset: int) -> list[Experiment]:
        query = (
            select(jobs).order_by(jobs.c.created_at.desc()).offset(offset).limit(limit)
        )
        if kind == "real":
            query = query.where(jobs.c.is_mock.is_(False))
        elif kind == "mock":
            query = query.where(jobs.c.is_mock.is_(True))
        with self.engine.connect() as db:
            return [self._experiment(db, row) for row in db.execute(query)]

    def edit(self, experiment_id: UUID, config: ExperimentConfig) -> Experiment:
        changed = self._change_draft(
            update(jobs).values(config=config.model_dump(mode="json")),
            experiment_id,
        )
        if not changed:
            raise InferenceError(
                409, "experiment_not_draft", "Only drafts can be edited."
            )
        return self.get(experiment_id)

    def remove(self, experiment_id: UUID) -> None:
        if not self._change_draft(delete(jobs), experiment_id):
            raise InferenceError(
                409, "experiment_not_draft", "Only drafts can be deleted."
            )

    def _change_draft(self, statement, experiment_id: UUID) -> bool:
        self.get(experiment_id)
        with self.engine.begin() as db:
            return bool(
                db.execute(
                    statement.where(
                        jobs.c.id == str(experiment_id),
                        jobs.c.state == "draft",
                    )
                ).rowcount
            )

    def queue(self, draft: Experiment, snapshot: ExperimentSnapshot) -> Experiment:
        with self.engine.begin() as db:
            queued = (
                select(func.count())
                .select_from(jobs)
                .where(jobs.c.state == "queued")
                .scalar_subquery()
            )
            result = db.execute(
                update(jobs)
                .where(
                    jobs.c.id == str(draft.id),
                    jobs.c.state == "draft",
                    jobs.c.config == draft.config.model_dump(mode="json"),
                    queued < MAX_QUEUED,
                )
                .values(
                    state="queued",
                    queued_at=_now(),
                    is_mock=snapshot.is_mock,
                    snapshot=snapshot.model_dump(mode="json"),
                )
            )
            if not result.rowcount:
                raise InferenceError(
                    409,
                    "experiment_queue_conflict",
                    "The draft changed or the queue is full.",
                )
        return self.get(draft.id)

    def claim(self) -> UUID | None:
        next_id = (
            select(jobs.c.id)
            .where(jobs.c.state == "queued")
            .order_by(jobs.c.queued_at, jobs.c.id)
            .limit(1)
            .scalar_subquery()
        )
        with self.engine.begin() as db:
            claimed = db.scalar(
                update(jobs)
                .where(jobs.c.id == next_id, jobs.c.state == "queued")
                .values(state="running", started_at=_now())
                .returning(jobs.c.id)
            )
        return UUID(claimed) if claimed else None

    def cancel(self, experiment_id: UUID) -> Experiment:
        self.get(experiment_id)
        with self.engine.begin() as db:
            result = db.execute(
                update(jobs)
                .where(
                    jobs.c.id == str(experiment_id),
                    jobs.c.state.in_(("queued", "running")),
                )
                .values(
                    cancel_requested=True,
                    state=case(
                        (jobs.c.state == "queued", "cancelled"), else_="running"
                    ),
                    finished_at=case((jobs.c.state == "queued", _now()), else_=None),
                    stop_reason=case(
                        (jobs.c.state == "queued", "cancelled"), else_=None
                    ),
                )
            )
            if not result.rowcount:
                raise InferenceError(
                    409,
                    "experiment_not_active",
                    "Only queued or running jobs can be cancelled.",
                )
        return self.get(experiment_id)

    def cancelled(self, experiment_id: UUID) -> bool:
        with self.engine.connect() as db:
            return bool(
                db.scalar(
                    select(jobs.c.cancel_requested).where(
                        jobs.c.id == str(experiment_id)
                    )
                )
            )

    def save_attempt(
        self, experiment_id: UUID, attempt: BenchmarkAttempt, *, new=False
    ) -> None:
        values = {"status": attempt.status, "data": attempt.model_dump(mode="json")}
        with self.engine.begin() as db:
            if new:
                db.execute(
                    attempts.insert().values(
                        experiment_id=str(experiment_id),
                        sequence=attempt.sequence,
                        **values,
                    )
                )
            else:
                db.execute(
                    update(attempts)
                    .where(
                        attempts.c.experiment_id == str(experiment_id),
                        attempts.c.sequence == attempt.sequence,
                    )
                    .values(**values)
                )

    def results(self, experiment_id: UUID) -> list[BenchmarkAttempt]:
        with self.engine.connect() as db:
            rows = db.scalars(
                select(attempts.c.data)
                .where(
                    attempts.c.experiment_id == str(experiment_id),
                )
                .order_by(attempts.c.sequence)
            ).all()
        return [BenchmarkAttempt.model_validate(row) for row in rows]

    def finish(
        self, experiment_id: UUID, state: ExperimentState, reason: str | None
    ) -> None:
        with self.engine.begin() as db:
            db.execute(
                update(jobs)
                .where(jobs.c.id == str(experiment_id), jobs.c.state == "running")
                .values(
                    state=case((jobs.c.cancel_requested, "cancelled"), else_=state),
                    finished_at=_now(),
                    stop_reason=case(
                        (jobs.c.cancel_requested, "cancelled"), else_=reason
                    ),
                )
            )
            self._fail_pending(db, str(experiment_id), reason or "attempt_interrupted")

    def recover(self) -> None:
        with self.engine.begin() as db:
            interrupted = db.scalars(
                update(jobs)
                .where(jobs.c.state == "running")
                .values(
                    state=case((jobs.c.cancel_requested, "cancelled"), else_="failed"),
                    stop_reason=case(
                        (jobs.c.cancel_requested, "cancelled"), else_="worker_restarted"
                    ),
                    finished_at=_now(),
                )
                .returning(jobs.c.id)
            ).all()
            for experiment_id in interrupted:
                self._fail_pending(db, experiment_id, "worker_restarted")

    def _fail_pending(self, db: Connection, experiment_id: str, code: str) -> None:
        db.execute(
            update(attempts)
            .where(
                attempts.c.experiment_id == experiment_id,
                attempts.c.status == "running",
            )
            .values(
                status="failed",
                data=func.json_set(
                    attempts.c.data, "$.status", "failed", "$.error_code", code
                ),
            )
        )
