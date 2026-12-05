from pathlib import Path

from codepilot import worktrees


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


def test_create_list_remove_worktree(tmp_path):
    repo = make_repo(tmp_path)
    target = tmp_path / "wt"
    created = worktrees.create(repo, target, "run-1")
    assert created.path == target.resolve()
    assert created.branch == "codepilot/run-1"
    assert (target / "a.txt").read_text() == "one\n"

    listed = worktrees.list_worktrees(repo)
    assert any(entry["worktree"] == str(target.resolve()) for entry in listed)

    result = worktrees.remove(repo, target, force=True)
    assert result.ok
    assert not target.exists()


def test_create_refuses_existing_path(tmp_path):
    repo = make_repo(tmp_path)
    target = tmp_path / "wt"
    target.mkdir()
    try:
        worktrees.create(repo, target, "run-2")
    except FileExistsError as exc:
        assert "already exists" in str(exc)
    else:
        raise AssertionError("expected FileExistsError")


def test_dirty_repo_detection(tmp_path):
    repo = make_repo(tmp_path)
    assert not worktrees.is_dirty(repo)
    (repo / "a.txt").write_text("changed\n")
    assert worktrees.is_dirty(repo)


def test_codepilot_state_dir_does_not_make_repo_dirty(tmp_path):
    repo = make_repo(tmp_path)
    state = repo / ".codepilot" / "runs" / "x"
    state.mkdir(parents=True)
    (state / "run.json").write_text("{}")
    assert not worktrees.is_dirty(repo)


def test_ownership_violations_respect_prefixes():
    owned = ("shop/api.py", "shop/pricing.py")
    changed = ["shop/api.py", "shop/pricing.py"]
    assert worktrees.ownership_violations(changed, owned) == []
    assert worktrees.ownership_violations(["shop/users.py"], owned) == ["shop/users.py"]


def test_ownership_allows_directory_prefix():
    owned = ("shop/",)
    assert worktrees.ownership_violations(["shop/api.py", "shop/pricing.py"], owned) == []