# CodePilot

CLI-first orchestration for autonomous engineering runs on **Claude Code + DeepSeek + PStack**.

The goal is not more generated code. It is verified work: every run gets an isolated
git worktree, a PStack playbook, deterministic acceptance checks, and an evidence report
that separates what the agent claims from what the orchestrator observed.

## Status

| Milestone | State |
|---|---|
| 0. Validate Claude Code, DeepSeek, PStack | done; findings in `docs/milestone-0-validation.md` |
| 1. Engineering environment | done: worktrees, guarded runs, checks, evidence, re-verification |
| 2. Runtime verification | done: Docker isolation, container checks, Playwright flows, screenshots, feature maps |
| 3. Single-agent optimization | done: A/B/C/A2/AUTO benchmarked; adaptive router; success saturated |
| 4. Parallel execution | done: four disjoint worktrees, ownership enforcement, 2.02x wall-clock speedup |
| 5. Self-improvement loop | done: incident ledger, deterministic triage, 10/10 regressions verified |
| 6. Autonomous PR workflows | implemented and locally verified: gated prepare/push/open, no merge path |

## Requirements

- Claude Code 2.1.x with a model gateway configured (`ANTHROPIC_BASE_URL`, token, model)
- PStack plugin: `claude plugin marketplace add cursor/plugins` then
  `claude plugin install pstack@cursor-plugins`
- Python 3.12+, `uv`, `git`
- Docker and Playwright are checked by `doctor` but not required for milestone 1

## Commands

```bash
uv sync
uv run codepilot doctor --live
uv run codepilot docker build
uv run codepilot run --repo /path/to/repo \
  --task "fix the off-by-one in add()" \
  --check "unit=uv run pytest tests/test_add.py -q"
uv run codepilot run --repo /path/to/repo --docker \
  --task "fix the off-by-one in add()" \
  --check "unit=uv run pytest tests/test_add.py -q"
uv run codepilot runs
uv run codepilot show <run-id>
uv run codepilot verify <run-id>
uv run codepilot browser verify --spec spec.json --cwd app \
  --start "python3 -m http.server 8777 --bind 127.0.0.1"
uv run codepilot browser verify --feature-map codepilot.features.json \
  --feature counter-increments-by-two --cwd app --start "..."
uv run codepilot run --repo app --task "change the counter" \
  --browser-spec spec.json --browser-start "python3 -m http.server 8777"
uv run codepilot run --repo app --task "fix add" --check "unit=pytest -q" \
  --strategy auto
uv run codepilot eval run --suite evals/suites/core.json --arms A,A2,B,C,AUTO
uv run codepilot parallel --suite evals/suites/harder.json --workers 4 --integrate
uv run codepilot improve list
uv run codepilot improve verify --all --repo .
uv run codepilot pr prepare <run-id> --repo <target>
uv run codepilot pr push <run-id> --repo <target> --remote origin
uv run codepilot pr open <run-id> --repo <target> --base main
```

`run` exits `0` only when the agent succeeded **and** every supplied gate passed.
No acceptance checks and no browser gate means exit `2` and status `unverified`.
Failures keep the worktree for inspection and write a draft incident next to the
evidence. `--dry-run` prints the exact prompt and argv without side effects.
`--docker` runs both the agent and the acceptance checks inside the container.
`--strategy auto` uses lean execution for small, explicitly checkable tasks and full
PStack for judgment-heavy or unchecked work; verification always runs. `parallel`
requires every task to declare disjoint `owns` paths. `improve verify` marks an
incident verified only when its regression command passes.

`pr prepare` refuses non-verified runs and re-runs verification before committing.
`pr push` is explicit; `pr open` prints the draft-PR command unless `--yes` is
passed. There is no merge command.

## Design invariants

- The orchestrator, not the model, decides whether a run passed. Statuses:
  `verified`, `failed`, `unverified`, `agent_error`, `timeout`, `config_error`.
- Every run starts from a committed base in a dedicated worktree.
- A pre-tool-use hook runs on every Bash and file write inside the agent session.
  It blocks the dangerous shell patterns listed in `src/codepilot/guard.py` and all
  writes outside the worktree.
- PStack owns engineering judgment. CodePilot adds only the missing harness:
  worktree lifecycle, headless invocation, checks, and evidence.
- No web dashboard, database, or cloud service. State is files under
  `.codepilot/runs/<run-id>/`.

## What this is not yet

- Docker isolation is verified end to end, including acceptance checks inside the
  container. Browser verification runs on the host, not inside the image.
- No video capture or network trace; screenshots and console/page errors are captured.
- Parallel workers require explicit disjoint ownership; browser gates are not yet
  parallelized, and nothing is merged automatically.
- The benchmark still saturates; see `docs/milestone-3-optimization.md` and
  `docs/milestone-4-parallel.md`.
- Incident triage suggests a direction but does not invent a root cause or apply a
  fix. See `docs/milestone-5-self-improvement.md`.
- Real GitHub draft-PR creation is untested; local bare-remote push is verified.
  There is no merge path. See `docs/milestone-6-pr-workflow.md`.
- Nothing is pushed or merged automatically.

Evidence from the first runs is in `docs/milestone-1-verification.md`,
`docs/milestone-2-verification.md`, `docs/milestone-3-optimization.md`,
`docs/milestone-4-parallel.md`, `docs/milestone-5-self-improvement.md`, and
`docs/milestone-6-pr-workflow.md`.

See `docs/architecture.md` for the run lifecycle and the milestone plan.