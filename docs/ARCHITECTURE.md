# Architecture overview and requirements review

**Historical architecture proposal:** the review and ADRs below record the original design, not the current implementation. In particular, the implemented policy catalogue uses JSON rather than YAML, and the dashboard uses React rather than the proposed Streamlit option. The current synthetic prototype is implemented and measured as documented in [implementation status](IMPLEMENTATION_STATUS.md), [deployment design](DEPLOYMENT_DESIGN.md), [frontend architecture](FRONTEND_ARCHITECTURE.md) and [performance report](PERFORMANCE_BENCHMARK_REPORT.md). It is not production-ready.

Official Problem 4 requires a rigorous framework to continuously audit voice agents for policy/safety breaches at 100,000 calls/day (assessment p.1). Scale, policy details, API and language choices below are engineering decisions. The submission and reproducibility requirements are catalogued in [REQUIREMENTS.md](REQUIREMENTS.md). The assessment PDF was read in the preceding requirements phase; `AGENTS.md` and the complete requirements pack were reviewed for this phase.

## Requirements review and corrections

| Finding | Correction and rationale | Verification |
|---|---|---|
| A local hash chain was said to detect every deletion/rollback. | Chain checks need an independently protected checkpoint to detect tail removal or whole-store rollback. Local mode verifies only against an exported trusted checkpoint. | T-020: tamper, truncation and restore using checkpoint; demonstrate limitation without one. |
| Redaction wording implied complete discovery of sensitive values. | Default reports contain no free-text evidence; tests cover seeded values, not all possible secrets. Raw input is synthetic in the demo; production storage needs privacy approval. | T-025/027 seeded leak scans and access tests. |
| Logical-day workload was treated as sufficient proof of daily capacity. | AC-OFF-03 now requires a real 24-hour test or a clearly limited accelerated sustained-rate test with bounded backlog and reconciliation. | T-003 records actual duration, throughput and backlog. |
| Event idempotency and exactly-once language could imply exactly-once execution or external actions. | Guarantee one committed logical effect for an idempotency key; workers may execute more than once. No automatic external enforcement is claimed. | T-019 concurrency/crash and T-023 side-effect boundary. |
| Policies or evaluators were required even for unresolved failures; rejected input was conflated with an audit result. | Fields are conditional when unavailable; intake rejection is an HTTP error and need not create a report. | T-014/016 unknown policy and malformed-input tests. |
| A gap, unknown language, or failed classifier could appear to pass; semantic outputs were not clearly scoped. | Any unresolved required evidence yields review/error, never COMPLIANT. The local lexical detector is limited and is not a calibrated semantic model or proof of safety. | T-018/026 missing evidence, detector failure and unsupported language. |
| Requirements describe a broad multi-tenant, live event platform and optional UI under a short deadline. | Define a modular single deployable with SQLite and bounded scope; design review and dashboard behind interfaces. Production identity, external checkpoints, audio, legal coverage and distributed infrastructure are explicit follow-ups. | Phase gates in IMPLEMENTATION_PLAN; no production readiness claim. |

Review is documented, but requirements and architecture remain subject to human review before implementation per `AGENTS.md`.

## Architecture

One Python service exposes FastAPI and runs a bounded SQLite-backed job worker; a deterministic policy kernel and a local, explicitly limited semantic candidate detector consume ordered transcript/action events. Each accepted event creates durable work in the same transaction. The worker evaluates a snapshot, persists an immutable result and findings, and marks the job complete atomically. A CLI runs a sample through the same service layer. The API provides redacted review queues and metrics; an optional local dashboard consumes them. Detailed diagrams are in [HLD.md](HLD.md), interfaces in [LLD.md](LLD.md), and schemas in [DATABASE_DESIGN.md](DATABASE_DESIGN.md).

The default semantic adapter uses versioned, local lexical patterns and context windows as candidate detection. It can emit a positive candidate or `UNKNOWN`; lack of a match is **not** evidence of semantic safety. For a policy that requires semantic clearance, `UNKNOWN` leads to `REVIEW_REQUIRED`. Optional local model inference is an adapter with pinned artifact and recorded outputs; model failures, uncertainty and absent models never silently pass. No model, labeled dataset or accuracy claim is assumed.

## Architecture decisions

| ADR | Decision and alternatives | Consequences |
|---|---|---|
| ADR-01 | Modular monolith with API, worker and CLI; separate domain ports from adapters. Alternative: microservices. | Simple local run and testing; separate components into services only when measured bottlenecks justify operational complexity. |
| ADR-02 | SQLite WAL, foreign keys and a durable jobs table for local mode; PostgreSQL and a broker are migration options. | Zero external services; SQLite serializes writers and is not a distributed queue. Do not claim production capacity before measurement. |
| ADR-03 | Typed YAML policy data compiled to allowlisted rule primitives; no `eval`, arbitrary Python, or caller-supplied instructions. | Auditable and safe, but less expressive than an unrestricted rules language. |
| ADR-04 | Separate deterministic state/invariant evaluation from heuristic or optional ML inference, then aggregate conservatively. | Reproducible rules and explicit uncertainty, at the cost of more reviews and possible detector false negatives. |
| ADR-05 | Default sample uses small synthetic data, no model download and no paid API. | Offline reproducibility after dependencies are provisioned; semantic coverage is limited and must be disclosed. |
| ADR-06 | Redacted metadata-only reports, immutable versioned policy and result records; local chain checkpoint export. | Less convenient evidence inspection; real evidence lifecycle and independent checkpoint protection require deployment design. |
| ADR-07 | Optional Streamlit dashboard is secondary; API/CLI and metrics are the delivery baseline. | Avoids a separate process/dependency in the one-command critical path. |

## Interfaces and limits

Calls may be submitted as a completed batch or as ordered incremental events; each successful request acknowledges durable acceptance, not completed analysis. Current-state/audit reports are separate from intake errors. Data contracts, state machines, recovery and endpoint definitions are in the linked designs. No direct call termination, emergency dispatch, identity verification or legal compliance certification is provided. A local demo tenant is not production authentication; production deployment needs real authentication, authorization, secrets, encryption and retention controls in [SECURITY_DESIGN.md](SECURITY_DESIGN.md).
