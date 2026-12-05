import json
import secrets
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from examples.audit_demo import BASE, demo_service, make_envelope, _sign, attach_speech_capture
from examples.worker_demo import envelope
from src.api.app import Credential, create_app
from src.invariants.engine import completion_digest
from src.models.contracts import CallAuditEvent
from src.settings import Settings
from src.storage.sqlite_store import SQLiteStore


def unique_scenario(scenario, suffix):
    data = json.loads(make_envelope(scenario, call_id=f"case_{suffix}"))
    items = []
    for event in data["submission"]["events"]:
        event["event_id"] = f"case_{suffix}_{event['sequence']}"
        if event["event_type"] == "call_ended":
            event["payload"]["completion"]["events_sha256"] = completion_digest(tuple(items))
        signed = _sign(CallAuditEvent.model_validate(event))
        items.append(attach_speech_capture(signed, tuple(items)) if event["event_type"] == "call_ended" else signed)
    data["submission"]["events"] = [item.event.model_dump(mode="json") for item in items]
    data["attestations"] = [item.attestation.model_dump(mode="json") for item in items]
    return json.dumps(data)


@pytest.fixture
def api(tmp_path):
    tokens = {role: secrets.token_urlsafe(32) for role in ("ingest", "reviewer", "admin", "other", "other_ingest")}
    creds = tuple(Credential(token, "other_tenant" if role.startswith("other") else "tenant_demo", role, "reviewer" if role == "other" else "ingest" if role == "other_ingest" else role) for role, token in tokens.items())
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "api.sqlite3"), credentials=creds,
                     settings=Settings(environment="test"), clock=lambda: BASE + timedelta(hours=1), workers=2, capacity=10)
    with TestClient(app) as client:
        yield client, tokens, app


def headers(tokens, role):
    return {"Authorization": "Bearer " + tokens[role], "Content-Type": "application/json"}


def completed(client, token, raw):
    response = client.post("/v1/calls", content=raw, headers=headers(token, "ingest"))
    assert response.status_code == 202, response.text
    job = response.json()["job_id"]
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        result = client.get(f"/v1/jobs/{job}", headers=headers(token, "ingest")).json()
        if result["state"] in {"COMPLETED", "FAILED"}:
            assert result["state"] == "COMPLETED", result
            return job, result["audit_id"]
        time.sleep(.02)
    pytest.fail("job did not finish")


