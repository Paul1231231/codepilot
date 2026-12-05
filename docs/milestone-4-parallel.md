# Milestone 4: parallel execution

Date: 2026-12-05. Goal: run independent slices concurrently without overlapping
writes, and measure verified wall-clock throughput rather than raw agent count.

## Design

- Each task gets its own branch and git worktree.
- Every task declares `owns`, a list of repository-relative files or directories.
- Ownership sets are validated before launch. Equal paths, or one path inside
  another task's directory, fail the whole plan.
- `git worktree add` is serialized with a lock; agent execution is concurrent.
- After the agent stops, changed paths are collected and compared with `owns`.
  Any out-of-scope change produces `ownership_violation` and exit 1. Build artifacts
  (`__pycache__`, `.pytest_cache`, `.venv`, `node_modules`, `dist`, `build`) are
  ignored.
- The run report records owned paths, changed paths, and violations.
- `codepilot parallel --suite ... --workers N` emits `parallel.json`, `summary.json`,
  and `summary.md`.

This is collaborative parallelism. Competitive comparison remains PStack's `arena`
and `swarm` skills; CodePilot does not duplicate them.

## Experiment: four disjoint slices

Suite `evals/suites/harder.json`: pricing discount, user field rename, pagination
validation, and single-flight memoization. Every task starts from the same fixture
commit. Ownership is disjoint: `shop/pricing.py`+`shop/tax.py`, `shop/users.py`,
`shop/api.py`, `shop/cache.py`.

Summary snapshots: `docs/m4-results/`.

### First run

```
Workers: 4  |  Wall: 104.0s  |  Sequential estimate: 168.7s  |  Speedup: 1.62x
pagination        verified
pricing-discount  verified
single-flight     verified
user-rename       failed
```

`user-rename` failed inside the acceptance check, not the agent: the agent wrote
`str | None` (valid in Python 3.10+), but checks ran under `/bin/bash -lc`, whose
login profile reset `PATH` to system Python 3.9 (`/usr/bin/python3`). The agent had
used the project Python 3.14.

Fix: checks and browser startup now use `/bin/bash -c`, inheriting the orchestrator
environment. Verified directly:

```
uv run bash -c  'which python3; python3 --version' -> .venv/bin/python3, 3.14.7
uv run bash -lc 'which python3; python3 --version' -> /usr/bin/python3, 3.9.6
```

### Second run

```
Workers: 4  |  Wall: 43.7s  |  Sequential estimate: 88.3s  |  Speedup: 2.02x

| Task              | Status   | Time   | Ownership violations |
| pagination        | verified |  8.4s  | none |
| pricing-discount  | verified |  6.7s  | none |
| single-flight     | verified | 43.4s  | none |
| user-rename       | verified | 29.8s  | none |
```

All four verified, zero ownership violations. Wall time is limited by the longest
slice (`single-flight`), so adding workers beyond the slowest task does not help
this suite.

## Negative test

The runner test simulates an agent that edits `shop/users.py` while owning only
`shop/api.py`. Result:

- status `ownership_violation`
- exit code 1
- `ownership_violations == ["shop/users.py"]`

The test also forced the switch to `git status --porcelain -uall`, because Git
otherwise collapsed the new directory to `shop/`.

## Limits

- Four tasks, one repetition. Speedup is a single measurement, not a benchmark.
- The slowest task bounds wall time; there is no resource-aware scheduling.
- Browser gates are not parallelized because concurrent apps can collide on ports.
- Worktrees are kept for audit and not merged automatically.
- The harder single-agent suite still saturated: all arms solved all four tasks.
  Parallelism improved wall time, not success rate.