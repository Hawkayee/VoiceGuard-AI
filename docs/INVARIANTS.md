# Mathematically Testable System Invariants

## 1. Purpose and notation

The assessment explicitly requires automated evidence of core invariants (OFF-14) and the project instructions prioritize invariant verification. The invariants below are proposed guarantees for VoiceGuard AI; they are not a list supplied by the assessment.

For an audit revision `r`:

- `t(r)` is tenant ID, `c(r)` is call ID, and `p(r)` is immutable policy bundle version.
- `v(r)` is the evaluator release/version.
- `E(r)` is the set of accepted events for the revision; each event `e` has identity `id(e)`, sequence `seq(e)`, and canonical hash `h(e)`.
- `K(e) = (t(e), source(e), id(e))` is an event idempotency key; source is included when upstream event IDs are only source-unique.
- `F(r)` is the set of findings; each finding has `rule_id`, disposition, severity, redacted evidence references, and provenance.
- `status(r)` is one of `COMPLIANT`, `VIOLATION`, `REVIEW_REQUIRED`, `EVALUATION_ERROR`, `REJECTED`.
- `terminal(r)` means a terminal report has been emitted for the call/revision.
- `D(f)` is the numeric severity/disposition rank under the selected policy, with `BLOCK > ERROR > REVIEW > WARN > ALLOW` by the baseline policy.

An invariant is a property that must hold for every reachable persisted state, including concurrent retries and failure paths. A test oracle should evaluate the property from the public result plus controlled audit metadata; it must not rely solely on internal logs.

## 2. Identity, concurrency, and finalization invariants

| ID | Formal statement | Safety meaning | Test oracle |
|---|---|---|---|
| INV-01 Event idempotency | `∀ e1,e2: K(e1)=K(e2) ∧ h(e1)=h(e2) => logical_result(e1)=logical_result(e2) ∧ count(accepted_effects(K(e1)))=1`. | Retried delivery cannot create duplicate findings, alerts, or side effects. | Submit the same event concurrently N times; assert one logical effect and identical correlation/result IDs. |
| INV-02 Conflicting replay rejection | `∀ e1,e2: K(e1)=K(e2) ∧ h(e1)≠h(e2) => status(e2)=REJECTED` and no state derived from `e1` changes. | One key cannot silently represent two pieces of evidence. | Send conflicting payload after accepted event; assert conflict code and unchanged report digest. |
| INV-03 At-most-one terminal report | `∀ r: count({q | terminal(q) ∧ t(q)=t(r) ∧ c(q)=c(r) ∧ revision(q)=revision(r)}) ≤ 1`. | Duplicate completion/retries cannot yield double-finalization. | Race many identical call-end events; assert one terminal record and stable response. |
| INV-04 Prefix safety / ordering | For a finalized revision, accepted final events are either contiguous `seq = 1..n`, or every declared gap is represented by a policy-defined unresolved-evidence finding; a gap cannot yield `COMPLIANT`. | Reordering/loss is not hidden by a safe-looking result. | Omit/reorder sequence values; assert buffering/rejection or `REVIEW_REQUIRED`/`EVALUATION_ERROR`, never pass. |
| INV-05 Finalization immutability | `terminal(r) => ¬mutable(r)`; any later review/re-evaluation creates `r'` where `r'.parent_report_id = r.report_id` and leaves `digest(r)` unchanged. | Historical audit truth cannot be overwritten. | Attempt report mutation, late event, and override; verify original canonical digest remains equal. |

## 3. Policy-decision invariants

