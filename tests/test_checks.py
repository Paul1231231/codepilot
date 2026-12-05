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