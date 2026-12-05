# Bug register

## P5-H02 — unverified speech capture could produce COMPLIANT

- Severity: **High** for audit safety; corrected for current evaluations and supported report reads.
- Reproduction: before the correction, a signed `call_started`/`call_ended` history with a valid event manifest and no transcript returned COMPLIANT. The new `test_legacy_start_end_history_requires_review` reproduced this before the fix.
- Root cause: complete source-event history was conflated with complete speech capture; transcript-triggered policies were marked NOT_APPLICABLE when no transcript event was supplied.
- Fix: when conversational rules exist, the audit requires an independently authorized capture HMAC over the call/end identity, subject/scope, event-manifest digest, capture status and transcript count. The capture key is restricted to the `speech_capture` grant and cannot share key material with an event issuer. Missing, forged, unauthorized, contradictory or incomplete capture requires REVIEW; an independently confirmed BLOCK remains VIOLATION. An authenticated `no_speech` assertion with zero transcript events distinguishes a legitimate no-speech call. The local synthetic fixture uses a separate public test key; the real capture authority must be configured and trusted out of band.
- Historical compatibility: immutable old COMPLIANT reports without verified speech coverage are presented as REVIEW_REQUIRED by supported report reads, API listing filters and metrics, without rewriting the original record. Raw SQL reads of old stored verdicts still expose the historical value and must not be treated as a current safety decision.
- Regression: `tests/integration/test_speech_coverage.py` covers missing/partial capture, unsigned flags, key reuse, forgery, unauthorized grants, wrong counts, transplant, changed histories, no-speech, BLOCK precedence, worker/API behavior and legacy reports.

## P5-H01 — caller-controlled identifiers exposed as raw metadata

- Severity: **High** for the API privacy boundary; fixed. The interface was restricted to authorized users, but an identifier can itself contain sensitive material.
- Reproduction: submit a valid synthetic signed call with a card-like numeric call-ID prefix; poll `/v1/jobs/{id}`. Before the fix the returned `call_id` contained the prefix verbatim. Related report, coverage, finding and evidence references could also echo caller-controlled identifiers.
- Root cause: the API treated syntactically valid caller-controlled identifiers as inherently opaque and copied them to responses.
- Fix: API-visible call and event identifiers are now keyed HMAC references, scoped by tenant and call as appropriate; database records remain unchanged. A fresh random key is generated per application instance. These references are stable across the tested endpoints for that instance but change after a restart and are not durable external identifiers. This does not redact raw stored input, trusted policy text or every possible sensitive value in all surfaces.
- Regression: `test_sensitive_identifier_is_not_exposed_by_job_or_report` failed before the fix and passes after it; `test_identifier_redaction_consistent_across_violation_and_evidence` checks endpoint consistency. Full result: 328 passed.

## P5-M01 — failed workload runs discard partial diagnostics

- Severity: **Medium**; fixed.
- Reproduction: a generator yields one valid call then raises. Before the fix, `WorkloadRunner` raised without exposing a partial summary and the CLI wrote no failure report.
- Root cause: summary and digest existed only within a successful `run`; CLI output was produced only after success.
- Fix: retain the partial summary and pending/unaccounted counts on failure; CLI emits a sanitized failure type and marks the fingerprint incomplete, writes the summary when `--output-dir` is supplied, and exits nonzero. It does not persist exception text or promise recovery from process termination or failed disk writes.
- Regression: `test_failed_workload_exposes_partial_diagnostics` originally failed with `AttributeError`; it and `test_failed_cli_saves_partial_summary` pass in the full run.

## P5-M02 — semantic benchmark review rate hardcoded

- Severity: **Medium**; fixed.
- Reproduction: `benchmarks.semantic_evaluate.metrics([])` returned a review rate of `1.0` despite having no observations.
- Root cause: the prior helper returned a literal instead of deriving the rate from recorded detector outcomes.
- Fix: record each detector result's candidate/UNKNOWN routing and calculate the proportion; an empty input returns `None`. The legacy 21-case dataset still measured 1.0 for both existing detectors. This is a detector-routing metric, not a measured end-to-end audit verdict.
- Regression: `test_semantic_benchmark_review_rate_is_measured_not_constant` failed before the fix and passes after it; full result 328 passed.

## Deferred and design limitations

The local API does not encrypt stored envelopes or provide TLS, production identity, rate limits, access audit, independent checkpoints or key lifecycle management. P5-H02 now requires a separate authenticated capture assertion for a no-transcript COMPLIANT result, but an authorized capture issuer can still attest falsely or omit speech; no audio is independently checked. Human review is necessary for semantic UNKNOWN, and the challenge set is not human-adjudicated. API-visible identifier references are per-process and change on restart; stable secure cross-process references require a separate managed-key design. API lifespan shutdown waits for workers without a timeout; a stuck trusted detector can delay shutdown indefinitely. These are not production-ready guarantees.
