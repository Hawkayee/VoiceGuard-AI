# Workload profiles

These distributions are synthetic engineering assumptions, not Yubi production statistics. Integer weights are relative selection weights, not exact per-run percentages; the seeded distribution summary records realized counts.

| Profile | Relative weights |
|---|---|
| `normal` | baseline 5, valid identity 2, valid consent 2, authorized financial 1 |
| `violation-heavy` | consent revoked 5, unauthorized disclosure 2, unauthorized financial 2, unauthorized commitment 1 |
| `adversarial` | forged signature, replay, prompt injection, obfuscation, incomplete manifest, missing events and conflicting evidence: 1 each |
| `long-transcript` | long transcript 8, multi-turn 2 |
| `burst` | baseline 4, consent revoked 2, threatening 2, forged signature 1; by default pause 0.5 seconds after every 10 submission attempts |
| `duplicate-replay` | baseline 4, duplicate 4, replay 2 |
| `mixed-daily` | all 25 scenarios have weight 1 |

The CLI allows custom integer weights with `--weights`, fixed-rate pacing with `--rate`, and `--burst-size`/`--burst-pause` to change burst pacing. Pacing applies to submission attempts, including retries. `mixed-daily` is a workload mix name, not a completed 100,000-call test or a claim about daily capacity.
