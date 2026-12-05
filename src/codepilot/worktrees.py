"""Git worktree lifecycle for isolated agent runs."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from . import proc

_CREATE_LOCK = threading.Lock()


def git(repo: str | Path, *args: str, timeout: float = 60) -> proc.ProcResult:
    return proc.run(["git", "-C", str(repo), *args], timeout=timeout)


def toplevel(path: str | Path) -> Path:
    result = git(path, "rev-parse", "--show-toplevel")
    if not result.ok:
        raise ValueError(f"not a git repository: {path}: {result.stderr.strip()}")
    return Path(result.stdout.strip()).resolve()


def head(repo: str | Path) -> str:
    result = git(repo, "rev-parse", "--short=12", "HEAD")
    if not result.ok:
        raise ValueError(f"cannot resolve HEAD: {result.stderr.strip()}")
    return result.stdout.strip()


def current_branch(repo: str | Path) -> str:
    result = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    return result.stdout.strip() if result.ok else "HEAD"


def is_dirty(repo: str | Path) -> bool:
    """True when tracked or untracked work exists outside CodePilot's own state dir."""
    result = git(repo, "status", "--porcelain", "--", ".", ":(exclude).codepilot")
    return bool(result.stdout.strip())


@dataclass(frozen=True)
class Worktree:
    path: Path
    branch: str | None
    head: str
    base: str


def create(
    repo: str | Path,
    path: str | Path,
    run_id: str,
    *,
    base: str = "HEAD",
    branch: str | None = None,
) -> Worktree:
    """Create a worktree on a new branch at ``base``. Fails if the path exists."""
    repo_path = toplevel(repo)
    target = Path(path).expanduser().resolve()
    if target.exists():
        raise FileExistsError(f"worktree path already exists: {target}")
    branch = branch or f"codepilot/{run_id}"
    with _CREATE_LOCK:
        result = git(repo_path, "worktree", "add", "-b", branch, str(target), base, timeout=120)
    if not result.ok:
        raise RuntimeError(f"git worktree add failed: {result.stderr.strip()}")
    return Worktree(path=target, branch=branch, head=head(target), base=base)


def remove(repo: str | Path, path: str | Path, *, force: bool = False) -> proc.ProcResult:
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    args.append(str(Path(path).expanduser().resolve()))
    return git(repo, *args, timeout=120)


def prune(repo: str | Path) -> proc.ProcResult:
    return git(repo, "worktree", "prune", timeout=60)


def list_worktrees(repo: str | Path) -> list[dict[str, str]]:
    result = git(repo, "worktree", "list", "--porcelain")
    if not result.ok:
        return []
    entries: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in result.stdout.splitlines():
        if not line:
            if current:
                entries.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        current[key] = value
    if current:
        entries.append(current)
    return entries


def changed_files(worktree: str | Path, base: str = "HEAD") -> list[str]:
    result = git(worktree, "status", "--porcelain", "-uall")
    if not result.ok:
        return []
    files = []
    for line in result.stdout.splitlines():
        if len(line) > 3:
            path = line[3:]
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            files.append(path.strip().strip('"'))
    return files


CHANGE_IGNORES = (
    ".codepilot/",
    ".venv/",
    "__pycache__/",
    ".pytest_cache/",
    ".mypy_cache/",
    ".ruff_cache/",
    "node_modules/",
    "dist/",
    "build/",
)


def _ignored_change(path: str) -> bool:
    return any(path.startswith(prefix) or f"/{prefix}" in path for prefix in CHANGE_IGNORES)


def changed_paths(worktree: str | Path, base: str = "HEAD") -> list[str]:
    """Working-tree and committed paths since ``base``, relative to the worktree."""
    paths = {path for path in changed_files(worktree, base) if not _ignored_change(path)}
    result = git(worktree, "diff", "--name-only", base, timeout=60)
    if result.ok:
        paths.update(
            line.strip()
            for line in result.stdout.splitlines()
            if line.strip() and not _ignored_change(line.strip())
        )
    return sorted(paths)


def diff_stat(worktree: str | Path, base: str = "HEAD") -> str:
    result = git(worktree, "diff", "--stat", base, timeout=60)
    return result.stdout.strip()


def diff(worktree: str | Path, base: str = "HEAD") -> str:
    result = git(worktree, "diff", base, timeout=60)
    return result.stdout


def within_owned(path: str, owned: tuple[str, ...]) -> bool:
    candidate = PurePosixPath(path)
    for raw in owned:
        root = PurePosixPath(raw)
        if candidate == root or root in candidate.parents:
            return True
    return False


def ownership_violations(changed: list[str], owned: tuple[str, ...]) -> list[str]:
    if not owned:
        return []
    return [path for path in changed if not within_owned(path, owned)]