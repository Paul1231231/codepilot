"""Incident ledger and the self-improvement loop.

A failed run becomes a draft incident. The loop requires a root cause, a fix type,
and a regression command; the incident is verified only when that command passes.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from . import proc

CATEGORIES = ("harness", "environment", "agent", "spec", "verification")
FIX_TYPES = ("architecture", "check", "test", "instruction")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class Incident:
    id: str
    title: str
    discovered_at: str
    category: str
    root_cause: str
    fix_type: str
    fix: str
    regression_command: str
    status: str = "open"
    verified_at: str | None = None
    evidence: list[str] = field(default_factory=list)
    source_run: str | None = None
    suite: str | None = None
    task: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def load(path: str | Path) -> Incident:
    data = json.loads(Path(path).read_text())
    return Incident(**data)


def save(incident: Incident, ledger: str | Path) -> Path:
    directory = Path(ledger)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{incident.id}.json"
    path.write_text(json.dumps(incident.as_dict(), indent=2) + "\n")
    return path


def load_all(ledger: str | Path) -> list[Incident]:
    directory = Path(ledger)
    if not directory.exists():
        return []
    incidents = []
    for path in sorted(directory.glob("INC-*.json")):
        try:
            incidents.append(load(path))
        except (OSError, json.JSONDecodeError, TypeError):
            continue
    return incidents


def next_id(ledger: str | Path) -> str:
    numbers = []
    for incident in load_all(ledger):
        match = re.fullmatch(r"INC-(\d+)", incident.id)
        if match:
            numbers.append(int(match.group(1)))
    return f"INC-{max(numbers, default=0) + 1:04d}"


def classify(report: dict) -> tuple[str, str, str]:
    """Return (category, fix_type, suggested action) from observed evidence."""
    status = report.get("status")
    denials = (report.get("agent") or {}).get("permission_denials") or []
    if denials:
        return "harness", "check", "add or adjust a deterministic guard rule"
    if status == "ownership_violation":
        return "harness", "check", "tighten ownership validation or the task brief"
    if status == "config_error":
        return "environment", "architecture", "fix the environment or configuration path"
    if status == "timeout":
        return "environment", "architecture", "bound the task or raise the deadline"
    if status == "agent_error":
        errors = " ".join(str(item) for item in report.get("errors", []))
        if "Model not exist" in errors or "API" in errors:
            return "environment", "architecture", "fix model routing in the harness"
        return "agent", "instruction", "inspect the agent failure before changing rules"
    if status == "failed":
        failed = [
            check for check in report.get("checks", []) if not check.get("passed")
        ]
        stderr = " ".join(str(check.get("stderr", "")) for check in failed)
        if re.search(
            r"(/usr/bin/python3|CommandLineTools/.*/Python3|python3\.9)",
            stderr,
        ):
            return (
                "environment",
                "architecture",
                "check runner used a different interpreter than the agent",
            )
        if "not found" in stderr or "No such file" in stderr:
            return "environment", "architecture", "fix the check environment"
        return "agent", "test", "add the failing behavior as a regression case"
    if status == "unverified":
        return "spec", "check", "supply an acceptance check or browser gate"
    return "harness", "check", "inspect the run evidence"


def draft_from_report(report: dict, *, title: str | None = None) -> Incident:
    category, fix_type, suggestion = classify(report)
    evidence = []
    for check in report.get("checks", []):
        if not check.get("passed"):
            evidence.append(
                f"check {check.get('name')} failed: "
                f"{str(check.get('stderr') or check.get('stdout') or '')[:800]}"
            )
    for error in report.get("errors", []):
        evidence.append(str(error))
    if report.get("browser") and not report["browser"].get("ok"):
        evidence.append(f"browser failure: {report['browser'].get('failure')}")
    return Incident(
        id="DRAFT",
        title=title or (report.get("task") or "failed run")[:120],
        discovered_at=now(),
        category=category,
        root_cause="UNRESOLVED",
        fix_type=fix_type,
        fix=f"UNRESOLVED. Suggested direction: {suggestion}.",
        regression_command="",
        status="open",
        evidence=evidence[:12],
        source_run=report.get("run_id"),
    )


def verify(incident: Incident, *, cwd: str | Path, timeout: float = 900) -> Incident:
    if not incident.regression_command.strip():
        incident.status = "open"
        incident.evidence.append(f"{now()}: verification skipped, no regression command")
        return incident
    result = proc.run(
        ["/bin/bash", "-c", incident.regression_command],
        cwd=cwd,
        timeout=timeout,
    )
    if result.ok:
        incident.status = "verified"
        incident.verified_at = now()
        incident.evidence.append(
            f"{now()}: regression verified in {result.duration_s:.1f}s: "
            f"`{incident.regression_command}`"
        )
    else:
        incident.status = "open"
        incident.verified_at = None
        incident.evidence.append(
            f"{now()}: regression FAILED ({result.returncode}): "
            f"{(result.stderr or result.stdout)[-800:]}"
        )
    return incident


def render_table(incidents: list[Incident]) -> str:
    lines = ["ID       STATUS    CATEGORY      FIX          TITLE", "-" * 90]
    for item in incidents:
        lines.append(
            f"{item.id:<8} {item.status:<9} {item.category:<13} "
            f"{item.fix_type:<12} {item.title[:44]}"
        )
    return "\n".join(lines)


def render_detail(incident: Incident) -> str:
    lines = [
        f"# {incident.id}: {incident.title}",
        "",
        f"- Status: {incident.status}",
        f"- Category: {incident.category}",
        f"- Fix type: {incident.fix_type}",
        f"- Discovered: {incident.discovered_at}",
        f"- Verified: {incident.verified_at or 'not verified'}",
        f"- Source run: {incident.source_run or 'n/a'}",
        "",
        "## Root cause",
        "",
        incident.root_cause,
        "",
        "## Fix",
        "",
        incident.fix,
        "",
        "## Regression",
        "",
        f"`{incident.regression_command or '(none)'}`",
        "",
        "## Evidence",
        "",
    ]
    lines.extend(f"- {item}" for item in incident.evidence)
    return "\n".join(lines) + "\n"