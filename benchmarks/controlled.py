"""Controlled synthetic worker benchmark. Outputs aggregate data only."""
from __future__ import annotations

import argparse
import ctypes
import csv
import importlib.metadata
import json
import math
import os
import platform
import shutil
import sqlite3
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import SNAPSHOT, demo_service
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool
from src.workloads.generator import DATASET_VERSION, EVALUATION_CLOCK, WorkloadGenerator
from src.workloads.runner import WorkloadRunner

DISTINCT_WEIGHTS = {"baseline": 1, "multi_turn": 3, "long_transcript": 1,
                    "consent_revoked": 1, "authorized_financial": 1}


def memory():
    """Windows process peak working set; null on unsupported systems."""
    if os.name != "nt":
        return None
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
            (name, ctypes.c_size_t) for name in ("peak", "current", "quota_peak_paged", "quota_paged", "quota_peak_nonpaged", "quota_nonpaged", "pagefile", "peak_pagefile")]
    result = Counters()
    result.cb = ctypes.sizeof(result)
    ctypes.windll.kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    get_memory = ctypes.windll.psapi.GetProcessMemoryInfo
    get_memory.argtypes = (ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong)
    ok = get_memory(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(result), result.cb)
    return {"peak_working_set_bytes": result.peak, "working_set_bytes": result.current} if ok else None


def environment(directory):
    cpu = platform.processor()
    total = available = None
    if os.name == "nt":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0]
        class MemoryStatus(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "available_extended")]
        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            total, available = status.total, status.available
    return {"os": platform.platform(), "python": sys.version, "sqlite": sqlite3.sqlite_version,
            "cpu_model": cpu, "logical_cpus": os.cpu_count(), "ram_total_bytes": total,
            "ram_available_bytes": available, "disk_free_bytes": shutil.disk_usage(directory).free,
            "dependencies": dict(sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions() if d.metadata.get("Name")))}


def percentiles(db, expression, source, where):
    count = db.execute(f"SELECT count(*) FROM {source} WHERE {where}").fetchone()[0]
    result = {"count": count}
    for label, p in (("p50", .50), ("p95", .95), ("p99", .99)):
        row = db.execute(f"SELECT {expression} AS value FROM {source} WHERE {where} ORDER BY value LIMIT 1 OFFSET ?", (max(0, math.ceil(p * count) - 1),)).fetchone() if count else None
        result[label] = max(0, row[0]) if row else None
    return result


def database_metrics(store, database_path):
    with store.connection() as db:
        states = dict(db.execute("SELECT state,count(*) FROM jobs GROUP BY state"))
        reports = db.execute("SELECT count(*) FROM reports").fetchone()[0]
        missing = db.execute("SELECT count(*) FROM jobs j LEFT JOIN reports r ON r.job_id=j.job_id WHERE (j.state='COMPLETED') != (r.job_id IS NOT NULL)").fetchone()[0]
        orphan_replay = db.execute("SELECT count(*) FROM replay r LEFT JOIN reports p ON p.tenant_id=r.tenant_id AND p.call_id=r.call_id WHERE p.audit_id IS NULL").fetchone()[0]
        first_claim = "(SELECT min(a.created_at) FROM audit_entries a WHERE a.tenant_id=j.tenant_id AND a.call_id=j.call_id AND a.kind='JOB_CLAIMED' AND a.reference=j.job_id)"
        source = "job_inputs i JOIN jobs j ON j.job_id=i.job_id"
        latency = percentiles(db, "i.finished_at-i.accepted_at", source, "j.state='COMPLETED' AND i.finished_at IS NOT NULL")
        processing = percentiles(db, "i.processing_seconds", source, "j.state='COMPLETED'")
        queue = percentiles(db, f"(julianday({first_claim})-2440587.5)*86400.0-i.accepted_at", source, f"{first_claim} IS NOT NULL")
        replay_count = db.execute("SELECT count(*) FROM replay").fetchone()[0]
        verdicts = dict(db.execute("SELECT verdict,count(*) FROM reports GROUP BY verdict"))
        recoveries = db.execute("SELECT count(*) FROM audit_entries WHERE kind='JOB_RECOVERED'").fetchone()[0]
        retried_jobs = db.execute("SELECT count(*) FROM jobs WHERE attempt>1").fetchone()[0]
        foreign_key_errors = sum(1 for _ in db.execute("PRAGMA foreign_key_check"))
    sizes = {suffix or "database": Path(str(database_path) + suffix).stat().st_size if Path(str(database_path) + suffix).exists() else 0 for suffix in ("", "-wal", "-shm")}
    return {"states": states, "reports": reports, "replay_rows": replay_count, "replay_without_report": orphan_replay,
            "completed_report_disagreements": missing, "foreign_key_errors": foreign_key_errors,
            "lease_recoveries": recoveries, "retried_jobs": retried_jobs,
            "verdicts": verdicts, "end_to_end_seconds": latency, "first_queue_wait_seconds": queue,
            "successful_attempt_processing_seconds": processing, "file_bytes": sizes}


