# Persistent storage design (Step 4.7)

This is a local prototype implementation, not a statement of official Yubi policy or a production storage certification. `SQLiteStore(path, busy_timeout_ms=3000)` uses file-backed SQLite, per-connection foreign keys, WAL, parameterized statements, bounded timeouts, `BEGIN IMMEDIATE`, and transactional schema version 1 (`PRAGMA user_version`). Initialization is repeatable; unknown future versions fail. There is currently only the initial migration. Connections close after each operation. A single local writer remains a throughput limit.

## Data and constraints

| Table | Purpose and key constraints |
|---|---|
| `calls` | Tenant/call primary key and canonical submission hash; same ID with changed content conflicts. |
| `policies` | Tenant/policy/version primary key, tenant/fingerprint unique; canonical immutable policy JSON recompiled and fingerprint checked on retrieval. |
| `jobs` | One tenant/call/policy-fingerprint job, bounded attempts, owner, lease, fencing token, state and sanitized error code. |
| `reports` | One report per job and tenant/call/fingerprint; tenant-scoped foreign keys and immutable serialized report. It includes verdict, findings, coverage, detector versions, errors and timing. |
| `event_refs` | Tenant/source/event identity, tenant/call/sequence and tenant/call/event uniqueness; signed-event digest, no raw transcript. |
| `replay` | Tenant/issuer/key/nonce primary key, digest and call/event/subject binding; foreign key to the event reference. |
| `findings`, `evidence_refs` | Report findings and cited event references, with scoped foreign keys. |
| `reviews` | Append-only human decisions; original automated report remains unchanged. |
| `audit_entries` | Per-call sequenced, hash-linked state changes and report/review references. |

Indexes include `idx_jobs_state(state, lease_until)`, `idx_reports_tenant(tenant_id, call_id)`, `idx_findings_rule(rule_id, disposition)`, and SQLite's primary-key/unique indexes. Triggers prevent updates and deletions of immutable records. Jobs are intentionally mutable through fenced transitions. Hashes and opaque identifiers can still be sensitive; storage is not encrypted, retention is not implemented, and authorized filesystem access is required. No general PII-redaction guarantee is made.

## Execution and identity

`PersistentAuditService` validates the signed envelope and preflights deterministic authentication and completeness before reserving a call or job. Forged or incomplete input cannot reserve valid evidence. Incomplete input returns its review result without a persisted completed report. The parsed submission is serialized as canonical JSON and hashed; repeated identical submissions return the existing audit, while changed content for the same tenant/call is rejected. Different tenants have separate namespaces.

The service captures the target policy snapshot, creates or finds the job transactionally and claims a time-limited lease. Evaluation, including semantic inference, runs outside a database write transaction. Its process-local replay ledger is staging only: no result is committed or returned as a persisted success until the final transaction enforces durable identities. A concurrent duplicate may receive `JobBusyError` and must retry. Job and call acceptance records may remain when later processing fails.

The final transaction verifies the live owner, fencing token, lease, and report/job binding; writes or verifies all event identities and nonce bindings; inserts the report, findings, evidence references and audit entry; and marks the job completed. An error or conflict rolls all of these back. An identical signed history may be audited under a new policy fingerprint: its original signed completion manifest is checked against the stored original snapshot, while the new report references the target snapshot. Changed event content or nonce binding is a conflict, including a re-signing that changes an event's canonical attestation. Re-evaluation with changed detector versions or evaluation time under the *same* policy fingerprint is not supported by this idempotency key.

These repository methods are trusted internal building blocks, not an authorization boundary. They do not authenticate users or protect against callers bypassing the service. No REST service is provided. The hash chain is append-oriented, not tamper-proof: a database administrator can alter the database and recompute hashes. A separately secured checkpoint is required to detect historical truncation. Process-local metrics describe attempted evaluation, not necessarily committed reports.
