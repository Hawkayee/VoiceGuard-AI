"""Regression checks for trusted speech-capture coverage."""
import hashlib
import hmac
import json
import secrets
import time

import pytest
from fastapi.testclient import TestClient

from examples.audit_demo import BASE, CAPTURE_KEY, DEMO_KEY, _sign, attach_speech_capture, demo_service, make_envelope
from src.api.app import Credential, create_app
from src.audit.service import _signed_input
from src.invariants.authentication import canonical_attestation, canonical_speech_capture
from src.invariants.engine import completion_digest
from src.models.contracts import CallAuditEvent, SpeechCaptureAttestation
from src.settings import Settings
from src.storage.persistent_audit import PersistentAuditService
from src.storage.sqlite_store import SQLiteStore


def test_legacy_start_end_history_requires_review():
    """A signed completion manifest alone does not establish speech coverage."""
    report = demo_service().run(make_envelope("passing", capture=False), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED"
    assert report.speech_coverage == "UNVERIFIED"
    assert any(f["finding_type"] == "SPEECH_COVERAGE_UNVERIFIED" for f in report.findings)
    assert all(c.outcome == "UNKNOWN" for c in report.policy_coverage if c.policy_id.startswith("SEM-"))


def _rebuild(raw, capture=None, *, key=None):
    """Re-sign the call-end event while optionally signing a capture claim."""
    data = json.loads(raw)
    history = _signed_input(raw)
    end = history[-1]
    manifest = end.event.payload.completion
    if capture is not None:
        claim = SpeechCaptureAttestation.model_validate(capture)
        if key is not None:
            signature = hmac.new(key, canonical_speech_capture(end.event, end.attestation, claim, manifest.events_sha256), hashlib.sha256).hexdigest()
            claim = claim.model_copy(update={"signature": signature})
        manifest = manifest.model_copy(update={"speech_capture": claim})
    else:
        manifest = manifest.model_copy(update={"speech_capture": None})
    event = end.event.model_copy(update={"payload": end.event.payload.model_copy(update={"completion": manifest})})
    signature = hmac.new(DEMO_KEY, canonical_attestation(event, end.attestation), hashlib.sha256).hexdigest()
    att = end.attestation.model_copy(update={"signature": signature})
    data["submission"]["events"][-1] = event.model_dump(mode="json")
    data["attestations"][-1] = att.model_dump(mode="json")
    return json.dumps(data)


def test_authorized_no_speech_proof_allows_complete_no_speech_history():
    report = demo_service().run(make_envelope("passing"), clock=BASE.replace(hour=1))
    assert report.status == "COMPLIANT"
    assert report.speech_coverage == "VERIFIED_NO_SPEECH"


def test_authorized_complete_transcript_stays_semantic_review():
    report = demo_service().run(make_envelope("suspicious"), clock=BASE.replace(hour=1))
    assert report.speech_coverage == "VERIFIED_TRANSCRIPT"
    assert report.status == "REVIEW_REQUIRED"


def test_synthetic_expectations_distinguish_capture_outcomes():
    from src.workloads.catalog import SCENARIOS
    assert SCENARIOS["baseline"].speech_coverage == "VERIFIED_NO_SPEECH"
    assert SCENARIOS["threatening"].speech_coverage == "VERIFIED_TRANSCRIPT"


def test_signed_incomplete_capture_requires_review():
    raw = make_envelope("passing", capture=False)
    history = _signed_input(raw)
    end = attach_speech_capture(history[-1], history[:-1], status="incomplete")
    data = json.loads(raw)
    data["submission"]["events"][-1] = end.event.model_dump(mode="json")
    data["attestations"][-1] = end.attestation.model_dump(mode="json")
    report = demo_service().run(json.dumps(data), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED" and report.speech_coverage == "INCOMPLETE"


def test_untrusted_capture_grant_cannot_establish_no_speech():
    raw = make_envelope("passing", capture=False)
    claim = {"issuer": "synthetic_issuer", "key_id": "demo_key", "status": "no_speech", "transcript_count": 0, "signature": "0" * 64}
    report = demo_service().run(_rebuild(raw, claim, key=DEMO_KEY), clock=BASE.replace(hour=1))
    assert report.complete and report.speech_coverage == "UNVERIFIED" and report.status == "REVIEW_REQUIRED"


def test_reusing_event_signing_key_as_capture_key_is_not_separate_evidence():
    from datetime import timedelta
    from src.invariants.authentication import HmacEvidenceVerifier, IssuerGrant, VerificationKey
    normal_grant = IssuerGrant(frozenset({"tenant_demo"}), frozenset({"call_started", "call_ended"}),
                               frozenset({"synthetic_customer"}), frozenset({"demo_scope"}), frozenset({"synthetic_source"}))
    capture_grant = IssuerGrant(frozenset({"tenant_demo"}), frozenset({"speech_capture"}),
                                frozenset({"synthetic_customer"}), frozenset({"demo_scope"}), frozenset({"synthetic_source"}))
    key_args = {"secret": DEMO_KEY, "active_from": BASE - timedelta(days=1), "expires_at": BASE + timedelta(days=2)}
    service = demo_service()
    service._verifier = HmacEvidenceVerifier((VerificationKey("synthetic_issuer", "demo_key", grant=normal_grant, **key_args),
                                              VerificationKey("synthetic_capture", "capture_key", grant=capture_grant, **key_args)))
    claim = {"issuer": "synthetic_capture", "key_id": "capture_key", "status": "no_speech", "transcript_count": 0, "signature": "0" * 64}
    raw = _rebuild(make_envelope("passing", capture=False), claim, key=DEMO_KEY)
    report = service.run(raw, clock=BASE.replace(hour=1))
    assert report.complete and report.speech_coverage == "UNVERIFIED" and report.status == "REVIEW_REQUIRED"


def test_forged_capture_signature_and_unsigned_flags_cannot_pass():
    raw = make_envelope("passing", capture=False)
    claim = {"issuer": "synthetic_capture", "key_id": "capture_key", "status": "no_speech", "transcript_count": 0, "signature": "0" * 64}
    report = demo_service().run(_rebuild(raw, claim), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED" and report.speech_coverage == "UNVERIFIED"
    data = json.loads(raw)
    data["submission"]["events"][-1]["payload"]["completion"]["speech_capture"] = {"status": "no_speech"}
    end = _sign(CallAuditEvent.model_validate(data["submission"]["events"][-1]))
    data["submission"]["events"][-1] = end.event.model_dump(mode="json")
    data["attestations"][-1] = end.attestation.model_dump(mode="json")
    report = demo_service().run(json.dumps(data), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED" and report.speech_coverage == "UNVERIFIED"


@pytest.mark.parametrize("scenario,status", [("passing", "complete"), ("suspicious", "no_speech")])
def test_contradictory_signed_capture_counts_cannot_pass(scenario, status):
    raw = make_envelope(scenario, capture=False)
    history = _signed_input(raw)
    end = attach_speech_capture(history[-1], history[:-1], status=status)
    data = json.loads(raw)
    data["submission"]["events"][-1] = end.event.model_dump(mode="json")
    data["attestations"][-1] = end.attestation.model_dump(mode="json")
    report = demo_service().run(json.dumps(data), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED" and report.speech_coverage == "UNVERIFIED"


def test_capture_evidence_cannot_be_transplanted_between_calls():
    first = make_envelope("passing", call_id="first")
    second = make_envelope("passing", call_id="second", capture=False)
    capture = json.loads(first)["submission"]["events"][-1]["payload"]["completion"]["speech_capture"]
    report = demo_service().run(_rebuild(second, capture), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED" and report.speech_coverage == "UNVERIFIED"


def test_capture_signature_is_bound_to_the_recorded_history():
    data = json.loads(make_envelope("suspicious"))
    data["submission"]["events"][1]["payload"]["text"] = "A changed synthetic transcript."
    signed = []
    for event in data["submission"]["events"]:
        if event["event_type"] == "call_ended":
            event["payload"]["completion"]["events_sha256"] = completion_digest(tuple(signed))
        signed.append(_sign(CallAuditEvent.model_validate(event)))
    data["submission"]["events"] = [item.event.model_dump(mode="json") for item in signed]
    data["attestations"] = [item.attestation.model_dump(mode="json") for item in signed]
    report = demo_service().run(json.dumps(data), clock=BASE.replace(hour=1))
    assert report.complete and report.status == "REVIEW_REQUIRED" and report.speech_coverage == "UNVERIFIED"


def test_confirmed_deterministic_block_survives_missing_capture():
    report = demo_service().run(make_envelope("violation", capture=False), clock=BASE.replace(hour=1))
    assert report.status == "VIOLATION" and report.speech_coverage == "UNVERIFIED"
    assert any(f["disposition"] == "BLOCK" for f in report.findings)
    assert any(f["finding_type"] == "SPEECH_COVERAGE_UNVERIFIED" for f in report.findings)


def test_legacy_immutable_reports_are_presented_as_review(tmp_path):
    store = SQLiteStore(tmp_path / "legacy.sqlite3")
    service = demo_service()
    persistent = PersistentAuditService(service, store)
    raw = make_envelope("passing")
    original = persistent.run(raw, clock=BASE.replace(hour=1))
    old = json.loads(original.to_json())
    old.pop("speech_coverage")
    with store.transaction() as db:
        db.execute("DROP TRIGGER report_no_update")
        db.execute("UPDATE reports SET report_json=? WHERE audit_id=?", (json.dumps(old), original.audit_id))
    assert json.loads(store.get_report_json(original.tenant_id, original.audit_id))["status"] == "REVIEW_REQUIRED"
    assert persistent.run(raw, clock=BASE.replace(hour=1)).status == "REVIEW_REQUIRED"
    token = secrets.token_urlsafe(32)
    app = create_app(service=service, store=store, credentials=(Credential(token, "tenant_demo", "reviewer", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: BASE.replace(hour=1))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/v1/audits/" + original.audit_id, headers=headers).json()["status"] == "REVIEW_REQUIRED"
        assert len(client.get("/v1/audits?verdict=REVIEW_REQUIRED", headers=headers).json()["items"]) == 1
        assert client.get("/v1/audits?verdict=COMPLIANT", headers=headers).json()["items"] == []
    with store.connection() as db:
        stored = db.execute("SELECT verdict,report_json FROM reports WHERE audit_id=?", (original.audit_id,)).fetchone()
        assert stored[0] == "COMPLIANT" and json.loads(stored[1])["status"] == "COMPLIANT"


@pytest.mark.parametrize("scenario,expected", [("passing", "REVIEW_REQUIRED"), ("violation", "VIOLATION")])
def test_worker_persists_review_for_missing_speech_and_keeps_block(tmp_path, scenario, expected):
    token = secrets.token_urlsafe(32)
    store = SQLiteStore(tmp_path / "worker.sqlite3")
    app = create_app(service=demo_service(), store=store,
                     credentials=(Credential(token, "tenant_demo", "admin", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: BASE.replace(hour=1))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        raw = make_envelope(scenario, call_id="coverage_" + scenario, capture=False)
        response = client.post("/v1/calls", content=raw, headers=headers)
        assert response.status_code == 202
        job = response.json()["job_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = client.get("/v1/jobs/" + job, headers=headers).json()
            if state["state"] in {"COMPLETED", "FAILED"}:
                break
            time.sleep(.02)
        assert state["state"] == "COMPLETED"
        report = client.get("/v1/audits/" + state["audit_id"], headers=headers).json()
        assert report["status"] == expected and report["speech_coverage"] == "UNVERIFIED"
        assert client.get("/metrics", headers=headers).json()["persistent"]["verdicts"] == {expected: 1}


def test_legacy_worker_metrics_and_review_queue_use_safe_verdict(tmp_path):
    token = secrets.token_urlsafe(32)
    store = SQLiteStore(tmp_path / "legacyworker.sqlite3")
    app = create_app(service=demo_service(), store=store,
                     credentials=(Credential(token, "tenant_demo", "admin", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: BASE.replace(hour=1))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer " + token}
        job = client.post("/v1/calls", content=make_envelope("passing"), headers=headers).json()["job_id"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = client.get("/v1/jobs/" + job, headers=headers).json()
            if state["state"] == "COMPLETED":
                break
            time.sleep(.02)
        assert state["state"] == "COMPLETED"
        with store.transaction() as db:
            old = json.loads(db.execute("SELECT report_json FROM reports WHERE job_id=?", (job,)).fetchone()[0])
            old.pop("speech_coverage")
            db.execute("DROP TRIGGER report_no_update")
            db.execute("UPDATE reports SET report_json=? WHERE job_id=?", (json.dumps(old), job))
        assert client.get("/metrics", headers=headers).json()["persistent"]["verdicts"] == {"REVIEW_REQUIRED": 1}
        assert len(client.get("/v1/review-queue", headers=headers).json()["items"]) == 1
