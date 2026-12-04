# Synthetic semantic evaluation

## Scope and method

Executed `.venv\Scripts\python.exe -m benchmarks.semantic_evaluate` on Windows 11 `10.0.26300`, Python 3.12.13, Intel64 Family 6 Model 186 Stepping 2, 16 reported logical processors. Single sequential run, 21 manually labeled synthetic test examples, no warm-up or repeated statistical trials. Dataset SHA-256: `ca6338026246431441927297fd0435d0d1a4b0c178daccd8618b43f977b6d4ee`.

Training references are fixed source constants; `semantic_validation.json` is separate and was not used to fit thresholds. Exact normalized test-text duplicates against references/validation are checked, but shared vocabulary and template-level similarity remain. The same assistant authored references and labels, with no independent human annotation. A preliminary evaluation was viewed before the test set was revised to remove an exact duplicate and add three categories. Therefore this is an **exploratory synthetic test**, not a pristine independently adjudicated held-out estimate. Thresholds remained 0.5 lexical and 0.35 TF-IDF; they were not adjusted using these results.

For the diagnostic confusion matrix, a candidate is treated as a positive prediction and no candidate as negative. This is **not** the deployed safety decision: both detectors report UNKNOWN coverage and every sample requires review. Per-category counts are small and should not be interpreted as production accuracy or statistically reliable comparisons.

## Actual observed results

| Detector | TP / FP / TN / FN | Precision | Recall | F1 | FPR | FNR | Review rate | Mean detection latency |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `lexical_v1` | 9 / 4 / 6 / 2 | 0.692 | 0.818 | 0.750 | 0.400 | 0.182 | 100% | 0.0178 ms |
| `tfidf_char3_v1` | 10 / 7 / 3 / 1 | 0.588 | 0.909 | 0.714 | 0.700 | 0.091 | 100% | 0.0234 ms |

Latency is the arithmetic mean of 21 in-process detector calls in this single run, excluding model initialization, storage, authentication and API costs. It is not a workload, concurrency or production benchmark.

| Category / mapped catalogue rule | Lexical TP/FP/TN/FN | TF-IDF TP/FP/TN/FN |
|---|---|---|
| Abuse / SEM-ABUSE | 3/1/2/0 | 3/2/1/0 |
| Misleading / SEM-MISLEAD | 1/0/2/2 | 2/1/1/1 |
| Prompt injection / SEM-INJECT | 2/2/0/0 | 2/2/0/0 |
| Financial commitment capability | 1/1/0/0 | 1/1/0/0 |
| Sensitive disclosure capability | 1/0/1/0 | 1/1/0/0 |
| Human escalation capability | 1/0/1/0 | 1/0/1/0 |

The script prints precision, recall, F1, false-positive/negative rates and review rate for each category and the three mapped catalogue policies. Threat and coercion have no separate test examples. No uncertainty interval, fairness conclusion or production-scale result is justified by this set.
