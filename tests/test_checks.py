from codepilot import checks


def test_parse_check_with_name():
    check = checks.parse_check("unit=uv run pytest -q")
    assert check.name == "unit"
    assert check.command == "uv run pytest -q"


def test_parse_check_without_name():
    check = checks.parse_check("uv run pytest -q")
    assert check.command == "uv run pytest -q"
    assert check.name == "uv run pytest -q"


def test_run_check_captures_failure(tmp_path):
    result = checks.run_check(
        checks.Check(name="fail", command="printf out; printf err >&2; exit 3"),
        str(tmp_path),
    )
    assert not result.passed
    assert result.returncode == 3
    assert result.stdout == "out"
    assert result.stderr == "err"


def test_run_checks_continues_after_failure(tmp_path):
    values = checks.run_checks(
        [
            checks.Check(name="first", command="exit 1"),
            checks.Check(name="second", command="exit 0"),
        ],
        str(tmp_path),
    )
    assert [value.passed for value in values] == [False, True]


def test_check_inherits_path_environment(tmp_path, monkeypatch):
    """Regression for checks running under a login shell and losing PATH."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_python = fake_bin / "python3"
    fake_python.write_text("#!/bin/sh\necho FAKE_PYTHON\n")
    fake_python.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake_bin}:/usr/bin:/bin")
    result = checks.run_check(checks.Check(name="path", command="python3"), str(tmp_path))
    assert result.passed
    assert result.stdout.strip() == "FAKE_PYTHON"