def test_health_auth_roles_and_openapi(api):
    client, tokens, app = api
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    assert client.get("/docs").status_code == 200
    assert "/v1/calls" in client.get("/openapi.json").json()["paths"]
    assert client.get("/v1/audits").status_code == 401
    assert client.get("/v1/audits", headers=headers(tokens, "ingest")).status_code == 403
    assert client.get("/metrics", headers=headers(tokens, "reviewer")).status_code == 403
    assert client.get("/openapi.json").json()["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_submission_duplicate_retrieval_and_tenant_isolation(api):
    client, tokens, _ = api
    raw = envelope(1)
    job, audit_id = completed(client, tokens, raw)
    assert client.post("/v1/calls", content=raw, headers=headers(tokens, "ingest")).json()["job_id"] == job
    assert client.get(f"/v1/jobs/{job}", headers=headers(tokens, "other")).status_code == 404
    assert client.get(f"/v1/audits/{audit_id}", headers=headers(tokens, "other")).status_code == 404
    report = client.get(f"/v1/audits/{audit_id}", headers=headers(tokens, "reviewer"))
    assert report.status_code == 200 and report.json()["status"] == "COMPLIANT"
    assert client.post("/v1/calls", content=raw, headers=headers(tokens, "other_ingest")).status_code == 403
    assert client.get("/metrics", headers=headers(tokens, "admin")).json()["persistent"]["accepted_jobs"] == 1


def test_invalid_duplicate_json_oversize_and_batch(api):
    client, tokens, _ = api
    h = headers(tokens, "ingest")
    assert client.post("/v1/calls", content=b'{"submission":{},"submission":{},"attestations":[]}', headers=h).status_code == 422
    assert client.post("/v1/calls", content=b"x" * 1_100_000, headers=h).status_code == 413
    assert client.post("/v1/calls", content="{}", headers=h).status_code == 422
    assert client.post("/v1/calls/batch", content='{"submissions":[],"submissions":[]}', headers=h).status_code == 400
    assert client.post("/v1/calls/batch", content=json.dumps({"submissions": [{}] * 11}), headers=h).status_code == 422
    body = {"submissions": [json.loads(envelope(2)), {}]}
    response = client.post("/v1/calls/batch", content=json.dumps(body), headers=h)
    assert response.status_code == 207
    assert [x["status"] for x in response.json()["items"]] == [202, 422]


def test_violation_review_pagination_redaction_and_unknown(api):
    client, tokens, _ = api
    _, violation = completed(client, tokens, unique_scenario("violation", "v"))
    _, suspicious = completed(client, tokens, unique_scenario("suspicious", "s"))
    reader = headers(tokens, "reviewer")
    first = client.get("/v1/audits?limit=1", headers=reader).json()
    assert len(first["items"]) == 1 and first["next_offset"] == 1
    assert len(client.get("/v1/audits?limit=1&offset=1", headers=reader).json()["items"]) == 1
    assert client.get("/v1/audits?verdict=VIOLATION", headers=reader).json()["items"][0]["audit_id"] == violation
    assert client.get("/v1/violations", headers=reader).json()["items"]
    report = client.get(f"/v1/audits/{suspicious}", headers=reader)
    assert report.json()["status"] == "REVIEW_REQUIRED" and "idiot" not in report.text.lower()
    assert any(item["outcome"] in {"UNKNOWN", "REVIEW"} for item in report.json()["policy_coverage"])
    assert client.get("/v1/review-queue", headers=reader).json()["items"]
    assert client.get(f"/v1/audits/{violation}/evidence", headers=reader).status_code == 200
    assert client.post(f"/v1/audits/{violation}/reviews", json={"decision": "dismissed"}, headers=headers(tokens, "ingest")).status_code == 403
    assert client.post(f"/v1/audits/{violation}/reviews", json={"decision": "dismissed"}, headers=reader).status_code == 201
    assert client.get(f"/v1/audits/{violation}", headers=reader).json()["status"] == "VIOLATION"
    assert client.get(f"/v1/audits/{violation}/reviews", headers=reader).json()["reviews"][0]["reviewer"] == "reviewer"
    policy = client.get("/v1/policies/active", headers=reader).json()
    assert client.get(f"/v1/policies/{policy['policy_id']}/versions/{policy['version']}", headers=reader).status_code == 200
    assert len(client.get(f"/v1/audits?policy_id={policy['policy_id']}", headers=reader).json()["items"]) == 2
    assert not client.get("/v1/audits?since=2100-01-01T00:00:00Z", headers=reader).json()["items"]
    assert client.get("/v1/audits?since=2100-01-01T00:00:00", headers=reader).status_code == 422


def test_backpressure_and_worker_failure(tmp_path, monkeypatch):
    import threading
    from src.audit.service import AuditService
    entered, release = threading.Event(), threading.Event()
    def broken(self, raw, **kwargs):
        entered.set()
        assert release.wait(5)
        raise RuntimeError("injected worker failure")
    monkeypatch.setattr(AuditService, "run", broken)
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "bounded.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "admin", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: BASE + timedelta(hours=1), capacity=1)
    app.state.pool.max_attempts = 1
    with TestClient(app) as client:
        h = {"Authorization": "Bearer " + token}
        first = client.post("/v1/calls", content=envelope(31), headers=h)
        assert first.status_code == 202 and entered.wait(5)
        assert client.post("/v1/calls", content=envelope(32), headers=h).status_code == 429
        release.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get("/v1/jobs/" + first.json()["job_id"], headers=h).json()
            if status["state"] == "FAILED":
                break
            time.sleep(.02)
        assert status["state"] == "FAILED"
        assert client.get("/metrics", headers=h).json()["persistent"]["failed_jobs"] == 1


def test_restart_recovers_persisted_work(tmp_path):
    token = secrets.token_urlsafe(32)
    creds = (Credential(token, "tenant_demo", "admin", "admin"),)
    path = tmp_path / "restart.sqlite3"
    config = dict(service=demo_service(), credentials=creds, settings=Settings(environment="test"), clock=lambda: BASE + timedelta(hours=1))
    first = create_app(store=SQLiteStore(path), **config)
    job = first.state.pool.submit(envelope(44), clock=BASE + timedelta(hours=1))
    second = create_app(store=SQLiteStore(path), **config)
    with TestClient(second) as client:
        h = {"Authorization": "Bearer " + token}
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get("/v1/jobs/" + job, headers=h).json()
            if status["state"] == "COMPLETED":
                break
            time.sleep(.02)
        assert status["state"] == "COMPLETED"
        assert client.get("/v1/audits/" + status["audit_id"], headers=h).status_code == 200
    assert not second.state.ready
    assert all(not thread.is_alive() for thread in second.state.pool._threads)


def test_violation_preserved_when_semantic_stage_fails(tmp_path):
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(detectors=False), store=SQLiteStore(tmp_path / "failure.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "admin", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: BASE + timedelta(hours=1))
    with TestClient(app) as client:
        tokens = {"ingest": token, "reviewer": token}
        _, audit_id = completed(client, tokens, unique_scenario("violation_with_failure", "both"))
        result = client.get("/v1/audits/" + audit_id, headers=headers(tokens, "reviewer")).json()
        assert result["status"] == "VIOLATION"


def test_configuration_fails_closed(tmp_path):
    store = SQLiteStore(tmp_path / "config.sqlite3")
    with pytest.raises(ValueError, match="credentials required"):
        create_app(service=demo_service(), store=store, credentials=(), settings=Settings(environment="test"))
    cred = Credential(secrets.token_urlsafe(32), "tenant_demo", "client", "ingest")
    with pytest.raises(ValueError, match="Production"):
        create_app(service=demo_service(), store=store, credentials=(cred,), settings=Settings(environment="production"))
    with pytest.raises(ValueError, match="Injected clock"):
        create_app(service=demo_service(), store=store, credentials=(cred,), settings=Settings(environment="development"), clock=lambda: BASE)


def test_metrics_excludes_legacy_synchronous_reports(api):
    from src.storage.persistent_audit import PersistentAuditService
    client, tokens, app = api
    PersistentAuditService(demo_service(), app.state.store).run(envelope(80), clock=BASE + timedelta(hours=1))
    completed(client, tokens, envelope(81))
    metrics = client.get("/metrics", headers=headers(tokens, "admin")).json()["persistent"]
    assert metrics["accepted_jobs"] == 1
    assert metrics["completed_audits"] == 1
    assert sum(metrics["verdicts"].values()) == 1


def test_worker_does_not_claim_or_recover_other_tenant_jobs(api):
    from src.policies.compiler import compile_policy
    client, tokens, app = api
    data = json.loads(demo_service()._registry.snapshot().canonical_json)
    data["tenant_id"] = "other_tenant"
    policy = compile_policy(json.dumps(data))
    job, _ = app.state.store.begin("other_tenant", "other_call", "hash", policy, envelope="{}", capacity=10)
    time.sleep(.2)
    with app.state.store.connection() as db:
        assert tuple(db.execute("SELECT state,attempt FROM jobs WHERE job_id=?", (job,)).fetchone()) == ("PENDING", 0)
    app.state.store.claim(job, "other-worker", lease_seconds=1, now=time.time() - 2)
    time.sleep(.2)
    with app.state.store.connection() as db:
        assert db.execute("SELECT state FROM jobs WHERE job_id=?", (job,)).fetchone()[0] == "PROCESSING"
