import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

from examples.audit_demo import BASE, demo_service
from examples.worker_demo import envelope
from src.storage.sqlite_store import BackpressureError, SQLiteStore
from src.workers.pool import WorkerPool


CLOCK = BASE + timedelta(hours=1)


def wait_for(pool, predicate):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        metrics = pool.metrics()
        if predicate(metrics):
            return metrics
        time.sleep(.02)
    pytest.fail(f"worker pool timed out: {pool.metrics()}")


@pytest.fixture
def store(tmp_path):
    return SQLiteStore(tmp_path / "jobs.sqlite3")


def test_independent_jobs_and_metrics(store):
    pool = WorkerPool(demo_service(), store, workers=3, capacity=8)
    jobs = [pool.submit(envelope(i), clock=CLOCK) for i in range(6)]
    pool.start()
    try:
        metrics = wait_for(pool, lambda m: m["completed"] == 6)
        assert len(set(jobs)) == 6
        assert metrics["submitted"] == 6 and metrics["failed"] == 0
        assert sum(metrics["verdicts"].values()) == 6
        assert metrics["latency_seconds"]["p95"] >= 0
    finally:
        assert pool.shutdown(timeout=5)


def test_duplicate_and_capacity_are_atomic(store):
    pool = WorkerPool(demo_service(), store, capacity=1)
    with ThreadPoolExecutor(max_workers=4) as threads:
        jobs = list(threads.map(lambda _: pool.submit(envelope(1), clock=CLOCK), range(4)))
    assert len(set(jobs)) == 1
    with pytest.raises(BackpressureError):
        pool.submit(envelope(2), clock=CLOCK)
    assert pool.metrics()["submitted"] == 1


def test_restart_recovers_pending_and_expired_claim(store):
    pool = WorkerPool(demo_service(), store, capacity=2, lease_seconds=1)
    job = pool.submit(envelope(1), clock=CLOCK)
    store.claim(job, "crashed", lease_seconds=1, now=time.time() - 2)
    restarted = WorkerPool(demo_service(), SQLiteStore(store.path), capacity=2, lease_seconds=1).start()
    try:
        metrics = wait_for(restarted, lambda m: m["completed"] == 1)
        assert metrics["retried"] == 1
        with store.connection() as db:
            assert db.execute("SELECT lease_token FROM jobs WHERE job_id=?", (job,)).fetchone()[0] == 2
    finally:
        assert restarted.shutdown(timeout=5)


def test_retry_exhaustion_and_failure_isolation(store, monkeypatch):
    from src.audit.service import AuditService
    original = AuditService.run
    def broken(self, raw, **kwargs):
        if "worker_call_1" in raw:
            raise RuntimeError("injected")
        return original(self, raw, **kwargs)
    monkeypatch.setattr(AuditService, "run", broken)
    pool = WorkerPool(demo_service(), store, workers=2, max_attempts=2, retry_backoff=.01)
    pool.submit(envelope(1), clock=CLOCK)
    pool.submit(envelope(2), clock=CLOCK)
    pool.start()
    try:
        metrics = wait_for(pool, lambda m: m["failed"] == 1 and m["completed"] == 1)
        assert metrics["retried"] == 1
    finally:
        assert pool.shutdown(timeout=5)


def test_policy_snapshot_survives_registry_change(store):
    import json
    service = demo_service()
    pool = WorkerPool(service, store)
    job = pool.submit(envelope(1), clock=CLOCK)
    original = service._registry.snapshot()
    updated = json.loads(original.canonical_json)
    updated["version"] = "1.0.1"
    service._registry.update(json.dumps(updated))
    pool.start()
    try:
        wait_for(pool, lambda m: m["completed"] == 1)
        with store.connection() as db:
            assert db.execute("SELECT fingerprint FROM reports WHERE job_id=?", (job,)).fetchone()[0] == original.fingerprint
    finally:
        assert pool.shutdown(timeout=5)


