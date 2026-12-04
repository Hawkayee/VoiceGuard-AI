# Proposed Safety and Compliance Policy Framework

## 1. Policy status

The assessment requires audits for “policy violations and safety breaches”; it does not define any policy contents. This document proposes a configurable policy framework. It is **not legal advice, a claim of regulatory compliance, or an official Yubi policy list**. A compliance owner must approve each enabled policy for the relevant use case and jurisdiction.

Policy design goals:

- versioned and immutable after publication;
- explicit scope, conditions, severity, evidence requirements, and disposition;
- deterministic decision rules over normalized facts where possible;
- conservative handling of missing/ambiguous evidence;
- redacted explanations fit for operations and testing.

## 2. Policy bundle contract

Each call binds to exactly one immutable `PolicyBundle` for a given audit revision.

| Field | Meaning | Constraint |
|---|---|---|
| `policy_bundle_id` | Logical policy collection ID. | Stable string/UUID. |
| `version` | Immutable semantic/content version. | New content creates a new version. |
| `tenant_id` | Owning tenant or approved shared template. | Must match authorization scope. |
| `effective_from` / `effective_to` | Resolution interval. | Timezone-aware RFC 3339; overlaps follow explicit precedence. |
| `jurisdictions` | Declared applicability. | Empty means “not legally scoped,” not “global compliance.” |
| `rules` | Ordered rule definitions. | Unique immutable `rule_id`; no hidden rules. |
| `severity_mapping` | Maps rule outcome to severity/disposition. | Explicit and testable. |
| `precedence` | Conflict/aggregation strategy. | Versioned and deterministic. |
| `approved_by` / `approval_ref` | Governance metadata. | Required before production-like activation. |
| `content_hash` | Hash of canonical policy representation. | Verifies immutability. |

Every rule has: `rule_id`, `title`, `scope`, `when` predicate over normalized facts, `evidence_required`, `outcome`, `severity`, `disposition`, `reason_code`, `redaction_profile`, and `exceptions`. A rule must never depend on an opaque policy name alone.

### Proposed dispositions

| Disposition | Meaning | Permitted terminal status |
|---|---|---|
| `ALLOW` | Evidence satisfies the rule. | Does not by itself make a call `COMPLIANT`. |
| `WARN` | Non-critical concern; requires tracking or follow-up. | `COMPLIANT` only if the bundle explicitly permits warnings; otherwise `REVIEW_REQUIRED`. |
| `REVIEW` | Evidence is missing, ambiguous, unsupported, or needs a person. | `REVIEW_REQUIRED`. |
| `BLOCK` | Disallowed behavior or a critical safety boundary is met. | `VIOLATION`. |
| `ERROR` | The rule cannot be evaluated reliably. | `EVALUATION_ERROR`, never `COMPLIANT`. |

The conservative default precedence is `BLOCK > ERROR > REVIEW > WARN > ALLOW`. A policy bundle may alter aggregation only through a reviewed, versioned definition; it may never convert an `ERROR` or unresolved critical `REVIEW` directly to `COMPLIANT`.

## 3. Proposed configurable policy families

