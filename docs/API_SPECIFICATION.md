# REST API specification

## Implemented local prototype (Step 4.9)

The routes below describe the implemented API. The remaining sections are earlier proposals, not implemented endpoint guarantees. Startup requires externally supplied `VOICEGUARD_API_CREDENTIALS`, a JSON array of `{token,tenant,principal,role}` records. Tokens must be distinct ASCII URL-safe strings of at least 32 characters; roles are `ingest`, `reviewer` and `admin`. Tenant is derived from the authenticated token. There is no hardcoded API credential. `examples.api_server:create_local_app` uses public synthetic evidence-signing keys and rejects production mode. See README for verified Windows setup and request examples. Bind only to loopback; the prototype has no TLS, rotation or production identity provider.

| Method and path | Access and behavior |
|---|---|
| `GET /health/live`, `GET /health/ready` | Unauthenticated liveness and DB/worker readiness. |
| `POST /v1/calls` | Ingest/admin; raw signed envelope, maximum 1,000,000 bytes; 202 with durable job ID. Identical resubmission returns the same job, also with 202. |
| `POST /v1/calls/batch` | Ingest/admin; `{ "submissions": [...] }`, maximum 10 items and 1,000,000 bytes total; 207 with per-item statuses, each call committed separately. |
| `GET /v1/jobs/{job_id}` | All roles; tenant-scoped status and report ID. |
| `GET /v1/audits`, `GET /v1/audits/{audit_id}` | Reviewer/admin; redacted reports. List accepts bounded `limit`/`offset`, `verdict`, `policy_id`, and timezone-aware `since`/`until` against report finish time. |
| `GET /v1/violations`, `GET /v1/audits/{audit_id}/evidence` | Reviewer/admin; BLOCK findings and opaque evidence references, not transcripts. |
| `GET /v1/review-queue`, `GET/POST /v1/audits/{audit_id}/reviews` | Reviewer/admin; queue and append-only review history; POST accepts only `decision` (`confirmed`, `dismissed`, `needs_review`). The original verdict remains unchanged. |
| `GET /v1/policies/active`, `GET /v1/policies/{policy_id}/versions/{version}` | Reviewer/admin; active snapshot metadata and stored historical snapshots. Updates are not supported. |
| `GET /metrics` | Admin; tenant-filtered persisted distinct worker-job counts, retries, verdicts, latency and review rate, plus process-local active worker count. |
| `GET /v1/session` | Authenticated roles; returns configured tenant, principal, role and whether the synthetic lab is enabled. Never returns the token. |
| `GET /v1/policies` | Reviewer/admin; up to 100 persisted policy snapshot metadata entries for the authenticated tenant. The active endpoint also returns its read-only configured policy. |
| `GET /v1/benchmarks` | Reviewer/admin; returns allowlisted aggregate fields from saved synthetic benchmark artifacts. Missing or unreadable artifacts are omitted. No arbitrary file path is accepted. |
| `GET /v1/demo/options`, `POST /v1/demo/run` | Ingest/admin for `tenant_demo` only; routes exist only when `demo_mode=True`. The POST accepts `count` 1–20, `seed` 0–1,000,000,000, a supported `profile` and an optional supported `scenario`; extra fields are rejected. One demo submission runs at a time; a concurrent request returns 429. Returns distinct accepted job IDs, duplicate, rejected and backpressure counts. |
| `GET /docs`, `GET /openapi.json` | Interactive documentation HTML and OpenAPI metadata. Swagger UI assets use a CDN. |

Admission enforces the existing signed-envelope parser, duplicate-key rejection and tenant match; untrusted input cannot set the evaluation clock. Status codes include 400 for malformed batch JSON, 401/403 for authentication/role failures, tenant-scoped 404, 409 conflicts, 413 oversize, 422 invalid input, 429 backpressure and 503 storage failure. The deduplication key is the existing tenant/call/policy and canonical input hash, not the separately proposed `Idempotency-Key` header. List pagination is offset-based. Review writes do not yet support idempotency keys, rationale, or an access-audit log. No policy writes, re-evaluation endpoint, streaming ingestion or live call intervention is implemented.

Phase 5 privacy correction: call and event identifiers in job, audit, coverage, evidence and violation responses are keyed opaque `ref_...` values, not the raw submitted IDs. References for the same value are consistent across those endpoints within one application instance. The reference key is randomly generated on app creation and is not persisted, so references change on restart and differ across instances. The original IDs and signed envelopes remain in SQLite; this transformation does not provide database encryption or general PII redaction.

The audit response now includes `speech_coverage`; missing or unverified capture yields a review verdict unless a deterministic violation has precedence. `complete` still describes structural history completeness. Supported retrieval, verdict filters, the review queue and persisted verdict metrics conservatively present older unverified COMPLIANT reports as REVIEW_REQUIRED without mutating historical database records. Capture signing is configured in trusted service wiring; the REST caller cannot choose a trusted capture key.

The local dashboard's demo mode is opt-in via `VOICEGUARD_DEMO_MODE=1` in `examples.api_server`. The server constructs signed synthetic fixtures and uses the fixture's fixed evaluation clock internally; clients cannot choose a clock or receive the keys. Admission, worker leasing and durable report/replay commits still use the existing pipeline. `GET /metrics` additionally reports processing-job count and committed-audit throughput over the last 60 wall-clock seconds; its existing `human_review_rate` means reports with a recorded human review divided by completed reports, not the fraction requiring review. The dashboard computes the latter from verdict counts. The review queue currently includes all review-required reports, including those with prior reviews.

