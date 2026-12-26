import json
from pathlib import Path

from codepilot import cli, doctor, proc, worktrees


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


def test_cli_doctor_json(monkeypatch, capsys):
    monkeypatch.setattr(
        doctor,
        "run_doctor",
        lambda live=False: {
            "ok": True,
            "summary": {"pass": 1, "warn": 0, "fail": 0},
            "findings": [],
        },
    )
    code = cli.main(["doctor", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True


def test_cli_run_rejects_conflicting_strategy_and_no_pstack(tmp_path, capsys):
    repo = make_repo(tmp_path)
    code = cli.main(
        ["run", "--repo", str(repo), "--task", "fix", "--no-pstack", "--strategy", "pstack"]
    )
    assert code == 3
    assert "cannot combine" in capsys.readouterr().err


def test_cli_run_dry_run_json_and_runs_list(tmp_path, capsys):
    repo = make_repo(tmp_path)
    code = cli.main(
        [
            "run",
            "--repo",
            str(repo),
            "--task",
            "fix add",
            "--no-pstack",
            "--dry-run",
            "--json",
            "--worktrees-root",
            str(tmp_path / "wt"),
        ]
    )
    assert code == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["status"] == "planned"
    assert planned["use_pstack"] is False

    code = cli.main(["runs", "--repo", str(repo), "--json"])
    assert code == 0
    assert json.loads(capsys.readouterr().out) == []


def test_cli_worktrees_list_and_show_missing(tmp_path, capsys):
    repo = make_repo(tmp_path)
    assert cli.main(["worktrees", "list", "--repo", str(repo), "--json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert len(listed) == 1

    assert cli.main(["show", "missing-run", "--repo", str(repo)]) == 1
    assert "no report" in capsys.readouterr().err


def test_cli_improve_triage_list_show_verify(tmp_path, capsys):
    ledger = tmp_path / "ledger"
    report_path = tmp_path / "report.json"
    report_path.write_text(
        json.dumps(
            {
                "run_id": "run-x",
                "status": "failed",
                "task": "broken test",
                "checks": [{"name": "unit", "passed": False, "stderr": "AssertionError"}],
                "errors": [],
                "agent": {"permission_denials": []},
            }
        )
    )
    code = cli.main(
        ["improve", "triage", "--report", str(report_path), "--ledger", str(ledger)]
    )
    assert code == 0
    assert "Drafted INC-0001" in capsys.readouterr().out

    inc_file = ledger / "INC-0001.json"
    data = json.loads(inc_file.read_text())
    data["regression_command"] = "true"
    inc_file.write_text(json.dumps(data))

    assert (
        cli.main(
            [
                "improve",
                "verify",
                "INC-0001",
                "--ledger",
                str(ledger),
                "--repo",
                str(tmp_path),
            ]
        )
        == 0
    )
    assert "verified" in capsys.readouterr().out

    assert cli.main(["improve", "list", "--ledger", str(ledger), "--json"]) == 0
    items = json.loads(capsys.readouterr().out)
    assert items[0]["status"] == "verified"

    assert cli.main(["improve", "show", "INC-0001", "--ledger", str(ledger)]) == 0
    assert "INC-0001" in capsys.readouterr().out


def test_cli_pr_prepare_push_open_dry_run(tmp_path, capsys):
    from codepilot import report
    from codepilot.config import Paths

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
            "status": "verified",
            "task": "add b",
            "repo": str(repo),
            "worktree": str(wt.path),
            "branch": wt.branch,
            "base": "HEAD",
            "base_head": base_head,
            "final_head": "def",
            "isolation": "host",
            "checks": [{"name": "unit", "command": "true", "passed": True}],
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

    remote = tmp_path / "origin.git"
    assert proc.run(["git", "init", "--bare", "-q", str(remote)], timeout=60).ok
    assert worktrees.git(repo, "remote", "add", "origin", str(remote)).ok

    assert (
        cli.main(
            [
                "pr",
                "prepare",
                "run-1",
                "--repo",
                str(repo),
                "--worktrees-root",
                str(root),
                "--json",
            ]
        )
        == 0
    )
    prepared = json.loads(capsys.readouterr().out)
    assert prepared["commit_sha"]

    assert (
        cli.main(
            [
                "pr",
                "push",
                "run-1",
                "--repo",
                str(repo),
                "--worktrees-root",
                str(root),
                "--json",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["ok"] is True

    assert (
        cli.main(
            [
                "pr",
                "open",
                "run-1",
                "--repo",
                str(repo),
                "--worktrees-root",
                str(root),
                "--base",
                "main",
            ]
        )
        == 0
    )
    assert "DRY RUN: gh pr create --draft" in capsys.readouterr().out
