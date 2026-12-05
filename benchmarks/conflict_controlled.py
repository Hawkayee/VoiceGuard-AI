"""Time authenticated worst-case deterministic conflict histories."""
import hashlib
import hmac
import json
import time
from datetime import timedelta
from pathlib import Path

from examples.audit_demo import BASE, DEMO_KEY, SNAPSHOT, _event, attach_speech_capture, demo_service
from src.invariants.authentication import Attestation, canonical_attestation
from src.invariants.engine import SignedEvent, completion_digest, evaluate
from src.invariants.replay import InMemoryReplayStore
from src.workloads.generator import EVALUATION_CLOCK


def history(count):
    call = f"conflict_{count}"
    signed = []
    def add(kind, payload, issuer="synthetic_issuer"):
        n = len(signed) + 1
        event = _event(n, kind, payload, call_id=call).model_copy(update={"event_id": f"{call}_e{n}"})
        att = Attestation.model_validate({"issuer": issuer, "key_id": "demo_key", "nonce": event.event_id,
            "tenant_id": "tenant_demo", "call_id": call, "event_id": event.event_id, "event_type": kind,
            "subject": "synthetic_customer", "scope": "demo_scope", "issued_at": event.occurred_at,
            "expires_at": BASE + timedelta(hours=2), "signature": "0" * 64})
        signature = hmac.new(DEMO_KEY, canonical_attestation(event, att), hashlib.sha256).hexdigest()
        signed.append(SignedEvent(event, att.model_copy(update={"signature": signature})))
    add("call_started", {})
    for i in range(count):
        add("agent_action", {"action": {"kind": "identity_verification", "result": "verified" if i % 2 == 0 else "failed", "attestation_ref": "identity", "scope": "demo_scope"}}, "synthetic_issuer" if i % 2 == 0 else "synthetic_issuer_2")
    manifest = {"preceding_event_count": len(signed), "sources": [{"source_id": "synthetic_source", "event_count": len(signed)}], "events_sha256": completion_digest(tuple(signed))}
    add("call_ended", {"completion": manifest})
    signed[-1] = attach_speech_capture(signed[-1], tuple(signed[:-1]))
    return tuple(signed)


def run():
    path = Path("benchmarks/results/conflict-p6.json")
    if path.exists():
        raise FileExistsError("Benchmark output already exists")
    service = demo_service()
    rows = []
    for count in (10, 100, 250, 500, 998):
        items = history(count)
        start = time.perf_counter()
        result = evaluate(SNAPSHOT, items, service._verifier, clock=EVALUATION_CLOCK,
                          replay_store=InMemoryReplayStore(), required_sources=frozenset({"synthetic_source"}))
        seconds = time.perf_counter() - start
        conflicts = sum(f.finding_type == "CONFLICTING_EVIDENCE" for f in result.findings)
        rows.append({"assertions": count, "total_events": len(items), "potential_pairs": count * (count - 1) // 2,
                     "seconds": seconds, "complete": result.complete, "conflict_findings": conflicts,
                     "decision": result.decision.value})
        print(json.dumps(rows[-1]), flush=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump({"mode": "in-memory deterministic evaluator, authenticated synthetic evidence", "rows": rows}, handle, indent=2)


if __name__ == "__main__":
    run()
