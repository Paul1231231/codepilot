"""Evidence report rendering."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def summarize_check(check: dict) -> str:
    if check["passed"]:
        state = "PASS"
    elif check["timed_out"]:
        state = "TIMEOUT"
    else:
        state = f"FAIL ({check['returncode']})"
    return f"| {check['name']} | {state} | {check['duration_s']:.1f}s | `{check['command']}` |"


def render_markdown(report: dict) -> str:
    lines = [
        f"# CodePilot run `{report['run_id']}`",
        "",
        f"**Status: {report['status'].upper()}**",
        "",
        f"- Task: {report['task']}",
        f"- Repo: `{report['repo']}`",
        f"- Worktree: `{report['worktree']}`",
        f"- Branch: `{report.get('branch') or 'detached'}`",
        f"- Isolation: {report.get('isolation', 'host')}",
        f"- Base: `{report['base']}` at `{report['base_head']}`",
        f"- Final HEAD: `{report.get('final_head') or 'unknown'}`",
        f"- Created: {report['created_at']}",
        "",
        "## Checks",
        "",
    ]
    if report["checks"]:
        lines.extend(
            [
                "| Check | Result | Time | Command |",
                "|---|---|---|---|",
                *[summarize_check(check) for check in report["checks"]],
            ]
        )
    else:
        lines.append("No acceptance checks were supplied. This run is unverified.")

    browser = report.get("browser")
    if browser is not None:
        lines.extend(
            [
                "",
                "## Runtime verification",
                "",
                f"**{'PASS' if browser.get('ok') else 'FAIL'}**  {browser.get('url') or ''}",
                "",
            ]
        )
        for step in browser.get("steps", []):
            state = "PASS" if step.get("ok") else "FAIL"
            detail = step.get("detail") or step.get("error", "")
            lines.append(f"- {state} `{step.get('action')}` {detail}")
        if browser.get("failure"):
            lines.append(f"- failure: {browser['failure']}")
        if browser.get("page_errors"):
            lines.append(f"- page errors: {browser['page_errors']}")
        if browser.get("console_errors"):
            lines.append(f"- console errors: {browser['console_errors']}")
        if browser.get("request_failures"):
            lines.append(f"- request failures: {browser['request_failures']}")
        if browser.get("screenshots"):
            lines.extend(f"- screenshot: `{item}`" for item in browser["screenshots"])

    lines.extend(
        [
            "",
            "## Agent",
            "",
            f"- Session: `{report['agent'].get('session_id') or 'none'}`",
            f"- Turns: {report['agent'].get('turns', 0)}",
            f"- Duration: {report['agent'].get('duration_s', 0):.1f}s",
            f"- Models: {', '.join(report['agent'].get('models', {})) or 'unknown'}",
            f"- Agent-reported error: {report['agent'].get('is_error')}",
            f"- Permission denials: {len(report['agent'].get('permission_denials', []))}",
            f"- Subagents: {report['agent'].get('subagents', {}).get('spawned', 0)} spawned, "
            f"{report['agent'].get('subagents', {}).get('completed', 0)} completed, "
            f"{report['agent'].get('subagents', {}).get('failed', 0)} failed",
            "",
            "The agent's own summary is a claim. The checks above are the evidence the "
            "orchestrator observed.",
            "",
            "### Agent summary",
            "",
            "````text",
            report["agent"].get("summary", "(no summary)")[:8000],
            "````",
            "",
            "## Changes",
            "",
            "```text",
            report.get("diffstat") or "(no changes)",
            "```",
            "",
            "## Evidence files",
            "",
        ]
    )
    lines.extend(f"- `{item}`" for item in report.get("artifacts", []))
    if report.get("errors"):
        lines.extend(["", "## Errors", ""])
        lines.extend(f"- {error}" for error in report["errors"])
    return "\n".join(lines) + "\n"