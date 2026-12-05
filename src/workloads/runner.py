"""Bounded synthetic workload execution against the real audit adapters."""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Iterator

from examples.audit_demo import demo_service
from src.audit.service import AuditService
from src.errors import ValidationError
from src.invariants.replay import InMemoryReplayStore
from src.models.contracts import MAX_JSON_BYTES
from src.storage.sqlite_store import BackpressureError, ConflictError, SQLiteStore, StorageError
from src.workers.pool import WorkerPool
from src.workloads.generator import EVALUATION_CLOCK, WorkItem, WorkloadGenerator, update_fingerprint


def bounded_batches(items: Iterable[WorkItem], *, batch_size: int = 10) -> Iterator[list[WorkItem]]:
    """Bound batch count and actual serialized API request bytes."""
    if type(batch_size) is not int or not 1 <= batch_size <= 10:
        raise ValueError("batch size must be between 1 and 10")
    batch: list[WorkItem] = []
    length = len('{"submissions":[]}')
    for item in items:
        size = len(item.envelope.encode("utf-8"))
        if size + len('{"submissions":[]}') > MAX_JSON_BYTES:
            raise ValueError("single envelope exceeds batch byte limit")
        if batch and (len(batch) == batch_size or length + 1 + size > MAX_JSON_BYTES):
            yield batch
            batch, length = [], len('{"submissions":[]}')
        length += size + (1 if batch else 0)
        batch.append(item)
    if batch:
        yield batch


@dataclass
class RunSummary:
    submission_attempts: int = 0
    unique_accepted: int = 0
    duplicate_submissions: int = 0
    rejected: int = 0
    completed: int = 0
    incomplete_reviews: int = 0
    failed: int = 0
    pending: int = 0
    retried_jobs: int = 0
    job_retry_attempts: int = 0
    backpressure_retries: int = 0
    backpressure_rejections: int = 0
    unresolved_submissions: int = 0
    unaccounted_items: int = 0
    mismatches: int = 0
    expected_unchecked: int = 0
    max_inflight_observed: int = 0
    verdicts: Counter = field(default_factory=Counter)
    scenario_counts: Counter = field(default_factory=Counter)
    mismatch_scenarios: Counter = field(default_factory=Counter)
    dataset_sha256: str = ""
    elapsed_seconds: float = 0

    def to_dict(self):
        return {key: dict(value) if isinstance(value, Counter) else value for key, value in vars(self).items()}


