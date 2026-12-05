from pathlib import Path

from codepilot import pr, proc, report, worktrees
from codepilot.config import Paths


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    worktrees.git(repo, "init", "-q")
    worktrees.git(repo, "config", "user.email", "test@example.com")
    worktrees.git(repo, "config", "user.name", "Test")
    (repo / "a.txt").write_text("one\n")
    worktrees.git(repo, "add", ".")
    worktrees.git(repo, "commit", "-qm", "init")
    return repo


def make_verified_run(tmp_path: Path, status: str = "verified") -> tuple[Path, Path, Path]:
    repo = make_repo(tmp_path)
    root = tmp_path / "wtroot"
    paths = Paths.discover(repo, root)
    paths.ensure()
    wt = worktrees.create(repo, root / "run-1", "run-1")
    (wt.path / "b.txt").write_text("two\n")
    base_head = worktrees.head(repo)
    run_dir = paths.run_dir("run-1")
    run_dir.mkdir(parents=True)
    report.write_json(
        run_dir / "report.json",
        {
            "run_id": "run-1",
            "status": status,
            "task": "add b",
            "repo": str(repo),
            "worktree": str(wt.path),
            "branch": wt.branch,
            "base": "HEAD",
            "base_head": base_head,
            "final_head": "def",
            "isolation": "host",
            "checks": [
                {
                    "name": "unit",
                    "command": "true",
                    "passed": True,
                    "returncode": 0,
                    "duration_s": 0.1,
                    "timed_out": False,
                    "stdout": "",
                    "stderr": "",
                }
            ],
            "browser": None,
            "agent": {"summary": "added b"},
            "errors": [],
            "ownership_violations": [],
        },
    )
    report.write_json(
        run_dir / "run.json",
        {
            "run_id": "run-1",
            "task": "add b",
            "worktree": str(wt.path),
            "branch": wt.branch,
            "base": "HEAD",
            "checks": [{"name": "unit", "command": "true", "timeout_s": 30}],
            "browser_spec": None,
            "browser_start": None,
            "browser_url": None,
        },
    )
    return repo, root, run_dir


def test_prepare_reverifies_commits_and_renders_body(tmp_path):
    repo, root, run_dir = make_verified_run(tmp_path)
    plan = pr.prepare(repo, "run-1", worktrees_root=root)
    assert plan.commit_sha
    assert plan.branch.startswith("codepilot/")
    body = (run_dir / "pr.md").read_text()
    assert "## Verification" in body
    assert "| unit | PASS | `true` |" in body
    assert "added b" in body
    assert "b.txt" in body
    assert "(no diffstat)" not in body
    assert (run_dir / "pr.json").exists()

    again = pr.prepare(repo, "run-1", worktrees_root=root)
    assert again.commit_sha == plan.commit_sha

    log = worktrees.git(plan.worktree, "log", "-1", "--pretty=%s")
    assert log.stdout.strip() == "codepilot: add b"
    status = worktrees.git(plan.worktree, "status", "--porcelain")
    assert not status.stdout.strip()


def test_prepare_refuses_unverified_run(tmp_path):
    repo, root, _ = make_verified_run(tmp_path, status="failed")
    try:
        pr.prepare(repo, "run-1", worktrees_root=root)
    except pr.PrError as exc:
        assert "only verified" in str(exc)
    else:
        raise AssertionError("expected PrError")


def test_push_to_local_bare_remote_and_dry_run_open(tmp_path, monkeypatch):
    repo, root, _ = make_verified_run(tmp_path)
    remote = tmp_path / "remote.git"
    init = proc.run(["git", "init", "--bare", "-q", str(remote)], timeout=60)
    assert init.ok
    assert worktrees.git(repo, "remote", "add", "origin", str(remote)).ok
    plan = pr.prepare(repo, "run-1", worktrees_root=root)
    pushed = pr.push(plan, remote="origin")
    assert pushed["ok"]
    ref = worktrees.git(remote, "rev-parse", "--verify", f"refs/heads/{plan.branch}")
    assert ref.ok

    opened = pr.open_draft(plan, remote="origin", base="main", yes=False)
    assert opened["dry_run"] is True
    assert "gh pr create" in opened["command"]
    assert "--draft" in opened["command"]

    fake_bin = tmp_path / "fakebin"
    fake_bin.mkdir()
    fake_gh = fake_bin / "gh"
    fake_gh.write_text("#!/bin/sh\necho https://example.test/pull/7\n")
    fake_gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}:/usr/bin:/bin:/usr/sbin:/sbin")
    created = pr.open_draft(plan, remote="origin", base="main", yes=True)
    assert created["url"] == "https://example.test/pull/7"
    assert (plan.body_path.parent / "pr-url.txt").read_text().strip() == created["url"]


def test_no_merge_helper_exists():
    assert not hasattr(pr, "merge")