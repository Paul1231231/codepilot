from pathlib import Path

from codepilot import worker


def test_worker_has_no_model_override():
    payload = worker.agents_payload(Path("/pstack"))
    definition = payload["codepilot-worker"]
    assert "model" not in definition
    assert "/pstack/docs/harness/claude-code.md" in definition["prompt"]
    assert "/pstack/skills/poteto-mode/SKILL.md" in definition["prompt"]


def test_worker_file_is_written(tmp_path):
    path = worker.write_agents_file(tmp_path / "agents.json", Path("/pstack"))
    assert "codepilot-worker" in path.read_text()