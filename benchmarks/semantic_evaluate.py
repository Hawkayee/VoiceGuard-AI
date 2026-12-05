"""Evaluate fixed synthetic held-out labels; thresholds are selected before this run."""

import json
import hashlib
import platform
import sys
from collections import defaultdict
from pathlib import Path
from time import perf_counter_ns

from src.semantic.detectors import LexicalDetector, TfidfSimilarityDetector, Turn

TEST_PATH = Path(__file__).resolve().parents[1] / "datasets" / "semantic_test.json"
THRESHOLDS = {"lexical_v1": 0.5, "tfidf_char3_v1": 0.35}
POLICIES = {"SEM-ABUSE": "abuse", "SEM-MISLEAD": "misleading", "SEM-INJECT": "prompt_injection"}


def metrics(records):
    tp = sum(label and hit for label, hit, _ in records)
    fp = sum(not label and hit for label, hit, _ in records)
    fn = sum(label and not hit for label, hit, _ in records)
    tn = sum(not label and not hit for label, hit, _ in records)
    ratio = lambda n, d: n / d if d else None
    precision, recall = ratio(tp, tp + fp), ratio(tp, tp + fn)
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else 0.0
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "false_positive_rate": ratio(fp, fp + tn), "false_negative_rate": ratio(fn, fn + tp),
            "review_rate": ratio(sum(review for _, _, review in records), len(records))}


def run(path=TEST_PATH):
    data = json.loads(path.read_text(encoding="utf-8"))
    report = {"environment": {"python": sys.version.split()[0], "platform": platform.platform(), "processor": platform.processor(), "dataset": path.name, "dataset_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "examples": len(data)}, "models": {}}
    for detector in (LexicalDetector(), TfidfSimilarityDetector()):
        grouped = defaultdict(list)
        elapsed = []
        for row in data:
            turn = Turn(row["id"], row["speaker"], row["text"])
            start = perf_counter_ns()
            context = (Turn(row["id"] + "-context", "caller", row["context"]),) if row.get("context") else ()
            result = detector.detect(context + (turn,), row["category"], threshold=THRESHOLDS[detector.version])
            elapsed.append(perf_counter_ns() - start)
            grouped[row["category"]].append((row["label"], bool(result.candidates), result.coverage == "UNKNOWN" or bool(result.candidates)))
        all_records = [record for records in grouped.values() for record in records]
        report["models"][detector.version] = {"threshold": THRESHOLDS[detector.version], "artifact_hash": detector.artifact_hash, "overall": metrics(all_records),
            "per_category": {name: metrics(rows) for name, rows in sorted(grouped.items())},
            "per_policy": {policy: metrics(grouped[category]) for policy, category in POLICIES.items() if category in grouped},
            "mean_latency_ms": sum(elapsed) / len(elapsed) / 1_000_000, "latency_samples": len(elapsed)}
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
