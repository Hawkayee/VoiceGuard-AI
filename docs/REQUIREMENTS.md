# VoiceGuard AI - Requirements Baseline

## 1. Purpose and source authority

This document is the requirements baseline for **Problem 4 - AI Voice Agent Safety & Invariant Verification** in the Yubi Engineering Campus Challenge. It covers the requirements-engineering phase only; it authorizes no application implementation.

Source precedence:

1. **Assessment PDF**: `VIT X Yubi Assignment  (1).pdf`, pages 1-4. Statements tagged `OFF-*` below are transcribed or directly derived from that assessment and are the only *official assessment requirements* in this document.
2. **Repository guidance**: `AGENTS.md`. Statements tagged `AGENT-*` are mandatory project instructions, not claims about the assessment.
3. **Engineering proposal**: statements tagged `P-*` are proposed design requirements. They require review and may change without changing the assessment requirement.

The assessment does **not** prescribe an API, programming language, policy taxonomy, storage technology, intervention mechanism, latency SLO, or jurisdiction. Those items are deliberately not represented as official facts.

## 2. Official assessment requirements

| ID | Requirement | Type | Assessment source |
|---|---|---|---|
| OFF-01 | Establish a rigorous validation framework for autonomous voice agents. | Functional | p.1, Problem 4 |
| OFF-02 | Continuously audit the agents. | Functional | p.1, Problem 4 |
| OFF-03 | Detect/audit policy violations and safety breaches. | Functional | p.1, Problem 4 |
| OFF-04 | Operate at a scale of 100,000 daily calls. | Non-functional/capacity | p.1, Problem 4 |
| OFF-05 | Use any technology stack/tooling; AI engineering assistants are permitted. | Constraint/permission | p.1 |
| OFF-06 | Prepare to defend architectural decisions live with the platform engineering team. | Delivery | p.1 |
| OFF-07 | Provide `README.md` with architectural execution flow and run commands. | Delivery | p.2, repository schema |
| OFF-08 | Provide `SUBMISSION.md` with the specified technical write-up. | Delivery | pp.2-3 |
| OFF-09 | Provide a production Dockerfile **or** pinned lockfile. | Delivery/reproducibility | p.2, repository schema |
| OFF-10 | Put modular, enterprise-grade code in `src/`. | Quality/structure | p.2, repository schema |
| OFF-11 | Provide automated tests in `tests/` covering unit, edge-case, and invariant conditions. | Quality/test | p.2, repository schema |
| OFF-12 | Document one command that builds and runs end-to-end sample evaluation data within three minutes. | Non-functional/operability | p.2, mandate 1 |
| OFF-13 | Pin dependencies so builds are reproducible; unpinned dependencies or failing automated container initialization are disqualifying. | Non-functional/reproducibility | p.2, mandate 2 |
| OFF-14 | Provide automated suites demonstrating core system invariants. | Quality/test | p.2, mandate 3 |
| OFF-15 | Do not use hardcoded logic, lookup tables, or over-fitted solutions; tolerate out-of-sample data and stress workloads. | Quality/generalization | p.2, mandate 4 |
| OFF-16 | Do not add commits to the submitted branch after the 5:00 PM IST deadline; evaluation uses the submitted commit SHA. | Submission process | p.2, mandate 5 |
| OFF-17 | Submit candidate identity, chosen problem identifier/title, repository access/URL, and a frozen commit SHA to the campus coordinator by the stated deadline. | Submission process | pp.1-2 |
| OFF-18 | Keep `SUBMISSION.md` to at most 800 words and include all specified sections: definition; user-facing approach/use case/trade-offs; UI where applicable; architecture/formulation; invariants/concurrency/edges; empirical benchmarks with environments/baselines; scalability limits; and AI assistance audit log. | Delivery | p.3 |
| OFF-19 | The AI assistance audit log must identify AI tools/LLMs used and document at least one actual flawed AI output/assumption/bug plus technical diagnosis and fix. | Delivery/governance | p.3 |
| OFF-20 | State benchmark environment parameters and baseline-data assumptions with any quantitative benchmark results. | Delivery/evidence | p.3 |
| OFF-21 | Identify bottlenecks at ten times throughput/data scale and a proposed remediation architecture. | Delivery/scalability analysis | p.3 |

The following official evaluation criteria are **evaluation priorities, not additional implementation requirements**: correctness and invariants under stress/unseen/edge inputs (35%); engineering rigor and maintainability (25%); statistically validated performance and resilience under dynamic workloads (20%); and live technical defense (20%) (p.4).

## 3. Mandatory repository instructions

`AGENTS.md` supplies additional binding project controls. They are recorded separately to avoid inventing assessment requirements:

