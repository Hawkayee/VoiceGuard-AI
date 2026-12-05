# Requirements Traceability Matrix

Previous candidate `669e07fe6506f619c7506a6813934095955c9f40` passed the clean-checkout synthetic assessment; see [deployment verification](DEPLOYMENT_VERIFICATION.md). The private repository is confirmed and publishing authorized; evaluator access and the final coordinator submission remain outstanding. The subsequent final documentation commit needs its own clean-checkout assessment.

Phase 9 reviews every official OFF identifier in the [final assessment checklist](ASSESSMENT_CHECKLIST.md), with explicit gaps for candidate identity, evaluator access, final SHA, exact-commit testing and live defense. Existing synthetic performance and container timing evidence remains bounded to the measured working-tree runs; no new 100,000-call benchmark or exact-commit verification is claimed.

Phase 8 adds evidence for T-006/T-007/T-008: the Linux image installs hash-locked Python and `npm ci` dependencies, builds the frontend and executes a persistent synthetic sample through `docker compose run --build --rm assessment`. The first cold-image run completed in 67.745 s, and final cached run in 8.006 s; see [deployment verification](DEPLOYMENT_VERIFICATION.md) for exact boundaries and differences. `tests/integration/test_container_server.py` covers same-origin serving and API authorization; `frontend/tests/container-browser.mjs` exercised actual Chrome login against the built container. The eight-section submission is within the word limit, but T-005/T-010 remain incomplete until candidate details, an accessible repository and an approved frozen commit are supplied. Existing rows below retain their original planning state rather than asserting blanket completion.

Phase 7 adds a local React/TypeScript dashboard backed by the existing tenant-scoped API, plus an opt-in synthetic lab and allowlisted benchmark summary endpoint. `tests/integration/test_dashboard_api.py` covers role checks, default-off and bounded lab behavior, concurrent backpressure, tenant isolation and real compliant/violation/review reports. `frontend/tests/dashboard.test.tsx` covers the API client, authentication, filtering, review submission, error handling, workload interaction and benchmark loading; `frontend/tests/browser-smoke.mjs` exercises the actual local backend and browser. Live metrics and saved benchmark data are separate. This coverage does not establish production security, complete historical identifier search or independently verified upstream speech capture.

Phase 6 adds measured 1,000-submission worker comparisons, a 10,000-submission persistent mixed workload, a four-client authenticated loopback API sample and an authenticated 1,000-event conflict-history experiment; see [performance report](PERFORMANCE_BENCHMARK_REPORT.md), machine-readable results and `tests/integration/test_controlled_benchmark.py`. A 100,000-submission mixed run completed 79,848 accepted audits but was interrupted by host sleep, so it does not demonstrate uninterrupted full-scale capacity. A separate synthetic run completed and reconciled 100,000 distinct accepted audits in 5,903.594 seconds. This provides accelerated synthetic scale evidence, not sustained 24-hour or production capacity. The 10,000 mixed workload completed 8,068 audits, not 10,000 audits.

Additional bounded normal, adversarial, long-transcript, capacity-one burst, duplicate/replay and injected failure/lease-recovery measurements are recorded in the same report. The burst recorded 362 backpressure retries without losing an accepted job; the injected fault test deliberately exhausted two attempts on one job while an independent healthy job completed. These checks do not establish open-loop peak capacity, independent review accuracy or real-world source completeness.

The targeted pre-benchmark correction adds INV-19 and `tests/integration/test_speech_coverage.py` for independently authorized capture, missing/incomplete coverage, spoofed claims, key separation, no-speech, BLOCK precedence, persistence and legacy-read behavior. These tests protect the proposed no-unsafe-pass invariant; upstream capture truth, independent semantic validation and OFF-04 scale evidence remain open.

Phase 5 adds [invariant verification](INVARIANT_VERIFICATION_REPORT.md), [security review](SECURITY_REVIEW.md) and `tests/integration/test_phase5_verification.py` for signed-evidence negatives, selected mutation checks, tenant isolation, crash/retry/rollback and accepted-work reconciliation. A 30-case frozen [semantic challenge](INDEPENDENT_VERIFICATION_REPORT.md) found candidate-detection limitations; it is assistant-authored and does not close independent semantic validation or OFF-04 scale evidence. API identifier output now uses per-instance opaque references; persistent data remains unencrypted.

Step 4.10 adds a lazy synthetic workload generator, separately authored scenario expectations, fixed synthetic evidence time and bounded direct/worker/API runners. `tests/integration/test_workloads.py` exercises reproducibility, signed evidence, negative cases, expected deterministic outcomes, bounded execution, backpressure, API authentication, rate/burst pacing and completion accounting. Short 100- and 1,000-submission runs are functional demonstrations; OFF-04 capacity validation, independent semantic labels and full stress benchmarking remain open.

