# Preliminary post-correction performance sample

This single synthetic run followed a passing 345-test regression suite. It is an initial bounded sample, not a capacity benchmark, statistically validated comparison, or a 100,000-calls/day claim.

Verified Windows command:

```powershell
.\.venv\Scripts\python.exe -m src.workloads.cli --size 1000 --seed 104 --namespace speech_phase6_final104 --mode worker --concurrency 4 --workers 2 --capacity 8 --output-dir benchmarks\results
```

Environment: Windows 11 `10.0.26300`, Python 3.12.13, SQLite 3.53.1, Intel64 Family 6 Model 186 Stepping 2, 16 reported logical CPUs. The runner used an isolated temporary SQLite database, two worker threads, capacity eight and at most four tracked in-flight jobs. The `synthetic-v2` mixed-daily profile uses equal scenario weights, seed 104, a fixed synthetic evaluation time, the local synthetic keys and a pinned policy fingerprint. Source and capture assertions are synthetic assumptions. Background system load was not controlled; repository documentation edits may have run concurrently.

Actual outcome: 1,000 submission attempts, 797 distinct accepted jobs, 37 duplicate submissions and 166 rejected submissions; 797 reports completed, zero failed or pending, zero job/backpressure retries, zero unresolved inputs and zero mismatches against the synthetic expectations. Verdicts: 120 COMPLIANT, 635 REVIEW_REQUIRED, 42 VIOLATION. Elapsed runner time was **40.797 s**, approximately **24.51 submission attempts/s** and **19.54 completed audits/s** for this mix. Attempts include deliberate duplicates and invalid inputs; completed audits are a different denominator. Timing includes lazy generation and processing during `WorkloadRunner.run`, but excludes database/worker setup, teardown and dependency installation. No latency percentiles, baseline comparison or sustained-load confidence interval was measured.

The exact machine-readable summary is [workload-speech_phase6_final104.json](../benchmarks/results/workload-speech_phase6_final104.json). An earlier preliminary sample is also retained at [workload-speech_phase6_104.json](../benchmarks/results/workload-speech_phase6_104.json); it preceded the final explicit fixture-coverage expectation check and is not a paired controlled comparison. Neither result validates the official scale target. Independent capture trust, production security, a representative workload and full-scale performance evaluation remain open.
