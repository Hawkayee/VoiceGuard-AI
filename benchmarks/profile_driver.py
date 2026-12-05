"""Profile the real submission/polling driver; worker threads are not profiled."""
import profile
import json
import pstats
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.audit_demo import demo_service
from src.storage.sqlite_store import SQLiteStore
from src.workers.pool import WorkerPool
from src.workloads.generator import WorkloadGenerator
from src.workloads.runner import WorkloadRunner


def main():
    output = Path("benchmarks/results/profile-p6-driver-v3.json")
    if output.exists():
        raise FileExistsError("Profile output already exists")
    with TemporaryDirectory(prefix="voiceguard-profile-") as tmp:
        store = SQLiteStore(Path(tmp) / "profile.sqlite3")
        pool = WorkerPool(demo_service(), store, workers=2, capacity=8).start()
        runner = WorkloadRunner(mode="worker", store=store, pool=pool, concurrency=4, timeout=300)
        profiler = profile.Profile(timer=time.thread_time)
        try:
            summary = profiler.runcall(runner.run, WorkloadGenerator(100, seed=104, namespace="p6profile"))
        finally:
            pool.shutdown()
        stats = pstats.Stats(profiler)
        top = sorted(stats.stats.items(), key=lambda entry: entry[1][3], reverse=True)[:30]
        rows = [{"file": Path(key[0]).name, "line": key[1], "function": key[2], "calls": value[1],
                 "self_seconds": value[2], "cumulative_seconds": value[3]} for key, value in top]
        result = {"scope": "main driver thread CPU time only; deterministic profiler overhead included; excludes worker CPU and wall-clock waits", "summary": summary.to_dict(), "top_cumulative": rows}
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
