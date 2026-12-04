import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.policies.compiler import (MAX_POLICY_BYTES, PolicyCompilationError,
                                   PolicyConfigurationError, compile_policy,
                                   compile_policy_file)
from src.policies.registry import PolicyRegistry


@pytest.fixture
def bundle():
    return json.loads(Path("config/policies.json").read_text(encoding="utf-8"))


def compiled(obj):
    return compile_policy(json.dumps(obj))


def test_catalogue_compiles_and_preserves_model_contract(bundle):
    snapshot = compiled(bundle)
    assert len(snapshot.rules) == 10
    assert snapshot.fingerprint == "sha256:7a8344946204c561155026ad2d96401681eca125faea0a46a7470da34b9454f2"
    assert snapshot.bundle.policy_id == "voice-safety-prototype"
    assert [r.definition.id for r in snapshot.rules] == sorted(r.definition.id for r in snapshot.rules)
    assert all(r.definition.required_evidence for r in snapshot.rules)
    assert compile_policy(snapshot.canonical_json).fingerprint == snapshot.fingerprint


def test_fingerprint_independent_of_json_key_and_rule_order(bundle):
    first = compiled(bundle)
    bundle["rules"].reverse()
    assert compiled(bundle).fingerprint == first.fingerprint
    bundle["rules"][0]["name"] = "Changed"
    assert compiled(bundle).fingerprint != first.fingerprint


def test_lookup_and_three_valued_applicability(bundle):
    snapshot = compiled(bundle)
    rule = snapshot.by_id("IDENTITY-001")
    assert rule.applies_to("transcript_final", {}) is False
    assert rule.applies_to("agent_action", {}) is None
    assert rule.applies_to("agent_action", {"action_class": "restricted_disclosure"}) is True
    assert rule.applies_to("agent_action", {"action_class": "other"}) is False
    assert snapshot.by_id("nonexistent") is None
    assert rule in snapshot.by_event("agent_action")
    with pytest.raises(ValueError):
        snapshot.by_event("unknown")


@pytest.mark.parametrize("op,value,actual,expected", [
    ("eq", "x", "x", True), ("eq", "x", "y", False),
    ("ne", "x", "x", False), ("ne", "x", "y", True),
    ("in", ["x", "y"], "y", True), ("in", ["x", "y"], "z", False),
])
def test_allowlisted_operators(bundle, op, value, actual, expected):
    bundle["rules"][0]["applicability"] = [{"field": "action_class", "op": op, "value": value}]
    assert compiled(bundle).by_id("IDENTITY-001").applies_to("agent_action", {"action_class": actual}) is expected


def test_disabled_policy_not_selected_by_event(bundle):
    bundle["rules"][0]["enabled"] = False
    snapshot = compiled(bundle)
    assert snapshot.by_id("IDENTITY-001") is not None
    assert snapshot.by_id("IDENTITY-001") not in snapshot.by_event("agent_action")


@pytest.mark.parametrize("mutation", [
    lambda b: b.update(schema_version="PolicyBundle.v2"),
    lambda b: b.update(version="1.0"),
    lambda b: b.update(version="01.0.0"),
    lambda b: b["rules"].append(b["rules"][0]),
    lambda b: b["rules"][0].update(kind="execute_python"),
    lambda b: b["rules"][0].update(event_triggers=["not_an_event"]),
    lambda b: b["rules"][0].update(required_evidence=["imaginary"]),
    lambda b: b["rules"][0].update(required_evidence=[]),
    lambda b: b["rules"][0].update(required_evidence=["consent_valid"]),
    lambda b: b["rules"][6].update(detector="unknown_detector"),
    lambda b: b["rules"][6].update(categories=["unknown_category"]),
    lambda b: b["rules"][0].update(on_missing="ALLOW"),
    lambda b: b["rules"][0].update(enabled="false"),
    lambda b: b["rules"][0].update(max_age_seconds=-1),
    lambda b: b["rules"][0].update(applicability=[{"field":"action_class","op":"eval","value":"x"}]),
    lambda b: b["rules"][0].update(applicability=[{"field":"unknown","op":"eq","value":"x"}]),
    lambda b: b["rules"][0].update(applicability=[{"field":"speaker","op":"eq","value":"x"},{"field":"speaker","op":"ne","value":"x"}]),
    lambda b: b["rules"][0].update(applicability=[{"field":"event_type","op":"eq","value":"transcript_final"}]),
    lambda b: b["rules"][0].pop("name"),
    lambda b: b["rules"][0].update(unexpected="value"),
])
def test_invalid_policies_rejected(bundle, mutation):
    mutation(bundle)
    with pytest.raises(PolicyCompilationError, match="^Invalid policy configuration$"):
        compiled(bundle)


@pytest.mark.parametrize("raw", [b"{", b'{"x":1,"x":2}', b'!python/object {}', b'x: &a [*a]', b'NaN', b'\xff', b'[' * 1000, b'x' * (MAX_POLICY_BYTES + 1)], ids=["json", "duplicate", "yaml-tag", "yaml-alias", "nan", "encoding", "depth", "size"])
def test_hostile_configuration_rejected(raw):
    with pytest.raises(PolicyCompilationError):
        compile_policy(raw)


def test_actual_nested_resource_limit():
    nested = {"x": 1}
    for _ in range(20):
        nested = {"x": nested}
    with pytest.raises(PolicyCompilationError):
        compile_policy(json.dumps(nested))


def test_missing_policy_file_is_explicit(monkeypatch):
    def missing(*args, **kwargs):
        raise FileNotFoundError()
    monkeypatch.setattr(Path, "open", missing)
    with pytest.raises(PolicyConfigurationError):
        compile_policy_file("missing.json")


def test_version_isolation_rollback_and_immutable_snapshot(bundle):
    original = compiled(bundle)
    registry = PolicyRegistry(original)
    bundle["version"] = "1.0.1"
    bundle["rules"][0]["name"] = "new name"
    updated = registry.update(json.dumps(bundle))
    assert original.bundle.version == "1.0.0"
    assert registry.get_version("tenant_demo", "voice-safety-prototype", "1.0.0") is original
    assert registry.snapshot() is updated
    with pytest.raises(ValidationError):
        original.bundle.rules[0].name = "tampered"
    with pytest.raises((AttributeError, TypeError)):
        original.bundle.rules.append("tampered")
    bundle["rules"][0]["name"] = "same version changed"
    with pytest.raises(PolicyConfigurationError):
        registry.update(json.dumps(bundle))
    with pytest.raises(PolicyCompilationError):
        registry.update("not JSON")
    assert registry.snapshot() is updated


def test_registry_concurrent_read_and_failed_updates(bundle):
    initial = compiled(bundle)
    registry = PolicyRegistry(initial)
    def operation(i):
        if i % 2:
            try:
                registry.update('{"bad":true}')
            except PolicyConfigurationError:
                pass
        return registry.snapshot().fingerprint
    with ThreadPoolExecutor(max_workers=8) as executor:
        assert set(executor.map(operation, range(100))) == {initial.fingerprint}
