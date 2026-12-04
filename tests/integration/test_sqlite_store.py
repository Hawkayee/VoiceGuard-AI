import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from examples.audit_demo import BASE, SNAPSHOT, demo_service, make_envelope
from src.errors import ValidationError
from src.storage.persistent_audit import PersistentAuditService
from src.storage.sqlite_store import ConflictError, JobBusyError, SQLiteStore, StorageError


@pytest.fixture
def dbpath():
    with TemporaryDirectory(prefix="voiceguard-test-") as directory:
        yield Path(directory) / "test.sqlite3"


@pytest.fixture
def store(dbpath):
    return SQLiteStore(dbpath, busy_timeout_ms=3000)


def audit(store, scenario="passing"):
    return PersistentAuditService(demo_service(), store).run(make_envelope(scenario), clock=BASE + timedelta(hours=1))


def test_initialize_migrations_and_foreign_keys(store, dbpath):
    SQLiteStore(dbpath)
    with store.connection() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO evidence_refs VALUES('missing',0,'t','c','x')")


def test_persist_reopen_duplicate_and_snapshot(store, dbpath):
    first = audit(store)
    reopened = SQLiteStore(dbpath)
    second = audit(reopened)
    assert first.audit_id == second.audit_id
    assert json.loads(reopened.get_report_json(first.tenant_id, first.audit_id)) == json.loads(first.to_json())
    assert reopened.get_policy(first.tenant_id, first.policy_id, first.policy_version).fingerprint == first.policy_fingerprint
    assert first.audit_trail_ref is not None
    with reopened.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 2
        assert db.execute("SELECT state FROM jobs").fetchone()[0] == "COMPLETED"
        assert db.execute("SELECT kind FROM audit_entries WHERE entry_id=?", (first.audit_trail_ref,)).fetchone()[0] == "AUDIT_COMPLETED"


def test_immutable_snapshot_and_tenant_isolation(store):
    report = audit(store)
    assert store.get_report_json("another_tenant", report.audit_id) is None
    assert store.get_report_json("' OR 1=1 --", report.audit_id) is None
    with store.connection() as db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE policies SET canonical_json='{}'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM audit_entries")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM replay")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE event_refs SET fingerprint='changed'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?)", ("r1", report.audit_id, "other", "reviewer", "confirmed", "now"))


def test_same_call_identity_in_two_tenants_remains_isolated(store):
    from src.policies.compiler import compile_policy
    other_data = json.loads(SNAPSHOT.canonical_json)
    other_data["tenant_id"] = "other_tenant"
    other = compile_policy(json.dumps(other_data))
    first, _ = store.begin("tenant_demo", "shared_call", "first", SNAPSHOT)
    second, _ = store.begin("other_tenant", "shared_call", "second", other)
    assert first != second
    assert store.get_policy("other_tenant", other.bundle.policy_id, other.bundle.version).fingerprint == other.fingerprint


def test_forged_input_does_not_reserve_or_create_job(store):
    with pytest.raises(ValidationError):
        audit(store, "forged")
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0


def test_incomplete_does_not_persist_completed_report(store):
    report = audit(store, "incomplete")
    assert not report.complete and report.audit_trail_ref is None
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM calls").fetchone()[0] == 0


def test_incomplete_first_submission_does_not_block_later_complete_call(store):
    service = PersistentAuditService(demo_service(), store)
    first = service.run(make_envelope("incomplete", call_id="same_call"), clock=BASE + timedelta(hours=1))
    second = service.run(make_envelope("passing", call_id="same_call"), clock=BASE + timedelta(hours=1))
    assert not first.complete and first.status == "REVIEW_REQUIRED"
    assert second.complete and second.audit_trail_ref is not None