Step 4.9 adds local API coverage for signed intake, tenant/role checks, redacted report and evidence access, bounded pagination, review history and local metrics. `tests/integration/test_api.py` exercises real SQLite and audit engines, including invalid input, duplicates, backpressure, failed work, restart recovery, BLOCK precedence and UNKNOWN/REVIEW. Security controls remain prototype-only; production authentication, encryption, retention, rate limiting, independent semantic validation and capacity evidence remain open.

Step 4.8 implements a bounded local worker pool and durable recoverable input. `tests/integration/test_worker_pool.py` covers independent work, concurrent duplicates, replay conflicts, retries, capacity, lock contention, shutdown, restart and snapshot pinning; existing `tests/integration/test_sqlite_store.py` covers fenced finalization, rollback and transactional replay. `tests/unit/test_database.py` covers schema migration. These are prototype checks and do not establish workload capacity, production privacy or authorization.

Steps 4.4.1 and 4.4.2 add [deterministic policy coverage](DETERMINISTIC_POLICY_COVERAGE.md), including strict authentication, completeness, conflict and forgery test names and remaining integration limits. The original `T-*` rows below remain planning identifiers rather than claims that every acceptance criterion is complete.

Step 4.5 adds [semantic policy coverage](SEMANTIC_POLICY_COVERAGE.md), [design](SEMANTIC_ENGINE_DESIGN.md), [model card](MODEL_CARD.md), and [observed synthetic evaluation](SEMANTIC_EVALUATION.md). Independent human adjudication and a pristine blind held-out evaluation remain unverified; original planned semantic test IDs are not evidence of production accuracy.

Step 4.6 adds [audit pipeline design](AUDIT_PIPELINE_DESIGN.md), [limitations](AUDIT_PIPELINE_LIMITATIONS.md), and `tests/integration/test_audit_service.py` for signed intake, coverage, failure isolation, replay, redaction and snapshot selection. Subsequent steps added local persistence and worker recovery; semantic-quality and capacity test obligations remain open.

## 1. Status and test-ID convention

All test IDs below are **planned**. This requirements phase creates no application or test implementation and reports no pass results. `T-*` will become named automated tests or reproducible evidence checks in the implementation/testing phases. A manual/documentation check is intentional where an assessment requirement is about submission content rather than runtime behavior.

| Test ID | Planned test/evidence | Level | Principal oracle |
|---|---|---|---|
| T-001 | Continuous event audit lifecycle | Integration | Eligible accepted events receive an auditable evaluation entry; call end produces terminal result. |
| T-002 | Configured policy finding evaluation | Unit/integration | Expected rule ID, disposition, severity, redacted evidence, and aggregate status. |
| T-003 | 100,000-call actual or explicitly limited accelerated capacity run | Load/integration | Measured sustained intake and completion rates, duration and bounded backlog; input ledger reconciles to explicit outcomes; INV-01/03/16 hold. |
| T-004 | Repository-structure/document checklist | Manual/CI | Required paths and documented command exist. |
| T-005 | Submission word-count/template checklist | Manual/CI | `SUBMISSION.md` <=800 words and all required sections. |
| T-006 | Clean dependency/container initialization | Reproducibility | Fresh declared environment builds successfully using locked dependencies. |
| T-007 | One-command end-to-end sample run | E2E | Exit 0, expected safe result schema, elapsed time <=180 s. |
| T-008 | Dependency-pin audit | CI/static | No unpinned runtime/build dependencies; integrity lock present. |
| T-009 | Hidden-fixture/generalization and mutation suite | Property/adversarial | Outputs follow supplied facts/policy, not case identifiers or lookup values. |
| T-010 | Commit/deadline submission audit | Manual/repository | Submitted SHA and history satisfy process condition. |
| T-011 | AI assistance audit-log review | Manual | Real tools and genuine flawed-AI incident with diagnosis/fix evidence. |
| T-012 | Benchmark provenance checklist | Manual/CI | Environment, method, datasets and assumptions accompany all numbers. |
| T-013 | 10x bottleneck/remediation review | Architecture review | Concrete bottleneck and mitigation documented. |
| T-014 | Schema validation fuzz/negative suite | Unit/property | Invalid input rejected without side effect. |
| T-015 | Provenance/correlation contract suite | Integration | Tenant/call/event/policy/evaluator IDs present and correctly related. |
| T-016 | Policy resolution matrix | Unit/integration | Correct immutable bundle or safe non-pass for absent/ambiguous/expired bundle. |
| T-017 | Fact normalization/control-channel isolation | Unit/security | Equivalent facts normalize identically; untrusted content cannot set controls. |
| T-018 | Status algebra/fail-safe suite | Unit/property | Five status values and no-unsafe-pass truth table. |
| T-019 | Concurrent idempotency/conflict replay | Concurrency | INV-01/02 hold under parallel retries. |
| T-020 | Append-only hash-chain/revision suite | Unit/integration | INV-05/13/18 hold; tampering, truncation and rollback detected relative to a trusted external checkpoint; limitation without one documented. |
| T-021 | Tenant authorization/query isolation suite | Security/integration | INV-11 holds across reads/writes/policy selection. |
| T-022 | Report/re-evaluation retrieval suite | Integration | Filters/scoping/redaction and immutable parent-child revisions. |
| T-023 | Recommendation/no-enforcement boundary test | Unit/integration | Only allowed recommendations; no direct external action from kernel. |
| T-024 | Determinism/version-pinning suite | Unit/property | INV-06/07/10 hold across repeats and aliases. |
| T-025 | Sensitive-data redaction leak scan | Security | INV-12 holds across reports/logs/alerts/metrics. |
| T-026 | Error/overload safe-failure suite | Resilience | INV-08/17 holds for failure, missing evidence, resource pressure. |
| T-027 | Telemetry privacy/correlation suite | Integration/security | Correlation works without raw transcript or sensitive tokens. |
| T-028 | Offline/no-paid-default evaluation | E2E | Network-disabled default run needs no paid credential/API. |
| T-029 | Adapter-isolation component suite | Architecture/unit | Kernel passes with fakes; adapter errors cannot create unsafe pass. |
| T-030 | Policy rule family test pack | Unit/policy | Positive, negative, ambiguous, adversarial, and version fixtures per activated rule. |

