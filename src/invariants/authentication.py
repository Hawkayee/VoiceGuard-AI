"""Prototype HMAC evidence verification; keys are injected by trusted code."""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Mapping, Protocol

from pydantic import Field, StringConstraints
from typing import Annotated

from src.models.contracts import CallAuditEvent, CompletionManifest, ID, SpeechCaptureAttestation, StrictModel, Timestamp


class EvidenceStatus(StrEnum):
    AUTHENTICATED = "AUTHENTICATED"
    MISSING = "MISSING"
    UNTRUSTED = "UNTRUSTED"
    INVALID = "INVALID"
    EXPIRED = "EXPIRED"
    REPLAYED = "REPLAYED"
    UNAUTHORIZED = "UNAUTHORIZED"


class Attestation(StrictModel):
    issuer: ID
    key_id: ID = "legacy"
    nonce: ID
    tenant_id: ID
    call_id: ID
    event_id: ID
    event_type: ID
    subject: ID
    scope: ID
    issued_at: Timestamp
    expires_at: Timestamp
    signature: Annotated[str, StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$")]


@dataclass(frozen=True, slots=True)
class EvidenceVerification:
    status: EvidenceStatus
    issuer: str | None = None
    nonce: str | None = None
    subject: str | None = None
    scope: str | None = None
    issued_at: datetime | None = None
    expires_at: datetime | None = None
    authorization_scoped: bool = False


class EvidenceVerifier(Protocol):
    def verify(self, event: CallAuditEvent, attestation: Attestation | None, *, clock: datetime) -> EvidenceVerification: ...


def canonical_attestation(event: CallAuditEvent, attestation: Attestation) -> bytes:
    """Canonical representation is versioned and includes the entire event."""
    fields = attestation.model_dump(mode="json", exclude={"signature"})
    if attestation.key_id == "legacy":
        fields.pop("key_id")  # preserves v1 signatures, not suitable for new deployments
    body = {"format": "voiceguard-hmac-v1" if attestation.key_id == "legacy" else "voiceguard-hmac-v2", "event": event.model_dump(mode="json"),
            "attestation": fields}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


def canonical_speech_capture(event: CallAuditEvent, attestation: Attestation,
                             capture: SpeechCaptureAttestation, events_sha256: str) -> bytes:
    """Bind the capture authority's claim to this call and signed event stream."""
    body = {"format": "voiceguard-speech-capture-v1", "tenant_id": event.tenant_id,
            "call_id": event.call_id, "source_id": event.source_id, "end_event_id": event.event_id,
            "subject": attestation.subject, "scope": attestation.scope,
            "issued_at": attestation.issued_at.isoformat(), "events_sha256": events_sha256,
            "capture": capture.model_dump(mode="json", exclude={"signature"})}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("utf-8")


@dataclass(frozen=True, slots=True)
class IssuerGrant:
    tenant_ids: frozenset[str]
    evidence_types: frozenset[str]
    subjects: frozenset[str]
    action_scopes: frozenset[str]
    source_ids: frozenset[str]

    def __post_init__(self) -> None:
        for value in (self.tenant_ids, self.evidence_types, self.subjects, self.action_scopes, self.source_ids):
            if not isinstance(value, frozenset) or not value or any(not isinstance(x, str) or not x for x in value):
                raise ValueError("issuer grants require nonempty immutable exact-match sets")


@dataclass(frozen=True, slots=True)
class VerificationKey:
    issuer: str
    key_id: str
    secret: bytes = field(repr=False)
    grant: IssuerGrant
    active_from: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
    compromised: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.issuer, str) or not self.issuer or not isinstance(self.key_id, str) or not self.key_id or not isinstance(self.secret, bytes) or len(self.secret) < 32 or not isinstance(self.grant, IssuerGrant):
            raise ValueError("invalid verification key configuration")
        if any(not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None for value in (self.active_from, self.expires_at)):
            raise ValueError("key timestamps must be timezone-aware")
        if self.revoked_at is not None and (not isinstance(self.revoked_at, datetime) or self.revoked_at.tzinfo is None or self.revoked_at.utcoffset() is None):
            raise ValueError("key revocation timestamp must be timezone-aware")
        if self.expires_at <= self.active_from or (self.revoked_at is not None and self.revoked_at < self.active_from) or type(self.compromised) is not bool:
            raise ValueError("invalid key lifecycle")


