# Test and evidence strategy

No tests or benchmarks have been executed in this architecture phase. Each planned requirement and invariant test is tracked in [TRACEABILITY_MATRIX.md](TRACEABILITY_MATRIX.md); implementation must update that matrix with actual test names and evidence. Use `pytest` for unit/integration tests, Hypothesis for bounded state-machine/property tests, temporary isolated SQLite databases and synthetic data. Fixed seeds support reproducibility; randomized runs must print the seed on failure.

| Level | Planned coverage | Oracle / evidence |
|---|---|---|
| Contract/unit | Event, batch, policy and API schemas; normalization; rule predicates; status truth table; redaction and role checks. | Valid and invalid fixtures with expected reason/status, no side effects for rejected input. |
| State/property | Identity, consent, disclosure, action and escalation reducers; arbitrary ordered/reordered/missing sequences; invariant checks. | Transitions and no-unsafe-pass properties, invariant positive and failure examples. |
| Semantic | Category positives, negatives, paraphrases, obfuscation, context, unsupported language, unknown and timeout. | Separately recorded candidate/unknown outputs; labeled corpus required for precision/recall; no guarantee of complete detection. |
| SQLite integration | Foreign keys/unique indexes, policy publication, transaction rollback, checkpoint, review and tenant query boundaries. | Real database constraints reject invalid relations/duplicate terminal results; trusted checkpoint catches tail/rollback. |
| Concurrency/fault | Many identical/conflicting requests; worker lease race, expiry, fencing, crash before/after commit; busy DB/full queue. | Exactly one committed effect/result; stale worker cannot commit; accepted keys accounted for, no unsafe pass. |
| API/E2E | Single/batch submission, per-item errors, status/results, policies, review, health/metrics, offline sample. | Status codes and schemas match API; authorization and redaction verified; one-command run timed. |
| Load/capacity | Daily, accelerated, burst, 10x, long-transcript, retries and restart profiles. | Input/accepted/completed/error ledger reconciles; real elapsed time, rates and backlog disclosed; no simulated clock as throughput proof. |
| Security | Prompt injection, YAML/regex abuse, forged tenant, seeded PII and secrets in all output surfaces, role abuse. | Control channel unchanged, scoped denial, no seeded raw value in exposed outputs. |

## Specific evidence obligations

- T-003 records accepted calls, accepted event count, completed terminal audits, explicit failures, pending backlog and workload duration. An accelerated run supports a sustained-rate claim only over the measured window; it does not prove 24-hour reliability.
- T-019 uses independent DB connections/processes to race retries and commit attempts. T-020 verifies trusted-checkpoint tamper and rollback detection while documenting the no-checkpoint limitation.
- T-024 compares canonical decision and finding content, excluding timestamps and generated IDs. Optional model inference is only replayable from recorded outputs and pinned configuration.
- T-025/027 seed known synthetic sensitive values; a successful scan is not proof of universal redaction. Raw real transcripts are excluded from the default fixture set.
- Every rule has positive, negative, missing/ambiguous and adversarial cases; every core invariant has meaningful positive and negative tests. Mutation tests should demonstrate that changed policy/evidence affects outcomes, guarding against fixed outputs.
- Sample execution uses exact locked dependencies, a declared image/build environment and no runtime network or paid credential after provisioning. Measure build plus run from the specified clean starting condition; report cached versus uncached separately and do not assume either meets the 180-second limit.

Test failure or unavailable service must not be reported as success. Benchmark reports include commands, environment, versions, seed, data distribution, repetitions and raw measurements; only measured data enters submission documentation.
