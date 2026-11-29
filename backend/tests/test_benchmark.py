import json
from collections import Counter
from decimal import Decimal
from threading import Event
from time import monotonic, sleep
from unittest.mock import Mock

import pytest
import requests
from fastapi.testclient import TestClient

from app import benchmark_runner, experiment_events
from app.evaluator import evaluate, load_dataset
from app.experiment_models import BenchmarkAttempt, ExperimentConfig, TaskScore
from app.experiment_store import ExperimentStore
from app.flagsmith_service import FlagEvaluation, FlagsmithSettings, FlagState
from app.inference_models import InferenceError, TokenUsage
from app.main import app
from app.metrics_engine import summarize
from app.providers import ProviderResult

CORRECT = '{"intent":"password_reset","action":"send_reset_link","escalation":false}'


@pytest.fixture
def mock_settings(monkeypatch, tmp_path):
    path = tmp_path / "experiments.sqlite3"
    for name, value in {
        "MODELSHIFT_EXPERIMENT_DB": str(path),
        "MODELSHIFT_APP_ENV": "test",
        "MODELSHIFT_INFERENCE_PROVIDER": "mock",
        "MODELSHIFT_BASELINE_MODEL_ID": "mock-baseline",
        "MODELSHIFT_CANDIDATE_MODEL_ID": "mock-candidate",
        "MODELSHIFT_BASELINE_INPUT_USD_PER_MILLION": "",
        "MODELSHIFT_BASELINE_OUTPUT_USD_PER_MILLION": "",
        "MODELSHIFT_CANDIDATE_INPUT_USD_PER_MILLION": "",
        "MODELSHIFT_CANDIDATE_OUTPUT_USD_PER_MILLION": "",
        "MODELSHIFT_PROVIDER_TIMEOUT_SECONDS": "5",
    }.items():
        monkeypatch.setenv(name, value)
    return path


def _create(client, **params):
    response = client.post(
        "/api/experiments",
        json={
            "name": "benchmark-test",
            "task_limit": 1,
            "max_requests": 2,
            **params,
        },
    )
    assert response.status_code == 201, response.text
    return f"/api/experiments/{response.json()['id']}"


def _terminal(client, url):
    deadline = monotonic() + 6
    while monotonic() < deadline:
        result = client.get(url).json()
        if result["state"] in {"completed", "failed", "cancelled"}:
            return result
        sleep(0.02)
    pytest.fail("Worker did not reach a terminal state.")


def test_dataset_has_unique_policy_labelled_tasks_and_balanced_prefix():
    dataset = load_dataset()
    assert len({task.id for task in dataset.tasks}) == 100
    assert list(Counter(task.category for task in dataset.tasks).values()) == [20] * 5
    assert len({task.category for task in dataset.tasks[:5]}) == 5
    assert "expected_intent" not in dataset.prompt(dataset.tasks[0])


@pytest.mark.parametrize(
    ("output", "valid", "success"),
    [
        (CORRECT, True, True),
        (CORRECT.replace("false", "true"), True, False),
        (CORRECT.replace("false", '"false"'), False, False),
        (CORRECT.replace("password_reset", "Password_Reset"), True, False),
        (f"```json\n{CORRECT}\n```", False, False),
        (CORRECT.replace("false", 'false,"escalation":false'), False, False),
    ],
)
def test_evaluator_uses_strict_schema_and_exact_fields(output, valid, success):
    result = evaluate(output, load_dataset().tasks[0])
    assert result.format_compliant is valid
    assert result.success is success


def test_metrics_include_failures_and_use_nearest_rank():
    base = {"task_id": "task", "category": "account_login", "provider_called": True}
    rows = [
        BenchmarkAttempt(
            sequence=1,
            **base,
            status="completed",
            latency_ms=10,
            score=TaskScore(success=True),
            usage=TokenUsage(input_tokens=3, output_tokens=2),
            estimated_cost_usd=Decimal("0.05"),
        ),
        BenchmarkAttempt(sequence=2, **base, status="failed", latency_ms=30),
        BenchmarkAttempt(sequence=3, **base),
    ]
    report = summarize(rows)
    assert report.attempted == 2
    assert report.task_success_rate == report.error_rate == 0.5
    assert report.average_latency_ms == 20
    assert report.p95_latency_ms == 30
    assert report.input_tokens == 3
    assert report.output_tokens == 2
    assert report.estimated_total_cost_usd is None
    assert report.distinct_tasks_by_category == {"account_login": 1}


