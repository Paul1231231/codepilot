"""Git worktree lifecycle for isolated agent runs."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import proc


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
    result = git(worktree, "status", "--porcelain")
    if not result.ok:
        return []
    files = []
    for line in result.stdout.splitlines():
        if len(line) > 3:
            files.append(line[3:])
    return files


def diff_stat(worktree: str | Path, base: str = "HEAD") -> str:
    result = git(worktree, "diff", "--stat", base, timeout=60)
    return result.stdout.strip()


def diff(worktree: str | Path, base: str = "HEAD") -> str:
    result = git(worktree, "diff", base, timeout=60)
    return result.stdout