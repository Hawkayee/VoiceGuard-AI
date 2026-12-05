import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from examples.audit_demo import demo_service
from src.api.app import Credential, create_app
from src.settings import Settings
from src.storage.sqlite_store import SQLiteStore


@pytest.fixture
def dashboard(tmp_path):
    tokens = {role: secrets.token_urlsafe(32) for role in ("admin", "reviewer", "ingest")}
    credentials = tuple(Credential(token, "tenant_demo", role, role) for role, token in tokens.items())
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "dash.sqlite3"), credentials=credentials,
                     settings=Settings(environment="test"), demo_mode=True)
    with TestClient(app) as client:
        yield client, tokens


def auth(tokens, role):
    return {"Authorization": "Bearer " + tokens[role]}


def test_dashboard_roles_and_saved_benchmarks(dashboard):
    client, tokens = dashboard
    assert client.get("/v1/session").status_code == 401
    assert client.get("/v1/session", headers=auth(tokens, "reviewer")).json()["role"] == "reviewer"
    assert client.get("/v1/benchmarks", headers=auth(tokens, "ingest")).status_code == 403
    runs = client.get("/v1/benchmarks", headers=auth(tokens, "reviewer")).json()["runs"]
    assert runs["distinct_100k"]["summary"]["completed"] == 100000
    assert "dependencies" not in runs["distinct_100k"]["environment"]
    assert client.get("/v1/demo/options", headers=auth(tokens, "reviewer")).status_code == 403


@pytest.mark.parametrize("scenario,expected", [("baseline", "COMPLIANT"), ("consent_revoked", "VIOLATION"), ("threatening", "REVIEW_REQUIRED")])
def test_demo_produces_real_reports(dashboard, scenario, expected):
    client, tokens = dashboard
    response = client.post("/v1/demo/run", headers=auth(tokens, "admin"), json={"count": 1, "seed": 4, "profile": "normal", "scenario": scenario})
    assert response.status_code == 200
    result = response.json()
    assert result["accepted"] == 1
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = client.get("/v1/jobs/" + result["job_ids"][0], headers=auth(tokens, "admin")).json()
        if job["state"] == "COMPLETED":
            report = client.get("/v1/audits/" + job["audit_id"], headers=auth(tokens, "admin")).json()
            assert report["status"] == expected
            assert report["speech_coverage"] in {"VERIFIED_NO_SPEECH", "VERIFIED_TRANSCRIPT"}
            return
        time.sleep(.02)
    pytest.fail("synthetic job did not finish")


def test_demo_limits_and_default_off(dashboard, tmp_path):
    client, tokens = dashboard
    for body in ({"count": 21, "seed": 1}, {"count": 1, "seed": 1, "scenario": "../../bad"}, {"count": 1, "seed": 1, "clock": "2020"}):
        assert client.post("/v1/demo/run", headers=auth(tokens, "admin"), json=body).status_code == 422
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "off.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "a", "admin"),), settings=Settings(environment="test"))
    with TestClient(app) as off:
        assert off.post("/v1/demo/run", headers={"Authorization": "Bearer " + token}, json={"count": 1, "seed": 1}).status_code == 404


def test_demo_concurrency_is_bounded(dashboard, monkeypatch):
    client, tokens = dashboard
    pool = client.app.state.pool
    original = pool.submit
    entered, release = threading.Event(), threading.Event()
    def delayed(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)
    monkeypatch.setattr(pool, "submit", delayed)
    body = {"count": 1, "seed": 4, "profile": "normal", "scenario": "baseline"}
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(client.post, "/v1/demo/run", headers=auth(tokens, "admin"), json=body)
        try:
            assert entered.wait(5)
            assert client.post("/v1/demo/run", headers=auth(tokens, "admin"), json=body).status_code == 429
        finally:
            release.set()
        assert first.result(timeout=10).json()["accepted"] == 1


def test_demo_rejects_other_tenant(tmp_path):
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "tenant.sqlite3"),
                     credentials=(Credential(token, "other_tenant", "other", "admin"),),
                     settings=Settings(environment="test"), demo_mode=True)
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/v1/demo/options", headers=headers).status_code == 403
        assert client.post("/v1/demo/run", headers=headers, json={"count": 1, "seed": 1}).status_code == 403
