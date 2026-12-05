# Milestone 3: single-agent optimization

Date: 2026-12-05. Goal: improve time-to-verified-completion and cost without
lowering success. The benchmark is deliberately small; see `evals/README.md` for its
limits.

## Method

Five configurations ran against the same fixture and acceptance checks:

- A: plain Claude Code + DeepSeek, checks hidden.
- A2: direct DeepSeek, checks revealed.
- B: PStack, checks hidden.
- C: PStack, checks revealed.
- AUTO: deterministic router, checks revealed.

Every arm still has its checks executed by the orchestrator. “Checks revealed” only
changes what the agent is told. `core` uses visible tests. `hard` adds hidden
oracles for single-flight memoization and malformed-email rejection.

Raw summary snapshots: `docs/m3-results/`.

## Results

### Core suite (3 tasks)

| Arm | Verified | Success | Avg time | Avg turns | Cost |
|---|---|---|---|---|---|
| A | 3/3 | 100% | 18.7s | 12.0 | $0.571 |
| A2 | 3/3 | 100% | **11.0s** | **7.7** | **$0.359** |
| B | 3/3 | 100% | 31.2s | 20.0 | $0.976 |
| C | 3/3 | 100% | 32.5s | 14.3 | $1.165 |
| AUTO | 3/3 | 100% | 10.9s | 9.3 | $0.379 |

### Hard suite (2 tasks)

| Arm | Verified | Success | Avg time | Avg turns | Cost |
|---|---|---|---|---|---|
| A | 2/2 | 100% | 41.8s | 12.5 | $0.604 |
| A2 | 2/2 | 100% | **22.7s** | 12.5 | **$0.418** |
| B | 2/2 | 100% | 116.3s | 24.5 | $1.378 |
| C | 2/2 | 100% | 79.5s | 21.5 | $1.271 |
| AUTO | 2/2 | 100% | 37.4s | 18.0 | $0.648 |

AUTO chose PStack for `memo-thread` (the task names a thread/concurrency concern)
and lean for `email-strict`; both verified.

## Findings

1. Success saturated at 100% for every arm. DeepSeek solved all five tasks in every
   configuration, including both hidden oracles. This benchmark cannot show a
   reliability advantage for PStack.
2. PStack cost 1.7–2.8× the wall time and roughly 2× the tokens on these tasks. On
   the hard suite, PStack alone took 116s versus 42s for plain DeepSeek.
3. Explicit checks plus lean execution was the fastest verified configuration:
   A2 beat C by 3× on core and 3.5× on hard, at 30–67% lower cost, with the same
   success.
4. Revealing checks helped the lean arm focus: A2 used fewer turns than A on core
   (7.7 vs 12.0) and finished faster.
5. Hidden oracles did not separate the arms. A/B still produced correct
   single-flight and strict email validation from the prompt alone. The checks
   therefore serve as a safety net here, not as a capability unlock.

## Optimization implemented

`codepilot run` now defaults to `--strategy auto`:

- **lean** when at least one acceptance check exists, the task is at most 240
  characters, no more than two checks are supplied, and the text contains no
  judgment-heavy terms (refactor, design, investigate, race, thread, security,
  performance, migration, and similar).
- **pstack** otherwise, including every task with no acceptance check.
- Verification always runs after the agent, regardless of strategy.
- `--strategy lean|pstack` overrides the router; `--no-pstack` maps to lean.

The router is deterministic, tested, and visible in the run report as `strategy` and
`use_pstack`.

## Lean Docker verification

Run `20261205T100729Z-...-b90f9a` used `--strategy lean --docker` on the original
`calc.py` bug:

- status `verified`
- strategy `lean`, `use_pstack: false`
- isolation `docker`, `check_environment: docker`
- 8 turns, 0 permission denials
- plugin list empty; 48 slash commands (no PStack)
- DeepSeek only

This confirms the router is not host-only and the Docker path works without a
mounted PStack tree.

## Limitations

- Five small Python tasks, one repetition. No statistical claim.
- No large-repo navigation, ambiguous product requirements, or multi-file features.
- No repair loop, so “first pass” and “success” are identical.
- Cost is the gateway-reported number, marked `costBasis: unknown`; treat it as
  relative, not billing-grade.
- The benchmark cannot measure regression rate because tasks start from one base and
  are not merged.

## Next

Add harder tasks (ambiguous feature work, large-repo navigation, multi-file
migration) before drawing conclusions about PStack. Then add a bounded repair loop
and measure first-pass versus repaired completion.