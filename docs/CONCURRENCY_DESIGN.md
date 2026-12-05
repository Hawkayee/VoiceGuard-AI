# Concurrency, idempotency and recovery

## Implemented worker pool (Step 4.8)

Step 4.9 additionally scopes worker claims and expired-lease recovery to the pool's configured policy tenant, preventing one tenant's pool from consuming another tenant's jobs in a shared database. The admission capacity remains shared by worker jobs in that database. This is a local prototype, not a production multi-tenant service.

`WorkerPool` admits each verified complete signed envelope in a short transaction with its call, immutable policy snapshot and job. `job_inputs` holds the envelope and availability time; the admission limit counts pending, retrying and processing worker jobs across pools sharing the database. Duplicate submissions return the existing job ID. Batch admission is per item and reports backpressure individually. The fixed worker threads atomically select and claim eligible jobs, increment the lease token and process outside the write transaction. Completion uses the existing fenced transaction for replay, report and job state. An expired lease is reclaimed on a later poll; a stale worker cannot commit. Failures retry with bounded attempts and exponential backoff. Shutdown stops new claims and waits for running work; unclaimed jobs stay durable.

This stores raw signed envelopes locally and has no encryption, retention, identity or authorization layer. Use synthetic data only until appropriate protections are designed. Existing version 1 jobs without stored input require resubmission. Lease renewal is not implemented, so choose a lease exceeding typical evaluation duration and expect duplicate computation after expiry. Explicit test clocks are for synthetic demonstrations; normal work uses the current clock. Metrics count distinct persisted jobs, not duplicate submissions; processing duration covers successful final attempts and throughput is since pool construction. Neither the local workload nor these metrics establish 100,000-call capacity.

SQLite serializes writers; API and worker use independent connections, WAL and short transactions. Database uniqueness, rather than in-memory locks, protects concurrent requests and multiple local workers. Start with one worker and benchmark before raising concurrency. Never keep a transaction open during semantic inference.

## Event and job lifecycle

An event key is `(tenant_id, source_id, event_id)` and its canonical digest covers the validated semantic payload plus relevant trusted metadata; canonicalization version is recorded. Same key and digest returns the prior receipt; same key with different digest is a 409 conflict. A unique `(tenant,call,sequence)` protects ordering across source IDs. Separate sequence keys cannot silently overwrite each other.

Each accepted snapshot schedules a uniquely keyed job. To avoid evaluating incomplete snapshots, worker processes the next eligible contiguous snapshot for a call; out-of-order events remain pending until the gap resolves or the configured deadline produces an explicit review outcome. A `call_ended` event cannot produce a compliant terminal report unless its entire required prefix is available. Late evidence after terminalization is not silently added: it requires an explicit new revision/re-evaluation.

Job states: `PENDING -> LEASED -> DONE`, or `LEASED -> PENDING` with backoff for transient failure; `LEASED -> FAILED` on permanent error/attempt exhaustion. Expired leases are reclaimed by a new owner with a monotonically increasing fencing token. A stale worker cannot commit because the final transaction verifies owner, token and unexpired lease. Lease duration must exceed the bounded processing timeout or be renewed atomically; renewal failure aborts commit.

Crash after input commit leaves a recoverable pending job. Crash after lease lets it expire. Crash during result transaction rolls the transaction back; crash after commit leaves DONE with one result. Duplicate computation is possible; duplicate committed results are prevented by the job-result unique constraint and terminal partial unique index. There is no claim of exactly-once execution or delivery to an external system.

## Backpressure and recovery

Enforce configured byte/event/batch limits before acceptance and a maximum pending-job count inside the ingest transaction. When full, return 429 with `Retry-After` or 503 for service unavailable; never acknowledge work that was not committed. Use bounded retry attempts with exponential backoff and jitter for transient locks and inference errors. Exhausted jobs record `EVALUATION_ERROR` or `REVIEW_REQUIRED` for the affected snapshot, with a safe reason; manual replay creates a new job/revision without rewriting history. Queue saturation, oldest job age, expired leases, failure counts and retry counts are observable without transcript labels.

Restart runs migrations/integrity checks, recovers expired leases, resumes pending jobs and reconciles accepted event/job ledgers. Backup restore requires reconciliation and a trusted checkpoint outside the restored store; SQLite WAL backups must use SQLite's supported consistent backup mechanism. A full disk, unavailable DB or lost encryption key must produce explicit service failure, not a compliant result. No recovery-time or durability SLO is asserted without measurements and deployment assumptions.
