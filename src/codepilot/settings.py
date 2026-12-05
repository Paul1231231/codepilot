"""Per-run Claude Code settings, including the deterministic tool guard."""

from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path


def package_src() -> Path:
    return Path(__file__).resolve().parent.parent


def guard_command() -> str:
    python = shlex.quote(sys.executable)
    src = shlex.quote(str(package_src()))
    return f"env PYTHONPATH={src} {python} -m codepilot.guard"


def write_guard_settings(
    path: Path,
    *,
    worktree: Path,
    state_dir: Path,
    allowed_dirs: tuple[Path, ...] = (),
    subagent_model: str | None = None,
) -> Path:
    env = {
        "CODEPILOT_WORKTREE": str(worktree),
        "CODEPILOT_STATE_DIR": str(state_dir),
        "CODEPILOT_ALLOWED_DIRS": os.pathsep.join(str(item) for item in allowed_dirs),
    }
    # The gateway rejects the literal model "auto", which CLAUDE_CODE_SUBAGENT_MODEL
    # may be set to globally. Pin subagents to the session model instead.
    if subagent_model:
        env["CLAUDE_CODE_SUBAGENT_MODEL"] = subagent_model
    settings = {
        "env": env,
        "hooks": {
            "PreToolUse": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": guard_command(),
                            "timeout": 10,
                        }
                    ]
                }
            ]
        },
    }
    path.write_text(json.dumps(settings, indent=2) + "\n")
    return path