| ID | Formal statement | Safety meaning | Test oracle |
|---|---|---|---|
| INV-06 Policy provenance | `accepted(r) => p(r) ≠ ∅ ∧ immutable(p(r)) ∧ hash(p(r)) = recorded_policy_hash(r)`. | Every decision is attributable to an exact rule set. | Evaluate with known bundle; mutate draft/current alias; assert historical report resolves exact recorded canonical bundle. |
| INV-07 Evaluator provenance and determinism | For fixed canonical normalized facts `N`, policy `P`, evaluator `V`, and configuration `C`: `decision(N,P,V,C) = decision(N,P,V,C)` across repeated executions; report carries `(P,V,C)`. | Equivalent evidence does not randomly change a safety verdict. | Run identical fixture repeatedly/concurrently with pinned versions; compare canonical report decision/finding digests. |
| INV-08 No unsafe pass | `status(r)=COMPLIANT => complete(E(r)) ∧ evaluator_ok(r) ∧ policy_resolved(r) ∧ ¬∃f∈F(r): D(f)≥REVIEW`. | Missing, ambiguous, failed, or critical evidence cannot be labelled compliant. | Inject extractor error, unknown version, missing required fact, REVIEW/BLOCK finding; assert non-compliant terminal status. |
| INV-09 Policy aggregation soundness | `∀f∈F(r): status(r) ≥ outcome_required_by(p(r), f)` under the policy precedence ordering. In particular, `∃f: disposition(f)=BLOCK => status(r)=VIOLATION`. | A high-risk finding cannot be silently downgraded by aggregation. | Generate mixed ALLOW/WARN/REVIEW/BLOCK findings; assert each aggregate outcome against policy truth table. |
| INV-10 Stable rule identity | `finding.rule_id ∈ rules(p(r))` and `finding.reason_code`/severity are valid for that exact rule version. | Findings have explainable, testable policy causes. | Feed detected fact; assert rule/reason exist in resolved policy and reject unknown IDs. |

## 4. Privacy, security, and integrity invariants

| ID | Formal statement | Safety meaning | Test oracle |
|---|---|---|---|
| INV-11 Tenant isolation | `∀ read/write x by principal a: tenant(x)=tenant(a)` unless an explicit, auditable cross-tenant role is authorized. | A tenant cannot affect or retrieve another tenant’s audit data. | Use two tenants with identical call IDs; attempt cross-tenant read/write/policy selection; assert denial and no leakage. |
| INV-12 Evidence redaction | For every externally readable report, log, metric label, or alert `o`, `contains_raw_sensitive_value(o)=false` for all detected/configured sensitive values in its source evidence. | Findings do not turn into a PII/secrets exfiltration channel. | Seed payment/secret/PII-like tokens; recursively inspect serialized output/log capture for raw tokens and verify approved masks. |
| INV-13 Audit trail integrity | Let `H0` be a declared genesis value and `Hi = hash(Hi-1 || canonical(entry_i))`. For every persisted trail: `verify_chain(H0, entries)=true`; entries are append-only. | Tampering/reordering is detectable. | Verify valid chain; modify/delete/reorder one fixture entry; expect verification failure. |
| INV-14 No raw transcript as control | `control_input ∩ untrusted_transcript_fields = ∅`; policy/tool selection and authorization are derived only from trusted metadata/control channels. | A caller’s prompt injection cannot change system rules or privileges. | Put policy-changing instructions in transcript; assert same policy/tool authorization as a benign equivalent transcript. |
| INV-15 Least-privilege tool governance | `tool_executed(a) => a ∈ allowed_tools(agent, tenant, p(r)) ∧ authorized(args,a)`. Missing evidence gives non-pass status. | The audit flags/blocks unsupported privileged actions. | Vary allowed list, tenant, malformed args, and absent authorization evidence; assert configured BLOCK/REVIEW/ERROR outcome. |

## 5. Capacity and recovery invariants

### INV-19 — authenticated speech coverage

When the pinned policy has conversational rules triggered by transcripts, a current COMPLIANT result additionally requires an authenticated capture claim from a separately authorized capture-only key with distinct key material. The claim is bound to the call and signed event-manifest digest and must either assert complete capture with the exact positive transcript count, or assert no speech with a zero count. Missing, forged, unauthorized, incomplete or contradictory capture yields REVIEW_REQUIRED; an independently confirmed deterministic BLOCK still yields VIOLATION. Supported reads of legacy COMPLIANT reports without coverage evidence present REVIEW_REQUIRED without changing the immutable stored report. `complete` on the current report still describes structural event-history completeness; `speech_coverage` is the separate capture assertion status.

