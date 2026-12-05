from pathlib import Path

from codepilot import claude


def test_build_prompt_prefixes_pstack():
    prompt = claude.build_prompt("fix the parser", ["uv run pytest -q"])
    assert prompt.startswith("/pstack:poteto-mode fix the parser")
    assert "`uv run pytest -q`" in prompt
    assert "Do not commit or push" in prompt


def test_build_prompt_without_pstack():
    prompt = claude.build_prompt("fix the parser", [], use_pstack=False)
    assert not prompt.startswith("/pstack:")
    assert "No automated acceptance check" in prompt


def test_build_prompt_respects_explicit_slash_command():
    prompt = claude.build_prompt("/pstack:how does this work", [], extra="be brief")
    assert prompt.startswith("/pstack:how")
    assert "be brief" in prompt


def test_build_argv_includes_guard_and_streaming():
    argv = claude.build_argv(
        "hello",
        claude_bin="/usr/bin/claude",
        model=None,
        max_turns=7,
        add_dirs=(Path("/plugin"),),
        settings=Path("/run/settings.json"),
        agents=Path("/run/agents.json"),
    )
    assert argv[0] == "/usr/bin/claude"
    assert argv[1:3] == ["-p", "hello"]
    assert "--verbose" in argv
    assert "--model" not in argv
    assert argv[argv.index("--max-turns") + 1] == "7"
    assert argv[argv.index("--add-dir") + 1] == "/plugin"
    assert argv[argv.index("--settings") + 1] == "/run/settings.json"
    assert argv[argv.index("--agents") + 1] == "/run/agents.json"


def test_parse_stream_keeps_last_result():
    stdout = "\n".join(
        [
            '{"type":"system","subtype":"init"}',
            "not json",
            '{"type":"result","result":"done","is_error":false}',
            '{"type":"result","result":"final","is_error":false}',
        ]
    )
    events, result = claude.parse_stream(stdout)
    assert len(events) == 3
    assert result is not None
    assert result["result"] == "final"