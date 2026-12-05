# Phase 6 controlled performance report

The following are observations on synthetic signed evidence, not a production-readiness or 100,000-audits-per-day claim. See [methodology](BENCHMARK_METHODOLOGY.md), [optimization investigation](PERFORMANCE_OPTIMIZATION.md), [limits](SCALABILITY_LIMITS.md) and [review capacity](HUMAN_REVIEW_CAPACITY.md). Aggregated machine-readable data are under `benchmarks/results/`. No raw envelopes, public fixture credentials or databases are retained in those artifacts.

Environment observed by Windows: Windows 11 build 26300; Python 3.12.13; SQLite 3.53.1; 13th Gen Intel Core i5-13500H with 12 physical cores and 16 logical processors. At the environment probe approximately 15.69 GiB RAM total, 2.82 GiB available, and 127.43 GiB disk free were reported. Availability varies during a run; each JSON contains its own environment observation and installed dependency versions.

## Worker baseline

Command pattern, run sequentially with a fresh temporary database for each worker count:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.controlled --size 1000 --seed 104 --namespace p6baselinewN --profile mixed-daily --workers N --capacity 8 --concurrency 4
```

All four runs generated 1,000 attempts, with 797 accepted and completed, 37 duplicates, 166 rejected, zero failed/pending/unresolved jobs and zero expected-outcome mismatches. Each had 120 COMPLIANT, 635 REVIEW_REQUIRED and 42 VIOLATION reports. The scenario counts are identical; different namespaces deliberately produce different dataset fingerprints. No retries occurred.

| Workers | Elapsed seconds | Attempts/s | Committed audits/s | End-to-end p50 / p95 / p99 seconds | Peak working set MiB |
|---:|---:|---:|---:|---|---:|
| 1 | 42.640 | 23.45 | 18.69 | 0.105 / 0.166 / 0.209 | 46.21 |
| 2 | 37.438 | 26.71 | 21.29 | 0.078 / 0.128 / 0.157 | 47.21 |
| 4 | 39.734 | 25.17 | 20.06 | 0.063 / 0.126 / 0.195 | 48.17 |
| 8 | 40.657 | 24.60 | 19.60 | 0.056 / 0.142 / 0.806 | 50.91 |

The same configuration was repeated sequentially with namespaces `p6repeatw1`, `p6repeatw2`, `p6repeatw4` and `p6repeatw8`, adding `--keep-awake` to the command. All repeats had the same 797 completed, 37 duplicate and 166 rejected inputs, with no failures or mismatches.

| Workers | Repeat committed audits/s | Mean of two rates | Repeat end-to-end p95 / p99 s | Repeat process CPU, one-core % | Repeat peak working set MiB |
|---:|---:|---:|---|---:|---:|
| 1 | 18.01 | 18.35 | 0.176 / 0.259 | 35.48 | 46.21 |
| 2 | 21.33 | 21.31 | 0.132 / 0.153 | 39.52 | 47.23 |
| 4 | 21.83 | 20.94 | 0.127 / 0.172 | 37.70 | 48.27 |
| 8 | 19.57 | 19.59 | 0.140 / 0.706 | 41.56 | 50.79 |

Two workers had the highest mean of these two observations, while four were fastest in the repeat. Only two trials were performed, so small differences are not statistically established. Four in-flight jobs cap the load driver, so this is not an unconstrained eight-worker scalability comparison. The elapsed timer excludes database initialization, worker startup, final database analysis and shutdown. Individual JSON files contain CPU use, first-queue-wait and processing percentiles, database sizes, fingerprints, configured dependencies, and reconciliation.

## Medium workload

`.\.venv\Scripts\python.exe -m benchmarks.controlled --size 10000 --seed 104 --namespace p6medium10k --profile mixed-daily --workers 2 --capacity 8 --concurrency 4` ran in 434.766 seconds. Of 10,000 attempts, 8,068 distinct jobs were accepted and all 8,068 were completed, 314 were duplicates and 1,618 were rejected. No job failed or timed out, no submission was unresolved, no retry or backpressure occurred, and no expected outcome mismatched. The durable database contained 8,068 reports and 27,114 replay rows, zero replay rows without reports, no foreign-key violations and no completed/report disagreements.

It achieved 23.00 attempts/s and 18.56 committed audits/s. End-to-end p50/p95/p99 were 0.079/0.131/0.170 seconds, first-claim queue wait p50/p95/p99 0.052/0.095/0.117 seconds, and final database size 154,927,104 bytes. There were 1,141 COMPLIANT, 6,514 REVIEW_REQUIRED and 413 VIOLATION reports, a review rate of 80.74% of completed audits. The dataset SHA-256 is `ba2fdadf70a0d90e4767c5110f18d30bfe36135e4850fbf00d05a21a0ce61d1f`. These are synthetic inputs and the measured review rate is specific to this distribution.

## Authenticated API and conflict histories

`.\.venv\Scripts\python.exe -m benchmarks.api_controlled --size 200 --namespace p6api200 --workers 2 --capacity 8 --concurrency 4 --clients 4` used four synchronous HTTP clients against a local Uvicorn server with the actual authentication dependency and test-only synthetic clock. Across 200 generated inputs, there were 244 attempts including 44 backpressure retries, 164 distinct accepted and completed audits, five duplicate submissions and 31 rejected inputs; no failures, timed-out jobs or mismatches. Elapsed time including client startup was 8.094 seconds, giving 20.26 completed audits/s. POST request p50/p95/p99 were 0.031/0.174/0.436 seconds, job-poll p95 was 0.037 seconds and report-fetch p95 was 0.043 seconds. The timed inner authentication dependency had p50/p95/p99 of 15.6/31.6/42.9 microseconds over 1,013 calls; it excludes bearer parsing, framework scheduling and network time and includes timing-wrapper overhead. This is a small local synthetic test, not a network or production load test.

`.\.venv\Scripts\python.exe -m benchmarks.conflict_controlled` ran the deterministic evaluator with complete signed histories and overlapping contradictory assertions. For 10, 100, 250, 500 and 998 assertions, it observed 0.0013, 0.0088, 0.0259, 0.0680 and 0.2233 seconds respectively; all histories were complete and each assertion generated a conflict finding. The largest history had the supported limit of 1,000 events and 497,503 candidate assertion pairs. It measured evaluator time, not persistent end-to-end worker time, and cannot establish worst-case behavior for every possible input.

## 100,000 mixed submissions

The mixed 100,000-submission run, `.\.venv\Scripts\python.exe -m benchmarks.controlled --size 100000 --seed 104 --namespace p6mixed100k --profile mixed-daily --workers 2 --capacity 8 --concurrency 4`, completed 100,000 submissions. The database contained **79,848 accepted and completed jobs**, 79,848 reports, 267,263 replay rows and zero completed/report disagreements, replay rows without reports, or foreign-key errors. The remaining submissions were 3,393 duplicates and 16,759 rejected. There were no failed jobs, unresolved submissions, backpressure retries or unexpected mismatches among checked results. The driver observed 79,847 completions and timed out one observation during system sleep; the one missing observed report was independently compared in the recovery check. Final database verdicts were 11,920 COMPLIANT, 63,967 REVIEW_REQUIRED and 3,961 VIOLATION; review was about 80.11% of committed reports.

Elapsed wall time was **19,517.266 seconds**; the resulting driver-observed rate was 4.091 audits/s and 5.124 submission attempts/s. These rates include the interruption below and are not controlled uninterrupted throughput. End-to-end p50/p95/p99 were 0.085/0.149/0.202 seconds, first queue wait 0.056/0.100/0.128 seconds, and the final SQLite database was 1,531,379,712 bytes. Peak process working set was 50,581,504 bytes; process CPU was 2,254.469 seconds, or 11.55% of one core averaged over the sleep-contaminated elapsed interval. The dataset SHA-256 was `7160542eb0da8fc7aca409868d413fc8277929f05a2ab6bccc26a710b1e2fb7e`. One accepted job's longer sleep-related latency is not represented by p99. The driver reports one timed-out observation even though the database shows all accepted jobs completed.

Windows event logs show lid/button sleep followed by hibernation; elapsed time included approximately 20 minutes and 3 hours 41 minutes of sleep. A read-only database snapshot observed one expired lease recovered and completed on a second attempt; that synthetic report's expected verdict and coverage were independently checked. See `benchmarks/results/recovery-p6mixed100k.json`. A temporary process-scoped keep-awake request was subsequently started; Windows refused `powercfg /requests` without administrator privileges, so registration was inferred from the helper remaining alive after its checked API call rather than verified in the system-wide listing. Closing the lid can still force sleep. This mixed test did not produce 100,000 completed audits; the separate valid-distinct test is required for that scale.

## 100,000 distinct accepted calls

`.\.venv\Scripts\python.exe -m benchmarks.controlled --size 100000 --seed 105 --namespace p6distinct100k --valid-distinct --workers 2 --capacity 8 --concurrency 4 --keep-awake` completed **100,000 submissions, 100,000 distinct accepted calls and 100,000 committed audits** in **5,903.594 seconds**, or **16.939 completed audits/s**. There were zero duplicates, rejected inputs, failed or pending jobs, job retries, backpressure retries, unresolved submissions or expected-outcome mismatches. SQLite recorded 100,000 completed jobs and reports, 400,026 replay rows, zero report/state disagreements, zero replay rows without a report, zero foreign-key errors and zero lease recoveries. The uniqueness and replay constraints were active. This is a measured synthetic accelerated run, not a production or 24-hour endurance validation.

End-to-end latency p50/p95/p99 was 0.079/0.131/0.171 seconds; first queue wait was 0.049/0.092/0.115 seconds. Successful-attempt processing p50 was 0 seconds and p95/p99 were 0.016 seconds because the Windows monotonic timer resolution quantizes short measurements. The final database size was 2,063,654,912 bytes, and peak process working set was 51,007,488 bytes. Process CPU was 3,072.984 seconds, averaging 52.05% of one logical core or 3.25% of the machine's 16 logical CPUs during the workload timer. The dataset SHA-256 was `ebe472d0085ab3554c278a62d1febfa12a261ca6c67480cdc30fc1b2992532f2`. Outcomes were 14,306 COMPLIANT, 71,498 REVIEW_REQUIRED and 14,196 VIOLATION: a 71.498% review rate.

The realized mix was 14,306 baseline, 43,004 multi-turn, 14,182 long transcript, 14,196 consent revoked and 14,312 authorized financial calls. Relative weights were 1/3/1/1/1 respectively. These are synthetic assumptions, including verified no-speech and verified transcript cases; their frequency is not evidence of a real call distribution. The timer excludes setup, final analysis and shutdown. During 392 sampled queue observations, the highest observed nonterminal job count was three of eight and highest observed queued count was three; sampling can miss brief peaks.

## Bounded profile and overload runs

The following fresh-database runs used seed 104, two workers and four driver in-flight slots. Capacity was eight except for the burst run, where it was one. Each row reconciled its accepted jobs to completed reports, had no failed or pending jobs and no expected-outcome mismatches.

| Profile / inputs | Accepted / completed | Duplicates / rejected | Backpressure retries | Review reports / completed | Elapsed s |
|---|---:|---:|---:|---:|---:|
| normal / 250 | 250 / 250 | 0 / 0 | 0 | 31 / 250 (12.4%) | 11.391 |
| adversarial / 250 | 108 / 108 | 0 / 142 | 0 | 108 / 108 (100%) | 4.828 |
| long-transcript / 100 | 100 / 100 | 0 / 0 | 0 | 100 / 100 (100%) | 4.969 |
| burst / 250 | 230 / 230 | 0 / 20 | 362 | 59 / 230 (25.65%) | 19.766 |
| duplicate-replay / 250 | 105 / 105 | 62 / 83 | 0 | 0 / 105 (0%) | 5.703 |

For each row, invoke `.\.venv\Scripts\python.exe -m benchmarks.controlled --size SIZE --seed 104 --namespace NAMESPACE --profile PROFILE --workers 2 --capacity CAPACITY --concurrency 4`. The respective namespaces are `p6normal250`, `p6adverse250`, `p6long100`, `p6burst250` and `p6dupreplay250`; profiles are `normal`, `adversarial`, `long-transcript`, `burst` and `duplicate-replay`. The capacity-one burst was an unpaced bounded driver, not an open-loop arrival simulation: 362 observed backpressure retries produced 612 total attempts for 250 generated inputs, and the 20 input rejections were forged-signature cases. The duplicate/replay mix generated 54 replay scenarios, all rejected as expected, and some duplicate scenarios repeated already-rejected input. The long-transcript run included 78 long and 22 multi-turn cases. These profile runs did not themselves observe retry exhaustion or lease expiration; independent burst drain-time was not measured.

`.\.venv\Scripts\python.exe -m benchmarks.fault_controlled` injected failure for one synthetic job and pre-expired another lease. Of three accepted jobs, two completed and one deliberately failed after exhausting two attempts; two reports were committed. The recovered job had fencing token 2 after stale token 1 and completed on its second attempt. Its completion was observed 0.031 seconds after the restarted pool began; all jobs reached their final state in 0.093 seconds. This is a small injected recovery observation with polling, not a recovery-time guarantee or a saturated-load experiment. Existing regression tests also check stale-worker finalization, retries, lock contention and failure isolation.

## Regression verification

After the benchmarks and fault harness were finalized, `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short` ran on Python 3.12.13 and returned **351 passed, 1 warning in 18.81 seconds**. The warning is the existing Starlette/AnyIO deprecation. The earlier 345-case baseline is preserved. Windows temporary-database access required the elevated execution context used for these runs.
