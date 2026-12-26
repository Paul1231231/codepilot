"""End-to-end run orchestration: worktree, agent, checks, evidence."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import browser as browser_mod
from . import checks as checks_mod
from . import claude, docker, incidents, report, settings, strategy, worker, worktrees
from .config import Paths, make_run_id

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_UNVERIFIED = 2
EXIT_CONFIG = 3

PROFILES: dict[str, tuple[str, ...]] = {
    "full": ("Read", "Glob", "Grep", "Edit", "Write", "Bash", "Agent"),
    "no-agent": ("Read", "Glob", "Grep", "Edit", "Write", "Bash"),
    "read-only": ("Read", "Glob", "Grep", "Bash"),
}


class ConfigError(RuntimeError):
    pass


@dataclass
class RunRequest:
    repo: Path
    task: str
    checks: list[checks_mod.Check] = field(default_factory=list)
    base: str = "HEAD"
    model: str | None = None
    max_turns: int = 40
    timeout_s: float = 3600
    worktrees_root: Path | None = None
    profile: str = "full"
    use_pstack: bool = True
    strategy: str = "manual"
    isolation: str = "host"
    browser_spec: Path | None = None
    browser_start: str | None = None
    browser_url: str | None = None
    owned_paths: tuple[str, ...] = ()
    reveal_checks: bool = True
    extra_allowed_dirs: tuple[Path, ...] = ()
    keep_worktree: bool = True
    dry_run: bool = False
    extra_prompt: str = ""
    run_id: str | None = None


def _add_dirs(
    pstack: claude.PstackInstall | None, extra: tuple[Path, ...] = ()
) -> tuple[Path, ...]:
    dirs: list[Path] = []
    if pstack:
        dirs.append(pstack.root)
    rules = Path.home() / ".claude" / "rules"
    if rules.exists():
        dirs.append(rules)
    dirs.extend(path for path in extra if path.exists())
    return tuple(dirs)


def _use_pstack(request: RunRequest) -> bool:
    if request.strategy == "manual":
        return request.use_pstack
    if request.strategy == "lean":
        return False
    if request.strategy == "pstack":
        return True
    if request.strategy == "auto":
        return strategy.choose(
            request.task, [check.command for check in request.checks]
        ) == "pstack"
    raise ConfigError(f"unknown strategy: {request.strategy}")


def plan(request: RunRequest) -> dict:
    repo = worktrees.toplevel(request.repo)
    paths = Paths.discover(repo, request.worktrees_root)
    use_pstack = _use_pstack(request)
    pstack = claude.find_pstack() if use_pstack else None
    if use_pstack and pstack is None:
        raise ConfigError("PStack plugin not found; install it or pass --no-pstack")
    if request.profile not in PROFILES:
        raise ConfigError(f"unknown profile: {request.profile}")
    if request.isolation not in {"host", "docker"}:
        raise ConfigError(f"unknown isolation mode: {request.isolation}")
    if request.isolation == "docker" and not docker.available():
        raise ConfigError("docker isolation requested but the Docker daemon is unreachable")
    browser_spec_path: Path | None = None
    if request.browser_spec is not None:
        browser_spec_path = Path(request.browser_spec).expanduser().resolve()
        if not browser_spec_path.is_file():
            raise ConfigError(f"browser spec not found: {browser_spec_path}")
    run_id = request.run_id or make_run_id(request.task)
    worktree_path = paths.worktrees_root / run_id
    run_dir = paths.run_dir(run_id)
    prompt = claude.build_prompt(
        request.task,
        [check.command for check in request.checks],
        use_pstack=use_pstack,
        checks_revealed=request.reveal_checks,
        owned_paths=request.owned_paths,
        extra=request.extra_prompt,
    )
    agents_path = run_dir / "agents.json" if pstack else None
    subagent_model = request.model or os.environ.get("ANTHROPIC_MODEL")
    if request.isolation == "host":
        argv = claude.build_argv(
            prompt,
            model=request.model,
            max_turns=request.max_turns,
            allowed_tools=PROFILES[request.profile],
            add_dirs=_add_dirs(pstack, request.extra_allowed_dirs),
            settings=run_dir / "settings.json",
            agents=agents_path,
        )
    else:
        argv = docker.build_argv(
            prompt,
            worktree=worktree_path,
            run_dir=run_dir,
            pstack_root=pstack.root if pstack else None,
            run_id=run_id,
            model=request.model,
            max_turns=request.max_turns,
            allowed_tools=PROFILES[request.profile],
            subagent_model=subagent_model,
            write_files=False,
        )
    return {
        "run_id": run_id,
        "repo": str(repo),
        "worktree": str(worktree_path),
        "run_dir": str(run_dir),
        "branch": f"codepilot/{run_id}",
        "base": request.base,
        "pstack": {"version": pstack.version, "root": str(pstack.root)} if pstack else None,
        "prompt": prompt,
        "argv": argv,
        "checks": [check.as_dict() for check in request.checks],
        "profile": request.profile,
        "strategy": request.strategy,
        "use_pstack": use_pstack,
        "isolation": request.isolation,
        "owned_paths": list(request.owned_paths),
        "browser_spec": str(browser_spec_path) if browser_spec_path else None,
        "model": request.model or "inherit-parent",
    }


def _update_manifest(run_dir: Path, manifest: dict) -> None:
    manifest["updated_at"] = report.now()
    report.write_json(run_dir / "run.json", manifest)


def execute(request: RunRequest) -> tuple[int, dict]:
    """Run one task. Returns an exit code and the report dictionary."""
    try:
        planned = plan(request)
    except (ConfigError, ValueError) as exc:
        return EXIT_CONFIG, {"status": "config_error", "error": str(exc)}

    if request.dry_run:
        return EXIT_OK, {"status": "planned", **planned}

    paths = Paths.discover(Path(planned["repo"]), request.worktrees_root)
    parent_dirty = worktrees.is_dirty(paths.repo)
    paths.ensure()
    run_id = planned["run_id"]
    run_dir = paths.run_dir(run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    worktree_path = Path(planned["worktree"])

    use_pstack = bool(planned["use_pstack"])
    manifest: dict = {
        "run_id": run_id,
        "task": request.task,
        "repo": planned["repo"],
        "worktree": str(worktree_path),
        "branch": planned["branch"],
        "base": request.base,
        "status": "starting",
        "created_at": report.now(),
        "pstack": planned["pstack"],
        "model": planned["model"],
        "profile": request.profile,
        "strategy": request.strategy,
        "use_pstack": use_pstack,
        "isolation": request.isolation,
        "checks": [check.as_dict() for check in request.checks],
        "browser_spec": planned["browser_spec"],
        "browser_start": request.browser_start,
        "browser_url": request.browser_url,
        "errors": [],
    }
    _update_manifest(run_dir, manifest)

    try:
        base_head = worktrees.head(paths.repo)
        manifest["base_head"] = base_head
        if parent_dirty:
            manifest["errors"].append(
                "parent checkout has uncommitted changes; the worktree starts from the "
                "committed base only"
            )
        worktree = worktrees.create(
            paths.repo, worktree_path, run_id, base=request.base, branch=planned["branch"]
        )
    except Exception as exc:  # noqa: BLE001 - surfaced in the evidence report
        manifest["status"] = "config_error"
        manifest["errors"].append(f"worktree creation failed: {exc}")
        _update_manifest(run_dir, manifest)
        return EXIT_CONFIG, manifest

    manifest["worktree"] = str(worktree.path)
    manifest["worktree_head"] = worktree.head
    manifest["status"] = "running"
    _update_manifest(run_dir, manifest)

    pstack = claude.find_pstack() if use_pstack else None
    if use_pstack and pstack is None:
        manifest["status"] = "config_error"
        manifest["errors"].append("PStack disappeared after planning")
        _update_manifest(run_dir, manifest)
        return EXIT_CONFIG, manifest

    allowed_dirs = _add_dirs(pstack, request.extra_allowed_dirs)
    subagent_model = request.model or os.environ.get("ANTHROPIC_MODEL")
    prompt = planned["prompt"]
    if request.isolation == "host":
        settings_path = settings.write_guard_settings(
            run_dir / "settings.json",
            worktree=worktree.path,
            state_dir=paths.state_dir,
            allowed_dirs=allowed_dirs,
            subagent_model=subagent_model,
        )
        manifest["guard_settings"] = str(settings_path)

        agents_path = (
            worker.write_agents_file(run_dir / "agents.json", pstack.root) if pstack else None
        )
        if agents_path:
            manifest["agents"] = str(agents_path)

        argv = claude.build_argv(
            prompt,
            model=request.model,
            max_turns=request.max_turns,
            allowed_tools=PROFILES[request.profile],
            add_dirs=allowed_dirs,
            settings=settings_path,
            agents=agents_path,
        )
    else:
        settings_path = None
        agents_path = None
        argv = docker.build_argv(
            prompt,
            worktree=worktree.path,
            run_dir=run_dir,
            pstack_root=pstack.root if pstack else None,
            run_id=run_id,
            model=request.model,
            max_turns=request.max_turns,
            allowed_tools=PROFILES[request.profile],
            subagent_model=subagent_model,
        )
        manifest["docker_image"] = docker.IMAGE
    manifest["prompt"] = prompt
    manifest["argv"] = argv
    _update_manifest(run_dir, manifest)

    claude_run: claude.ClaudeRun | None = None
    try:
        if request.isolation == "docker":
            claude_run = docker.run_claude(
                prompt,
                worktree=worktree.path,
                run_dir=run_dir,
                pstack_root=pstack.root if pstack else None,
                run_id=run_id,
                timeout=request.timeout_s,
                model=request.model,
                max_turns=request.max_turns,
                allowed_tools=PROFILES[request.profile],
                subagent_model=subagent_model,
                raw_stdout=run_dir / "agent.stdout.jsonl",
                raw_stderr=run_dir / "agent.stderr.log",
            )
        else:
            claude_run = claude.run_headless(
                prompt,
                cwd=worktree.path,
                timeout=request.timeout_s,
                model=request.model,
                max_turns=request.max_turns,
                allowed_tools=PROFILES[request.profile],
                add_dirs=allowed_dirs,
                settings=settings_path,
                agents=agents_path,
                raw_stdout=run_dir / "agent.stdout.jsonl",
                raw_stderr=run_dir / "agent.stderr.log",
            )
    except claude.ClaudeUnavailable as exc:
        manifest["status"] = "config_error"
        manifest["errors"].append(str(exc))
    except Exception as exc:  # noqa: BLE001
        manifest["status"] = "config_error"
        manifest["errors"].append(f"agent launch failed: {exc}")

    if claude_run is not None and claude_run.result is not None:
        report.write_json(run_dir / "agent.result.json", claude_run.result)

    check_results: list[checks_mod.CheckResult] = []
    browser_result: dict | None = None
    if claude_run is not None:
        check_results = (
            docker.run_checks(request.checks, worktree.path)
            if request.isolation == "docker"
            else checks_mod.run_checks(request.checks, str(worktree.path))
        )
        for check_result in check_results:
            report.write_json(
                run_dir / f"check-{check_result.name.replace('/', '_')}.json",
                check_result.as_dict(),
            )

        if planned["browser_spec"]:
            try:
                source = json.loads(Path(planned["browser_spec"]).read_text())
                browser_result = browser_mod.run(
                    source,
                    cwd=worktree.path,
                    artifact_dir=run_dir / "browser",
                    start_command=request.browser_start,
                    url=request.browser_url,
                    timeout=180,
                )
            except Exception as exc:  # noqa: BLE001 - recorded as failed evidence
                browser_result = {
                    "ok": False,
                    "failure": str(exc),
                    "steps": [],
                    "screenshots": [],
                    "console_errors": [],
                    "page_errors": [],
                }
            report.write_json(run_dir / "browser" / "result.json", browser_result)

    diffstat = worktrees.diff_stat(worktree.path, base_head)
    (run_dir / "changes.diff").write_text(worktrees.diff(worktree.path, base_head))
    final_head = worktrees.head(worktree.path)
    changed = worktrees.changed_paths(worktree.path, base_head)
    violations = worktrees.ownership_violations(changed, request.owned_paths)
    if violations:
        manifest["errors"].append(
            "changes outside owned paths: " + ", ".join(sorted(violations))
        )

    agent_info = {
        "session_id": claude_run.session_id if claude_run else None,
        "turns": claude_run.turns if claude_run else 0,
        "duration_s": claude_run.proc.duration_s if claude_run else 0.0,
        "cost_usd": claude_run.cost_usd if claude_run else 0.0,
        "timed_out": claude_run.proc.timed_out if claude_run else False,
        "is_error": claude_run.is_error if claude_run else True,
        "models": claude_run.models if claude_run else {},
        "permission_denials": claude_run.permission_denials if claude_run else [],
        "subagents": (
            (claude_run.result or {}).get("subagent_stats", {}) if claude_run else {}
        ),
        "summary": claude_run.text if claude_run else "",
    }

    if claude_run is None:
        status = "config_error"
    elif claude_run.proc.timed_out:
        status = "timeout"
    elif claude_run.is_error:
        status = "agent_error"
    elif violations:
        status = "ownership_violation"
    else:
        checks_ok = all(result.passed for result in check_results)
        browser_ok = browser_result is None or bool(browser_result.get("ok"))
        has_evidence = bool(request.checks) or browser_result is not None
        if not has_evidence:
            status = "unverified"
        elif checks_ok and browser_ok:
            status = "verified"
        else:
            status = "failed"

    artifacts = [
        str(run_dir / "run.json"),
        str(run_dir / "report.md"),
        str(run_dir / "changes.diff"),
        str(run_dir / "agent.stdout.jsonl"),
        str(run_dir / "agent.stderr.log"),
    ]
    if (run_dir / "agents.json").exists():
        artifacts.append(str(run_dir / "agents.json"))
    if (run_dir / "settings.json").exists():
        artifacts.append(str(run_dir / "settings.json"))
    if (run_dir / "docker" / "settings.json").exists():
        artifacts.append(str(run_dir / "docker" / "settings.json"))
    if (run_dir / "browser" / "result.json").exists():
        artifacts.append(str(run_dir / "browser" / "result.json"))
    if (run_dir / "agent.result.json").exists():
        artifacts.append(str(run_dir / "agent.result.json"))

    result = {
        "run_id": run_id,
        "status": status,
        "task": request.task,
        "repo": planned["repo"],
        "worktree": str(worktree.path),
        "branch": planned["branch"],
        "base": request.base,
        "base_head": base_head,
        "final_head": final_head,
        "created_at": manifest["created_at"],
        "updated_at": report.now(),
        "pstack": planned["pstack"],
        "model": planned["model"],
        "profile": request.profile,
        "strategy": request.strategy,
        "use_pstack": use_pstack,
        "isolation": request.isolation,
        "docker_image": docker.IMAGE if request.isolation == "docker" else None,
        "check_environment": "docker" if request.isolation == "docker" else "host",
        "owned_paths": list(request.owned_paths),
        "changed_paths": changed,
        "ownership_violations": violations,
        "checks": [result.as_dict() for result in check_results],
        "browser": browser_result,
        "browser_spec": planned["browser_spec"],
        "agent": agent_info,
        "diffstat": diffstat,
        "artifacts": artifacts,
        "errors": manifest["errors"],
    }
    if status != "verified":
        draft = incidents.draft_from_report(result)
        incident_path = run_dir / "incident.json"
        report.write_json(incident_path, draft.as_dict())
        result["incident"] = str(incident_path)
        artifacts.append(str(incident_path))
    report.write_json(run_dir / "report.json", result)
    (run_dir / "report.md").write_text(report.render_markdown(result))

    manifest["status"] = status
    manifest["final_head"] = final_head
    manifest["report"] = str(run_dir / "report.md")
    _update_manifest(run_dir, manifest)

    if not request.keep_worktree and status == "verified":
        worktrees.remove(paths.repo, worktree.path)

    exit_codes = {
        "verified": EXIT_OK,
        "planned": EXIT_OK,
        "unverified": EXIT_UNVERIFIED,
        "failed": EXIT_FAILED,
        "agent_error": EXIT_FAILED,
        "ownership_violation": EXIT_FAILED,
        "timeout": EXIT_FAILED,
        "config_error": EXIT_CONFIG,
    }
    return exit_codes.get(status, EXIT_FAILED), result


def list_runs(repo: Path, worktrees_root: Path | None = None) -> list[dict]:
    paths = Paths.discover(worktrees.toplevel(repo), worktrees_root)
    if not paths.runs_dir.exists():
        return []
    runs = []
    for manifest_path in sorted(paths.runs_dir.glob("*/run.json"), reverse=True):
        try:
            runs.append(json.loads(manifest_path.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    return runs


def show_run(repo: Path, run_id: str, worktrees_root: Path | None = None) -> dict:
    paths = Paths.discover(worktrees.toplevel(repo), worktrees_root)
    report_path = paths.run_dir(run_id) / "report.json"
    if not report_path.exists():
        raise FileNotFoundError(f"no report for run {run_id}")
    return json.loads(report_path.read_text())


def claude_available() -> bool:
    return shutil.which("claude") is not None


def reverify(
    repo: Path,
    run_id: str,
    *,
    override_checks: list[checks_mod.Check] | None = None,
    worktrees_root: Path | None = None,
) -> tuple[int, dict]:
    """Re-run acceptance checks against an existing run's worktree."""
    paths = Paths.discover(worktrees.toplevel(repo), worktrees_root)
    run_dir = paths.run_dir(run_id)
    manifest_path = run_dir / "run.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"no run manifest for {run_id}")
    manifest = json.loads(manifest_path.read_text())
    worktree = Path(manifest.get("worktree", ""))
    if not worktree.exists():
        raise FileNotFoundError(f"worktree is gone: {worktree}")

    if override_checks:
        selected = override_checks
    else:
        selected = [
            checks_mod.Check(
                name=item["name"],
                command=item["command"],
                timeout_s=float(item.get("timeout_s", 900)),
            )
            for item in manifest.get("checks", [])
        ]

    results = (
        docker.run_checks(selected, worktree)
        if manifest.get("isolation") == "docker"
        else checks_mod.run_checks(selected, str(worktree))
    )
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    browser_result: dict | None = None
    browser_spec = manifest.get("browser_spec")
    if browser_spec and not override_checks:
        try:
            source = json.loads(Path(browser_spec).read_text())
            browser_result = browser_mod.run(
                source,
                cwd=worktree,
                artifact_dir=run_dir / f"reverify-browser-{stamp}",
                start_command=manifest.get("browser_start"),
                url=manifest.get("browser_url"),
                timeout=180,
            )
        except Exception as exc:  # noqa: BLE001
            browser_result = {"ok": False, "failure": str(exc)}

    checks_ok = all(item.passed for item in results)
    browser_ok = browser_result is None or bool(browser_result.get("ok"))
    has_evidence = bool(results) or browser_result is not None
    entry = {
        "verified_at": report.now(),
        "passed": has_evidence and checks_ok and browser_ok,
        "checks": [item.as_dict() for item in results],
        "browser": browser_result,
    }
    report.write_json(run_dir / f"reverify-{stamp}.json", entry)

    report_path = run_dir / "report.json"
    if report_path.exists():
        data = json.loads(report_path.read_text())
        data.setdefault("reverifications", []).append(entry)
        report.write_json(report_path, data)
        (run_dir / "report.md").write_text(report.render_markdown(data))

    entry["run_id"] = run_id
    entry["worktree"] = str(worktree)
    return (0 if entry["passed"] else 1), entry