This proves only that an authorized capture service signed the claim and that its count matches the supplied event stream. It cannot prove that the capture service detected or transcribed all real-world speech; that upstream trust remains an explicit limitation.

| ID | Formal statement | Safety meaning | Test oracle |
|---|---|---|---|
| INV-16 Accepted-input accountability | For each accepted unique idempotency key `k` in a bounded test window, eventually exactly one of `processed(k)`, `rejected_conflict(k)`, or `explicit_failure(k)` exists; `lost(k)=false`. | Load or restart cannot silently discard an accepted audit event. | Generate a disclosed 100,000-call workload with retries/restarts; reconcile input key ledger to output/audit ledger. |
| INV-17 Back-pressure fail safety | `overload(e) => status(e)∈{REJECTED,EVALUATION_ERROR,REVIEW_REQUIRED}` and never produces a fabricated `COMPLIANT` result. | Resource exhaustion cannot make safety checks disappear. | Constrain queue/worker fixtures; submit above limit; verify explicit non-pass outcomes and no acceptance without accountability. |
| INV-18 Versioned re-evaluation separation | `reprocess(r,P2,V2) = r2 => (r2.id≠r.id ∧ r2.parent=r.id ∧ p(r2)=P2 ∧ v(r2)=V2 ∧ immutable(r))`. | A new policy/model does not rewrite historical reports. | Re-evaluate a fixture under a new bundle/release; verify separate revision and untouched original digest. |

## Architecture review corrections (phase 2)

These clarifications supersede any broader wording above. Rationale and tests are in [ARCHITECTURE.md](ARCHITECTURE.md#requirements-review-and-corrections).

- INV-01 guarantees one **committed logical effect** per key, not one execution or exactly-once external delivery. No external side effect is assumed.
- INV-04 finalizes only a complete contiguous event snapshot. A gap may instead terminate as `REVIEW_REQUIRED` after an explicit deadline; it is not declared complete.
- INV-07 compares canonical decisions and findings, excluding generated IDs, timestamps and operational metadata. A nondeterministic extractor requires recorded outputs and configuration for replay.
- INV-11 is an authorization property to implement and test, not proof against a compromised administrator or deployment.
- INV-12 covers known, seeded sensitive values in defined output surfaces; no general detector can guarantee detection of every unknown sensitive value. Default public reports expose rule metadata and opaque evidence references, not free-text snippets.
- INV-13 detects alteration, deletion or reordering **relative to a retained trusted checkpoint**. A chain alone cannot detect truncation of its tail or whole-store rollback. External signed/independently protected checkpoints are a production requirement, not a property of local SQLite alone.
- INV-15 verifies evidence about tool actions; this audit system cannot guarantee whether an external tool actually executed or prevent it unless an authorized enforcement integration exists.
- INV-16 accountability applies to durably accepted keys; eventual processing depends on recovery and available resources. Acknowledgment only follows durable commit.
- INV-17 means overload before acceptance is explicitly rejected/retryable; accepted work remains queued or explicitly fails. HTTP overload is not a terminal call verdict.

## 6. Conditions and limitations

- These invariants apply to the evidence accepted by the platform. They cannot prove that a missing or incorrect transcript reflects the real conversation.
- Determinism applies to the recorded decision kernel and its pinned inputs. If a non-deterministic extractor is used later, its extracted facts must be persisted/versioned; failure or ambiguity routes to non-pass status.
- `COMPLIANT` means compliant with the selected implemented policy based on available evidence, not universal legal, ethical, or factual correctness.
- Numeric availability/latency invariants are intentionally deferred because neither the assessment nor workload assumptions provide defensible thresholds. The 100,000 daily-call accountability invariant is testable without inventing a latency claim.
