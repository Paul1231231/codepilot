import json

from codepilot import checks, docker


def test_build_argv_mounts_and_does_not_leak_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "super-secret-token")
    worktree = tmp_path / "wt"
    worktree.mkdir()
    pstack = tmp_path / "pstack"
    pstack.mkdir()
    argv = docker.build_argv(
        "hello",
        worktree=worktree,
        run_dir=tmp_path / "run",
        pstack_root=pstack,
        run_id="run-1",
        subagent_model="deepseek-test",
    )
    assert f"{worktree.resolve()}:/workspace" in argv
    assert f"{pstack.resolve()}:/pstack:ro" in argv
    assert "--plugin-dir" in argv
    assert argv[argv.index("--plugin-dir") + 1] == "/pstack"
    assert "super-secret-token" not in " ".join(argv)
    assert argv[argv.index("-e") + 1] == "HOME=/tmp/agent-home"
    assert "--user" in argv
    assert docker.IMAGE in argv

    settings = json.loads((tmp_path / "run" / "docker" / "settings.json").read_text())
    assert settings["env"]["CODEPILOT_WORKTREE"] == "/workspace"
    assert settings["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "deepseek-test"
    assert "/codepilot-src" in settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


def test_agents_file_uses_container_pstack_path(tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    pstack = tmp_path / "pstack"
    pstack.mkdir()
    docker.build_argv(
        "hi",
        worktree=worktree,
        run_dir=tmp_path / "run",
        pstack_root=pstack,
        run_id="run-2",
    )
    agents = json.loads((tmp_path / "run" / "docker" / "agents.json").read_text())
    prompt = agents["codepilot-worker"]["prompt"]
    assert "/pstack/docs/harness/claude-code.md" in prompt
    assert "/pstack/skills/poteto-mode/SKILL.md" in prompt


def test_check_argv_runs_inside_container(tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    argv = docker.check_argv(checks.Check(name="unit", command="pytest -q"), worktree)
    assert f"{worktree.resolve()}:/workspace" in argv
    assert argv[-3:] == ["/bin/bash", "-c", "pytest -q"]
    assert "--cap-drop" in argv
    assert docker.IMAGE in argv


def test_build_argv_without_pstack_has_no_plugin_mount(tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    argv = docker.build_argv(
        "hello",
        worktree=worktree,
        run_dir=tmp_path / "run",
        pstack_root=None,
        run_id="lean-1",
    )
    assert "--plugin-dir" not in argv
    assert not any("/pstack" in item for item in argv)
    assert not (tmp_path / "run" / "docker" / "agents.json").exists()


def test_check_argv_sets_home_and_pids_limit(tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    argv = docker.check_argv(checks.Check(name="unit", command="pytest -q"), worktree)
    assert "--pids-limit" in argv
    assert "HOME=/tmp/agent-home" in argv


def test_build_argv_write_files_false_has_no_side_effects(tmp_path):
    worktree = tmp_path / "wt"
    worktree.mkdir()
    run_dir = tmp_path / "run"
    argv = docker.build_argv(
        "hello",
        worktree=worktree,
        run_dir=run_dir,
        pstack_root=None,
        run_id="dry-1",
        write_files=False,
    )
    assert docker.IMAGE in argv
    assert not run_dir.exists()


def test_host_settings_env_reads_claude_settings_without_leaking(tmp_path, monkeypatch):
    fake_home = tmp_path / "home"
    (fake_home / ".claude").mkdir(parents=True)
    (fake_home / ".claude" / "settings.json").write_text(
        json.dumps({"env": {"ANTHROPIC_AUTH_TOKEN": "from-settings-secret"}})
    )
    monkeypatch.setattr("pathlib.Path.home", lambda: fake_home)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    env = docker._host_settings_env()
    assert env["ANTHROPIC_AUTH_TOKEN"] == "from-settings-secret"
    argv = docker.build_argv(
        "hi",
        worktree=tmp_path / "wt",
        run_dir=tmp_path / "run",
        pstack_root=None,
        run_id="env-1",
        env_source=env,
    )
    assert "-e" in argv
    assert "ANTHROPIC_AUTH_TOKEN" in argv
    assert "from-settings-secret" not in " ".join(argv)