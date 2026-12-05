import json
from pathlib import Path

from codepilot import settings


def test_settings_pin_subagent_model_and_guard(tmp_path):
    path = settings.write_guard_settings(
        tmp_path / "settings.json",
        worktree=tmp_path / "wt",
        state_dir=tmp_path / "state",
        allowed_dirs=(tmp_path / "plugin",),
        subagent_model="deepseek-test",
    )
    data = json.loads(path.read_text())
    assert data["env"]["CODEPILOT_WORKTREE"] == str(tmp_path / "wt")
    assert data["env"]["CLAUDE_CODE_SUBAGENT_MODEL"] == "deepseek-test"
    assert str(tmp_path / "plugin") in data["env"]["CODEPILOT_ALLOWED_DIRS"]
    hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
    assert hook["type"] == "command"
    assert "codepilot.guard" in hook["command"]


def test_settings_omit_subagent_override_when_unknown(tmp_path):
    path = settings.write_guard_settings(
        tmp_path / "settings.json",
        worktree=Path(tmp_path / "wt"),
        state_dir=Path(tmp_path / "state"),
    )
    data = json.loads(path.read_text())
    assert "CLAUDE_CODE_SUBAGENT_MODEL" not in data["env"]