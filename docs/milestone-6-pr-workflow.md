# Milestone 6: gated PR workflow

Date: 2026-12-05. Goal: turn a verified run into a reviewable draft PR without
giving the agent or the harness a merge path.

## Flow

```bash
codepilot pr prepare <run-id> --repo <target>
codepilot pr push    <run-id> --repo <target> --remote origin
codepilot pr open    <run-id> --repo <target> --base main
codepilot pr open    <run-id> --repo <target> --base main --push --yes
```

1. **prepare** refuses anything whose run status is not `verified`.
2. It re-runs the acceptance checks in the run worktree, and re-runs the browser
   gate when the run used one. A stale green report is not enough.
3. It commits only the meaningful changed paths, excluding build artifacts.
4. It writes `pr.md` from observed evidence: task, check table, diffstat, agent
   notes, run metadata.
5. **push** is a separate explicit command. It never force-pushes.
6. **open** prints the `gh pr create --draft` command by default. It calls GitHub
   only with `--yes`.
7. There is no merge command, no merge function, and no branch-protection bypass.

## Local verification

Run `20261205T081345Z-...-78410c` (the guarded host run that fixed `add()`):

```
codepilot pr prepare ...  -> commit ed4a262
codepilot pr push ...     -> new branch on /tmp/codepilot-origin.git
codepilot pr open ...     -> dry run:
gh pr create --draft --head codepilot/... --base main \
  --title 'Fix add() ...' --body-file .../pr.md
```

Generated body includes:

```
## Verification
| Gate | Result | Command |
| unit | PASS | `python3 -m unittest -q` |

## Changes
calc.py | 2 +-
1 file changed, 1 insertion(+), 1 deletion(-)
```

The real `gh pr create` call was **not** executed. The repository has no GitHub
remote, and publishing a PR is an outward-facing action that needs an explicit
target and authorization.

## Bugs found by the experiment

1. The first body showed `(no diffstat)`. After committing, `HEAD` moved, so
   diffing against `HEAD` was empty. The diff base is now the run's `base_head`.
2. Re-preparing an already committed run treated committed changes as pending and
   tried to commit again. “Uncommitted changes” now uses `HEAD`; “run diff” uses
   `base_head`.

Both are covered by `tests/test_pr.py`, including a second `prepare` that must
return the same commit.

## Safety properties

- Only `verified` runs can be prepared.
- Re-verification runs at prepare time, not only at run time.
- The agent never receives push credentials; the guard denies `git push` inside
  agent sessions.
- Push and GitHub creation are separate explicit CLI actions.
- Draft creation is the default; `--yes` is required to call `gh`.
- No merge path exists in code or CLI.

## Limits

- Actual GitHub PR creation is untested; local bare-remote push is verified.
- PR title is the first task line, truncated. There is no LLM-written PR prose.
- No review-comment handling, CI babysitting, or merge queue. Those belong to
  PStack's Babysit/Shipping playbooks, not a duplicate implementation here.
- Branch cleanup is manual (`codepilot worktrees`).