def test_paired_api_crud_run_results_and_export(monkeypatch, mock_settings):
    fake = Mock()
    fake.generate.side_effect = [
        ProviderResult(CORRECT),
        InferenceError(504, "provider_timeout", "Timed out."),
    ]
    monkeypatch.setattr(benchmark_runner, "build_provider", lambda _: fake)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        deleted = _create(client, name="delete-me")
        assert client.delete(deleted).status_code == 204
        assert client.get(deleted).status_code == 404
        url = _create(client)
        assert (
            client.put(url, json={"name": "edited", "task_limit": 1}).status_code == 200
        )
        queued = client.post(f"{url}/run")
        assert queued.status_code == 202, queued.text
        assert _terminal(client, url)["state"] == "completed"
        report = client.get(f"{url}/results").json()
        download = client.get(f"{url}/export")
        assert download.headers["content-disposition"].endswith('.json"')
        assert download.json() == report
        assert client.delete(url).status_code == 409
        assert client.get("/api/experiments?data_kind=real").json() == []
        assert len(client.get("/api/experiments?data_kind=mock").json()) == 1

    assert report["data_kind"] == "mock"
    assert report["overall"]["task_success_rate"] == 0.5
    assert report["by_model"]["candidate"]["task_success_rate"] == 0
    assert report["attempts"][1]["error_code"] == "provider_timeout"
    assert not any(attempt["exposure_queued"] for attempt in report["attempts"])
    first, second = fake.generate.call_args_list
    assert first.args[0] == second.args[0]
    assert [first.args[1].alias, second.args[1].alias] == ["baseline", "candidate"]


