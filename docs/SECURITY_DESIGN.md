# Security and privacy design

## Implemented local API boundary (Step 4.9)

Bearer credentials are configured externally and mapped to a tenant, principal and `ingest`, `reviewer` or `admin` role. Protected queries bind the credential tenant and return 404 for unknown or other-tenant records. Tokens are compared via constant-time digest comparison, never intentionally logged, and are separate from evidence-signing keys. API results expose selected metadata and evidence references instead of raw transcript text. Error handlers suppress exception details; audit review records preserve the machine verdict. The server reads complete signed envelopes through the existing bounded, duplicate-key-rejecting validation path.

Phase 5 replaced raw caller-supplied call and event identifiers in external responses with HMAC references after a synthetic sensitive identifier was found in a job response. A random per-application reference key makes references stable only within that instance; they change on restart. This reduces raw identifier disclosure but does not hide all possible sensitive fields, encrypt stored envelopes, or provide durable cross-instance reference keys.

This is a local synthetic prototype, not a production security boundary: credentials live in process environment variables, are static, and have no rotation, per-user revocation, rate limiting or access-audit trail. The sample signing key is public. HTTP has no TLS; bind loopback only. SQLite stores unencrypted signed envelopes, with no retention or deletion controls. The sample refuses production mode and must not be used for real customer or financial data. `*.sqlite3-wal` and `*.sqlite3-shm` are ignored by Git, but filesystem permissions, backups and any other storage location remain the operator's responsibility.

## Threat boundaries

Transcript, tool output, filenames, JSON and policy drafts from untrusted clients are data, never system instructions. Validate trusted tenant/role separately from payload fields. The demo uses synthetic calls and a clearly labeled local identity adapter; it must fail startup in a production mode unless an authenticated identity provider and secrets configuration are supplied. Production authorization enforces least privilege for ingestion, policy author, policy approver, reviewer and operator, with tenant predicates on every query and opaque cross-tenant 404s.

Policy configuration uses safe parsing, bounded YAML resources and allowlisted predicates. No dynamic execution. Limit input bytes/events, request rates, queue size and regex complexity; select regex primitives that avoid catastrophic backtracking. Authenticate and restrict metrics and health details. Log request IDs, rule IDs and status, never raw transcript, tokens, headers or sensitive values. Metadata-only reports and opaque evidence IDs are the safe default; any access to source evidence requires role authorization and an approved data lifecycle.

## Data and operational controls

- Local sample data is synthetic; exclude runtime database, credentials and artifacts from source control. Do not commit production calls.
- Production transport encryption, encrypted storage/backups, managed keys, rotation, retention, deletion, residency and legal hold require explicit deployment decisions. SQLite's normal file storage is not encryption by itself.
- A hash chain detects changes relative to a trusted independent checkpoint. A local-only chain does not detect truncation or rollback by an administrator; production requires independently protected, regularly exported checkpoints and restore verification.
- Track access, policy publication and human review without recording sensitive payloads; restrict access to evidence references. Avoid stable unsalted hashes of low-entropy sensitive values, which may be reversible by guessing.
- Handle denial, full disk, poisoned input, detector timeout and storage errors as explicit errors or review states, never silent passes. Do not claim the audit service blocks a live agent action unless a separate enforcement integration is designed and verified.

Tests cover cross-tenant access, forged roles, untrusted instructions, YAML abuse, regex/oversize denial of service, seeded sensitive data leakage across logs/reports/metrics, policy tampering, error handling and checkpoint verification. Redaction tests cannot prove detection of every sensitive value. See T-014, T-017, T-020, T-021, T-025–027 and T-030.
