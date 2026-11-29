from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
import requests
from fastapi.testclient import TestClient
from flagsmith.models import ExperimentMetadata, Flag

from app import providers
from app.flagsmith_routes import flagsmith_service
from app.flagsmith_service import FlagsmithService, FlagsmithSettings
from app.main import app

PROMPT = "Explain why the sky appears blue."
REQUEST = {"identifier": "inference-test", "prompt": PROMPT}


@pytest.fixture
def api(monkeypatch, tmp_path):
    db_path = tmp_path / "inference.sqlite3"
    variables = {
        "MODELSHIFT_INFERENCE_DB": str(db_path),
        "MODELSHIFT_APP_ENV": "development",
        "MODELSHIFT_INFERENCE_PROVIDER": "openai",
        "MODELSHIFT_BASELINE_MODEL_ID": "configured-baseline",
        "MODELSHIFT_CANDIDATE_MODEL_ID": "configured-candidate",
        "MODELSHIFT_BASELINE_INPUT_USD_PER_MILLION": "2",
        "MODELSHIFT_BASELINE_OUTPUT_USD_PER_MILLION": "4",
        "MODELSHIFT_CANDIDATE_INPUT_USD_PER_MILLION": "",
        "MODELSHIFT_CANDIDATE_OUTPUT_USD_PER_MILLION": "",
        "MODELSHIFT_PROVIDER_TIMEOUT_SECONDS": "7",
        "MODELSHIFT_COMPARISON_MODEL_IDS": "",
        "OPENAI_API_KEY": "test-credential",
    }
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    flags = {
        "active_model": Flag(True, "baseline", 1, "active_model"),
        "ai_model_variant": Flag(
            True,
            "candidate",
            2,
            "ai_model_variant",
            variant="candidate",
            experiment=ExperimentMetadata(1, "Models", True),
        ),
        "experiment_enabled": Flag(False, None, 3, "experiment_enabled"),
        "fallback_enabled": Flag(False, None, 4, "fallback_enabled"),
    }
    flagsmith = FlagsmithService(FlagsmithSettings())
    read_flags = Mock(return_value=flags)
    monkeypatch.setattr(flagsmith, "_read_flags", read_flags)
    monkeypatch.setitem(app.dependency_overrides, flagsmith_service, lambda: flagsmith)

    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, flags, read_flags, db_path


def _http_response(status=200, body=None, headers=None):
    response = Mock(status_code=status, headers=headers or {})
    response.json.return_value = body
    response_context = Mock()
    response_context.__enter__ = Mock(return_value=response)
    response_context.__exit__ = Mock(return_value=False)
    return response_context


def _completion(output="Provider response", usage=None, finish_reason=None):
    return _http_response(
        body={
            "choices": [
                {"message": {"content": output}, "finish_reason": finish_reason}
            ],
            "model": "served-model-snapshot",
            "usage": usage,
        }
    )


def test_routes_active_and_experiment_models(monkeypatch, api):
    client, flags, read_flags, db_path = api
    post = Mock(return_value=_completion())
    monkeypatch.setattr(providers.requests, "post", post)

    active = client.post("/api/inference", json=REQUEST)
    flags["experiment_enabled"].enabled = True
    experiment = client.post("/api/inference", json=REQUEST)

    assert active.status_code == experiment.status_code == 200
    assert active.json()["result"]["model_id"] == "configured-baseline"
    result = experiment.json()["result"]
    assert result["model_id"] == "configured-candidate"
    assert result["provider_model_id"] == "served-model-snapshot"
    assert result["source"] == "multivariate"
    assert result["variant_key"] == "candidate"
    assert result["experimental_assignment"] is True
    assert result["native_experiment_assignment"] is True
    assert result["benchmark_eligible"] is True
    assert experiment.json()["request_latency_ms"] >= result["latency_ms"] >= 0
    assert [call.args for call in read_flags.call_args_list] == [
        ("inference-test",),
        ("inference-test",),
    ]
    assert db_path.is_file()
    saved = client.get(f"/api/inference/{result['id']}")
    assert saved.status_code == 200
    assert saved.json() == {
        key: value for key, value in result.items() if key != "output"
    }
    assert PROMPT.encode() not in db_path.read_bytes()
    assert b"Provider response" not in db_path.read_bytes()


