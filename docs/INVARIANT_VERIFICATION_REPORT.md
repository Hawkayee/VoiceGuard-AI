# Invariant verification report

| Invariant | Observed verification | Remaining boundary |
|---|---|---|
| INV-01/02/03 idempotency and one committed effect | Existing duplicate and simultaneous replay tests plus new concurrent conflicting submissions and database counts. | Test schedules are not exhaustive; external side effects are not covered. |
| INV-04/08/09 completeness, no unsafe pass, BLOCK precedence | New forged/unauthorized evidence, manifest, fingerprint, ordering, expired authorization, disabled policy, semantic and property tests; existing precedence tests. An UNKNOWN-to-COMPLIANT mutation is caught. Subsequent capture tests enforce INV-19 for transcript coverage. | Capture completeness is an authenticated source claim, not proof of captured real-world speech. |
| INV-05/06 immutable report and policy | Existing triggers/review tests and new policy change while a worker is inside semantic evaluation. | Trusted filesystem/issuer assumptions apply. |
| INV-11 tenant isolation | API cross-tenant tests, worker tenant-claim test, and a deliberate missing-report-filter mutation caught by the oracle. | Local role credentials and exposed metadata are not production identity or side-channel assurance. |
| INV-12 redaction | Seeded numeric ID reproduced a leak; regression now covers job, report, evidence and violation paths using HMAC references. | No universal PII detection; stored envelopes remain plaintext; references change on app restart. |
| INV-13 audit integrity | Existing append-only/hash-chain and checkpoint tests remain passing. | Tail loss or rollback needs an independent protected checkpoint. |
| INV-14 untrusted transcript | New injection/obfuscation review cases and existing policy coverage tests. | No external tool governance or live intervention is provided. |
| INV-16/17 accepted-work accountability | New crash-and-reclaim subprocess, report/replay rollback, expired lease, retry exhaustion, queue saturation and profile reconciliation tests; existing stale-worker and duplicate-process tests. | Eventual completion requires healthy workers, storage and leases; no full 100,000-call reconciliation has run. |

The three controlled mutations are demonstrations against selected test oracles, not exhaustive proofs. The passing count and environment are in [IMPLEMENTATION_STATUS.md](IMPLEMENTATION_STATUS.md).