## 2. Official assessment requirements to evidence

| Requirement ID | Acceptance criterion | Planned test/evidence | Coverage state |
|---|---|---|---|
| OFF-01 | AC-OFF-01 | T-001 | Planned |
| OFF-02 | AC-OFF-01 | T-001 | Planned |
| OFF-03 | AC-OFF-02 | T-002, T-030 | Planned |
| OFF-04 | AC-OFF-03 | T-003 | Planned |
| OFF-05 | AC-OFF-04 | T-004, T-011 | Planned |
| OFF-06 | AC-OFF-05 | T-004, T-013 | Planned |
| OFF-07 | AC-OFF-06 | T-004, T-007 | Planned |
| OFF-08 | AC-OFF-07 | T-005 | Planned |
| OFF-09 | AC-OFF-08 | T-006, T-008 | Planned |
| OFF-10 | AC-OFF-09 | T-004, T-029 | Planned |
| OFF-11 | AC-OFF-10 | T-004 plus all T-014 through T-030 | Planned |
| OFF-12 | AC-OFF-11 | T-007 | Planned |
| OFF-13 | AC-OFF-12 | T-006, T-008 | Planned |
| OFF-14 | AC-OFF-13 | T-019, T-020, T-021, T-024, T-025, T-026, T-003 | Planned |
| OFF-15 | AC-OFF-14 | T-009, T-030 | Planned |
| OFF-16 | AC-OFF-15 | T-010 | Planned |
| OFF-17 | AC-OFF-16 | T-010 | Planned |
| OFF-18 | AC-OFF-07 | T-005 | Planned |
| OFF-19 | AC-OFF-17 | T-011 | Planned |
| OFF-20 | AC-OFF-18 | T-012 | Planned |
| OFF-21 | AC-OFF-19 | T-013 | Planned |

## 3. Project-instruction traceability

| Requirement ID | Acceptance criterion / control | Planned evidence | Coverage state |
|---|---|---|---|
| AGENT-01 | Source ledger in `REQUIREMENTS.md`; assumptions register | Requirements-review checklist | Satisfied for this phase; review pending |
| AGENT-02 | AC gate: requirements review before architecture/implementation | Git/document review | Active phase gate |
| AGENT-03 | AC-OFF-09, AC-OFF-13; all invariant suites | T-019, T-020, T-024, T-026, T-029 | Planned |
| AGENT-04 | AC-OFF-10 through AC-OFF-13 | T-006 through T-009; T-014 through T-030 | Planned |
| AGENT-05 | AC-OFF-03, AC-OFF-14, AC-PN-07; benchmark-provenance policy | T-003, T-009, T-012, T-028 | Planned |
| AGENT-06 | AC-OFF-17; security and documentation checks | T-011, T-013, T-025, T-027 | Planned |
| AGENT-07 | AC-OFF-06 through AC-OFF-19 | T-004 through T-013 | Planned |

## 4. Proposed functional requirements to tests

