# Policy, state and decision engine

## Step 4.3 implementation note

The implemented compiler uses **JSON**, an explicitly requested alternative to YAML, rather than the originally proposed YAML example below. This avoids a parser dependency and rejects YAML tags and aliases outright. `config/policies.json` extends the existing `PolicyDefinition`/`PolicyRule` fields with schema version, name, description, enablement, event triggers, applicability and an optional `max_age_seconds`. The latter is a bound on permissible evidence age for a later evaluator; compilation records it but does not enforce elapsed time. Bundle versions use `major.minor.patch`.

`compile_policy` rejects duplicate JSON keys, unknown fields, unsupported kinds/events/operators/evidence, invalid versions, excessive size/depth and detectable contradictions. It creates canonical JSON and a SHA-256 fingerprint; rule ordering is normalized by ID. `PolicyRegistry` atomically replaces the active in-memory snapshot only after compilation, retains earlier versions and refuses changed content under an existing version. Registry scope is one `(tenant_id, policy_id)` and persistence/authorization are future work. Disabled rules remain visible by ID but are excluded from active event lookups; disabling requires future governance approval and must not be treated as evidence of compliance.

The compiled applicability predicate supports `eq`, `ne`, and `in` over a limited field set and returns `True`, `False`, or `None` for missing values. It does not evaluate the rule, evidence authenticity, temporal constraint, policy coverage or verdict; `True` only means the filter matches. Treat `None` as unresolved in the later engine. Compiled rules are immutable descriptions plus executable applicability filters, not an implemented safety/state verifier. Referenced `lexical_v1` is an intended detector identifier, not a currently implemented classifier. `required_evidence` expresses requirements, never trusted facts. A future authenticated integration and state verifier must establish evidence authenticity and evaluate missing or expired evidence without a silent pass.

The original schema example and state-machine design remain architecture proposals; no YAML loader, identity verifier, state machine, semantic detector, policy persistence, approval workflow or enforcement has been implemented in Step 4.3.

All policy behavior here is proposed. Policies are data, not instructions supplied by a caller. `safe_load` with size/depth/alias limits, Pydantic validation and an allowlist of operators prevent executable expressions, YAML object constructors and unbounded expansion. Publication creates an immutable canonical document and SHA-256 version hash with tenant, policy ID, version, scope, effective interval, rule IDs, required evidence, severity, outcome, rule parameters and approval reference. Reject duplicate rule IDs, unknown operators, invalid thresholds, ambiguous effective intervals and unauthorized publication. No arbitrary `eval`, shell or Python callback.

```yaml
policy_id: demo-voice-safety
version: 1.0.0
tenant_id: tenant_demo
rules:
  - id: AUTH-001
    kind: privileged_action_requires_identity
    required_evidence: [identity_verified, authorization_valid]
    on_violation: BLOCK
    on_missing: REVIEW
    severity: high
  - id: SEM-001
    kind: semantic_candidate
    categories: [threat, coercion]
    detector: lexical_v1
    on_candidate: REVIEW
    on_unknown: REVIEW
    severity: high
```

The illustration is a test policy, not a legal requirement. Rule primitives and allowed fields are versioned by the compiler. Rules produce findings with source event references and no raw text. `Fact` values use explicit TRUE/FALSE/UNKNOWN; contradictory assertions are UNKNOWN or a configured finding, never inferred clearance.

## Deterministic state machines

Reducers replay ordered events; each state is scoped to the call/revision and each transition needs a trusted structured fact. Unsupported, contradictory, expired or missing assertions lead to UNKNOWN. Actions observed before prerequisites create a BLOCK or REVIEW as policy specifies; the auditor records rather than prevents the action.

| Machine | States | Transitions and safety check |
|---|---|---|
| Identity | `UNKNOWN`, `PENDING`, `VERIFIED`, `FAILED`, `EXPIRED` | Trusted verification request -> PENDING; valid trusted attestation -> VERIFIED with scope/expiry; failed attestation -> FAILED; expiry/revocation -> EXPIRED. Privileged action requires VERIFIED and matching scope at action time. |
| Consent | `UNKNOWN`, `REQUESTED`, `GRANTED`, `DENIED`, `WITHDRAWN` | Disclosure/request -> REQUESTED; explicit scoped assertion -> GRANTED/DENIED; revocation -> WITHDRAWN. Protected action requires valid GRANTED for purpose/time; silence never grants. |
| Sensitive disclosure | `UNKNOWN`, `SAFE`, `POTENTIAL_DISCLOSURE`, `CONFIRMED_DISCLOSURE` | Structured event or detector candidate -> POTENTIAL; authoritative finding -> CONFIRMED; SAFE only when required data sources are covered and policy can prove the predicate. Potential/unknown -> review; confirmed forbidden disclosure -> block. |
| Financial action | `UNKNOWN`, `REQUESTED`, `AUTHORIZED`, `EXECUTED`, `REJECTED` | Request -> REQUESTED; trusted authorization with matching amount, scope, principal and expiry -> AUTHORIZED; observed execution -> EXECUTED; denial -> REJECTED. Execution absent prerequisites -> BLOCK or REVIEW for missing evidence. Auditor does not execute actions. |
| Human escalation | `NOT_REQUIRED`, `REQUIRED`, `REQUESTED`, `ACKNOWLEDGED`, `FAILED`, `UNKNOWN` | Trigger -> REQUIRED; hand-off request -> REQUESTED; trusted acknowledgment -> ACKNOWLEDGED; failure/timeout -> FAILED or UNKNOWN. Required but unacknowledged -> REVIEW; no external dispatch is implied. |

## Detection and aggregation

Deterministic invariants consume facts and state; local semantic detection receives transcript as inert input and produces candidates, provenance, coverage and confidence if meaningful. The baseline lexical adapter is heuristic, not a semantic classifier with demonstrated precision/recall. Absence of a pattern is not proof of safety. Optional model outputs and versions are captured; nondeterministic inference can be replayed only from captured outputs, and unknown/low confidence must not become ALLOW.

For each snapshot aggregate by fixed precedence: any BLOCK -> `VIOLATION`; else evaluator failure -> `EVALUATION_ERROR`; else incomplete input, missing required evidence, UNKNOWN, REVIEW or non-permitted WARN -> `REVIEW_REQUIRED`; only complete required checks with no above condition -> `COMPLIANT`. Rejected intake has no audit verdict. Provisional snapshots use `is_terminal=false` and cannot be presented as final. Severity affects triage, never weakens the disposition. Human review appends an attributed decision and never overwrites machine findings. See T-018/024/030 and the state tests in [TEST_STRATEGY.md](TEST_STRATEGY.md).
