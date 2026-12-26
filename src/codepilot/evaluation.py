"""Repeatable benchmark runner for single-agent arms."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import checks as checks_mod
from . import proc, runner, worktrees


@dataclass(frozen=True)
class Task:
    id: str
    prompt: str
    checks: list[checks_mod.Check]
    browser_spec: Path | None = None
    browser_start: str | None = None
    browser_url: str | None = None
    owns: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "prompt": self.prompt,
            "checks": [check.as_dict() for check in self.checks],
            "browser_spec": str(self.browser_spec) if self.browser_spec else None,
            "owns": list(self.owns),
        }


@dataclass(frozen=True)
class Arm:
    key: str
    label: str
    use_pstack: bool
    reveal_checks: bool
    strategy: str = "manual"


ARMS: dict[str, Arm] = {
    "A": Arm("A", "Claude Code + DeepSeek", use_pstack=False, reveal_checks=False, strategy="lean"),
    "A2": Arm(
        "A2",
        "DeepSeek + orchestrator verification",
        use_pstack=False,
        reveal_checks=True,
        strategy="lean",
    ),
    "B": Arm(
        "B",
        "Claude Code + DeepSeek + PStack",
        use_pstack=True,
        reveal_checks=False,
        strategy="pstack",
    ),
    "C": Arm(
        "C",
        "PStack + orchestrator verification",
        use_pstack=True,
        reveal_checks=True,
        strategy="pstack",
    ),
    "AUTO": Arm(
        "AUTO",
        "Adaptive strategy + verification",
        use_pstack=True,
        reveal_checks=True,
        strategy="auto",
    ),
}


@dataclass
class Suite:
    name: str
    fixture: Path
    tasks: list[Task]
    path: Path
    oracles_dir: Path | None = None
    raw: dict = field(default_factory=dict)


def load_suite(path: str | Path) -> Suite:
    suite_path = Path(path).expanduser().resolve()
    data = json.loads(suite_path.read_text())
    base = suite_path.parent
    fixture = Path(data.get("fixture", "")).expanduser()
    if not fixture.is_absolute():
        fixture = (base / fixture).resolve()
    if not fixture.is_dir():
        raise ValueError(f"fixture directory not found: {fixture}")
    oracles_dir = None
    oracles_raw = data.get("oracles")
    if oracles_raw:
        oracles_dir = Path(oracles_raw).expanduser()
        if not oracles_dir.is_absolute():
            oracles_dir = (base / oracles_dir).resolve()
    tasks = []
    for item in data.get("tasks", []):
        check_list = item.get("checks", [])
        if isinstance(check_list, str):
            check_list = [check_list]
        if oracles_dir:
            check_list = [
                str(raw).replace("{oracles}", str(oracles_dir)) for raw in check_list
            ]
        browser = item.get("browser_spec")
        browser_path = None
        if browser:
            browser_path = Path(browser).expanduser()
            if not browser_path.is_absolute():
                browser_path = (base / browser_path).resolve()
        tasks.append(
            Task(
                id=str(item["id"]),
                prompt=str(item["prompt"]),
                checks=[checks_mod.parse_check(raw) for raw in check_list],
                browser_spec=browser_path,
                browser_start=item.get("browser_start"),
                browser_url=item.get("browser_url"),
                owns=tuple(item.get("owns", [])),
            )
        )
    if not tasks:
        raise ValueError(f"suite has no tasks: {suite_path}")
    return Suite(
        name=str(data.get("name", suite_path.stem)),
        fixture=fixture,
        tasks=tasks,
        path=suite_path,
        oracles_dir=oracles_dir,
        raw=data,
    )


def prepare_fixture(source: Path, destination: Path) -> Path:
    """Copy a plain fixture tree into a fresh git repo so runs get worktrees."""
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns(".git", "__pycache__", ".codepilot", "node_modules"),
    )
    for argv in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "codepilot-eval@example.invalid"],
        ["git", "config", "user.name", "CodePilot Eval"],
        ["git", "add", "."],
        ["git", "commit", "-qm", "eval fixture"],
    ):
        result = proc.run(argv, cwd=destination, timeout=120)
        if not result.ok:
            raise RuntimeError(f"{' '.join(argv)} failed: {result.stderr.strip()}")
    return destination


def _run_id(stamp: str, arm: str, task: str, repetition: int) -> str:
    return f"eval-{stamp}-{arm}-{task}-r{repetition}"


def run_suite(
    suite_path: str | Path,
    *,
    arm_keys: list[str],
    output_dir: str | Path,
    repetitions: int = 1,
    isolation: str = "host",
    max_turns: int = 20,
    timeout_s: float = 300,
    execute: Callable[[runner.RunRequest], tuple[int, dict]] | None = None,
    progress: Callable[[dict], None] | None = None,
) -> dict:
    suite = load_suite(suite_path)
    unknown = [key for key in arm_keys if key not in ARMS]
    if unknown:
        raise ValueError(f"unknown arms: {', '.join(unknown)}")
    output = Path(output_dir).expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    fixture = prepare_fixture(suite.fixture, output / "repo")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    execute = execute or runner.execute

    runs: list[dict] = []
    for key in arm_keys:
        arm = ARMS[key]
        for task in suite.tasks:
            for repetition in range(repetitions):
                run_id = _run_id(stamp, arm.key, task.id, repetition)
                request = runner.RunRequest(
                    repo=fixture,
                    task=task.prompt,
                    checks=task.checks,
                    use_pstack=arm.use_pstack,
                    strategy=arm.strategy,
                    reveal_checks=arm.reveal_checks,
                    isolation=isolation,
                    max_turns=max_turns,
                    timeout_s=timeout_s,
                    worktrees_root=output / "worktrees",
                    run_id=run_id,
                    browser_spec=task.browser_spec,
                    browser_start=task.browser_start,
                    browser_url=task.browser_url,
                    extra_allowed_dirs=(suite.oracles_dir,) if suite.oracles_dir else (),
                )
                code, report = execute(request)
                record = {
                    "arm": arm.key,
                    "arm_label": arm.label,
                    "task": task.id,
                    "repetition": repetition,
                    "run_id": run_id,
                    "exit_code": code,
                    "report": report,
                }
                runs.append(record)
                if progress:
                    progress(record)
                _write_results(output, suite, runs)

    summary = summarize(runs, suite.name)
    _write_results(output, suite, runs, summary)
    return summary


def summarize(runs: list[dict], suite_name: str) -> dict:
    arms: dict[str, dict] = {}
    for run in runs:
        key = run["arm"]
        arm = arms.setdefault(
            key,
            {
                "arm": key,
                "label": run.get("arm_label", key),
                "runs": 0,
                "verified": 0,
                "failed": 0,
                "unverified": 0,
                "agent_error": 0,
                "ownership_violation": 0,
                "config_error": 0,
                "timeout": 0,
                "duration_s": 0.0,
                "cost_usd": 0.0,
                "turns": 0,
                "denials": 0,
            },
        )
        report = run.get("report") or {}
        status = report.get("status", "config_error")
        arm["runs"] += 1
        if status in arm:
            arm[status] += 1
        else:
            arm["failed"] += 1
        agent = report.get("agent") or {}
        arm["duration_s"] += float(agent.get("duration_s", 0.0) or 0.0)
        arm["cost_usd"] += float(agent.get("cost_usd", 0.0) or 0.0)
        arm["turns"] += int(agent.get("turns", 0) or 0)
        arm["denials"] += len(agent.get("permission_denials", []) or [])

    for arm in arms.values():
        runs_count = arm["runs"] or 1
        arm["success_rate"] = round(arm["verified"] / runs_count, 3)
        arm["first_pass_rate"] = arm["success_rate"]
        arm["avg_duration_s"] = round(arm["duration_s"] / runs_count, 1)
        arm["avg_turns"] = round(arm["turns"] / runs_count, 1)
        arm["cost_usd"] = round(arm["cost_usd"], 4)

    return {
        "suite": suite_name,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs": len(runs),
        "arms": list(arms.values()),
        "details": [
            {
                "arm": run["arm"],
                "task": run["task"],
                "status": (run.get("report") or {}).get("status"),
                "run_id": run.get("run_id"),
                "duration_s": ((run.get("report") or {}).get("agent") or {}).get("duration_s"),
                "turns": ((run.get("report") or {}).get("agent") or {}).get("turns"),
            }
            for run in runs
        ],
    }


def render_summary(summary: dict) -> str:
    lines = [
        f"# Evaluation: {summary['suite']}",
        "",
        f"Generated: {summary['generated_at']}  |  Runs: {summary['runs']}",
        "",
        "| Arm | Runs | Verified | Success | First pass | Avg time | Avg turns | Cost |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for arm in summary["arms"]:
        lines.append(
            f"| {arm['arm']} {arm['label']} | {arm['runs']} | {arm['verified']} | "
            f"{arm['success_rate']:.0%} | {arm['first_pass_rate']:.0%} | "
            f"{arm['avg_duration_s']:.1f}s | {arm['avg_turns']:.1f} | "
            f"${arm['cost_usd']:.3f} |"
        )
    lines.extend(
        [
            "",
            "## Runs",
            "",
            "| Arm | Task | Status | Time | Turns |",
            "|---|---|---|---|---|",
        ]
    )
    for item in summary["details"]:
        lines.append(
            f"| {item['arm']} | {item['task']} | {item['status']} | "
            f"{item.get('duration_s') or 0:.1f}s | {item.get('turns') or 0} |"
        )
    lines.extend(
        [
            "",
            "First-pass and success are identical until a repair loop exists.",
            "No human intervention was needed to produce these rows.",
        ]
    )
    return "\n".join(lines) + "\n"


def _write_results(
    output: Path,
    suite: Suite,
    runs: list[dict],
    summary: dict | None = None,
) -> None:
    payload = {
        "suite": suite.name,
        "suite_path": str(suite.path),
        "fixture_source": str(suite.fixture),
        "arms": {key: asdict(value) for key, value in ARMS.items()},
        "runs": runs,
        "summary": summary,
    }
    (output / "results.json").write_text(json.dumps(payload, indent=2) + "\n")
    if summary:
        (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        (output / "summary.md").write_text(render_summary(summary))


def cleanup_worktrees(repo: Path) -> None:
    for entry in worktrees.list_worktrees(repo):
        if entry.get("branch", "").startswith("refs/heads/codepilot/eval-"):
            worktrees.remove(repo, entry["worktree"], force=True)