from pathlib import Path

from codepilot import checks, claude, proc, report, runner, worktrees
from codepilot.config import Paths, make_run_id


def make_repo(tmp_path: Path) -> Path:
    from codepilot import worktrees

    repo = tmp_path / "repo"
    repo.mkdir()
    worktrees.git(repo, "init", "-q")
    worktrees.git(repo, "config", "user.email", "test@example.com")
    worktrees.git(repo, "config", "user.name", "Test")
    (repo / "a.txt").write_text("one\n")
    worktrees.git(repo, "add", ".")
    worktrees.git(repo, "commit", "-qm", "init")
    return repo


def fake_pstack(tmp_path: Path) -> claude.PstackInstall:
    root = tmp_path / "pstack"
    (root / "skills" / "poteto-mode").mkdir(parents=True)
    (root / "skills" / "poteto-mode" / "SKILL.md").write_text("# poteto\n")
    (root / "docs" / "harness").mkdir(parents=True)
    (root / "docs" / "harness" / "claude-code.md").write_text("# adapter\n")
    (root / ".claude-plugin").mkdir()
    (root / ".claude-plugin" / "plugin.json").write_text('{"version": "9.9.9"}')
    return claude.PstackInstall(root=root, version="9.9.9")


def test_run_id_shape():
    run_id = make_run_id("Fix the add() function!")
    assert run_id.startswith("20")
    assert "-fix-the-add-function-" in run_id
    assert len(run_id.split("-")[-1]) == 6


def test_paths_discover_uses_isolated_root(tmp_path):
    repo = make_repo(tmp_path)
    paths = Paths.discover(repo, tmp_path / "worktrees")
    assert paths.repo == repo.resolve()
    assert paths.state_dir == repo.resolve() / ".codepilot"
    assert paths.worktrees_root == (tmp_path / "worktrees").resolve()


def test_dry_run_plan_has_pstack_prompt_and_checks(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    install = fake_pstack(tmp_path)
    monkeypatch.setattr(claude, "find_pstack", lambda: install)
    request = runner.RunRequest(
        repo=repo,
        task="fix add",
        checks=[],
        dry_run=True,
        worktrees_root=tmp_path / "worktrees",
        run_id="20260101T000000Z-test-abcdef",
    )
    code, result = runner.execute(request)
    assert code == 0
    assert result["status"] == "planned"
    assert result["prompt"].startswith("/pstack:poteto-mode fix add")
    assert "--settings" in result["argv"]
    assert result["pstack"]["version"] == "9.9.9"


def test_missing_pstack_is_config_error(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    monkeypatch.setattr(claude, "find_pstack", lambda: None)
    request = runner.RunRequest(repo=repo, task="fix", dry_run=True)
    code, result = runner.execute(request)
    assert code == runner.EXIT_CONFIG
    assert result["status"] == "config_error"


def test_no_pstack_arm_is_supported(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    monkeypatch.setattr(claude, "find_pstack", lambda: None)
    request = runner.RunRequest(
        repo=repo, task="fix", dry_run=True, use_pstack=False, worktrees_root=tmp_path / "wt"
    )
    code, result = runner.execute(request)
    assert code == 0
    assert not result["prompt"].startswith("/pstack:")
    assert result["pstack"] is None


def test_auto_strategy_uses_lean_for_explicit_small_task(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    install = fake_pstack(tmp_path)
    monkeypatch.setattr(claude, "find_pstack", lambda: install)
    request = runner.RunRequest(
        repo=repo,
        task="fix add",
        checks=[checks.Check(name="unit", command="true")],
        strategy="auto",
        dry_run=True,
        worktrees_root=tmp_path / "wt",
    )
    code, result = runner.execute(request)
    assert code == 0
    assert result["use_pstack"] is False
    assert not result["prompt"].startswith("/pstack:")


def test_auto_strategy_keeps_pstack_for_judgment_task(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)
    install = fake_pstack(tmp_path)
    monkeypatch.setattr(claude, "find_pstack", lambda: install)
    request = runner.RunRequest(
        repo=repo,
        task="Investigate why the race happens",
        checks=[checks.Check(name="unit", command="true")],
        strategy="auto",
        dry_run=True,
        worktrees_root=tmp_path / "wt",
    )
    code, result = runner.execute(request)
    assert code == 0
    assert result["use_pstack"] is True
    assert result["prompt"].startswith("/pstack:poteto-mode")


def test_reverify_runs_checks_in_recorded_worktree(tmp_path):
    repo = make_repo(tmp_path)
    root = tmp_path / "wtroot"
    paths = Paths.discover(repo, root)
    paths.ensure()
    wt = worktrees.create(repo, root / "run-1", "run-1")
    run_dir = paths.run_dir("run-1")
    run_dir.mkdir(parents=True)
    report.write_json(
        run_dir / "run.json",
        {
            "run_id": "run-1",
            "worktree": str(wt.path),
            "checks": [{"name": "unit", "command": "true", "timeout_s": 30}],
        },
    )
    code, result = runner.reverify(repo, "run-1", worktrees_root=root)
    assert code == 0
    assert result["passed"] is True
    assert list(run_dir.glob("reverify-*.json"))


def test_reverify_override_failure(tmp_path):
    repo = make_repo(tmp_path)
    root = tmp_path / "wtroot"
    paths = Paths.discover(repo, root)
    paths.ensure()
    wt = worktrees.create(repo, root / "run-2", "run-2")
    run_dir = paths.run_dir("run-2")
    run_dir.mkdir(parents=True)
    report.write_json(run_dir / "run.json", {"run_id": "run-2", "worktree": str(wt.path)})
    code, result = runner.reverify(
        repo,
        "run-2",
        override_checks=[checks.Check(name="fail", command="exit 4")],
        worktrees_root=root,
    )
    assert code == 1
    assert result["passed"] is False


def test_out_of_scope_edit_fails_the_run(tmp_path, monkeypatch):
    repo = make_repo(tmp_path)

    def fake_run(prompt, *, cwd, **kwargs):
        target = Path(cwd) / "shop" / "users.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("changed\n")
        result = {
            "type": "result",
            "result": "done",
            "is_error": False,
            "session_id": "s1",
            "num_turns": 1,
            "modelUsage": {},
            "permission_denials": [],
        }
        return claude.ClaudeRun(
            argv=["claude"],
            cwd=str(cwd),
            proc=proc.ProcResult(
                argv=["claude"],
                cwd=str(cwd),
                returncode=0,
                stdout="",
                stderr="",
                duration_s=0.1,
            ),
            events=[],
            result=result,
        )

    monkeypatch.setattr(claude, "run_headless", fake_run)
    request = runner.RunRequest(
        repo=repo,
        task="change users",
        checks=[],
        use_pstack=False,
        strategy="lean",
        owned_paths=("shop/api.py",),
        worktrees_root=tmp_path / "wtroot",
        run_id="owned-1",
    )
    code, result = runner.execute(request)
    assert code == 1
    assert result["status"] == "ownership_violation"
    assert result["ownership_violations"] == ["shop/users.py"]
    paths = Paths.discover(repo, tmp_path / "wtroot")
    incident = paths.run_dir("owned-1") / "incident.json"
    assert incident.exists()
    assert '"category": "harness"' in incident.read_text()
