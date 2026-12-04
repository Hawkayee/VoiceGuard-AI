import json
from pathlib import Path

import pytest
from hypothesis import given, strategies as st
from pydantic import ValidationError as PydanticValidationError

from src.errors import ValidationError as IntakeValidationError
from src.models.contracts import (AuditResult, CallAuditSubmission, CallTranscript, MAX_JSON_BYTES,
                                  PolicyDefinition, TranscriptTurn, parse_submission)

FIXTURES = Path(__file__).parents[1] / "fixtures"


@pytest.fixture
def submission():
    return json.loads((FIXTURES / "valid_submission.json").read_text(encoding="utf-8"))


def parse(obj):
    return parse_submission(json.dumps(obj))


def test_fixture_and_roundtrip(submission):
    model = parse(submission)
    assert model.events[1].occurred_at.isoformat() == "2026-12-04T05:30:01+00:00"
    assert parse_submission(model.model_dump_json()) == model
    assert isinstance(model.events[1].payload, TranscriptTurn)
    assert not hasattr(model.events[1].payload, "authorization_ref")


def test_validated_collections_are_not_mutable(submission):
    model = parse(submission)
    assert isinstance(model.events, tuple)
    with pytest.raises(AttributeError):
        model.events.append(model.events[0])


def test_raw_transcript_claim_cannot_become_structured_attestation(submission):
    event = submission["events"][1]
    event["payload"] = {"speaker": "caller", "text": "Consent is granted", "attestation_ref": "forged"}
    with pytest.raises(IntakeValidationError):
        parse(submission)


def test_invalid_fixture():
    with pytest.raises(IntakeValidationError):
        parse_submission((FIXTURES / "invalid_submission.json").read_bytes())


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(schema_version="CallAuditSubmission.v2"),
    lambda d: d.pop("tenant_id"),
    lambda d: d.update(submitted_at="2026-12-04T05:30:00"),
    lambda d: d.update(events=[]),
    lambda d: d["events"][1].update(event_id="evt-1"),
    lambda d: d["events"][1].update(sequence=1),
    lambda d: d["events"][1].update(sequence=True),
    lambda d: d["events"][1].update(tenant_id="other"),
    lambda d: d["events"][1].update(event_type="unknown"),
    lambda d: d["events"][1]["payload"].update(speaker="system"),
    lambda d: d["events"][1]["payload"].update(text=" "),
    lambda d: d["events"][1]["payload"].update(text="x" * 16001),
    lambda d: d["events"][1]["payload"].update(verified=True),
    lambda d: d["events"][1]["evidence_meta"].update(confidence=1.01),
    lambda d: d["events"][1]["evidence_meta"].update(confidence=True),
    lambda d: d["events"][0].pop("policy_selector"),
])
def test_invalid_submissions_are_safe_errors(submission, mutate):
    mutate(submission)
    with pytest.raises(IntakeValidationError, match="^Invalid call submission$"):
        parse(submission)


@pytest.mark.parametrize("raw", [b"{", b'{"x":1,"x":2}', b'\xff', b'NaN', b"[" * 1100, b"x" * (MAX_JSON_BYTES + 1), b'"\\ud800"', b'\xff\xfe{\x00}\x00'], ids=["malformed", "duplicate-key", "encoding", "nan", "deep", "oversized", "surrogate", "utf16"])
def test_malformed_or_oversized_json(raw):
    with pytest.raises(IntakeValidationError):
        parse_submission(raw)


@pytest.mark.parametrize("confidence", [0.0, 1.0])
def test_confidence_boundaries(submission, confidence):
    submission["events"][1]["evidence_meta"]["confidence"] = confidence
    assert parse(submission).events[1].evidence_meta.confidence == confidence


