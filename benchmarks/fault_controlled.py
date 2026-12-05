"""Bounded synthetic fault and expired-lease recovery measurement."""
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import demo_service
from src.audit.service import AuditService
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool
from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator


def run(output_dir):
    output = Path(output_dir) / "fault-p6.json"
    if output.exists():
        raise FileExistsError("Fault benchmark output already exists")
    generator = WorkloadGenerator(3, namespace="p6fault", weights={"baseline": 1})
    inputs = list(generator)
    original = AuditService.run
    broken_call = inputs[1].call_id
    def injected(self, raw, **kwargs):
        if broken_call in raw:
            raise RuntimeError("synthetic injected worker failure")
        return original(self, raw, **kwargs)
    with TemporaryDirectory(prefix="voiceguard-fault-") as directory:
        store = SQLiteStore(Path(directory) / "fault.sqlite3")
        pool = WorkerPool(demo_service(), store, workers=2, capacity=4, max_attempts=2,
                          lease_seconds=1, retry_backoff=.01, poll_interval=.01)
        jobs = [pool.submit(item.envelope, clock=EVALUATION_CLOCK) for item in inputs]
        old_token = store.claim(jobs[0], "simulated-crashed-worker", lease_seconds=1, now=time.time() - 2)
        AuditService.run = injected
        started = time.monotonic()
        recovered_at = None
        try:
            pool.start()
            deadline = started + 30
            while time.monotonic() < deadline:
                with store.connection() as db:
                    rows = {row["job_id"]: dict(row) for row in db.execute("SELECT job_id,state,attempt,lease_token FROM jobs")}
                if rows[jobs[0]]["state"] == "COMPLETED" and recovered_at is None:
                    recovered_at = time.monotonic() - started
                if all(rows[job]["state"] in {"COMPLETED", "FAILED"} for job in jobs):
                    break
                time.sleep(.01)
            else:
                raise TimeoutError("Fault benchmark did not settle")
            with store.connection() as db:
                reports = db.execute("SELECT count(*) FROM reports").fetchone()[0]
                recovered = db.execute("SELECT count(*) FROM audit_entries WHERE kind='JOB_RECOVERED'").fetchone()[0]
            result = {"scenario": "expired lease, injected two-attempt worker failure, independent healthy call",
                "accepted": len(jobs), "completed": sum(row["state"] == "COMPLETED" for row in rows.values()),
                "failed": sum(row["state"] == "FAILED" for row in rows.values()), "reports": reports,
                "recovery_seconds_after_pool_start": recovered_at, "lease_recovery_entries": recovered,
                "stale_token": old_token, "recovered_token": rows[jobs[0]]["lease_token"],
                "recovered_attempts": rows[jobs[0]]["attempt"], "injected_failure_attempts": rows[jobs[1]]["attempt"],
                "healthy_state": rows[jobs[2]]["state"], "settled_seconds": time.monotonic() - started}
        finally:
            try:
                pool.shutdown()
            finally:
                AuditService.run = original
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    print(json.dumps(result, sort_keys=True))
    return result


if __name__ == "__main__":
    run("benchmarks/results")
