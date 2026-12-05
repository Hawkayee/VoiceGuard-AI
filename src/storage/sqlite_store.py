"""Versioned, parameterized SQLite storage with short write transactions."""

from __future__ import annotations

import json
import hashlib
import math
import time
import uuid
from datetime import datetime, timezone

from src.invariants.authentication import canonical_attestation
from src.policies.compiler import compile_policy
from src.audit.coverage import safe_stored_report
from src.storage.database import SQLiteDatabase, StorageError


class ConflictError(StorageError):
    code = "STORAGE_CONFLICT"


class JobBusyError(StorageError):
    code = "JOB_BUSY"


class BackpressureError(StorageError):
    code = "BACKPRESSURE"


class SQLiteStore(SQLiteDatabase):

    @staticmethod
    def _entry_hash(entry: dict) -> str:
        content = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        return hashlib.sha256(content).hexdigest()

    @classmethod
    def _append(cls, db, entry_id: str, tenant: str, call: str, kind: str, reference: str) -> None:
        last = db.execute("SELECT sequence,entry_hash FROM audit_entries WHERE tenant_id=? AND call_id=? ORDER BY sequence DESC LIMIT 1", (tenant, call)).fetchone()
        entry = {"entry_id": entry_id, "tenant_id": tenant, "call_id": call,
                 "sequence": last[0] + 1 if last else 1, "kind": kind, "reference": reference,
                 "created_at": datetime.now(timezone.utc).isoformat(), "previous_hash": last[1] if last else "0" * 64}
        db.execute("INSERT INTO audit_entries VALUES(?,?,?,?,?,?,?,?,?)", (entry_id, tenant, call, entry["sequence"], kind, reference, entry["created_at"], entry["previous_hash"], cls._entry_hash(entry)))

    def audit_checkpoint(self, tenant: str, call: str) -> tuple[int, str] | None:
        with self.connection() as db:
            row = db.execute("SELECT sequence,entry_hash FROM audit_entries WHERE tenant_id=? AND call_id=? ORDER BY sequence DESC LIMIT 1", (tenant, call)).fetchone()
            return (row[0], row[1]) if row else None

    def verify_audit_chain(self, tenant: str, call: str, *, checkpoint: tuple[int, str] | None = None) -> bool:
        with self.connection() as db:
            rows = db.execute("SELECT * FROM audit_entries WHERE tenant_id=? AND call_id=? ORDER BY sequence", (tenant, call)).fetchall()
        previous = "0" * 64
        trusted_checkpoint_found = checkpoint is None
        for sequence, row in enumerate(rows, 1):
            entry = {key: row[key] for key in ("entry_id", "tenant_id", "call_id", "sequence", "kind", "reference", "created_at", "previous_hash")}
            if row["sequence"] != sequence or row["previous_hash"] != previous or self._entry_hash(entry) != row["entry_hash"]:
                return False
            previous = row["entry_hash"]
            if checkpoint == (sequence, previous):
                trusted_checkpoint_found = True
        return trusted_checkpoint_found

    def begin(self, tenant: str, call: str, input_hash: str, snapshot, *, max_attempts: int = 3, envelope: str | None = None, capacity: int | None = None, evaluation_clock: str | None = None) -> tuple[str, str | None]:
        if type(max_attempts) is not int or not 1 <= max_attempts <= 20:
            raise ValueError("invalid retry limit")
        try:
            verified = compile_policy(snapshot.canonical_json)
        except Exception:
            raise StorageError("Invalid policy snapshot") from None
        if verified.fingerprint != snapshot.fingerprint or verified.bundle.tenant_id != tenant or verified.bundle != snapshot.bundle:
            raise StorageError("Invalid policy snapshot")
        with self.transaction() as db:
            if envelope is not None:
                existing = db.execute("SELECT j.job_id FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id JOIN calls c ON c.tenant_id=j.tenant_id AND c.call_id=j.call_id WHERE j.tenant_id=? AND j.call_id=? AND j.fingerprint=? AND c.input_hash=?", (tenant, call, snapshot.fingerprint, input_hash)).fetchone()
                if existing is None:
                    count = db.execute("SELECT count(*) FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id WHERE j.state IN ('PENDING','PROCESSING','RETRY_PENDING')").fetchone()[0]
                    if capacity is None or count >= capacity:
                        raise BackpressureError("Worker capacity exhausted")
            new_call = db.execute("INSERT OR IGNORE INTO calls VALUES (?,?,?)", (tenant, call, input_hash)).rowcount
            stored = db.execute("SELECT input_hash FROM calls WHERE tenant_id=? AND call_id=?", (tenant, call)).fetchone()
            if stored[0] != input_hash:
                raise ConflictError("Call content conflicts with earlier submission")
            if new_call:
                self._append(db, uuid.uuid4().hex, tenant, call, "CALL_ACCEPTED", call)
            db.execute("INSERT OR IGNORE INTO policies VALUES (?,?,?,?,?)", (tenant, snapshot.bundle.policy_id, snapshot.bundle.version, snapshot.fingerprint, snapshot.canonical_json))
            policy = db.execute("SELECT fingerprint,canonical_json FROM policies WHERE tenant_id=? AND policy_id=? AND version=?", (tenant, snapshot.bundle.policy_id, snapshot.bundle.version)).fetchone()
            if policy is None or policy[0] != snapshot.fingerprint or policy[1] != snapshot.canonical_json:
                raise ConflictError("Policy version conflicts with stored snapshot")
            job_id = uuid.uuid4().hex
            new_job = db.execute("INSERT OR IGNORE INTO jobs(job_id,tenant_id,call_id,fingerprint,state,max_attempts) VALUES(?,?,?,?,'PENDING',?)", (job_id, tenant, call, snapshot.fingerprint, max_attempts)).rowcount
            job = db.execute("SELECT job_id,state FROM jobs WHERE tenant_id=? AND call_id=? AND fingerprint=?", (tenant, call, snapshot.fingerprint)).fetchone()
            if new_job:
                self._append(db, uuid.uuid4().hex, tenant, call, "JOB_CREATED", job[0])
            if envelope is not None:
                timestamp = time.time()
                db.execute("INSERT OR IGNORE INTO job_inputs(job_id,envelope,evaluation_clock,accepted_at,available_at) VALUES(?,?,?,?,?)", (job[0], envelope, evaluation_clock, timestamp, timestamp))
            report = db.execute("SELECT report_json FROM reports WHERE job_id=?", (job[0],)).fetchone()
            return job[0], report[0] if report else None

    def claim(self, job_id: str, owner: str, *, lease_seconds: int = 60, now: float | None = None) -> int:
        if not owner or type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("invalid lease")
        now = time.time() if now is None else now
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError("invalid lease clock")
        with self.transaction() as db:
            row = db.execute("SELECT state,attempt,max_attempts,lease_until,tenant_id,call_id FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if row is None:
                raise StorageError("Unknown job")
            eligible = row[0] in {"PENDING", "RETRY_PENDING"} or (row[0] == "PROCESSING" and row[3] is not None and row[3] <= now)
            if not eligible:
                raise JobBusyError("Job is not available")
            if row[1] >= row[2]:
                db.execute("UPDATE jobs SET state='FAILED',owner=NULL,lease_until=NULL WHERE job_id=?", (job_id,))
                self._append(db, uuid.uuid4().hex, row[4], row[5], "JOB_FAILED", job_id)
                return 0
            db.execute("UPDATE jobs SET state='PROCESSING',attempt=attempt+1,lease_token=lease_token+1,owner=?,lease_until=? WHERE job_id=?", (owner, now + lease_seconds, job_id))
            self._append(db, uuid.uuid4().hex, row[4], row[5], "JOB_CLAIMED", job_id)
            return db.execute("SELECT lease_token FROM jobs WHERE job_id=?", (job_id,)).fetchone()[0]

    def fail(self, job_id: str, owner: str, token: int, *, error_code: str = "PROCESSING_FAILED", now: float | None = None, retry_delay: float = 0) -> None:
        if error_code not in {"PROCESSING_FAILED", "INCOMPLETE_HISTORY", "DETERMINISTIC_ENGINE_FAILURE", "STORAGE_ERROR", "STORAGE_CONFLICT"}:
            raise ValueError("invalid job error code")
        now = time.time() if now is None else now
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError("invalid lease clock")
        if isinstance(retry_delay, bool) or not isinstance(retry_delay, (int, float)) or not math.isfinite(retry_delay) or retry_delay < 0:
            raise ValueError("invalid retry delay")
        with self.transaction() as db:
            changed = db.execute("UPDATE jobs SET state=CASE WHEN attempt>=max_attempts THEN 'FAILED' ELSE 'RETRY_PENDING' END, owner=NULL,lease_until=NULL,last_error_code=? WHERE job_id=? AND state='PROCESSING' AND owner=? AND lease_token=? AND lease_until>?", (error_code, job_id, owner, token, now)).rowcount
            if changed != 1:
                raise ConflictError("Stale job lease")
            db.execute("UPDATE job_inputs SET available_at=? WHERE job_id=?", (now + retry_delay, job_id))
            row = db.execute("SELECT tenant_id,call_id,state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            self._append(db, uuid.uuid4().hex, row[0], row[1], "JOB_" + row[2], job_id)

    def claim_next(self, owner: str, *, lease_seconds: int = 60, tenant: str | None = None) -> tuple | None:
        if not owner or type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("invalid lease")
        now = time.time()
        with self.transaction() as db:
            expired = db.execute("SELECT j.job_id,j.tenant_id,j.call_id FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id WHERE j.state='PROCESSING' AND j.lease_until<=? AND (? IS NULL OR j.tenant_id=?)", (now, tenant, tenant)).fetchall()
            for item in expired:
                db.execute("UPDATE jobs SET state=CASE WHEN attempt>=max_attempts THEN 'FAILED' ELSE 'RETRY_PENDING' END,owner=NULL,lease_until=NULL,last_error_code='LEASE_EXPIRED' WHERE job_id=?", (item[0],))
                self._append(db, uuid.uuid4().hex, item[1], item[2], "JOB_RECOVERED", item[0])
            row = db.execute("SELECT j.job_id,j.tenant_id,j.call_id,j.fingerprint,i.envelope,i.evaluation_clock,p.canonical_json FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id JOIN policies p ON p.tenant_id=j.tenant_id AND p.fingerprint=j.fingerprint WHERE j.state IN ('PENDING','RETRY_PENDING') AND i.available_at<=? AND j.attempt<j.max_attempts AND (? IS NULL OR j.tenant_id=?) ORDER BY i.available_at,j.job_id LIMIT 1", (now, tenant, tenant)).fetchone()
            if row is None:
                return None
            db.execute("UPDATE jobs SET state='PROCESSING',attempt=attempt+1,lease_token=lease_token+1,owner=?,lease_until=? WHERE job_id=?", (owner, now + lease_seconds, row[0]))
            self._append(db, uuid.uuid4().hex, row[1], row[2], "JOB_CLAIMED", row[0])
            token = db.execute("SELECT lease_token FROM jobs WHERE job_id=?", (row[0],)).fetchone()[0]
            return (*row, token)

    def recover_expired(self, *, now: float | None = None) -> int:
        now = time.time() if now is None else now
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not math.isfinite(now):
            raise ValueError("invalid lease clock")
        with self.transaction() as db:
            rows = db.execute("SELECT job_id,tenant_id,call_id FROM jobs WHERE state='PROCESSING' AND lease_until<=?", (now,)).fetchall()
            for row in rows:
                db.execute("UPDATE jobs SET state=CASE WHEN attempt>=max_attempts THEN 'FAILED' ELSE 'RETRY_PENDING' END,owner=NULL,lease_until=NULL,last_error_code='LEASE_EXPIRED' WHERE job_id=?", (row[0],))
                self._append(db, uuid.uuid4().hex, row[1], row[2], "JOB_RECOVERED", row[0])
            return len(rows)

    def get_policy(self, tenant: str, policy_id: str, version: str):
        with self.connection() as db:
            row = db.execute("SELECT fingerprint,canonical_json FROM policies WHERE tenant_id=? AND policy_id=? AND version=?", (tenant, policy_id, version)).fetchone()
        if row is None:
            return None
        try:
            policy = compile_policy(row[1])
        except Exception:
            raise StorageError("Stored policy integrity failure") from None
        if policy.fingerprint != row[0] or policy.bundle.tenant_id != tenant or policy.bundle.policy_id != policy_id or policy.bundle.version != version:
            raise StorageError("Stored policy integrity failure")
        return policy

    def get_report_json(self, tenant: str, audit_id: str) -> str | None:
        with self.connection() as db:
            row = db.execute("SELECT report_json FROM reports WHERE tenant_id=? AND audit_id=?", (tenant, audit_id)).fetchone()
            return safe_stored_report(row[0]) if row else None

    def finish(self, job_id: str, owner: str, token: int, report, history, *, now: float | None = None, processing_seconds: float = 0) -> None:
        """Commit identity, replay, immutable report and completed job together."""
        initial_time = time.time() if now is None else now
        if isinstance(initial_time, bool) or not isinstance(initial_time, (int, float)) or not math.isfinite(initial_time):
            raise ValueError("invalid lease clock")
        with self.transaction() as db:
            job = db.execute("SELECT tenant_id,call_id,fingerprint,state,owner,lease_token,lease_until FROM jobs WHERE job_id=?", (job_id,)).fetchone()
            if job is None or job[3] != "PROCESSING" or job[4] != owner or job[5] != token or job[6] is None or job[6] <= initial_time:
                raise ConflictError("Stale job lease")
            if (report.tenant_id, report.call_id, report.policy_fingerprint) != (job[0], job[1], job[2]) or not report.complete:
                raise ConflictError("Report does not match job")
            for item in history:
                event, attestation = item.event, item.attestation
                if attestation is None or (event.tenant_id, event.call_id) != (job[0], job[1]):
                    raise ConflictError("Invalid event identity")
                digest = hashlib.sha256(canonical_attestation(event, attestation)).hexdigest()
                db.execute("INSERT OR IGNORE INTO event_refs VALUES(?,?,?,?,?,?)", (event.tenant_id, event.source_id, event.event_id, event.call_id, event.sequence, digest))
                existing = db.execute("SELECT call_id,sequence,fingerprint FROM event_refs WHERE tenant_id=? AND source_id=? AND event_id=?", (event.tenant_id, event.source_id, event.event_id)).fetchone()
                if existing is None or tuple(existing) != (event.call_id, event.sequence, digest):
                    raise ConflictError("Event identity conflict")
                db.execute("INSERT OR IGNORE INTO replay VALUES(?,?,?,?,?,?,?,?)", (event.tenant_id, attestation.issuer, attestation.key_id, attestation.nonce, digest, event.call_id, event.event_id, attestation.subject))
                previous = db.execute("SELECT digest,call_id,event_id,subject FROM replay WHERE tenant_id=? AND issuer=? AND key_id=? AND nonce=?", (event.tenant_id, attestation.issuer, attestation.key_id, attestation.nonce)).fetchone()
                if previous is None or tuple(previous) != (digest, event.call_id, event.event_id, attestation.subject):
                    raise ConflictError("Attestation replay conflict")
            db.execute("INSERT INTO reports VALUES(?,?,?,?,?,?,?)", (report.audit_id, job_id, report.tenant_id, report.call_id, report.policy_fingerprint, report.status, report.to_json()))
            for ordinal, finding in enumerate(report.findings):
                db.execute("INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)", (report.audit_id, ordinal, report.tenant_id, report.call_id, finding["rule_id"], finding["event_id"], finding["disposition"], json.dumps(finding, sort_keys=True)))
                for event_id in set(finding["evidence_event_ids"]):
                    db.execute("INSERT INTO evidence_refs VALUES(?,?,?,?,?)", (report.audit_id, ordinal, report.tenant_id, report.call_id, event_id))
            self._append(db, report.audit_trail_ref, report.tenant_id, report.call_id, "AUDIT_COMPLETED", report.audit_id)
            final_time = time.time() if now is None else now
            changed = db.execute("UPDATE jobs SET state='COMPLETED',owner=NULL,lease_until=NULL,last_error_code=NULL WHERE job_id=? AND state='PROCESSING' AND owner=? AND lease_token=? AND lease_until>?", (job_id, owner, token, final_time)).rowcount
            if changed != 1:
                raise ConflictError("Stale job lease")
            db.execute("UPDATE job_inputs SET finished_at=?,processing_seconds=processing_seconds+? WHERE job_id=?", (final_time, processing_seconds, job_id))

    def add_review(self, tenant: str, audit_id: str, reviewer: str, decision: str, created_at: str) -> str:
        if not reviewer or decision not in {"confirmed", "dismissed", "needs_review"}:
            raise ValueError("invalid review")
        with self.transaction() as db:
            report = db.execute("SELECT call_id FROM reports WHERE tenant_id=? AND audit_id=?", (tenant, audit_id)).fetchone()
            if report is None:
                raise StorageError("Report not found")
            review_id = uuid.uuid4().hex
            db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?)", (review_id, audit_id, tenant, reviewer, decision, created_at))
            self._append(db, uuid.uuid4().hex, tenant, report[0], "REVIEW", review_id)
            return review_id
