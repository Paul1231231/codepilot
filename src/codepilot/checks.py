"""Acceptance checks: deterministic commands the orchestrator runs itself."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from . import proc


@dataclass(frozen=True)
class Check:
    name: str
    command: str
    timeout_s: float = 900

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class CheckResult:
    name: str
    command: str
    returncode: int
    duration_s: float
    timed_out: bool
    stdout: str
    stderr: str

    @property
    def passed(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def as_dict(self, *, output_limit: int = 20000) -> dict:
        return {
            "name": self.name,
            "command": self.command,
            "passed": self.passed,
            "returncode": self.returncode,
            "duration_s": self.duration_s,
            "timed_out": self.timed_out,
            "stdout": self.stdout[-output_limit:],
            "stderr": self.stderr[-output_limit:],
        }


def parse_check(raw: str) -> Check:
    """Accept either ``command`` or ``name=command``."""
    name, sep, command = raw.partition("=")
    if sep and command.strip() and " " not in name.strip():
        return Check(name=name.strip(), command=command.strip())
    return Check(name=raw.strip()[:60] or "check", command=raw.strip())


def run_check(check: Check, cwd: str) -> CheckResult:
    result = proc.run(
        ["/bin/bash", "-lc", check.command],
        cwd=cwd,
        timeout=check.timeout_s,
    )
    return CheckResult(
        name=check.name,
        command=check.command,
        returncode=result.returncode,
        duration_s=result.duration_s,
        timed_out=result.timed_out,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def run_checks(checks: list[Check], cwd: str) -> list[CheckResult]:
    return [run_check(check, cwd) for check in checks]