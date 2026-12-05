from codepilot import report


def sample(status: str = "verified") -> dict:
    return {
        "run_id": "20260101T000000Z-test-abcdef",
        "status": status,
        "task": "fix add",
        "repo": "/repo",
        "worktree": "/wt",
        "branch": "codepilot/x",
        "base": "HEAD",
        "base_head": "abc123",
        "final_head": "def456",
        "created_at": "2026-01-01T00:00:00+00:00",
        "agent": {
            "session_id": "s1",
            "turns": 4,
            "duration_s": 12.5,
            "models": {"deepseek": {}},
            "is_error": False,
            "permission_denials": [],
            "summary": "Changed add to use +.",
        },
        "checks": [
            {
                "name": "unit",
                "command": "pytest -q",
                "passed": True,
                "returncode": 0,
                "duration_s": 1.2,
                "timed_out": False,
                "stdout": "",
                "stderr": "",
            }
        ],
        "diffstat": " calc.py | 2 +-",
        "artifacts": ["/run/report.json"],
        "errors": [],
    }


def test_markdown_reports_evidence_not_claims():
    text = report.render_markdown(sample())
    assert "**Status: VERIFIED**" in text
    assert "| unit | PASS |" in text
    assert "The agent's own summary is a claim" in text
    assert "Changed add to use +." in text


def test_unverified_run_says_so():
    item = sample("unverified")
    item["checks"] = []
    text = report.render_markdown(item)
    assert "No acceptance checks were supplied. This run is unverified." in text


def test_browser_evidence_is_rendered():
    item = sample()
    item["browser"] = {
        "ok": True,
        "url": "http://localhost:3000",
        "steps": [{"action": "click", "ok": True, "detail": "clicked #save"}],
        "screenshots": ["/run/browser/final.png"],
        "console_errors": [],
        "page_errors": [],
        "failure": None,
    }
    text = report.render_markdown(item)
    assert "## Runtime verification" in text
    assert "PASS `click` clicked #save" in text
    assert "/run/browser/final.png" in text