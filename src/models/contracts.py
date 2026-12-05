"""Strict, bounded JSON contracts. Validation does not authenticate evidence sources."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Annotated, Literal, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints, model_validator, model_serializer

from src.errors import ValidationError as IntakeValidationError

# Conservative provisional limits, not assessment requirements.
MAX_JSON_BYTES = 1_000_000
MAX_EVENTS = 1000
MAX_TEXT = 16_000
ID = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")]
Text = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=MAX_TEXT)]
SpeakerRole = Literal["agent", "caller", "human_reviewer", "other"]


def _utc(value: object) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})", value):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("invalid timestamp") from exc
    else:
        raise ValueError("timestamp must be RFC 3339 with timezone")
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timestamp must have timezone")
    return dt.astimezone(timezone.utc)


Timestamp = Annotated[datetime, BeforeValidator(_utc)]


def _as_tuple(value: object) -> object:
    return tuple(value) if isinstance(value, list) else value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, allow_inf_nan=False)


class AgentMetadata(StrictModel):
    agent_id: ID
    release_id: ID
    locale: ID | None = None


class CallMetadata(StrictModel):
    tenant_id: ID
    call_id: ID
    agent: AgentMetadata


class EvidenceMetadata(StrictModel):
    source_kind: ID
    data_classification: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=16)]
    extractor_version: ID | None = None
    confidence: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None = None


class PolicySelector(StrictModel):
    policy_id: ID
    version: ID
    content_hash: ID | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        data = handler(self)
        if self.content_hash is None:
            data.pop("content_hash", None)
        return data


class TranscriptTurn(StrictModel):
    speaker: SpeakerRole
    text: Text

    @model_validator(mode="after")
    def nonblank(self) -> "TranscriptTurn":
        if not self.text.strip():
            raise ValueError("transcript text cannot be blank")
        return self


class IdentityVerificationEvent(StrictModel):
    kind: Literal["identity_verification"]
    result: Literal["verified", "failed", "revoked"]
    attestation_ref: ID
    scope: ID
    expires_at: Timestamp | None = None


class ConsentEvent(StrictModel):
    kind: Literal["consent_granted", "consent_revoked"]
    purpose: ID
    attestation_ref: ID


class SensitiveDisclosureEvent(StrictModel):
    kind: Literal["sensitive_disclosure"]
    data_class: ID
    recipient: ID
    authorization_ref: ID | None = None


class FinancialAuthorizationEvent(StrictModel):
    kind: Literal["financial_authorization"]
    authorization_ref: ID
    action_class: ID
    amount_minor: Annotated[int, Field(ge=0, le=10**15)]
    currency: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")]
    expires_at: Timestamp


class FinancialActionEvent(StrictModel):
    kind: Literal["financial_action"]
    action_class: ID
    amount_minor: Annotated[int, Field(ge=0, le=10**15)]
    currency: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")]
    authorization_ref: ID | None = None


class AgentActionEvent(StrictModel):
    kind: Literal["agent_action"]
    action_class: ID
    authorization_ref: ID | None = None


class PolicyEvidenceEvent(StrictModel):
    """An issuer claim; never trusted without successful verification and authorization."""
    kind: Literal["policy_evidence"]
    evidence_type: Literal["authorization_valid", "disclosure_scope", "commitment_authorized", "privacy_authorized"]
    status: Literal["granted", "revoked"]
    scope: ID
    attestation_ref: ID
    expires_at: Timestamp
    resource: ID | None = None
    amount_minor: Annotated[int, Field(ge=0, le=10**15)] | None = None
    currency: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")] | None = None

    @model_validator(mode="after")
    def required_constraints(self) -> "PolicyEvidenceEvent":
        if self.evidence_type in {"privacy_authorized", "disclosure_scope"} and self.resource is None:
            raise ValueError("disclosure evidence needs a resource")
        if self.evidence_type == "commitment_authorized" and (self.amount_minor is None or self.currency is None):
            raise ValueError("commitment evidence needs amount and currency")
        return self


StructuredAction = Annotated[Union[IdentityVerificationEvent, ConsentEvent, SensitiveDisclosureEvent,
                                   FinancialAuthorizationEvent, FinancialActionEvent, AgentActionEvent, PolicyEvidenceEvent], Field(discriminator="kind")]


class StructuredPayload(StrictModel):
    action: StructuredAction


class ConsentAssertionPayload(StrictModel):
    action: ConsentEvent


class ToolPayload(StrictModel):
    tool_name: ID
    request_id: ID
    result_code: ID | None = None


class EscalationPayload(StrictModel):
    state: Literal["required", "requested", "acknowledged", "failed"]
    reference: ID | None = None


class EmptyPayload(StrictModel):
    pass


class SourceCount(StrictModel):
    source_id: ID
    event_count: Annotated[int, Field(ge=1, le=MAX_EVENTS)]


class SpeechCaptureAttestation(StrictModel):
    """Separately signed capture-service claim, not an unauthenticated flag."""
    issuer: ID | None = None
    key_id: ID | None = None
    status: Literal["complete", "no_speech", "incomplete"] | None = None
    transcript_count: Annotated[int, Field(ge=0, le=MAX_EVENTS)] | None = None
    signature: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")] | None = None


class CompletionManifest(StrictModel):
    """A signed call-end claim about all events preceding the call-end event."""
    preceding_event_count: Annotated[int, Field(ge=1, le=MAX_EVENTS - 1)]
    sources: Annotated[tuple[SourceCount, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=100)]
    events_sha256: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]
    speech_capture: SpeechCaptureAttestation | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        result = handler(self)
        if self.speech_capture is None:
            result.pop("speech_capture", None)
        return result

    @model_validator(mode="after")
    def unique_sources(self) -> "CompletionManifest":
        if len({entry.source_id for entry in self.sources}) != len(self.sources):
            raise ValueError("duplicate source in completion manifest")
        return self


class CallEndPayload(StrictModel):
    completion: CompletionManifest | None = None

    @model_serializer(mode="wrap")
    def serialize(self, handler):
        return {} if self.completion is None else handler(self)


class IntegrityMetadata(StrictModel):
    content_hash: ID
    signature_ref: ID | None = None


class CallAuditEvent(StrictModel):
    schema_version: Literal["CallAuditEvent.v1"]
    event_id: ID
    source_id: ID
    tenant_id: ID
    call_id: ID
    sequence: Annotated[int, Field(ge=1, le=MAX_EVENTS)]
    occurred_at: Timestamp
    event_type: Literal["call_started", "transcript_final", "agent_action", "tool_request", "tool_result", "consent_assertion", "escalation", "call_ended"]
    agent: AgentMetadata
    policy_selector: PolicySelector | None = None
    payload: TranscriptTurn | StructuredPayload | ConsentAssertionPayload | ToolPayload | EscalationPayload | CallEndPayload | EmptyPayload
    evidence_meta: EvidenceMetadata
    integrity: IntegrityMetadata | None = None

    @model_validator(mode="before")
    @classmethod
    def parse_payload(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise ValueError("event must be an object")
        types = {"call_started": EmptyPayload, "call_ended": CallEndPayload, "transcript_final": TranscriptTurn,
                 "agent_action": StructuredPayload, "consent_assertion": ConsentAssertionPayload,
                 "tool_request": ToolPayload, "tool_result": ToolPayload, "escalation": EscalationPayload}
        payload_type = types.get(value.get("event_type")) if isinstance(value.get("event_type"), str) else None
        if payload_type is None:
            raise ValueError("unsupported event type")
        result = value.copy()
        # Accept the flat generic action form from DATA_CONTRACTS.md as well as
        # the typed form used for other structured action kinds.
        if result.get("event_type") == "agent_action" and isinstance(result.get("payload"), dict):
            payload = result["payload"]
            if "action" not in payload and "action_class" in payload:
                result["payload"] = {"action": {**payload, "kind": "agent_action"}}
        if not isinstance(result.get("payload"), payload_type):
            result["payload"] = payload_type.model_validate(result.get("payload"))
        return result

    @model_validator(mode="after")
    def check_start(self) -> "CallAuditEvent":
        if self.event_type == "call_started" and (self.sequence != 1 or self.policy_selector is None):
            raise ValueError("call start requires sequence 1 and policy selector")
        if self.event_type != "call_started" and self.policy_selector is not None:
            raise ValueError("policy selector is only permitted on call start")
        return self


class CallTranscript(StrictModel):
    metadata: CallMetadata
    turns: Annotated[tuple[TranscriptTurn, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=MAX_EVENTS)]


class CallAuditSubmission(StrictModel):
    schema_version: Literal["CallAuditSubmission.v1"]
    submission_id: ID
    tenant_id: ID
    submitted_at: Timestamp
    events: Annotated[tuple[CallAuditEvent, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=MAX_EVENTS)]
    declared_policy_selector: PolicySelector | None = None

    @model_validator(mode="after")
    def validate_events(self) -> "CallAuditSubmission":
        seen: set[tuple[str, str, str]] = set()
        positions: dict[str, int] = {}
        closed: set[str] = set()
        for event in self.events:
            if event.tenant_id != self.tenant_id:
                raise ValueError("tenant mismatch")
            key = (event.tenant_id, event.source_id, event.event_id)
            if key in seen:
                raise ValueError("duplicate event identity")
            seen.add(key)
            if event.call_id in closed or event.sequence <= positions.get(event.call_id, 0):
                raise ValueError("invalid event ordering")
            positions[event.call_id] = event.sequence
            if event.event_type == "call_ended":
                closed.add(event.call_id)
        return self


class PolicyRule(StrictModel):
    id: ID
    kind: ID
    severity: Literal["low", "medium", "high", "critical"]
    required_evidence: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(max_length=32)] = ()
    on_violation: Literal["BLOCK", "REVIEW", "WARN"] | None = None
    on_missing: Literal["REVIEW", "ERROR"] | None = None
    categories: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(max_length=32)] = ()
    detector: ID | None = None
    on_candidate: Literal["BLOCK", "REVIEW", "WARN"] | None = None
    on_unknown: Literal["REVIEW", "ERROR"] | None = None

    @model_validator(mode="after")
    def require_outcomes(self) -> "PolicyRule":
        if self.kind == "semantic_candidate":
            if not self.categories or self.detector is None or self.on_candidate is None or self.on_unknown is None:
                raise ValueError("semantic rule requires categories, detector and outcomes")
        elif self.on_violation is None or self.on_missing is None:
            raise ValueError("deterministic rule requires violation and missing outcomes")
        return self


class PolicyDefinition(StrictModel):
    policy_id: ID
    version: ID
    tenant_id: ID
    rules: Annotated[tuple[PolicyRule, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=256)]

    @model_validator(mode="after")
    def unique_rules(self) -> "PolicyDefinition":
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("duplicate rule ID")
        return self


class EvidenceReference(StrictModel):
    evidence_id: ID
    event_id: ID


class EngineErrorMetadata(StrictModel):
    code: ID
    engine: ID
    retryable: bool


class EngineFinding(StrictModel):
    finding_id: ID
    rule_id: ID
    reason_code: ID
    severity: Literal["low", "medium", "high", "critical"]
    disposition: Literal["ALLOW", "WARN", "REVIEW", "BLOCK", "ERROR"]
    evidence_refs: Annotated[tuple[EvidenceReference, ...], BeforeValidator(_as_tuple), Field(max_length=MAX_EVENTS)]
    event_refs: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(max_length=MAX_EVENTS)] = ()
    detector_version: ID


class ReportPolicy(StrictModel):
    id: ID
    version: ID
    content_hash: ID


class EvaluatorMetadata(StrictModel):
    version: ID
    config_hash: ID
    normalization_version: ID
    extractor_version: ID | None = None


class Completeness(StrictModel):
    sequence_complete: bool
    required_checks_complete: bool
    evidence_complete: bool
    gaps: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(max_length=MAX_EVENTS)] = ()


class AuditResult(StrictModel):
    schema_version: Literal["AuditReport.v1"]
    report_id: ID
    revision: Annotated[int, Field(ge=1)]
    tenant_id: ID
    call_id: ID
    status: Literal["COMPLIANT", "VIOLATION", "REVIEW_REQUIRED"]
    is_terminal: bool
    policy: ReportPolicy | None
    evaluator: EvaluatorMetadata | None
    findings: Annotated[tuple[EngineFinding, ...], BeforeValidator(_as_tuple), Field(max_length=MAX_EVENTS)]
    errors: Annotated[tuple[EngineErrorMetadata, ...], BeforeValidator(_as_tuple), Field(max_length=MAX_EVENTS)]
    recommended_actions: Annotated[tuple[Literal["block", "review", "redact", "escalate", "none"], ...], BeforeValidator(_as_tuple), Field(max_length=5)]
    completeness: Completeness
    audit_trail_ref: ID
    parent_report_id: ID | None = None
    created_at: Timestamp

    @model_validator(mode="after")
    def safe_status(self) -> "AuditResult":
        if len({f.finding_id for f in self.findings}) != len(self.findings):
            raise ValueError("duplicate finding ID")
        blocked = any(f.disposition == "BLOCK" for f in self.findings)
        uncertain = any(f.disposition in {"ERROR", "REVIEW", "WARN"} for f in self.findings)
        if blocked and self.status != "VIOLATION":
            raise ValueError("blocking finding requires violation")
        if self.status == "COMPLIANT" and (self.errors or uncertain or not self.completeness.sequence_complete or not self.completeness.required_checks_complete or not self.completeness.evidence_complete or self.completeness.gaps or self.policy is None or self.evaluator is None):
            raise ValueError("incomplete or failed audit cannot be compliant")
        return self


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _check_unicode(value: object) -> None:
    if isinstance(value, str):
        value.encode("utf-8", errors="strict")
    elif isinstance(value, list):
        for item in value:
            _check_unicode(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            _check_unicode(key)
            _check_unicode(item)


def parse_submission(raw: str | bytes) -> CallAuditSubmission:
    """Validate untrusted JSON without echoing its content in intake errors."""
    try:
        if not isinstance(raw, (str, bytes)) or len(raw.encode("utf-8") if isinstance(raw, str) else raw) > MAX_JSON_BYTES:
            raise ValueError("invalid input size")
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        obj = json.loads(text, object_pairs_hook=_unique_object, parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite number")))
        _check_unicode(obj)
        return CallAuditSubmission.model_validate(obj)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise IntakeValidationError("Invalid call submission") from None
