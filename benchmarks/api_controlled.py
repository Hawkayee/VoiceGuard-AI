"""Synthetic authenticated API benchmark over loopback HTTP."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import math
import secrets
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn
from fastapi import Depends, Request
from fastapi.security import HTTPBearer

from benchmarks.controlled import database_metrics, environment, memory
from examples.audit_demo import SNAPSHOT, demo_service
from src.api.app import Credential, create_app
from src.settings import Settings
from src.storage.sqlite_store import SQLiteStore
from src.workloads.generator import EVALUATION_CLOCK, WorkloadGenerator
from src.workloads.runner import WorkloadRunner


def quantiles(values):
    values = sorted(values)
    return {"count": len(values), **{name: values[math.ceil(p * len(values)) - 1] if values else None for name, p in (("p50", .5), ("p95", .95), ("p99", .99))}}


class TimedClient:
    def __init__(self, client):
        self.client = client
        self.durations = {"submission": [], "job_poll": [], "report": []}
        self.discarded = 0

    def request(self, method, path, **kwargs):
        key = "submission" if method == "post" else "job_poll" if path.startswith("/v1/jobs/") else "report"
        start = time.perf_counter()
        try:
            return getattr(self.client, method)(path, **kwargs)
        finally:
            if len(self.durations[key]) < 100000:
                self.durations[key].append(time.perf_counter() - start)
            else:
                self.discarded += 1

    def post(self, path, **kwargs):
        return self.request("post", path, **kwargs)

    def get(self, path, **kwargs):
        return self.request("get", path, **kwargs)


def run(size, namespace, output_dir, workers=2, capacity=8, concurrency=4, clients=1):
    if not 1 <= clients <= 16 or size < clients:
        raise ValueError("clients must be 1..16 and not exceed size")
    directory = Path(output_dir)
    directory.mkdir(parents=True, exist_ok=True)
    output = directory / f"api-{namespace}.json"
    if output.exists():
        raise FileExistsError("Benchmark output already exists")
    token = secrets.token_urlsafe(32)
    auth_durations = []
    auth_lock = threading.Lock()
    with TemporaryDirectory(prefix="voiceguard-api-bench-") as tmp:
        path = Path(tmp) / "benchmark.sqlite3"
        store = SQLiteStore(path)
        app = create_app(service=demo_service(), store=store, credentials=(Credential(token, "tenant_demo", "benchmark", "admin"),),
                         settings=Settings(environment="test", log_level="ERROR"), workers=workers, capacity=capacity,
                         clock=lambda: EVALUATION_CLOCK)
        # Time the original authentication dependency itself, with the same bearer parsing.
        principal = next(child.call for route in app.routes if hasattr(route, "dependant")
                         for dep in route.dependant.dependencies for child in dep.dependencies
                         if getattr(child.call, "__name__", "") == "principal")
        def measured_principal(request: Request, scheme=Depends(HTTPBearer(auto_error=False))):
            started = time.perf_counter()
            try:
                return principal(request, scheme)
            finally:
                duration = time.perf_counter() - started
                with auth_lock:
                    if len(auth_durations) < 100000:
                        auth_durations.append(duration)
        app.dependency_overrides[principal] = measured_principal
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.01)
            if not server.started:
                raise RuntimeError("API server did not start")
            def drive(index):
                count = size // clients + int(index < size % clients)
                name = namespace if clients == 1 else f"{namespace}_{index}"
                generator = WorkloadGenerator(count, seed=104 + index, namespace=name)
                with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False) as http:
                    client = TimedClient(http)
                    runner = WorkloadRunner(mode="api", client=client, token=token, concurrency=concurrency, timeout=300)
                    return runner.run(generator), client
            start, cpu = time.monotonic(), time.process_time()
            with ThreadPoolExecutor(max_workers=clients) as executor:
                results = list(executor.map(drive, range(clients)))
            elapsed, cpu = time.monotonic() - start, time.process_time() - cpu
            summaries = [s.to_dict() for s, _ in results]
            summary = summaries[0] if clients == 1 else {key: sum(s[key] for s in summaries) for key in
                ("submission_attempts", "unique_accepted", "duplicate_submissions", "rejected", "completed", "failed", "pending",
                 "mismatches", "unresolved_submissions", "backpressure_retries", "backpressure_rejections", "job_retry_attempts")}
            request_times = {key: quantiles([duration for _, c in results for duration in c.durations[key]])
                             for key in ("submission", "job_poll", "report")}
            result = {"configuration": {"size": size, "namespace": namespace, "seed": 104, "workers": workers,
                      "capacity": capacity, "concurrency_inflight_per_client": concurrency, "concurrent_http_clients": clients,
                      "clock": EVALUATION_CLOCK.isoformat(), "policy_fingerprint": SNAPSHOT.fingerprint,
                      "mode": "loopback HTTP; test-clock injection"}, "environment": environment(directory),
                      "summary": summary, "client_summaries": summaries, "database": database_metrics(store, path),
                      "request_latency_seconds": request_times,
                      "request_samples_discarded": sum(c.discarded for _, c in results), "auth_dependency_seconds": quantiles(auth_durations),
                      "cpu_process_seconds": cpu, "memory": memory(),
                      "elapsed_seconds": elapsed, "completed_audits_per_second": summary["completed"] / elapsed}
            with output.open("x", encoding="utf-8") as handle:
                json.dump(result, handle, indent=2, sort_keys=True)
            print(json.dumps(result, sort_keys=True), flush=True)
        finally:
            server.should_exit = True
            thread.join(30)
            sock.close()
            if thread.is_alive():
                raise RuntimeError("API server did not stop")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=100)
    parser.add_argument("--namespace", required=True)
    parser.add_argument("--output-dir", default="benchmarks/results")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--capacity", type=int, default=8)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--clients", type=int, default=1)
    args = parser.parse_args()
    run(args.size, args.namespace, args.output_dir, args.workers, args.capacity, args.concurrency, args.clients)


if __name__ == "__main__":
    main()
