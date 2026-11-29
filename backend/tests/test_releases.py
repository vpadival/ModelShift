from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
import requests
from fastapi.testclient import TestClient

from app.experiment_models import (
    BenchmarkAttempt,
    ExperimentConfig,
    ExperimentSnapshot,
    TaskScore,
)
from app.experiment_store import ExperimentStore
from app.inference_models import InferenceSettings
from app.main import app

HEADERS = {"X-ModelShift-Operator": "test-operator"}
BASE = "/api/releases"


class FlagsmithTransport:
    def __init__(self):
        self.value = "baseline"
        self.revision = 1
        self.patches = []
        self.experiments = []
        self.patch_status = 200
        self.timeout = False
        self.ignore_patch = False
        self.v2 = False
        self.approvals = None
        self.on_patch = lambda: None

    def request(self, method, url, *, headers, params, json, **kwargs):
        assert headers == {"Authorization": "Api-Key test-management"}
        assert not kwargs["allow_redirects"]
        path = url.removeprefix("https://flagsmith.example/api/v1/environments/demo/")
        body = {}
        status = 200
        if method == "PATCH":
            if self.v2:
                assert (
                    url
                    == "https://flagsmith.example/api/__future__/environments/demo/features/20/"
                )
                value = json["environment_default"]["value"]["value"]
                assert json == {
                    "environment_default": {"value": {"type": "string", "value": value}}
                }
            else:
                assert path == "featurestates/41/"
                value = json["feature_state_value"]
                assert json == {"feature_state_value": value}
            assert value in {"baseline", "candidate"}
            self.patches.append(value)
            self.on_patch()
            if self.timeout:
                raise requests.Timeout()
            status = self.patch_status
            if status == 200 and not self.ignore_patch:
                self.value = value
                self.revision += 1
        elif path == "":
            body = {
                "id": 13,
                "api_key": "demo",
                "name": "Demo Release",
                "use_v2_feature_versioning": self.v2,
                "minimum_change_request_approvals": self.approvals,
            }
        elif path == "featurestates/":
            assert params == {"feature_name": "active_model", "feature": 20, "page": 1}
            body = {
                "next": None,
                "results": [
                    {
                        "id": 40 + self.revision if self.v2 else 41,
                        "feature": 20,
                        "enabled": True,
                        "environment": 13,
                        "feature_state_value": self.value,
                        "identity": None,
                        "feature_segment": None,
                        "multivariate_feature_state_values": [],
                        "updated_at": f"2026-11-29T00:00:{self.revision:02}Z",
                        "environment_feature_version": (
                            str(UUID(int=self.revision)) if self.v2 else None
                        ),
                    }
                ],
            }
        else:
            assert path == "experiments/"
            body = {"next": None, "results": self.experiments}
        return SimpleNamespace(status_code=status, json=lambda: body)


