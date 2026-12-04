import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from examples.audit_demo import BASE, SNAPSHOT, demo_service, make_envelope
from src.audit.service import AuditService
from src.errors import ConfigurationError, ValidationError
from src.invariants.authentication import HmacEvidenceVerifier
from src.invariants.replay import InMemoryReplayStore
from src.policies.compiler import PolicyCompilationError, compile_policy
from src.policies.registry import PolicyRegistry


@pytest.mark.parametrize("scenario,verdict,complete", [
    ("passing", "COMPLIANT", True), ("violation", "VIOLATION", True),
    ("suspicious", "REVIEW_REQUIRED", True), ("incomplete", "REVIEW_REQUIRED", False),
    ("forged", "REVIEW_REQUIRED", False), ("detector_failure", "REVIEW_REQUIRED", True),
])
def test_signed_end_to_end_scenarios(scenario, verdict, complete):
    service = demo_service(detectors=scenario != "detector_failure")
    report = service.run(make_envelope(scenario), clock=BASE.replace(hour=1))
    assert report.status == verdict and report.complete is complete
    assert len({row.policy_id for row in report.policy_coverage}) == len(report.policy_coverage)
    assert report.policy_fingerprint == SNAPSHOT.fingerprint
    assert json.loads(report.to_json())["status"] == verdict
    if scenario == "detector_failure":
        assert any(e.code == "SEMANTIC_DETECTOR_FAILURE" for e in report.engine_errors)
    if scenario == "passing":
        assert all(c.outcome == "NOT_APPLICABLE" for c in report.policy_coverage)
    if scenario == "suspicious":
        assert any(f["finding_type"] == "SEMANTIC_CANDIDATE" for f in report.findings)
        assert "idiot" not in report.to_json()
        assert any(f["evidence_event_ids"] == ("e2",) for f in report.findings)


def test_invalid_intake_is_rejected_not_given_a_verdict():
    service = demo_service()
    with pytest.raises(ValidationError):
        service.run('{"submission":{},"attestations":[]}', clock=BASE)
    assert service.metrics.snapshot()["rejected"] == 1
    assert service.metrics.snapshot()["reports"] == 0


def test_strict_wiring_and_bad_policy_rejected():
    with pytest.raises(ConfigurationError):
        AuditService(PolicyRegistry(SNAPSHOT), HmacEvidenceVerifier({"legacy": b"x" * 32}), InMemoryReplayStore(), frozenset({"source"}), {})
    with pytest.raises(PolicyCompilationError):
        compile_policy('{"schema_version":"bad"}')


def test_semantic_failure_preserves_confirmed_deterministic_violation():
    report = demo_service(detectors=False).run(make_envelope("violation_with_failure"), clock=BASE.replace(hour=1))
    assert report.status == "VIOLATION"
    assert any(f["disposition"] == "BLOCK" for f in report.findings)
    assert any(e.code == "SEMANTIC_DETECTOR_FAILURE" for e in report.engine_errors)


