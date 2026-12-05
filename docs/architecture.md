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
  eval ─────── run benchmark arms on a fixture
  parallel ─── run disjoint owned slices in separate worktrees
  improve ──── triage incidents and verify regression commands
  pr ───────── re-verify, commit, push, and preview/open a draft PR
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

## Strategy router

`--strategy auto` (the default) chooses the execution path deterministically:

- **lean** when an acceptance check exists, the task is short, the check count is at
  most two, and no judgment-heavy term is present.
- **pstack** otherwise, including every unchecked task.

The router only decides whether PStack's playbooks are invoked. Verification is
never optional: the orchestrator runs the checks and browser gate after every arm.
The measured basis is in `docs/milestone-3-optimization.md`. `--strategy lean` and
`--strategy pstack` override the choice for a single run; eval arms pin their own.

## Parallel slices

`codepilot parallel` requires every suite task to declare `owns`, a list of
repository-relative files or directories. The planner rejects missing or overlapping
ownership before launching anything. Worktree creation is serialized; the agents run
concurrently, one per worktree.

After each agent stops, changed paths are collected (tracked, untracked, and
committed) and compared with the task's ownership. A path outside the set yields
`ownership_violation` and a failed run. Build artifacts are ignored. This is
collaborative parallelism; competitive comparison stays in PStack's `arena` and
`swarm` skills. Measured results and limits are in `docs/milestone-4-parallel.md`.

## Self-improvement loop

Every non-verified run writes a draft incident with its failing checks, errors,
browser evidence, and ownership violations. `codepilot improve triage` classifies
the draft into a category and fix type; `codepilot improve verify` runs the recorded
regression command and marks the incident verified only on a pass.

The ledger is `evals/incidents/`. The loop prefers architecture and deterministic
checks over prompt instructions. INC-0008 is the proof that the loop can improve
itself: triage misclassified a Python-version failure as an agent error, the
classifier was fixed, a regression test was added, and the incident was verified by
that test. Details are in `docs/milestone-5-self-improvement.md`.

## PR gate

`pr prepare` refuses any run whose status is not verified and re-runs the checks
and browser gate in the worktree before committing. It writes a PR body from the
observed check table and diffstat, commits only meaningful paths, and leaves push
to a separate command. `pr open` prints the `gh pr create --draft` command by
default and calls GitHub only with `--yes`. No merge command or function exists.
Details and limits are in `docs/milestone-6-pr-workflow.md`.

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
- **M3** single-agent optimization: core/hard benchmark, arms A/A2/B/C/AUTO,
  adaptive lean-vs-PStack strategy with verification always on. Done on the current
  five-task benchmark; success saturated, so the measured win is time and cost.
- **M4** parallel workers: one worktree per slice, explicit file ownership, no
  overlapping writes. Done; 4/4 verified at 2.02× wall-clock speedup.
- **M5** self-improvement: incident ledger, deterministic triage, regression
  verification. Done; 10/10 incidents verified, including a triage bug.
- **M6** autonomous PR workflow: branch, verify, open draft PR, never merge without
  a verified predicate. Implemented and locally verified; real GitHub draft creation
  still requires an authorized target repository.

## Evaluation

The benchmark compares four arms on the same tasks and acceptance checks:

- A: Claude Code + DeepSeek
- B: A + PStack
- C: B + CodePilot verification
- D: C + parallel workers

Recorded per arm: task success, first-pass success, regression rate, verification
completeness, human interventions, time to verified completion, and accepted changes.
No optimization target based on LOC or PR count.