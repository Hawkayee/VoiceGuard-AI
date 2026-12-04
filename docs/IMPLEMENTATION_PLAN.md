# Implementation plan and repository design

This is a proposed sequence, not authorization to implement before requirements and architecture review. `AGENTS.md` requires phased work and explicit review; no phase below is claimed complete. Assessment deadline is stated as Sunday 5 PM IST without a calendar date in the PDF; confirm the actual event date with the coordinator rather than inferring it.

## Target repository structure

The user specified the following layout as the final target. It is a design baseline; files and directories are created in the appropriate later phases.

```text
yubi-challenge/
  AGENTS.md
  README.md
  SUBMISSION.md
  Dockerfile
  pyproject.toml
  docs/                           # requirements and architecture
  config/
    policies.yaml                 # versioned demo policy
  src/
    api/                          # routes, validation and wiring
    models/                       # immutable models and contracts
    ingestion/                    # validation, normalization, snapshots
    policies/                     # safe compiler and resolver
    invariants/                   # state reducers and checks
    semantic/                     # detector interface, lexical adapter
    decisions/                    # conservative aggregation
    workers/                      # durable queue and worker
    storage/                      # SQLite, audit history and repositories
    reporting/                    # reviews, metrics and safe output
  tests/
    unit/ integration/ invariants/ adversarial/
  datasets/                       # synthetic fixtures only by default
  benchmarks/                     # workload generator and measured reports
  dashboard/                      # optional dashboard
```

Authentication, authorization and redaction are shared concerns implemented behind interfaces within these modules; concurrency, API, security, property and end-to-end tests fit within the four specified test directories. The dashboard is optional and separate from the default critical path. No heavyweight model is installed or downloaded by default. Exact dependencies and transitive dependencies must still be pinned and verified; the precise lock mechanism is a later implementation decision.

## Phases and gates

| Order | Deliverables / dependencies | Acceptance gate |
|---|---|---|
| 0. Review | Resolve or explicitly defer open requirements and approve architecture, policy scope, demo security boundaries. | Reviewer confirms gates in ACCEPTANCE_CRITERIA; no implementation before this point. |
| 1. Foundation | Pinned environment, project skeleton, safe configuration, synthetic fixtures, local SQLite migrations, basic CLI; depends on 0. | Clean install, migration rollback, fixture validation and dependency audit pass; lock/image provenance recorded. |
| 2. Deterministic core | Contracts, normalization, policy compiler, five state reducers, invariant checks and aggregation; depends on 1. | Unit/property tests cover rule and state truth tables, unknown/missing evidence never passes, reproducibility verified. |
| 3. Durable pipeline | Event idempotency, job leases, snapshot processing, fenced results, append-only audit and recovery; depends on 2. | Real SQLite concurrency/crash/uniqueness tests pass; accepted work reconciles; checkpoint limitations documented. |
| 4. Interfaces and review | API, tenant authorization, policy publication, result/violation retrieval, review, health/metrics; depends on 3. | API/security integration and cross-tenant tests pass; review cannot overwrite results. |
| 5. Local semantic adapter | Implement bounded lexical candidate detector and explicit UNKNOWN coverage; optional pinned model remains separate. Depends on 2–4. | Adversarial fixtures, timeout/unknown tests pass; report limited detection coverage, no unsupported accuracy claims. |
| 6. Workload and dashboard | Seeded generator, benchmark runner, optional dashboard; depends on 3–5. | Reproducible input ledger and privacy-safe metrics; dashboard failure does not affect evaluation. |
| 7. Testing and benchmarking | Complete suite and measured sample/daily/burst/10x profiles under declared conditions; depends on 1–6. | AC-OFF-03/10–14 and relevant tests pass; publish measured results and limits only. |
| 8. Submission documentation | README, <=800-word submission, architecture decisions, real benchmark report and genuine AI assistance audit log; depends on evidence from prior phases. | Clean one-command run <=180 seconds in disclosed environment; submission checklist, review and exact SHA ready before cutoff. |

If deadline pressure requires prioritization, finish core deterministic checks, durable audit pipeline and reproducible sample before optional model and dashboard; do not drop honest uncertainty handling or tests for critical invariants. The sample command is proposed as `docker compose up --build --abort-on-container-exit` or an equivalent single command once a concrete container design exists. It must build and run the sample end-to-end; time the actual command including required builds on a declared clean environment. Provisioned/cached artifact conditions must be explicit, and heavyweight model downloads are excluded from the default. No current runtime claim is made.
