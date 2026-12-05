"""Small synthetic workload; no throughput or capacity claim."""

import json
import time
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import BASE, _event, _sign, attach_speech_capture, demo_service
from src.invariants.engine import completion_digest
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool


def envelope(number: int) -> str:
    call = f"worker_call_{number}"
    first = _event(1, "call_started", {}, call_id=call).model_copy(update={"event_id": f"{call}_1"})
    first_signed = _sign(first)
    manifest = {"preceding_event_count": 1, "sources": [{"source_id": "synthetic_source", "event_count": 1}], "events_sha256": completion_digest((first_signed,))}
    last = _event(2, "call_ended", {"completion": manifest}, call_id=call).model_copy(update={"event_id": f"{call}_2"})
    signed = (first_signed, attach_speech_capture(_sign(last), (first_signed,)))
    return json.dumps({"submission": {"schema_version": "CallAuditSubmission.v1", "submission_id": call, "tenant_id": "tenant_demo", "submitted_at": (BASE + timedelta(hours=1)).isoformat(), "events": [x.event.model_dump(mode="json") for x in signed]}, "attestations": [x.attestation.model_dump(mode="json") for x in signed]})


def main():
    with TemporaryDirectory(prefix="voiceguard-workers-") as directory:
        pool = WorkerPool(demo_service(), SQLiteStore(Path(directory) / "workers.sqlite3"), workers=3, capacity=12)
        accepted = list(pool.submit_batch((envelope(i) for i in range(10)), clock=BASE + timedelta(hours=1)))
        assert all(job and error is None for job, error in accepted)
        pool.start()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            counts = pool.metrics()
            if counts["completed"] + counts["failed"] == counts["submitted"]:
                break
            time.sleep(.05)
        pool.shutdown(timeout=5)
        counts = pool.metrics()
        print(json.dumps(counts, sort_keys=True))
        assert counts["submitted"] == counts["completed"] + counts["failed"] + counts["pending"] + counts["processing"]


if __name__ == "__main__":
    main()
