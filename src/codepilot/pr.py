"""Gated PR preparation: re-verify, commit, render evidence, then push/open on demand."""

from __future__ import annotations

import json
import shlex
from dataclasses import dataclass
from pathlib import Path

from . import browser as browser_mod
from . import checks as checks_mod
from . import docker, proc, report, runner, worktrees


class PrError(RuntimeError):
    pass


@dataclass
class PrPlan:
    run_id: str
    repo: Path
    worktree: Path
    branch: str
    base: str
    title: str
    body_path: Path
    commit_sha: str | None = None
    checks: list[dict] | None = None

    def as_dict(self) -> dict:
        return {
            "run_id": self.run_id,
            "repo": str(self.repo),
            "worktree": str(self.worktree),
            "branch": self.branch,
            "base": self.base,
            "title": self.title,
            "body_path": str(self.body_path),
            "commit_sha": self.commit_sha,
            "checks": self.checks,
        }


def _manifest(repo: Path, run_id: str, worktrees_root: Path | None) -> tuple[dict, Path]:
    from .config import Paths

    paths = Paths.discover(worktrees.toplevel(repo), worktrees_root)
    run_dir = paths.run_dir(run_id)
    manifest_path = run_dir / "run.json"
    if not manifest_path.exists():
        raise PrError(f"no run manifest for {run_id}")
    return json.loads(manifest_path.read_text()), run_dir


def _title(task: str) -> str:
    first = task.strip().splitlines()[0] if task.strip() else "CodePilot change"
    return first[:68]


def _commit_message(plan: PrPlan, check_names: list[str]) -> str:
    names = ", ".join(check_names) or "runtime gate"
    return (
        f"codepilot: {plan.title}\n\n"
        f"Run: {plan.run_id}\n"
        f"Verified: {names}\n\n"
        "Co-Authored-By: Claude Code <noreply@anthropic.com>"
    )


def _render_body(report_data: dict, plan: PrPlan, diffstat: str) -> str:
    checks = report_data.get("checks", [])
    lines = [
        "## Goal",
        "",
        report_data.get("task", plan.title),
        "",
        "## Verification",
        "",
        f"CodePilot run `{plan.run_id}` was verified before this commit.",
        "",
        "| Gate | Result | Command |",
        "|---|---|---|",
    ]
    for check in checks:
        state = "PASS" if check.get("passed") else "FAIL"
        lines.append(f"| {check.get('name')} | {state} | `{check.get('command')}` |")
    browser = report_data.get("browser")
    if browser:
        lines.append(
            f"| browser | {'PASS' if browser.get('ok') else 'FAIL'} | "
            f"{browser.get('url') or 'runtime flow'} |"
        )
    lines.extend(
        [
            "",
            "## Changes",
            "",
            "```text",
            diffstat or "(no diffstat)",
            "```",
            "",
            "## Agent notes",
            "",
            "```text",
            ((report_data.get("agent") or {}).get("summary") or "(no summary)")[:6000],
            "```",
            "",
            "## Run",
            "",
            f"- Repo: `{plan.repo}`",
            f"- Branch: `{plan.branch}`",
            f"- Base: `{plan.base}`",
            f"- Worktree: `{plan.worktree}`",
            "",
            "A green check is not a guarantee of complete correctness. The notes above",
            "are the agent's own summary; the verification table is the observed evidence.",
            "",
            "🤖 Generated with [Claude Code](https://claude.com/claude-code)",
        ]
    )
    return "\n".join(lines) + "\n"


