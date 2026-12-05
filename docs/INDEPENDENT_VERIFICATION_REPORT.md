# Phase 5 verification report

This is a separate adversarial review pass by the Codex assistant in the same project history, not an independent human or external audit. It cannot certify safety, security, completeness or production readiness. The official assessment requirements were consulted through the existing requirements baseline; the assessment PDF had already been read in the earlier project phase.

Follow-up: the subsequently reproduced missing-speech-coverage risk has been corrected as P5-H02 in [BUG_REGISTER.md](BUG_REGISTER.md). The Phase 5 observations below remain historical; upstream capture truth still requires an independently trusted source.

Subsequent Phase 6 benchmarking completed a separate 100,000-distinct-audit synthetic run; see [the performance report](PERFORMANCE_BENCHMARK_REPORT.md). The earlier statement below that no 100,000-call benchmark had been run describes the state at the time of the Phase 5 review, not the later result.

On Windows 11, isolated Python 3.12.13, the actual command `.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider --tb=short` returned **328 passed, 1 warning in 15.93s**. This includes the prior 283 tests and 45 new cases; generated Hypothesis examples are not additional pytest test counts. The warning is Starlette's deprecated AnyIO `BlockingPortal` alias. Both a workspace-local temporary root and an isolated workspace `--basetemp` returned Windows access-denied errors; the successful suite required elevated temporary-directory access. Two empty directories created by the failed checks were inspected and removed.

Verified defects: one high-severity API identifier disclosure and two medium-severity diagnostic/measurement defects were reproduced, fixed and regression tested in [BUG_REGISTER.md](BUG_REGISTER.md). No critical defect was confirmed in this review. This is not proof that none exists. The tests exercise scoped authorization, signed evidence, fail-closed review, transactional rollback, race handling, stale leases, restart, API isolation, backpressure and workload reconciliation; detailed evidence and limitations are in [ADVERSARIAL_TEST_REPORT.md](ADVERSARIAL_TEST_REPORT.md) and [INVARIANT_VERIFICATION_REPORT.md](INVARIANT_VERIFICATION_REPORT.md).

Three controlled in-process test mutations were detected by their invariant oracles: treating UNKNOWN as COMPLIANT, accepting an invalid signature and removing the report tenant predicate. The tests restore the monkeypatches; no source file was mutated. This is 3/3 selected demonstrations, not a general mutation score.

The challenge dataset was frozen before evaluation (30 assistant-authored cases, SHA-256 `936b62a0f53b9065b2181397bdeaaf6be04490e14c12db2a1e0e22e721320479`), with no exact normalized text overlap with the existing validation and exploratory test splits. The exact command `.\.venv\Scripts\python.exe -m benchmarks.semantic_challenge` produced:

| Candidate detector | TP / FP / TN / FN | Precision | Recall | F1 | UNKNOWN coverage |
|---|---|---:|---:|---:|---:|
| lexical_v1, threshold 0.5 | 0 / 6 / 9 / 15 | 0.000 | 0.000 | 0.000 | 30/30 |
| tfidf_char3_v1, threshold 0.35 | 11 / 9 / 6 / 4 | 0.550 | 0.733 | 0.629 | 30/30 |

These are candidate-detection metrics on a small synthetic challenge, not adjudicated ground truth or production accuracy. Context ambiguity makes some labels contestable. Separately, the configured audit pipeline, using its lexical detector, returned **30 REVIEW_REQUIRED of 30**; this was measured by running the real pipeline and is not a TF-IDF audit-verdict result. UNKNOWN is not a safe semantic clearance.

Controlled performance benchmarking may proceed only with synthetic data, bounded resources, accounting reconciliation and the known limitations in [SECURITY_REVIEW.md](SECURITY_REVIEW.md). No 100,000-call benchmark was run. Real-data or production release remains blocked by missing encryption, retention, production identity, security controls, independent checkpoints and independent validation.
