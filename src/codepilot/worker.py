"""Parent-inheriting worker definition injected into every PStack run.

PStack's plugin agent hardcodes a Claude model slug that this gateway rejects.
Claude Code's ``--agents`` flag lets the orchestrator supply an equivalent worker
without editing the installed plugin or the target repository.
"""

from __future__ import annotations

import json
from pathlib import Path


def worker_prompt(pstack_root: Path) -> str:
    root = str(pstack_root)
    return f"""You are codepilot-worker, one delegate in a PStack engineering run.

Before any other work, read these two files in full:
1. {root}/docs/harness/claude-code.md
2. {root}/skills/poteto-mode/SKILL.md

Follow the PStack adapter's Claude Code mappings. Read a leaf principle skill
whenever you apply that principle. Your parent owns the playbook and the final
acceptance decision; you own the task it gave you.

Operating rules:
- Work only inside the git worktree named in your brief. Never touch the parent checkout.
- Do not commit or push unless the brief explicitly asks.
- Run the checks you can run. Report exact commands and observed output, never a summary
  that hides a failure.
- If the fix changes user-visible behavior, exercise the real surface.
- Finish with: what changed, evidence observed, what remains unverified, and any risk.
- Do not spawn further subagents unless the brief explicitly asks for it.
"""


def agents_payload(pstack_root: Path) -> dict:
    return {
        "codepilot-worker": {
            "description": (
                "DeepSeek worker that inherits the parent model and follows PStack. "
                "Use in place of pstack:poteto-agent on gateways that reject Claude slugs."
            ),
            "prompt": worker_prompt(pstack_root),
        }
    }


def write_agents_file(path: Path, pstack_root: Path) -> Path:
    path.write_text(json.dumps(agents_payload(pstack_root), indent=2) + "\n")
    return path