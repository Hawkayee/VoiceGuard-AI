# Scalability and performance plan

No numbers in this document are benchmark results. Official target: 100,000 calls/day. Arithmetic average is `100000 / 86400 = 1.1574 calls/s`; 10x is 1,000,000/day or `11.5741 calls/s`. Neither defines peak arrival or latency.

## Capacity model

Let `λc` be accepted calls/s, `e` mean events per call, `t` mean transcript characters per call, `λe = λc * e` events/s, and `λa` completed audits/s. For stability over a sustained window, measured completed service capacity must exceed accepted work, `λa > λc`, with headroom for bursts, retries, model cost and recovery. If each event generates a provisional evaluation, evaluation rate can approach `λe`, not `λc`. With illustrative `e=20`, averages are 23.15 events/s at 100k/day and 231.48 events/s at 10x; this is a scenario, not an observed workload.

Let `s` be mean worker seconds per evaluation, `w` effective parallel workers and `u<1` desired utilization. Approximate capacity is `w*u/s` evaluations/s before DB/contention constraints. For a burst rate `λb` lasting `T` seconds and processing capacity `μ`, queue demand is approximately `max(0,(λb-μ)*T)` jobs plus retry headroom. Drain time after the burst is backlog/(μ−λnormal), only when μ>λnormal. Limit jobs by bytes and count; worst-case event size and events per call control memory and disk, not just averages. Text processing costs scale with transcript length, rule count and model token/chunk limits; inference must be timed separately and model concurrency bounded.

## Proposed test profiles

| Profile | Workload and purpose |
|---|---|
| Sample | Small synthetic fixture through one command; assert correctness and record elapsed time against 180 seconds on a declared environment. |
| Daily | Actual 24-hour run of 100k calls, or clearly labeled accelerated sustained test meeting AC-OFF-03; vary call lengths, events, concurrency, duplicates and gaps. Report duration and backlog. |
| Burst | Explicit peak multiplier/duration, queue capacity, retry distribution and worker count; prove overload rejects before acceptance and drains after arrival subsides. |
| 10x | 1m calls/day equivalent, with same disclosed payload and burst profile; distinguish infeasible test environments from measured failures. |
| Fault/recovery | Restart worker/DB, inject lock contention, exhausted disk and detector failures; reconcile accepted input keys with explicit states. |
| Detection | Separate labeled synthetic/consented corpus with per-category precision, recall and uncertainty/review rates if appropriate; no accuracy claims without labels and protocol. |

## Measurement and migration

Report calls accepted/s, transcript events/s, bytes/s and completed audits/s separately; report p50/p95/p99 intake-to-ack, event-to-decision and end-to-end audit latency, queue depth/age, CPU, memory, disk growth, SQLite busy/lock time, retries and failures. Include hardware, OS, Python, pinned dependency/model versions, seed, workload distributions, warm-up, repetitions, confidence intervals where appropriate, and raw counters. Report rejected/failed work separately from completed throughput. Averages cannot hide unbounded backlog.

SQLite's single writer, per-event write amplification and repeated full-call evaluation are likely bottlenecks, not measured findings. First reduce write transactions via bounded batches, indexed scans, snapshot coalescing that preserves event accountability, incremental deterministic state and short writes; benchmark each change. If sustained load or HA demands exceed measured local limits, migrate repository to PostgreSQL with tenant constraints and row-level job claims; use an external durable broker only if DB job polling is measured as the limiting factor. Distributed workers need equivalent lease fencing, idempotency and outbox semantics. Model batching/quantization or a separate local inference service is optional after profiling; no dependency on a remote paid API. See [CONCURRENCY_DESIGN.md](CONCURRENCY_DESIGN.md).
