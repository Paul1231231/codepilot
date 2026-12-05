"""Collaborative parallel runs with explicit, non-overlapping file ownership."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from . import evaluation, runner


def validate_ownership(tasks: list[evaluation.Task]) -> None:
    for task in tasks:
        if not task.owns:
            raise ValueError(f"task {task.id!r} has no owned paths")
        for raw in task.owns:
            if not raw.strip():
                raise ValueError(f"task {task.id!r} has an empty owned path")
            path = PurePosixPath(raw)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError(f"task {task.id!r} has invalid owned path {raw!r}")
    for index, left in enumerate(tasks):
        for right in tasks[index + 1 :]:
            for a in left.owns:
                for b in right.owns:
                    pa, pb = PurePosixPath(a), PurePosixPath(b)
                    if pa == pb or pa in pb.parents or pb in pa.parents:
                        raise ValueError(
                            f"overlapping ownership: {left.id!r} owns {a!r}, "
                            f"{right.id!r} owns {b!r}"
                        )


def _run_id(stamp: str, task_id: str) -> str:
    return f"par-{stamp}-{task_id}"


def run_parallel(
    suite_path: str | Path,
    *,
    workers: int = 4,
    output_dir: str | Path,
    strategy: str = "auto",
    isolation: str = "host",
    max_turns: int = 20,
    timeout_s: float = 300,
    execute: Callable[[runner.RunRequest], tuple[int, dict]] | None = None,
    progress: Callable[[dict], None] | None = None,
) -> dict:
    suite = evaluation.load_suite(suite_path)
    validate_ownership(suite.tasks)
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    fixture = evaluation.prepare_fixture(suite.fixture, output / "repo")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    execute = execute or runner.execute
    worker_count = max(1, min(workers, len(suite.tasks)))

    def one(task: evaluation.Task) -> dict:
        request = runner.RunRequest(
            repo=fixture,
            task=task.prompt,
            checks=task.checks,
            strategy=strategy,
            reveal_checks=True,
            isolation=isolation,
            max_turns=max_turns,
            timeout_s=timeout_s,
            worktrees_root=output / "worktrees",
            run_id=_run_id(stamp, task.id),
            browser_spec=task.browser_spec,
            browser_start=task.browser_start,
            browser_url=task.browser_url,
            owned_paths=task.owns,
            extra_allowed_dirs=(suite.oracles_dir,) if suite.oracles_dir else (),
        )
        code, report = execute(request)
        return {
            "task": task.id,
            "owns": list(task.owns),
            "run_id": request.run_id,
            "exit_code": code,
            "report": report,
        }

    started = time.monotonic()
    records: list[dict] = []
    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = {pool.submit(one, task): task for task in suite.tasks}
        for future in as_completed(futures):
            record = future.result()
            records.append(record)
            if progress:
                progress(record)
    wall_s = round(time.monotonic() - started, 1)
    records.sort(key=lambda item: item["task"])

    summary = {
        "suite": suite.name,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "workers": worker_count,
        "wall_s": wall_s,
        "task_count": len(records),
        "all_verified": all(
            (record.get("report") or {}).get("status") == "verified" for record in records
        ),
        "tasks": [
            {
                "task": record["task"],
                "status": (record.get("report") or {}).get("status"),
                "duration_s": ((record.get("report") or {}).get("agent") or {}).get("duration_s"),
                "owned_paths": record["owns"],
                "changed_paths": (record.get("report") or {}).get("changed_paths", []),
                "ownership_violations": (record.get("report") or {}).get(
                    "ownership_violations", []
                ),
                "run_id": record["run_id"],
            }
            for record in records
        ],
    }
    sequential_s = round(
        sum(float(item.get("duration_s") or 0) for item in summary["tasks"]), 1
    )
    summary["sequential_estimate_s"] = sequential_s
    summary["speedup"] = round(sequential_s / wall_s, 2) if wall_s else 0.0

    payload = {
        "suite": suite.name,
        "suite_path": str(suite.path),
        "fixture_source": str(suite.fixture),
        "summary": summary,
        "runs": records,
    }
    (output / "parallel.json").write_text(json.dumps(payload, indent=2) + "\n")
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    (output / "summary.md").write_text(render_summary(summary))
    return summary


def render_summary(summary: dict) -> str:
    lines = [
        f"# Parallel run: {summary['suite']}",
        "",
        f"Workers: {summary['workers']}  |  Tasks: {summary['task_count']}  |  "
        f"Wall: {summary['wall_s']:.1f}s  |  Sequential estimate: "
        f"{summary['sequential_estimate_s']:.1f}s  |  Speedup: {summary['speedup']:.2f}x",
        "",
        "| Task | Status | Time | Owned | Ownership violations |",
        "|---|---|---|---|---|",
    ]
    for item in summary["tasks"]:
        lines.append(
            f"| {item['task']} | {item['status']} | {item.get('duration_s') or 0:.1f}s | "
            f"{', '.join(item['owned_paths'])} | "
            f"{', '.join(item['ownership_violations']) or 'none'} |"
        )
    lines.extend(
        [
            "",
            "Every task ran in its own worktree. Ownership is checked after the agent",
            "stops; out-of-scope changes fail the run instead of being merged silently.",
        ]
    )
    return "\n".join(lines) + "\n"