from pathlib import Path

from codepilot import incidents


def failed_report() -> dict:
    return {
        "run_id": "run-1",
        "status": "failed",
        "task": "fix add",
        "checks": [
            {
                "name": "unit",
                "passed": False,
                "stderr": "AssertionError: -1 != 5",
                "stdout": "",
            }
        ],
        "errors": [],
        "agent": {"permission_denials": []},
    }


def test_classify_failed_check_as_agent_test():
    category, fix_type, _ = incidents.classify(failed_report())
    assert category == "agent"
    assert fix_type == "test"


def test_classify_permission_denial_as_harness():
    report = failed_report()
    report["agent"]["permission_denials"] = [{"tool_name": "Bash"}]
    assert incidents.classify(report)[:2] == ("harness", "check")


def test_classify_wrong_interpreter_as_environment():
    report = failed_report()
    report["checks"][0]["stderr"] = (
        "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework/"
        "Versions/3.9/lib/python3.9/runpy.py"
    )
    category, fix_type, suggestion = incidents.classify(report)
    assert category == "environment"
    assert fix_type == "architecture"
    assert "interpreter" in suggestion


def test_draft_from_report_keeps_failure_evidence():
    draft = incidents.draft_from_report(failed_report())
    assert draft.status == "open"
    assert draft.source_run == "run-1"
    assert any("AssertionError" in item for item in draft.evidence)


def test_save_load_and_next_id(tmp_path):
    draft = incidents.draft_from_report(failed_report())
    draft.id = incidents.next_id(tmp_path)
    assert draft.id == "INC-0001"
    path = incidents.save(draft, tmp_path)
    assert path.exists()
    loaded = incidents.load(path)
    assert loaded.id == "INC-0001"
    draft.id = "INC-0002"
    incidents.save(draft, tmp_path)
    assert incidents.next_id(tmp_path) == "INC-0003"
    assert len(incidents.load_all(tmp_path)) == 2


def test_verify_marks_pass_and_fail(tmp_path):
    passing = incidents.Incident(
        id="INC-0001",
        title="pass",
        discovered_at="now",
        category="harness",
        root_cause="x",
        fix_type="check",
        fix="x",
        regression_command="true",
    )
    incidents.verify(passing, cwd=tmp_path)
    assert passing.status == "verified"
    assert passing.verified_at

    failing = incidents.Incident(
        id="INC-0002",
        title="fail",
        discovered_at="now",
        category="harness",
        root_cause="x",
        fix_type="check",
        fix="x",
        regression_command="exit 7",
    )
    incidents.verify(failing, cwd=Path(tmp_path))
    assert failing.status == "open"
    assert "FAILED (7)" in failing.evidence[-1]