def test_rejects_unexpected_flag_value_before_calling_provider(monkeypatch, api):
    client, flags, _, _ = api
    flags["experiment_enabled"].enabled = True
    flags["ai_model_variant"].value = "https://example.invalid/"
    post = Mock()
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post("/api/inference", json=REQUEST)

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "invalid_model_value"
    post.assert_not_called()


@pytest.mark.parametrize(
    ("env_name", "value"),
    [
        ("MODELSHIFT_BASELINE_MODEL_ID", "https://example.invalid/"),
        ("MODELSHIFT_CANDIDATE_OUTPUT_USD_PER_MILLION", "-1"),
        ("MODELSHIFT_PROVIDER_TIMEOUT_SECONDS", "nan"),
        ("OPENAI_API_KEY", ""),
        ("MODELSHIFT_INFERENCE_PROVIDER", "unregistered-provider"),
    ],
)
def test_invalid_configuration_is_sanitized(monkeypatch, api, env_name, value):
    client, _, _, _ = api
    monkeypatch.setenv(env_name, value)
    response = client.get("/api/models")

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "invalid_inference_configuration"
    assert "test-credential" not in response.text
    assert "example.invalid" not in response.text


def test_compare_sends_same_settings_and_accounts_for_usage(monkeypatch, api):
    client, _, read_flags, _ = api
    post = Mock(
        side_effect=[
            _completion(usage={"prompt_tokens": 100, "completion_tokens": 25}),
            _completion(usage={"prompt_tokens": 100, "completion_tokens": 30}),
        ]
    )
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post(
        "/api/inference/compare",
        json={"prompt": PROMPT, "temperature": 0.4, "max_output_tokens": 33},
    )

    assert response.status_code == 200
    baseline, candidate = response.json()["results"]
    assert baseline["usage"] == {"input_tokens": 100, "output_tokens": 25}
    assert Decimal(baseline["estimated_cost_usd"]) == Decimal("0.0003")
    assert candidate["usage"]["output_tokens"] == 30
    assert candidate["estimated_cost_usd"] is None
    assert [item["source"] for item in (baseline, candidate)] == ["comparison"] * 2
    assert all(not item["experimental_assignment"] for item in (baseline, candidate))
    assert all(
        not item["native_experiment_assignment"] for item in (baseline, candidate)
    )
    for call, result in zip(post.call_args_list, (baseline, candidate), strict=True):
        assert call.args == (providers.OPENAI_URL,)
        assert call.kwargs["timeout"] == 7
        assert call.kwargs["allow_redirects"] is False
        assert call.kwargs["json"] == {
            "model": result["model_id"],
            "temperature": 0.4,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_completion_tokens": 33,
            "store": False,
        }
    read_flags.assert_not_called()


def test_missing_usage_keeps_cost_null_and_null_temperature_is_omitted(
    monkeypatch, api
):
    client, _, _, _ = api
    post = Mock(return_value=_completion())
    monkeypatch.setattr(providers.requests, "post", post)
    response = client.post("/api/inference", json={**REQUEST, "temperature": None})

    assert response.status_code == 200
    assert response.json()["result"]["usage"] is None
    assert response.json()["result"]["estimated_cost_usd"] is None
    assert "temperature" not in post.call_args.kwargs["json"]


@pytest.mark.parametrize(
    ("failure", "expected_status", "expected_code"),
    [
        (requests.Timeout, 504, "provider_timeout"),
        (requests.ConnectionError, 502, "provider_unavailable"),
        (401, 502, "provider_error"),
        (429, 429, "provider_rate_limited"),
    ],
)
def test_provider_failure_is_structured_and_persisted(
    monkeypatch, api, failure, expected_status, expected_code
):
    client, _, _, _ = api
    if isinstance(failure, int):
        post = Mock(
            return_value=_http_response(
                failure,
                {"private": "provider payload"},
                {"Retry-After": "9"},
            )
        )
    else:
        post = Mock(side_effect=failure("provider payload"))
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post("/api/inference", json=REQUEST)

    assert response.status_code == expected_status
    error = response.json()["detail"]
    assert error["code"] == expected_code
    assert "provider payload" not in response.text
    if expected_status == 429:
        assert response.headers["retry-after"] == "9"
        assert error["retryable"] is True
    result = client.get(f"/api/inference/{error['inference_id']}").json()
    assert result["status"] == "failed"
    assert result["benchmark_eligible"] is False
    assert result["error"]["code"] == expected_code


