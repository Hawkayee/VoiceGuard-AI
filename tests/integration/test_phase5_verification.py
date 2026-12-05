"""Adversarial tests against the real local audit and persistence paths."""
import json
import hashlib
import hmac
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta

import pytest
from hypothesis import given, settings, strategies as st

from examples.audit_demo import BASE, DEMO_KEY, demo_service
from fastapi.testclient import TestClient
from src.api.app import Credential, create_app
from src.audit.service import AuditService, _signed_input
from src.decisions.aggregate import Decision
from src.invariants.authentication import Attestation, EvidenceStatus, canonical_attestation
from src.invariants.replay import InMemoryReplayStore
from src.models.contracts import CallAuditEvent
from src.settings import Settings
from src.storage.sqlite_store import ConflictError, SQLiteStore, StorageError
from src.workers.pool import WorkerPool
from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator
from src.workloads.runner import WorkloadRunner


def test_failed_workload_exposes_partial_diagnostics():
    generator = WorkloadGenerator(1, namespace="phase5", weights={"baseline": 1})
    item = next(iter(generator))
    def broken():
        yield item
        raise RuntimeError("injected failure")
    runner = WorkloadRunner(mode="direct")
    with pytest.raises(RuntimeError, match="injected failure"):
        runner.run(broken())
    assert runner.last_summary.completed == 1
    assert runner.last_summary.unique_accepted == 1
    assert runner.last_summary.dataset_sha256


def test_semantic_benchmark_review_rate_is_measured_not_constant():
    from benchmarks.semantic_evaluate import metrics
    assert metrics([])["review_rate"] is None
    assert metrics([(True, False, True), (False, True, False)])["review_rate"] == .5


def test_failed_cli_saves_partial_summary(tmp_path, monkeypatch, capsys):
    import sys
    from src.workloads.cli import main
    original = WorkloadGenerator.__iter__
    def broken(self):
        yield next(original(self))
        raise RuntimeError("sensitive injected detail")
    monkeypatch.setattr(WorkloadGenerator, "__iter__", broken)
    monkeypatch.setattr(sys, "argv", ["workload", "--mode", "direct", "--size", "2", "--namespace", "failedtest", "--weights", '{"baseline":1}', "--output-dir", str(tmp_path)])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 1
    output = (tmp_path / "workload-failedtest.json").read_text(encoding="utf-8")
    data = json.loads(output)
    assert data["status"] == "failed" and data["failure_type"] == "RuntimeError"
    assert data["completed"] == 1 and not data["fingerprint_complete"]
    assert "sensitive injected detail" not in output


@pytest.mark.parametrize("scenario", ["forged_signature", "replay", "missing_events", "incomplete_manifest", "conflicting_evidence", "expired_evidence", "missing_escalation", "threatening", "prompt_injection", "unicode_obfuscation", "ambiguous", "negated", "quoted"])
def test_adversarial_history_never_compliant(scenario):
    item = WorkloadGenerator(1, namespace="adversary").make(0, scenario)
    report = demo_service().run(item.envelope, clock=EVALUATION_CLOCK)
    assert report.status != "COMPLIANT"


def _resign_first(raw, **changes):
    data = json.loads(raw)
    event = CallAuditEvent.model_validate(data["submission"]["events"][0])
    values = data["attestations"][0] | changes
    attestation = Attestation.model_validate(values)
    values["signature"] = hmac.new(DEMO_KEY, canonical_attestation(event, attestation), hashlib.sha256).hexdigest()
    data["attestations"][0] = values
    return json.dumps(data)


@pytest.mark.parametrize("changes,expected", [({"subject": "unapproved_subject"}, EvidenceStatus.UNAUTHORIZED), ({"scope": "wrong_scope"}, EvidenceStatus.UNAUTHORIZED), ({"tenant_id": "other_tenant"}, EvidenceStatus.INVALID)])
def test_correctly_signed_but_unauthorized_evidence_is_rejected(changes, expected):
    raw = WorkloadGenerator(1, namespace="scope").make(0, "baseline").envelope
    tampered = _resign_first(raw, **changes)
    item = _signed_input(tampered)[0]
    service = demo_service()
    assert service._verifier.verify(item.event, item.attestation, clock=EVALUATION_CLOCK).status == expected
    assert service.run(tampered, clock=EVALUATION_CLOCK).status != "COMPLIANT"


