import json
from unittest.mock import MagicMock, Mock

import pytest
import requests
from fastapi.testclient import TestClient
from flagsmith.exceptions import FlagsmithAPIError
from flagsmith.models import ExperimentMetadata, Flag, Flags

from app import flagsmith_service
from app.flagsmith_service import (
    FlagsmithService,
    FlagsmithSettings,
    FlagsmithUnavailable,
)
from app.main import app


@pytest.fixture
def sdk_flags() -> Flags:
    flags = [
        Flag(True, "candidate", 1, "ai_model_variant", variant="candidate"),
        Flag(True, "baseline", 2, "active_model"),
        Flag(True, None, 3, "experiment_enabled"),
        Flag(False, None, 4, "fallback_enabled"),
        Flag(True, "unrelated", 5, "another_feature"),
    ]
    return Flags(flags={flag.feature_name: flag for flag in flags})


@pytest.fixture
def sdk(monkeypatch, sdk_flags):
    client = MagicMock()
    client.get_environment_flags.return_value = sdk_flags
    client.get_identity_flags.return_value = sdk_flags
    monkeypatch.setattr(flagsmith_service, "Flagsmith", Mock(return_value=client))
    return client


@pytest.fixture
def service():
    return FlagsmithService(FlagsmithSettings(sdk_key="test-sdk"))


def test_routes_and_checks_sdk_without_exposure(monkeypatch, sdk, sdk_flags):
    monkeypatch.setenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", "test-sdk")
    monkeypatch.setenv("FLAGSMITH_SDK_API_URL", "http://127.0.0.1:8000/api/v1/")
    monkeypatch.delenv("FLAGSMITH_MANAGEMENT_API_KEY", raising=False)
    sdk_flags.flags["ai_model_variant"].experiment = ExperimentMetadata(1, "A/B", True)

    with TestClient(app, base_url="http://127.0.0.1") as client:
        status = client.get("/api/integrations/status")
        flags = client.get("/api/flags")
        first = client.get("/api/flags/evaluate", params={"identifier": "account-42"})
        second = client.get("/api/flags/evaluate", params={"identifier": "account-42"})

    assert status.status_code == flags.status_code == first.status_code == 200
    assert status.json() == {
        "sdk": "reachable",
        "required_flags_present": True,
        "missing_flags": [],
        "warehouse": "not_checked",
        "native_warehouse_ready": None,
    }
    assert set(flags.json()["flags"]) == set(flagsmith_service.REQUIRED_FLAGS)
    assert first.headers["cache-control"] == "no-store"
    result = first.json()
    assert result == second.json()
    assert result["model"] == "candidate"
    assert result["experimental_assignment"] is True
    assert result["native_experiment_assignment"] is True
    assert result["flags"]["ai_model_variant"] == {
        "enabled": True,
        "value": "candidate",
        "variant_key": "candidate",
    }
    assert sdk.get_identity_flags.call_count == 2
    sdk.get_identity_flags.assert_called_with("account-42", transient=True)
    sdk.get_experiment_flag.assert_not_called()
    sdk.track_event.assert_not_called()
    flagsmith_service.Flagsmith.assert_called_with(
        environment_key="test-sdk",
        api_url="http://127.0.0.1:8000/api/v1/",
        request_timeout_seconds=3,
        enable_analytics=False,
        enable_events=False,
    )


@pytest.mark.parametrize("flag_name", ["experiment_enabled", "ai_model_variant"])
def test_disabled_gate_uses_active_model(service, sdk, sdk_flags, flag_name):
    sdk_flags.flags[flag_name].enabled = False
    sdk_flags.flags["active_model"].value = "candidate"

    result = service.evaluate("account-42")

    assert result.model == "candidate"
    assert result.source == "active_model"
    assert not result.experimental_assignment
    assert not result.native_experiment_assignment


def test_native_exclusion_and_missing_active_value_default_to_baseline(
    service, sdk, sdk_flags
):
    sdk_flags.flags["ai_model_variant"].experiment = ExperimentMetadata(1, "A/B", False)
    sdk_flags.flags["active_model"].value = None

    result = service.evaluate("account-42")

    assert result.model == "baseline"
    assert result.source == "active_model"
    assert not result.experimental_assignment


def test_standalone_multivariate_assignment_is_distinct_from_native(
    service, sdk, sdk_flags
):
    result = service.evaluate("account-42")

    assert result.source == "multivariate"
    assert result.experimental_assignment
    assert not result.native_experiment_assignment


def test_missing_flag_is_visible_and_cannot_produce_assignment(service, sdk, sdk_flags):
    del sdk_flags.flags["fallback_enabled"]

    assert service.get_flags().missing_flags == ["fallback_enabled"]
    assert service.status().required_flags_present is False
    with pytest.raises(FlagsmithUnavailable, match="required_flags_missing"):
        service.evaluate("account-42")


def test_unknown_model_cannot_produce_assignment(service, sdk, sdk_flags):
    sdk_flags.flags["ai_model_variant"].value = "unmapped"

    with pytest.raises(FlagsmithUnavailable, match="invalid_model_value"):
        service.evaluate("account-42")


