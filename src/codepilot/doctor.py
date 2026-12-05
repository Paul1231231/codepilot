"""Environment diagnosis. Every claim comes from a command or a file read."""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

from . import browser, claude, docker, proc


@dataclass
class Finding:
    name: str
    status: str  # pass | warn | fail
    detail: str
    evidence: str = ""

    def as_dict(self) -> dict:
        return asdict(self)


def _which_version(binary: str, args: list[str] | None = None, timeout: float = 30) -> str | None:
    path = shutil.which(binary)
    if not path:
        return None
    result = proc.run([path, *(args or ["--version"])], timeout=timeout)
    if not result.ok:
        return None
    output = (result.stdout or result.stderr).strip()
    return output.splitlines()[0] if output else ""


def _settings_env() -> dict[str, str]:
    env = dict(os.environ)
    settings_path = Path.home() / ".claude" / "settings.json"
    if settings_path.exists():
        try:
            data = json.loads(settings_path.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        for key, value in (data.get("env") or {}).items():
            env.setdefault(key, str(value))
    return env


def _pstack_agent_model(install: claude.PstackInstall) -> str | None:
    agent = install.root / "agents" / "poteto-agent.md"
    if not agent.exists():
        return None
    text = agent.read_text()
    match = re.search(r"^model:\s*(\S+)\s*$", text, flags=re.MULTILINE)
    return match.group(1) if match else None


def _live_ping(timeout: float = 180) -> Finding:
    claude_bin = shutil.which("claude")
    if not claude_bin:
        return Finding("deepseek-live", "fail", "claude CLI is not on PATH")
    result = proc.run(
        [
            claude_bin,
            "-p",
            "Reply with exactly CODEPILOT_PING_OK and nothing else.",
            "--output-format",
            "json",
            "--max-turns",
            "1",
        ],
        timeout=timeout,
    )
    if result.timed_out:
        return Finding("deepseek-live", "fail", f"ping timed out after {timeout}s")
    if not result.ok:
        return Finding(
            "deepseek-live",
            "fail",
            f"claude exited {result.returncode}: {result.stderr.strip()[:300]}",
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return Finding("deepseek-live", "fail", "response was not JSON", result.stdout[:300])
    text = str(payload.get("result", "")).strip()
    returncode = int(payload.get("num_turns", 0))
    models = ", ".join(payload.get("modelUsage", {})) or "unknown"
    if text == "CODEPILOT_PING_OK" and not payload.get("is_error"):
        return Finding(
            "deepseek-live",
            "pass",
            f"reply OK in {result.duration_s:.1f}s; model {models}; turns {returncode}",
        )
    return Finding(
        "deepseek-live",
        "fail",
        f"unexpected reply: {text[:120]!r} (is_error={payload.get('is_error')})",
    )


def run_doctor(*, live: bool = False, check_playwright: bool = True) -> dict:
    findings: list[Finding] = []

    claude_version = _which_version("claude")
    findings.append(
        Finding(
            "claude-code",
            "pass" if claude_version else "fail",
            claude_version or "claude CLI not found on PATH",
        )
    )

    git_version = _which_version("git")
    findings.append(
        Finding("git", "pass" if git_version else "fail", git_version or "git not found")
    )

    uv_version = _which_version("uv")
    findings.append(
        Finding(
            "uv",
            "pass" if uv_version else "warn",
            uv_version or "uv not found; project bootstrap and test runs need it",
        )
    )

    docker_version = _which_version("docker", ["--version"])
    daemon = None
    if docker_version:
        daemon = proc.run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    if docker_version and daemon and daemon.ok:
        findings.append(
            Finding("docker", "pass", f"{docker_version}; daemon {daemon.stdout.strip()}")
        )
        if docker.image_exists():
            findings.append(Finding("docker-agent-image", "pass", f"{docker.IMAGE} is present"))
        else:
            findings.append(
                Finding(
                    "docker-agent-image",
                    "warn",
                    f"{docker.IMAGE} is missing; run `codepilot docker build`",
                )
            )
    elif docker_version:
        detail = (daemon.stderr if daemon else "")[:200]
        findings.append(
            Finding("docker", "warn", f"{docker_version}; daemon unreachable", detail)
        )
    else:
        findings.append(Finding("docker", "warn", "docker not installed; isolation is unavailable"))

    node_version = _which_version("node")
    findings.append(
        Finding(
            "node",
            "pass" if node_version else "warn",
            node_version or "node not found; browser verification needs it",
        )
    )
    if check_playwright:
        pw_version = browser.version()
        if pw_version:
            findings.append(Finding("playwright", "pass", f"playwright {pw_version} ready"))
        else:
            findings.append(
                Finding(
                    "playwright",
                    "warn",
                    "playwright runtime not installed; run npm install in runtime/ and "
                    "npx playwright install chromium",
                )
            )

    install = claude.find_pstack()
    if install:
        findings.append(
            Finding("pstack", "pass", f"version {install.version} at {install.root}")
        )
        agent_model = _pstack_agent_model(install)
        if agent_model and not agent_model.startswith(("sonnet", "opus", "haiku", "fable")):
            findings.append(
                Finding(
                    "pstack-agent-model",
                    "warn",
                    f"poteto-agent hardcodes {agent_model}, which this gateway rejects; "
                    "pass model/effort explicitly or use a parent-inheriting local worker",
                )
            )
        else:
            findings.append(
                Finding(
                    "pstack-agent-model",
                    "pass",
                    f"poteto-agent model {agent_model or 'inherits parent'}",
                )
            )
    else:
        findings.append(Finding("pstack", "fail", "PStack plugin not found"))

    model_rule = Path.home() / ".claude" / "rules" / "pstack-models.md"
    if model_rule.exists():
        findings.append(Finding("pstack-models-rule", "pass", str(model_rule)))
    else:
        findings.append(
            Finding(
                "pstack-models-rule",
                "warn",
                "no ~/.claude/rules/pstack-models.md; PStack will use Claude-only defaults",
            )
        )

    env = _settings_env()
    base_url = env.get("ANTHROPIC_BASE_URL", "")
    host = urlparse(base_url).hostname if base_url else ""
    model = env.get("ANTHROPIC_MODEL", "")
    aliases = {
        key: env.get(key, "")
        for key in (
            "ANTHROPIC_DEFAULT_HAIKU_MODEL",
            "ANTHROPIC_DEFAULT_SONNET_MODEL",
            "ANTHROPIC_DEFAULT_OPUS_MODEL",
        )
    }
    configured = bool(model and (env.get("ANTHROPIC_AUTH_TOKEN") or env.get("ANTHROPIC_API_KEY")))
    findings.append(
        Finding(
            "model-gateway",
            "pass" if configured else "fail",
            f"session model {model or 'unset'} via {host or 'unset'}; aliases "
            + ", ".join(f"{k.split('_')[-2].lower()}->{v or 'unset'}" for k, v in aliases.items()),
        )
    )

    if live:
        findings.append(_live_ping())
    else:
        findings.append(Finding("deepseek-live", "warn", "not probed; pass --live to call the API"))

    counts = {
        state: sum(1 for item in findings if item.status == state)
        for state in ("pass", "warn", "fail")
    }
    return {
        "ok": counts["fail"] == 0,
        "summary": counts,
        "findings": [item.as_dict() for item in findings],
    }


def render_text(result: dict) -> str:
    symbols = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}
    lines = ["CodePilot doctor", ""]
    for item in result["findings"]:
        lines.append(f"[{symbols[item['status']]:4}] {item['name']}: {item['detail']}")
    counts = result["summary"]
    lines.extend(
        [
            "",
            f"Summary: {counts['pass']} pass, {counts['warn']} warn, {counts['fail']} fail",
        ]
    )
    return "\n".join(lines)