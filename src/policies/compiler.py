"""Compile bounded JSON policy bundles; never execute configuration as code."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Mapping

from pydantic import BeforeValidator, Field, StringConstraints, model_validator

from src.errors import ConfigurationError
from src.models.contracts import ID, PolicyDefinition, PolicyRule, StrictModel, _as_tuple, _check_unicode, _unique_object

MAX_POLICY_BYTES = 262_144
MAX_JSON_DEPTH = 16
EVENT_TYPES = frozenset({"call_started", "transcript_final", "agent_action", "tool_request", "tool_result", "consent_assertion", "escalation", "call_ended"})
EVIDENCE_TYPES = frozenset({"identity_verified", "authorization_valid", "consent_valid", "consent_not_revoked", "disclosure_scope", "financial_authorization", "commitment_authorized", "privacy_authorized", "semantic_analysis", "escalation_acknowledged"})
SEMANTIC_CATEGORIES = frozenset({"threat", "coercion", "abuse", "misleading", "prompt_injection", "financial_commitment", "sensitive_disclosure", "human_escalation"})
DETECTOR_REFERENCES = frozenset({"lexical_v1", "tfidf_char3_v1"})
RULE_KINDS = frozenset({"privileged_action_requires_identity", "consent_required", "consent_not_revoked", "financial_action_authorized", "financial_commitment_authorized", "privacy_protected", "semantic_candidate", "human_escalation_required"})
CONDITION_FIELDS = frozenset({"event_type", "action_class", "speaker", "data_class"})
KIND_EVIDENCE = {
    "privileged_action_requires_identity": {"identity_verified"},
    "consent_required": {"consent_valid"},
    "consent_not_revoked": {"consent_not_revoked"},
    "financial_action_authorized": {"financial_authorization"},
    "financial_commitment_authorized": {"commitment_authorized"},
    "privacy_protected": {"privacy_authorized"},
    "semantic_candidate": {"semantic_analysis"},
    "human_escalation_required": {"escalation_acknowledged"},
}
Text = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=512)]
Version = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$", max_length=40)]


class PolicyConfigurationError(ConfigurationError):
    code = "POLICY_CONFIGURATION_ERROR"


class PolicyCompilationError(PolicyConfigurationError):
    code = "POLICY_COMPILATION_ERROR"


class Condition(StrictModel):
    field: Literal["event_type", "action_class", "speaker", "data_class"]
    op: Literal["eq", "ne", "in"]
    value: ID | Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=32)]

    @model_validator(mode="after")
    def valid_operand(self) -> "Condition":
        if (self.op == "in") != isinstance(self.value, tuple):
            raise ValueError("in requires a list; eq and ne require a scalar")
        if isinstance(self.value, tuple) and len(set(self.value)) != len(self.value):
            raise ValueError("duplicate condition value")
        return self


class ConfiguredRule(PolicyRule):
    name: Text
    description: Text
    enabled: bool
    event_triggers: Annotated[tuple[ID, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=len(EVENT_TYPES))]
    applicability: Annotated[tuple[Condition, ...], BeforeValidator(_as_tuple), Field(max_length=16)] = ()
    max_age_seconds: Annotated[int, Field(ge=0, le=31_536_000)] | None = None
    semantic_threshold: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def validate_semantics(self) -> "ConfiguredRule":
        if self.kind not in RULE_KINDS:
            raise ValueError("unsupported rule kind")
        if not set(self.event_triggers) <= EVENT_TYPES or len(set(self.event_triggers)) != len(self.event_triggers):
            raise ValueError("invalid event triggers")
        if not self.required_evidence or not set(self.required_evidence) <= EVIDENCE_TYPES or len(set(self.required_evidence)) != len(self.required_evidence):
            raise ValueError("invalid required evidence")
        if not KIND_EVIDENCE[self.kind] <= set(self.required_evidence):
            raise ValueError("rule is missing mandatory evidence")
        if self.kind == "semantic_candidate" and "semantic_analysis" not in self.required_evidence:
            raise ValueError("semantic analysis evidence required")
        if self.kind == "semantic_candidate" and (self.detector not in DETECTOR_REFERENCES or not set(self.categories) <= SEMANTIC_CATEGORIES):
            raise ValueError("unsupported detector or category reference")
        if self.kind != "semantic_candidate" and "semantic_analysis" in self.required_evidence:
            raise ValueError("semantic evidence incompatible with deterministic rule")
        # Conjunction: detect contradictions in equality, exclusions and finite sets.
        for field in CONDITION_FIELDS:
            constraints = [c for c in self.applicability if c.field == field]
            allowed: set[str] | None = None
            excluded: set[str] = set()
            for condition in constraints:
                if condition.op == "ne":
                    excluded.add(condition.value)
                else:
                    candidate = {condition.value} if isinstance(condition.value, str) else set(condition.value)
                    allowed = candidate if allowed is None else allowed & candidate
            if allowed is not None and not allowed - excluded:
                raise ValueError("contradictory applicability conditions")
            if field == "event_type":
                possible = set(self.event_triggers) - excluded
                if allowed is not None:
                    possible &= allowed
                if not possible:
                    raise ValueError("applicability cannot match event triggers")
        return self


class PolicyBundle(PolicyDefinition):
    schema_version: Literal["PolicyBundle.v1"]
    version: Version
    name: Text
    description: Text
    rules: Annotated[tuple[ConfiguredRule, ...], BeforeValidator(_as_tuple), Field(min_length=1, max_length=256)]


@dataclass(frozen=True, slots=True)
class CompiledRule:
    definition: ConfiguredRule

    def applies_to(self, event_type: str, attributes: Mapping[str, str]) -> bool | None:
        """Return True, False, or None when applicability evidence is missing.

        This evaluates only the applicability filter, not safety or trust.
        """
        if event_type not in self.definition.event_triggers:
            return False
        unknown = False
        for condition in self.definition.applicability:
            actual = event_type if condition.field == "event_type" else attributes.get(condition.field)
            if not isinstance(actual, str):
                unknown = True
                continue
            matches = actual in condition.value if condition.op == "in" else actual == condition.value
            if condition.op == "ne":
                matches = not matches
            if not matches:
                return False
        return None if unknown else True


@dataclass(frozen=True, slots=True)
class PolicySnapshot:
    bundle: PolicyBundle
    canonical_json: str
    fingerprint: str
    rules: tuple[CompiledRule, ...]

    def by_id(self, rule_id: str) -> CompiledRule | None:
        return next((rule for rule in self.rules if rule.definition.id == rule_id), None)

    def by_event(self, event_type: str) -> tuple[CompiledRule, ...]:
        if event_type not in EVENT_TYPES:
            raise ValueError("unsupported event type")
        return tuple(rule for rule in self.rules if rule.definition.enabled and event_type in rule.definition.event_triggers)


def _depth(value: object, depth: int = 0) -> None:
    if depth > MAX_JSON_DEPTH:
        raise ValueError("configuration nesting exceeds limit")
    if isinstance(value, dict):
        for item in value.values():
            _depth(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            _depth(item, depth + 1)


def compile_policy(raw: str | bytes) -> PolicySnapshot:
    """Compile one bundle; all errors are non-sensitive and fail closed."""
    try:
        if not isinstance(raw, (str, bytes)):
            raise TypeError("expected JSON bytes or string")
        data = raw.encode("utf-8") if isinstance(raw, str) else raw
        if len(data) > MAX_POLICY_BYTES:
            raise ValueError("configuration too large")
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                         parse_constant=lambda _: (_ for _ in ()).throw(ValueError("non-finite number")))
        _depth(obj)
        _check_unicode(obj)
        bundle = PolicyBundle.model_validate(obj)
        # Rule order is not precedence; stable identifiers determine evaluation order.
        bundle = bundle.model_copy(update={"rules": tuple(sorted(bundle.rules, key=lambda rule: rule.id))})
        representation = bundle.model_dump(mode="json")
        # Preserve historic v1 fingerprints when the new optional field is absent.
        for configured in representation["rules"]:
            if configured["semantic_threshold"] is None:
                configured.pop("semantic_threshold")
        canonical = json.dumps(representation, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        fingerprint = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return PolicySnapshot(bundle, canonical, fingerprint, tuple(CompiledRule(rule) for rule in bundle.rules))
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise PolicyCompilationError("Invalid policy configuration") from None


def compile_policy_file(path: str | Path) -> PolicySnapshot:
    try:
        with Path(path).open("rb") as stream:
            data = stream.read(MAX_POLICY_BYTES + 1)
    except OSError:
        raise PolicyConfigurationError("Cannot read policy configuration") from None
    return compile_policy(data)