def test_unavailable_sdk_fails_explicitly_and_hides_error(monkeypatch, sdk, sdk_flags):
    monkeypatch.setenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", "test-sdk")
    monkeypatch.delenv("FLAGSMITH_MANAGEMENT_API_KEY", raising=False)
    sdk_flags.flags["fallback_enabled"].enabled = True
    assert (
        FlagsmithService(FlagsmithSettings.from_env())
        .get_flags()
        .flags["fallback_enabled"]
        .enabled
    )
    sdk.get_environment_flags.side_effect = FlagsmithAPIError("upstream detail")
    sdk.get_identity_flags.side_effect = FlagsmithAPIError("upstream detail")

    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/integrations/status").json()["sdk"] == "unavailable"
        for path in ("/api/flags", "/api/flags/evaluate?identifier=account-42"):
            response = client.get(path)
            assert response.status_code == 503
            assert response.json() == {"detail": {"code": "flagsmith_unavailable"}}
            assert response.headers["cache-control"] == "no-store"


def test_missing_sdk_key_and_invalid_identifier(monkeypatch, sdk):
    monkeypatch.delenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", raising=False)
    monkeypatch.delenv("FLAGSMITH_MANAGEMENT_API_KEY", raising=False)

    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.get("/api/integrations/status").json()["sdk"] == "not_configured"
        response = client.get("/api/flags")
        assert response.status_code == 503
        assert response.json() == {"detail": {"code": "flagsmith_not_configured"}}
        assert client.get("/api/flags/evaluate").status_code == 422
        assert client.get("/api/flags/evaluate?identifier=a%20b").status_code == 422

    sdk.get_environment_flags.assert_not_called()
    sdk.get_identity_flags.assert_not_called()


@pytest.mark.parametrize(
    ("http_code", "payload", "warehouse", "ready"),
    [
        (200, [], "not_configured", False),
        (200, [{"status": "created"}], "created", False),
        (200, [{"status": "pending_connection"}], "pending_connection", False),
        (200, [{"status": "connected"}], "connected", False),
        (200, [{"status": "errored"}], "errored", False),
        (200, [{"status": "unknown"}], "unavailable", None),
        (403, {}, "unavailable", None),
        (302, {}, "unavailable", None),
    ],
)
def test_warehouse_status_uses_separate_management_credentials(
    monkeypatch, http_code, payload, warehouse, ready
):
    response = MagicMock(status_code=http_code)
    response.__enter__.return_value = response
    response.json.return_value = payload
    get = Mock(return_value=response)
    monkeypatch.setattr(flagsmith_service.requests, "get", get)
    service = FlagsmithService(
        FlagsmithSettings(
            management_api_url="http://127.0.0.1:8000/api/v1/",
            management_key="test-management",
            management_environment_key="test-environment",
        )
    )

    status = service.status()

    assert status.warehouse == warehouse
    assert status.native_warehouse_ready is ready
    assert status.sdk == "not_configured"
    get.assert_called_once_with(
        "http://127.0.0.1:8000/api/v1/environments/test-environment/warehouse-connections/",
        headers={
            "Authorization": "Api-Key test-management",
            "Accept": "application/json",
        },
        timeout=3,
        allow_redirects=False,
    )


@pytest.mark.parametrize(
    "sdk_key, ready", [("test-development", True), ("test-other", False)]
)
def test_native_readiness_belongs_to_the_sdk_environment(monkeypatch, sdk_key, ready):
    service = FlagsmithService(
        FlagsmithSettings(
            sdk_key=sdk_key,
            management_environment_key="test-development",
        )
    )
    monkeypatch.setattr(service, "_warehouse_status", lambda: "connected")
    monkeypatch.setattr(service, "get_flags", lambda: Mock(missing_flags=[]))

    status = service.status()

    assert status.warehouse == "connected"
    assert status.native_warehouse_ready is ready


def test_installed_sdk_wire_contract(monkeypatch, sdk_flags):
    payload = {
        "flags": [
            {
                "feature": {"name": flag.feature_name, "id": flag.feature_id},
                "feature_state_value": flag.value,
                "enabled": flag.enabled,
                "variant": flag.variant,
            }
            for flag in sdk_flags.all_flags()
        ]
    }

    def respond(adapter, prepared_request, **kwargs):
        assert prepared_request.url == "http://127.0.0.1:8000/api/v1/identities/"
        assert prepared_request.method == "POST"
        assert prepared_request.headers["X-Environment-Key"] == "test-sdk"
        body = json.loads(prepared_request.body)
        assert body["identifier"] == "account-42"
        assert body["transient"] is True
        response = requests.Response()
        response.status_code = 200
        response._content = json.dumps(payload).encode()
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", respond)
    service = FlagsmithService(
        FlagsmithSettings(
            sdk_key="test-sdk", sdk_api_url="http://127.0.0.1:8000/api/v1/"
        )
    )

    assert service.evaluate("account-42").model == "candidate"