| Requirement ID | Acceptance criterion | Planned test/evidence | Key invariant(s) |
|---|---|---|---|
| P-FR-01 | AC-PF-01 | T-014 | INV-16 |
| P-FR-02 | AC-PF-02 | T-015, T-021 | INV-11 |
| P-FR-03 | AC-PF-03 | T-016, T-024 | INV-06, INV-08 |
| P-FR-04 | AC-PF-04 | T-017 | INV-07, INV-14 |
| P-FR-05 | AC-PF-05 | T-002, T-030 | INV-09, INV-10 |
| P-FR-06 | AC-PF-06 | T-018, T-026 | INV-08, INV-09 |
| P-FR-07 | AC-PF-07 | T-019 | INV-01, INV-02, INV-03 |
| P-FR-08 | AC-PF-08 | T-020 | INV-05, INV-13 |
| P-FR-09 | AC-PF-09 | T-021, T-022, T-025 | INV-11, INV-12 |
| P-FR-10 | AC-PF-10 | T-020, T-022, T-024 | INV-05, INV-06, INV-18 |
| P-FR-11 | AC-PF-11 | T-023 | INV-15 |

## 5. Proposed non-functional requirements to tests

| Requirement ID | Acceptance criterion | Planned test/evidence | Key invariant(s) |
|---|---|---|---|
| P-NFR-01 | AC-PN-01 | T-003 | INV-16, INV-17 |
| P-NFR-02 | AC-PN-02 | T-024, T-026 | INV-06, INV-07, INV-08 |
| P-NFR-03 | AC-PN-03 | T-021 | INV-11 |
| P-NFR-04 | AC-PN-04 | T-025 | INV-12 |
| P-NFR-05 | AC-PN-05 | T-014, T-016, T-018, T-026 | INV-08, INV-17 |
| P-NFR-06 | AC-PN-06 | T-027 | INV-12 |
| P-NFR-07 | AC-PN-07 | T-028 | N/A - environmental constraint |
| P-NFR-08 | AC-PN-08 | T-006, T-007, T-008 | N/A - delivery/reproducibility constraint |
| P-NFR-09 | AC-PN-09 | T-029 | INV-08 |

## 6. Invariant-to-test completeness map

| Invariant | Planned primary tests |
|---|---|
| INV-01 | T-019, T-003 |
| INV-02 | T-019 |
| INV-03 | T-019, T-003 |
| INV-04 | T-001, T-018, T-026 |
| INV-05 | T-020, T-022 |
| INV-06 | T-016, T-024 |
| INV-07 | T-017, T-024 |
| INV-08 | T-018, T-026 |
| INV-09 | T-002, T-018, T-030 |
| INV-10 | T-002, T-024, T-030 |
| INV-11 | T-021 |
| INV-12 | T-025, T-027 |
| INV-13 | T-020 |
| INV-14 | T-017 |
| INV-15 | T-002, T-023, T-030 |
| INV-16 | T-003 |
| INV-17 | T-026 |
| INV-18 | T-020, T-022 |

Every row has a planned test/evidence path. The next phase must turn “Planned” into implemented tests before any claim of verification is made.

## Step 4.7 implemented storage verification

The earlier matrix remains a requirements-level plan; the following actual tests cover the corresponding storage design decisions and do not imply that every planned acceptance test is complete. All references are in `tests/integration/test_sqlite_store.py` unless otherwise specified.

| Design obligation | Implemented verification |
|---|---|
| Versioned initialization, foreign keys and WAL | `test_initialize_migrations_and_foreign_keys` |
| Durable report, duplicate and policy snapshot | `test_persist_reopen_duplicate_and_snapshot`; `examples/persistent_demo.py` |
| Tenant isolation and conflicting payloads | `test_same_call_identity_in_two_tenants_remains_isolated`, `test_conflicting_payload_for_same_call_rejected` |
| Durable replay and event identity | `test_cross_call_nonce_and_event_reuse_after_reopen`, `test_concurrent_cross_call_replay_only_one_commits` |
| Concurrent idempotency | `test_concurrent_duplicates_single_report`, `test_duplicate_submissions_across_processes` |
| Atomic rollback and retry | `test_failure_rolls_back_report_and_replay_then_retry`, `test_lease_expiry_during_commit_rolls_back` |
| Lease recovery and fencing | `test_expired_lease_recovery_and_fencing`, `test_expired_worker_cannot_mark_failure_before_reclaim` |
| Signed policy re-evaluation and history | `test_signed_history_can_be_reevaluated_under_new_pinned_policy`, `test_immutable_snapshot_and_tenant_isolation` |
| Incomplete and forged submissions | `test_incomplete_first_submission_does_not_block_later_complete_call`, `test_forged_input_does_not_reserve_or_create_job` |
| Audit trail and review immutability | `test_review_is_append_only_and_original_unchanged`, `test_audit_checkpoint_detects_tail_deletion`, `test_audit_chain_detects_modified_entry` |
| Bounded lock handling and inference outside writer transaction | `test_locked_database_reports_failure`, `test_semantic_inference_does_not_hold_sqlite_write_lock` |
| Avoid raw transcript in tested report | `test_report_storage_excludes_raw_transcript`; this does not establish comprehensive redaction. |