class WorkloadRunner:
    """At most `concurrency` durable jobs are retained while processing."""
    def __init__(self, *, mode: str, store: SQLiteStore | None = None, pool: WorkerPool | None = None,
                 client=None, token: str | None = None, concurrency: int = 4,
                 rate: float | None = None, max_retries: int = 20, timeout: float = 30,
                 burst_size: int | None = None, burst_pause: float = .5):
        if mode not in {"direct", "worker", "api"} or type(concurrency) is not int or not 1 <= concurrency <= 64:
            raise ValueError("invalid mode or concurrency")
        if rate is not None and (isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0 < rate <= 1_000_000):
            raise ValueError("invalid rate")
        if type(max_retries) is not int or not 0 <= max_retries <= 1000 or not 0 < timeout <= 3600:
            raise ValueError("invalid retry or timeout limit")
        if burst_size is not None and (type(burst_size) is not int or not 1 <= burst_size <= 10000):
            raise ValueError("invalid burst size")
        if isinstance(burst_pause, bool) or not isinstance(burst_pause, (int, float)) or not 0 < burst_pause <= 3600:
            raise ValueError("invalid burst pause")
        if mode == "worker" and (not isinstance(store, SQLiteStore) or not isinstance(pool, WorkerPool)):
            raise ValueError("worker mode requires configured store and pool")
        if mode == "api" and (client is None or not token):
            raise ValueError("API mode requires a client and credential")
        self.mode, self.store, self.pool, self.client, self.token = mode, store, pool, client, token
        self.concurrency, self.rate, self.max_retries, self.timeout = concurrency, rate, max_retries, timeout
        self.burst_size, self.burst_pause = burst_size, burst_pause
        self._service = demo_service()
        self.last_summary: RunSummary | None = None

    def _submit(self, item: WorkItem):
        if self.mode == "worker":
            return self.pool.submit(item.envelope, clock=EVALUATION_CLOCK)
        import httpx
        try:
            response = self.client.post("/v1/calls", content=item.envelope, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        except httpx.RequestError:
            raise StorageError("API submission unavailable") from None
        if response.status_code == 429:
            raise BackpressureError("capacity")
        if response.status_code in {400, 401, 403, 409, 413, 422}:
            raise ValidationError("synthetic input rejected")
        if response.status_code != 202:
            raise StorageError("API submission unavailable")
        return response.json()["job_id"]

    def _status(self, job_id: str):
        if self.mode == "worker":
            with self.store.connection() as db:
                row = db.execute("SELECT j.state,j.attempt,r.report_json FROM jobs j LEFT JOIN reports r ON r.job_id=j.job_id WHERE j.job_id=?", (job_id,)).fetchone()
            if row is None:
                raise StorageError("Job not found")
            return row[0], row[1], json.loads(row[2]) if row[2] else None
        import httpx
        try:
            response = self.client.get("/v1/jobs/" + job_id, headers={"Authorization": "Bearer " + self.token})
        except httpx.RequestError:
            raise StorageError("Job status unavailable") from None
        if response.status_code != 200:
            raise StorageError("Job status unavailable")
        data = response.json()
        report = None
        if data["state"] == "COMPLETED":
            try:
                result = self.client.get("/v1/audits/" + data["audit_id"], headers={"Authorization": "Bearer " + self.token})
            except httpx.RequestError:
                raise StorageError("Report unavailable") from None
            if result.status_code != 200:
                raise StorageError("Report unavailable")
            report = result.json()
        return data["state"], data["attempt"], report

    @staticmethod
    def _compare(item: WorkItem, report: dict, summary: RunSummary):
        expected = item.expectation
        findings = {(f.get("rule_id"), f.get("finding_type")) for f in report.get("findings", [])}
        coverage = {(c.get("policy_id"), c.get("outcome")) for c in report.get("policy_coverage", [])}
        if ((expected.verdict is not None and report["status"] != expected.verdict)
                or (expected.speech_coverage is not None and report.get("speech_coverage") != expected.speech_coverage)
                or not set(expected.findings) <= findings or not set(expected.coverage) <= coverage):
            summary.mismatches += 1
            summary.mismatch_scenarios[item.scenario] += 1

    def run(self, generator: WorkloadGenerator) -> RunSummary:
        summary = RunSummary()
        self.last_summary = summary
        digest = hashlib.sha256()
        started = time.monotonic()
        pending: dict[str, tuple[WorkItem, float]] = {}
        try:
            return self._run(generator, summary, digest, started, pending)
        except BaseException:
            summary.pending += len(pending)
            summary.expected_unchecked += len(pending)
            summary.unaccounted_items = max(0, sum(summary.scenario_counts.values()) - summary.unique_accepted - summary.duplicate_submissions - summary.rejected - summary.unresolved_submissions)
            summary.dataset_sha256 = digest.hexdigest()
            summary.elapsed_seconds = time.monotonic() - started
            raise

    def _run(self, generator, summary, digest, started, pending) -> RunSummary:
        last_accepted = False
        last_job = None
        next_submission = started
        attempts_scheduled = 0

        def throttle():
            nonlocal next_submission, attempts_scheduled
            if self.burst_size and attempts_scheduled and attempts_scheduled % self.burst_size == 0:
                time.sleep(self.burst_pause)
            if self.rate:
                delay = next_submission - time.monotonic()
                while delay > 0:
                    time.sleep(delay)
                    delay = next_submission - time.monotonic()
                next_submission = max(next_submission, time.monotonic()) + 1 / self.rate
            attempts_scheduled += 1

        def poll(wait: bool = False):
            while pending:
                progressed = False
                for job, (item, accepted_at) in list(pending.items()):
                    try:
                        state, attempt, report = self._status(job)
                    except (StorageError, OSError):
                        state, attempt, report = "UNAVAILABLE", 0, None
                    if state == "COMPLETED" and report is not None:
                        summary.completed += 1
                        summary.retried_jobs += int(attempt > 1)
                        summary.job_retry_attempts += max(0, attempt - 1)
                        summary.verdicts[report["status"]] += 1
                        self._compare(item, report, summary)
                        del pending[job]
                        progressed = True
                    elif state == "FAILED":
                        summary.failed += 1
                        summary.retried_jobs += int(attempt > 1)
                        summary.job_retry_attempts += max(0, attempt - 1)
                        summary.expected_unchecked += 1
                        del pending[job]
                        progressed = True
                    elif time.monotonic() - accepted_at >= self.timeout:
                        summary.pending += 1
                        summary.expected_unchecked += 1
                        del pending[job]
                        progressed = True
                if not wait or progressed or not pending:
                    return
                time.sleep(.02)

        for item in generator:
            summary.scenario_counts[item.scenario] += 1
            update_fingerprint(digest, item)
            while len(pending) >= self.concurrency:
                poll(wait=True)
            if self.mode == "direct":
                throttle()
                summary.submission_attempts += 1
                if item.scenario == "duplicate" and last_accepted:
                    summary.duplicate_submissions += 1
                    continue
                stage = AuditService(self._service._registry, self._service._verifier, InMemoryReplayStore(), self._service._required_sources, self._service._detectors)
                try:
                    report = stage.run(item.envelope, clock=EVALUATION_CLOCK)
                except ValidationError:
                    summary.rejected += 1
                    if item.expectation.intake == "accept":
                        summary.mismatches += 1
                        summary.mismatch_scenarios[item.scenario] += 1
                    last_accepted = False
                    continue
                summary.unique_accepted += 1
                if not report.complete:
                    summary.incomplete_reviews += 1
                    summary.expected_unchecked += 1
                    last_accepted = True
                    continue
                if item.expectation.intake == "reject":
                    summary.mismatches += 1
                    summary.mismatch_scenarios[item.scenario] += 1
                summary.completed += 1
                summary.verdicts[report.status] += 1
                self._compare(item, json.loads(report.to_json()), summary)
                last_accepted = True
                continue

            job = None
            failure_kind = "rejected"
            for attempt in range(self.max_retries + 1):
                throttle()
                summary.submission_attempts += 1
                try:
                    job = self._submit(item)
                    break
                except BackpressureError:
                    failure_kind = "capacity"
                    if attempt == self.max_retries:
                        break
                    summary.backpressure_retries += 1
                    poll()
                    time.sleep(.02)
                except ValidationError:
                    failure_kind = "rejected"
                    break
                except ConflictError:
                    failure_kind = "rejected"
                    break
                except StorageError:
                    failure_kind = "unresolved"
                    if attempt == self.max_retries:
                        break
                    poll()
                    time.sleep(.02)
            if job is None:
                if failure_kind == "unresolved":
                    summary.unresolved_submissions += 1
                    summary.expected_unchecked += 1
                    last_accepted, last_job = False, None
                    continue
                summary.rejected += 1
                summary.backpressure_rejections += int(failure_kind == "capacity")
                if item.expectation.intake == "accept":
                    summary.mismatches += 1
                    summary.mismatch_scenarios[item.scenario] += 1
                last_accepted = False
                last_job = None
                continue
            if item.scenario == "duplicate" and last_accepted and job == last_job:
                summary.duplicate_submissions += 1
                continue
            summary.unique_accepted += 1
            if item.expectation.intake == "reject":
                summary.mismatches += 1
                summary.mismatch_scenarios[item.scenario] += 1
            pending[job] = (item, time.monotonic())
            summary.max_inflight_observed = max(summary.max_inflight_observed, len(pending))
            last_accepted = True
            last_job = job
            poll()
        while pending:
            poll(wait=True)
        summary.dataset_sha256 = digest.hexdigest()
        summary.elapsed_seconds = time.monotonic() - started
        return summary
