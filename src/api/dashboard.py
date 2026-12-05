"""Allowlisted local synthetic benchmark summaries; never serve arbitrary files."""
from __future__ import annotations

import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "benchmarks" / "results"
BENCHMARKS = {
    "mixed_100k": "controlled-p6mixed100k.json",
    "distinct_100k": "controlled-p6distinct100k.json",
    "medium_10k": "controlled-p6medium10k.json",
    "burst": "controlled-p6burst250.json",
    "normal": "controlled-p6normal250.json",
    "adversarial": "controlled-p6adverse250.json",
    "worker_1": "controlled-p6baselinew1.json",
    "worker_2": "controlled-p6baselinew2.json",
    "worker_4": "controlled-p6baselinew4.json",
    "worker_8": "controlled-p6baselinew8.json",
    "fault": "fault-p6.json",
}


def benchmark_summaries() -> dict:
    result = {}
    for label, filename in BENCHMARKS.items():
        path = RESULTS / filename
        try:
            if path.stat().st_size > 100_000:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError):
            continue
        if label == "fault":
            result[label] = {k: data.get(k) for k in ("accepted", "completed", "failed", "recovery_seconds_after_pool_start", "lease_recovery_entries", "injected_failure_attempts")}
        else:
            result[label] = {k: data.get(k) for k in ("configuration", "summary", "database", "rates_per_second", "cpu", "memory", "human_review_rate")}
            env = data.get("environment", {})
            result[label]["environment"] = {k: env.get(k) for k in ("os", "python", "sqlite", "cpu_model", "logical_cpus", "ram_total_bytes")}
    return result
