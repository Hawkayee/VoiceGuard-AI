import itertools
import json
import secrets
from dataclasses import replace
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from examples.audit_demo import BASE, SNAPSHOT, demo_service
from src.api.app import Credential, create_app
from src.audit.service import _signed_input
from src.invariants.authentication import EvidenceStatus
from src.invariants.engine import completion_digest
from src.models.contracts import MAX_JSON_BYTES, MAX_TEXT
from src.settings import Settings
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool
from src.workloads.catalog import PROFILES, SCENARIOS
from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator
from src.workloads.runner import WorkloadRunner, bounded_batches


def test_reproducibility_fingerprint_and_namespace():
    first = WorkloadGenerator(20, seed=123, namespace="same")
    second = WorkloadGenerator(20, seed=123, namespace="same")
    assert list(first) == list(second)
    assert first.manifest() == second.manifest()
    assert first.manifest()["policy_fingerprint"] == SNAPSHOT.fingerprint
    assert first.manifest()["dataset_sha256"] != WorkloadGenerator(20, seed=124, namespace="same").manifest()["dataset_sha256"]
    assert WorkloadGenerator(1).namespace != WorkloadGenerator(1).namespace


def test_generation_and_labels_do_not_invoke_evaluator(monkeypatch):
    from src.audit.service import AuditService
    monkeypatch.setattr(AuditService, "run", lambda *args, **kwargs: pytest.fail("generator invoked evaluator"))
    generator = WorkloadGenerator(5, namespace="independent", weights={"consent_revoked": 1})
    assert all(item.expectation.verdict == "VIOLATION" for item in generator)
    assert generator.manifest()["count"] == 5


def test_generation_is_lazy_for_one_million_calls():
    workload = WorkloadGenerator(1_000_000, seed=10, namespace="large", weights={"baseline": 1})
    items = list(itertools.islice(iter(workload), 4))
    assert [item.index for item in items] == [0, 1, 2, 3]
    assert len({item.call_id for item in items}) == 4


def test_unique_signed_event_and_nonce_identities():
    verifier = demo_service()._verifier
    events, nonces, calls = set(), set(), set()
    for item in WorkloadGenerator(30, seed=9, namespace="unique", weights={"baseline": 1}):
        assert item.call_id not in calls
        calls.add(item.call_id)
        history = _signed_input(item.envelope)
        for entry in history:
            assert entry.event.event_id not in events
            assert entry.attestation.nonce not in nonces
            events.add(entry.event.event_id)
            nonces.add(entry.attestation.nonce)
            assert verifier.verify(entry.event, entry.attestation, clock=EVALUATION_CLOCK).status == EvidenceStatus.AUTHENTICATED
        assert history[-1].event.payload.completion.events_sha256 == completion_digest(history[:-1])


@pytest.mark.parametrize("scenario", [name for name in SCENARIOS if name not in {"duplicate", "missing_events", "incomplete_manifest", "forged_signature", "replay"}])
def test_independent_expectations_with_real_pipeline(scenario):
    generator = WorkloadGenerator(1, namespace="expect", weights={scenario: 1})
    result = WorkloadRunner(mode="direct").run(generator)
    assert result.completed == 1
    assert result.mismatches == 0, scenario
    assert result.verdicts[SCENARIOS[scenario].verdict] == 1


@pytest.mark.parametrize("scenario", ["missing_events", "incomplete_manifest", "forged_signature", "replay"])
def test_invalid_or_incomplete_is_not_a_completed_audit(scenario):
    generator = WorkloadGenerator(1, namespace="bad", weights={scenario: 1})
    result = WorkloadRunner(mode="direct").run(generator)
    assert result.incomplete_reviews == 1 and result.completed == 0
    assert SCENARIOS[scenario].intake == "reject"


def test_forgery_replay_and_incomplete_manifest_construction():
    generator = WorkloadGenerator(1, namespace="negative")
    forged = _signed_input(generator.make(0, "forged_signature").envelope)
    assert demo_service()._verifier.verify(forged[0].event, forged[0].attestation, clock=EVALUATION_CLOCK).status == EvidenceStatus.INVALID
    replay = _signed_input(generator.make(1, "replay").envelope)
    assert replay[0].attestation.nonce == replay[-1].attestation.nonce
    invalid = _signed_input(generator.make(2, "incomplete_manifest").envelope)
    assert invalid[-1].event.payload.completion.events_sha256 != completion_digest(invalid[:-1])


