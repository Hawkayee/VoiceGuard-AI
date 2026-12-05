"""Benchmark measurements must reconcile against durable results."""
import json
import os
from argparse import Namespace

import pytest

from benchmarks.controlled import DISTINCT_WEIGHTS, run
from benchmarks.api_controlled import run as run_api
from benchmarks.conflict_controlled import history
from benchmarks.fault_controlled import run as run_fault
from benchmarks.keep_awake import prevent_idle_sleep
from examples.audit_demo import SNAPSHOT, demo_service
from src.invariants.engine import evaluate
from src.invariants.replay import InMemoryReplayStore
from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator


def test_controlled_metrics_reconcile(tmp_path):
    args = Namespace(output_dir=tmp_path, namespace="measurement_test", size=12, seed=104,
                     profile="normal", weights=None, workers=2, capacity=4, concurrency=3, timeout=30)
    run(args)
    result = json.loads((tmp_path / "controlled-measurement_test.json").read_text())
    summary, db = result["summary"], result["database"]
    assert result["phase"] == "complete"
    assert summary["unique_accepted"] == summary["completed"] == db["reports"] == 12
    assert db["states"] == {"COMPLETED": 12}
    assert db["replay_without_report"] == db["completed_report_disagreements"] == db["foreign_key_errors"] == 0
    for key in ("end_to_end_seconds", "first_queue_wait_seconds", "successful_attempt_processing_seconds"):
        metric = db[key]
        assert metric["count"] == 12
        assert 0 <= metric["p50"] <= metric["p95"] <= metric["p99"]
    assert result["rates_per_second"]["completed_audits"] > 0
    assert result["cpu"]["process_seconds"] > 0
    assert len(summary["dataset_sha256"]) == 64
    assert (tmp_path / "controlled-measurement_test.csv").exists()


def test_authenticated_http_measurements_reconcile(tmp_path):
    run_api(8, "api_measurement_test", tmp_path, capacity=8, concurrency=2, clients=2)
    result = json.loads((tmp_path / "api-api_measurement_test.json").read_text())
    summary = result["summary"]
    assert summary["unique_accepted"] == summary["completed"] == result["database"]["reports"]
    assert summary["mismatches"] == summary["unresolved_submissions"] == 0
    assert result["request_latency_seconds"]["submission"]["count"] == summary["submission_attempts"]
    assert result["auth_dependency_seconds"]["count"] >= summary["submission_attempts"]
    assert result["request_samples_discarded"] == 0
    assert result["configuration"]["concurrent_http_clients"] == 2


def test_conflict_benchmark_builds_complete_authenticated_history():
    service = demo_service()
    result = evaluate(SNAPSHOT, history(10), service._verifier, clock=EVALUATION_CLOCK,
                      replay_store=InMemoryReplayStore(), required_sources=frozenset({"synthetic_source"}))
    assert result.complete
    assert sum(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings) == 10


def test_distinct_benchmark_uses_valid_unique_conversational_scenarios():
    items = list(WorkloadGenerator(100, seed=104, namespace="distinct_test", weights=DISTINCT_WEIGHTS))
    assert len({item.call_id for item in items}) == 100
    assert all(item.expectation.intake == "accept" for item in items)
    assert {"multi_turn", "long_transcript"} <= {item.scenario for item in items}


@pytest.mark.skipif(os.name != "nt", reason="Windows-only power request")
def test_keep_awake_request_is_scoped():
    with prevent_idle_sleep():
        pass


def test_fault_benchmark_reconciles_failed_and_recovered_jobs(tmp_path):
    result = run_fault(tmp_path)
    assert (result["accepted"], result["completed"], result["failed"], result["reports"]) == (3, 2, 1, 2)
    assert result["lease_recovery_entries"] == 1
    assert result["recovered_token"] > result["stale_token"]
    assert result["recovered_attempts"] == result["injected_failure_attempts"] == 2
    assert result["healthy_state"] == "COMPLETED"