def seed(*, mock=False, tasks=20):
    store = ExperimentStore.from_env()
    store.prepare()
    draft = store.create(
        ExperimentConfig(name="Untrusted experiment text", task_limit=tasks)
    )
    settings = InferenceSettings.from_env()
    models = settings.baseline, settings.candidate
    store.queue(
        draft,
        ExperimentSnapshot(
            baseline=models[0],
            candidate=models[1],
            timeout_seconds=10,
            is_mock=mock,
            policy_sha256="policy",
            dataset_sha256="dataset",
            evaluator_version="1",
            task_ids=[str(task) for task in range(tasks)],
        ),
    )
    assert store.claim() == draft.id
    for task in range(tasks):
        for index, model in enumerate(models):
            failed = task == 0
            store.save_attempt(
                draft.id,
                BenchmarkAttempt(
                    sequence=task * 2 + index + 1,
                    task_id=str(task),
                    category="account_login",
                    model=model.alias,
                    model_id=model.model_id,
                    provider_called=True,
                    status="failed" if failed else "completed",
                    score=TaskScore(
                        success=not failed and (index == 1 or task <= tasks // 2)
                    ),
                    estimated_cost_usd=Decimal("0.001"),
                    latency_ms=100,
                    output="Untrusted benchmark output",
                ),
                new=True,
            )
    store.finish(draft.id, "completed", None)
    store.engine.dispose()
    return str(draft.id)


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    for name, value in {
        "MODELSHIFT_EXPERIMENT_DB": str(tmp_path / "experiments.sqlite3"),
        "FLAGSMITH_MANAGEMENT_API_KEY": "test-management",
        "FLAGSMITH_MANAGEMENT_ENVIRONMENT_KEY": "experiment",
        "FLAGSMITH_MANAGEMENT_API_URL": "https://flagsmith.example/api/v1/",
        "FLAGSMITH_SDK_ENVIRONMENT_KEY": "experiment",
        "MODELSHIFT_RELEASE_ENVIRONMENT_KEY": "demo",
        "MODELSHIFT_RELEASE_FEATURE_ID": "20",
        "MODELSHIFT_OPERATOR_KEY": "test-operator",
        "MODELSHIFT_INFERENCE_PROVIDER": "groq",
        "GROQ_API_KEY": "test-provider",
        "MODELSHIFT_BASELINE_MODEL_ID": "test/baseline",
        "MODELSHIFT_CANDIDATE_MODEL_ID": "test/candidate",
    }.items():
        monkeypatch.setenv(name, value)
    transport = FlagsmithTransport()
    monkeypatch.setattr("app.release_flagsmith.requests.request", transport.request)
    analyst = SimpleNamespace(
        output=(
            '{"recommendation":"promote_candidate",'
            '"rationale":"Higher success at similar latency.",'
            '"uncertainties":["Synthetic benchmark only."]}'
        )
    )

    def generate(request, _):
        assert "Untrusted" not in request.prompt
        assert "test-management" not in request.prompt
        return analyst

    monkeypatch.setattr(
        "app.release_service.build_provider",
        lambda _: SimpleNamespace(generate=generate),
    )
    experiment = seed()
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, transport, experiment, analyst


def propose(client, experiment):
    response = client.post(
        f"{BASE}/proposals", headers=HEADERS, json={"experiment_id": experiment}
    )
    assert response.status_code == 201, response.json()
    return response.json()


def action(client, proposal, name, *, headers=HEADERS, confirmed=True):
    path = name
    body = {"confirmed": confirmed}
    if name in {"approve", "reject"}:
        path = "decision"
        body["decision"] = name
    return client.post(
        f"{BASE}/proposals/{proposal['id']}/{path}", headers=headers, json=body
    )


def test_unauthorized_unapproved_and_unconfirmed_apply(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "apply", headers={}).status_code == 401
    assert action(client, proposal, "apply").status_code == 409
    assert action(client, proposal, "approve", confirmed=False).status_code == 422
    assert action(client, proposal, "approve").status_code == 200
    assert action(client, proposal, "apply", confirmed=1).status_code == 422
    assert transport.patches == []


def test_apply_audit_and_rollback(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert proposal["evidence"]["candidate"]["attempted"] == 20
    assert proposal["evidence"]["candidate"]["successful"] == 19
    assert proposal["evidence"]["candidate"]["errors"] == 1
    assert proposal["evidence"]["success_difference_pp"] == 45
    assert proposal["evidence"]["matched_tasks"] == 20
    assert proposal["previous"]["value"] == "baseline"
    assert proposal["desired"]["value"] == "candidate"
    assert action(client, proposal, "approve").json()["status"] == "approved"
    assert transport.patches == []
    assert action(client, proposal, "apply").json()["status"] == "applied"
    assert action(client, proposal, "apply").status_code == 409
    assert (
        client.get(f"{BASE}/state", headers=HEADERS).json()["state"]["value"]
        == "candidate"
    )
    assert action(client, proposal, "rollback", confirmed=False).status_code == 422
    assert action(client, proposal, "rollback").json()["status"] == "rolled_back"
    assert action(client, proposal, "rollback").status_code == 409
    assert transport.value == "baseline"
    assert transport.patches == ["candidate", "baseline"]
    events = client.get(f"{BASE}/audit", headers=HEADERS).json()
    assert [event["action"] for event in reversed(events)] == [
        "created",
        "approved",
        "apply_started",
        "applied",
        "rollback_started",
        "rolled_back",
    ]


def test_stale_revision_rejected_before_write(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    transport.revision += 1
    result = action(client, proposal, "apply")
    assert result.status_code == 409
    assert result.json()["detail"]["code"] == "release_stale"
    assert transport.patches == []
    assert (
        client.get(f"{BASE}/proposals", headers=HEADERS).json()[0]["status"] == "stale"
    )


def test_stale_rollback_does_not_overwrite(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    assert action(client, proposal, "apply").status_code == 200
    transport.revision += 1
    assert (
        action(client, proposal, "rollback").json()["detail"]["code"] == "release_stale"
    )
    assert transport.patches == ["candidate"]


def test_invalid_recommendation_and_unqualified_evidence(workflow):
    client, transport, experiment, analyst = workflow
    malformed = '{"recommendation":"promote_candidate","url":"https://other.example"}'
    valid = analyst.output
    analyst.output = malformed
    result = client.post(
        f"{BASE}/proposals", headers=HEADERS, json={"experiment_id": experiment}
    )
    assert result.json()["detail"]["code"] == "invalid_analyst_output"
    assert client.get(f"{BASE}/proposals", headers=HEADERS).json() == []
    analyst.output = valid
    proposal = propose(client, seed(tasks=10))
    assert proposal["recommendation"] == "collect_more_data"
    assert proposal["desired"] == proposal["previous"]
    assert (
        action(client, proposal, "approve").json()["detail"]["code"]
        == "proposal_not_actionable"
    )
    assert action(client, proposal, "reject").json()["status"] == "rejected"
    mock = seed(mock=True)
    assert client.get(f"/api/experiments/{mock}/analysis").status_code == 409
    assert transport.patches == []


def test_native_lock_and_change_requests_block_mutation(workflow):
    client, transport, experiment, _ = workflow
    transport.v2 = True
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    transport.experiments = [{"feature": {"id": 20}, "status": "running"}]
    result = action(client, proposal, "apply")
    assert result.json()["detail"]["code"] == "release_experiment_locked"
    transport.approvals = 1
    state = client.get(f"{BASE}/state", headers=HEADERS)
    assert state.json()["detail"]["code"] == "release_change_requests_enabled"
    assert transport.patches == []


def test_v2_apply_and_rollback_record_new_state_ids(workflow):
    client, transport, experiment, _ = workflow
    transport.v2 = True
    proposal = propose(client, experiment)
    assert proposal["target"]["versioning"] == "v2"
    assert proposal["previous"]["state_id"] == 41
    assert action(client, proposal, "approve").status_code == 200
    applied = action(client, proposal, "apply")
    assert applied.status_code == 200, applied.json()
    assert applied.json()["applied_state"]["state_id"] == 42
    assert applied.json()["applied_state"]["value"] == "candidate"
    assert action(client, proposal, "rollback").json()["status"] == "rolled_back"
    latest = client.get(f"{BASE}/state", headers=HEADERS).json()
    assert latest["state"]["state_id"] == 43
    assert latest["state"]["value"] == "baseline"
    assert transport.patches == ["candidate", "baseline"]


def test_review_before_versioning_migration_becomes_stale(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    transport.v2 = True
    assert action(client, proposal, "apply").json()["detail"]["code"] == "release_stale"
    assert transport.patches == []


def test_remote_rejection_is_audited(workflow):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    transport.patch_status = 403
    result = action(client, proposal, "apply")
    assert result.json()["detail"]["code"] == "release_write_rejected"
    event = client.get(f"{BASE}/audit", headers=HEADERS).json()[0]
    assert event["status"] == "failed"
    assert event["error_code"] == "release_write_rejected"
    assert transport.value == "baseline"


@pytest.mark.parametrize("lost_response", [True, False])
def test_uncertain_write_keeps_lock(workflow, lost_response):
    client, transport, experiment, _ = workflow
    first, second = [propose(client, experiment) for _ in range(2)]
    for proposal in (first, second):
        assert action(client, proposal, "approve").status_code == 200
    transport.timeout = lost_response
    transport.ignore_patch = not lost_response
    assert (
        action(client, first, "apply").json()["detail"]["code"]
        == "release_write_uncertain"
    )
    assert (
        action(client, second, "apply").json()["detail"]["code"]
        == "release_write_locked"
    )
    assert transport.patches == ["candidate"]


def test_concurrent_proposals_cannot_write(workflow):
    client, transport, experiment, _ = workflow
    first, second = [propose(client, experiment) for _ in range(2)]
    for proposal in (first, second):
        assert action(client, proposal, "approve").status_code == 200
    remote = Event()
    finish = Event()

    def wait_in_flagsmith():
        remote.set()
        assert finish.wait(5)

    transport.on_patch = wait_in_flagsmith
    with ThreadPoolExecutor() as executor:
        ongoing = executor.submit(action, client, first, "apply")
        try:
            assert remote.wait(5)
            assert action(client, first, "apply").status_code == 409
            blocked = action(client, second, "apply")
            assert blocked.json()["detail"]["code"] == "release_write_locked"
        finally:
            finish.set()
        assert ongoing.result(timeout=5).status_code == 200
    assert transport.patches == ["candidate"]


def test_unknown_proposal_and_operator_key(workflow):
    client, transport, _, _ = workflow
    assert (
        client.get(
            f"{BASE}/audit", headers={"X-ModelShift-Operator": "wrong"}
        ).status_code
        == 401
    )
    assert action(client, {"id": str(uuid4())}, "apply").status_code == 404
    assert transport.patches == []


def test_operator_responses_are_not_cacheable(workflow):
    client, _, _, _ = workflow
    assert (
        client.get(f"{BASE}/state", headers=HEADERS).headers["cache-control"]
        == "no-store"
    )
    assert client.get(f"{BASE}/audit").headers["cache-control"] == "no-store"


def test_demo_environment_must_be_separate(workflow, monkeypatch):
    client, transport, experiment, _ = workflow
    proposal = propose(client, experiment)
    assert action(client, proposal, "approve").status_code == 200
    monkeypatch.setenv("FLAGSMITH_SDK_ENVIRONMENT_KEY", "demo")
    response = action(client, proposal, "apply")
    assert response.json()["detail"]["code"] == "release_environment_conflict"
    assert transport.patches == []
