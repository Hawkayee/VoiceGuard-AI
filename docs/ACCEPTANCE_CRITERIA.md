# Measurable Acceptance Criteria

## How to read this document

This is an acceptance plan, not a benchmark report. “Pass” describes evidence that must be produced in a later implementation/test/benchmark phase; no criterion below asserts it has been achieved now. IDs trace to `REQUIREMENTS.md` and planned test IDs trace to `TRACEABILITY_MATRIX.md`.

### Evidence conventions

- **Automated** means a repeatable test emits a machine-checkable result.
- **Manual review** means a reviewer verifies a bounded artifact against a checklist.
- **Measured run** means the environment, commands, data-generator version, workload parameters, raw counters, and elapsed time are retained. No result is inferred from design.

## 1. Official assessment and submission criteria

| Acceptance ID | Requirement(s) | Pass criterion and evidence |
|---|---|---|
| AC-OFF-01 | OFF-01, OFF-02 | A supplied multi-event call trace is accepted, audit evaluation occurs for each accepted eligible event, and a terminal report is emitted only after finalization. Evidence: automated stream fixture and report/audit entries. |
| AC-OFF-02 | OFF-03 | Fixtures representing each enabled policy disposition produce a report with policy/version, rule ID, severity, disposition, and redacted evidence reference. Evidence: deterministic policy tests. |
| AC-OFF-03 | OFF-04 | Measure 100,000 unique calls over an actual 24-hour run, or an explicitly labeled accelerated run demonstrating sustained arrival and completion rates of at least 100,000/86,400 calls per second over a documented representative duration, including retries and bursts. Reconcile every accepted ID and show a bounded/draining backlog. Disclose duration and limits; an accelerated run alone does not prove 24-hour reliability. |
| AC-OFF-04 | OFF-05 | Repository documents all material stack/tool choices and the AI assistance audit log identifies AI tools actually used. Evidence: reviewed documentation. |
| AC-OFF-05 | OFF-06 | A technical-defense packet identifies architecture, invariants, trade-offs, failure modes, workload assumptions, and unresolved limits, with links to reproducible evidence. Evidence: reviewed `SUBMISSION.md`/architecture documentation. |
| AC-OFF-06 | OFF-07 | `README.md` contains an architecture/execution-flow description, prerequisites, one exact run command, expected safe sample outputs, and troubleshooting for documented failures. Evidence: manual documentation check plus clean-run test. |
| AC-OFF-07 | OFF-08, OFF-18 | `SUBMISSION.md` has 800 words or fewer and includes each required heading/content item on p.3 of the assessment. Evidence: word-count command and submission checklist. |
| AC-OFF-08 | OFF-09 | A Dockerfile or a dependency lockfile is present; its clean initialization/build is successful in the declared environment. Evidence: clean build log. |
| AC-OFF-09 | OFF-10 | Production modules live under `src/`, possess clear responsibility boundaries, and the decision kernel is independently testable from adapters. Evidence: repository-structure check and component tests. |
| AC-OFF-10 | OFF-11 | Automated test collection contains unit, edge-case, concurrency, adversarial, and invariant groups, and all pass in the pinned environment. Evidence: test manifest and CI/test output. |
| AC-OFF-11 | OFF-12 | On a fresh declared reference environment, the single documented command builds and runs end-to-end sample evaluation in `<= 180` elapsed seconds. Evidence: captured command, environment fingerprint, monotonic elapsed timing, and output exit code 0. |
| AC-OFF-12 | OFF-13 | Every runtime/build dependency has an exact version plus integrity lock mechanism appropriate to the chosen ecosystem; a clean automated initialization succeeds without manual dependency edits. Evidence: dependency audit and clean-build log. |
| AC-OFF-13 | OFF-14 | Every invariant in `INVARIANTS.md` has at least one automated positive and one relevant negative/violation test; all test oracles pass. Evidence: traceability matrix and test output. |
| AC-OFF-14 | OFF-15 | Hidden/unseen fixture runs use policy-derived expectations rather than case-ID lookup/hardcoded output; mutation/adversarial tests demonstrate outcomes change according to supplied evidence and policy version. Evidence: code review plus property/mutation tests. |
| AC-OFF-15 | OFF-16 | Submission records a commit SHA generated at/before the stated deadline, and the submitted branch has no later commits. Evidence: immutable repository history and submitted SHA. |
| AC-OFF-16 | OFF-17 | Submission packet contains full name/roll number, Problem 4 title/identifier, accessible repository URL or granted access, and exact 7-40 character target SHA by the published deadline. Evidence: coordinator submission record. |
| AC-OFF-17 | OFF-19 | AI audit log identifies actual AI tools and includes at least one real flawed output/assumption/bug with reproduction context, diagnosis, corrective change, and verification. Evidence: dated audit-log entry. A fabricated example fails this criterion. |
| AC-OFF-18 | OFF-20 | Every published quantitative result identifies machine/container resources, OS/runtime, dependency release, command, workload/data version, repetitions, aggregation method, and baseline assumptions. Evidence: benchmark report completeness checklist. |
| AC-OFF-19 | OFF-21 | Scalability analysis identifies at least one specific bottleneck at 10x the disclosed workload and a coherent remediation design with its trade-offs. Evidence: architecture/submission review. |