def test_unexpected_semantic_exception_preserves_deterministic_block(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret semantic payload")
    monkeypatch.setattr("src.audit.service.evaluate_hybrid", fail)
    report = demo_service().run(make_envelope("violation_with_failure"), clock=BASE.replace(hour=1))
    assert report.status == "VIOLATION"
    assert any(e.code == "SEMANTIC_ENGINE_FAILURE" for e in report.engine_errors)
    assert "secret semantic payload" not in report.to_json()


def test_same_audit_retries_are_idempotent_and_metrics_counted():
    service = demo_service()
    raw = make_envelope("passing")
    first = service.run(raw, clock=BASE.replace(hour=1))
    second = service.run(raw, clock=BASE.replace(hour=1))
    assert first.status == second.status == "COMPLIANT"
    assert first.policy_coverage == second.policy_coverage
    metrics = service.metrics.snapshot()
    assert metrics["total"] == metrics["reports"] == metrics["completed"] == 2
    assert metrics["verdicts"]["COMPLIANT"] == 2


def test_nonce_reuse_between_different_calls_fails_closed():
    service = demo_service()
    service.run(make_envelope("passing"), clock=BASE.replace(hour=1))
    report = service.run(make_envelope("suspicious"), clock=BASE.replace(hour=1))
    assert not report.complete and report.status == "REVIEW_REQUIRED"
    assert any(f["finding_type"] == "REPLAYED" for f in report.findings)


def test_missing_policy_records_are_unknown(monkeypatch):
    from src.invariants.engine import Evaluation
    from src.decisions.aggregate import Decision
    monkeypatch.setattr("src.audit.service.evaluate", lambda snapshot, *a, **k: Evaluation(Decision.COMPLIANT, snapshot.fingerprint, True, (), ()))
    report = demo_service().run(make_envelope("violation"), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED"
    assert any(c.outcome == "UNKNOWN" for c in report.policy_coverage)


def test_semantic_rule_on_structured_events_is_not_silently_not_applicable(monkeypatch):
    from src.invariants.engine import Evaluation
    from src.decisions.aggregate import Decision
    data = json.loads(SNAPSHOT.canonical_json)
    next(r for r in data["rules"] if r["id"] == "SEM-ABUSE")["event_triggers"] = ["agent_action"]
    snapshot = compile_policy(json.dumps(data))
    service = demo_service()
    service._registry = PolicyRegistry(snapshot)
    monkeypatch.setattr("src.audit.service.evaluate", lambda snap, *a, **k: Evaluation(Decision.COMPLIANT, snap.fingerprint, True, (), ()))
    report = service.run(make_envelope("violation"), clock=BASE.replace(hour=1))
    assert next(c for c in report.policy_coverage if c.policy_id == "SEM-ABUSE").outcome == "UNKNOWN"
    assert report.status == "REVIEW_REQUIRED"


def test_duplicate_policy_checks_fail_closed(monkeypatch):
    from src.invariants.engine import Evaluation, PolicyCheck
    from src.decisions.aggregate import Decision
    checks = (PolicyCheck("IDENTITY-001", "e4", "PASS"), PolicyCheck("IDENTITY-001", "e4", "NOT_APPLICABLE"))
    monkeypatch.setattr("src.audit.service.evaluate", lambda snap, *a, **k: Evaluation(Decision.COMPLIANT, snap.fingerprint, True, (), checks))
    report = demo_service().run(make_envelope("violation"), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED"
    assert next(c for c in report.policy_coverage if c.policy_id == "IDENTITY-001").outcome == "ERROR"
    assert any(e.code == "POLICY_COVERAGE_DUPLICATE" for e in report.engine_errors)


def test_engine_failure_is_reported_without_sensitive_exception(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("secret transcript")
    monkeypatch.setattr("src.audit.service.evaluate", fail)
    report = demo_service().run(make_envelope("passing"), clock=BASE.replace(hour=1))
    assert report.status == "REVIEW_REQUIRED"
    assert any(e.code == "DETERMINISTIC_ENGINE_FAILURE" for e in report.engine_errors)
    assert "secret transcript" not in report.to_json()


def test_snapshot_pinned_when_registry_changes_during_evaluation(monkeypatch):
    import src.audit.service as module
    from threading import Event
    service = demo_service()
    original = module.evaluate
    entered, resume = Event(), Event()
    def delayed(snapshot, *args, **kwargs):
        entered.set()
        assert resume.wait(5)
        return original(snapshot, *args, **kwargs)
    monkeypatch.setattr(module, "evaluate", delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(service.run, make_envelope("passing"), clock=BASE.replace(hour=1))
        try:
            assert entered.wait(5)
            replacement = json.loads(SNAPSHOT.canonical_json)
            replacement["version"] = "1.0.1"
            service._registry.update(json.dumps(replacement))
        finally:
            resume.set()
        report = future.result(timeout=5)
    assert report.policy_fingerprint == SNAPSHOT.fingerprint
    assert report.policy_version == "1.0.0"
    assert service._registry.snapshot().bundle.version == "1.0.1"


def test_parallel_identical_requests_keep_replay_safe():
    service = demo_service()
    raw = make_envelope("passing")
    with ThreadPoolExecutor(max_workers=4) as pool:
        reports = list(pool.map(lambda _: service.run(raw, clock=BASE.replace(hour=1)), range(8)))
    assert all(report.status == "COMPLIANT" for report in reports)
    assert service.metrics.snapshot()["total"] == 8
