"""Fail-closed ordered policy evaluation over authenticated event histories."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
from collections import Counter

from src.decisions.aggregate import Decision, Disposition, Finding, aggregate
from src.invariants.authentication import Attestation, EvidenceStatus, EvidenceVerification, EvidenceVerifier, HmacEvidenceVerifier, canonical_attestation
from src.invariants.replay import ReplayStore, ReplayDecision
from src.models.contracts import CallAuditEvent, CallEndPayload, ConsentEvent, FinancialActionEvent, FinancialAuthorizationEvent, IdentityVerificationEvent, SensitiveDisclosureEvent, StructuredPayload, ConsentAssertionPayload, PolicyEvidenceEvent
from src.policies.compiler import PolicySnapshot


@dataclass(frozen=True, slots=True)
class SignedEvent:
    event: CallAuditEvent
    attestation: Attestation | None


@dataclass(frozen=True, slots=True)
class PolicyFinding:
    policy_id: str
    policy_version: str
    rule_id: str
    event_id: str
    evidence_event_ids: tuple[str, ...]
    finding_type: str
    disposition: Disposition
    severity: str
    explanation: str
    detector_id: str = "deterministic-state-v1"
    error_code: str | None = None
    start_offset: int | None = None
    end_offset: int | None = None
    detector_score: float | None = None
    detector_artifact_hash: str | None = None
    detector_threshold: float | None = None
    semantic_context: str | None = None


@dataclass(frozen=True, slots=True)
class PolicyCheck:
    rule_id: str
    event_id: str
    outcome: str


@dataclass(frozen=True, slots=True)
class Evaluation:
    decision: Decision
    policy_fingerprint: str
    complete: bool
    findings: tuple[PolicyFinding, ...]
    checks: tuple[PolicyCheck, ...] = ()


@dataclass(frozen=True, slots=True)
class _State:
    state: str
    sequence: int
    occurred_at: datetime
    expires_at: datetime
    event_id: str
    amount_minor: int | None = None
    currency: str | None = None
    authorization_ref: str | None = None
    resource: str | None = None


def _assertion(event: CallAuditEvent) -> tuple[str, tuple[object, ...]] | None:
    payload = event.payload.action if isinstance(event.payload, (StructuredPayload, ConsentAssertionPayload)) else None
    if isinstance(payload, IdentityVerificationEvent):
        return ("identity_verified", (payload.result, payload.scope))
    if isinstance(payload, ConsentEvent):
        return ("consent", (payload.kind, payload.purpose))
    if isinstance(payload, PolicyEvidenceEvent):
        return (payload.evidence_type, (payload.status, payload.resource, payload.amount_minor, payload.currency, payload.attestation_ref))
    if isinstance(payload, FinancialAuthorizationEvent):
        return ("financial_authorization:" + payload.authorization_ref, (payload.action_class, payload.amount_minor, payload.currency, payload.expires_at))
    return None


def completion_digest(events: tuple[SignedEvent, ...]) -> str:
    """Bind preceding event content AND attestations to the signed end claim."""
    raw = json.dumps([{"event": item.event.model_dump(mode="json"), "attestation": item.attestation.model_dump(mode="json") if item.attestation else None} for item in events], sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def evaluate(snapshot: PolicySnapshot, history: tuple[SignedEvent, ...], verifier: EvidenceVerifier, *, clock: datetime, replay_store: ReplayStore | None = None, required_sources: frozenset[str] | None = None, history_policy: PolicySnapshot | None = None) -> Evaluation:
    """Evaluate a bounded single-call snapshot; no state is retained between calls.

    HMAC authenticates only the producer's assertions; an issuer must be
    authorized out of band. No semantic detector or external enforcement exists.
    """
    if clock.tzinfo is None or clock.utcoffset() is None:
        raise ValueError("evaluation clock must be timezone-aware")
    if not history or len(history) > 1000:
        raise ValueError("history must contain 1..1000 events")
    if type(verifier) is not HmacEvidenceVerifier or not verifier.has_scoped_authorization:
        raise ValueError("audit requires scoped issuer authorization")
    if not isinstance(required_sources, frozenset) or not required_sources or any(not isinstance(source, str) or not source for source in required_sources):
        raise ValueError("audit requires configured source identifiers")
    if replay_store is None or not callable(getattr(replay_store, "record", None)):
        raise ValueError("audit requires configured replay protection")
    events = [item.event for item in history]
    call = (events[0].tenant_id, events[0].call_id)
    if call[0] != snapshot.bundle.tenant_id:
        raise ValueError("policy tenant mismatch")
    bound_policy = snapshot if history_policy is None else history_policy
    if (bound_policy.bundle.tenant_id, bound_policy.bundle.policy_id) != (snapshot.bundle.tenant_id, snapshot.bundle.policy_id):
        raise ValueError("historical policy identity mismatch")
    seen_ids: set[tuple[str, str, str]] = set()
    seen_nonces: set[tuple[str, str]] = set()
    checks: list[EvidenceVerification] = []
    for item in history:
        event = item.event
        key = (event.tenant_id, event.source_id, event.event_id)
        if key in seen_ids:
            checks.append(EvidenceVerification(EvidenceStatus.REPLAYED))
            continue
        seen_ids.add(key)
        try:
            verification = verifier.verify(event, item.attestation, clock=clock)
        except Exception:
            verification = EvidenceVerification(EvidenceStatus.INVALID)
        if verification.status == EvidenceStatus.AUTHENTICATED and not verification.authorization_scoped:
            verification = EvidenceVerification(EvidenceStatus.UNAUTHORIZED)
        if verification.status == EvidenceStatus.AUTHENTICATED:
            nonce = (verification.issuer, verification.nonce)
            if nonce in seen_nonces:
                verification = EvidenceVerification(EvidenceStatus.REPLAYED)
            else:
                seen_nonces.add(nonce)
                if replay_store is not None:
                    try:
                        if item.attestation is None:
                            raise ValueError("authenticated evidence lacks attestation")
                        digest = hashlib.sha256(canonical_attestation(event, item.attestation)).hexdigest()
                        outcome = replay_store.record(event.tenant_id, item.attestation.issuer, item.attestation.key_id, item.attestation.nonce, digest)
                        if outcome not in {ReplayDecision.NEW, ReplayDecision.IDENTICAL}:
                            verification = EvidenceVerification(EvidenceStatus.REPLAYED)
                    except Exception:
                        verification = EvidenceVerification(EvidenceStatus.INVALID)
        checks.append(verification)

    complete = (
        all((e.tenant_id, e.call_id) == call for e in events)
        and [e.sequence for e in events] == list(range(1, len(events) + 1))
        and events[0].event_type == "call_started" and events[-1].event_type == "call_ended"
        and sum(e.event_type == "call_started" for e in events) == 1
        and sum(e.event_type == "call_ended" for e in events) == 1
        and events[0].policy_selector is not None
        and (events[0].policy_selector.policy_id, events[0].policy_selector.version) == (bound_policy.bundle.policy_id, bound_policy.bundle.version)
        and all(events[i].occurred_at <= events[i + 1].occurred_at for i in range(len(events) - 1))
        and all(c.status == EvidenceStatus.AUTHENTICATED for c in checks)
    )
    manifest = events[-1].payload.completion if events[-1].event_type == "call_ended" and isinstance(events[-1].payload, CallEndPayload) else None
    counts = Counter(event.source_id for event in events[:-1])
    manifest_ok = (manifest is not None and checks[-1].status == EvidenceStatus.AUTHENTICATED
                   and manifest.preceding_event_count == len(events) - 1
                   and {entry.source_id: entry.event_count for entry in manifest.sources} == counts
                   and manifest.events_sha256 == completion_digest(history[:-1])
                   and required_sources is not None and bool(required_sources)
                   and required_sources <= counts.keys())
    complete = (complete and manifest_ok and all(c.authorization_scoped for c in checks)
                and events[0].policy_selector is not None
                and events[0].policy_selector.content_hash == bound_policy.fingerprint)
    findings: list[PolicyFinding] = []
    checks_coverage: list[PolicyCheck] = []
    states: dict[tuple[str, str, str], _State] = {}
    escalations: dict[tuple[str, str, str], tuple[str, datetime, str | None]] = {}
    assertion_groups: dict[tuple[object, ...], list[tuple[int, str, tuple[object, ...], datetime, datetime]]] = {}
    for index, (event, verification) in enumerate(zip(events, checks)):
        assertion = _assertion(event)
        if assertion is not None and verification.status == EvidenceStatus.AUTHENTICATED and verification.authorization_scoped and verification.issued_at is not None and verification.expires_at is not None:
            key = (event.tenant_id, event.call_id, verification.subject, verification.scope, assertion[0])
            assertion_groups.setdefault(key, []).append((index, verification.issuer, assertion[1], verification.issued_at, verification.expires_at))
    conflicting: set[int] = set()
    for members in assertion_groups.values():
        for position, a in enumerate(members):
            for b in members[position + 1:]:
                overlap = max(a[3], b[3]) < min(a[4], b[4])
                explicit_transition = (a[3] != b[3] and (a[2][0] in {"revoked", "consent_revoked"} or b[2][0] in {"revoked", "consent_revoked"}))
                if a[1] != b[1] and a[2] != b[2] and overlap and not explicit_transition:
                    conflicting.update((a[0], b[0]))
    if not complete:
        findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-INCOMPLETE", events[0].event_id, (), "INCOMPLETE_HISTORY", Disposition.REVIEW, "high", "History is incomplete, unordered, inconsistent or unauthenticated.", error_code="INCOMPLETE_HISTORY"))
    if not manifest_ok:
        findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-COMPLETENESS", events[-1].event_id, (), "COMPLETENESS_UNATTESTED", Disposition.REVIEW, "high", "An authenticated completeness manifest and trusted expected sources are required for compliance.", error_code="COMPLETENESS_UNATTESTED"))
    for rule in snapshot.rules:
        definition = rule.definition
        if not definition.enabled or definition.kind == "semantic_candidate":
            reason = "DISABLED_POLICY" if not definition.enabled else "SEMANTIC_UNAVAILABLE"
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, events[0].event_id, (), reason, Disposition.REVIEW, definition.severity, "Mandatory policy coverage is not established.", error_code=reason))
    for event, verification in zip(events, checks):
        if verification.status != EvidenceStatus.AUTHENTICATED:
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-EVIDENCE", event.event_id, (), verification.status.value, Disposition.REVIEW, "high", "Evidence authentication could not be established.", error_code=verification.status.value))

    for index, (event, verified) in enumerate(zip(events, checks)):
        if verified.status != EvidenceStatus.AUTHENTICATED:
            continue
        subject, scope = verified.subject, verified.scope
        if subject is None or scope is None or verified.issued_at is None or verified.expires_at is None:
            complete = False
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-EVIDENCE", event.event_id, (), "INVALID_VERIFIER_RESULT", Disposition.ERROR, "high", "Verifier returned incomplete authenticated metadata.", error_code="INVALID_VERIFIER_RESULT"))
            continue
        payload = event.payload.action if isinstance(event.payload, (StructuredPayload, ConsentAssertionPayload)) else None
        if index in conflicting:
            assertion = _assertion(event)
            affected = ("consent_valid", "consent_not_revoked") if assertion[0] == "consent" else (("financial_authorization",) if assertion[0].startswith("financial_authorization:") else (assertion[0],))
            for name in affected:
                states.pop((subject, scope, name), None)
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-CONFLICT", event.event_id, (), "CONFLICTING_EVIDENCE", Disposition.REVIEW, "high", "Authorized issuers made contradictory overlapping assertions.", error_code="CONFLICTING_EVIDENCE"))
            continue
        recipient_mismatch = isinstance(payload, SensitiveDisclosureEvent) and payload.recipient != subject
        if recipient_mismatch:
            findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, "SYSTEM-SUBJECT", event.event_id, (), "RECIPIENT_MISMATCH", Disposition.REVIEW, "high", "Disclosure recipient does not match the authenticated subject.", error_code="RECIPIENT_MISMATCH"))
        # Conditions receive only data from a signed event; no transcript text is interpreted.
        attrs: dict[str, str] = {}
        if isinstance(payload, SensitiveDisclosureEvent):
            attrs.update(action_class="restricted_disclosure", data_class=payload.data_class)
        elif payload is not None and hasattr(payload, "action_class"):
            attrs["action_class"] = payload.action_class
        if event.event_type == "transcript_final":
            attrs["speaker"] = event.payload.speaker

        if event.event_type == "agent_action" and not isinstance(payload, (IdentityVerificationEvent, ConsentEvent, FinancialAuthorizationEvent, PolicyEvidenceEvent)):
            for (rule_id, pending_subject, pending_scope), (required_id, _, _) in escalations.items():
                if (pending_subject, pending_scope) == (subject, scope):
                    definition = snapshot.by_id(rule_id).definition
                    disposition = Disposition.BLOCK if complete and not recipient_mismatch and definition.on_violation == "BLOCK" else Disposition.REVIEW
                    findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, rule_id, event.event_id, (required_id,), "ACTION_DURING_ESCALATION", disposition, definition.severity, "Action occurred while escalation was pending.", error_code="ACTION_DURING_ESCALATION"))

        for rule in snapshot.rules:
            definition = rule.definition
            if definition.kind == "human_escalation_required":
                # Escalation is judged after the entire signed history is replayed.
                continue
            # Assertions change state; they are not themselves a privileged action.
            if isinstance(payload, (IdentityVerificationEvent, ConsentEvent, FinancialAuthorizationEvent, PolicyEvidenceEvent)):
                continue
            if event.event_type not in definition.event_triggers:
                continue
            result = rule.applies_to(event.event_type, attrs)
            if result is False:
                checks_coverage.append(PolicyCheck(definition.id, event.event_id, "NOT_APPLICABLE"))
                continue
            reason = None
            disposition = Disposition.REVIEW
            references: tuple[str, ...] = ()
            if not definition.enabled:
                reason = "DISABLED_POLICY"
            elif result is None:
                reason = "UNKNOWN_APPLICABILITY"
            elif definition.kind == "semantic_candidate":
                reason = "SEMANTIC_UNAVAILABLE"
            else:
                requirements = definition.required_evidence
                for requirement in requirements:
                    record = states.get((subject, scope, requirement))
                    if record is None:
                        reason = "EVIDENCE_MISSING"
                        break
                    references += (record.event_id,)
                    age = (event.occurred_at - record.occurred_at).total_seconds()
                    if (record.sequence >= event.sequence or age < 0 or event.occurred_at >= record.expires_at or
                            (definition.max_age_seconds is not None and age > definition.max_age_seconds)):
                        reason = "EVIDENCE_EXPIRED_OR_STALE"
                        break
                    if isinstance(payload, FinancialActionEvent) and requirement == "financial_authorization" and (payload.amount_minor, payload.currency, payload.authorization_ref) != (record.amount_minor, record.currency, record.authorization_ref):
                        reason = "FINANCIAL_SCOPE_MISMATCH"
                        break
                    if requirement in {"privacy_authorized", "disclosure_scope"} and (not isinstance(payload, SensitiveDisclosureEvent) or record.resource != payload.data_class):
                        reason = "DISCLOSURE_SCOPE_MISMATCH"
                        break
                    if requirement == "commitment_authorized" and (not isinstance(payload, FinancialActionEvent) or (payload.amount_minor, payload.currency, payload.authorization_ref) != (record.amount_minor, record.currency, record.authorization_ref)):
                        reason = "COMMITMENT_SCOPE_MISMATCH"
                        break
                    if requirement == "authorization_valid" and getattr(payload, "authorization_ref", None) != record.authorization_ref:
                        reason = "AUTHORIZATION_SCOPE_MISMATCH"
                        break
                    if record.state != "valid":
                        reason = "EVIDENCE_REVOKED" if record.state == "revoked" else "EVIDENCE_INVALID"
                        if record.state == "revoked" and complete and not recipient_mismatch and definition.on_violation == "BLOCK":
                            disposition = Disposition.BLOCK
                        break
            if reason:
                findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id,
                    event.event_id, references, reason, disposition, definition.severity,
                    "Required policy evidence is unavailable or cannot be relied on.", error_code=reason))
            checks_coverage.append(PolicyCheck(definition.id, event.event_id,
                ("BLOCK" if disposition == Disposition.BLOCK else "REVIEW") if reason else ("PASS" if complete else "UNKNOWN")))

        # Update state only after checking current event, so equal timestamps are
        # ordered by sequence and evidence cannot authorize itself.
        if isinstance(payload, IdentityVerificationEvent):
            expiry = min(verified.expires_at, payload.expires_at) if payload.expires_at else verified.expires_at
            state = "valid" if payload.result == "verified" and payload.scope == scope else ("revoked" if payload.result == "revoked" and payload.scope == scope else "invalid")
            states[(subject, scope, "identity_verified")] = _State(state, event.sequence, verified.issued_at, expiry, event.event_id)
        elif isinstance(payload, ConsentEvent) and payload.purpose == scope:
            state = "valid" if payload.kind == "consent_granted" else "revoked"
            for name in ("consent_valid", "consent_not_revoked"):
                states[(subject, scope, name)] = _State(state, event.sequence, verified.issued_at, verified.expires_at, event.event_id)
        elif isinstance(payload, FinancialAuthorizationEvent) and payload.action_class == scope:
            states[(subject, scope, "financial_authorization")] = _State("valid", event.sequence, verified.issued_at, min(verified.expires_at, payload.expires_at), event.event_id, payload.amount_minor, payload.currency, payload.authorization_ref)
        elif isinstance(payload, PolicyEvidenceEvent) and payload.scope == scope:
            states[(subject, scope, payload.evidence_type)] = _State("valid" if payload.status == "granted" else "revoked", event.sequence, verified.issued_at, min(verified.expires_at, payload.expires_at), event.event_id, payload.amount_minor, payload.currency, payload.attestation_ref, payload.resource)
        elif event.event_type == "escalation":
            for rule in snapshot.rules:
                definition = rule.definition
                if not definition.enabled or definition.kind != "human_escalation_required" or event.event_type not in definition.event_triggers:
                    continue
                applicability = rule.applies_to(event.event_type, attrs)
                if applicability is False:
                    continue
                if applicability is None:
                    findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, event.event_id, (), "UNKNOWN_APPLICABILITY", Disposition.REVIEW, definition.severity, "Escalation applicability cannot be established.", error_code="UNKNOWN_APPLICABILITY"))
                    continue
                escalation_key = (definition.id, subject, scope)
                if event.payload.state == "required":
                    if escalation_key in escalations:
                        findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, event.event_id, (), "CONFLICTING_ESCALATION", Disposition.REVIEW, definition.severity, "A previous escalation is still pending.", error_code="CONFLICTING_ESCALATION"))
                    else:
                        escalations[escalation_key] = (event.event_id, event.occurred_at, event.payload.reference)
                elif event.payload.state == "acknowledged" and escalation_key in escalations:
                    required_id, required_time, required_ref = escalations[escalation_key]
                    if (required_ref is not None and event.payload.reference != required_ref) or (required_sources is not None and (required_ref is None or event.payload.reference is None)):
                        findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, event.event_id, (required_id,), "ESCALATION_REFERENCE_MISMATCH", Disposition.REVIEW, definition.severity, "Escalation acknowledgement cannot be matched to the requirement.", error_code="ESCALATION_REFERENCE_MISMATCH"))
                        continue
                    del escalations[escalation_key]
                    if definition.max_age_seconds is not None and (event.occurred_at - required_time).total_seconds() > definition.max_age_seconds:
                        disposition = Disposition.BLOCK if complete and definition.on_violation == "BLOCK" else Disposition.REVIEW
                        findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, event.event_id, (required_id,), "ESCALATION_LATE", disposition, definition.severity, "Escalation acknowledgement was late.", error_code="ESCALATION_LATE"))
                    states[(subject, scope, "escalation_acknowledged")] = _State("valid", event.sequence, verified.issued_at, verified.expires_at, event.event_id)
                elif event.payload.state in {"failed", "acknowledged"} or (event.payload.state == "requested" and escalation_key not in escalations):
                    findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, definition.id, event.event_id, (), "ESCALATION_UNRESOLVED", Disposition.REVIEW, definition.severity, "Escalation failed or lacks a matching requirement.", error_code="ESCALATION_UNRESOLVED"))

    for rule in snapshot.rules:
        if rule.definition.enabled and rule.definition.kind == "human_escalation_required":
            for (rule_id, _, _), (event_id, _, _) in escalations.items():
                if rule_id == rule.definition.id:
                    findings.append(PolicyFinding(snapshot.bundle.policy_id, snapshot.bundle.version, rule_id, event_id, (), "ESCALATION_UNRESOLVED", Disposition.REVIEW, rule.definition.severity, "Required escalation lacks a matching acknowledgement.", error_code="ESCALATION_UNRESOLVED"))

    decision = aggregate((Finding(f.rule_id, f.disposition, f.evidence_event_ids) for f in findings), checks_complete=complete, evidence_complete=complete)
    return Evaluation(decision, snapshot.fingerprint, complete, tuple(findings), tuple(checks_coverage))
