# Milestone 5: self-improvement feedback loop

Date: 2026-12-05. Goal: turn failures into structure, not more prompt text.

## Loop

1. A non-verified run writes a draft incident next to its evidence
   (`<run>/.codepilot/runs/<id>/incident.json`).
2. `codepilot improve triage --report ...` promotes a draft into the ledger with a
   deterministic category and fix-type suggestion.
3. A root cause and fix are recorded. The fix must be one of architecture, check,
   test, or instruction; instruction is the fallback, not the default.
4. The incident carries a regression command.
5. `codepilot improve verify --all` runs every regression command and marks the
   incident verified only when it passes.

The ledger is `evals/incidents/INC-*.json`. Statuses are `open` and `verified`.
There is no “verified by explanation” state.

## Classification

`incidents.classify` uses observed evidence only:

- permission denials or ownership violations -> harness
- config errors, wrong interpreter, missing commands, timeouts -> environment
- gateway/model errors -> environment/architecture
- failed checks with an assertion -> agent/test
- unverified runs -> spec/check

It intentionally returns a direction, not a root cause. The root cause stays
`UNRESOLVED` until a human or agent writes it down.

## Incidents recorded

| ID | Category | Fix type | Failure |
|---|---|---|---|
| INC-0001 | environment | architecture | PStack subagent model rejected by gateway |
| INC-0002 | harness | check | guard blocked PStack playbook reads |
| INC-0003 | harness | architecture | Docker token could enter argv/reports |
| INC-0004 | harness | check | feature-map defaults replaced `goto` |
| INC-0005 | environment | architecture | checks used login-shell Python 3.9 |
| INC-0006 | harness | check | untracked directory collapsed ownership path |
| INC-0007 | harness | check | `.codepilot` made the parent checkout dirty |
| INC-0008 | harness | check | triage misclassified python mismatch as agent error |
| INC-0009 | harness | check | PR body lost diffstat after commit |
| INC-0010 | harness | check | re-preparing a committed run tried to commit again |

Every incident is verified by a command, not by prose. Results:

```
10 verified, 0 open
```

## The loop improving itself

INC-0008 is the important one. Triage of the real M4 `user-rename` report produced:

```
category=agent, fix_type=test
```

The evidence plainly showed `CommandLineTools/.../Python3.framework/...3.9`. The
classifier only recognized missing commands. That was a harness defect.

Fix: detect the system interpreter path in failed-check stderr and classify it as
an environment/interpreter failure. Regression:
`test_classify_wrong_interpreter_as_environment`.

Re-triaging the same report now produces `environment/architecture`. The new
regression passes, and the incident is verified. The failure was not addressed by
adding a sentence to a prompt.

## What is deliberately not automatic

- The tool does not invent a root cause.
- It does not apply a fix.
- It does not add an eval task by itself; `suite` and `task` fields record where a
  behavior belongs.
- It does not create new skills. Instruction changes are one allowed fix type, but
  the ledger shows 3 architecture and 7 check fixes, 0 instruction fixes.

## Commands

```bash
uv run codepilot improve list
uv run codepilot improve show INC-0005
uv run codepilot improve triage --report <report.json>
uv run codepilot improve verify --all
```

## Limits

- The regression commands run in the CodePilot repository, not the target repo.
- Root-cause judgment is still model/human work; the loop only constrains the output.
- Incidents are deduplicated by ID, not by failure signature.
- No automatic replay of the original agent task; the suite/task fields are pointers,
  not automatic replay.