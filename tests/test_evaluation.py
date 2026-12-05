import json

from codepilot import evaluation


def make_suite(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "app.py").write_text("value = 1\n")
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "name": "demo",
                "fixture": "fixture",
                "tasks": [
                    {
                        "id": "task-one",
                        "prompt": "fix it",
                        "checks": ["unit=python3 -c 'pass'"],
                    }
                ],
            }
        )
    )
    return suite


def test_load_suite_resolves_fixture_and_checks(tmp_path):
    suite = evaluation.load_suite(make_suite(tmp_path))
    assert suite.name == "demo"
    assert suite.fixture == (tmp_path / "fixture").resolve()
    assert suite.tasks[0].checks[0].name == "unit"


def test_prepare_fixture_makes_a_committed_repo(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "a.txt").write_text("one\n")
    repo = evaluation.prepare_fixture(source, tmp_path / "repo")
    head = evaluation.proc.run(["git", "rev-parse", "HEAD"], cwd=repo)
    assert head.ok
    assert (repo / "a.txt").read_text() == "one\n"


def test_run_suite_collects_arms_and_summarizes(tmp_path):
    suite = make_suite(tmp_path)
    seen = []

    def fake_execute(request):
        seen.append(request)
        return 0, {
            "status": "verified",
            "agent": {
                "duration_s": 2.0,
                "turns": 4,
                "cost_usd": 0.05,
                "permission_denials": [],
            },
            "checks": [{"name": "unit", "passed": True}],
        }

    summary = evaluation.run_suite(
        suite,
        arm_keys=["A", "C"],
        output_dir=tmp_path / "out",
        execute=fake_execute,
    )
    assert len(seen) == 2
    assert seen[0].use_pstack is False
    assert seen[0].reveal_checks is False
    assert seen[1].use_pstack is True
    assert seen[1].reveal_checks is True
    assert summary["runs"] == 2
    assert {arm["arm"]: arm["verified"] for arm in summary["arms"]} == {"A": 1, "C": 1}
    assert (tmp_path / "out" / "results.json").exists()
    assert (tmp_path / "out" / "summary.md").exists()


def test_summary_counts_failures(tmp_path):
    runs = [
        {
            "arm": "A",
            "task": "x",
            "report": {
                "status": "failed",
                "agent": {"duration_s": 1, "turns": 1, "cost_usd": 0},
            },
        },
        {
            "arm": "A",
            "task": "y",
            "report": {
                "status": "agent_error",
                "agent": {"duration_s": 3, "turns": 2, "cost_usd": 0},
            },
        },
    ]
    summary = evaluation.summarize(runs, "demo")
    arm = summary["arms"][0]
    assert arm["failed"] == 1
    assert arm["agent_error"] == 1
    assert arm["success_rate"] == 0.0
    assert arm["avg_duration_s"] == 2.0