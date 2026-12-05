# Milestone 0 validation

Date: 2026-12-05. Environment: macOS Darwin 27.0.0, Claude Code 2.1.308, DeepSeek
gateway through an Anthropic-compatible endpoint, PStack 0.15.51.

## Results

| Check | Result | Evidence |
|---|---|---|
| Claude Code CLI | pass | `claude --version` -> 2.1.308 |
| DeepSeek model | pass | headless reply `DEEPSEEK_OK` in 894 ms; model `deepseek-v4.1-flash-1017`; 983,616-token context |
| PStack install | pass | `pstack@cursor-plugins` 0.15.51; 60 skills, 2 agents; ~3,332 always-on tokens |
| PStack skill load | pass | `/pstack:poteto-help` listed the 22 playbooks and selected Bug fix for a bug report |
| PStack subagent | conditional | fails with its default model; passes with an explicit model override |
| Headless permissions | pass with flags | plugin reads and tools need `--add-dir` and `--allowedTools` |
| Docker | pass | client 29.8.1, daemon 29.8.2 |
| Toolchain | pass | uv 0.12.17, git 2.55.0, node 26.10.0, pnpm 12.9.1 |

## Incompatibilities found

### 1. `poteto-agent` hardcodes a Claude slug

Spawning `pstack:poteto-agent` without an override produced:

```
API Error: 400 InvalidParameter: Model not exist.
model sent to the API: claude-opus-5-5-xhigh-fast
```

PStack's Claude Code adapter says to pass `model` and `effort` on every spawn. That
works, but the model aliases on this gateway resolve to Qwen, not DeepSeek:

- `sonnet` + `high` -> `SUBAGENT_SONNET_OK`, billed under `qwen3.8-flash`
- `opus` -> `qwen3.8-max`
- `haiku` -> `qwen3.6-flash`

Adaptation: the project agent `codepilot-worker` has no `model` field, and the run
sets `CLAUDE_CODE_SUBAGENT_MODEL` to the session model. The global setting is
`auto`, which this gateway rejects as `Model not exist`; pinning it per run makes
workers run on DeepSeek while still reading the PStack skills. Panel roles can pass
`sonnet` or `opus` explicitly when model diversity is worth more than DeepSeek
consistency.

### 2. `CLAUDE_CODE_SUBAGENT_MODEL=auto` is rejected

The global settings set subagent model selection to `auto`. The gateway accepts no
model named `auto`, so any subagent spawned without an explicit model fails with
`Model not exist`. CodePilot now writes `CLAUDE_CODE_SUBAGENT_MODEL=<session model>`
into each run's settings.

Verified twice: an end-to-end run with a no-model worker failed before the fix, and a
targeted spawn after the fix returned `WORKER_OK` with `completed: 1, failed: 0` and
`modelUsage` containing only `deepseek-v4.1-flash-1017`.

### 3. Headless sessions deny reads and tools by default

Without flags, a PStack session could not read its own plugin files or run `ls`.
`--add-dir <pstack>/...` and `--allowedTools ...` fixed it. CodePilot now builds both
into every invocation.

### 4. Auto-mode classifier flakiness

The harness's Bash safety classifier uses `qwen3.8-flash`. That endpoint intermittently
timed out, blocking otherwise-safe commands. The workaround during validation was
retrying; this is an environment issue, not a CodePilot defect. It also means nested
agent runs need explicit user approval because the classifier treats them as unsafe
unless the user has approved that execution mode.

## Gate decision

Milestone 0 passes with two required adaptations:

1. Never spawn PStack's default agent without a valid model override; use
   `codepilot-worker` for DeepSeek delegation.
2. Headless runs must carry explicit add-dirs, allowed tools, and a guard.

Milestone 1 proceeds. Runtime verification and Docker isolation remain unproven and
are not claimed.