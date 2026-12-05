"""Durable bounded SQLite job processing for a single local deployment."""

from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import uuid
from dataclasses import replace
from datetime import datetime, timezone

from src.audit.service import AuditService, _signed_input
from src.errors import ValidationError
from src.invariants.authentication import EvidenceStatus
from src.invariants.engine import evaluate
from src.invariants.replay import InMemoryReplayStore
from src.policies.compiler import compile_policy
from src.policies.registry import PolicyRegistry
from src.storage.sqlite_store import SQLiteStore, StorageError


class WorkerPool:
    """Fixed threads poll durable jobs. Capacity counts all nonterminal jobs."""

    def __init__(self, service: AuditService, store: SQLiteStore, *, workers: int = 2,
                 capacity: int = 100, max_attempts: int = 3, lease_seconds: int = 60,
                 retry_backoff: float = 0.1, poll_interval: float = 0.05):
        if not isinstance(service, AuditService) or not isinstance(store, SQLiteStore):
            raise ValueError("configured service and store required")
        if type(workers) is not int or not 1 <= workers <= 64 or type(capacity) is not int or not 1 <= capacity <= 100000:
            raise ValueError("invalid worker count or capacity")
        if type(max_attempts) is not int or not 1 <= max_attempts <= 20 or type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("invalid retries or lease")
        if any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x <= 0 for x in (retry_backoff, poll_interval)):
            raise ValueError("invalid timing")
        self.service, self.store = service, store
        self.workers, self.capacity, self.max_attempts = workers, capacity, max_attempts
        self.lease_seconds, self.retry_backoff, self.poll_interval = lease_seconds, retry_backoff, poll_interval
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._lock = threading.Lock()
        self._active = 0
        self._started = time.monotonic()

    def _history_policy(self, history, snapshot):
        selector = history[0].event.policy_selector
        if selector and (selector.policy_id, selector.version, selector.content_hash) != (snapshot.bundle.policy_id, snapshot.bundle.version, snapshot.fingerprint):
            historical = self.store.get_policy(history[0].event.tenant_id, selector.policy_id, selector.version)
            if historical is None or historical.fingerprint != selector.content_hash or historical.bundle.policy_id != snapshot.bundle.policy_id:
                raise ValidationError("Historical policy cannot be verified")
            return historical
        return None

    def submit(self, raw: str | bytes, *, clock: datetime | None = None) -> str:
        if self._stop.is_set():
            raise RuntimeError("Worker pool is stopping")
        now = datetime.now(timezone.utc) if clock is None else clock
        if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("timezone-aware clock required")
        history = _signed_input(raw)
        snapshot = self.service._registry.snapshot()
        if history[0].event.tenant_id != snapshot.bundle.tenant_id:
            raise ValidationError("Invalid signed audit submission")
        for item in history:
            try:
                result = self.service._verifier.verify(item.event, item.attestation, clock=now)
            except Exception:
                raise ValidationError("Evidence authentication failed") from None
            if result.status != EvidenceStatus.AUTHENTICATED or not result.authorization_scoped:
                raise ValidationError("Evidence authentication failed")
        historical = self._history_policy(history, snapshot)
        result = evaluate(snapshot, history, self.service._verifier, clock=now, replay_store=InMemoryReplayStore(),
                          required_sources=self.service._required_sources, history_policy=historical)
        if not result.complete:
            raise ValidationError("Incomplete signed history")
        envelope = json.dumps(json.loads(raw), sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
        digest = hashlib.sha256(envelope.encode("utf-8")).hexdigest()
        job, _ = self.store.begin(history[0].event.tenant_id, history[0].event.call_id, digest, snapshot,
                                  max_attempts=self.max_attempts, envelope=envelope, capacity=self.capacity,
                                  evaluation_clock=clock.isoformat() if clock else None)
        return job

    def submit_batch(self, envelopes, *, clock: datetime | None = None):
        """Yield per-item results; admission is atomic per call, not per batch."""
        for raw in envelopes:
            try:
                yield self.submit(raw, clock=clock), None
            except (StorageError, ValidationError, ValueError) as exc:
                yield None, exc

    def start(self):
        with self._lock:
            if self._threads or self._stop.is_set():
                raise RuntimeError("Worker pool already started or stopped")
            for _ in range(self.workers):
                thread = threading.Thread(target=self._work, name="voiceguard-worker", daemon=False)
                self._threads.append(thread)
                thread.start()
        return self

    def _work(self):
        owner = uuid.uuid4().hex
        while not self._stop.is_set():
            try:
                job = self.store.claim_next(owner, lease_seconds=self.lease_seconds, tenant=self.service._registry.snapshot().bundle.tenant_id)
            except StorageError:
                self._stop.wait(self.poll_interval)
                continue
            if job is None:
                self._stop.wait(self.poll_interval)
                continue
            with self._lock:
                self._active += 1
            started = time.monotonic()
            job_id, tenant, call, fingerprint, raw, evaluation_clock, policy_json, token = job
            try:
                snapshot = compile_policy(policy_json)
                if snapshot.fingerprint != fingerprint or snapshot.bundle.tenant_id != tenant:
                    raise StorageError("Stored policy integrity failure")
                history = _signed_input(raw)
                historical = self._history_policy(history, snapshot)
                stage = AuditService(PolicyRegistry(snapshot), self.service._verifier, InMemoryReplayStore(),
                                     self.service._required_sources, self.service._detectors, history_policy=historical)
                clock = datetime.fromisoformat(evaluation_clock) if evaluation_clock else None
                report = stage.run(raw, clock=clock)
                if not report.complete or any(e.code == "DETERMINISTIC_ENGINE_FAILURE" for e in report.engine_errors):
                    raise StorageError("Audit incomplete")
                report = replace(report, audit_trail_ref=uuid.uuid4().hex)
                self.store.finish(job_id, owner, token, report, history, processing_seconds=time.monotonic() - started)
            except Exception:
                try:
                    self.store.fail(job_id, owner, token, retry_delay=self.retry_backoff * min(2 ** (token - 1), 1024))
                except StorageError:
                    pass  # Expiry or contention leaves recovery to a later poll.
            finally:
                with self._lock:
                    self._active -= 1

    def shutdown(self, *, timeout: float | None = None) -> bool:
        """Stop claiming, finish in-flight work, and report whether all threads stopped."""
        self._stop.set()
        deadline = None if timeout is None else time.monotonic() + timeout
        for thread in self._threads:
            thread.join(None if deadline is None else max(0, deadline - time.monotonic()))
        return all(not thread.is_alive() for thread in self._threads)

    @property
    def active_workers(self) -> int:
        """Number of active workers in this process, not the database."""
        with self._lock:
            return self._active

    def metrics(self) -> dict:
        with self.store.connection() as db:
            rows = db.execute("SELECT j.state,count(*) FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id GROUP BY j.state").fetchall()
            states = dict(rows)
            verdicts = dict(db.execute("SELECT r.verdict,count(*) FROM reports r JOIN job_inputs i ON i.job_id=r.job_id GROUP BY r.verdict").fetchall())
            retries = db.execute("SELECT coalesce(sum(max(j.attempt-1,0)),0) FROM jobs j JOIN job_inputs i ON i.job_id=j.job_id").fetchone()[0]
            duration = db.execute("SELECT coalesce(sum(processing_seconds),0) FROM job_inputs").fetchone()[0]
            completed = states.get("COMPLETED", 0)
            latency = {}
            for name, percentile in (("p50", .50), ("p95", .95), ("p99", .99)):
                offset = max(0, math.ceil(percentile * completed) - 1)
                row = db.execute("SELECT finished_at-accepted_at FROM job_inputs WHERE finished_at IS NOT NULL ORDER BY finished_at-accepted_at LIMIT 1 OFFSET ?", (offset,)).fetchone()
                latency[name] = row[0] if row else None
        with self._lock:
            active = self._active
        elapsed = max(time.monotonic() - self._started, 1e-9)
        return {"submitted": sum(states.values()), "completed": completed, "failed": states.get("FAILED", 0),
                "retried": retries, "pending": states.get("PENDING", 0) + states.get("RETRY_PENDING", 0),
                "processing": states.get("PROCESSING", 0), "queue_depth": states.get("PENDING", 0) + states.get("RETRY_PENDING", 0),
                "active_workers": active, "processing_seconds": duration, "throughput_per_second": completed / elapsed,
                "latency_seconds": latency, "verdicts": verdicts}