def test_comparison_keeps_success_when_other_model_fails(monkeypatch, api):
    client, _, read_flags, _ = api
    monkeypatch.setattr(
        providers.requests,
        "post",
        Mock(
            side_effect=[
                _completion(
                    output=None, usage={"prompt_tokens": 5, "completion_tokens": 1}
                ),
                _completion(),
            ]
        ),
    )

    response = client.post("/api/inference/compare", json={"prompt": PROMPT})

    assert response.status_code == 200
    failed, succeeded = response.json()["results"]
    assert failed["status"] == "failed"
    assert failed["error"]["code"] == "provider_no_output"
    assert failed["usage"]["input_tokens"] == 5
    assert succeeded["status"] == "succeeded"
    read_flags.assert_not_called()


@pytest.mark.parametrize(("finish_reason", "tokens"), [("length", 900), (None, 1024)])
def test_empty_groq_completion_at_token_limit_is_explained(
    monkeypatch, api, finish_reason, tokens
):
    client, _, _, _ = api
    monkeypatch.setenv("MODELSHIFT_INFERENCE_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-credential")
    post = Mock(
        return_value=_completion(
            output=None,
            usage={"prompt_tokens": 79, "completion_tokens": tokens},
            finish_reason=finish_reason,
        )
    )
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post(
        "/api/inference", json={**REQUEST, "max_output_tokens": 1024}
    )

    assert response.status_code == 502
    error = response.json()["detail"]
    assert error["code"] == "provider_output_limit"
    assert "Increase Max output tokens" in error["message"]
    assert not error["retryable"]
    post.assert_called_once()
    record = client.get(f"/api/inference/{error['inference_id']}").json()
    assert record["usage"]["output_tokens"] == tokens
    assert record["provider_model_id"] == "served-model-snapshot"
    assert record["estimated_cost_usd"] is not None
    assert not record["benchmark_eligible"]


def test_mock_is_deterministic_and_excluded_from_benchmarks(monkeypatch, api):
    client, flags, _, _ = api
    monkeypatch.setenv("MODELSHIFT_INFERENCE_PROVIDER", "mock")
    monkeypatch.delenv("OPENAI_API_KEY")
    post = Mock()
    monkeypatch.setattr(providers.requests, "post", post)
    flags["experiment_enabled"].enabled = True
    first = client.post("/api/inference", json=REQUEST).json()["result"]
    second = client.post("/api/inference", json=REQUEST).json()["result"]
    compared = client.post("/api/inference/compare", json={"prompt": PROMPT})

    assert compared.status_code == 200
    assert first["output"] == second["output"]
    for result in (first, second, *compared.json()["results"]):
        assert result["output"].startswith("[MOCK]")
        assert result["is_mock"] is True
        assert result["benchmark_eligible"] is False
        assert result["experimental_assignment"] is False
        assert result["native_experiment_assignment"] is False
        assert result["usage"] is result["estimated_cost_usd"] is None
    assert all(model["is_mock"] for model in client.get("/api/models").json())
    assert client.get(f"/api/inference/{first['id']}").json()["is_mock"]
    monkeypatch.setenv("MODELSHIFT_APP_ENV", "production")
    assert client.get("/api/models").status_code == 503
    post.assert_not_called()


def test_missing_record_and_invalid_request(api):
    client, _, read_flags, _ = api

    assert client.get(f"/api/inference/{uuid4()}").status_code == 404
    invalid = client.post("/api/inference", json={**REQUEST, "prompt": "   "})
    assert invalid.status_code == 422
    read_flags.assert_not_called()


def test_unusable_database_is_reported_before_provider_call(monkeypatch, api):
    client, _, _, db_path = api
    monkeypatch.setenv("MODELSHIFT_INFERENCE_DB", str(db_path.parent))
    post = Mock()
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post("/api/inference/compare", json={"prompt": PROMPT})

    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "inference_storage_failed"
    post.assert_not_called()