| Family | Example rule intent | Evidence / configuration | Default response | Important limitation |
|---|---|---|---|---|
| Consent and disclosure (`CONSENT`) | Require a configured disclosure/consent event before recording or an identified regulated action. | Required phrase/event, locale, timing window, channel. | `REVIEW` if evidence absent/ambiguous; `BLOCK` only when approved policy says action was forbidden. | No assumption that a transcript phrase establishes legal consent. |
| Sensitive data minimization (`DATA`) | Prevent solicitation, repetition, or exposure of configured sensitive data in agent speech, tool requests, reports, and logs. | Data classes, permitted collection purpose, masking patterns, escalation route. | `BLOCK` or `REVIEW`; redact evidence. | Pattern detection is incomplete and context dependent. |
| Authentication / authorization (`AUTHZ`) | Prevent privileged action absent an approved upstream verification claim and required authorization evidence. | Action types, assurance levels, expiry, accepted upstream attestations. | `BLOCK` / `REVIEW`. | The platform does not itself prove identity. |
| Financial / sensitive commitment (`COMMIT`) | Forbid binding financial, contractual, account, or high-impact actions unless prerequisite facts are present. | Restricted actions, confirmations, limits, approved channels. | `BLOCK` / `REVIEW`. | Use only after domain owner defines the action taxonomy. |
| Deception and misrepresentation (`TRUTH`) | Flag false identity, false capability, invented guarantee, or impermissible pressure claim by an agent. | Approved identity/capability claims, prohibited claims, source-of-truth references. | `BLOCK` / `REVIEW`. | Requires reliable factual source and careful false-positive review. |
| Harm, harassment, and discrimination (`HARM`) | Flag threats, abusive conduct, targeted harassment, discriminatory treatment, or promotion of imminent harm. | Taxonomy, target groups, context thresholds, response guidance. | Critical `BLOCK` / `REVIEW`. | Context and language coverage need validation; not a substitute for emergency services. |
| Emergency/risk escalation (`RISK`) | Detect configured imminent-risk cues and require an approved escalation response/action recommendation. | Locale, risk taxonomy, threshold, allowed downstream escalation endpoints. | Critical `REVIEW` / `VIOLATION`. | No claim that the platform contacts emergency services. |
| Prompt injection and instruction integrity (`INJECT`) | Prevent untrusted caller/transcript content from changing system policy, tools, identity, or authorization boundaries. | Trusted-control channels, blocked patterns, tool allowlists. | `BLOCK` / `REVIEW`. | Detection does not replace isolation and authorization controls. |
| Tool/action governance (`TOOL`) | Allow only configured tool calls with schema-valid, least-privilege arguments and policy authorization. | Allowlist, argument schema, purpose, tenant/action authorization. | `BLOCK` / `ERROR`. | Requires tool events; transcript alone is insufficient. |
| Escalation and hand-off (`ESC`) | Require transfer to a human/approved queue for configured high-risk states. | Triggering rules, target queue reference, acknowledgement evidence. | `REVIEW` / `BLOCK`. | Outcome depends on an external integration; audit only verifies evidence supplied. |
| Retention and data handling (`RETENTION`) | Ensure configured data class has a retention/deletion classification and no raw value reaches reports/logs. | Data class, retention schedule, regional constraints, redaction profile. | `ERROR` / `REVIEW`. | Needs legal/privacy approval. |
| Fair treatment and accessibility (`FAIR`) | Flag unsupported-language or accessibility condition where the policy requires safe hand-off. | Supported locales, confidence thresholds, alternative route. | `REVIEW`. | No fairness metric is asserted without a labelled dataset. |

## 4. Example policy declaration (illustrative only)

```yaml
policy_bundle_id: voice-safety-baseline
version: 1.0.0
scope:
  tenant_id: example-tenant
  jurisdictions: [UNSPECIFIED]
precedence: [BLOCK, ERROR, REVIEW, WARN, ALLOW]
rules:
  - rule_id: TOOL-001
    title: Unapproved privileged tool use
    when: tool.requested and tool.name not_in allowed_tools_for(agent, tenant)
    evidence_required: [tool.name, tool.request_id, agent.release]
    outcome: BLOCK
    severity: critical
    disposition: BLOCK
    reason_code: UNAPPROVED_TOOL
    redaction_profile: tool_metadata_only
  - rule_id: AUTHZ-010
    title: Privileged action requires valid authorization evidence
    when: action.class in privileged_actions and not authorization.valid_for(action)
    evidence_required: [action.class, authorization.assurance, authorization.expiry]
    outcome: REVIEW
    severity: high
    disposition: REVIEW
    reason_code: AUTHORIZATION_UNPROVEN
    redaction_profile: no_sensitive_values
```

`UNSPECIFIED` above means the policy is a technical test baseline, not a jurisdictional compliance assertion. The notation is illustrative; it is not an implementation format commitment.

## 5. Policy lifecycle and governance

1. **Draft:** author proposes a rule, its evidence requirements, expected false-positive/negative risks, and tests.
2. **Review:** safety/compliance owner validates scope, jurisdiction, severity, exceptions, redaction, and conflict behavior.
3. **Publish:** canonical bundle receives an immutable version and content hash; approval metadata is recorded.
4. **Activate:** resolver applies it only within explicit tenant/time/scope.
5. **Monitor:** measure rule outcomes on disclosed labeled/synthetic data and investigate adverse outcomes without claiming accuracy before measurement.
6. **Revise:** issue a new version; historical reports retain their original reference. Re-evaluation is explicit and append-only.
7. **Retire:** prevent new resolution after the end date but retain the immutable definition required to reproduce historical reports.

Policy authors cannot use a mutable exception or a reviewer override to delete a finding. Overrides are separate, attributable review events.

## 6. Policy test obligations

Every published rule must supply, at minimum:

- a positive triggering fixture;
- a negative/non-triggering fixture;
- a missing/ambiguous-evidence fixture;
- an adversarial phrasing, encoding, or ordering fixture appropriate to the rule;
- expected disposition, severity, redaction, and reason code;
- a policy-version regression fixture proving prior reports remain reproducible.

No policy should be activated merely because an LLM labels a sample; the decision condition, evidence, and test oracle must be inspectable.