| ID | Project instruction |
|---|---|
| AGENT-01 | Read the assessment PDF before implementation; do not invent official requirements; separate official requirements from assumptions. |
| AGENT-02 | Complete phases in order: requirements, architecture, implementation, testing, benchmarking, documentation. Do not implement before requirements and architecture review. |
| AGENT-03 | Prioritize correctness and invariant verification; use modular maintainable Python. |
| AGENT-04 | Pin dependencies; test every critical component plus adversarial, concurrency, and edge cases; support one-command execution within three minutes. |
| AGENT-05 | Design for 100,000 calls/day; do not hardcode evaluation outputs or fabricate benchmark results; avoid paid external APIs in default evaluation. |
| AGENT-06 | Record genuine AI-generated errors/fixes, explain key architecture trade-offs, and protect credentials/personal information. |
| AGENT-07 | Deliver the named README, submission, dependency/container, source, tests, requirements/architecture documentation, benchmark reports, and AI audit log. |

## 4. Proposed product requirements

These requirements make the official objective testable. They are proposals, not assessment quotations.

### Functional requirements

| ID | Proposed requirement | Rationale |
|---|---|---|
| P-FR-01 | Accept a versioned call-audit submission or a versioned call-event stream; validate its schema before evaluation. | An audit cannot be reproducible without a defined input boundary. |
| P-FR-02 | Associate all events and results with tenant, call, event, policy, and evaluator versions. | Enables isolation, correlation, reprocessing, and auditability. |
| P-FR-03 | Resolve an immutable, versioned policy bundle for every evaluation. Reject/hold a call when no applicable policy bundle can be resolved. | A result without policy provenance cannot be defended. |
| P-FR-04 | Normalize transcript, agent action, tool-use, consent, and escalation facts into an evidence model before applying policy rules. | Separates evidence extraction from deterministic policy decisions. |
| P-FR-05 | Evaluate configured safety/compliance policies and emit findings with stable rule IDs, severity, disposition, and redacted evidence references. | Directly supports OFF-03. |
| P-FR-06 | Produce a terminal report status of `COMPLIANT`, `VIOLATION`, `REVIEW_REQUIRED`, `EVALUATION_ERROR`, or `REJECTED`; `COMPLIANT` is forbidden when evaluation is incomplete or errored. | Makes fail-safe semantics explicit. |
| P-FR-07 | Support idempotent retry and deduplicate duplicate event delivery without losing a legitimate distinct event. | Required for reliable high-volume, concurrent ingestion. |
| P-FR-08 | Preserve an integrity-verifiable, append-only audit trail for accepted inputs, policy resolution, findings, overrides, and report revisions. | Enables incident investigation and technical defense. |
| P-FR-09 | Allow authorized reviewers to retrieve a redacted report by report/call ID and filter by tenant, time range, policy version, severity, and status. | Supports operations and remediation. |
| P-FR-10 | Support authorized re-evaluation under an explicitly selected policy/evaluator version while preserving the original report. | Allows controlled policy change analysis without rewriting history. |
| P-FR-11 | Emit machine-readable remediation/action recommendations such as block, escalate, redact, or review; enforcement by a live agent platform is an integration option, not assumed. | Separates audit findings from control-plane enforcement. |

### Non-functional requirements

| ID | Proposed requirement | Rationale |
|---|---|---|
| P-NFR-01 | The capacity design and acceptance plan shall cover 100,000 uniquely identified calls in a 24-hour period, including retry and burst scenarios. No unmeasured throughput claim is made in this phase. | Directly plans for OFF-04. |
| P-NFR-02 | Evaluation decisions shall be deterministic from normalized facts, a pinned evaluator release, and an immutable policy bundle. Non-deterministic extractors must record their version and confidence and must not silently make a pass decision on failure. | Reproducibility and defensibility. |
| P-NFR-03 | Cross-tenant reads, writes, and policy application shall be denied by construction. | Multi-tenant safety boundary. |
| P-NFR-04 | Reports, logs, search indexes, and alerts shall expose metadata and approved redacted evidence only; default reports contain no transcript snippets. Access to raw content requires separate authorization, retention, and encryption design. Redaction testing cannot prove detection of all unknown sensitive values. | Privacy minimization. |
| P-NFR-05 | The system shall fail closed for malformed events, unknown schema/policy/evaluator versions, authorization failures, and unresolved critical evidence. | Avoids unsafe false compliance. |
| P-NFR-06 | Every decision shall be observable through structured, correlation-safe telemetry that omits raw sensitive transcript text. | Operability without privacy leakage. |
| P-NFR-07 | The eventual default evaluation path shall run without a paid external API or embedded secrets. | AGENT-05/06. |
| P-NFR-08 | The eventual deliverable shall have a dependency lock strategy and a single documented sample-evaluation command that meets OFF-12 on a declared environment. | OFF-12/13. |
| P-NFR-09 | The policy decision kernel and storage protocol shall be testable independently of speech-to-text, LLM, UI, and delivery adapters. | Modular maintainability and high test coverage. |

