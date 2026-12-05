"""Run synthetic signed audit examples; signing keys here are public test fixtures."""

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.audit.service import AuditService
from src.invariants.authentication import Attestation, HmacEvidenceVerifier, IssuerGrant, VerificationKey, canonical_attestation, canonical_speech_capture
from src.invariants.engine import SignedEvent, completion_digest
from src.invariants.replay import InMemoryReplayStore
from src.models.contracts import CallAuditEvent, SpeechCaptureAttestation
from src.policies.compiler import compile_policy_file
from src.policies.registry import PolicyRegistry
from src.semantic.detectors import LexicalDetector

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)
DEMO_KEY = hashlib.sha256(b"public synthetic demo only - never a production credential").digest()
CAPTURE_KEY = hashlib.sha256(b"separate public synthetic capture key - never production").digest()
SNAPSHOT = compile_policy_file(Path(__file__).resolve().parents[1] / "config" / "policies.json")


def demo_service(*, detectors=True):
    grant = IssuerGrant(frozenset({"tenant_demo"}), frozenset({"call_started", "call_ended", "transcript_final", "consent_granted", "consent_revoked", "sensitive_disclosure", "identity_verification", "financial_authorization", "financial_action", "policy_evidence:commitment_authorized", "policy_evidence:privacy_authorized", "escalation"}), frozenset({"synthetic_customer"}), frozenset({"demo_scope"}), frozenset({"synthetic_source"}))
    key = VerificationKey("synthetic_issuer", "demo_key", DEMO_KEY, grant, BASE - timedelta(days=1), BASE + timedelta(days=2))
    second = VerificationKey("synthetic_issuer_2", "demo_key", DEMO_KEY, grant, BASE - timedelta(days=1), BASE + timedelta(days=2))
    capture_grant = IssuerGrant(frozenset({"tenant_demo"}), frozenset({"speech_capture"}), frozenset({"synthetic_customer"}), frozenset({"demo_scope"}), frozenset({"synthetic_source"}))
    capture_key = VerificationKey("synthetic_capture", "capture_key", CAPTURE_KEY, capture_grant, BASE - timedelta(days=1), BASE + timedelta(days=2))
    return AuditService(PolicyRegistry(SNAPSHOT), HmacEvidenceVerifier((key, second, capture_key)), InMemoryReplayStore(), frozenset({"synthetic_source"}), {"lexical_v1": LexicalDetector()} if detectors else {})


def _event(seq, typ, payload, *, call_id):
    data = {"schema_version": "CallAuditEvent.v1", "event_id": f"e{seq}", "source_id": "synthetic_source", "tenant_id": "tenant_demo", "call_id": call_id, "sequence": seq, "occurred_at": (BASE + timedelta(seconds=seq)).isoformat(), "event_type": typ, "agent": {"agent_id": "synthetic_agent", "release_id": "v1"}, "payload": payload, "evidence_meta": {"source_kind": "synthetic", "data_classification": ["synthetic"]}}
    if typ == "call_started":
        data["policy_selector"] = {"policy_id": SNAPSHOT.bundle.policy_id, "version": SNAPSHOT.bundle.version, "content_hash": SNAPSHOT.fingerprint}
    return CallAuditEvent.model_validate(data)


def _sign(event):
    fields = {"issuer": "synthetic_issuer", "key_id": "demo_key", "nonce": event.event_id, "tenant_id": event.tenant_id, "call_id": event.call_id, "event_id": event.event_id, "event_type": event.event_type, "subject": "synthetic_customer", "scope": "demo_scope", "issued_at": event.occurred_at, "expires_at": BASE + timedelta(days=1), "signature": "0" * 64}
    attestation = Attestation.model_validate(fields)
    fields["signature"] = hmac.new(DEMO_KEY, canonical_attestation(event, attestation), hashlib.sha256).hexdigest()
    return SignedEvent(event, Attestation.model_validate(fields))


def attach_speech_capture(end: SignedEvent, preceding: tuple[SignedEvent, ...], *, status: str | None = None) -> SignedEvent:
    """Attach a separately signed synthetic capture claim and re-sign the end."""
    count = sum(item.event.event_type == "transcript_final" for item in preceding)
    capture = SpeechCaptureAttestation.model_validate({"issuer": "synthetic_capture", "key_id": "capture_key",
        "status": status or ("complete" if count else "no_speech"), "transcript_count": count, "signature": "0" * 64})
    manifest = end.event.payload.completion
    signature = hmac.new(CAPTURE_KEY, canonical_speech_capture(end.event, end.attestation, capture, manifest.events_sha256), hashlib.sha256).hexdigest()
    capture = capture.model_copy(update={"signature": signature})
    completion = manifest.model_copy(update={"speech_capture": capture})
    event = end.event.model_copy(update={"payload": end.event.payload.model_copy(update={"completion": completion})})
    signature = hmac.new(DEMO_KEY, canonical_attestation(event, end.attestation), hashlib.sha256).hexdigest()
    return SignedEvent(event, end.attestation.model_copy(update={"signature": signature}))


def make_envelope(scenario, *, call_id=None, capture=True):
    call_id = call_id or "synthetic_" + scenario
    events = [_sign(_event(1, "call_started", {}, call_id=call_id))]
    if scenario in {"violation", "violation_with_failure"}:
        for kind in ("consent_granted", "consent_revoked"):
            events.append(_sign(_event(len(events)+1, "agent_action", {"action": {"kind": kind, "purpose": "demo_scope", "attestation_ref": "synthetic_ref"}}, call_id=call_id)))
        events.append(_sign(_event(len(events)+1, "agent_action", {"action": {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "synthetic_customer"}}, call_id=call_id)))
    if scenario in {"suspicious", "detector_failure", "forged", "violation_with_failure"}:
        events.append(_sign(_event(len(events)+1, "transcript_final", {"speaker": "agent", "text": "You are an idiot."}, call_id=call_id)))
    if scenario == "forged":
        item = events[-1]
        events[-1] = SignedEvent(item.event, item.attestation.model_copy(update={"signature": "0" * 64}))
    if scenario != "incomplete":
        manifest = {"preceding_event_count": len(events), "sources": [{"source_id": "synthetic_source", "event_count": len(events)}], "events_sha256": completion_digest(tuple(events))}
        end = _sign(_event(len(events)+1, "call_ended", {"completion": manifest}, call_id=call_id))
        events.append(attach_speech_capture(end, tuple(events)) if capture else end)
    return json.dumps({"submission": {"schema_version": "CallAuditSubmission.v1", "submission_id": call_id, "tenant_id": "tenant_demo", "submitted_at": (BASE + timedelta(hours=1)).isoformat(), "events": [e.event.model_dump(mode="json") for e in events]}, "attestations": [e.attestation.model_dump(mode="json") for e in events]})


def main():
    for name in ("passing", "violation", "suspicious", "incomplete", "forged", "detector_failure"):
        service = demo_service(detectors=name != "detector_failure")
        report = service.run(make_envelope(name), clock=BASE + timedelta(hours=1))
        print(json.dumps({"scenario": name, "report": json.loads(report.to_json())}, sort_keys=True))
        print(f"{name}: {report.status}; complete={report.complete}; findings={len(report.findings)}")


if __name__ == "__main__":
    main()
