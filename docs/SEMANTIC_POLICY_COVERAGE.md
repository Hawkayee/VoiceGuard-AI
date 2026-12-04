# Semantic policy and candidate coverage

All rows use REVIEW for candidates and UNKNOWN/REVIEW for no candidate. ERROR requires review and cannot override a deterministic BLOCK. This is prototype coverage, not a claim that every violation is detected.

| Policy / capability | Candidate category | Speaker scope | Status and limitations |
|---|---|---|---|
| SEM-ABUSE | `abuse`, plus supported configurable `threat`/`coercion` | Agent | Lexical phrases and TF-IDF references run; catalogue currently selects `abuse` only. |
| SEM-MISLEAD | `misleading` | Agent | Candidate phrasing only; no factual source validates claims. |
| SEM-INJECT | `prompt_injection` | Caller or agent | Treats text as data; cannot replace isolation or authorization. |
| Financial commitment capability | `financial_commitment` | Agent | Detector callable/configurable; FINANCE-002 remains an evidence/state policy and is not automatically driven by this text. |
| Privacy capability | `sensitive_disclosure` | Agent | Detector callable/configurable; PRIVACY-001 remains an evidence/state policy. No complete PII detector is claimed. |
| Human-escalation capability | `human_escalation` | Caller or agent | Detector callable/configurable; does not dispatch or prove handoff. ESC-001 remains a structured-event policy. |

Tests in `tests/unit/test_semantic.py` cover lexical/TF-IDF candidates, original offsets, speaker attribution, context markings, Unicode, thresholds, missing detector, deterministic precedence and authenticated integration. The small evaluation set in `datasets/semantic_test.json` covers six categories; separate threat/coercion metrics are not available.
