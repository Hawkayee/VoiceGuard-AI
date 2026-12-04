# Transactional invariants

These are prototype engineering invariants, not externally verified operational guarantees. All claims assume the trusted service path, SQLite's transactional guarantees and a functioning local filesystem.

| Invariant | Enforcement and test evidence in `tests/integration/test_sqlite_store.py` |
|---|---|
| A tenant/call has one accepted canonical JSON input hash. | Composite primary key and content check; `test_conflicting_payload_for_same_call_rejected`, `test_same_call_identity_in_two_tenants_remains_isolated`. |
| At most one report exists per tenant/call/policy fingerprint and one per job. | Unique constraints; `test_concurrent_duplicates_single_report`, `test_duplicate_submissions_across_processes`. |
| A nonce is bound to one tenant/issuer/key and exact attestation, call, event and subject. | Composite primary key and comparison in the final transaction; `test_cross_call_nonce_and_event_reuse_after_reopen`, `test_concurrent_cross_call_replay_only_one_commits`. |
| Event identity and ordered position cannot be rebound to another history. | Event primary/unique constraints and digest comparison; same replay tests. Identical historical events can be used in a new policy evaluation. |
| A complete report, its findings, evidence references, replay reservations, audit entry and job completion commit together. | One transaction; `test_failure_rolls_back_report_and_replay_then_retry`, `test_lease_expiry_during_commit_rolls_back`. Earlier call/job acceptance is a separate transaction. |
| Only the current unexpired owner and fencing token may complete or fail a job. | Conditional updates and time checks; `test_expired_lease_recovery_and_fencing`, `test_expired_worker_cannot_mark_failure_before_reclaim`. |
| A policy version and prior report are immutable; reloaded policy matches its fingerprint. | Keys, append-only triggers and recompilation; `test_immutable_snapshot_and_tenant_isolation`, `test_signed_history_can_be_reevaluated_under_new_pinned_policy`, `test_review_is_append_only_and_original_unchanged`. |
| Incomplete or forged evidence cannot reserve a completed audit. | Strict service preflight; `test_forged_input_does_not_reserve_or_create_job`, `test_incomplete_first_submission_does_not_block_later_complete_call`. |
| Expensive semantic processing does not retain a SQLite writer lock. | Separate claim and final transactions; `test_semantic_inference_does_not_hold_sqlite_write_lock`. |
| The audit trail's stored links are internally consistent. | Hash-linked entries and optional externally retained checkpoint; `test_audit_chain_detects_modified_entry`, `test_audit_checkpoint_detects_tail_deletion`. This does not prevent a privileged rewrite. |

The existing decision engine continues to determine verdict precedence; persistence must not convert incomplete or failed processing to `COMPLIANT`. Tests exercise prototype examples, not every possible schedule or power-loss mode.
