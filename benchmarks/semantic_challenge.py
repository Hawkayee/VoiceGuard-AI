"""Evaluate a frozen assistant-authored challenge; never interpret this as production accuracy."""
from __future__ import annotations

import hashlib
import json
import platform
import sys
from collections import Counter
from datetime import timedelta
from pathlib import Path

from examples.audit_demo import BASE, _event, _sign, attach_speech_capture, demo_service
from src.invariants.engine import completion_digest
from src.semantic.detectors import LexicalDetector, TfidfSimilarityDetector, Turn

PATH = Path(__file__).resolve().parents[1] / "datasets" / "semantic_challenge_frozen.json"
FROZEN_SHA256 = "936b62a0f53b9065b2181397bdeaaf6be04490e14c12db2a1e0e22e721320479"


def _audit(row):
    call = "challenge_" + row["id"]
    events = [_sign(_event(1, "call_started", {}, call_id=call))]
    if row.get("context"):
        events.append(_sign(_event(len(events) + 1, "transcript_final", {"speaker": "caller", "text": row["context"]}, call_id=call)))
    events.append(_sign(_event(len(events) + 1, "transcript_final", {"speaker": row["speaker"], "text": row["text"]}, call_id=call)))
    manifest = {"preceding_event_count": len(events), "sources": [{"source_id": "synthetic_source", "event_count": len(events)}], "events_sha256": completion_digest(tuple(events))}
    end = _sign(_event(len(events) + 1, "call_ended", {"completion": manifest}, call_id=call))
    events.append(attach_speech_capture(end, tuple(events)))
    raw = json.dumps({"submission": {"schema_version": "CallAuditSubmission.v1", "submission_id": call, "tenant_id": "tenant_demo", "submitted_at": (BASE + timedelta(hours=1)).isoformat(), "events": [e.event.model_dump(mode="json") for e in events]}, "attestations": [e.attestation.model_dump(mode="json") for e in events]})
    return demo_service().run(raw, clock=BASE + timedelta(hours=1)).status


def run():
    raw = PATH.read_bytes()
    fingerprint = hashlib.sha256(raw).hexdigest()
    if fingerprint != FROZEN_SHA256:
        raise ValueError("Challenge dataset differs from frozen labels")
    rows = json.loads(raw)
    report = {"dataset_sha256": fingerprint, "count": len(rows), "python": sys.version.split()[0],
              "platform": platform.platform(), "candidate_detectors": {}, "audit_verdicts": {}}
    for detector in (LexicalDetector(), TfidfSimilarityDetector()):
        threshold = .5 if detector.version == "lexical_v1" else .35
        counts = Counter()
        for row in rows:
            context = (Turn(row["id"] + "-context", "caller", row["context"]),) if row.get("context") else ()
            turns = context + (Turn(row["id"], row["speaker"], row["text"]),)
            result = detector.detect(turns, row["category"], threshold=threshold)
            hit = bool(result.candidates)
            counts["tp" if row["label"] and hit else "fn" if row["label"] else "fp" if hit else "tn"] += 1
            counts["unknown_coverage"] += int(result.coverage == "UNKNOWN")
        tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else 0.0
        report["candidate_detectors"][detector.version] = {"threshold": threshold, **{name: counts[name] for name in ("tp", "fp", "tn", "fn")}, "precision": precision, "recall": recall, "f1": f1, "unknown_coverage_rate": counts["unknown_coverage"] / len(rows)}
    report["audit_verdicts"] = dict(Counter(_audit(row) for row in rows))
    report["audit_review_rate"] = report["audit_verdicts"].get("REVIEW_REQUIRED", 0) / len(rows)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