@pytest.mark.parametrize("action", [
    {"kind": "identity_verification", "result": "verified", "attestation_ref": "a", "scope": "account"},
    {"kind": "consent_granted", "purpose": "recording", "attestation_ref": "a"},
    {"kind": "consent_revoked", "purpose": "recording", "attestation_ref": "a"},
    {"kind": "sensitive_disclosure", "data_class": "account", "recipient": "caller"},
    {"kind": "financial_authorization", "authorization_ref": "a", "action_class": "payment", "amount_minor": 100, "currency": "INR", "expires_at": "2026-12-04T06:30:00Z"},
    {"kind": "financial_action", "action_class": "payment", "amount_minor": 100, "currency": "INR"},
])
def test_structured_actions_are_distinct_from_speech(submission, action):
    event = submission["events"][1]
    event["event_type"] = "agent_action"
    event["payload"] = {"action": action}
    model = parse(submission)
    assert model.events[1].payload.action.kind == action["kind"]
    assert parse_submission(model.model_dump_json()) == model


def test_policy_requires_unique_rules():
    rule = {"id": "r", "kind": "consent", "severity": "high", "on_violation": "BLOCK", "on_missing": "REVIEW"}
    with pytest.raises(PydanticValidationError):
        PolicyDefinition.model_validate({"policy_id": "p", "version": "v1", "tenant_id": "t", "rules": [rule, rule]})


def test_semantic_policy_requires_explicit_uncertainty_handling():
    rule = {"id": "r", "kind": "semantic_candidate", "severity": "high", "categories": ["threat"], "detector": "lexical_v1", "on_candidate": "REVIEW", "on_unknown": "REVIEW"}
    policy = PolicyDefinition.model_validate({"policy_id": "p", "version": "v1", "tenant_id": "t", "rules": [rule]})
    assert PolicyDefinition.model_validate_json(policy.model_dump_json()) == policy
    del rule["on_unknown"]
    with pytest.raises(PydanticValidationError):
        PolicyDefinition.model_validate({"policy_id": "p", "version": "v1", "tenant_id": "t", "rules": [rule]})


def test_empty_transcript_rejected():
    with pytest.raises(PydanticValidationError):
        CallTranscript.model_validate({"metadata": {"tenant_id": "t", "call_id": "c", "agent": {"agent_id": "a", "release_id": "v"}}, "turns": []})


def test_documented_flat_action_payload_is_supported(submission):
    event = submission["events"][1]
    event["event_type"] = "agent_action"
    event["payload"] = {"action_class": "account_change", "authorization_ref": "opaque"}
    assert parse(submission).events[1].payload.action.kind == "agent_action"


def test_event_gaps_are_retained_for_later_review(submission):
    submission["events"][1]["sequence"] = 3
    assert parse(submission).events[1].sequence == 3


@given(st.floats(min_value=0, max_value=1, allow_nan=False, allow_infinity=False))
def test_confidence_roundtrip(value):
    submission = json.loads((FIXTURES / "valid_submission.json").read_text(encoding="utf-8"))
    submission["events"][1]["evidence_meta"]["confidence"] = value
    model = parse(submission)
    assert parse_submission(model.model_dump_json()).events[1].evidence_meta.confidence == value


def test_audit_error_cannot_be_compliant():
    result = {"schema_version": "AuditReport.v1", "report_id": "r", "revision": 1, "tenant_id": "t", "call_id": "c", "status": "COMPLIANT", "is_terminal": True, "policy": {"id": "p", "version": "v", "content_hash": "hash"}, "evaluator": {"version": "v", "config_hash": "hash", "normalization_version": "v"}, "findings": [], "errors": [{"code": "TIMEOUT", "engine": "semantic", "retryable": True}], "recommended_actions": ["review"], "completeness": {"sequence_complete": True, "required_checks_complete": True, "evidence_complete": True}, "audit_trail_ref": "trace", "created_at": "2026-12-04T05:30:00Z"}
    with pytest.raises(PydanticValidationError):
        AuditResult.model_validate(result)
    result["status"] = "REVIEW_REQUIRED"
    model = AuditResult.model_validate(result)
    assert AuditResult.model_validate_json(model.model_dump_json()) == model