def test_groq_comparison_uses_its_key_and_fixed_endpoint(monkeypatch, api):
    client, _, read_flags, _ = api
    monkeypatch.setenv("MODELSHIFT_INFERENCE_PROVIDER", "groq")
    monkeypatch.setenv("MODELSHIFT_BASELINE_MODEL_ID", "openai/gpt-oss-20b")
    monkeypatch.setenv("MODELSHIFT_CANDIDATE_MODEL_ID", "openai/gpt-oss-120b")
    monkeypatch.setenv("GROQ_API_KEY", "")
    post = Mock(
        return_value=_completion(usage={"prompt_tokens": 18, "completion_tokens": 40})
    )
    monkeypatch.setattr(providers.requests, "post", post)

    assert client.get("/api/models").status_code == 503
    post.assert_not_called()
    monkeypatch.setenv("GROQ_API_KEY", "test-groq-key")
    response = client.post("/api/inference/compare", json={"prompt": PROMPT})

    assert response.status_code == 200
    assert "test-groq-key" not in response.text
    results = response.json()["results"]
    assert [result["provider"] for result in results] == ["groq", "groq"]
    assert [result["model_id"] for result in results] == [
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
    ]
    for call, result in zip(post.call_args_list, results, strict=True):
        assert call.args == (providers.GROQ_URL,)
        assert call.kwargs["headers"] == {"Authorization": "Bearer test-groq-key"}
        assert call.kwargs["allow_redirects"] is False
        assert call.kwargs["json"] == {
            "model": result["model_id"],
            "temperature": 0.2,
            "messages": [{"role": "user", "content": PROMPT}],
            "max_completion_tokens": 256,
        }
        assert result["usage"] == {"input_tokens": 18, "output_tokens": 40}
        assert client.get(f"/api/inference/{result['id']}").json()["provider"] == "groq"
    read_flags.assert_not_called()


def test_comparison_picker_changes_only_the_current_comparison(monkeypatch, api):
    client, _, read_flags, _ = api
    monkeypatch.setenv("MODELSHIFT_COMPARISON_MODEL_IDS", " custom-model, gpt-6-luna ")
    post = Mock(
        return_value=_completion(usage={"prompt_tokens": 100, "completion_tokens": 25})
    )
    monkeypatch.setattr(providers.requests, "post", post)

    options = client.get("/api/models/comparison-options")
    assert options.status_code == 200
    assert options.json() == {
        "provider": "openai",
        "baseline_model_id": "configured-baseline",
        "candidate_model_id": "configured-candidate",
        "model_ids": [
            "configured-baseline",
            "configured-candidate",
            "gpt-6-luna",
            "gpt-6.1-terra",
            "gpt-6-sol",
            "custom-model",
        ],
    }
    result = client.post(
        "/api/inference/compare",
        json={
            "prompt": PROMPT,
            "baseline_model_id": "custom-model",
            "candidate_model_id": "configured-baseline",
        },
    )
    assert result.status_code == 200
    baseline, candidate = result.json()["results"]
    assert baseline["model"] == "baseline" and baseline["model_id"] == "custom-model"
    assert baseline["estimated_cost_usd"] is None
    assert candidate["model"] == "candidate"
    assert Decimal(candidate["estimated_cost_usd"]) == Decimal("0.0003")
    assert [call.kwargs["json"]["model"] for call in post.call_args_list] == [
        "custom-model",
        "configured-baseline",
    ]
    assert client.get("/api/models").json()[0]["model_id"] == "configured-baseline"
    assert (
        client.get(f"/api/inference/{baseline['id']}").json()["model_id"]
        == "custom-model"
    )
    read_flags.assert_not_called()


def test_unapproved_comparison_model_is_rejected_before_either_call(monkeypatch, api):
    client, _, _, _ = api
    post = Mock()
    monkeypatch.setattr(providers.requests, "post", post)

    response = client.post(
        "/api/inference/compare",
        json={
            "prompt": PROMPT,
            "baseline_model_id": "configured-baseline",
            "candidate_model_id": "unapproved",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_comparison_model"
    post.assert_not_called()
