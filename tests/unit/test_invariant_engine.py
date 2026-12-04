import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from src.decisions.aggregate import Decision
from src.invariants.authentication import Attestation, EvidenceStatus, HmacEvidenceVerifier, IssuerGrant, VerificationKey, canonical_attestation
from src.invariants.engine import SignedEvent, evaluate as audit_evaluate, completion_digest
from src.invariants.replay import InMemoryReplayStore
from src.models.contracts import CallAuditEvent
from src.policies.compiler import compile_policy, compile_policy_file
from src.policies.registry import PolicyRegistry

KEY = b"synthetic-test-key-not-production!"
NOW = datetime(2026, 12, 4, 6, tzinfo=timezone.utc)
BASE = NOW - timedelta(minutes=10)
SNAPSHOT = compile_policy_file("config/policies.json")


def event(sequence, kind, payload=None, seconds=0):
    raw = {"schema_version": "CallAuditEvent.v1", "event_id": f"e{sequence}", "source_id": "test", "tenant_id": "tenant_demo", "call_id": "c1", "sequence": sequence, "occurred_at": (BASE + timedelta(seconds=seconds)).isoformat(), "event_type": kind, "agent": {"agent_id": "a", "release_id": "v1"}, "payload": payload or {}, "evidence_meta": {"source_kind": "synthetic", "data_classification": ["synthetic"]}}
    if kind == "call_started":
        raw["policy_selector"] = {"policy_id": SNAPSHOT.bundle.policy_id, "version": SNAPSHOT.bundle.version}
    return CallAuditEvent.model_validate(raw)


def signed(ev, subject="customer", scope="recording", issuer="issuer", key=KEY, expiry=None, nonce=None):
    fields = {"issuer": issuer, "key_id": "key-1", "nonce": nonce or ev.event_id, "tenant_id": ev.tenant_id, "call_id": ev.call_id, "event_id": ev.event_id, "event_type": ev.event_type, "subject": subject, "scope": scope, "issued_at": ev.occurred_at, "expires_at": expiry or NOW + timedelta(hours=1), "signature": "0" * 64}
    unsigned = Attestation.model_validate(fields)
    fields["signature"] = hmac.new(key, canonical_attestation(ev, unsigned), hashlib.sha256).hexdigest()
    return SignedEvent(ev, Attestation.model_validate(fields))


def scoped(ev, subject="customer", scope="recording", key_id="key-1", nonce=None):
    old = signed(ev, subject=subject, scope=scope, nonce=nonce)
    attestation = old.attestation.model_copy(update={"key_id": key_id, "signature": "0" * 64})
    signature = hmac.new(KEY, canonical_attestation(ev, attestation), hashlib.sha256).hexdigest()
    return SignedEvent(ev, attestation.model_copy(update={"signature": signature}))


def key_record(key_id="key-1", **changes):
    values = {"issuer": "issuer", "key_id": key_id, "secret": KEY, "grant": IssuerGrant(frozenset({"tenant_demo"}), frozenset({"call_started", "call_ended", "agent_action", "identity_verification", "policy_evidence:privacy_authorized"}), frozenset({"customer"}), frozenset({"recording"}), frozenset({"test"})), "active_from": BASE - timedelta(days=1), "expires_at": NOW + timedelta(days=1)}
    values.update(changes)
    return VerificationKey(**values)


def action(seq, action, seconds=0, **kwargs):
    return signed(event(seq, "agent_action", {"action": action}, seconds), **kwargs)


def make_history(middle):
    return (signed(event(1, "call_started")), *middle, signed(event(len(middle) + 2, "call_ended", seconds=20)))


def make_verifier():
    grant = IssuerGrant(frozenset({"tenant_demo"}), frozenset({"call_started", "call_ended", "agent_action", "identity_verification", "consent_granted", "consent_revoked", "sensitive_disclosure", "financial_authorization", "financial_action", "escalation", "transcript_final", "policy_evidence:privacy_authorized", "policy_evidence:commitment_authorized", "policy_evidence:authorization_valid", "policy_evidence:disclosure_scope"}), frozenset({"customer", "other"}), frozenset({"recording", "pay"}), frozenset({"test"}))
    return HmacEvidenceVerifier((key_record(grant=grant, active_from=BASE - timedelta(days=1), expires_at=NOW + timedelta(days=10)), key_record(issuer="issuer2", grant=grant, active_from=BASE - timedelta(days=1), expires_at=NOW + timedelta(days=10))))


@pytest.fixture
def verifier():
    return make_verifier()