def test_flagsmith_ab_slots_are_stable_unique_and_independent(
    monkeypatch, mock_settings
):
    monkeypatch.setenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", "synthetic-test-key")
    allocation = Mock(
        side_effect=[
            FlagEvaluation(
                model=model,
                source="multivariate",
                experimental_assignment=True,
                native_experiment_assignment=False,
                flags={
                    "ai_model_variant": FlagState(
                        enabled=True, value=model, variant_key=model
                    )
                },
            )
            for model in ["baseline"] * 5 + ["candidate"] * 5
        ]
    )
    monkeypatch.setattr(
        benchmark_runner,
        "FlagsmithService",
        Mock(return_value=Mock(evaluate=allocation)),
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url = _create(client, mode="flagsmith_ab", task_limit=5, max_requests=10)
        assert client.post(f"{url}/run").status_code == 202
        assert _terminal(client, url)["state"] == "completed"
        report = client.get(f"{url}/results").json()

    ids = [call.args[0] for call in allocation.call_args_list]
    assert len(set(ids)) == 10
    assert ids == [attempt["identifier"] for attempt in report["attempts"]]
    first, last = report["attempts"][:5], report["attempts"][5:]
    assert [row["task_id"] for row in first] == [row["task_id"] for row in last]
    assert all(row["output"].startswith("[MOCK]") for row in report["attempts"])


def test_run_with_only_failures_keeps_attempts_and_reports_failed(
    monkeypatch, mock_settings
):
    fake = Mock()
    fake.generate.side_effect = InferenceError(504, "provider_timeout", "Timed out.")
    monkeypatch.setattr(benchmark_runner, "build_provider", lambda _: fake)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url = _create(client)
        assert client.post(f"{url}/run").status_code == 202
        finished = _terminal(client, url)
        assert finished["state"] == "failed"
        assert finished["stop_reason"] == "benchmark_no_completed_attempts"
        report = client.get(f"{url}/results").json()

    assert report["overall"]["attempted"] == 2
    assert report["overall"]["errors"] == 2
    assert report["overall"]["task_success_rate"] == 0


def test_running_cancel_finishes_only_the_in_flight_attempt(monkeypatch, mock_settings):
    began, release = Event(), Event()

    def generate(*args):
        began.set()
        assert release.wait(5)
        return ProviderResult(CORRECT)

    monkeypatch.setattr(
        benchmark_runner, "build_provider", lambda _: Mock(generate=generate)
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url = _create(client, task_limit=5, max_requests=10)
        try:
            assert client.post(f"{url}/run").status_code == 202
            assert began.wait(3)
            result = client.post(f"{url}/cancel").json()
            assert result["state"] == "running"
            assert result["cancel_requested"] is True
        finally:
            release.set()
        terminal = _terminal(client, url)
        assert terminal["state"] == "cancelled"
        assert terminal["progress"] == {"planned": 10, "attempted": 1, "finished": 1}


def test_restart_marks_interrupted_attempt_failed_and_retains_queued_job(mock_settings):
    store = ExperimentStore(mock_settings)
    store.prepare()
    config = ExperimentConfig(name="restart", task_limit=1)
    configuration = benchmark_runner.snapshot(config)
    running, queued = store.create(config), store.create(config)
    store.queue(running, configuration)
    assert store.claim() == running.id
    store.save_attempt(
        running.id,
        BenchmarkAttempt(
            sequence=1,
            task_id="account_login-01",
            category="account_login",
            model="baseline",
            provider_called=True,
        ),
        new=True,
    )
    store.queue(queued, configuration)
    store.recover()

    assert store.get(running.id).stop_reason == "worker_restarted"
    assert store.results(running.id)[0].status == "failed"
    assert store.get(queued.id).state == "queued"
    assert store.claim() == queued.id
    store.engine.dispose()


def test_cancellation_interrupts_request_pacing(mock_settings):
    with TestClient(app, base_url="http://127.0.0.1") as client:
        url = _create(client, request_interval_seconds=20)
        assert client.post(f"{url}/run").status_code == 202
        deadline = monotonic() + 5
        while monotonic() < deadline:
            if client.get(url).json()["progress"]["finished"] == 1:
                break
            sleep(0.02)
        else:
            pytest.fail("The first paced request did not finish.")

        assert client.post(f"{url}/cancel").status_code == 200
        final = _terminal(client, url)
        assert final["state"] == "cancelled"
        assert final["progress"]["attempted"] == 1


def test_budget_protects_provider_and_stops_after_unknown_cost(
    monkeypatch, mock_settings
):
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert (
            client.post(
                "/api/experiments",
                json={
                    "name": "too many requests",
                    "task_limit": 2,
                    "max_requests": 3,
                },
            ).status_code
            == 422
        )
        url = _create(client, max_estimated_usd="0.01")
        assert (
            client.post(f"{url}/run").json()["detail"]["code"]
            == "benchmark_pricing_missing"
        )
        monkeypatch.setenv("MODELSHIFT_INFERENCE_PROVIDER", "groq")
        monkeypatch.setenv("GROQ_API_KEY", "test-groq")
        for side in ("BASELINE", "CANDIDATE"):
            for token_type in ("INPUT", "OUTPUT"):
                monkeypatch.setenv(
                    f"MODELSHIFT_{side}_{token_type}_USD_PER_MILLION", "1"
                )
        fake = Mock()
        fake.generate.return_value = ProviderResult(CORRECT)
        monkeypatch.setattr(benchmark_runner, "build_provider", lambda _: fake)
        assert client.post(f"{url}/run").status_code == 202
        assert _terminal(client, url)["stop_reason"] == "benchmark_cost_unknown"
        assert fake.generate.call_count == 1


def test_native_events_require_approval_and_close_even_on_failure(monkeypatch):
    settings = FlagsmithSettings(
        sdk_key="test-key", management_environment_key="test-key"
    )
    monkeypatch.delenv("MODELSHIFT_BENCHMARK_NATIVE_EVENTS", raising=False)
    with pytest.raises(InferenceError, match="native_events_disabled"):
        experiment_events.native_events_allowed(settings)
    monkeypatch.setenv("MODELSHIFT_BENCHMARK_NATIVE_EVENTS", "1")
    service = Mock()
    service.status.return_value.native_warehouse_ready = True
    sdk = Mock()
    monkeypatch.setattr(
        experiment_events, "FlagsmithService", Mock(return_value=service)
    )
    monkeypatch.setattr(experiment_events, "Flagsmith", Mock(return_value=sdk))
    base = {
        "task_id": "account_login-01",
        "category": "account_login",
        "variant_key": "candidate",
        "native_experiment_id": 1,
        "status": "completed",
    }
    with pytest.raises(RuntimeError):
        with experiment_events.native_events(settings) as events:
            experiment_events.record_events(
                events,
                BenchmarkAttempt(
                    sequence=1,
                    identifier="test-success",
                    score=TaskScore(success=True),
                    **base,
                ),
            )
            experiment_events.record_events(
                events,
                BenchmarkAttempt(
                    sequence=2,
                    identifier="test-failure",
                    **base,
                ),
            )
            raise RuntimeError
    sdk.track_event.assert_called_once_with("task_success", identifier="test-success")
    assert sdk.track_exposure_event.call_count == 2
    assert (
        sdk.track_exposure_event.call_args_list[0].kwargs["identifier"]
        == "test-success"
    )
    sdk.close.assert_called_once_with(timeout_seconds=10)


def test_installed_sdk_drains_pending_exposure_and_conversion_without_network(
    monkeypatch,
):
    monkeypatch.setenv("MODELSHIFT_BENCHMARK_NATIVE_EVENTS", "1")
    monkeypatch.delenv("FLAGSMITH_EVENTS_API_URL", raising=False)
    status = Mock()
    status.status.return_value.native_warehouse_ready = True
    monkeypatch.setattr(
        experiment_events, "FlagsmithService", Mock(return_value=status)
    )
    posted = []

    def capture(session, url, *, data, timeout, headers):
        posted.append((url, json.loads(data)["events"]))
        return Mock(status_code=200)

    monkeypatch.setattr(requests.Session, "post", capture)
    settings = FlagsmithSettings(
        sdk_key="test-sdk", management_environment_key="test-sdk"
    )
    with experiment_events.native_events(settings) as sdk:
        experiment_events.record_events(
            sdk,
            BenchmarkAttempt(
                sequence=1,
                task_id="account_login-01",
                category="account_login",
                identifier="synthetic-only",
                native_experiment_id=12,
                status="completed",
                variant_key="control",
                score=TaskScore(success=True),
            ),
        )

    url, events = posted[0]
    assert url.endswith("/v1/events")
    assert [(event["event"], event["identifier"]) for event in events] == [
        ("$flag_exposure", "synthetic-only"),
        ("task_success", "synthetic-only"),
    ]
    assert events[0]["value"] == "control"
