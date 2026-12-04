# Security and privacy design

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