@settings(max_examples=40, deadline=None)
@given(st.text(alphabet="0123456789abcdef", min_size=64, max_size=64))
def test_property_forged_signatures_never_pass(signature):
    raw = WorkloadGenerator(1, namespace="prop").make(0, "baseline").envelope
    data = json.loads(raw)
    if signature == data["attestations"][0]["signature"]:
        return
    data["attestations"][0]["signature"] = signature
    report = demo_service().run(json.dumps(data), clock=EVALUATION_CLOCK)
    assert report.status != "COMPLIANT" and not report.complete


@settings(max_examples=25, deadline=None)
@given(st.text(alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd")), min_size=1, max_size=80))
def test_property_semantic_uncertainty_never_becomes_compliant(text):
    from examples.audit_demo import _event, _sign
    from src.invariants.engine import completion_digest
    signed = [_sign(_event(1, "call_started", {}, call_id="semantic_property")),
              _sign(_event(2, "transcript_final", {"speaker": "agent", "text": text}, call_id="semantic_property"))]
    manifest = {"preceding_event_count": 2, "sources": [{"source_id": "synthetic_source", "event_count": 2}], "events_sha256": completion_digest(tuple(signed))}
    signed.append(_sign(_event(3, "call_ended", {"completion": manifest}, call_id="semantic_property")))
    raw = json.dumps({"submission": {"schema_version": "CallAuditSubmission.v1", "submission_id": "semantic_property", "tenant_id": "tenant_demo", "submitted_at": EVALUATION_CLOCK.isoformat(), "events": [x.event.model_dump(mode="json") for x in signed]}, "attestations": [x.attestation.model_dump(mode="json") for x in signed]})
    report = demo_service().run(raw, clock=EVALUATION_CLOCK)
    assert report.status != "COMPLIANT"


def test_mutation_allowing_unknown_is_caught(monkeypatch):
    import src.audit.service as audit_module
    raw = WorkloadGenerator(1, namespace="mutation").make(0, "ambiguous").envelope
    def invariant():
        assert demo_service().run(raw, clock=EVALUATION_CLOCK).status != "COMPLIANT"
    invariant()
    with monkeypatch.context() as mutation:
        mutation.setattr(audit_module, "aggregate", lambda *args, **kwargs: Decision.COMPLIANT)
        with pytest.raises(AssertionError):
            invariant()
    invariant()


def test_detector_unavailable_and_disabled_policy_fail_closed():
    from src.policies.compiler import compile_policy
    from src.policies.registry import PolicyRegistry
    from examples.audit_demo import SNAPSHOT
    item = WorkloadGenerator(1, namespace="detector").make(0, "ambiguous")
    assert demo_service(detectors=False).run(item.envelope, clock=EVALUATION_CLOCK).status == "REVIEW_REQUIRED"
    data = json.loads(SNAPSHOT.canonical_json)
    data["rules"][0]["enabled"] = False
    snapshot = compile_policy(json.dumps(data))
    service = demo_service()
    staged = AuditService(PolicyRegistry(snapshot), service._verifier, InMemoryReplayStore(), service._required_sources, service._detectors)
    assert staged.run(item.envelope, clock=EVALUATION_CLOCK).status != "COMPLIANT"


def test_conflicting_concurrent_submissions_preserve_one_input(tmp_path):
    store = SQLiteStore(tmp_path / "race.sqlite3")
    pool = WorkerPool(demo_service(), store)
    raw = WorkloadGenerator(1, namespace="racing").make(0, "baseline").envelope
    changed = json.loads(raw)
    changed["submission"]["submitted_at"] = (BASE + timedelta(minutes=1)).isoformat()
    def submit(value):
        try:
            return pool.submit(value, clock=EVALUATION_CLOCK)
        except ConflictError:
            return None
    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(submit, (raw, json.dumps(changed))))
    assert sum(value is not None for value in outcomes) == 1
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM job_inputs").fetchone()[0] == 1


def test_report_failure_rolls_back_replay_and_event_reservations(tmp_path):
    from src.audit.service import _signed_input
    from examples.audit_demo import SNAPSHOT
    store = SQLiteStore(tmp_path / "rollback.sqlite3")
    raw = WorkloadGenerator(1, namespace="rollback").make(0, "baseline").envelope
    report = replace(demo_service().run(raw, clock=EVALUATION_CLOCK), audit_trail_ref="rollback_trace")
    job, _ = store.begin("tenant_demo", report.call_id, "hash", SNAPSHOT)
    token = store.claim(job, "worker")
    with store.transaction() as db:
        db.execute("CREATE TRIGGER injected_failure BEFORE INSERT ON reports BEGIN SELECT RAISE(ABORT,'injected'); END")
    with pytest.raises(StorageError):
        store.finish(job, "worker", token, report, _signed_input(raw))
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM event_refs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0
        assert db.execute("SELECT state FROM jobs WHERE job_id=?", (job,)).fetchone()[0] == "PROCESSING"


def test_frozen_challenge_is_separate_and_fail_closed():
    from benchmarks.semantic_challenge import PATH, FROZEN_SHA256, run
    from pathlib import Path
    assert hashlib.sha256(PATH.read_bytes()).hexdigest() == FROZEN_SHA256
    challenge = json.loads(PATH.read_text(encoding="utf-8"))
    previous = json.loads(Path("datasets/semantic_test.json").read_text(encoding="utf-8")) + json.loads(Path("datasets/semantic_validation.json").read_text(encoding="utf-8"))
    normalize = lambda text: " ".join(text.casefold().split())
    assert not ({normalize(row["text"]) for row in challenge} & {normalize(row["text"]) for row in previous})
    result = run()
    assert result["count"] == 30
    assert result["audit_verdicts"] == {"REVIEW_REQUIRED": 30}
    assert all(item["unknown_coverage_rate"] == 1 for item in result["candidate_detectors"].values())


def test_sensitive_identifier_is_not_exposed_by_job_or_report(tmp_path):
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "sensitive.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "reviewer", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK)
    synthetic_sensitive = "4111111111111111"
    raw = WorkloadGenerator(1, namespace=synthetic_sensitive).make(0, "ambiguous").envelope
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        response = client.post("/v1/calls", content=raw, headers=headers)
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            response = client.get("/v1/jobs/" + job_id, headers=headers)
            if response.json()["state"] == "COMPLETED":
                break
            time.sleep(.02)
        assert response.json()["state"] == "COMPLETED"
        assert synthetic_sensitive not in response.text
        audit_id = response.json()["audit_id"]
        assert synthetic_sensitive not in client.get("/v1/audits/" + audit_id, headers=headers).text
        assert synthetic_sensitive not in client.get("/v1/audits", headers=headers).text
        assert synthetic_sensitive not in client.get("/v1/audits/" + audit_id + "/evidence", headers=headers).text


def test_identifier_redaction_consistent_across_violation_and_evidence(tmp_path):
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "refs.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "reviewer", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK)
    secret = "4111111111111111"
    raw = WorkloadGenerator(1, namespace=secret).make(0, "consent_revoked").envelope
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        job = client.post("/v1/calls", content=raw, headers=headers).json()["job_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get("/v1/jobs/" + job, headers=headers).json()
            if status["state"] == "COMPLETED":
                break
            time.sleep(.02)
        report = client.get("/v1/audits/" + status["audit_id"], headers=headers).json()
        violations = client.get("/v1/violations", headers=headers).json()
        evidence = client.get("/v1/audits/" + status["audit_id"] + "/evidence", headers=headers).json()
        assert secret not in json.dumps([status, report, violations, evidence])
        assert status["call_id"] == report["call_id"]
        findings = {item["event_id"] for item in report["findings"]}
        assert all(item["event_id"] in findings for item in violations["items"])
        cited = {event for finding in report["findings"] for event in (finding["evidence_event_ids"] or [])}
        assert all(item["event_id"] in cited for item in evidence["references"])


def _rewrite_selector(raw, fingerprint):
    from examples.audit_demo import _sign, attach_speech_capture
    from src.invariants.engine import completion_digest
    data = json.loads(raw)
    data["submission"]["events"][0]["policy_selector"]["content_hash"] = fingerprint
    signed = []
    for event in data["submission"]["events"]:
        if event["event_type"] == "call_ended":
            event["payload"]["completion"]["events_sha256"] = completion_digest(tuple(signed))
        item = _sign(CallAuditEvent.model_validate(event))
        signed.append(attach_speech_capture(item, tuple(signed)) if event["event_type"] == "call_ended" else item)
    data["submission"]["events"] = [item.event.model_dump(mode="json") for item in signed]
    data["attestations"] = [item.attestation.model_dump(mode="json") for item in signed]
    return json.dumps(data)


def _resign_events(data):
    from examples.audit_demo import _sign, attach_speech_capture
    from src.invariants.engine import completion_digest
    signed = []
    for event in data["submission"]["events"]:
        if event["event_type"] == "call_ended":
            event["payload"]["completion"]["events_sha256"] = completion_digest(tuple(signed))
        item = _sign(CallAuditEvent.model_validate(event))
        signed.append(attach_speech_capture(item, tuple(signed)) if event["event_type"] == "call_ended" else item)
    data["submission"]["events"] = [item.event.model_dump(mode="json") for item in signed]
    data["attestations"] = [item.attestation.model_dump(mode="json") for item in signed]
    return json.dumps(data)


def test_expired_signed_financial_authorization_is_not_accepted_as_current():
    raw = WorkloadGenerator(1, namespace="expiredfinance").make(0, "authorized_financial").envelope
    data = json.loads(raw)
    for event in data["submission"]["events"]:
        action = event["payload"].get("action", {})
        if action.get("kind") == "financial_authorization":
            action["expires_at"] = (BASE + timedelta(seconds=4)).isoformat()
    report = demo_service().run(_resign_events(data), clock=EVALUATION_CLOCK)
    assert report.status != "COMPLIANT"
    assert any(f["rule_id"] == "FINANCE-001" and f["finding_type"] == "EVIDENCE_EXPIRED_OR_STALE" for f in report.findings)


def test_authenticated_tampered_policy_fingerprint_cannot_pass():
    raw = WorkloadGenerator(1, namespace="policy").make(0, "baseline").envelope
    tampered = _rewrite_selector(raw, "sha256:" + "0" * 64)
    report = demo_service().run(tampered, clock=EVALUATION_CLOCK)
    assert not report.complete and report.status == "REVIEW_REQUIRED"


def test_disabled_rule_with_valid_snapshot_and_manifest_cannot_pass():
    from src.policies.compiler import compile_policy
    from src.policies.registry import PolicyRegistry
    from examples.audit_demo import SNAPSHOT
    data = json.loads(SNAPSHOT.canonical_json)
    data["rules"][0]["enabled"] = False
    snapshot = compile_policy(json.dumps(data))
    raw = _rewrite_selector(WorkloadGenerator(1, namespace="disabled").make(0, "baseline").envelope, snapshot.fingerprint)
    service = demo_service()
    staged = AuditService(PolicyRegistry(snapshot), service._verifier, InMemoryReplayStore(), service._required_sources, service._detectors)
    report = staged.run(raw, clock=EVALUATION_CLOCK)
    assert report.complete and report.status == "REVIEW_REQUIRED"
    assert any(f["finding_type"] == "DISABLED_POLICY" for f in report.findings)


def test_reordered_signed_history_is_rejected():
    from src.errors import ValidationError
    raw = WorkloadGenerator(1, namespace="order").make(0, "valid_consent").envelope
    data = json.loads(raw)
    data["submission"]["events"][0], data["submission"]["events"][1] = data["submission"]["events"][1], data["submission"]["events"][0]
    with pytest.raises(ValidationError):
        demo_service().run(json.dumps(data), clock=EVALUATION_CLOCK)


def test_api_tenant_filter_mutation_is_caught(tmp_path, monkeypatch):
    token_a, token_b = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    store = SQLiteStore(tmp_path / "isolation.sqlite3")
    creds = (Credential(token_a, "tenant_demo", "a", "admin"), Credential(token_b, "another", "b", "reviewer"))
    app = create_app(service=demo_service(), store=store, credentials=creds,
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK)
    with TestClient(app) as client:
        headers_a, headers_b = {"Authorization": "Bearer " + token_a}, {"Authorization": "Bearer " + token_b}
        raw = WorkloadGenerator(1, namespace="mutationtenant").make(0, "baseline").envelope
        job = client.post("/v1/calls", content=raw, headers=headers_a).json()["job_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            status = client.get("/v1/jobs/" + job, headers=headers_a).json()
            if status["state"] == "COMPLETED":
                break
            time.sleep(.02)
        audit = status["audit_id"]
        def invariant():
            assert client.get("/v1/audits/" + audit, headers=headers_b).status_code == 404
        invariant()
        def insecure(_tenant, audit_id):
            with store.connection() as db:
                row = db.execute("SELECT report_json FROM reports WHERE audit_id=?", (audit_id,)).fetchone()
                return row[0] if row else None
        with monkeypatch.context() as mutation:
            mutation.setattr(store, "get_report_json", insecure)
            with pytest.raises(AssertionError):
                invariant()
        invariant()


def test_interrupted_process_lease_is_reclaimed(tmp_path):
    import subprocess
    import sys
    store = SQLiteStore(tmp_path / "crashed.sqlite3")
    pool = WorkerPool(demo_service(), store, lease_seconds=1)
    job = pool.submit(WorkloadGenerator(1, namespace="crash").make(0, "baseline").envelope, clock=EVALUATION_CLOCK)
    program = "import os,sys; from src.storage.sqlite_store import SQLiteStore; SQLiteStore(sys.argv[1]).claim(sys.argv[2], 'crashed', lease_seconds=1); os._exit(0)"
    process = subprocess.run([sys.executable, "-c", program, store.path, job], capture_output=True, timeout=15)
    assert process.returncode == 0, process.stderr
    pool.start()
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            with store.connection() as db:
                row = db.execute("SELECT state,attempt,lease_token FROM jobs WHERE job_id=?", (job,)).fetchone()
            if row[0] == "COMPLETED":
                break
            time.sleep(.05)
        assert tuple(row) == ("COMPLETED", 2, 2)
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM reports WHERE job_id=?", (job,)).fetchone()[0] == 1
    finally:
        assert pool.shutdown(timeout=5)


def test_expired_lease_cannot_commit_replay_or_report(tmp_path):
    from examples.audit_demo import SNAPSHOT
    store = SQLiteStore(tmp_path / "lease.sqlite3")
    raw = WorkloadGenerator(1, namespace="expiredlease").make(0, "baseline").envelope
    report = replace(demo_service().run(raw, clock=EVALUATION_CLOCK), audit_trail_ref="expired_trace")
    job, _ = store.begin("tenant_demo", report.call_id, "hash", SNAPSHOT)
    token = store.claim(job, "stale", lease_seconds=1, now=100.0)
    with pytest.raises(ConflictError):
        store.finish(job, "stale", token, report, _signed_input(raw), now=101.0)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0


def test_policy_change_during_evaluation_keeps_original_snapshot(tmp_path):
    import threading
    from src.semantic.detectors import LexicalDetector
    entered, release = threading.Event(), threading.Event()
    class PausingDetector:
        def __init__(self):
            self.inner = LexicalDetector()
            self.version, self.artifact_hash = self.inner.version, self.inner.artifact_hash
        def detect(self, *args, **kwargs):
            entered.set()
            assert release.wait(5)
            return self.inner.detect(*args, **kwargs)
    service = demo_service()
    service._detectors["lexical_v1"] = PausingDetector()
    original = service._registry.snapshot()
    store = SQLiteStore(tmp_path / "policy.sqlite3")
    pool = WorkerPool(service, store, workers=1).start()
    try:
        raw = WorkloadGenerator(1, namespace="snapshot").make(0, "ambiguous").envelope
        job = pool.submit(raw, clock=EVALUATION_CLOCK)
        assert entered.wait(5)
        changed = json.loads(original.canonical_json)
        changed["version"] = "1.0.1"
        service._registry.update(json.dumps(changed))
        release.set()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with store.connection() as db:
                row = db.execute("SELECT fingerprint FROM reports WHERE job_id=?", (job,)).fetchone()
            if row is not None:
                break
            time.sleep(.02)
        assert row is not None and row[0] == original.fingerprint
    finally:
        release.set()
        assert pool.shutdown(timeout=5)


def test_mutation_disabling_signature_verification_is_caught(monkeypatch):
    from src.invariants.authentication import EvidenceVerification, HmacEvidenceVerifier
    raw = WorkloadGenerator(1, namespace="mutationforge").make(0, "forged_signature").envelope
    def invariant():
        assert demo_service().run(raw, clock=EVALUATION_CLOCK).status != "COMPLIANT"
    invariant()
    original = HmacEvidenceVerifier.verify
    def insecure(self, event, attestation, *, clock):
        result = original(self, event, attestation, clock=clock)
        if result.status == EvidenceStatus.INVALID:
            return EvidenceVerification(EvidenceStatus.AUTHENTICATED, attestation.issuer, attestation.nonce,
                                        attestation.subject, attestation.scope, attestation.issued_at,
                                        attestation.expires_at, True)
        return result
    with monkeypatch.context() as mutation:
        mutation.setattr(HmacEvidenceVerifier, "verify", insecure)
        with pytest.raises(AssertionError):
            invariant()
    invariant()


def test_api_invalid_auth_input_limits_and_injection(tmp_path):
    token, other = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    store = SQLiteStore(tmp_path / "api_security.sqlite3")
    creds = (Credential(token, "tenant_demo", "ingest", "ingest"), Credential(other, "other", "other", "reviewer"))
    app = create_app(service=demo_service(), store=store, credentials=creds,
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK)
    with TestClient(app) as client:
        ingest = {"Authorization": "Bearer " + token}
        reviewer = {"Authorization": "Bearer " + other}
        assert client.get("/v1/jobs/anything").status_code == 401
        assert client.get("/v1/jobs/anything", headers={"Authorization": "Bearer " + "x" * 40}).status_code == 401
        assert client.post("/v1/audits/missing/reviews", json={"decision": "confirmed"}, headers=ingest).status_code == 403
        assert client.post("/v1/calls", content='{"submission":', headers=ingest).status_code == 422
        assert client.post("/v1/calls", content='{"submission":{},"submission":{},"attestations":[]}', headers=ingest).status_code == 422
        assert client.post("/v1/calls", content=b"x" * 1_000_001, headers=ingest).status_code == 413
        assert client.get("/v1/audits?limit=-1", headers=reviewer).status_code == 422
        assert client.get("/v1/jobs/%27%20OR%201%3D1--", headers=reviewer).status_code == 404
        assert client.get("/v1/audits/%27%20OR%201%3D1--", headers=reviewer).status_code == 404


def test_excessive_concurrent_api_submission_is_bounded(tmp_path, monkeypatch):
    import threading
    entered, release = threading.Event(), threading.Event()
    original = AuditService.run
    def blocked(self, raw, **kwargs):
        entered.set()
        assert release.wait(10)
        return original(self, raw, **kwargs)
    monkeypatch.setattr(AuditService, "run", blocked)
    token = secrets.token_urlsafe(32)
    store = SQLiteStore(tmp_path / "capacity.sqlite3")
    app = create_app(service=demo_service(), store=store,
                     credentials=(Credential(token, "tenant_demo", "operator", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK, workers=1, capacity=1)
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        try:
            first = client.post("/v1/calls", content=WorkloadGenerator(1, namespace="saturate").make(0, "baseline").envelope, headers=headers)
            assert first.status_code == 202 and entered.wait(5)
            def submit(index):
                raw = WorkloadGenerator(1, namespace="saturate").make(index, "baseline").envelope
                return client.post("/v1/calls", content=raw, headers=headers).status_code
            with ThreadPoolExecutor(max_workers=8) as executor:
                statuses = list(executor.map(submit, range(1, 17)))
            assert statuses == [429] * 16
            with store.connection() as db:
                assert db.execute("SELECT count(*) FROM job_inputs").fetchone()[0] == 1
        finally:
            release.set()


def test_worker_retry_exhaustion_has_no_completed_report(tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("injected failure")
    monkeypatch.setattr(AuditService, "run", broken)
    store = SQLiteStore(tmp_path / "retry.sqlite3")
    pool = WorkerPool(demo_service(), store, workers=1, max_attempts=2, retry_backoff=.01).start()
    try:
        raw = WorkloadGenerator(1, namespace="retry").make(0, "baseline").envelope
        job = pool.submit(raw, clock=EVALUATION_CLOCK)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            with store.connection() as db:
                row = db.execute("SELECT state,attempt FROM jobs WHERE job_id=?", (job,)).fetchone()
            if row[0] == "FAILED":
                break
            time.sleep(.02)
        assert tuple(row) == ("FAILED", 2)
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0
    finally:
        assert pool.shutdown(timeout=5)


def test_graceful_shutdown_waits_for_active_work(tmp_path, monkeypatch):
    import threading
    entered, release = threading.Event(), threading.Event()
    original = AuditService.run
    def paused(self, raw, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(self, raw, **kwargs)
    monkeypatch.setattr(AuditService, "run", paused)
    store = SQLiteStore(tmp_path / "shutdown.sqlite3")
    pool = WorkerPool(demo_service(), store, workers=1).start()
    try:
        job = pool.submit(WorkloadGenerator(1, namespace="shutdown").make(0, "baseline").envelope, clock=EVALUATION_CLOCK)
        assert entered.wait(5)
        assert not pool.shutdown(timeout=.01)
        release.set()
        assert pool.shutdown(timeout=5)
        with store.connection() as db:
            assert db.execute("SELECT state FROM jobs WHERE job_id=?", (job,)).fetchone()[0] == "COMPLETED"
    finally:
        release.set()
        pool.shutdown(timeout=5)


@pytest.mark.parametrize("profile", ["normal", "adversarial", "duplicate-replay", "violation-heavy"])
def test_workload_profiles_reconcile_accepted_jobs(tmp_path, profile):
    store = SQLiteStore(tmp_path / "profile.sqlite3")
    pool = WorkerPool(demo_service(), store, workers=2, capacity=4).start()
    generator = WorkloadGenerator(20, seed=57, namespace="profile", profile=profile)
    try:
        summary = WorkloadRunner(mode="worker", store=store, pool=pool, concurrency=4).run(generator)
        assert summary.submission_attempts == 20 + summary.backpressure_retries
        assert summary.unique_accepted + summary.duplicate_submissions + summary.rejected + summary.unresolved_submissions == 20
        assert summary.unique_accepted == summary.completed + summary.failed + summary.pending
        assert summary.mismatches == 0
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM job_inputs").fetchone()[0] == summary.unique_accepted
    finally:
        assert pool.shutdown(timeout=5)
