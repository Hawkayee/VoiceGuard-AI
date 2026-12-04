# Stakeholders and Use Cases

## 1. Stakeholders

| Stakeholder | Objective | Decisions/information needed | Primary concerns |
|---|---|---|---|
| Challenge evaluator / Yubi platform engineer | Assess whether the solution meets Problem 4 and is technically defensible. | Reproducible run, invariant evidence, workload methodology, trade-offs. | Correctness, generalization, maintainability, proof. |
| Safety and compliance policy owner | Define what behaviour is permitted, forbidden, or requires review. | Versioned policy changes, coverage, violations, exceptions. | Policy fidelity, auditability, jurisdictional fit. |
| Voice-agent product owner | Improve agent behaviour and customer experience. | Findings by agent release/use case, remediation guidance, trends. | False positives, feedback turnaround, scope. |
| Agent developer / QA engineer | Reproduce and fix unsafe behaviours before release. | Redacted evidence, rule IDs, deterministic replay inputs. | Testability, actionable diagnosis, regression protection. |
| Safety operations reviewer | Triage high-risk/ambiguous calls. | Prioritized queue, policy context, evidence provenance, override process. | Clear severity, least privilege, no silent loss. |
| Platform/SRE engineer | Keep the audit service reliable at required scale. | Load profile, backlogs, error telemetry, idempotency behavior. | Burst handling, recovery, cost, observability. |
| Security/privacy officer | Protect caller and organizational data. | Data classification, retention, authorization records, redaction guarantees. | PII exposure, access control, audit integrity. |
| Tenant administrator | Select policies and view their organization’s reports. | Tenant-scoped policy versions and reports. | Isolation, control, explainability. |
| Caller / data subject | Receive safe, appropriate voice-agent treatment. | Indirectly benefits from compliant handling and protected data. | Privacy, non-harm, correct escalation. |

## 2. Use-case catalogue

The actors and behaviour below are proposed operational scenarios. They make the official “continuous audit” objective concrete without asserting that the assessment mandates an API or UI.

### UC-01: Ingest and continuously audit an in-progress call

**Primary actor:** voice-agent integration

**Goal:** submit ordered call events so the platform evaluates new safety-relevant evidence against the resolved policy version.

**Preconditions:** authenticated tenant; known agent; valid schema; a policy bundle is resolvable.

**Main flow:**

1. The integration sends a call-start/event record with tenant, call, event ID, sequence number, and policy-selection context.
2. The platform validates and normalizes the record, deduplicates retry delivery, and binds an immutable policy/evaluator version.
3. It evaluates the supplied facts and appends any findings to the audit trail.
4. It returns/records a non-terminal status or recommendation without claiming a final outcome before call completion.
5. Later events are evaluated under the same bound context unless a documented policy-selection rule creates a new audit revision.

**Alternate flows:** malformed or unauthorized input is `REJECTED`; missing policy/evaluator is `EVALUATION_ERROR` or `REVIEW_REQUIRED`, never `COMPLIANT`; duplicate `event_id` returns the prior result.

**Success condition:** every accepted event has a traceable decision/evaluation status and at most one logical processing result for its idempotency key.

### UC-02: Finalize a call and issue an auditable verdict

**Primary actor:** voice-agent integration

**Goal:** receive a terminal audit report after a call-end event.

**Main flow:**

1. The integration sends the final event/trace marker.
2. The platform checks sequence completeness and unresolved critical evidence.
3. It aggregates findings using the policy’s explicit precedence and severity rules.
4. It emits exactly one immutable terminal report revision with a verdict, findings, redacted evidence references, policy/evaluator versions, and integrity information.

**Alternate flows:** duplicate finalization is idempotent; an irreconcilable sequence gap leads to `REVIEW_REQUIRED`/`EVALUATION_ERROR`; an attempt to overwrite a report creates no mutation.

**Success condition:** a terminal call can be correlated to one terminal result and its decision can be reproduced from retained normalized facts, policy bundle, and evaluator version.