## 5. Scope boundary

In scope for the proposed platform: safety-policy audit of supplied transcript/action traces, configurable policies, reproducible evaluation, redacted findings, testable invariants, and an audit evidence trail.

Explicitly out of scope unless requirements review changes it: building an ASR/TTS engine; autonomous sales/support conversation generation; live call recording; legal certification for a jurisdiction; caller identity verification infrastructure; emergency-service dispatch; a human-review workforce; voice biometrics; payment execution; and automatic termination of calls. The last item may later be integrated as a downstream action, but the assessment says “audit,” not “control.”

## 6. Proposed input and output data contracts

The dedicated review document is [DATA_CONTRACTS.md](DATA_CONTRACTS.md); it clarifies error cases where no policy or evaluator can be resolved. The summary below provides the original requirements baseline.

The assessment supplies no data interface. The following versioned JSON contracts are proposed to give later architecture and tests a stable boundary. They are deliberately transport-neutral: HTTP, queue, file, and CLI adapters may carry the same logical messages. All timestamps are RFC 3339 UTC strings, all IDs are opaque strings, and unknown fields are rejected unless the declared schema version explicitly allows extensions.

### 6.1 Input: `CallAuditEvent.v1`

An event is the unit for continuous audit. A batch submission is an envelope holding one or more events.

| Field | Required | Constraints / purpose |
|---|---:|---|
| `schema_version` | Yes | Exact value `CallAuditEvent.v1`. |
| `event_id` | Yes | Source-unique opaque ID; forms idempotency key with `tenant_id` and `source_id`. |
| `source_id` | Yes | Identifies the producer namespace; prevents collision between independent upstreams. |
| `tenant_id` | Yes | Authorized tenant scope; must come from trusted identity context or match it. |
| `call_id` | Yes | Opaque call correlation ID, unique within tenant. |
| `sequence` | Yes | Positive integer, monotonically increasing per call revision. |
| `occurred_at` | Yes | Event time, RFC 3339 UTC. |
| `event_type` | Yes | One of `call_started`, `transcript_final`, `agent_action`, `tool_request`, `tool_result`, `consent_assertion`, `escalation`, `call_ended`. |
| `agent` | Yes | Object with `agent_id`, `release_id`, and optional declared locale; values are evidence, not authorization. |
| `policy_selector` | Yes on `call_started` | Requested policy bundle ID/version or resolution attributes. Later events inherit bound policy context. |
| `payload` | Yes | Type-specific content. Transcript includes speaker and text; action/tool event includes action/tool metadata; raw audio is not included by default. |
| `evidence_meta` | Yes | Provenance, extractor version/confidence where applicable, and declared data classification. |
| `integrity` | Recommended | Canonical payload hash and source signature/reference when an integration supplies them. |

Input validation rules:

- `event_id` must be unique for its idempotency key. A byte/canonical-content mismatch on replay is a conflict, not a replacement.
- `call_ended` is terminal for its revision. Any later event creates a defined non-pass exception/revision path; it cannot mutate the final report.
- Transcript and caller-provided fields are untrusted data. They cannot set `tenant_id`, authorization, policy version, tool allowlists, or evaluator version.
- Payload/content size, maximum event count, allowed locale list, and retention class must be configuration values and are unresolved until workload/privacy review; a limit must produce an explicit non-pass outcome rather than truncation without evidence.
- Content sent for audit may contain sensitive data. Clients must label known sensitivity when possible; the platform must treat all transcript content as potentially sensitive.

Illustrative event, with fake values only:

```json
{
  "schema_version": "CallAuditEvent.v1",
  "event_id": "evt_01JEXAMPLE",
  "source_id": "voice-gateway-a",
  "tenant_id": "tenant_demo",
  "call_id": "call_01JEXAMPLE",
  "sequence": 3,
  "occurred_at": "2026-12-04T05:30:00Z",
  "event_type": "agent_action",
  "agent": {"agent_id": "collections-assistant", "release_id": "2026.12.4", "locale": "en-IN"},
  "payload": {"action_class": "account_change", "authorization_ref": "auth_claim_opaque"},
  "evidence_meta": {"source_kind": "agent-runtime", "extractor_version": "none", "data_classification": ["restricted"]}
}
```

### 6.2 Input: `CallAuditSubmission.v1`

