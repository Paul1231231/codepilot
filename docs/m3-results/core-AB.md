# Evaluation: core-single-agent

Generated: 2026-12-05T09:33:31+00:00  |  Runs: 6

| Arm | Runs | Verified | Success | First pass | Avg time | Avg turns | Cost |
|---|---|---|---|---|---|---|---|
| A Claude Code + DeepSeek | 3 | 3 | 100% | 100% | 18.7s | 12.0 | $0.571 |
| B Claude Code + DeepSeek + PStack | 3 | 3 | 100% | 100% | 31.2s | 20.0 | $0.976 |

## Runs

| Arm | Task | Status | Time | Turns |
|---|---|---|---|---|
| A | calc-add | verified | 14.5s | 12 |
| A | slugify | verified | 20.0s | 11 |
| A | email | verified | 21.7s | 13 |
| B | calc-add | verified | 30.0s | 22 |
| B | slugify | verified | 24.5s | 16 |
| B | email | verified | 39.1s | 22 |

First-pass and success are identical until a repair loop exists.
No human intervention was needed to produce these rows.
