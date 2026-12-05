# Evaluation suites

The benchmark is intentionally small and deterministic. It exists to compare agent
configurations on the same task, fixture, and acceptance checks, not to claim a
general software-engineering score.

## Layout

```
evals/
  fixtures/taskrepo/     plain files; copied into a fresh git repo per suite run
  oracles/               hidden acceptance scripts, outside the agent worktree
  suites/core.json       visible tests only
  suites/hard.json       visible tests plus hidden concurrency/validation oracles
  suites/harder.json     four independent owned slices for parallel runs
  incidents/             verified failure ledger with regression commands
  results/               generated; ignored by git
```

## Arms

| Arm | PStack | Checks revealed | Purpose |
|---|---|---|---|
| A | no | no | plain Claude Code + DeepSeek |
| A2 | no | yes | lean execution + explicit verification |
| B | yes | no | PStack without the acceptance contract |
| C | yes | yes | PStack + orchestrator verification |
| AUTO | adaptive | yes | router chooses lean or PStack deterministically |

`revealed` means the check commands appear in the agent prompt. Every arm still has
its checks executed by the orchestrator after the agent stops. A hidden oracle is a
check script outside the worktree; only arms that reveal checks are told its path.

## Run

```bash
uv run codepilot eval run --suite evals/suites/core.json --arms A,A2,B,C,AUTO
uv run codepilot eval run --suite evals/suites/hard.json --arms A,A2,B,C,AUTO
uv run codepilot eval run --suite evals/suites/harder.json --arms A,A2,C,AUTO
uv run codepilot parallel --suite evals/suites/harder.json --workers 4
```

Each output directory contains `results.json` (full run reports), `summary.json`,
`summary.md`, the prepared repo, and every worktree. Parallel outputs additionally
contain `parallel.json`. Worktrees are kept for audit.

Every task in a parallel suite must declare disjoint `owns` paths. The planner
rejects missing or overlapping ownership, and the runner fails any task that edits
outside its owned paths.

The incident ledger is separate from the suites:

```bash
uv run codepilot improve list
uv run codepilot improve verify --all
```

A failed run writes a draft incident next to its evidence. Triage classifies it;
verification runs the recorded regression command.

## Fixture tasks

- `calc-add`: `add()` returns subtraction; four tests.
- `slugify`: spacing and punctuation cases.
- `email`: basic address validation.
- `memo-thread`: `memoize()` must be thread-safe and single-flight under 20 callers.
- `email-strict`: malformed dots, missing TLD, invalid domain, plus tags, subdomains.

The oracles are the only checks that cannot be inferred by running the visible test
suite. They are deliberately outside the worktree so the benchmark measures whether
explicit acceptance criteria change behavior.