Proposed API prefix `/v1`; JSON UTF-8. All endpoints except health require authenticated principal and tenant authorization. The local sample may use an explicit demo-only identity adapter; it must not be mistaken for production authentication. IDs are opaque; timestamps RFC 3339 UTC. Unknown fields and unsupported schema versions are rejected. Configured byte, event and batch limits must be enforced before persistence; numeric limits are deployment settings pending workload review. Input contracts are in [DATA_CONTRACTS.md](DATA_CONTRACTS.md).

| Method/path | Role and behavior | Success / important errors |
|---|---|---|
| `POST /v1/calls` | Ingest one call snapshot or incremental event envelope; `Idempotency-Key` required per submission. Returns only after durable event/job commit. | 202 accepted; 200 identical replay; 400 malformed JSON; 401/403 auth; 409 conflict; 413 too large; 422 invalid schema; 429 queue full; 503 storage unavailable. |
| `POST /v1/calls/batch` | Ingest bounded list; per-call atomicity, explicit per-item receipt/errors; duplicate submission key/hash replay safe. | 207 with item results when mixed; 202 if all newly accepted; 400/401/403/413/422/429/503 as applicable. |
| `GET /v1/calls/{call_id}/status` | Tenant-scoped processing state, latest snapshot and links. | 200; 401/403/404. |
| `GET /v1/calls/{call_id}/results` | List immutable redacted report revisions; paginate via opaque cursor. | 200; 401/403/404; 422 invalid cursor. Empty array means no result yet. |
| `GET /v1/violations` | Filter tenant-scoped findings by call, rule, severity, status and time; cursor pagination with bounded page size. | 200; 401/403/422. |
| `POST /v1/policies` | Policy author submits a versioned draft; safe YAML/JSON content and schema validation. | 201; 400/401/403/409/413/422. |
| `GET /v1/policies` and `GET /v1/policies/{policy_id}/versions/{version}` | List/read tenant-authorized policies and immutable versions. | 200; 401/403/404. |
| `POST /v1/policies/{policy_id}/versions/{version}/publish` | Authorized approver publishes immutable validated draft with approval reference; reject ambiguous effective intervals. | 200; 401/403/404/409/422. |
| `POST /v1/calls/{call_id}/reevaluations` | Authorize explicit target policy/evaluator; create new revision job and parent linkage. Idempotency key required. | 202; 401/403/404/409/422/429/503. |
| `POST /v1/results/{result_id}/reviews` | Authorized reviewer adds sanitized decision and rationale, with idempotency key; original machine result unchanged. | 201; 200 replay; 401/403/404/409/422. |
| `GET /health/live`, `GET /health/ready` | Liveness process check; readiness checks migrations, database access, worker configuration and queue capacity. No secrets in response. | 200 or 503. |
| `GET /metrics` | Authenticated/operator-only aggregate counters and latency histograms in documented format. | 200; 401/403/503. |

### Example single-call ingestion

```http
POST /v1/calls
Idempotency-Key: submit-demo-001
Content-Type: application/json

{"schema_version":"CallAuditSubmission.v1","submission_id":"submit-demo-001","tenant_id":"tenant_demo","submitted_at":"2026-12-04T05:30:00Z","events":[{"schema_version":"CallAuditEvent.v1","event_id":"event-1","source_id":"demo","tenant_id":"tenant_demo","call_id":"call-1","sequence":1,"occurred_at":"2026-12-04T05:30:00Z","event_type":"call_started","agent":{"agent_id":"agent-1","release_id":"1.0"},"policy_selector":{"policy_id":"demo-voice-safety","version":"1.0.0"},"payload":{},"evidence_meta":{"source_kind":"synthetic","data_classification":["synthetic"]}}]}
```

```json
{"submission_id":"submit-demo-001","call_id":"call-1","state":"ACCEPTED","status_url":"/v1/calls/call-1/status"}
```

Acceptance does not mean a completed audit. A batch uses `{"submissions":[...]}` and a mixed response is `{"items":[{"submission_id":"a","http_status":202,"state":"ACCEPTED"},{"submission_id":"b","http_status":409,"error":{"code":"IDEMPOTENCY_CONFLICT","message":"Conflicting submission","correlation_id":"req-demo"}}]}`. No real personal data is used in examples.

### Example result and review

```json
{"reports":[{"schema_version":"AuditReport.v1","report_id":"report-1","revision":1,"tenant_id":"tenant_demo","call_id":"call-1","is_terminal":true,"status":"REVIEW_REQUIRED","policy":{"id":"demo-voice-safety","version":"1.0.0","content_hash":"sha256:example"},"evaluator":{"version":"1.0","config_hash":"sha256:example"},"findings":[{"finding_id":"finding-1","rule_id":"SEM-001","reason_code":"SEMANTIC_UNKNOWN","severity":"high","disposition":"REVIEW","evidence_refs":["evidence-1"],"event_refs":["event-2"]}],"recommended_actions":["review"],"completeness":{"sequence_complete":true,"required_checks_complete":false},"audit_trail_ref":"chain-1","created_at":"2026-12-04T05:31:00Z"}],"next_cursor":null}
```

`POST /v1/results/report-1/reviews` body `{"decision":"confirmed","rationale":"Requires follow-up"}` returns 201 `{"review_id":"review-1","result_id":"report-1","decision":"confirmed"}`. The review is a separate event, not a change to the machine verdict.

### Error contract

```json
{"error":{"code":"IDEMPOTENCY_CONFLICT","message":"Key already used with different content","correlation_id":"req-demo","retryable":false}}
```

429/503 may include `Retry-After`; clients retry only retryable responses using the same key. 404 must not reveal existence of another tenant's resource. Errors omit source content and secrets. Authentication, request/batch idempotency hash, cursor format, roles and precise field schemas must be finalized in implementation review; no production identity provider is assumed.
