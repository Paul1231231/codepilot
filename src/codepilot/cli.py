"""Command line interface."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from . import (
    __version__,
    browser,
    docker,
    doctor,
    evaluation,
    incidents,
    parallel,
    pr,
    report,
    runner,
    worktrees,
)
from . import checks as checks_mod
from .config import Paths


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codepilot",
        description="Verified autonomous engineering runs on Claude Code + DeepSeek + PStack.",
    )
    parser.add_argument("--version", action="version", version=f"codepilot {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_doctor = sub.add_parser("doctor", help="check the local agent environment")
    p_doctor.add_argument("--live", action="store_true", help="call the model endpoint")
    p_doctor.add_argument("--json", action="store_true", help="machine-readable output")

    p_run = sub.add_parser("run", help="run one task in an isolated worktree")
    p_run.add_argument("--repo", default=".", help="target git repository")
    p_run.add_argument("--task", help="task brief")
    p_run.add_argument("--brief-file", help="read the task brief from a file")
    p_run.add_argument(
        "--check",
        action="append",
        default=[],
        metavar="[NAME=]COMMAND",
        help="acceptance check; repeatable. Without one the run is unverified.",
    )
    p_run.add_argument("--base", default="HEAD", help="base ref (default HEAD)")
    p_run.add_argument("--model", help="model override; default inherits DeepSeek parent")
    p_run.add_argument("--max-turns", type=int, default=40)
    p_run.add_argument("--timeout", type=float, default=3600, help="agent timeout in seconds")
    p_run.add_argument("--profile", choices=sorted(runner.PROFILES), default="full")
    p_run.add_argument(
        "--strategy",
        choices=["auto", "lean", "pstack"],
        default="auto",
        help="auto uses lean for explicit small tasks and PStack for judgment work",
    )
    p_run.add_argument("--no-pstack", action="store_true", help="plain Claude run (eval arm A)")
    p_run.add_argument(
        "--docker",
        action="store_true",
        help="run the agent inside the hardened Docker container",
    )
    p_run.add_argument("--remove-worktree", action="store_true", help="remove after a verified run")
    p_run.add_argument("--dry-run", action="store_true", help="print the plan without side effects")
    p_run.add_argument("--extra-prompt", default="", help="extra constraints appended to the brief")
    p_run.add_argument("--browser-spec", help="Playwright spec to run as a gate")
    p_run.add_argument(
        "--browser-start", help="command that starts the app for browser verification"
    )
    p_run.add_argument("--browser-url", help="override the browser spec URL")
    p_run.add_argument("--worktrees-root", help="override the worktree parent directory")
    p_run.add_argument("--json", action="store_true", help="machine-readable output")

    p_runs = sub.add_parser("runs", help="list recorded runs")
    p_runs.add_argument("--repo", default=".")
    p_runs.add_argument("--json", action="store_true")

    p_show = sub.add_parser("show", help="show one run report")
    p_show.add_argument("run_id")
    p_show.add_argument("--repo", default=".")
    p_show.add_argument("--json", action="store_true")

    p_wt = sub.add_parser("worktrees", help="inspect or clean agent worktrees")
    p_wt.add_argument("action", choices=["list", "prune"])
    p_wt.add_argument("--repo", default=".")
    p_wt.add_argument("--worktrees-root")
    p_wt.add_argument("--json", action="store_true")

    p_verify = sub.add_parser("verify", help="re-run a recorded run's acceptance checks")
    p_verify.add_argument("run_id")
    p_verify.add_argument("--repo", default=".")
    p_verify.add_argument("--worktrees-root")
    p_verify.add_argument(
        "--check",
        action="append",
        default=[],
        metavar="[NAME=]COMMAND",
        help="override the recorded checks; repeatable",
    )
    p_verify.add_argument("--json", action="store_true")

    p_docker = sub.add_parser("docker", help="build or inspect the agent container")
    p_docker.add_argument("action", choices=["build", "status"])
    p_docker.add_argument("--force", action="store_true", help="rebuild even if present")

    p_browser = sub.add_parser("browser", help="drive a real browser and capture proof")
    b_sub = p_browser.add_subparsers(dest="browser_command", required=True)
    p_bv = b_sub.add_parser("verify", help="run a runtime spec, optionally starting the app")
    source = p_bv.add_mutually_exclusive_group(required=True)
    source.add_argument("--spec", help="path to a browser spec JSON")
    source.add_argument("--feature-map", help="path to codepilot.features.json")
    p_bv.add_argument("--feature", help="feature name inside the map")
    p_bv.add_argument("--cwd", default=".", help="app working directory")
    p_bv.add_argument("--artifacts", help="artifact directory")
    p_bv.add_argument("--start", help="command that starts the app")
    p_bv.add_argument("--url", help="override the spec URL")
    p_bv.add_argument("--ready-timeout", type=float, default=30)
    p_bv.add_argument("--timeout", type=float, default=180)
    p_bv.add_argument("--json", action="store_true")

    p_eval = sub.add_parser("eval", help="run repeatable benchmark suites")
    e_sub = p_eval.add_subparsers(dest="eval_command", required=True)
    p_er = e_sub.add_parser("run", help="run a suite across arms")
    p_er.add_argument("--suite", required=True, help="path to a suite JSON")
    p_er.add_argument("--arms", default="A,B,C", help="comma-separated arm keys")
    p_er.add_argument("--repetitions", type=int, default=1)
    p_er.add_argument("--output", help="result directory")
    p_er.add_argument("--docker", action="store_true")
    p_er.add_argument("--max-turns", type=int, default=20)
    p_er.add_argument("--timeout", type=float, default=300)
    p_er.add_argument("--json", action="store_true")

    p_par = sub.add_parser("parallel", help="run independent owned slices concurrently")
    p_par.add_argument("--suite", required=True)
    p_par.add_argument("--workers", type=int, default=4)
    p_par.add_argument("--output")
    p_par.add_argument("--strategy", choices=["auto", "lean", "pstack"], default="auto")
    p_par.add_argument("--docker", action="store_true")
    p_par.add_argument("--max-turns", type=int, default=20)
    p_par.add_argument("--timeout", type=float, default=300)
    p_par.add_argument(
        "--integrate",
        action="store_true",
        help="merge verified slice branches into an integration worktree and re-run all checks",
    )
    p_par.add_argument("--json", action="store_true")

    p_imp = sub.add_parser("improve", help="incident ledger and regression verification")
    i_sub = p_imp.add_subparsers(dest="improve_command", required=True)
    p_il = i_sub.add_parser("list")
    p_il.add_argument("--ledger", default="evals/incidents")
    p_il.add_argument("--json", action="store_true")
    p_is = i_sub.add_parser("show")
    p_is.add_argument("incident_id")
    p_is.add_argument("--ledger", default="evals/incidents")
    p_it = i_sub.add_parser("triage", help="draft an incident from a failed report")
    p_it.add_argument("--report", help="path to report.json")
    p_it.add_argument("--repo", default=".")
    p_it.add_argument("--run", help="run id to load from the repo")
    p_it.add_argument("--title")
    p_it.add_argument("--ledger", default="evals/incidents")
    p_iv = i_sub.add_parser("verify", help="run regression commands")
    p_iv.add_argument("incident_id", nargs="?")
    p_iv.add_argument("--all", action="store_true")
    p_iv.add_argument("--ledger", default="evals/incidents")
    p_iv.add_argument(
        "--repo",
        help="working directory for regression commands (default: repo root)",
    )
    p_iv.add_argument("--timeout", type=float, default=900)

    p_pr = sub.add_parser("pr", help="prepare, push, or open a verified draft PR")
    pr_sub = p_pr.add_subparsers(dest="pr_command", required=True)
    for name in ("prepare", "push", "open"):
        sub = pr_sub.add_parser(name)
        sub.add_argument("run_id")
        sub.add_argument("--repo", default=".")
        sub.add_argument("--worktrees-root")
        sub.add_argument("--json", action="store_true")
        if name == "prepare":
            sub.add_argument("--base")
        if name in {"push", "open"}:
            sub.add_argument("--remote", default="origin")
        if name == "push":
            sub.add_argument("--dry-run", action="store_true")
        if name == "open":
            sub.add_argument("--base")
            sub.add_argument("--push", action="store_true")
            sub.add_argument(
                "--yes",
                action="store_true",
                help="actually call gh; without it the command is only printed",
            )
    return parser


def _read_task(args: argparse.Namespace) -> str:
    if args.task and args.brief_file:
        raise SystemExit("pass either --task or --brief-file, not both")
    if args.brief_file:
        return Path(args.brief_file).read_text()
    if not args.task:
        raise SystemExit("a task is required: pass --task or --brief-file")
    return args.task


def _cmd_doctor(args: argparse.Namespace) -> int:
    result = doctor.run_doctor(live=args.live)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(doctor.render_text(result))
    return 0 if result["ok"] else 1


def _cmd_run(args: argparse.Namespace) -> int:
    if args.no_pstack and args.strategy == "pstack":
        print("cannot combine --no-pstack with --strategy pstack", file=sys.stderr)
        return runner.EXIT_CONFIG
    request = runner.RunRequest(
        repo=Path(args.repo),
        task=_read_task(args),
        checks=[checks_mod.parse_check(raw) for raw in args.check],
        base=args.base,
        model=args.model,
        max_turns=args.max_turns,
        timeout_s=args.timeout,
        worktrees_root=Path(args.worktrees_root) if args.worktrees_root else None,
        profile=args.profile,
        use_pstack=not args.no_pstack,
        strategy="lean" if args.no_pstack else args.strategy,
        isolation="docker" if args.docker else "host",
        browser_spec=Path(args.browser_spec) if args.browser_spec else None,
        browser_start=args.browser_start,
        browser_url=args.browser_url,
        keep_worktree=not args.remove_worktree,
        dry_run=args.dry_run,
        extra_prompt=args.extra_prompt,
    )
    code, result = runner.execute(request)
    if args.json:
        print(json.dumps(result, indent=2))
        return code
    if result.get("status") == "planned":
        print(f"Run plan: {result['run_id']}")
        print(f"Worktree: {result['worktree']}")
        print(f"PStack:   {result['pstack']['version'] if result['pstack'] else 'disabled'}")
        print(f"Isolation: {result.get('isolation', 'host')}")
        print(
            f"Strategy: {result.get('strategy', 'manual')} "
            f"(PStack {'on' if result.get('use_pstack') else 'off'})"
        )
        print("\nPrompt:\n" + result["prompt"])
        if result.get("argv"):
            print("\nArgv:\n" + " ".join(result["argv"]))
        return code
    if "run_id" not in result:
        print(f"CONFIG ERROR: {result.get('error', 'unknown configuration failure')}")
        return code
    print(f"{result['status'].upper()}  {result['run_id']}")
    for check in result.get("checks", []):
        print(f"  {'PASS' if check['passed'] else 'FAIL'}  {check['name']}")
    if result.get("browser") is not None:
        browser_state = "PASS" if result["browser"].get("ok") else "FAIL"
        print(f"  {browser_state}  browser runtime")
    if result.get("diffstat"):
        print("\n" + result["diffstat"])
    if result.get("worktree"):
        print(f"\nWorktree: {result['worktree']}")
    report_path = (
        Path(result.get("repo", "."))
        / ".codepilot"
        / "runs"
        / result["run_id"]
        / "report.md"
    )
    if report_path.exists():
        print(f"Report:   {report_path}")
    for error in result.get("errors", []):
        print(f"  error: {error}")
    return code


def _cmd_runs(args: argparse.Namespace) -> int:
    items = runner.list_runs(Path(args.repo))
    if args.json:
        print(json.dumps(items, indent=2))
        return 0
    if not items:
        print("No runs recorded.")
        return 0
    for item in items:
        print(
            f"{item.get('run_id')}  {item.get('status', '?'):10}  "
            f"{(item.get('task') or '')[:60]}"
        )
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    try:
        item = runner.show_run(Path(args.repo), args.run_id)
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(item, indent=2))
    else:
        print(report.render_markdown(item))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    overrides = [checks_mod.parse_check(raw) for raw in args.check] or None
    try:
        code, result = runner.reverify(
            Path(args.repo),
            args.run_id,
            override_checks=overrides,
            worktrees_root=Path(args.worktrees_root) if args.worktrees_root else None,
        )
    except FileNotFoundError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, indent=2))
        return code
    print(f"{'VERIFIED' if result['passed'] else 'FAILED'}  {args.run_id}")
    for check in result["checks"]:
        print(f"  {'PASS' if check['passed'] else 'FAIL'}  {check['name']}")
    return code


def _cmd_docker(args: argparse.Namespace) -> int:
    if args.action == "status":
        print(f"daemon: {'up' if docker.available() else 'down'}")
        print(f"image:  {docker.IMAGE} {'present' if docker.image_exists() else 'missing'}")
        return 0 if docker.available() else 1
    if not docker.available():
        print("Docker daemon is not reachable", file=sys.stderr)
        return 1
    result = docker.build_image(force=args.force)
    if result.ok:
        print(f"built {docker.IMAGE}")
        return 0
    print(f"build failed ({result.returncode})", file=sys.stderr)
    print(result.stdout[-4000:], file=sys.stderr)
    print(result.stderr[-4000:], file=sys.stderr)
    return 1


def _cmd_browser(args: argparse.Namespace) -> int:
    try:
        if args.spec:
            source = json.loads(Path(args.spec).read_text())
        else:
            if not args.feature:
                print("--feature is required with --feature-map", file=sys.stderr)
                return 3
            source = browser.spec_from_feature_map(args.feature_map, args.feature)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        artifacts = (
            Path(args.artifacts)
            if args.artifacts
            else Path(args.cwd) / ".codepilot" / "browser" / stamp
        )
        result = browser.run(
            source,
            cwd=Path(args.cwd),
            artifact_dir=artifacts,
            start_command=args.start,
            url=args.url,
            ready_timeout=args.ready_timeout,
            timeout=args.timeout,
        )
    except (browser.BrowserUnavailable, browser.ServerError, OSError, ValueError) as exc:
        print(f"browser verification error: {exc}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError) as exc:
        print(f"invalid browser spec: {exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"{'VERIFIED' if result['ok'] else 'FAILED'}  {result.get('url')}")
        for step in result.get("steps", []):
            state = "PASS" if step["ok"] else "FAIL"
            detail = step.get("detail") or step.get("error", "")
            print(f"  {state}  {step['action']}: {detail}")
        if result.get("failure"):
            print(f"  failure: {result['failure']}")
        if result.get("console_errors"):
            print(f"  console errors: {len(result['console_errors'])}")
        if result.get("page_errors"):
            print(f"  page errors: {len(result['page_errors'])}")
        if result.get("request_failures"):
            print(f"  request failures: {len(result['request_failures'])}")
        for shot in result.get("screenshots", []):
            print(f"  screenshot: {shot}")
        print(f"  artifacts: {artifacts}")
    return 0 if result["ok"] else 1


def _cmd_eval(args: argparse.Namespace) -> int:
    suite_path = Path(args.suite).expanduser()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = (
        Path(args.output)
        if args.output
        else Path.cwd() / "evals" / "results" / f"{suite_path.stem}-{stamp}"
    )
    arm_keys = [item.strip().upper() for item in args.arms.split(",") if item.strip()]

    def progress(record: dict) -> None:
        status = (record.get("report") or {}).get("status", "?")
        print(f"  {record['arm']}  {record['task']:<24} {status}")

    try:
        summary = evaluation.run_suite(
            suite_path,
            arm_keys=arm_keys,
            output_dir=output,
            repetitions=args.repetitions,
            isolation="docker" if args.docker else "host",
            max_turns=args.max_turns,
            timeout_s=args.timeout,
            progress=progress,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"evaluation error: {exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print()
        print(evaluation.render_summary(summary))
        print(f"Results: {output / 'results.json'}")
    return 0


def _cmd_parallel(args: argparse.Namespace) -> int:
    suite_path = Path(args.suite).expanduser()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    output = (
        Path(args.output)
        if args.output
        else Path.cwd() / "evals" / "results" / f"parallel-{suite_path.stem}-{stamp}"
    )

    def progress(record: dict) -> None:
        status = (record.get("report") or {}).get("status", "?")
        print(f"  {record['task']:<24} {status}")

    try:
        summary = parallel.run_parallel(
            suite_path,
            workers=args.workers,
            output_dir=output,
            strategy=args.strategy,
            isolation="docker" if args.docker else "host",
            max_turns=args.max_turns,
            timeout_s=args.timeout,
            integrate=args.integrate,
            progress=progress,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"parallel error: {exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print()
        print(parallel.render_summary(summary))
        print(f"Results: {output / 'parallel.json'}")
    return 0 if summary["all_verified"] else 1


def _cmd_improve(args: argparse.Namespace) -> int:
    ledger = Path(args.ledger)
    if args.improve_command == "list":
        items = incidents.load_all(ledger)
        if args.json:
            print(json.dumps([item.as_dict() for item in items], indent=2))
        else:
            print(incidents.render_table(items) if items else "No incidents recorded.")
        return 0
    if args.improve_command == "show":
        path = ledger / f"{args.incident_id}.json"
        if not path.exists():
            print(f"incident not found: {args.incident_id}", file=sys.stderr)
            return 1
        item = incidents.load(path)
        print(incidents.render_detail(item))
        return 0
    if args.improve_command == "triage":
        try:
            if args.report:
                data = json.loads(Path(args.report).read_text())
            elif args.run:
                data = runner.show_run(Path(args.repo), args.run)
            else:
                print("triage needs --report PATH or --run RUN_ID", file=sys.stderr)
                return 3
        except (OSError, json.JSONDecodeError, KeyError) as exc:
            print(f"cannot read report: {exc}", file=sys.stderr)
            return 3
        item = incidents.draft_from_report(data, title=args.title)
        item.id = incidents.next_id(ledger)
        path = incidents.save(item, ledger)
        print(f"Drafted {item.id} -> {path}")
        print(incidents.render_detail(item))
        return 0
    if args.improve_command == "verify":
        if args.all:
            items = incidents.load_all(ledger)
            if not items:
                print("No incidents recorded.", file=sys.stderr)
                return 1
        elif args.incident_id:
            path = ledger / f"{args.incident_id}.json"
            if not path.exists():
                print(f"incident not found: {args.incident_id}", file=sys.stderr)
                return 1
            items = [incidents.load(path)]
        else:
            print("verify needs an incident id or --all", file=sys.stderr)
            return 3
        failed = 0
        if args.repo:
            verify_cwd = Path(args.repo).expanduser().resolve()
        else:
            resolved_ledger = ledger.expanduser().resolve()
            candidate = resolved_ledger.parent.parent
            verify_cwd = candidate if (candidate / "pyproject.toml").exists() else Path.cwd()
        for item in items:
            incidents.verify(item, cwd=verify_cwd, timeout=args.timeout)
            incidents.save(item, ledger)
            print(f"{item.id}  {item.status:<9} {item.title[:70]}")
            if item.status != "verified":
                failed += 1
        return 0 if failed == 0 else 1
    print(f"unknown improve command: {args.improve_command}", file=sys.stderr)
    return 3


def _cmd_pr(args: argparse.Namespace) -> int:
    worktrees_root = Path(args.worktrees_root) if args.worktrees_root else None
    try:
        if args.pr_command == "prepare":
            plan = pr.prepare(
                Path(args.repo),
                args.run_id,
                worktrees_root=worktrees_root,
                base=args.base,
            )
            if args.json:
                print(json.dumps(plan.as_dict(), indent=2))
            else:
                print(f"Prepared {plan.run_id} on {plan.branch}")
                print(f"Commit:  {plan.commit_sha}")
                print(f"Body:    {plan.body_path}")
            return 0
        plan = pr.load_plan(Path(args.repo), args.run_id, worktrees_root)
        if args.pr_command == "push":
            result = pr.push(plan, remote=args.remote, dry_run=args.dry_run)
        else:
            if args.push:
                pr.push(plan, remote=args.remote)
            result = pr.open_draft(
                plan,
                remote=args.remote,
                base=args.base,
                yes=args.yes,
            )
    except pr.PrError as exc:
        print(f"pr error: {exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(result, indent=2))
    elif result.get("dry_run"):
        print("DRY RUN: " + result["command"])
    elif result.get("url"):
        print(f"Draft PR: {result['url']}")
    else:
        print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def _cmd_worktrees(args: argparse.Namespace) -> int:
    repo = worktrees.toplevel(Path(args.repo))
    if args.action == "prune":
        result = worktrees.prune(repo)
        print(result.stdout or "pruned")
        return 0 if result.ok else 1
    paths = Paths.discover(
        repo,
        Path(args.worktrees_root) if getattr(args, "worktrees_root", None) else None,
    )
    items = []
    for entry in worktrees.list_worktrees(repo):
        path = Path(entry.get("worktree", ""))
        items.append(
            {
                "path": str(path),
                "branch": entry.get("branch", "").removeprefix("refs/heads/"),
                "head": entry.get("HEAD", "")[:12],
                "managed": path.parent == paths.worktrees_root,
            }
        )
    if args.json:
        print(json.dumps(items, indent=2))
    else:
        for item in items:
            flag = "managed" if item["managed"] else "external"
            print(f"{item['head']}  {item['branch'] or '(detached)':40}  {flag:8}  {item['path']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "runs":
        return _cmd_runs(args)
    if args.command == "show":
        return _cmd_show(args)
    if args.command == "worktrees":
        return _cmd_worktrees(args)
    if args.command == "verify":
        return _cmd_verify(args)
    if args.command == "docker":
        return _cmd_docker(args)
    if args.command == "browser":
        return _cmd_browser(args)
    if args.command == "eval":
        return _cmd_eval(args)
    if args.command == "parallel":
        return _cmd_parallel(args)
    if args.command == "improve":
        return _cmd_improve(args)
    if args.command == "pr":
        return _cmd_pr(args)
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())