def prepare(
    repo: str | Path,
    run_id: str,
    *,
    worktrees_root: Path | None = None,
    base: str | None = None,
    rerun: bool = True,
) -> PrPlan:
    repo_path = worktrees.toplevel(repo)
    report_data = runner.show_run(repo_path, run_id, worktrees_root)
    if report_data.get("status") != "verified":
        raise PrError(
            f"run {run_id} is {report_data.get('status')}; only verified runs can become PRs"
        )
    manifest, run_dir = _manifest(repo_path, run_id, worktrees_root)
    worktree = Path(manifest.get("worktree", ""))
    if not worktree.exists():
        raise PrError(f"worktree is gone: {worktree}")
    branch = str(manifest.get("branch") or f"codepilot/{run_id}")
    pr_base = base or str(report_data.get("base") or manifest.get("base") or "HEAD")
    diff_base = str(report_data.get("base_head") or base or "HEAD")
    checks = [
        checks_mod.Check(
            name=item["name"],
            command=item["command"],
            timeout_s=float(item.get("timeout_s", 900)),
        )
        for item in manifest.get("checks", [])
    ]
    browser_spec = report_data.get("browser_spec") or manifest.get("browser_spec")
    browser_result = None

    if rerun:
        results = (
            docker.run_checks(checks, worktree)
            if report_data.get("isolation") == "docker"
            else checks_mod.run_checks(checks, str(worktree))
        )
        failed = [result for result in results if not result.passed]
        if failed:
            detail = "; ".join(
                f"{item.name}: {(item.stderr or item.stdout)[:300]}" for item in failed
            )
            raise PrError(f"re-verification failed: {detail}")
        if browser_spec:
            browser_result = browser_mod.run(
                json.loads(Path(browser_spec).read_text()),
                cwd=worktree,
                artifact_dir=run_dir / "pr-browser",
                start_command=manifest.get("browser_start"),
                url=manifest.get("browser_url"),
                timeout=180,
            )
            if not browser_result.get("ok"):
                raise PrError(f"browser re-verification failed: {browser_result.get('failure')}")
        if not checks and not browser_spec:
            raise PrError("run has no re-runnable verification; refusing to prepare a PR")

    pending = worktrees.changed_paths(worktree, "HEAD")
    plan = PrPlan(
        run_id=run_id,
        repo=repo_path,
        worktree=worktree,
        branch=branch,
        base=pr_base,
        title=_title(str(report_data.get("task", ""))),
        body_path=run_dir / "pr.md",
    )
    if pending:
        add = worktrees.git(worktree, "add", "--", *pending, timeout=120)
        if not add.ok:
            raise PrError(f"git add failed: {add.stderr.strip()}")
        message = _commit_message(plan, [item.name for item in checks])
        commit = worktrees.git(
            worktree,
            "-c",
            "user.name=CodePilot",
            "-c",
            "user.email=codepilot@localhost",
            "commit",
            "-m",
            message,
            timeout=120,
        )
        if not commit.ok:
            raise PrError(f"git commit failed: {commit.stderr.strip()}")
    else:
        count = worktrees.git(worktree, "rev-list", "--count", f"{diff_base}..HEAD")
        if not count.ok or count.stdout.strip() == "0":
            raise PrError("run has no changes to prepare")

    plan.commit_sha = worktrees.git(worktree, "rev-parse", "HEAD").stdout.strip()
    diffstat = worktrees.diff_stat(worktree, diff_base)
    body = _render_body(report_data, plan, diffstat)
    plan.body_path.write_text(body)
    plan.checks = report_data.get("checks", [])
    (run_dir / "pr.json").write_text(json.dumps(plan.as_dict(), indent=2) + "\n")
    if browser_result:
        report.write_json(run_dir / "pr-browser" / "result.json", browser_result)
    return plan


def load_plan(repo: str | Path, run_id: str, worktrees_root: Path | None = None) -> PrPlan:
    from .config import Paths

    repo_path = worktrees.toplevel(repo)
    paths = Paths.discover(repo_path, worktrees_root)
    path = paths.run_dir(run_id) / "pr.json"
    if not path.exists():
        raise PrError(f"no prepared PR for {run_id}; run `codepilot pr prepare` first")
    data = json.loads(path.read_text())
    return PrPlan(
        run_id=data["run_id"],
        repo=Path(data["repo"]),
        worktree=Path(data["worktree"]),
        branch=data["branch"],
        base=data["base"],
        title=data["title"],
        body_path=Path(data["body_path"]),
        commit_sha=data.get("commit_sha"),
        checks=data.get("checks"),
    )


def push(plan: PrPlan, *, remote: str = "origin", dry_run: bool = False) -> dict:
    url = worktrees.git(plan.repo, "remote", "get-url", remote)
    if not url.ok:
        raise PrError(f"remote {remote!r} is not configured")
    argv = ["git", "-C", str(plan.worktree), "push", "--set-upstream", remote, plan.branch]
    if dry_run:
        return {"ok": True, "dry_run": True, "command": shlex.join(argv)}
    result = proc.run(argv, timeout=180)
    payload = {
        "ok": result.ok,
        "remote": remote,
        "branch": plan.branch,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
    }
    run_dir = plan.body_path.parent
    report.write_json(run_dir / "pr-push.json", payload)
    if not result.ok:
        raise PrError(f"git push failed: {result.stderr.strip()}")
    return payload


def default_base(repo: str | Path, remote: str = "origin") -> str:
    result = worktrees.git(repo, "symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD")
    if result.ok and result.stdout.strip():
        return result.stdout.strip().split("/", 1)[-1]
    current = worktrees.git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    value = current.stdout.strip()
    return value if value and value != "HEAD" else "main"


def open_draft(
    plan: PrPlan,
    *,
    remote: str = "origin",
    base: str | None = None,
    yes: bool = False,
) -> dict:
    if not plan.body_path.exists():
        raise PrError(f"PR body missing: {plan.body_path}")
    base_ref = base or (
        plan.base if plan.base not in {"", "HEAD"} else default_base(plan.repo, remote)
    )
    heads = worktrees.git(plan.repo, "ls-remote", "--heads", remote, plan.branch, timeout=60)
    if not heads.ok or not heads.stdout.strip():
        raise PrError(f"branch {plan.branch} is not on {remote}; push it first")
    argv = [
        "gh",
        "pr",
        "create",
        "--draft",
        "--head",
        plan.branch,
        "--base",
        base_ref,
        "--title",
        plan.title,
        "--body-file",
        str(plan.body_path),
    ]
    if not yes:
        return {"ok": True, "dry_run": True, "command": shlex.join(argv)}
    result = proc.run(argv, cwd=plan.repo, timeout=180)
    if not result.ok:
        raise PrError(f"gh pr create failed: {result.stderr.strip()}")
    url = result.stdout.strip().splitlines()[-1] if result.stdout.strip() else ""
    (plan.body_path.parent / "pr-url.txt").write_text(url + "\n")
    return {"ok": True, "url": url, "stdout": result.stdout[-2000:]}