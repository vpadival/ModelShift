from functools import lru_cache
from os import getenv
from pathlib import Path
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import JSON, Column, MetaData, String, Table, create_engine, select
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.schema import CreateTable

from app.inference_models import InferenceError, InferenceMetadata

BACKEND_DIR = Path(__file__).resolve().parents[1]
records = Table(
    "inference_records",
    MetaData(),
    Column("id", String(36), primary_key=True),
    Column("metadata", JSON, nullable=False),
)


@lru_cache(maxsize=4)
def _open_database(path: Path) -> Engine:
    engine = create_engine(URL.create("sqlite", database=str(path)))
    try:
        with engine.begin() as connection:
            connection.execute(CreateTable(records, if_not_exists=True))
    except SQLAlchemyError:
        engine.dispose()
        raise
    return engine


class InferenceStore:
    def __init__(self, path: Path):
        self._path = path

    @classmethod
    def from_env(cls) -> "InferenceStore":
        path = getenv("MODELSHIFT_INFERENCE_DB", "").strip() or "modelshift.sqlite3"
        return cls(BACKEND_DIR / path)

    def prepare(self) -> None:
        try:
            _open_database(self._path)
        except SQLAlchemyError:
            raise InferenceError(
                500, "inference_storage_failed", "Could not open inference storage."
            ) from None

    def save(self, metadata: InferenceMetadata) -> None:
        try:
            with _open_database(self._path).begin() as connection:
                connection.execute(
                    records.insert().values(
                        id=str(metadata.id),
                        metadata=metadata.model_dump(mode="json"),
                    )
                )
        except SQLAlchemyError:
            raise InferenceError(
                500, "inference_storage_failed", "Could not save inference metadata."
            ) from None

    def get(self, inference_id: UUID) -> InferenceMetadata:
        try:
            with _open_database(self._path).connect() as connection:
                record = connection.scalar(
                    select(records.c.metadata).where(records.c.id == str(inference_id))
                )
        except SQLAlchemyError:
            raise InferenceError(
                500, "inference_storage_failed", "Could not read inference metadata."
            ) from None
        if record is None:
            raise InferenceError(
                404, "inference_not_found", "Inference ID was not found."
            )
        try:
            return InferenceMetadata.model_validate(record)
        except ValidationError:
            raise InferenceError(
                500, "inference_storage_failed", "Stored inference metadata is invalid."
            ) from None