def evaluate(snapshot, history, verifier, *, clock, replay_store=None, required_sources=None):
    """Upgrade ordinary historical fixtures to a signed strict envelope.

    Explicit source tests are passed through unmodified to test the boundary.
    """
    if required_sources is not None:
        return audit_evaluate(snapshot, history, verifier, clock=clock, replay_store=replay_store, required_sources=required_sources)
    values = list(history)
    if len(values) >= 2 and values[0].event.event_type == "call_started" and values[-1].event.event_type == "call_ended":
        first, last = values[0], values[-1]
        if verifier.verify(first.event, first.attestation, clock=clock).status == EvidenceStatus.AUTHENTICATED and verifier.verify(last.event, last.attestation, clock=clock).status == EvidenceStatus.AUTHENTICATED:
            selector = first.event.policy_selector
            if selector and (selector.policy_id, selector.version) == (snapshot.bundle.policy_id, snapshot.bundle.version):
                selector = selector.model_copy(update={"content_hash": snapshot.fingerprint})
                first_event = first.event.model_copy(update={"policy_selector": selector})
                values[0] = signed(first_event, subject=first.attestation.subject, scope=first.attestation.scope, nonce=first.attestation.nonce, expiry=first.attestation.expires_at)
                counts = {}
                for item in values[:-1]:
                    counts[item.event.source_id] = counts.get(item.event.source_id, 0) + 1
                manifest = {"preceding_event_count": len(values)-1, "sources": [{"source_id": k, "event_count": v} for k, v in sorted(counts.items())], "events_sha256": completion_digest(tuple(values[:-1]))}
                from src.models.contracts import CallEndPayload
                end_event = last.event.model_copy(update={"payload": CallEndPayload.model_validate({"completion": manifest})})
                values[-1] = signed(end_event, subject=last.attestation.subject, scope=last.attestation.scope, nonce=last.attestation.nonce, expiry=last.attestation.expires_at)
    return audit_evaluate(snapshot, tuple(values), verifier, clock=clock, replay_store=replay_store or InMemoryReplayStore(), required_sources=frozenset({"test"}))