class HmacEvidenceVerifier:
    """Trusted issuer keys must be provided out of band; never load from events."""

    def __init__(self, issuer_keys: Mapping[str, bytes] | tuple[VerificationKey, ...]):
        # Compatibility path explicitly represents unrestricted legacy trust.
        # New integrations must use VerificationKey records with narrow grants.
        self.__legacy: dict[str, bytes] = {}
        self.__keys: dict[tuple[str, str], VerificationKey] = {}
        if isinstance(issuer_keys, Mapping):
            if not issuer_keys or any(not isinstance(k, str) or not k or not isinstance(v, bytes) or len(v) < 32 for k, v in issuer_keys.items()):
                raise ValueError("each trusted issuer needs a key of at least 32 bytes")
            self.__legacy = dict(issuer_keys)
        elif isinstance(issuer_keys, tuple) and issuer_keys:
            for item in issuer_keys:
                if not isinstance(item, VerificationKey) or item.key_id == "legacy" or (item.issuer, item.key_id) in self.__keys:
                    raise ValueError("invalid or duplicate verification key")
                self.__keys[(item.issuer, item.key_id)] = item
        else:
            raise ValueError("at least one issuer key is required")

    @property
    def has_scoped_authorization(self) -> bool:
        """Legacy unrestricted keys cannot be used by the audit evaluator."""
        return bool(self.__keys) and not self.__legacy

    def verify_speech_capture(self, event: CallAuditEvent, attestation: Attestation | None,
                              manifest: CompletionManifest | None, *, transcript_count: int,
                              clock: datetime) -> str:
        """Verify separately authorized capture evidence; never trust caller flags."""
        if manifest is None or manifest.speech_capture is None or attestation is None:
            return "UNVERIFIED"
        if self.verify(event, attestation, clock=clock).status != EvidenceStatus.AUTHENTICATED:
            return "UNVERIFIED"
        capture = manifest.speech_capture
        if capture.issuer is None or capture.key_id is None or capture.signature is None or capture.transcript_count is None or capture.status is None:
            return "UNVERIFIED"
        record = self.__keys.get((capture.issuer, capture.key_id))
        if record is None:
            return "UNVERIFIED"
        grant = record.grant
        # A capture authority must be a distinct trust domain from event issuers.
        # Merely assigning a second issuer name to the caller's key is not separation.
        shared_event_key = any(other is not record and hmac.compare_digest(other.secret, record.secret)
                               and other.grant.evidence_types != frozenset({"speech_capture"})
                               for other in self.__keys.values())
        if (record.compromised or grant.evidence_types != frozenset({"speech_capture"}) or shared_event_key or
                event.tenant_id not in grant.tenant_ids or event.source_id not in grant.source_ids or
                attestation.subject not in grant.subjects or attestation.scope not in grant.action_scopes or
                attestation.issued_at < record.active_from or attestation.issued_at >= record.expires_at or
                (record.revoked_at is not None and attestation.issued_at >= record.revoked_at)):
            return "UNVERIFIED"
        expected = hmac.new(record.secret, canonical_speech_capture(event, attestation, capture, manifest.events_sha256), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, capture.signature) or capture.transcript_count != transcript_count:
            return "UNVERIFIED"
        if capture.status == "incomplete":
            return "INCOMPLETE"
        if capture.status == "no_speech" and transcript_count == 0:
            return "VERIFIED_NO_SPEECH"
        if capture.status == "complete" and transcript_count > 0:
            return "VERIFIED_TRANSCRIPT"
        return "UNVERIFIED"

    def verify(self, event: CallAuditEvent, attestation: Attestation | None, *, clock: datetime) -> EvidenceVerification:
        if clock.tzinfo is None or clock.utcoffset() is None:
            raise ValueError("evaluation clock must be timezone-aware")
        if attestation is None:
            return EvidenceVerification(EvidenceStatus.MISSING)
        record = self.__keys.get((attestation.issuer, attestation.key_id))
        key = self.__legacy.get(attestation.issuer) if attestation.key_id == "legacy" else (record.secret if record else None)
        if key is None:
            return EvidenceVerification(EvidenceStatus.UNTRUSTED)
        expected = hmac.new(key, canonical_attestation(event, attestation), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, attestation.signature):
            return EvidenceVerification(EvidenceStatus.INVALID)
        if (attestation.tenant_id, attestation.call_id, attestation.event_id, attestation.event_type) != (event.tenant_id, event.call_id, event.event_id, event.event_type):
            return EvidenceVerification(EvidenceStatus.INVALID)
        if record is not None:
            payload = getattr(event.payload, "action", None)
            evidence_type = getattr(payload, "kind", event.event_type)
            if evidence_type == "policy_evidence":
                evidence_type = f"policy_evidence:{payload.evidence_type}"
            grant = record.grant
            if (attestation.tenant_id not in grant.tenant_ids or evidence_type not in grant.evidence_types or
                    attestation.subject not in grant.subjects or attestation.scope not in grant.action_scopes or
                    event.source_id not in grant.source_ids):
                return EvidenceVerification(EvidenceStatus.UNAUTHORIZED)
            if (record.compromised or attestation.issued_at < record.active_from or
                    attestation.issued_at >= record.expires_at or
                    (record.revoked_at is not None and attestation.issued_at >= record.revoked_at)):
                return EvidenceVerification(EvidenceStatus.UNAUTHORIZED)
        if (event.occurred_at > clock or attestation.issued_at > clock or
                attestation.issued_at > event.occurred_at or attestation.expires_at <= attestation.issued_at):
            return EvidenceVerification(EvidenceStatus.INVALID)
        if event.occurred_at >= attestation.expires_at:
            return EvidenceVerification(EvidenceStatus.EXPIRED)
        return EvidenceVerification(EvidenceStatus.AUTHENTICATED, attestation.issuer, attestation.nonce,
                                    attestation.subject, attestation.scope, attestation.issued_at, attestation.expires_at, record is not None)
