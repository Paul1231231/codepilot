# Architecture

## Shape

```
CLI (argparse)
  doctor ── environment evidence
  run ───── worktree ── host agent ── PStack playbook
                 │       or Docker container (same prompt/skills)
                 │            │
                 │            ├── PreToolUse guard (Bash + file writes)
                 │            └── stream-json transcript
                 ├── deterministic acceptance checks (host or container)
                 ├── Playwright gate (optional): start app, click, assert, screenshot
                 └── report.json + report.md + changes.diff
  runs/show ── recorded evidence
  verify ───── re-run checks in the recorded worktree
  browser ──── drive Chromium from a spec or feature map
  docker ───── build or inspect the agent image
  worktrees ── inspection and pruning
```

No service, database, or scheduler. State is the filesystem:

```
<repo>/.codepilot/runs/<run-id>/
  run.json              lifecycle manifest
  settings.json         per-run hooks and env
  agent.stdout.jsonl    raw stream-json transcript
  agent.stderr.log      stderr
  agent.result.json     final result event
  check-<name>.json     one file per acceptance check
  browser/              spec, screenshots, browser.json, server.log
  changes.diff          full diff against the base
  report.json           machine-readable evidence
  report.md             human-readable evidence
```

Worktrees live in `~/.codepilot/worktrees/<repo>-<hash>/<run-id>` so they never nest
inside the target checkout. Override with `--worktrees-root`.

## Run lifecycle

1. Resolve the git toplevel and refuse a non-repo.
2. Locate PStack; fail closed unless `--no-pstack` (eval arm A).
3. Create a branch `codepilot/<run-id>` and a worktree at the committed base.
4. Write a guard settings file scoped to that worktree.
5. Build the prompt: `/pstack:poteto-mode <task>` plus acceptance checks and
   worktree constraints.
6. Run `claude -p` with `stream-json`, capturing every event.
7. Run the acceptance checks in the worktree, regardless of agent outcome.
8. Capture diff and final HEAD.
9. Derive status from observed facts, write the report, and exit with a code.

Status is derived, never supplied by the model:

| Status | Predicate | Exit |
|---|---|---|
| `verified` | agent success and every check passed | 0 |
| `unverified` | agent success, no checks supplied | 2 |
| `failed` | at least one check failed | 1 |
| `agent_error` | agent result missing or `is_error` | 1 |
| `timeout` | agent process exceeded its deadline | 1 |
| `config_error` | environment or worktree setup failed | 3 |

## Trust boundary

Two layers exist, in increasing strength:

1. **Guard (default and inside Docker).** Before every tool call:
   - Bash: deny `sudo`, root/home deletion, `git push`, `git reset --hard`,
     `git clean`, download-to-shell pipes, disk operations, credential paths, and
     `cd ..` escapes. Read-only access to the PStack plugin tree is allowed.
   - Read/Glob/Grep: allow only the worktree, run state, and the PStack/rules trees.
   - Write/Edit: allow only paths inside the run worktree or the run state directory.

2. **Docker (`--docker`).** The container sees only:
   - the worktree mounted at `/workspace`
   - the PStack plugin tree at `/pstack` (read-only)
   - per-run settings and agents at `/codepilot-run` (read-only)
   - a writable scratch home at `/tmp/agent-home`

   It runs as the host uid/gid, drops all capabilities, sets `no-new-privileges`,
   and limits pids. API credentials are passed by environment variable name, never
   written into the image, argv, or reports. Acceptance checks run in a separate
   container with the same mount and limits, so the evidence comes from the same
   environment the agent used.

The host guard is not a sandbox. A shell command can still damage the worktree, and
the regexes are a backstop rather than a proof. Docker is the stronger boundary.

## Runtime verification

A run can carry an optional browser gate, supplied directly as a spec or through
`codepilot.features.json`:

```json
{
  "url": "http://127.0.0.1:8777/",
  "steps": [
    {"action": "goto", "url": "/"},
    {"action": "expect_text", "selector": "#count", "text": "1"},
    {"action": "click", "selector": "#inc"},
    {"action": "expect_text", "selector": "#count", "text": "3"},
    {"action": "screenshot", "path": "final.png"}
  ]
}
```

`codepilot browser verify` can start the app, wait for readiness, drive Chromium,
assert text/visibility/URL, capture screenshots, and record console errors, page
errors, and failed requests. `codepilot run --browser-spec ...` makes that gate part
of the run status: a passing unit test cannot mark a UI change verified when the
browser gate fails.

Feature maps merge `defaults.steps` with the selected feature's steps, so common
navigation lives in one place. Browser verification currently runs on the host; it is
not yet executed inside the Docker image.

## Why PStack stays a dependency

PStack already encodes the engineering judgment: playbooks, review panels, principles,
verification habits. CodePilot does not re-prompt those behaviours. It supplies the
parts a prompt cannot guarantee: isolation, process control, deterministic checks,
and evidence. Any new local skill must name a demonstrated gap, as
`codepilot-worker` does for the hardcoded model incompatibility.

## Milestones

- **M0** validate runtime, model gateway, and PStack; record incompatibilities. Done.
- **M1** this harness: doctor, worktrees, guard, checks, reports, re-verification. Done.
- **M2** Docker-isolated execution (verified end to end, including checks) and
  Playwright feature verification with screenshots and console/page-error capture
  (verified end to end). Done; video capture is not implemented.
- **M3** single-agent optimization: playbook selection, context routing, acceptance
  check synthesis.
- **M4** parallel workers: one worktree per slice, explicit file ownership, no
  overlapping writes.
- **M5** self-improvement: turn repeated failures into checks, then measure on a
  frozen benchmark.
- **M6** autonomous PR workflow: branch, verify, open draft PR, never merge without
  a verified predicate.

## Evaluation

The benchmark compares four arms on the same tasks and acceptance checks:

- A: Claude Code + DeepSeek
- B: A + PStack
- C: B + CodePilot verification
- D: C + parallel workers

Recorded per arm: task success, first-pass success, regression rate, verification
completeness, human interventions, time to verified completion, and accepted changes.
No optimization target based on LOC or PR count.