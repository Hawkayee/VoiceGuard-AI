# Proposed Data Contracts

## Implemented capture-attestation extension

The existing signed call-end completion manifest may additionally include `speech_capture` with `issuer`, `key_id`, `status`, `transcript_count` and `signature`. A missing or incomplete claim is parseable but cannot establish capture. `status` is `complete`, `no_speech` or `incomplete`; trusted verifier configuration, not caller flags, establishes whether a claim is authorized. The separately authorized capture-only key must be distinct from event-issuer key material and signs a canonical statement bound to the tenant, call, source, end event, signed subject/scope and issuance time, preceding-event digest, status and count. Exact signing and authorization rules are in [evidence design](EVIDENCE_STATE_DESIGN.md). This is a project-level safety contract, not an official assessment requirement.

For transcript-triggered conversational policies, a matching positive count and `complete` establish `VERIFIED_TRANSCRIPT`; a zero count and `no_speech` establish `VERIFIED_NO_SPEECH`. Both still rely on the capture issuer's truthfulness. Any missing, unverified or incomplete coverage yields REVIEW_REQUIRED unless a confirmed deterministic BLOCK requires VIOLATION. `UnifiedAuditReport.v1.speech_coverage` exposes the separate result; structural `complete` does not imply that capture was verified. Historic immutable COMPLIANT reports without the field are presented as REVIEW_REQUIRED by supported reads while their stored original remains unchanged.

## Status and scope

These are proposed, transport-neutral logical contracts for requirements review. The assessment requires continuous safety auditing but does not specify formats, fields, transport, or status values. These proposals refine P-FR-01 through P-FR-11 and are subject to the open decisions in [ASSUMPTIONS.md](ASSUMPTIONS.md). They do not describe an implemented API or claim a particular JSON Schema exists.

All IDs are opaque strings; timestamps use RFC 3339 UTC. Unknown fields are rejected unless the declared schema version explicitly permits extensions. Payload limits, supported languages, retention and batch atomicity remain open decisions. Inputs may contain sensitive information and must be treated accordingly.

## CallAuditEvent.v1

| Field | Required | Contract |
|---|---|---|
| `schema_version` | Yes | `CallAuditEvent.v1`. |
| `event_id` | Yes | Source-unique ID; with `tenant_id` and `source_id` forms the idempotency key. |
| `source_id` | Yes | Producer namespace. |
| `tenant_id` | Yes | Must match the authenticated tenant context. |
| `call_id` | Yes | Unique within the tenant. |
| `sequence` | Yes | Positive integer, monotonically increasing within a call revision. |
| `occurred_at` | Yes | Source event time in UTC. |
| `event_type` | Yes | `call_started`, `transcript_final`, `agent_action`, `tool_request`, `tool_result`, `consent_assertion`, `escalation`, or `call_ended`. |
| `agent` | Yes | Object containing `agent_id`, `release_id`, and optional locale. Claims in this object do not grant authorization. |
| `policy_selector` | On `call_started` | Bundle ID/version or resolution attributes; subsequent events inherit the bound policy. |
| `payload` | Yes | Type-specific evidence; transcript events include speaker and text, action/tool events include action/tool metadata. Raw audio is not included by default. |
| `evidence_meta` | Yes | Source provenance, extractor version/confidence where applicable, and declared data classification. |
| `integrity` | Recommended | Canonical payload hash and source signature/reference where available. |

An identical replay of the same idempotency key has one logical effect; the same key with different canonical content is a conflict. Missing sequence information cannot silently result in `COMPLIANT`. A `call_ended` finalizes its revision; late evidence follows an explicit exception or new-revision path and cannot modify the original report. Untrusted transcript content cannot set trusted tenant, policy, authorization, or tool-control fields.

Example event, containing synthetic data:

```json
{
  "schema_version": "CallAuditEvent.v1",
  "event_id": "evt_example_003",
  "source_id": "gateway_demo",
  "tenant_id": "tenant_demo",
  "call_id": "call_example",
  "sequence": 3,
  "occurred_at": "2026-12-04T05:30:00Z",
  "event_type": "agent_action",
  "agent": {"agent_id": "assistant_demo", "release_id": "1.0", "locale": "en-IN"},
  "payload": {"action_class": "account_change", "authorization_ref": "claim_example"},
  "evidence_meta": {"source_kind": "agent-runtime", "extractor_version": "none", "data_classification": ["restricted"]}
}
```

## CallAuditSubmission.v1

The batch envelope contains required `submission_id`, `schema_version`, `tenant_id`, `submitted_at`, and `events[]`, plus optional `declared_policy_selector`. Child events must match the envelope tenant and have unique idempotency keys. If an adapter permits partial acceptance, it must return an explicit result for each rejected event. Whether a given adapter requires atomic batch handling is unresolved.

## AuditReport.v1

| Field | Required | Contract |
|---|---|---|
| `schema_version`, `report_id`, `revision` | Yes | Immutable report identity and revision. |
| `tenant_id`, `call_id` | Yes | Tenant scope and call correlation. |
| `status` | Yes | `COMPLIANT`, `VIOLATION`, `REVIEW_REQUIRED`, `EVALUATION_ERROR`, or `REJECTED`. |
| `is_terminal` | Yes | Whether this is a final report for the revision. |
| `policy` | For evaluated reports | Resolved bundle ID, version, content hash and resolution metadata. If resolution fails, report the failure explicitly rather than inventing a policy. |
| `evaluator` | For evaluated reports | Release, configuration hash, and normalization/extractor versions used. An unavailable evaluator is recorded as an explicit error. |
| `findings[]` | Yes | Stable finding ID, rule ID, reason code, severity, disposition, redacted evidence references and event references. Empty when none were produced. |
| `recommended_actions[]` | Yes | Configured recommendations: `block`, `review`, `redact`, `escalate`, or `none`; these do not prove external enforcement occurred. |
| `completeness` | Yes | Sequence/evidence/extractor status and known gaps. |
| `audit_trail_ref` | For accepted audit revisions | Reference to append-only audit trail and digest, with no raw sensitive content. Rejected input may instead carry a safe correlation ID. |
| `parent_report_id` | Conditional | Required for re-evaluation and human-review derivative revisions. |
| `created_at` | Yes | UTC creation time. |

`COMPLIANT` means only that available evidence meets the selected implemented policy; it requires complete evaluation and no unresolved critical evidence or blocking finding. It is not a legal certification. Findings must reference rules in the recorded policy version. Reports and logs expose redacted evidence only; treatment of hashes of sensitive values requires privacy review.

Phase 2 clarification: default reports contain rule metadata and opaque evidence references, not transcript snippets. A local demo may persist synthetic raw input for replay; real raw transcripts require separately approved retention, encryption and access controls. `REJECTED` is an intake response when no call was accepted; it need not create an audit report. The evaluation status `COMPLIANT` is equivalent to the requested policy concept PASS, and is permitted only when all required checks completed and evidence is sufficient.

## Errors and evolution

Errors carry a stable code, non-sensitive message and correlation ID without echoing raw payloads. Proposed codes include `SCHEMA_INVALID`, `IDEMPOTENCY_CONFLICT`, `POLICY_UNRESOLVED`, `UNAUTHORIZED`, `SEQUENCE_GAP`, and `EVALUATOR_FAILURE`. Invalid/unauthorized inputs and failed or incomplete evaluation must not produce a compliant verdict.

Breaking changes require a new major schema version, migration fixtures and compatibility tests. Schema ownership, transition periods, detailed event-specific payload schemas, canonicalization and retention remain architecture-review decisions. The policy-bundle contract is described in [SAFETY_POLICIES.md](SAFETY_POLICIES.md); related guarantees and proposed tests are in [INVARIANTS.md](INVARIANTS.md) and [TRACEABILITY_MATRIX.md](TRACEABILITY_MATRIX.md).