def test_concurrent_replay_never_commits_twice(store):
    from examples.audit_demo import make_envelope
    pool = WorkerPool(demo_service(), store, workers=2, max_attempts=1)
    pool.submit(make_envelope("passing", call_id="first"), clock=CLOCK)
    pool.submit(make_envelope("passing", call_id="second"), clock=CLOCK)
    pool.start()
    try:
        metrics = wait_for(pool, lambda m: m["completed"] + m["failed"] == 2)
        assert metrics["completed"] == 1 and metrics["failed"] == 1
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1
    finally:
        assert pool.shutdown(timeout=5)


def test_shutdown_leaves_unclaimed_work_for_restart(store):
    pool = WorkerPool(demo_service(), store)
    pool.submit(envelope(9), clock=CLOCK)
    assert pool.shutdown(timeout=1)
    assert pool.metrics()["pending"] == 1
    with pytest.raises(RuntimeError):
        pool.submit(envelope(10), clock=CLOCK)
    restarted = WorkerPool(demo_service(), store).start()
    try:
        wait_for(restarted, lambda m: m["completed"] == 1)
    finally:
        assert restarted.shutdown(timeout=5)


def test_database_lock_contention_is_explicit(store):
    from src.storage.sqlite_store import StorageError
    short = SQLiteStore(store.path, busy_timeout_ms=20)
    pool = WorkerPool(demo_service(), short)
    with store.transaction():
        with pytest.raises(StorageError):
            pool.submit(envelope(1), clock=CLOCK)
    assert pool.metrics()["submitted"] == 0


def test_expired_worker_cannot_overwrite_recovered_result(store):
    from dataclasses import replace
    from src.audit.service import _signed_input
    from src.storage.sqlite_store import ConflictError
    raw = envelope(3)
    service = demo_service()
    pool = WorkerPool(service, store, lease_seconds=1)
    job = pool.submit(raw, clock=CLOCK)
    stale_token = store.claim(job, "expired", lease_seconds=1, now=time.time() - 2)
    stale_report = replace(service.run(raw, clock=CLOCK), audit_trail_ref="stale")
    pool.start()
    try:
        wait_for(pool, lambda m: m["completed"] == 1)
        with pytest.raises(ConflictError):
            store.finish(job, "expired", stale_token, stale_report, _signed_input(raw))
        with store.connection() as db:
            assert db.execute("SELECT count(*) FROM reports WHERE job_id=?", (job,)).fetchone()[0] == 1
    finally:
        assert pool.shutdown(timeout=5)


def test_shutdown_waits_for_inflight_work(store, monkeypatch):
    import threading
    from src.audit.service import AuditService
    entered, release = threading.Event(), threading.Event()
    original = AuditService.run
    def blocked(self, raw, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(self, raw, **kwargs)
    monkeypatch.setattr(AuditService, "run", blocked)
    pool = WorkerPool(demo_service(), store, workers=1)
    pool.submit(envelope(5), clock=CLOCK)
    pool.start()
    try:
        assert entered.wait(5)
        assert not pool.shutdown(timeout=.01)
        release.set()
        assert pool.shutdown(timeout=5)
        assert pool.metrics()["completed"] == 1
    finally:
        release.set()
        pool.shutdown(timeout=5)


def test_pending_work_is_recovered_by_new_process(store):
    import subprocess
    import sys

    WorkerPool(demo_service(), store).submit(envelope(12), clock=CLOCK)
    code = "\n".join([
        "import sys, time",
        "from examples.audit_demo import demo_service",
        "from src.storage.sqlite_store import SQLiteStore",
        "from src.workers.pool import WorkerPool",
        "p = WorkerPool(demo_service(), SQLiteStore(sys.argv[1])).start()",
        "deadline = time.monotonic() + 10",
        "while p.metrics()['completed'] < 1 and time.monotonic() < deadline: time.sleep(.02)",
        "ok = p.metrics()['completed'] == 1",
        "p.shutdown(timeout=5)",
        "sys.exit(0 if ok else 1)",
    ])
    result = subprocess.run([sys.executable, "-c", code, store.path], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, (result.stdout, result.stderr)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1
