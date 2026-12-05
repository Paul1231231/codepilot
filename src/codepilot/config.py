"""Repository paths and run identifiers."""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path


def utc_stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def make_run_id(label: str = "") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")[:32] or "run"
    return f"{utc_stamp()}-{slug}-{secrets.token_hex(3)}"


def repo_slug(path: Path) -> str:
    digest = hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:8]
    return f"{path.resolve().name}-{digest}"


@dataclass(frozen=True)
class Paths:
    repo: Path
    state_dir: Path
    runs_dir: Path
    worktrees_root: Path

    @classmethod
    def discover(cls, repo: str | Path, worktrees_root: str | Path | None = None) -> Paths:
        repo_path = Path(repo).expanduser().resolve()
        if not (repo_path / ".git").exists():
            raise ValueError(f"not a git repository: {repo_path}")
        root = (
            Path(worktrees_root).expanduser().resolve()
            if worktrees_root
            else Path.home() / ".codepilot" / "worktrees" / repo_slug(repo_path)
        )
        state = repo_path / ".codepilot"
        return cls(repo=repo_path, state_dir=state, runs_dir=state / "runs", worktrees_root=root)

    def run_dir(self, run_id: str) -> Path:
        return self.runs_dir / run_id

    def ensure(self) -> None:
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.worktrees_root.mkdir(parents=True, exist_ok=True)