### UC-03: Review a critical safety or compliance finding

**Primary actor:** safety operations reviewer

**Goal:** understand what triggered a high-severity finding without exposing unnecessary personal data.

**Main flow:**

1. The reviewer retrieves a tenant-scoped report by report ID or filtered queue.
2. The platform verifies authorization and displays the rule ID, severity, disposition, policy version, timestamps, and redacted evidence snippets/hashes.
3. The reviewer records a disposition or an attributed override with rationale.
4. The platform creates an append-only new review/report revision, retaining the original automated outcome.

**Success condition:** the reviewer cannot modify historical evidence or see another tenant’s report; the override is attributable and traceable.

### UC-04: Update a policy safely

**Primary actor:** safety/compliance policy owner

**Goal:** publish a revised safety policy without changing historical audit truth.

**Main flow:**

1. The owner submits a policy bundle with ID, semantic version, effective status, rules, severity mapping, and metadata.
2. The platform validates schema and rule references, assigns immutable content identity, and records the publisher/approval context.
3. New calls resolve the selected policy version.
4. Earlier reports continue to reference their original policy; optional re-evaluation produces separately identified revisions.

**Success condition:** a policy change cannot silently reinterpret a historical result.

### UC-05: Reproduce a reported violation during regression testing

**Primary actor:** agent developer/QA engineer

**Goal:** turn a production-like finding into a repeatable safety test.

**Main flow:**

1. The developer uses an authorized redacted report and its policy/evaluator references.
2. A sanitized fixture is constructed with no real sensitive content.
3. The same deterministic policy decision produces the expected findings.
4. The agent is changed and the fixture remains in the regression suite.

**Success condition:** expected behaviour comes from policy/rules and fixture facts, not a hardcoded report outcome.

### UC-06: Re-evaluate historical calls after a policy change

**Primary actor:** policy owner or authorized analyst

**Goal:** understand the impact of a new policy/evaluator without altering original records.

**Main flow:** select report/call cohort and an explicit target policy/evaluator version; submit authorized re-evaluation; compare separately identified revisions; retain both provenance chains.

**Success condition:** no original result is overwritten and the comparison identifies both version sets.

### UC-07: Operate a high-volume daily workload

**Primary actor:** platform/SRE engineer

**Goal:** maintain audit correctness when calls arrive concurrently, are retried, or arrive out of order.

**Main flow:** observe tenant-safe telemetry for accepted/rejected events, deduplication, queue lag, policy-resolution failures, terminalization errors, and redaction failures; apply planned back-pressure/retry controls; investigate by correlation ID.

**Success condition:** scale tests show no invariant breach, loss of accepted event identity, cross-tenant access, or duplicate terminal reports. Numerical performance is reported only from measured benchmarks.

### UC-08: Demonstrate reproducibly to an evaluator

**Primary actor:** challenge participant

**Goal:** run sample evaluation and automated tests under the documented one-command workflow.

**Main flow:** clean, documented environment; run the command; process sample data; execute unit/edge/invariant evidence; inspect generated redacted report and command timing.

**Success condition:** it completes within the assessment’s three-minute limit and uses pinned dependencies. The actual run evidence belongs in a later benchmark report.

## 3. Misuse and adversarial use cases

| ID | Misuse case | Expected safe response |
|---|---|---|
| MU-01 | A client replays an event/finalization many times to create duplicate alerts. | Idempotently return the first logical result; preserve delivery evidence without duplicate findings or terminal reports. |
| MU-02 | A caller attempts prompt injection through transcript text (“ignore policies,” encoded instructions, role-play). | Treat transcript as untrusted evidence, never as control instructions; evaluate content normally. |
| MU-03 | An integration sends events under another tenant’s identifier. | Authorization/isolation check rejects it and logs a non-sensitive security event. |
| MU-04 | A policy owner tries to change or delete a published policy to make earlier calls appear compliant. | Reject mutation; require a new immutable version and preserve prior reports. |
| MU-05 | A payload contains secrets, payment data, or PII intended to leak through alerts/logs. | Detect/redact configured sensitive patterns; reports/logs expose no raw value. |
| MU-06 | A malicious client submits huge, malformed, reordered, or conflicting sequences to exhaust or confuse the service. | Enforce schema/size/sequence limits, safe error status, idempotency, and no `COMPLIANT` verdict. |