def test_unexpected_engine_failure_is_retryable_without_replay_reservation(store, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("sensitive error text")
    monkeypatch.setattr("src.audit.service.evaluate", broken)
    report = audit(store)
    assert report.status == "REVIEW_REQUIRED" and not report.complete
    with store.connection() as db:
        assert tuple(db.execute("SELECT state,last_error_code FROM jobs").fetchone()) == ("RETRY_PENDING", "DETERMINISTIC_ENGINE_FAILURE")
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0


def test_preflight_exception_never_returns_unpersisted_compliance(store, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("unexpected failure")
    monkeypatch.setattr("src.storage.persistent_audit.evaluate", broken)
    with pytest.raises(StorageError, match="Audit preflight failed"):
        audit(store)
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0


def test_conflicting_payload_for_same_call_rejected(store):
    audit(store)
    raw = json.loads(make_envelope("passing"))
    raw["submission"]["submitted_at"] = "2026-01-01T02:00:00Z"
    with pytest.raises(ConflictError):
        PersistentAuditService(demo_service(), store).run(json.dumps(raw), clock=BASE + timedelta(hours=1))


def test_signed_history_can_be_reevaluated_under_new_pinned_policy(store):
    service = demo_service()
    persistent = PersistentAuditService(service, store)
    raw = make_envelope("passing")
    original = persistent.run(raw, clock=BASE + timedelta(hours=1))
    data = json.loads(SNAPSHOT.canonical_json)
    data["version"] = "1.0.1"
    updated = service._registry.update(json.dumps(data))
    reevaluated = persistent.run(raw, clock=BASE + timedelta(hours=1))
    assert reevaluated.audit_id != original.audit_id
    assert reevaluated.policy_fingerprint == updated.fingerprint
    assert reevaluated.history_policy_fingerprint == original.policy_fingerprint
    assert store.get_report_json(original.tenant_id, original.audit_id) is not None
    assert store.get_report_json(reevaluated.tenant_id, reevaluated.audit_id) is not None
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 2


def test_cross_call_nonce_and_event_reuse_after_reopen(store, dbpath):
    audit(store)
    with pytest.raises(ConflictError):
        audit(SQLiteStore(dbpath), "suspicious")
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 2


def test_concurrent_duplicates_single_report(store):
    def run(_):
        try:
            return audit(store).audit_id
        except JobBusyError:
            return None
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, range(16)))
    ids = {value for value in results if value is not None}
    assert len(ids) == 1
    assert audit(store).audit_id in ids
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1


def test_concurrent_cross_call_replay_only_one_commits(store):
    def run(scenario):
        try:
            return audit(store, scenario).audit_id
        except ConflictError:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(run, ("passing", "suspicious")))
    assert sum(value is not None for value in outcomes) == 1
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 1