def run(args):
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    final = output / f"controlled-{args.namespace}.json"
    checkpoint = output / f"controlled-{args.namespace}.partial.json"
    checkpoint_tmp = output / f"controlled-{args.namespace}.partial.tmp"
    csv_path = output / f"controlled-{args.namespace}.csv"
    if any(path.exists() for path in (final, checkpoint, checkpoint_tmp, csv_path)):
        raise FileExistsError("Benchmark output already exists")
    def write_checkpoint(data):
        checkpoint_tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        checkpoint_tmp.replace(checkpoint)
    if args.weights and getattr(args, "valid_distinct", False):
        raise ValueError("Choose custom weights or the distinct-call profile")
    weights = DISTINCT_WEIGHTS if getattr(args, "valid_distinct", False) else json.loads(args.weights) if args.weights else None
    profile_name = "valid-distinct" if getattr(args, "valid_distinct", False) else args.profile
    generator = WorkloadGenerator(args.size, seed=args.seed, namespace=args.namespace, profile=profile_name, weights=weights)
    result = {"phase": "running", "environment": environment(output), "configuration": {
        "mode": "worker", "count": args.size, "seed": args.seed, "namespace": args.namespace,
        "profile": profile_name, "weights": generator.weights, "workers": args.workers,
        "capacity": args.capacity, "concurrency": args.concurrency, "dataset_version": DATASET_VERSION,
        "policy_fingerprint": SNAPSHOT.fingerprint, "detectors": ["lexical_v1"],
        "evaluation_clock": EVALUATION_CLOCK.isoformat(), "lease_seconds": 60,
        "keep_awake": getattr(args, "keep_awake", False)}}
    with TemporaryDirectory(prefix="voiceguard-bench-") as directory:
        path = Path(directory) / "benchmark.sqlite3"
        store = SQLiteStore(path)
        pool = WorkerPool(demo_service(), store, workers=args.workers, capacity=args.capacity).start()
        runner = WorkloadRunner(mode="worker", store=store, pool=pool, concurrency=args.concurrency, timeout=args.timeout)
        start = time.monotonic()
        cpu_start = time.process_time()
        last = start
        samples = {"count": 0, "max_queued": 0, "max_nonterminal": 0, "max_active_workers": 0}
        def tracked():
            nonlocal last
            for item in generator:
                yield item
                now = time.monotonic()
                if now - last >= 15:
                    last = now
                    with store.connection() as db:
                        states = dict(db.execute("SELECT state,count(*) FROM jobs WHERE state IN ('PENDING','RETRY_PENDING','PROCESSING') GROUP BY state"))
                    queued = states.get("PENDING", 0) + states.get("RETRY_PENDING", 0)
                    samples["count"] += 1
                    samples["max_queued"] = max(samples["max_queued"], queued)
                    samples["max_nonterminal"] = max(samples["max_nonterminal"], queued + states.get("PROCESSING", 0))
                    samples["max_active_workers"] = max(samples["max_active_workers"], pool.active_workers)
                    result["queue_samples"] = samples.copy()
                    partial = runner.last_summary.to_dict()
                    partial["elapsed_seconds"] = now - start
                    partial["fingerprint_complete"] = False
                    # `pending` counts timed-out observations, not live jobs retained by the driver.
                    partial["outstanding_at_checkpoint"] = max(0, partial["unique_accepted"] - partial["completed"] - partial["failed"])
                    result["partial_summary"] = partial
                    result["memory"] = memory()
                    write_checkpoint(result)
                    print(f"{args.namespace}: items={sum(partial['scenario_counts'].values())} accepted={partial['unique_accepted']} completed={partial['completed']} elapsed={partial['elapsed_seconds']:.1f}s", flush=True)
        try:
            summary = runner.run(tracked())
            elapsed = time.monotonic() - start
            cpu_seconds = time.process_time() - cpu_start
            result["summary"] = summary.to_dict()
            result["queue_samples"] = samples.copy()
            result["cpu"] = {"process_seconds": cpu_seconds, "one_core_percent": 100 * cpu_seconds / elapsed,
                             "host_capacity_percent": 100 * cpu_seconds / elapsed / (os.cpu_count() or 1)}
            result["memory"] = memory()
            result["database"] = database_metrics(store, path)
            result["rates_per_second"] = {name: getattr(summary, field) / summary.elapsed_seconds for name, field in (("submission_attempts", "submission_attempts"), ("unique_accepted", "unique_accepted"), ("completed_audits", "completed"))}
            result["human_review_rate"] = summary.verdicts.get("REVIEW_REQUIRED", 0) / summary.completed if summary.completed else None
            result["phase"] = "complete"
        except BaseException as exc:
            result["phase"] = "interrupted"
            result["error_type"] = type(exc).__name__
            result["summary"] = runner.last_summary.to_dict() if runner.last_summary else None
            result["memory"] = memory()
            write_checkpoint(result)
            raise
        finally:
            pool.shutdown()
    result.pop("partial_summary", None)
    with final.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    with csv_path.open("x", newline="", encoding="utf-8") as handle:
        row = {"namespace": args.namespace, "profile": profile_name, "workers": args.workers, "capacity": args.capacity,
               **{key: result["summary"][key] for key in ("submission_attempts", "unique_accepted", "completed", "failed", "pending", "mismatches", "elapsed_seconds")},
               **result["rates_per_second"], "end_to_end_p95_seconds": result["database"]["end_to_end_seconds"]["p95"],
               "human_review_rate": result["human_review_rate"]}
        writer = csv.DictWriter(handle, fieldnames=row.keys())
        writer.writeheader()
        writer.writerow(row)
    print(json.dumps({"phase": result["phase"], "summary": result["summary"], "rates": result["rates_per_second"], "database": result["database"]}, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, required=True)
    parser.add_argument("--seed", type=int, default=104)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--profile", default="mixed-daily")
    parser.add_argument("--weights")
    parser.add_argument("--valid-distinct", action="store_true", help="Use valid distinct scenarios including long and multi-turn transcripts")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--capacity", type=int, default=8)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--output-dir", default="benchmarks/results")
    parser.add_argument("--keep-awake", action="store_true", help="Temporarily request that Windows not idle-sleep")
    args = parser.parse_args()
    if args.keep_awake:
        from benchmarks.keep_awake import prevent_idle_sleep
        with prevent_idle_sleep():
            run(args)
    else:
        run(args)


if __name__ == "__main__":
    main()
