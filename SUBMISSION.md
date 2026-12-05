# Problem 4: AI Voice Agent Safety & Invariant Verification

Candidate Name: **Ranjith K**

Institution & Roll Identifier: **Vellore Institute of Technology Vellore | 23BCT0208**

GitHub Repository Link: **Intended: https://github.com/Hawkayee/VoiceGuard-AI (not yet confirmed created)**

Target Commit Hash: **Not yet frozen; to be supplied separately after approval**

## 1. Problem Definition

Audit voice-agent calls against safety policies at a target scale of 100,000 daily calls, surfacing violations without mistaking incomplete evidence for safety. This is a synthetic prototype, not a production compliance certification.

## 2. Solution Approach with usecase

An evaluator starts the local application, signs in, submits synthetic calls, inspects findings and records reviews. For example, consent revocation followed by disclosure yields a deterministic violation; uncertain speech is routed to review. SQLite and a small local detector reduce operational cost but trade distributed availability and semantic coverage for simplicity.

## 3. User Interface Design wherever applicable

The responsive dashboard provides audit, violation and review views, policy details, health, synthetic workload controls and separately labeled historical performance. Roles control submission and review access. Raw transcripts are not shown.

## 4. System Architecture & Technical Approach

FastAPI accepts signed histories into bounded workers. Canonical HMAC attestations and a separately authorized speech-capture claim establish provenance relative to trusted fixture issuers. Immutable policy snapshots select deterministic state transitions; a lexical detector supplies review candidates. SQLite WAL stores durable jobs, reports and replay identities. The verdict lattice gives confirmed BLOCK precedence, then REVIEW for uncertainty, and COMPLIANT only when applicable coverage passes. Required daily mean is 100,000/86,400 = 1.157 audits/s; eight-hour mean is 3.472/s.

## 5. Invariants, Concurrency & Edge Conditions

Missing or incomplete speech coverage cannot produce an unsafe pass. Transactional replay uniqueness and idempotency bind one report to a job; lease tokens fence stale workers. Tests exercise forged evidence, duplicates, replay, missing histories, concurrency, recovery and BLOCK precedence. Capture signatures cannot prove that the upstream issuer captured reality. Semantic non-matches remain uncertain.

## 6. Empirical Benchmarks & Performance Metrics

Windows 11, Intel i5-13500H, Python 3.12.13, SQLite 3.53.1: 100,000 distinct synthetic accepted calls produced 100,000 committed audits in 5,903.594 seconds, 16.939 audits/s, p95 131 ms and p99 171 ms, with zero outcome mismatches. The workload timer excludes setup and final reconciliation. Two-worker 1,000-submission trials averaged 21.31 completed audits/s. These are accelerated synthetic observations, not sustained production or independent accuracy validation.

## 7. Trade-Off Analysis & Scalability Limits

SQLite serializes writers, stores plaintext envelopes and needs retention, backup and operational controls. Conflict checks can be quadratic; real inference and human review may dominate. At 10×, assess writer contention and partition jobs into a transactional database while preserving fencing, snapshot binding and replay uniqueness; this is a proposal, not a demonstrated million-call result. Trusted capture, security and reviewer capacity remain prerequisites.

## 8. AI Assistance Audit Log

OpenAI Codex assisted requirements, design, code and testing; model-specific identities for earlier sessions were not recorded. An earlier AI implementation allowed signed start/end-only histories to pass conversational policies without capture evidence. Regression testing exposed the gap; separately authorized signed capture and fail-closed review now prevent that unsafe pass, retaining confirmed BLOCK precedence. See [AI assistance log](docs/AI_ASSISTANCE_LOG.md) for other corrections; no independent human verification is claimed.
