# CodePilot project instructions

This repository is the orchestration harness, not a target application. Its job is to
make Claude Code + DeepSeek + PStack runs isolated, checkable, and auditable.

## Commands

- `uv sync`
- `uv run pytest -q`
- `uv run ruff check src tests`
- `uv run codepilot doctor --live`
- `uv run codepilot docker build`
- `uv run codepilot run --repo <repo> --task "<brief>" --check "<command>" [--docker]`
- `uv run codepilot run ... --strategy auto|lean|pstack`
- `uv run codepilot run ... --browser-spec <spec> --browser-start "<command>"`
- `uv run codepilot browser verify --spec <spec> --cwd <app> --start "<command>"`
- `uv run codepilot eval run --suite evals/suites/core.json --arms A,A2,B,C,AUTO`
- `uv run codepilot parallel --suite evals/suites/harder.json --workers 4`
- `uv run codepilot improve list`
- `uv run codepilot improve triage --report <report.json>`
- `uv run codepilot improve verify --all`
- `uv run codepilot pr prepare <run-id> --repo <repo>`
- `uv run codepilot pr push <run-id> --repo <repo>`
- `uv run codepilot pr open <run-id> --repo <repo> --base main`
- `uv run codepilot verify <run-id> --repo <repo>`

## Invariants

- Deterministic code owns worktree creation, check execution, status, and reports.
  The model never sets the run status.
- `verified` requires a successful agent result and at least one passing acceptance
  check. Never weaken this to make a run look green.
- Every agent session runs in its own git worktree and goes through
  `src/codepilot/guard.py`.
- Do not add a web UI, database, or cloud dependency. CLI-first.
- Do not duplicate PStack skills. Add a local skill only after a demonstrated gap.
- Keep changes small and independently verifiable.

## PStack compatibility on this gateway

The gateway maps Claude Code model aliases to Qwen/DeepSeek models:

- `ANTHROPIC_MODEL` is DeepSeek (the session default).
- `opus` -> `qwen3.8-max`
- `sonnet` -> `qwen3.8-flash`
- `haiku` -> `qwen3.6-flash`

PStack's `pstack:poteto-agent` hardcodes `claude-opus-5-5-xhigh-fast`, which this
gateway rejects with `Model not exist`. When a PStack skill says to spawn
`poteto-agent`, spawn the project agent `codepilot-worker` instead, with no model
override. Every CodePilot run sets `CLAUDE_CODE_SUBAGENT_MODEL` to the session model
because the global value `auto` is also rejected by this gateway. If a panel needs
model diversity, pass explicit `model: "sonnet"` or `model: "opus"` with an effort
value.

## Evidence rules

- A green build, a diff, or an agent summary is a claim, not proof.
- Runtime behavior needs the real command output, a browser artifact, or a screenshot.
- Report failures with their actual output. Do not summarize away a flaky or failing check.