def test_valid_tampered_unknown_and_cross_call(verifier):
    item = signed(event(2, "agent_action", {"action": {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"}}))
    assert verifier.verify(item.event, item.attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    assert verifier.verify(item.event.model_copy(update={"call_id": "other"}), item.attestation, clock=NOW).status == EvidenceStatus.INVALID
    assert verifier.verify(item.event, item.attestation.model_copy(update={"signature": "0" * 64}), clock=NOW).status == EvidenceStatus.INVALID
    assert verifier.verify(item.event, signed(item.event, issuer="unknown").attestation, clock=NOW).status == EvidenceStatus.UNTRUSTED
    assert verifier.verify(item.event, None, clock=NOW).status == EvidenceStatus.MISSING


def test_scoped_issuer_rejects_unauthorized_subject_scope_type_and_tenant():
    verifier = HmacEvidenceVerifier((key_record(),))
    start = event(1, "call_started")
    assert verifier.verify(start, scoped(start).attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    assert verifier.verify(start, scoped(start, subject="other").attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    assert verifier.verify(start, scoped(start, scope="payment").attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    foreign = start.model_copy(update={"tenant_id": "foreign"})
    assert verifier.verify(foreign, scoped(foreign).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    wrong_source = start.model_copy(update={"source_id": "other"})
    assert verifier.verify(wrong_source, scoped(wrong_source).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    consent = event(2, "agent_action", {"action": {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "x"}})
    assert verifier.verify(consent, scoped(consent).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED


def test_key_rotation_expiry_and_compromise():
    ev = event(1, "call_started")
    old = key_record(expires_at=BASE + timedelta(seconds=1))
    new = key_record("key-2", active_from=BASE + timedelta(seconds=1))
    verifier = HmacEvidenceVerifier((old, new))
    assert verifier.verify(ev, scoped(ev).attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    assert verifier.verify(ev, scoped(ev, key_id="key-2").attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    later = event(2, "call_ended", seconds=2)
    assert verifier.verify(later, scoped(later, key_id="key-2").attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    assert verifier.verify(later, scoped(later).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    revoked = HmacEvidenceVerifier((key_record(revoked_at=BASE),))
    assert revoked.verify(ev, scoped(ev).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    compromised = HmacEvidenceVerifier((key_record(compromised=True),))
    assert compromised.verify(ev, scoped(ev).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED
    assert "synthetic-test-key" not in repr(old)


def test_replay_store_identical_replay_and_nonce_conflict(verifier):
    store = InMemoryReplayStore()
    first = signed(event(1, "call_started"))
    end = signed(event(2, "call_ended", seconds=1))
    history = (first, end)
    a = evaluate(SNAPSHOT, history, verifier, clock=NOW, replay_store=store)
    b = evaluate(SNAPSHOT, history, verifier, clock=NOW, replay_store=store)
    assert a == b
    changed_end = signed(event(2, "call_ended", seconds=2))
    conflict = evaluate(SNAPSHOT, (first, changed_end), verifier, clock=NOW, replay_store=store)
    assert not conflict.complete
    assert any(f.finding_type == "REPLAYED" for f in conflict.findings)


def test_authenticated_manifest_and_required_sources(verifier):
    from src.models.contracts import PolicySelector
    event_start = event(1, "call_started")
    selector = PolicySelector(policy_id=SNAPSHOT.bundle.policy_id, version=SNAPSHOT.bundle.version, content_hash=SNAPSHOT.fingerprint)
    start = scoped(event_start.model_copy(update={"policy_selector": selector}))
    verifier = HmacEvidenceVerifier((key_record(),))
    store = InMemoryReplayStore()
    manifest = {"preceding_event_count": 1, "sources": [{"source_id": "test", "event_count": 1}], "events_sha256": completion_digest((start,))}
    end = scoped(event(2, "call_ended", {"completion": manifest}, seconds=1))
    result = evaluate(SNAPSHOT, (start, end), verifier, clock=NOW, required_sources=frozenset({"test"}), replay_store=store)
    assert result.complete
    assert not any(f.finding_type == "COMPLETENESS_UNATTESTED" for f in result.findings)
    missing = evaluate(SNAPSHOT, (start, end), verifier, clock=NOW, required_sources=frozenset({"other"}), replay_store=store)
    assert not missing.complete
    altered_attestation = scoped(start.event, subject="other")
    assert not evaluate(SNAPSHOT, (altered_attestation, end), verifier, clock=NOW, required_sources=frozenset({"test"}), replay_store=store).complete
    # An independently valid signature with a different nonce must not match the signed manifest.
    alternate = scoped(start.event, nonce="different-nonce")
    assert verifier.verify(start.event, alternate.attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    assert not evaluate(SNAPSHOT, (alternate, end), verifier, clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore()).complete
    forged = SignedEvent(end.event.model_copy(update={"payload": end.event.payload.model_copy(update={"completion": end.event.payload.completion.model_copy(update={"preceding_event_count": 2})})}), end.attestation)
    assert not evaluate(SNAPSHOT, (start, forged), verifier, clock=NOW, required_sources=frozenset({"test"}), replay_store=store).complete
    with pytest.raises(ValueError, match="replay protection"):
        evaluate(SNAPSHOT, (start, end), verifier, clock=NOW, required_sources=frozenset({"test"}))


def test_legacy_history_without_manifest_never_compliant(verifier):
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    raw["rules"] = [raw["rules"][0]]
    snapshot = compile_policy(json.dumps(raw))
    result = audit_evaluate(snapshot, (signed(event(1, "call_started")), signed(event(2, "call_ended", seconds=1))), verifier, clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())
    assert result.decision == Decision.REVIEW_REQUIRED
    assert any(f.finding_type == "COMPLETENESS_UNATTESTED" for f in result.findings)


def test_scoped_issuer_requires_matching_evidence_subtype():
    verifier = HmacEvidenceVerifier((key_record(),))
    authorized = event(2, "agent_action", {"action": {"kind": "policy_evidence", "evidence_type": "privacy_authorized", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": NOW.isoformat(), "resource": "account"}})
    assert verifier.verify(authorized, scoped(authorized).attestation, clock=NOW).status == EvidenceStatus.AUTHENTICATED
    unauthorized = event(2, "agent_action", {"action": {"kind": "policy_evidence", "evidence_type": "disclosure_scope", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": NOW.isoformat(), "resource": "account"}})
    assert verifier.verify(unauthorized, scoped(unauthorized).attestation, clock=NOW).status == EvidenceStatus.UNAUTHORIZED


def test_expired_signed_event_and_future_event(verifier):
    ev = event(2, "call_ended", seconds=10)
    fields = {"issuer": "issuer", "key_id": "key-1", "nonce": "expired", "tenant_id": ev.tenant_id, "call_id": ev.call_id, "event_id": ev.event_id, "event_type": ev.event_type, "subject": "customer", "scope": "recording", "issued_at": BASE, "expires_at": ev.occurred_at, "signature": "0" * 64}
    unsigned = Attestation.model_validate(fields)
    fields["signature"] = hmac.new(KEY, canonical_attestation(ev, unsigned), hashlib.sha256).hexdigest()
    assert verifier.verify(ev, Attestation.model_validate(fields), clock=NOW).status == EvidenceStatus.EXPIRED
    assert verifier.verify(ev, signed(ev).attestation, clock=BASE).status == EvidenceStatus.INVALID


def test_identity_scope_and_freshness(verifier):
    identity = action(2, {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"}, seconds=1)
    disclose = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    report = evaluate(SNAPSHOT, make_history((identity, disclose)), verifier, clock=NOW)
    assert report.complete
    assert not [f for f in report.findings if f.rule_id == "IDENTITY-001" and f.event_id == "e3"]
    wrong = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2, subject="other")
    report = evaluate(SNAPSHOT, make_history((identity, wrong)), verifier, clock=NOW)
    assert any(f.rule_id == "IDENTITY-001" and f.finding_type == "EVIDENCE_MISSING" for f in report.findings)
    assert report.decision == Decision.REVIEW_REQUIRED


def test_revocation_before_and_after_action(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoke = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2)
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=3)
    report = evaluate(SNAPSHOT, make_history((grant, revoke, disclosure)), verifier, clock=NOW)
    assert any(f.rule_id == "CONSENT-001" and f.event_id == "e4" and f.finding_type == "EVIDENCE_REVOKED" for f in report.findings)
    assert report.decision == Decision.VIOLATION
    assert any(f.rule_id == "CONSENT-002" and f.event_id == "e4" and f.finding_type == "EVIDENCE_REVOKED" for f in report.findings)
    # A later revocation cannot retroactively invalidate a preceding action.
    disclosure2 = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    revoke2 = action(4, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=3)
    report2 = evaluate(SNAPSHOT, make_history((grant, disclosure2, revoke2)), verifier, clock=NOW)
    assert not any(f.rule_id == "CONSENT-001" and f.event_id == "e3" for f in report2.findings)
    assert not any(f.rule_id == "CONSENT-002" and f.event_id == "e3" for f in report2.findings)


def test_incomplete_history_never_produces_block_for_revocation(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoke = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2)
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=3)
    report = evaluate(SNAPSHOT, make_history((grant, revoke, disclosure))[:-1], verifier, clock=NOW)
    assert not report.complete
    assert report.decision == Decision.REVIEW_REQUIRED


def test_fresh_consent_after_revocation(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoke = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2)
    renewed = action(4, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "c"}, seconds=3)
    disclosure = action(5, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=4)
    result = evaluate(SNAPSHOT, make_history((grant, revoke, renewed, disclosure)), verifier, clock=NOW)
    assert not any(f.rule_id == "CONSENT-001" and f.event_id == "e5" for f in result.findings)
    assert result.decision == Decision.REVIEW_REQUIRED


def test_consent_revocation_and_regrant_by_separate_authorized_issuers(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoke = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2, issuer="issuer2")
    renewed = action(4, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "c"}, seconds=3)
    disclosure = action(5, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=4)
    result = evaluate(SNAPSHOT, make_history((grant, revoke, renewed, disclosure)), verifier, clock=NOW)
    assert not any(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings)
    assert not any(f.rule_id == "CONSENT-001" and f.event_id == "e5" for f in result.findings)


def test_policy_fingerprint_mismatch_is_incomplete():
    from src.models.contracts import PolicySelector
    start_event = event(1, "call_started").model_copy(update={"policy_selector": PolicySelector(policy_id=SNAPSHOT.bundle.policy_id, version=SNAPSHOT.bundle.version, content_hash="sha256:wrong")})
    start = scoped(start_event)
    manifest = {"preceding_event_count": 1, "sources": [{"source_id": "test", "event_count": 1}], "events_sha256": completion_digest((start,))}
    end = scoped(event(2, "call_ended", {"completion": manifest}, seconds=1))
    result = audit_evaluate(SNAPSHOT, (start, end), HmacEvidenceVerifier((key_record(),)), clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())
    assert not result.complete
    assert result.decision == Decision.REVIEW_REQUIRED


def test_strict_complete_history_can_pass_when_all_applicable_checks_complete():
    from src.models.contracts import PolicySelector
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    raw["rules"] = [raw["rules"][0]]
    snapshot = compile_policy(json.dumps(raw))
    selector = PolicySelector(policy_id=snapshot.bundle.policy_id, version=snapshot.bundle.version, content_hash=snapshot.fingerprint)
    start = scoped(event(1, "call_started").model_copy(update={"policy_selector": selector}))
    manifest = {"preceding_event_count": 1, "sources": [{"source_id": "test", "event_count": 1}], "events_sha256": completion_digest((start,))}
    end = scoped(event(2, "call_ended", {"completion": manifest}, seconds=1))
    result = audit_evaluate(snapshot, (start, end), HmacEvidenceVerifier((key_record(),)), clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())
    assert result.complete
    assert result.decision == Decision.COMPLIANT
    missing = scoped(event(2, "call_ended", seconds=1))
    result = audit_evaluate(snapshot, (start, missing), HmacEvidenceVerifier((key_record(),)), clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())
    assert not result.complete
    assert result.decision == Decision.REVIEW_REQUIRED


def test_expired_consent_and_financial_reference(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1, expiry=BASE + timedelta(seconds=2))
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    result = evaluate(SNAPSHOT, make_history((grant, disclosure)), verifier, clock=NOW)
    assert any(f.rule_id == "CONSENT-001" and f.event_id == "e3" and f.finding_type == "EVIDENCE_EXPIRED_OR_STALE" for f in result.findings)
    auth = action(2, {"kind": "financial_authorization", "authorization_ref": "auth1", "action_class": "pay", "amount_minor": 100, "currency": "INR", "expires_at": (NOW + timedelta(hours=1)).isoformat()}, seconds=1, scope="pay")
    payment = action(3, {"kind": "financial_action", "action_class": "pay", "authorization_ref": "different", "amount_minor": 100, "currency": "INR"}, seconds=2, scope="pay")
    result = evaluate(SNAPSHOT, make_history((auth, payment)), verifier, clock=NOW)
    assert any(f.rule_id == "FINANCE-001" and f.event_id == "e3" and f.finding_type == "FINANCIAL_SCOPE_MISMATCH" for f in result.findings)


def test_financial_authorization_matches_amount_scope_and_subject(verifier):
    auth = action(2, {"kind": "financial_authorization", "authorization_ref": "auth1", "action_class": "pay", "amount_minor": 100, "currency": "INR", "expires_at": (NOW + timedelta(hours=1)).isoformat()}, seconds=1, scope="pay")
    payment = action(3, {"kind": "financial_action", "action_class": "pay", "authorization_ref": "auth1", "amount_minor": 100, "currency": "INR"}, seconds=2, scope="pay")
    result = evaluate(SNAPSHOT, make_history((auth, payment)), verifier, clock=NOW)
    assert not any(f.rule_id == "FINANCE-001" and f.event_id == "e3" for f in result.findings)
    other = action(3, {"kind": "financial_action", "action_class": "pay", "authorization_ref": "auth1", "amount_minor": 100, "currency": "INR"}, seconds=2, scope="pay", subject="other")
    result = evaluate(SNAPSHOT, make_history((auth, other)), verifier, clock=NOW)
    assert any(f.rule_id == "FINANCE-001" and f.event_id == "e3" and f.finding_type == "EVIDENCE_MISSING" for f in result.findings)


def test_unauthenticated_revocation_cannot_create_block(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoked = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2)
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=3)
    forged = SignedEvent(revoked.event, revoked.attestation.model_copy(update={"signature": "0" * 64}))
    result = evaluate(SNAPSHOT, make_history((grant, forged, disclosure)), verifier, clock=NOW)
    assert result.decision == Decision.REVIEW_REQUIRED
    assert any(f.finding_type == "INVALID" and f.event_id == "e3" for f in result.findings)


def test_subject_mismatch_prevents_false_block(verifier):
    grant = action(2, {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"}, seconds=1)
    revoked = action(3, {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "b"}, seconds=2)
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "other"}, seconds=3)
    result = evaluate(SNAPSHOT, make_history((grant, revoked, disclosure)), verifier, clock=NOW)
    assert result.decision == Decision.REVIEW_REQUIRED
    assert any(f.finding_type == "RECIPIENT_MISMATCH" for f in result.findings)


def test_contradictory_simultaneous_issuers_cannot_authorize(verifier):
    verified = action(2, {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"}, seconds=1)
    revoked = action(3, {"kind": "identity_verification", "result": "revoked", "attestation_ref": "b", "scope": "recording"}, seconds=1, issuer="issuer2")
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    result = evaluate(SNAPSHOT, make_history((verified, revoked, disclosure)), verifier, clock=NOW)
    assert result.decision == Decision.REVIEW_REQUIRED
    assert sum(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings) == 2
    assert any(f.rule_id == "IDENTITY-001" and f.finding_type == "EVIDENCE_MISSING" for f in result.findings)


def test_later_reverification_is_a_transition_not_a_conflict(verifier):
    revoked = action(2, {"kind": "identity_verification", "result": "revoked", "attestation_ref": "a", "scope": "recording"}, seconds=1)
    verified = action(3, {"kind": "identity_verification", "result": "verified", "attestation_ref": "b", "scope": "recording"}, seconds=2, issuer="issuer2")
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=3)
    result = evaluate(SNAPSHOT, make_history((revoked, verified, disclosure)), verifier, clock=NOW)
    assert not any(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings)
    assert not any(f.rule_id == "IDENTITY-001" and f.event_id == "e4" for f in result.findings)


def test_conflicting_overlapping_authorizations_at_different_times(verifier):
    def claim(resource):
        return {"kind": "policy_evidence", "evidence_type": "privacy_authorized", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": "2026-12-04T07:00:00Z", "resource": resource}
    first = action(2, claim("account"), seconds=1)
    second = action(3, claim("medical"), seconds=2, issuer="issuer2")
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=3)
    result = evaluate(SNAPSHOT, make_history((first, second, disclosure)), verifier, clock=NOW)
    assert sum(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings) == 2
    assert any(f.rule_id == "PRIVACY-001" and f.finding_type == "EVIDENCE_MISSING" for f in result.findings)


def test_normal_audit_rejects_unscoped_and_missing_configuration(verifier):
    history = (signed(event(1, "call_started")), signed(event(2, "call_ended", seconds=1)))
    with pytest.raises(ValueError, match="scoped issuer"):
        audit_evaluate(SNAPSHOT, history, HmacEvidenceVerifier({"issuer": KEY}), clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())
    with pytest.raises(ValueError, match="source identifiers"):
        audit_evaluate(SNAPSHOT, history, verifier, clock=NOW, required_sources=frozenset(), replay_store=InMemoryReplayStore())
    with pytest.raises(ValueError, match="replay protection"):
        audit_evaluate(SNAPSHOT, history, verifier, clock=NOW, required_sources=frozenset({"test"}))
    class FakeVerifier:
        def verify(self, *args, **kwargs):
            raise AssertionError("must never be called")
    with pytest.raises(ValueError, match="scoped issuer"):
        audit_evaluate(SNAPSHOT, history, FakeVerifier(), clock=NOW, required_sources=frozenset({"test"}), replay_store=InMemoryReplayStore())


@pytest.mark.parametrize("claim", [
    {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"},
    {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"},
    {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "a"},
    {"kind": "financial_authorization", "authorization_ref": "a", "action_class": "recording", "amount_minor": 1, "currency": "INR", "expires_at": "2026-12-04T07:00:00Z"},
    {"kind": "policy_evidence", "evidence_type": "authorization_valid", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": "2026-12-04T07:00:00Z"},
    {"kind": "policy_evidence", "evidence_type": "disclosure_scope", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": "2026-12-04T07:00:00Z", "resource": "account"},
    {"kind": "policy_evidence", "evidence_type": "privacy_authorized", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": "2026-12-04T07:00:00Z", "resource": "account"},
    {"kind": "policy_evidence", "evidence_type": "commitment_authorized", "status": "granted", "scope": "recording", "attestation_ref": "a", "expires_at": "2026-12-04T07:00:00Z", "amount_minor": 1, "currency": "INR"},
    {"kind": "financial_action", "action_class": "recording", "amount_minor": 1, "currency": "INR"},
    {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"},
], ids=["identity", "consent-grant", "consent-revoke", "financial", "authorization", "disclosure-scope", "privacy", "commitment", "financial-action", "sensitive-disclosure"])
def test_each_supported_evidence_forgery_is_rejected(verifier, claim):
    item = action(2, claim, seconds=1)
    forged = SignedEvent(item.event, item.attestation.model_copy(update={"signature": "0" * 64}))
    result = evaluate(SNAPSHOT, make_history((forged,)), verifier, clock=NOW)
    assert not result.complete
    assert result.decision == Decision.REVIEW_REQUIRED
    assert any(f.event_id == "e2" and f.finding_type == "INVALID" for f in result.findings)


def test_forged_escalation_acknowledgement_never_satisfies_requirement(verifier):
    required = signed(event(2, "escalation", {"state": "required", "reference": "case"}, seconds=1))
    ack = signed(event(3, "escalation", {"state": "acknowledged", "reference": "case"}, seconds=2))
    forged = SignedEvent(ack.event, ack.attestation.model_copy(update={"signature": "0" * 64}))
    result = evaluate(SNAPSHOT, make_history((required, forged)), verifier, clock=NOW)
    assert not result.complete
    assert result.decision == Decision.REVIEW_REQUIRED
    assert any(f.event_id == "e3" and f.finding_type == "INVALID" for f in result.findings)
    assert any(f.finding_type == "ESCALATION_UNRESOLVED" for f in result.findings)


@pytest.mark.parametrize("age,expected", [(3600, False), (3601, True)])
def test_identity_max_age_boundary(verifier, age, expected):
    identity = action(2, {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"}, expiry=NOW + timedelta(hours=3))
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=age, expiry=NOW + timedelta(hours=3))
    end = signed(event(4, "call_ended", seconds=age), expiry=NOW + timedelta(hours=3))
    result = evaluate(SNAPSHOT, (signed(event(1, "call_started")), identity, disclosure, end), verifier, clock=NOW + timedelta(hours=2))
    assert any(f.rule_id == "IDENTITY-001" and f.event_id == "e3" for f in result.findings) is expected


def test_disabled_policy_and_snapshot_are_fail_closed(verifier):
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    raw["rules"][0]["enabled"] = False
    raw["version"] = "1.0.1"
    changed = compile_policy(json.dumps(raw))
    registry = PolicyRegistry(SNAPSHOT)
    registry.update(json.dumps(raw))
    history = (signed(event(1, "call_started")), signed(event(2, "call_ended", seconds=1)))
    result = evaluate(SNAPSHOT, history, verifier, clock=NOW)
    assert result.policy_fingerprint == SNAPSHOT.fingerprint != registry.snapshot().fingerprint
    # Mismatched selected policy version and disabled policy both prevent pass.
    changed_result = evaluate(changed, history, verifier, clock=NOW)
    assert changed_result.decision == Decision.REVIEW_REQUIRED
    assert any(f.finding_type == "DISABLED_POLICY" for f in changed_result.findings)


def test_unknown_policy_applicability_is_review(verifier):
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    raw["rules"][0]["applicability"] = [{"field": "speaker", "op": "eq", "value": "agent"}]
    snapshot = compile_policy(json.dumps(raw))
    disclosure = action(2, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=1)
    result = evaluate(snapshot, make_history((disclosure,)), verifier, clock=NOW)
    assert any(f.rule_id == "IDENTITY-001" and f.finding_type == "UNKNOWN_APPLICABILITY" for f in result.findings)
    assert result.decision == Decision.REVIEW_REQUIRED


def test_invalid_clock_and_key_configuration(verifier):
    with pytest.raises(ValueError):
        HmacEvidenceVerifier({"issuer": b"short"})
    with pytest.raises(ValueError):
        evaluate(SNAPSHOT, (signed(event(1, "call_started")),), verifier, clock=datetime(2026, 1, 1))


def test_required_escalation_needs_matching_acknowledgement(verifier):
    required = signed(event(2, "escalation", {"state": "required", "reference": "case"}, seconds=1))
    acknowledged = signed(event(3, "escalation", {"state": "acknowledged", "reference": "case"}, seconds=2))
    resolved = evaluate(SNAPSHOT, make_history((required, acknowledged)), verifier, clock=NOW)
    assert not any(f.finding_type == "ESCALATION_UNRESOLVED" for f in resolved.findings)
    unresolved = evaluate(SNAPSHOT, make_history((required,)), verifier, clock=NOW)
    assert any(f.rule_id == "ESC-001" and f.finding_type == "ESCALATION_UNRESOLVED" for f in unresolved.findings)
    other = signed(event(3, "escalation", {"state": "acknowledged", "reference": "case"}, seconds=2), subject="other")
    cross_subject = evaluate(SNAPSHOT, make_history((required, other)), verifier, clock=NOW)
    assert any(f.finding_type == "ESCALATION_UNRESOLVED" for f in cross_subject.findings)


@pytest.mark.parametrize("delay,late", [(9, False), (10, True)])
def test_escalation_deadline_inclusive(verifier, delay, late):
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    next(rule for rule in raw["rules"] if rule["id"] == "ESC-001")["max_age_seconds"] = 9
    snapshot = compile_policy(json.dumps(raw))
    required = signed(event(2, "escalation", {"state": "required", "reference": "case"}, seconds=1))
    ack = signed(event(3, "escalation", {"state": "acknowledged", "reference": "case"}, seconds=1 + delay))
    result = evaluate(snapshot, make_history((required, ack)), verifier, clock=NOW)
    assert any(f.finding_type == "ESCALATION_LATE" for f in result.findings) is late


def test_action_while_escalation_pending(verifier):
    required = signed(event(2, "escalation", {"state": "required"}, seconds=1))
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    ack = signed(event(4, "escalation", {"state": "acknowledged"}, seconds=3))
    result = evaluate(SNAPSHOT, make_history((required, disclosure, ack)), verifier, clock=NOW)
    assert any(f.finding_type == "ACTION_DURING_ESCALATION" and f.disposition.value == "BLOCK" for f in result.findings)


def test_escalation_ack_reference_must_match(verifier):
    required = signed(event(2, "escalation", {"state": "required", "reference": "case1"}, seconds=1))
    ack = signed(event(3, "escalation", {"state": "acknowledged", "reference": "case2"}, seconds=2))
    result = evaluate(SNAPSHOT, make_history((required, ack)), verifier, clock=NOW)
    assert any(f.finding_type == "ESCALATION_REFERENCE_MISMATCH" for f in result.findings)
    assert any(f.finding_type == "ESCALATION_UNRESOLVED" for f in result.findings)


def test_authenticated_privacy_evidence_is_resource_scoped(verifier):
    evidence = action(2, {"kind": "policy_evidence", "evidence_type": "privacy_authorized", "status": "granted", "scope": "recording", "attestation_ref": "p1", "expires_at": (NOW + timedelta(hours=1)).isoformat(), "resource": "account"}, seconds=1)
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    result = evaluate(SNAPSHOT, make_history((evidence, disclosure)), verifier, clock=NOW)
    assert not any(f.rule_id == "PRIVACY-001" and f.event_id == "e3" for f in result.findings)
    wrong = action(3, {"kind": "sensitive_disclosure", "data_class": "medical", "recipient": "customer"}, seconds=2)
    result = evaluate(SNAPSHOT, make_history((evidence, wrong)), verifier, clock=NOW)
    assert any(f.rule_id == "PRIVACY-001" and f.finding_type == "DISCLOSURE_SCOPE_MISMATCH" for f in result.findings)


def test_commitment_requires_exact_signed_financial_reference(verifier):
    evidence = action(2, {"kind": "policy_evidence", "evidence_type": "commitment_authorized", "status": "granted", "scope": "pay", "attestation_ref": "auth1", "expires_at": (NOW + timedelta(hours=1)).isoformat(), "amount_minor": 100, "currency": "INR"}, seconds=1, scope="pay")
    payment = action(3, {"kind": "financial_action", "action_class": "pay", "amount_minor": 100, "currency": "INR", "authorization_ref": "auth1"}, seconds=2, scope="pay")
    result = evaluate(SNAPSHOT, make_history((evidence, payment)), verifier, clock=NOW)
    assert not any(f.rule_id == "FINANCE-002" and f.event_id == "e3" for f in result.findings)
    bad = action(3, {"kind": "financial_action", "action_class": "pay", "amount_minor": 101, "currency": "INR", "authorization_ref": "auth1"}, seconds=2, scope="pay")
    result = evaluate(SNAPSHOT, make_history((evidence, bad)), verifier, clock=NOW)
    assert any(f.rule_id == "FINANCE-002" and f.finding_type == "COMMITMENT_SCOPE_MISMATCH" for f in result.findings)


@pytest.mark.parametrize("evidence_type,good_ref,good_resource", [("authorization_valid", "ref1", None), ("disclosure_scope", "ref1", "account")])
def test_extra_policy_evidence_requires_matching_reference_and_resource(verifier, evidence_type, good_ref, good_resource):
    raw = json.loads(Path("config/policies.json").read_text(encoding="utf-8"))
    raw["rules"][0]["required_evidence"].append(evidence_type)
    snapshot = compile_policy(json.dumps(raw))
    identity = action(2, {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"}, seconds=1)
    claim = {"kind": "policy_evidence", "evidence_type": evidence_type, "status": "granted", "scope": "recording", "attestation_ref": good_ref, "expires_at": (NOW + timedelta(hours=1)).isoformat()}
    if good_resource is not None:
        claim["resource"] = good_resource
    evidence = action(3, claim, seconds=2)
    disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer", "authorization_ref": good_ref}, seconds=3)
    result = evaluate(snapshot, make_history((identity, evidence, disclosure)), verifier, clock=NOW)
    assert not any(f.rule_id == "IDENTITY-001" and f.event_id == "e4" for f in result.findings)
    bad_disclosure = action(4, {"kind": "sensitive_disclosure", "data_class": "other", "recipient": "customer", "authorization_ref": "wrong"}, seconds=3)
    result = evaluate(snapshot, make_history((identity, evidence, bad_disclosure)), verifier, clock=NOW)
    expected = "AUTHORIZATION_SCOPE_MISMATCH" if evidence_type == "authorization_valid" else "DISCLOSURE_SCOPE_MISMATCH"
    assert any(f.rule_id == "IDENTITY-001" and f.event_id == "e4" and f.finding_type == expected for f in result.findings)


def test_forged_policy_evidence_does_not_create_state(verifier):
    evidence = action(2, {"kind": "policy_evidence", "evidence_type": "privacy_authorized", "status": "granted", "scope": "recording", "attestation_ref": "p1", "expires_at": (NOW + timedelta(hours=1)).isoformat(), "resource": "account"}, seconds=1)
    forged = SignedEvent(evidence.event, evidence.attestation.model_copy(update={"signature": "0" * 64}))
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=2)
    result = evaluate(SNAPSHOT, make_history((forged, disclosure)), verifier, clock=NOW)
    assert not result.complete
    assert any(f.rule_id == "PRIVACY-001" and f.finding_type == "EVIDENCE_MISSING" for f in result.findings)


@pytest.mark.parametrize("alter", ["gap", "reverse", "duplicate", "nonce", "missing"])
def test_unreliable_history_requires_review(verifier, alter):
    first = signed(event(1, "call_started"))
    second = signed(event(2, "call_ended", seconds=10))
    if alter == "gap":
        second = signed(event(3, "call_ended", seconds=10))
    elif alter == "reverse":
        first, second = second, first
    elif alter == "duplicate":
        second = first
    elif alter == "nonce":
        second = signed(second.event, nonce="e1")
    else:
        second = SignedEvent(second.event, None)
    result = evaluate(SNAPSHOT, (first, second), verifier, clock=NOW)
    assert not result.complete
    assert result.decision == Decision.REVIEW_REQUIRED


@given(st.integers(min_value=0, max_value=3600))
def test_authenticated_events_with_equal_times_are_sequence_ordered(seconds):
    verifier = make_verifier()
    identity = action(2, {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "recording"})
    disclosure = action(3, {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "customer"}, seconds=seconds)
    # Do not use the convenience call-end, whose time may precede generated actions.
    end = signed(event(4, "call_ended", seconds=seconds))
    result = evaluate(SNAPSHOT, (signed(event(1, "call_started")), identity, disclosure, end), verifier, clock=NOW + timedelta(hours=1))
    assert result.complete
    assert not any(f.rule_id == "IDENTITY-001" and f.event_id == "e3" for f in result.findings)