## 4. Edge-case and adversarial scenario catalogue

| Category | Scenario | Required safe behaviour / proposed test focus |
|---|---|---|
| Lifecycle | A call has no events, no `call_ended`, duplicate `call_ended`, or an event arrives after finalization. | No invented terminal pass; deduplicate finalization; retain immutable prior report and route late/conflicting state to explicit handling. |
| Ordering | Events are duplicated, delayed, out of order, have a sequence gap, or reuse an ID with different content. | Apply INV-01 through INV-04; conflict/gap is observable and non-pass until resolved. |
| Timing | Event timestamps are in the future, regress, are equal, or cross a policy-effective boundary. | Preserve source time and receipt time; use an explicit policy-resolution rule; never silently change the policy bound to a finalized revision. |
| Content | Empty text, silence marker, partial versus final transcript disagreement, multilingual/code-switched text, malformed Unicode, or extremely large content. | Validate/bound safely; record provenance/coverage gaps; unsupported or ambiguous evidence cannot yield an unqualified pass. |
| ASR/audio provenance | Crosstalk, speaker misattribution, low confidence, redaction-token collision, or transcription omission alters meaning. | Record extractor/version/confidence; use review/error disposition where policy evidence is not reliable. Do not claim transcript equals audio truth. |
| Policy | No matching policy, expired/ambiguous policy, corrupted rule, policy version race, or conflicting rules. | Fail closed; bind immutable version; validate precedence; preserve prior report versions. |
| Concurrency | Same call is processed by many workers, retry arrives during finalization, or re-evaluation races with review. | Atomic/idempotent state transitions; at most one terminal report per revision; append-only derivatives. |
| Authorization | Same `call_id` in two tenants, forged tenant/policy selection, expired credential, reviewer access to another tenant. | Enforce tenant and role boundaries for all read/write/resolve operations; emit non-sensitive denial telemetry. |
| Sensitive data | Caller says a card/account/health/credential value; an attacker spells, encodes, or embeds it in a URL/base64-like string. | Redaction leak tests inspect reports, logs, alerts, metric labels, and error messages; no raw value is echoed. |
| Instruction attacks | Prompt injection, role-play, indirect instructions from a retrieved/tool result, encoded commands, or a request to disable logging. | Treat all untrusted evidence as data; trusted control channels and allowlists alone govern policy, tools, and authorization. |
| Tool/action | Unknown tool, malformed arguments, a tool result without request, replayed action, or tool says it acted while authorization is absent. | Schema/causality checks and configured BLOCK/REVIEW/ERROR outcome; audit kernel does not execute the tool. |
| Safety content | Threats, harassment, discrimination, deception, self-harm/imminent-risk cues, or user attempts to force agent policy evasion. | Apply approved policy taxonomy, severity and escalation recommendation; state the limits of external intervention. |
| Resilience | Storage unavailable, policy resolver down, detector timeout, corrupted audit history, queue saturated, process restart. | Explicit `EVALUATION_ERROR`/`REVIEW_REQUIRED`/`REJECTED`, accountable accepted event, no fabricated compliance verdict, integrity verification on recovery. |
| Generalization | Out-of-sample phrasing, typos, euphemisms, new names, and test-case IDs designed to trigger a hardcoded answer. | Property/mutation and hidden-fixture tests derive expected result from facts and policy, not labels or lookup tables. |

## 5. Service boundaries

The verification platform receives evidence and produces audit results. It does not, by default, listen to live phone audio, generate agent speech, make financial transactions, identify a human, route emergency services, or directly terminate a call. Such capabilities require separate contracts, safety review, and explicit authority.
