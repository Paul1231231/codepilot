# Evaluation: hard-single-agent

Generated: 2026-12-05T09:45:36+00:00  |  Runs: 4

| Arm | Runs | Verified | Success | First pass | Avg time | Avg turns | Cost |
|---|---|---|---|---|---|---|---|
| A Claude Code + DeepSeek | 2 | 2 | 100% | 100% | 41.8s | 12.5 | $0.604 |
| B Claude Code + DeepSeek + PStack | 2 | 2 | 100% | 100% | 116.3s | 24.5 | $1.378 |

## Runs

| Arm | Task | Status | Time | Turns |
|---|---|---|---|---|
| A | memo-thread | verified | 56.9s | 13 |
| A | email-strict | verified | 26.6s | 12 |
| B | memo-thread | verified | 177.6s | 30 |
| B | email-strict | verified | 54.9s | 19 |

First-pass and success are identical until a repair loop exists.
No human intervention was needed to produce these rows.
