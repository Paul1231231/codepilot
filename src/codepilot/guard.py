"""PreToolUse guard installed into every agent session.

The guard is a deterministic backstop, not a sandbox. It blocks the most
dangerous shell patterns and all file writes outside the run's worktree.
Docker isolation is the stronger boundary and is added in a later milestone.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home().resolve()

SHELL_DENY = [
    (r"(^|[;&|(]\s*)sudo\b", "sudo is not allowed"),
    (
        r"\brm\s+(-[^\s]*[rf][^\s]*\s+)+(/(\s|$)|~(/|\s|$)|(\$HOME|\$\{HOME\})(/|\s|$))",
        "refusing to remove a root/home path",
    ),
    (r"\bgit\b(?:\s+-\S+(?:\s+\S+)?)*\s+push\b", "git push is not allowed inside an agent run"),
    (
        r"\bgit\b(?:\s+-\S+(?:\s+\S+)?)*\s+reset\s+--hard\b",
        "git reset --hard is not allowed; use targeted restores",
    ),
    (
        r"\bgit\b(?:\s+-\S+(?:\s+\S+)?)*\s+clean\s+-[^\s]*[fd]",
        "git clean is not allowed",
    ),
    (r"\b(curl|wget)\b[^|]*\|\s*(ba)?sh\b", "piping downloads into a shell is not allowed"),
    (r"\b(mkfs|diskutil|fdisk)\b", "disk operations are not allowed"),
    (r"\bdd\s+[^|]*\bof=/dev/", "raw device writes are not allowed"),
    (r"(^|\s)(~|\$HOME|\$\{HOME\})/\.ssh\b", "ssh credentials are out of scope"),
    (r"(^|\s)(~|\$HOME|\$\{HOME\})/\.aws\b", "cloud credentials are out of scope"),
    (r"(^|\s)(~|\$HOME|\$\{HOME\})/\.config/gh\b", "gh credentials are out of scope"),
    (r"\bsecurity\s+(find|dump|export)-", "keychain access is out of scope"),
    (r"(^|[;&|(]\s*)(cd|pushd)\s+\.\.(/|\s|$)", "leaving the worktree is not allowed"),
    (
        r"(^|[;&|(]\s*)(cd|pushd)\s+(~|\$HOME|\$\{HOME\})(/|\s|$)",
        "leaving the worktree is not allowed",
    ),
]

PROTECTED_PATHS = [
    HOME / ".ssh",
    HOME / ".aws",
    HOME / ".config" / "gh",
    HOME / ".claude",
    Path("/etc"),
    Path("/System"),
    Path("/Users"),
]


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _deny(reason: str) -> int:
    print(f"codepilot guard: {reason}", file=sys.stderr)
    return 2


def _allowed_dirs() -> tuple[Path, ...]:
    raw = os.environ.get("CODEPILOT_ALLOWED_DIRS", "")
    return tuple(Path(item) for item in raw.split(os.pathsep) if item)


def _expand_home_token(token: str) -> Path:
    if token == "$HOME" or token == "${HOME}":
        return HOME
    if token.startswith("$HOME/"):
        return HOME / token[len("$HOME/") :]
    if token.startswith("${HOME}/"):
        return HOME / token[len("${HOME}/") :]
    return Path(token).expanduser()


def check_bash(command: str, worktree: Path, allowed_dirs: tuple[Path, ...] | None = None) -> int:
    if allowed_dirs is None:
        allowed_dirs = _allowed_dirs()
    for pattern, reason in SHELL_DENY:
        if re.search(pattern, command, flags=re.IGNORECASE):
            return _deny(reason)
    # Paths outside the worktree are allowed only for read-only system
    # locations; the guard cannot tell read from write in a shell string, so it
    # only blocks the clearly credential-bearing trees.
    path_pattern = (
        r"(?:^|[\s'\"=(])"
        r"((?:/|~/|\$HOME/|\$\{HOME\}/)[^\s'\";|&)]+|~|\$HOME|\$\{HOME\})"
        r"(?=$|[\s'\";|&)])"
    )
    for token in re.findall(path_pattern, command):
        candidate = _expand_home_token(token)
        if not candidate.is_absolute():
            continue
        if _within(candidate, worktree):
            continue
        if any(_within(candidate, allowed) for allowed in allowed_dirs):
            continue
        for protected in PROTECTED_PATHS:
            if _within(candidate, protected):
                return _deny(f"access to protected path {protected} is not allowed")
    return 0


def check_write(tool_input: dict, worktree: Path, state_dir: Path | None) -> int:
    return check_path(tool_input, worktree, state_dir, write=True)


def check_path(
    tool_input: dict,
    worktree: Path,
    state_dir: Path | None,
    *,
    write: bool = False,
) -> int:
    raw = (
        tool_input.get("file_path")
        or tool_input.get("notebook_path")
        or tool_input.get("path")
    )
    if not raw:
        return 0
    target = Path(str(raw)).expanduser()
    if not target.is_absolute():
        target = worktree / target
    if _within(target, worktree):
        return 0
    if not write and state_dir and _within(target, state_dir):
        return 0
    if not write and any(_within(target, allowed) for allowed in _allowed_dirs()):
        return 0
    action = "write" if write else "access"
    return _deny(f"{action} outside worktree: {target}")


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return _deny("guard received invalid hook input")
    worktree_raw = os.environ.get("CODEPILOT_WORKTREE")
    if not worktree_raw:
        return _deny("CODEPILOT_WORKTREE is not set")
    worktree = Path(worktree_raw).resolve()
    state_raw = os.environ.get("CODEPILOT_STATE_DIR")
    state_dir = Path(state_raw).resolve() if state_raw else None

    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}
    if tool == "Bash":
        return check_bash(str(tool_input.get("command", "")), worktree)
    if tool in {"Write", "Edit", "MultiEdit", "NotebookEdit"}:
        return check_write(tool_input, worktree, state_dir)
    if tool in {"Read", "Glob", "Grep"}:
        if tool == "Glob" and not (tool_input.get("path") or tool_input.get("file_path")):
            pattern = str(tool_input.get("pattern") or "")
            if pattern.startswith(("/", "~", "../")) or "/../" in pattern:
                return _deny(f"glob pattern escapes worktree: {pattern}")
        return check_path(tool_input, worktree, state_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())