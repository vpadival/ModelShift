import pytest
from fastapi.testclient import TestClient

from app.main import app


def test_health_returns_liveness_contract() -> None:
    with TestClient(app, base_url="http://127.0.0.1") as client:
        response = client.get("/api/health")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"status": "ok", "service": "modelshift-api"}


@pytest.mark.parametrize(
    "headers",
    [
        {"Origin": "https://outside.example"},
        {"Origin": "http://localhost:5173", "Sec-Fetch-Site": "same-site"},
    ],
)
def test_block_cross_origin_writes(headers) -> None:
    with TestClient(app, base_url="http://127.0.0.1:5173") as client:
        blocked = client.post(
            "/api/experiments", json={"name": "blocked"}, headers=headers
        )
        assert blocked.status_code == 403
        assert blocked.json()["detail"]["code"] == "cross_origin_write"
        assert "access-control-allow-origin" not in blocked.headers
        assert client.get("/api/experiments").json() == []


def test_accept_same_origin_vite_write_and_reject_unknown_host() -> None:
    with TestClient(app, base_url="http://127.0.0.1:5173") as client:
        created = client.post(
            "/api/experiments",
            json={"name": "Local run"},
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Sec-Fetch-Site": "same-origin",
            },
        )
        assert created.status_code == 201
        assert (
            client.get("/api/health", headers={"Host": "outside.example"}).status_code
            == 400
        )


def test_validation_errors_omit_submitted_values() -> None:
    with TestClient(app, base_url="http://127.0.0.1") as client:
        invalid = client.post(
            "/api/experiments", json={"name": "Draft", "token": "private-input"}
        )
        assert invalid.status_code == 422
        [field] = invalid.json()["detail"]
        assert field["loc"] == ["body", "token"]
        assert set(field) == {"loc", "msg", "type"}
        assert "private-input" not in invalid.text
