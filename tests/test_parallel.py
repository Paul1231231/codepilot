import json
import threading
import time

from codepilot import evaluation, parallel


def make_tasks():
    return [
        evaluation.Task(id="a", prompt="a", checks=[], owns=("pkg/a.py",)),
        evaluation.Task(id="b", prompt="b", checks=[], owns=("pkg/b.py",)),
    ]


def test_validate_ownership_accepts_disjoint_paths():
    parallel.validate_ownership(make_tasks())


def test_validate_ownership_rejects_missing_paths():
    tasks = [evaluation.Task(id="a", prompt="a", checks=[], owns=())]
    try:
        parallel.validate_ownership(tasks)
    except ValueError as exc:
        assert "no owned paths" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_validate_ownership_rejects_overlap():
    tasks = [
        evaluation.Task(id="a", prompt="a", checks=[], owns=("pkg",)),
        evaluation.Task(id="b", prompt="b", checks=[], owns=("pkg/b.py",)),
    ]
    try:
        parallel.validate_ownership(tasks)
    except ValueError as exc:
        assert "overlapping ownership" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_validate_ownership_normalizes_trailing_slash():
    tasks = [
        evaluation.Task(id="a", prompt="a", checks=[], owns=("pkg/",)),
        evaluation.Task(id="b", prompt="b", checks=[], owns=("pkg/b.py",)),
    ]
    try:
        parallel.validate_ownership(tasks)
    except ValueError as exc:
        assert "overlapping ownership" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_run_parallel_executes_concurrently_and_summarizes(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "a.py").write_text("a\n")
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "name": "demo",
                "fixture": "fixture",
                "tasks": [
                    {
                        "id": "a",
                        "prompt": "a",
                        "checks": [],
                        "owns": ["pkg/a.py"],
                    },
                    {
                        "id": "b",
                        "prompt": "b",
                        "checks": [],
                        "owns": ["pkg/b.py"],
                    },
                ],
            }
        )
    )
    active = 0
    max_active = 0
    lock = threading.Lock()

    def fake_execute(request):
        nonlocal active, max_active
        with lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.2)
        with lock:
            active -= 1
        return 0, {
            "status": "verified",
            "changed_paths": list(request.owned_paths),
            "ownership_violations": [],
            "agent": {"duration_s": 0.2, "turns": 1},
        }

    summary = parallel.run_parallel(
        suite,
        workers=2,
        output_dir=tmp_path / "out",
        execute=fake_execute,
    )
    assert max_active == 2
    assert summary["all_verified"] is True
    assert summary["task_count"] == 2
    assert summary["speedup"] > 1.0
    assert (tmp_path / "out" / "parallel.json").exists()
    assert (tmp_path / "out" / "summary.md").exists()