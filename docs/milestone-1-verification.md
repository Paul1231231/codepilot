# Milestone 1 verification

Date: 2026-12-05. Target: a throwaway git repository containing `calc.py` with
`add(a, b) = a - b` and a failing `unittest` that expects `5`.

The acceptance check for every run was `python3 -m unittest -q`. The orchestrator,
not the agent, ran that check after the agent stopped.

## Harness checks

```
uv run pytest -q        -> 38 passed
uv run ruff check ...   -> All checks passed
uv run codepilot doctor -> 10 pass, 2 warn, 0 fail
```

The three warnings are real and documented: Playwright is not installed, the PStack
plugin wrapper hardcodes a rejected Claude slug, and the live model probe was not
requested.

## Runs

| Run | Mode | Status | Evidence |
|---|---|---|---|
| `...4269c0` | host | verified | DeepSeek, 16 turns, 24.3s, diff `- return a - b` / `+ return a + b` |
| `...befbe9` | host | verified | 18 turns; 2 workers; 1 failed on the global `auto` subagent model |
| `...585ee5` | host | verified | 19 turns; 0 denials; no subagents |
| `...ad42f2` | docker | verified | 20 turns, 50.1s, 0 denials; PStack loaded from `/pstack`; `codepilot-worker` spawned without a model |
| `...f607b5` | docker | verified | 1 worker spawned/completed on DeepSeek; acceptance check ran in the container (`check_environment: docker`) |

Every run's report is under `<repo>/.codepilot/runs/<run-id>/` with the raw
stream-json transcript, the final result event, the diff, check output, and
`report.md`.

## What the runs actually proved

- PStack's `/poteto-mode` playbook ran, read its playbook files, and produced a
  one-line fix. The transcripts contain the PStack skill and principle references.
- The agent ran on `deepseek-v4.1-flash-1017`; no Claude model was used.
- The worktree isolation worked. The parent checkout stayed at the base commit and
  the diff appeared only in the run worktree.
- The guard blocked a read-only `ls` of the plugin tree in the first run. That was
  a guard defect, not an agent defect; the guard now allows the PStack root
  read-only and the second run recorded zero denials.
- The no-model worker failed when the global `CLAUDE_CODE_SUBAGENT_MODEL=auto`
  reached the API. Pinning the subagent model in the per-run settings fixed it;
  a targeted spawn returned `WORKER_OK` with only DeepSeek in `modelUsage`.
- The Docker run loaded PStack with `--plugin-dir /pstack` (plugin `pstack`
  `0.15.51`, 108 slash commands), ran the same prompt, and spawned a
  `codepilot-worker` with no model override. The final Docker run records
  `check_environment: docker`: the acceptance check executed in a separate
  container, not on the host.

## Failures found and fixed by the harness

1. Guard blocked read-only access to the PStack plugin tree. Added an explicit,
   read-only allowlist for the PStack root and rules directory.
2. `.codepilot/` state made the parent checkout look dirty. The dirty check now
   excludes it.
3. `CLAUDE_CODE_SUBAGENT_MODEL=auto` caused `Model not exist`. Per-run settings
   now pin the session model.
4. Docker credentials would have appeared in argv and reports if passed as
   `-e NAME=value`. They now pass by name only.
5. `worktrees list` ignored a custom `--worktrees-root`. Fixed.
6. Read/Glob/Grep were not covered by the guard. They now share the worktree
   boundary, with read-only exceptions for the PStack and rules trees. A host run
   after the change still verified with zero denials.

## Known gaps

- The host guard is a regex backstop, not a sandbox. Docker is the real boundary.
- No browser or runtime verification; no feature map.
- No evaluation suite, parallel workers, or self-improvement loop.
- No commit or PR automation.

These are the inputs to the next milestones, not claims of completion.