from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import (
    JSON,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    delete,
    select,
    update,
)
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Engine

from app.inference_models import InferenceError
from app.release_models import (
    ReleaseAuditEvent,
    ReleaseProposal,
    ReleaseStatus,
    ReleaseTarget,
)

schema = MetaData()
proposals = Table(
    "release_proposals",
    schema,
    Column("id", String(36), primary_key=True),
    Column("status", String, nullable=False),
    Column("updated_at", String, nullable=False),
    Column("payload", JSON, nullable=False),
)
audit = Table(
    "release_audit",
    schema,
    Column("sequence", Integer, primary_key=True),
    Column("proposal_id", String(36), nullable=False),
    Column("at", String, nullable=False),
    Column("action", String, nullable=False),
    Column("status", String, nullable=False),
    Column("error_code", String),
)
write_lock = Table(
    "release_write_lock",
    schema,
    Column("id", Integer, primary_key=True),
    Column("proposal_id", String(36), nullable=False),
)


def wrong_status() -> InferenceError:
    return InferenceError(
        409, "release_status_conflict", "The proposal changed or is ineligible."
    )


class ReleaseStore:
    def __init__(self, engine: Engine):
        self.engine = engine
        schema.create_all(engine)

    def get(self, proposal_id: UUID) -> ReleaseProposal:
        with self.engine.connect() as connection:
            payload = connection.scalar(
                select(proposals.c.payload).where(proposals.c.id == str(proposal_id))
            )
        if payload is None:
            raise InferenceError(
                404, "proposal_not_found", "Release proposal not found."
            )
        return ReleaseProposal.model_validate(payload)

    def list(self) -> list[ReleaseProposal]:
        with self.engine.connect() as connection:
            rows = connection.scalars(
                select(proposals.c.payload)
                .order_by(proposals.c.updated_at.desc(), proposals.c.id)
                .limit(50)
            )
            return [ReleaseProposal.model_validate(row) for row in rows]

    def events(self) -> list[ReleaseAuditEvent]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(audit).order_by(audit.c.sequence.desc()).limit(100)
            )
            return [ReleaseAuditEvent.model_validate(row._mapping) for row in rows]

    def create(self, proposal: ReleaseProposal) -> ReleaseProposal:
        with self.engine.begin() as connection:
            connection.execute(
                insert(proposals).values(
                    id=str(proposal.id),
                    status=proposal.status,
                    updated_at=proposal.updated_at.isoformat(),
                    payload=proposal.model_dump(mode="json"),
                )
            )
            self._audit(connection, proposal, "created")
        return proposal

    def transition(
        self,
        proposal: ReleaseProposal,
        status: ReleaseStatus,
        action: str,
        *,
        acquire: bool = False,
        release: bool = False,
        error_code: str | None = None,
        applied_target: ReleaseTarget | None = None,
    ) -> ReleaseProposal:
        applied = (
            {
                "applied_revision": applied_target.revision,
                "applied_state": applied_target.state,
            }
            if applied_target
            else {}
        )
        updated = proposal.model_copy(
            update={
                "status": status,
                "updated_at": datetime.now(UTC),
                "error_code": error_code,
                **applied,
            }
        )
        with self.engine.begin() as connection:
            if acquire:
                result = connection.execute(
                    insert(write_lock)
                    .values(id=1, proposal_id=str(proposal.id))
                    .on_conflict_do_nothing()
                )
                if not result.rowcount:
                    raise InferenceError(
                        409,
                        "release_write_locked",
                        "A release write is in progress or requires reconciliation.",
                    )
            result = connection.execute(
                update(proposals)
                .where(
                    proposals.c.id == str(proposal.id),
                    proposals.c.status == proposal.status,
                )
                .values(
                    status=status,
                    updated_at=updated.updated_at.isoformat(),
                    payload=updated.model_dump(mode="json"),
                )
            )
            if not result.rowcount:
                raise wrong_status()
            if release:
                connection.execute(
                    delete(write_lock).where(
                        write_lock.c.proposal_id == str(proposal.id)
                    )
                )
            self._audit(connection, updated, action)
        return updated

    @staticmethod
    def _audit(connection, proposal: ReleaseProposal, action: str) -> None:
        connection.execute(
            insert(audit).values(
                proposal_id=str(proposal.id),
                at=proposal.updated_at.isoformat(),
                action=action,
                status=proposal.status,
                error_code=proposal.error_code,
            )
        )
