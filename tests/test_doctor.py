import json

from codepilot import claude, doctor, proc


def test_doctor_settings_env_reads_claude_settings(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "settings.json").write_text(
        json.dumps({"env": {"ANTHROPIC_MODEL": "deepseek-test", "ANTHROPIC_BASE_URL": "https://x.test"}})
    )
    monkeypatch.setattr("pathlib.Path.home", lambda: home)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    env = doctor._settings_env()
    assert env["ANTHROPIC_MODEL"] == "deepseek-test"
    assert env["ANTHROPIC_BASE_URL"] == "https://x.test"


def test_doctor_run_and_render(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".claude" / "rules").mkdir(parents=True)
    (home / ".claude" / "rules" / "pstack-models.md").write_text("# rules\n")
    (home / ".claude" / "settings.json").write_text(
        json.dumps(
            {
                "env": {
                    "ANTHROPIC_MODEL": "deepseek-v4.1",
                    "ANTHROPIC_AUTH_TOKEN": "tok",
                    "ANTHROPIC_BASE_URL": "https://api.example.test",
                }
            }
        )
    )
    pstack_root = tmp_path / "pstack"
    (pstack_root / "agents").mkdir(parents=True)
    (pstack_root / "agents" / "poteto-agent.md").write_text("model: claude-opus-5-5\n")

    monkeypatch.setattr("pathlib.Path.home", lambda: home)
    monkeypatch.setattr(
        doctor, "_which_version", lambda name, args=None, timeout=30: f"{name} 1.0"
    )
    monkeypatch.setattr(
        claude, "find_pstack", lambda: claude.PstackInstall(root=pstack_root, version="0.1")
    )
    monkeypatch.setattr(
        proc,
        "run",
        lambda argv, **kwargs: proc.ProcResult(
            argv=argv, cwd=None, returncode=0, stdout="29.0", stderr="", duration_s=0.1
        ),
    )
    monkeypatch.setattr("codepilot.docker.image_exists", lambda: True)

    result = doctor.run_doctor(live=False, check_playwright=False)
    assert result["ok"] is True
    text = doctor.render_text(result)
    assert "CodePilot doctor" in text
    assert "pstack-agent-model" in text


def test_doctor_live_ping_cases(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/claude")

    payload_ok = {
        "result": "CODEPILOT_PING_OK",
        "is_error": False,
        "num_turns": 1,
        "modelUsage": {"deepseek": {}},
    }
    monkeypatch.setattr(
        proc,
        "run",
        lambda argv, **kwargs: proc.ProcResult(
            argv=argv,
            cwd=None,
            returncode=0,
            stdout=json.dumps(payload_ok),
            stderr="",
            duration_s=0.5,
        ),
    )
    ok = doctor._live_ping()
    assert ok.status == "pass"

    monkeypatch.setattr(
        proc,
        "run",
        lambda argv, **kwargs: proc.ProcResult(
            argv=argv, cwd=None, returncode=1, stdout="", stderr="", duration_s=1.0, timed_out=True
        ),
    )
    timed_out = doctor._live_ping()
    assert timed_out.status == "fail"
    assert "timed out" in timed_out.detail

    monkeypatch.setattr(
        proc,
        "run",
        lambda argv, **kwargs: proc.ProcResult(
            argv=argv, cwd=None, returncode=0, stdout="not-json", stderr="", duration_s=0.2
        ),
    )
    bad_json = doctor._live_ping()
    assert bad_json.status == "fail"
    assert "not JSON" in bad_json.detail