def test_configurable_profiles_weights_and_limits():
    assert len(PROFILES) == 7
    work = WorkloadGenerator(10, namespace="weighted", weights={"threatening": 1})
    assert {item.scenario for item in work} == {"threatening"}
    with pytest.raises(ValueError):
        WorkloadGenerator(1, weights={"nonexistent": 1})
    with pytest.raises(ValueError):
        WorkloadGenerator(1, weights={"baseline": 0})
    item = work.make(11, "long_transcript")
    text = _signed_input(item.envelope)[1].event.payload.text
    assert 10000 < len(text) <= MAX_TEXT


def test_duplicate_reuses_exact_previous_submission():
    items = list(WorkloadGenerator(20, seed=2, namespace="dup", weights={"baseline": 1, "duplicate": 4}))
    duplicates = [item for item in items if item.scenario == "duplicate"]
    assert duplicates
    for item in duplicates:
        assert item.envelope == items[item.index - 1].envelope
        assert item.call_id == items[item.index - 1].call_id


def test_batch_limits_and_fingerprint_agreement():
    generator = WorkloadGenerator(23, seed=4, namespace="batch", weights={"baseline": 1})
    batches = list(bounded_batches(generator, batch_size=10))
    assert list(map(len, batches)) == [10, 10, 3]
    for batch in batches:
        body = '{"submissions":[' + ",".join(item.envelope for item in batch) + ']}:'
        assert len(body.encode()) - 1 <= MAX_JSON_BYTES
    with pytest.raises(ValueError):
        list(bounded_batches(generator, batch_size=11))
    oversized = replace(batches[0][0], envelope="x" * MAX_JSON_BYTES)
    with pytest.raises(ValueError):
        list(bounded_batches([oversized]))
    summary = WorkloadRunner(mode="direct").run(generator)
    assert summary.dataset_sha256 == generator.manifest()["dataset_sha256"]


def test_worker_accounting_backpressure_and_bounded_capacity(tmp_path):
    store = SQLiteStore(tmp_path / "workload.sqlite3")
    pool = WorkerPool(demo_service(), store, workers=1, capacity=1, poll_interval=.01).start()
    generator = WorkloadGenerator(30, seed=6, namespace="workers", profile="duplicate-replay")
    try:
        result = WorkloadRunner(mode="worker", store=store, pool=pool, concurrency=4, max_retries=100).run(generator)
        assert result.unique_accepted == result.completed + result.failed + result.pending
        assert result.unique_accepted + result.duplicate_submissions + result.rejected + result.unresolved_submissions == 30
        assert result.backpressure_retries > 0
        assert result.mismatches == 0
        assert result.max_inflight_observed <= 4
    finally:
        assert pool.shutdown(timeout=5)


def test_api_runner_uses_authenticated_real_routes(tmp_path):
    token = secrets.token_urlsafe(32)
    app = create_app(service=demo_service(), store=SQLiteStore(tmp_path / "api.sqlite3"),
                     credentials=(Credential(token, "tenant_demo", "tester", "admin"),),
                     settings=Settings(environment="test"), clock=lambda: EVALUATION_CLOCK, capacity=10)
    with TestClient(app) as client:
        result = WorkloadRunner(mode="api", client=client, token=token, concurrency=3).run(
            WorkloadGenerator(15, seed=8, namespace="apiwork", profile="mixed-daily"))
        assert result.unique_accepted == result.completed + result.failed + result.pending
        assert result.unique_accepted + result.duplicate_submissions + result.rejected + result.unresolved_submissions == 15
        assert result.mismatches == 0
        assert result.max_inflight_observed <= 3


def test_synthetic_clock_is_controlled_and_not_an_api_parameter():
    item = WorkloadGenerator(1, namespace="clock", weights={"baseline": 1}).make(0, "baseline")
    history = _signed_input(item.envelope)
    verifier = demo_service()._verifier
    assert verifier.verify(history[0].event, history[0].attestation, clock=EVALUATION_CLOCK).status == EvidenceStatus.AUTHENTICATED
    assert verifier.verify(history[0].event, history[0].attestation, clock=BASE - timedelta(seconds=1)).status == EvidenceStatus.INVALID


def test_rate_applies_to_each_attempt():
    result = WorkloadRunner(mode="direct", rate=50).run(WorkloadGenerator(3, namespace="rate", weights={"baseline": 1}))
    assert result.submission_attempts == 3
    assert result.elapsed_seconds >= .035


def test_burst_profile_pacing_is_bounded():
    result = WorkloadRunner(mode="direct", burst_size=2, burst_pause=.03).run(WorkloadGenerator(3, namespace="burst", weights={"baseline": 1}))
    assert result.submission_attempts == 3 and result.elapsed_seconds >= .025
    with pytest.raises(ValueError):
        WorkloadRunner(mode="direct", burst_size=0)
