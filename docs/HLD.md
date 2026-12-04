# High-level design

Proposed challenge implementation: a modular monolith with separate API, worker and CLI entry points sharing domain services and a SQLite repository. A worker can run in the same container; API calls and worker operations remain transactionally coordinated through the database.

```mermaid
flowchart LR
  Client[Agent integration / CLI] --> API[FastAPI ingestion and queries]
  API --> Auth[Identity and tenant boundary]
  Auth --> Validate[Validate and normalize]
  Validate --> DB[(SQLite WAL: events, jobs, results)]
  DB --> Worker[Bounded worker]
  Worker --> Policy[Versioned YAML policy compiler]
  Worker --> State[Deterministic state and invariant evaluator]
  Worker --> Semantic[Local semantic candidate detector]
  State --> Agg[Conservative decision aggregation]
  Semantic --> Agg
  Policy --> State
  Policy --> Agg
  Agg --> DB
  DB --> Review[Human review API]
  DB --> Metrics[Metrics and optional dashboard]
  Generator[Synthetic workload generator] --> API
  Bench[Benchmark runner] --> Generator
  Bench --> Metrics
```

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant D as SQLite
  participant W as Worker
  participant K as Policy and detectors
  C->>A: POST call / events with idempotency key
  A->>A: Authenticate, validate, bound size
  A->>D: Transaction: dedupe, persist events and job
  D-->>A: Commit
  A-->>C: 202 accepted + status URL
  W->>D: Atomically lease eligible job
  W->>D: Load ordered immutable event snapshot
  W->>K: Evaluate policy, state and semantic candidates
  K-->>W: Findings, coverage, uncertainty
  W->>D: Transaction: fenced result, findings, job completion
  C->>A: GET audit result
  A->>D: Tenant-scoped query
  A-->>C: Redacted result or pending status
```

```mermaid
flowchart TD
  Raw[Untrusted transcript / action evidence] --> V[Schema and authorization]
  V --> Canon[Canonical events plus provenance]
  Canon --> Persist[Durable acceptance and job]
  Persist --> Facts[Ordered facts and state transitions]
  Facts --> Det[Deterministic findings]
  Canon --> Sem[Local semantic candidates / unknown]
  Det --> Combine[Precedence + completeness]
  Sem --> Combine
  Combine --> Result[Immutable result and metadata-only evidence]
  Result --> Operator[Reviewer and metrics]
```

Event-driven evaluations produce provisional results for in-progress calls; a terminal report requires `call_ended`, a contiguous snapshot and completion of all required checks or an explicit review/error disposition. Delayed/missing events are held until a configured timeout, then a non-pass result can be emitted. Live interruption and call control are not part of this audit platform. Per-call ordering and crash semantics are specified in [CONCURRENCY_DESIGN.md](CONCURRENCY_DESIGN.md).
