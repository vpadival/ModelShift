import pytest


@pytest.fixture(autouse=True)
def isolate_sqlite_databases(monkeypatch, tmp_path):
    monkeypatch.setenv(
        "MODELSHIFT_EXPERIMENT_DB", str(tmp_path / "experiments.sqlite3")
    )
    monkeypatch.setenv("MODELSHIFT_INFERENCE_DB", str(tmp_path / "inference.sqlite3"))