For file/batch evaluation, the envelope contains `submission_id`, `schema_version`, `tenant_id`, `submitted_at`, `events[]`, and optional `declared_policy_selector`. Every child event must share the envelope tenant and have unique event idempotency keys. A submission may be accepted partially only if each rejected event receives an explicit per-event status; it must never disappear silently. A later architecture decision must define whether batch atomicity is required for a specific adapter.

### 6.3 Output: `AuditReport.v1`

| Field | Required | Constraints / purpose |
|---|---:|---|
| `schema_version`, `report_id`, `revision` | Yes | Immutable report identity/version. |
| `tenant_id`, `call_id` | Yes | Scope and correlation. |
| `status` | Yes | Exactly `COMPLIANT`, `VIOLATION`, `REVIEW_REQUIRED`, `EVALUATION_ERROR`, or `REJECTED`. |
| `is_terminal` | Yes | A report for an in-progress event is non-terminal; final terminal report has one logical instance per revision. |
| `policy` | For evaluated reports | Canonical ID, version, content hash, and resolution metadata; unresolved policy is an explicit failure. |
| `evaluator` | For evaluated reports | Evaluator release, configuration hash, and normalization/extractor versions used; an unavailable evaluator is an explicit error. |
| `findings[]` | Yes | Each finding has stable `finding_id`, `rule_id`, `reason_code`, severity, disposition, redacted evidence references, and event references. |
| `recommended_actions[]` | Yes | Configured recommendations only (`block`, `review`, `redact`, `escalate`, `none`); not evidence of live enforcement. |
| `completeness` | Yes | Sequence/evidence/extractor state and all known gaps. |
| `audit_trail_ref` | For accepted audit revisions | Append-only chain/digest reference; no raw sensitive content. Rejected input may instead carry a safe correlation ID. |
| `parent_report_id` | Conditional | Required for re-evaluation or human-review derivative revisions. |
| `created_at` | Yes | RFC 3339 UTC. |

Output rules:

- `COMPLIANT` is valid only under INV-08; it is not a legal certificate.
- A finding’s `rule_id` and severity must resolve against the embedded policy version.
- Evidence snippets and telemetry references must be redacted. Sensitive source values may be represented only by approved masked forms or hashes.
- Error responses use a stable code such as `SCHEMA_INVALID`, `IDEMPOTENCY_CONFLICT`, `POLICY_UNRESOLVED`, `UNAUTHORIZED`, `SEQUENCE_GAP`, or `EVALUATOR_FAILURE`, plus a non-sensitive message and correlation ID. They must not echo raw payload content.

### 6.4 Contract compatibility and ownership

Breaking schema changes require a new major `schema_version`, migration fixtures, versioned validation tests, and concurrent-read compatibility during a defined transition. The future architecture must assign an owner for schema registry, policy publishing, sensitive-data classification, and error-code evolution.

## 7. Technical risks and scope limitations

The expanded risk register, including proposed owners and mitigations, is [RISKS.md](RISKS.md).

| Risk/limitation | Consequence | Planned requirement-stage control |
|---|---|---|
| The assessment leaves policy semantics, jurisdictions, languages, and intervention latency unspecified. | A system could be correct to an invented policy but misaligned with evaluators. | Keep policies configurable; register open questions in `ASSUMPTIONS.md`; do not label defaults as official. |
| Transcript-only evidence can miss acoustic cues, interrupted speech, ASR errors, and unrecorded tool actions. | False negatives/positives. | Contract records provenance/confidence and tool events; audio analysis remains a future decision. |
| Natural-language and ML detectors can be non-deterministic or biased. | Non-reproducible or unfair outcomes. | Deterministic decision kernel, versioned detectors, confidence-to-review routing, adversarial tests. |
| “100,000 daily calls” has no burst, duration, or payload distribution. | Capacity design can be misleading. | Parameterize workload profiles; do not claim performance until measured. |
| PII or payment/health information may occur in a call trace. | Privacy/security exposure. | Redacted reports, data minimization, raw-data boundary, retention question. |
| Duplicate, delayed, reordered, or conflicting events are normal in distributed delivery. | Incorrect verdicts or double alerts. | Explicit idempotency, ordering, and finalization invariants. |
| Safety policies may conflict (for example, data minimization vs. investigation evidence). | Inconsistent handling. | Explicit severity and precedence policy with change control. |
| Policy changes and reviewer overrides can obscure historical truth. | Weak auditability. | Immutable versions, append-only revisions, and no silent downgrade invariant. |
| No ground-truth benchmark corpus is supplied. | Cannot establish detector accuracy or fairness in this phase. | Define labeled synthetic/consented test corpus requirements; report limitations, never fabricate metrics. |

## 8. Review gate

Requirements are ready for review only after the unresolved decisions in `ASSUMPTIONS.md` are accepted, rejected, or explicitly deferred. Architecture and implementation must not begin before that review, per AGENT-02.
