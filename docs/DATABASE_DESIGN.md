# Database design

## Implemented Step 4.7 versus proposal

The schema below is the earlier architecture proposal, not the current physical schema. Step 4.7 implements `calls`, `policies`, `jobs`, `reports`, `event_refs`, `replay`, `findings`, `evidence_refs`, `reviews` and `audit_entries`. It stores event references and hashes rather than raw transcript payloads; it has no revision/snapshot sequence, published-policy workflow, `available_at`, supersession relationship or automatic worker scheduler. `docs/STORAGE_DESIGN.md` is authoritative for the implemented schema, transaction boundaries, indexes and limitations; `docs/RECOVERY_STRATEGY.md` describes actual recovery. `PRAGMA user_version=1` is the only implemented migration. Earlier prospective diagrams and details remain below for future design review.

Proposed SQLite local schema. All IDs below are opaque TEXT; timestamps are UTC; `tenant_id` participates in all tenant-scoped keys and foreign keys. Enable `foreign_keys=ON` on every connection, WAL mode, bounded busy timeout, and explicit transactions. Durability settings and filesystem assumptions must be recorded during testing; SQLite is a single-writer local database, not distributed storage. Synthetic raw input is acceptable in the local demo; production raw transcript retention/encryption/access requires approved design.

```mermaid
erDiagram
  CALLS ||--o{ EVENTS : contains
  CALLS ||--o{ JOBS : schedules
  POLICY_VERSIONS ||--o{ JOBS : binds
  JOBS ||--o| AUDIT_RESULTS : produces
  AUDIT_RESULTS ||--o{ VIOLATIONS : contains
  VIOLATIONS ||--o{ EVIDENCE : cites
  AUDIT_RESULTS ||--o{ HUMAN_REVIEWS : receives
  AUDIT_RESULTS ||--o{ AUDIT_RESULTS : supersedes
```

| Table | Essential columns, constraints and indexes |
|---|---|
| `calls` | `(tenant_id, call_id)` primary key; `state`, `next_sequence`, `bound_policy_id`, `bound_policy_version`, `created_at`, `ended_at`; FK to policy version. `state` constrains OPEN/CLOSED; closed evidence immutable. |
| `events` | `(tenant_id, event_id, source_id)` primary key; `call_id`, `sequence`, `event_type`, `occurred_at`, `payload`, `canonical_hash`; FK `(tenant_id,call_id)` to calls; UNIQUE `(tenant_id,call_id,sequence)`; index `(tenant_id,call_id,sequence)`. Conflicting ID or sequence is 409. |
| `policy_versions` | `(tenant_id,policy_id,version)` primary key; canonical YAML, hash, state, effective interval, approver. Published rows immutable; draft edits create a version. Resolver rejects ambiguous intervals. |
| `jobs` | `job_id` PK; tenant/call FK; `revision`, `snapshot_seq`, policy/evaluator versions, `state`, `attempt`, `available_at`, `lease_owner`, `lease_token` integer, `lease_until`, `last_error`; UNIQUE `(tenant_id,call_id,revision,snapshot_seq)`. Index `(state,available_at,lease_until)`. |
| `audit_results` | `result_id` PK; `job_id` UNIQUE NOT NULL FK; tenant/call, `revision`, `snapshot_seq`, `is_terminal`, status, policy/evaluator/hash, completeness, optional `parent_result_id`, timestamps. UNIQUE `(tenant_id,call_id,revision,snapshot_seq)`. Partial UNIQUE index on `(tenant_id,call_id,revision) WHERE is_terminal=1`. Composite tenant/call FK prevents cross-tenant linkage. |
| `violations` | `violation_id` PK; result FK, rule ID, disposition, severity, reason, event reference; UNIQUE `(result_id,rule_id,event_ref,reason)` using non-null canonical event reference. Index `(tenant_id,severity,created_at)`. Includes review findings even when not proven violations. |
| `evidence` | `evidence_id` PK; result/violation FK; event reference, field/span reference, classification and redacted metadata. No default free-text snippet. Explicitly authorize evidence dereference. |
| `human_reviews` | `review_id` PK; result FK, tenant, reviewer principal, decision, sanitized rationale, time, optional idempotency key. Append-only; unique tenant/reviewer/idempotency key when supplied. |
| `audit_entries` | tenant, stream ID, sequence, previous hash, canonical entry hash and metadata; UNIQUE `(tenant_id,stream_id,sequence)`; externally protected checkpoint `(stream,sequence,hash)` needed for rollback/tail detection. |

Result status is constrained to `COMPLIANT`, `VIOLATION`, `REVIEW_REQUIRED`, `EVALUATION_ERROR`; `REJECTED` is an intake error, not an accepted call result. A result's snapshot and policy/evaluator versions define what was assessed. A completed call revision has at most one terminal result, while intermediate snapshots and new re-evaluation revisions remain separate. Foreign keys with tenant components must be backed by matching unique indexes; migrations must test enforcement.

## Transaction boundaries

1. **Ingest:** authenticate and validate outside transaction. `BEGIN IMMEDIATE`; compare canonical key/hash, create call and bind published policy on start, insert events and job(s), append audit entry; commit before 202. Same key/hash returns prior receipt; conflicting payload or sequence rolls back. Batch is per-call atomic, with individual outcomes.
2. **Claim:** short `BEGIN IMMEDIATE`, choose eligible pending/expired lease in deterministic order, increment `lease_token` and attempts, set owner/expiry, commit. Compute outside transaction.
3. **Complete:** short transaction checks `state=LEASED`, owner, token and unexpired lease, then inserts result/findings/evidence, appends chain entry and transitions job to DONE atomically. Failed check discards stale computation. Uniqueness constraints are the final duplicate guard.
4. **Review/re-evaluation:** authorized review appends review record; a derivative result or re-evaluation gets a new revision and parent reference. No update to prior result or published policy.

SQLite triggers can reject updates/deletes of published policy/results/audit entries, but do not defend against filesystem administrators. Independent checkpoints and backups require controlled external storage in production. Crash and retry behavior is in [CONCURRENCY_DESIGN.md](CONCURRENCY_DESIGN.md).
