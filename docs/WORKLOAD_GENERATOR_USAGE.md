# Synthetic workload usage

From the repository root, using the already provisioned Windows Python 3.12 environment, these commands were executed:

```powershell
.\.venv\Scripts\python.exe -m src.workloads.cli --size 100 --seed 104 --namespace mixed100 --mode worker --concurrency 4 --workers 2 --capacity 8
.\.venv\Scripts\python.exe -m src.workloads.cli --size 1000 --seed 104 --namespace mixed1000 --mode worker --concurrency 4 --workers 2 --capacity 8
```

Those runs used the earlier `synthetic-v1` fixtures. The post-correction `synthetic-v2` command, environment and observed results are recorded in [the preliminary performance sample](PERFORMANCE_SAMPLE.md); signed capture claims change dataset content and fingerprints.

`--size` accepts 100, 1,000, 10,000, 100,000, 1,000,000 and other positive values without materializing all calls. A 10,000-submission mixed benchmark has completed; see [the performance report](PERFORMANCE_BENCHMARK_REPORT.md) for observations and larger-run status. Use `--profile normal`, `violation-heavy`, `adversarial`, `long-transcript`, `burst`, `duplicate-replay` or `mixed-daily`; `--weights` accepts a JSON object mapping scenario names to integer weights. `--rate` limits submission attempts per second; `--max-retries`, `--concurrency`, `--timeout`, `--burst-size`, `--burst-pause`, `--workers` and `--capacity` set bounded controls. `--output-dir` writes a new summary file named by namespace; an existing summary is not overwritten. Worker mode uses and cleans up only its own temporary database.

`--mode direct` invokes the real unified pipeline with a fresh process-local replay ledger per unique call. It has no durable cross-call replay or actual intake boundary, and incomplete reports are counted as `incomplete_reviews`, not worker/API rejections. Direct duplicate classification refers to generator-designated repeats and is not a durable idempotency guarantee. `--mode api --url http://127.0.0.1:8000` uses the live local API; set `VOICEGUARD_WORKLOAD_TOKEN` externally to a local admin bearer token. API mode uses single-call POSTs, each under the 1,000,000-byte limit, followed by job and report polling; it does not issue batch POSTs. The reusable `bounded_batches` helper enforces the API's 10-item and 1,000,000-byte limits, but is not used by the current runner. No request carries a test-clock override.

The output separates submission attempts, distinct accepted calls within this run, duplicate submissions, rejected calls, completed reports, failed/pending jobs, retries, backpressure and unresolved transport outcomes. A 202 is not counted as completion. The runner retains at most `--concurrency` pending jobs. It compares available reports against hand-written expected minimum findings/coverage and expected verdicts; a mismatch is not a production-accuracy metric. A timed-out job is reported pending at observation time, and a transport outcome that may have reached the server is reported unresolved instead of falsely rejected. The API's 202 response does not say whether an arbitrary job predated the run: use a fresh namespace and database for accurate unique-acceptance counts. Some duplicate attempts repeat an invalid previous call and are rejected, so the generated duplicate-scenario count can exceed accepted duplicates.

On an ordinary run failure, the runner retains a partial summary with pending and unaccounted counts. The CLI emits a sanitized exception type, marks `fingerprint_complete` false and exits nonzero; when `--output-dir` is supplied it writes the partial summary without overwriting an existing file. Abrupt process termination, inaccessible output directories or failed writes can still prevent preservation. Exception text and transcript data are not included in the summary.

Linux command forms are expected to use `.venv/bin/python` but have not been verified. These short synthetic demonstrations are not load benchmarks; 100,000 calls/day has not been validated.