## 2. Proposed functional acceptance criteria

| Acceptance ID | Requirement(s) | Pass criterion and evidence |
|---|---|---|
| AC-PF-01 | P-FR-01 | Valid `CallAuditSubmission` and event fixtures are accepted; every defined malformed, unsupported-version, oversized, and missing-required-field fixture is rejected with a stable error code and no audit side effect. |
| AC-PF-02 | P-FR-02 | Each accepted event and report contains tenant/call/event or report ID, policy version, and evaluator version; test queries prove correlation and tenant scoping. |
| AC-PF-03 | P-FR-03 | A report records canonical policy ID/version/content hash; unknown, expired, ambiguous, and unauthorized policy resolution yields a non-pass status. |
| AC-PF-04 | P-FR-04 | Equivalent source event representations normalize to the same canonical fact set; transcript text cannot populate trusted control fields. |
| AC-PF-05 | P-FR-05 | For every enabled rule fixture, the report contains only valid policy rule/reason IDs, configured disposition/severity, and permitted redacted evidence. |
| AC-PF-06 | P-FR-06 | Status belongs to the five-value vocabulary; incomplete evaluation, evaluator error, required evidence gap, or critical finding never returns `COMPLIANT`. |
| AC-PF-07 | P-FR-07 | Concurrent identical delivery has one logical effect; identical idempotency key with a differing canonical payload is rejected and preserves original state. |
| AC-PF-08 | P-FR-08 | Append-only audit history verifies against an independently retained trusted checkpoint; mutation, interior deletion, reorder, truncation or rollback relative to that checkpoint is detected. Without an external checkpoint, tail deletion and rollback cannot be claimed detectable. |
| AC-PF-09 | P-FR-09 | Authorized tenant-scoped filters return only matching redacted reports; unauthorized and cross-tenant queries return no report data. |
| AC-PF-10 | P-FR-10 | Explicit re-evaluation creates a new report revision with parent reference and new versions; original serialized digest remains unchanged. |
| AC-PF-11 | P-FR-11 | Findings emit only configured action recommendations. A test proves no external enforcement side effect is performed by the audit kernel. |

## 3. Proposed non-functional acceptance criteria

| Acceptance ID | Requirement(s) | Pass criterion and evidence |
|---|---|---|
| AC-PN-01 | P-NFR-01 | The later capacity test describes arrival/burst/retry/payload distributions and satisfies AC-OFF-03. Report rate and timing values as measurements, not guarantees, unless later approved. |
| AC-PN-02 | P-NFR-02 | Repeated evaluation of canonical facts under identical pinned versions produces identical canonical decision/finding digests; extractor failure/low-confidence test cases route to defined non-pass behavior. |
| AC-PN-03 | P-NFR-03 | Cross-tenant read, write, policy resolution, re-evaluation, and query attempts are denied or return no data; same-call IDs in two tenants remain distinct. |
| AC-PN-04 | P-NFR-04 | Recursive inspection of externally readable reports, logs, alerts, and metric labels finds no seeded raw sensitive tokens. Reports default to metadata/opaque references; any masked values or hashes require an approved privacy policy. This test does not prove detection of all possible sensitive data. |
| AC-PN-05 | P-NFR-05 | Invalid schema, unknown/policy/evaluator version, authorization denial, and unresolved critical evidence return a stable explicit non-pass status, never `COMPLIANT`. |
| AC-PN-06 | P-NFR-06 | Structured telemetry supports a correlation-safe investigation of a fixture while redaction tests prove it contains neither raw transcript nor seeded sensitive tokens. |
| AC-PN-07 | P-NFR-07 | The default sample evaluation succeeds with network disabled after dependencies are provisioned and has no required paid credential/API request. |
| AC-PN-08 | P-NFR-08 | Dependency and one-command criteria AC-OFF-08, AC-OFF-11, and AC-OFF-12 pass. |
| AC-PN-09 | P-NFR-09 | Decision-kernel test suite passes using fake adapters; adapter failures are tested separately and cannot change a complete pass to an unsafe pass. |

## 4. Acceptance quality gates

| Gate | Required before proceeding | Not sufficient by itself |
|---|---|---|
| Requirements review | Official/proposed separation, assumptions, contracts, policy scope, invariants, acceptance and traceability reviewed. | Architecture approval. |
| Architecture review | Components demonstrate a credible path to each invariant and scale workload; data/security lifecycle decisions are recorded. | Measured performance claim. |
| Implementation readiness | Every `P-*` requirement has a planned test and no unresolved assumption changes its core meaning. | Passing automated suite. |
| Submission readiness | All official delivery criteria have evidence; benchmark values are genuine and parameterized. | A post-deadline commit or undocumented environment. |
