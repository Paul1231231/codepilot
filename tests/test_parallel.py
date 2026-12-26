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


def test_parallel_integrate_merges_uncommitted_slices_and_runs_all_checks(tmp_path):
    from codepilot import worktrees

    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "pkg" / "__init__.py").write_text("")
    (fixture / "pkg" / "a.py").write_text("VAL_A = 1\n")
    (fixture / "pkg" / "b.py").write_text("from pkg.a import VAL_A\ndef total(): return VAL_A\n")
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "name": "integrate-demo",
                "fixture": "fixture",
                "tasks": [
                    {
                        "id": "slice-a",
                        "prompt": "update a",
                        "checks": [
                            "python3 -c 'from pkg.a import VAL_A; assert VAL_A == 2'"
                        ],
                        "owns": ["pkg/a.py"],
                    },
                    {
                        "id": "slice-b",
                        "prompt": "update b",
                        "checks": [
                            "python3 -c 'from pkg.b import total; assert total() >= 1'"
                        ],
                        "owns": ["pkg/b.py"],
                    },
                ],
            }
        )
    )

    def fake_execute(request):
        wt_path = request.worktrees_root / request.run_id
        wt = worktrees.create(request.repo, wt_path, request.run_id)
        if "pkg/a.py" in request.owned_paths:
            (wt.path / "pkg" / "a.py").write_text("VAL_A = 2\n")
        else:
            (wt.path / "pkg" / "b.py").write_text(
                "from pkg.a import VAL_A\ndef total(): return VAL_A + 10\n"
            )
        return 0, {
            "status": "verified",
            "worktree": str(wt.path),
            "branch": wt.branch,
            "changed_paths": list(request.owned_paths),
            "ownership_violations": [],
            "agent": {"duration_s": 0.1, "turns": 1},
        }

    summary = parallel.run_parallel(
        suite,
        workers=2,
        output_dir=tmp_path / "out",
        integrate=True,
        execute=fake_execute,
    )
    assert summary["all_verified"] is True
    assert summary["integration"]["ok"] is True
    assert len(summary["integration"]["merged"]) == 2
    assert "Integration: PASS" in (tmp_path / "out" / "summary.md").read_text()


def test_parallel_integrate_detects_cross_slice_regression(tmp_path):
    from codepilot import worktrees

    fixture = tmp_path / "fixture"
    (fixture / "pkg").mkdir(parents=True)
    (fixture / "pkg" / "__init__.py").write_text("")
    (fixture / "pkg" / "a.py").write_text("def greet(): return 'hi'\n")
    (fixture / "pkg" / "b.py").write_text("from pkg.a import greet\ndef run(): return greet()\n")
    suite = tmp_path / "suite.json"
    suite.write_text(
        json.dumps(
            {
                "name": "conflict-demo",
                "fixture": "fixture",
                "tasks": [
                    {
                        "id": "slice-a",
                        "prompt": "rename greet",
                        "checks": [
                            "python3 -c 'from pkg.a import hello; assert hello() == \"hi\"'"
                        ],
                        "owns": ["pkg/a.py"],
                    },
                    {
                        "id": "slice-b",
                        "prompt": "call greet",
                        "checks": ["python3 -c 'from pkg.b import run; assert run() == \"hi\"'"],
                        "owns": ["pkg/b.py"],
                    },
                ],
            }
        )
    )

    def fake_execute(request):
        wt_path = request.worktrees_root / request.run_id
        wt = worktrees.create(request.repo, wt_path, request.run_id)
        if "pkg/a.py" in request.owned_paths:
            (wt.path / "pkg" / "a.py").write_text("def hello(): return 'hi'\n")
        else:
            (wt.path / "pkg" / "b.py").write_text(
                "from pkg.a import greet\ndef run(): return greet()\n"
            )
        return 0, {
            "status": "verified",
            "worktree": str(wt.path),
            "branch": wt.branch,
            "changed_paths": list(request.owned_paths),
            "ownership_violations": [],
            "agent": {"duration_s": 0.1, "turns": 1},
        }

    summary = parallel.run_parallel(
        suite,
        workers=2,
        output_dir=tmp_path / "out",
        integrate=True,
        execute=fake_execute,
    )
    assert summary["all_verified"] is False
    assert summary["integration"]["ok"] is False