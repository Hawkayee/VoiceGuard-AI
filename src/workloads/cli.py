"""Command-line synthetic workload runner; defaults to an isolated database."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import SNAPSHOT, demo_service
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool
from src.workloads.generator import DATASET_VERSION, EVALUATION_CLOCK, WorkloadGenerator
from src.workloads.runner import RunSummary, WorkloadRunner


def main():
    parser = argparse.ArgumentParser(description="Run a bounded synthetic VoiceGuard workload")
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--namespace")
    parser.add_argument("--profile", default="mixed-daily")
    parser.add_argument("--weights", help="JSON object of scenario names to integer weights")
    parser.add_argument("--mode", choices=("direct", "worker", "api"), default="worker")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--capacity", type=int, default=16)
    parser.add_argument("--rate", type=float)
    parser.add_argument("--max-retries", type=int, default=20)
    parser.add_argument("--burst-size", type=int, help="Pause after this many submission attempts")
    parser.add_argument("--burst-pause", type=float, default=.5)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--output-dir", type=Path, help="Write only a new summary JSON file")
    args = parser.parse_args()
    weights = json.loads(args.weights) if args.weights else None
    generator = WorkloadGenerator(args.size, seed=args.seed, namespace=args.namespace, profile=args.profile, weights=weights)
    output_path = None
    if args.output_dir is not None:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = args.output_dir / f"workload-{generator.namespace}.json"
        if output_path.exists():
            raise FileExistsError("Workload summary already exists")
    burst_size = args.burst_size if args.burst_size is not None else (10 if args.profile == "burst" else None)
    runner_options = dict(concurrency=args.concurrency, rate=args.rate, timeout=args.timeout,
                          max_retries=args.max_retries, burst_size=burst_size, burst_pause=args.burst_pause)

    runner = None
    failure_type = None
    try:
        if args.mode == "worker":
            with TemporaryDirectory(prefix="voiceguard-workload-") as directory:
                store = SQLiteStore(Path(directory) / "workload.sqlite3")
                pool = WorkerPool(demo_service(), store, workers=args.workers, capacity=args.capacity).start()
                try:
                    runner = WorkloadRunner(mode="worker", store=store, pool=pool, **runner_options)
                    summary = runner.run(generator)
                finally:
                    pool.shutdown()
        elif args.mode == "api":
            import httpx
            from urllib.parse import urlparse
            url = urlparse(args.url)
            if url.scheme != "http" or url.hostname not in {"localhost", "127.0.0.1", "::1"} or url.username or url.password:
                raise ValueError("API workload target must be a local HTTP server")
            token = os.environ.get("VOICEGUARD_WORKLOAD_TOKEN")
            if not token:
                raise ValueError("VOICEGUARD_WORKLOAD_TOKEN is required")
            with httpx.Client(base_url=args.url, timeout=10, trust_env=False) as client:
                runner = WorkloadRunner(mode="api", client=client, token=token, **runner_options)
                summary = runner.run(generator)
        else:
            runner = WorkloadRunner(mode="direct", **runner_options)
            summary = runner.run(generator)
    except (Exception, KeyboardInterrupt) as exc:
        failure_type = type(exc).__name__
        summary = runner.last_summary if runner and runner.last_summary else RunSummary()
    result = {"dataset_version": DATASET_VERSION, "namespace": generator.namespace, "seed": args.seed,
              "count": args.size, "profile": args.profile, "weights": generator.weights,
              "policy_fingerprint": SNAPSHOT.fingerprint, "evaluation_clock": EVALUATION_CLOCK.isoformat(),
              "mode": args.mode, "status": "failed" if failure_type else "finished", "failure_type": failure_type,
              "fingerprint_complete": failure_type is None, "concurrency": args.concurrency, "rate": args.rate,
              "max_retries": args.max_retries, "burst_size": burst_size, "burst_pause": args.burst_pause,
              **summary.to_dict()}
    output = json.dumps(result, sort_keys=True, indent=2)
    if output_path is not None:
        with output_path.open("x", encoding="utf-8") as handle:
            handle.write(output + "\n")
    print(output)
    if failure_type:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
