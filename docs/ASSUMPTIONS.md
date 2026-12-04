# Assumptions and Open Decisions

## Status and rule of use

None of the following assumptions is an official requirement. They exist because the assessment defines the objective but not the operating contract. An assumption may guide a proposed requirement only while it is marked **Proposed**; it must be confirmed, changed, or retired before implementation depends on it.

The source distinction is deliberate:

- **Official**: the assessment requires continuous auditing for policy/safety breaches at 100,000 daily calls.
- **Project instruction**: `AGENTS.md` requires an invariant-first, reproducible, no-paid-API default evaluation.
- **Assumption**: how a call arrives, which policies apply, how quickly a result is needed, and who may view evidence.

## Decision register

| ID | Assumption / missing information | Provisional decision | Why it is needed | Owner / question to resolve | Status |
|---|---|---|---|---|---|
| A-01 | The assessment does not define whether input is audio, transcript, events, or all three. | Accept transcript and agent-action traces first; make audio a referenced optional artifact. | Defines a tractable audit boundary and avoids claiming ASR capability. | Product/evaluator: must raw audio be assessed? | Proposed |
| A-02 | “Continuously audit” does not state whether audit is pre-action, in-call, post-call, or batch. | Support event-by-event evaluation plus terminal-call reports in the contract; live enforcement is out of scope. | Allows continuous audit without assuming call-control authority. | Product/evaluator: what intervention time is required? | Proposed |
| A-03 | Policy sources, jurisdictions, and industry regulations are unspecified. | Policies are tenant-selectable, versioned configurations; no policy is claimed to be legally complete. | Prevents invented legal requirements. | Compliance owner: which jurisdictions/domains must be represented? | Open |
| A-04 | “Safety breach” is not operationally defined. | Model it as a configurable rule finding with severity and evidence, not a single classifier label. | Makes it measurable and extensible. | Safety owner: approve severity rubric and rule catalogue. | Proposed |
| A-05 | Caller consent and recording law are not specified. | Capture consent assertions/events when supplied, evaluate a configurable consent rule, and never infer legal consent from silence. | Critical privacy boundary. | Compliance owner: consent wording and jurisdiction rules? | Open |
| A-06 | Identity/authentication evidence is unspecified. | Treat identity verification as an upstream claim; prohibit privileged actions when required verification evidence is absent. | Avoids falsely asserting identity. | Product/security: accepted identity assurance signals? | Proposed |
| A-07 | No language/locale coverage is stated. | Version 1 documents English transcript evaluation only; unsupported/ambiguous language is `REVIEW_REQUIRED`, not `COMPLIANT`. | An honest limitation and fail-safe default. | Evaluator: required languages/code switching? | Open |
| A-08 | Call duration, transcript size, concurrency profile, and burst rate are absent. | Use parameterized workloads: average 100,000/day is 1.157 calls/s; benchmark scenarios will include documented bursts rather than infer a required peak. | Capacity cannot be responsibly dimensioned from a daily total alone. | Platform/evaluator: peak calls/s and payload distribution? | Open |
| A-09 | No latency SLO is stated. | No numerical production latency promise is made. The future benchmark will report p50/p95/p99 separately for ingestion and evaluation. | Prevents fabricated target/results. | Product/evaluator: decision deadline per call/event? | Open |
| A-10 | No retention, deletion, residency, or legal-hold rules are defined. | Persist redacted evidence in reports; defer raw-content retention to an approved data-lifecycle design. | PII minimization. | Privacy/legal: data categories, retention and residency? | Open |
| A-11 | No tenancy model is stated. | Include `tenant_id` and isolation in every contract even if challenge data uses one tenant. | Makes the design safe to scale and test. | Product: single or multi-tenant deployment? | Proposed |
| A-12 | No override/review process is stated. | Human overrides are append-only, attributable events that create a new report revision; they do not alter the machine result. | Preserves audit integrity. | Operations: reviewer roles and SLAs? | Proposed |
| A-13 | No ground-truth corpus or expected detection accuracy is supplied. | Tests use labelled synthetic/consented fixtures and rule oracles; accuracy/fairness claims await a disclosed dataset. | Keeps test evidence genuine. | Evaluator: will a hidden corpus and scoring protocol be used? | Open |
| A-14 | The assessment says 100,000 calls/day but does not specify availability, recovery, or durability. | Define delivery/idempotency and audit-integrity invariants now; set numeric SLOs after architecture/workload review. | Correctness precedes premature SLOs. | Platform owner: RPO/RTO and availability target? | Open |
| A-15 | The assessment does not prescribe a UI. | API/CLI-readable report is sufficient for initial scope; any UI is optional and must not contain raw sensitive evidence by default. | Meets audit goal without speculative front-end scope. | Evaluator: demonstration UI expected? | Deferred |
| A-16 | AI/ML use is permitted but no model/provider is required. | Default evaluation must not require paid external APIs; any optional model must be locally reproducible and version-pinned. | Required by AGENT-05, aligns with OFF-13. | Architecture review: approve model/tool choices later. | Proposed |
| A-17 | The official PDF uses an example “zero double-fills for Problem 4,” which is not otherwise defined for a voice audit. | Interpret the required invariant evidence as no duplicate finalized audit/report for one idempotency key; do not invent a domain-specific “fill.” | Makes the generic example relevant without misquoting it as a functional feature. | Evaluator: confirm expected P4 invariant examples, if any. | Open |
| A-18 | Emergency/self-harm events may be present, but no escalation partner or protocol is supplied. | Flag configured imminent-risk phrases/actions as critical and `REVIEW_REQUIRED`/`VIOLATION`; do not claim emergency dispatch capability. | Safety without implying unavailable real-world intervention. | Safety/legal: approved response and escalation protocol? | Open |

## Explicit non-assumptions

The following must not be silently assumed later:

- An LLM’s output is reliable enough to be the final safety decision.
- A policy’s name implies a legal obligation in all jurisdictions.
- Transcription text faithfully captures audio or speaker intent.
- A `COMPLIANT` result proves the call was ethically or legally perfect; it means only that supplied evidence satisfies the selected implemented policy bundle.
- 100,000 calls/day establishes a particular peak throughput, response-time target, availability target, or storage size.
- The platform can terminate calls, contact emergency services, authenticate callers, or remediate a violation unless an approved integration explicitly provides it.

## Requirement-change procedure

Before an open item becomes a build decision:

1. Record the authority (assessment clarification, product owner, compliance owner, or architecture review).
2. Replace or retire the assumption and update affected `P-*` requirements, policies, acceptance criteria, and traceability rows.
3. Version the policy/contract change and add the required test cases.
4. Do not retrospectively relabel a proposed decision as an official assessment requirement.