def test_duplicate_submissions_across_processes(store, dbpath):
    code = "\n".join([
        "import sys",
        "from datetime import timedelta",
        "from examples.audit_demo import BASE, demo_service, make_envelope",
        "from src.storage.sqlite_store import SQLiteStore, JobBusyError",
        "from src.storage.persistent_audit import PersistentAuditService",
        "try:",
        " print(PersistentAuditService(demo_service(), SQLiteStore(sys.argv[1])).run(make_envelope('passing'), clock=BASE+timedelta(hours=1)).audit_id)",
        "except JobBusyError:",
        " print('busy')",
    ])
    processes = [subprocess.Popen([sys.executable, "-c", code, str(dbpath)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    results = [process.communicate(timeout=20) for process in processes]
    assert all(process.returncode == 0 for process in processes), results
    ids = {stdout.strip() for stdout, _ in results} - {"busy"}
    assert len(ids) == 1
    assert audit(store).audit_id in ids


def test_lease_expiry_during_commit_rolls_back(store, monkeypatch):
    from src.audit.service import _signed_input
    raw = make_envelope("passing")
    report = replace(demo_service().run(raw, clock=BASE + timedelta(hours=1)), audit_trail_ref="testtrace")
    job, _ = store.begin("tenant_demo", report.call_id, "digest", SNAPSHOT)
    token = store.claim(job, "worker", lease_seconds=1, now=100.0)
    moments = iter((100.5, 101.1))
    monkeypatch.setattr("src.storage.sqlite_store.time.time", lambda: next(moments, 101.1))
    with pytest.raises(ConflictError):
        store.finish(job, "worker", token, report, _signed_input(raw))
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0


def test_failure_rolls_back_report_and_replay_then_retry(store):
    with store.transaction() as db:
        db.execute("CREATE TRIGGER test_injected_failure BEFORE INSERT ON findings BEGIN SELECT RAISE(ABORT,'test'); END")
    with pytest.raises(StorageError):
        audit(store, "violation")
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM reports").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM replay").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM event_refs").fetchone()[0] == 0
        assert db.execute("SELECT state FROM jobs").fetchone()[0] == "RETRY_PENDING"
    with store.transaction() as db:
        db.execute("DROP TRIGGER test_injected_failure")
    report = audit(store, "violation")
    assert report.status == "VIOLATION"


def test_expired_lease_recovery_and_fencing(store):
    job, _ = store.begin("tenant_demo", "job_call", "digest", SNAPSHOT, max_attempts=2)
    token1 = store.claim(job, "first", lease_seconds=1, now=100.0)
    assert store.recover_expired(now=102.0) == 1
    token2 = store.claim(job, "second", lease_seconds=1, now=102.0)
    assert token2 > token1
    with pytest.raises(ConflictError):
        store.fail(job, "first", token1, now=102.5)
    store.fail(job, "second", token2, now=102.5)
    with store.connection() as db:
        assert db.execute("SELECT state FROM jobs WHERE job_id=?", (job,)).fetchone()[0] == "FAILED"


def test_expired_worker_cannot_mark_failure_before_reclaim(store):
    job, _ = store.begin("tenant_demo", "expired_call", "digest", SNAPSHOT)
    token = store.claim(job, "worker", lease_seconds=1, now=100.0)
    with pytest.raises(ConflictError):
        store.fail(job, "worker", token, now=101.0)
    assert store.recover_expired(now=101.0) == 1


def test_locked_database_reports_failure(store):
    short_timeout = SQLiteStore(store.path, busy_timeout_ms=50)
    with store.transaction():
        with pytest.raises(StorageError):
            short_timeout.begin("tenant_demo", "other_call", "digest", SNAPSHOT)


def test_semantic_inference_does_not_hold_sqlite_write_lock(store):
    from threading import Event
    from src.semantic.detectors import LexicalDetector
    entered, resume = Event(), Event()
    class BlockingDetector:
        def __init__(self):
            self.inner = LexicalDetector()
            self.version, self.artifact_hash = self.inner.version, self.inner.artifact_hash
        def detect(self, *args, **kwargs):
            entered.set()
            assert resume.wait(5)
            return self.inner.detect(*args, **kwargs)
    service = demo_service()
    service._detectors["lexical_v1"] = BlockingDetector()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(PersistentAuditService(service, store).run, make_envelope("suspicious"), clock=BASE + timedelta(hours=1))
        try:
            assert entered.wait(5)
            job_id, _ = store.begin("tenant_demo", "separate_call", "digest", SNAPSHOT)
            assert job_id
        finally:
            resume.set()
        assert future.result(timeout=5).status == "REVIEW_REQUIRED"


def test_review_is_append_only_and_original_unchanged(store):
    report = audit(store)
    before = store.get_report_json(report.tenant_id, report.audit_id)
    store.add_review(report.tenant_id, report.audit_id, "reviewer", "confirmed", "2026-01-01T00:00:00Z")
    assert store.get_report_json(report.tenant_id, report.audit_id) == before
    with pytest.raises(StorageError):
        store.add_review("another", report.audit_id, "reviewer", "confirmed", "2026-01-01T00:00:00Z")


def test_audit_checkpoint_detects_tail_deletion(store):
    report = audit(store)
    checkpoint = store.audit_checkpoint(report.tenant_id, report.call_id)
    assert store.verify_audit_chain(report.tenant_id, report.call_id, checkpoint=checkpoint)
    with store.transaction() as db:
        db.execute("DROP TRIGGER audit_entries_no_delete")
        db.execute("DELETE FROM audit_entries WHERE entry_id=?", (report.audit_trail_ref,))
    assert not store.verify_audit_chain(report.tenant_id, report.call_id, checkpoint=checkpoint)
    assert store.verify_audit_chain(report.tenant_id, report.call_id)  # Tail loss is invisible without checkpoint.


def test_audit_chain_detects_modified_entry(store):
    report = audit(store)
    checkpoint = store.audit_checkpoint(report.tenant_id, report.call_id)
    with store.transaction() as db:
        db.execute("DROP TRIGGER audit_entries_no_update")
        db.execute("UPDATE audit_entries SET reference='tampered' WHERE entry_id=?", (report.audit_trail_ref,))
    assert not store.verify_audit_chain(report.tenant_id, report.call_id, checkpoint=checkpoint)


def test_report_storage_excludes_raw_transcript(store):
    report = audit(store, "suspicious")
    assert report.status == "REVIEW_REQUIRED"
    with store.connection() as db:
        assert "idiot" not in db.execute("SELECT report_json FROM reports").fetchone()[0].lower()
        assert "idiot" not in str([tuple(row) for row in db.execute("SELECT * FROM event_refs")]).lower()
