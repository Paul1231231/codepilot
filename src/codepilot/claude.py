"""Headless Claude Code invocation and PStack discovery."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import proc


class ClaudeUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class PstackInstall:
    root: Path
    version: str

    @property
    def poteto_mode(self) -> Path:
        return self.root / "skills" / "poteto-mode" / "SKILL.md"

    @property
    def adapter(self) -> Path:
        return self.root / "docs" / "harness" / "claude-code.md"


def find_pstack(home: Path | None = None) -> PstackInstall | None:
    """Locate the highest installed PStack plugin version, preferring the cache."""
    base_home = home or Path.home()
    candidates: list[tuple[Path, int]] = []
    cache = base_home / ".claude" / "plugins" / "cache"
    if cache.exists():
        candidates.extend((path, 2) for path in cache.glob("*/pstack/*"))
    marketplace = base_home / ".claude" / "plugins" / "marketplaces"
    if marketplace.exists():
        candidates.extend((path, 1) for path in marketplace.glob("*/pstack"))

    found: list[tuple[tuple[int, ...], int, Path, str]] = []
    for root, priority in candidates:
        manifest = root / ".claude-plugin" / "plugin.json"
        if not manifest.exists():
            manifest = root / "plugin.json"
        if not (root / "skills" / "poteto-mode" / "SKILL.md").exists() or not manifest.exists():
            continue
        try:
            data = json.loads(manifest.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        version = str(data.get("version", "0"))
        key = tuple(int(x) for x in re.findall(r"\d+", version)) or (0,)
        found.append((key, priority, root, version))
    if not found:
        return None
    found.sort(key=lambda item: (item[0], item[1], str(item[2])))
    _, _, root, version = found[-1]
    return PstackInstall(root=root.resolve(), version=version)


@dataclass
class ClaudeRun:
    argv: list[str]
    cwd: str
    proc: proc.ProcResult
    events: list[dict] = field(default_factory=list)
    result: dict | None = None

    @property
    def text(self) -> str:
        return str((self.result or {}).get("result", ""))

    @property
    def session_id(self) -> str | None:
        value = (self.result or {}).get("session_id")
        return str(value) if value else None

    @property
    def is_error(self) -> bool:
        if self.result is None:
            return True
        return bool(self.result.get("is_error")) or self.proc.returncode != 0

    @property
    def models(self) -> dict:
        return dict((self.result or {}).get("modelUsage", {}))

    @property
    def cost_usd(self) -> float:
        try:
            return float((self.result or {}).get("total_cost_usd", 0.0))
        except (TypeError, ValueError):
            return 0.0

    @property
    def turns(self) -> int:
        try:
            return int((self.result or {}).get("num_turns", 0))
        except (TypeError, ValueError):
            return 0

    @property
    def permission_denials(self) -> list[dict]:
        return list((self.result or {}).get("permission_denials", []))


def build_prompt(
    task: str,
    checks: list[str],
    *,
    use_pstack: bool = True,
    checks_revealed: bool = True,
    owned_paths: tuple[str, ...] = (),
    extra: str = "",
) -> str:
    body = task.strip()
    if use_pstack and not body.startswith("/"):
        body = f"/pstack:poteto-mode {body}"
    lines = [
        body,
        "",
        "Run constraints:",
        "- Work only inside the current worktree. Do not modify the parent checkout.",
        "- Do not commit or push unless this brief explicitly asks for it.",
    ]
    if checks and checks_revealed:
        lines.append("- Acceptance checks the orchestrator will run:")
        lines.extend(f"  - `{check}`" for check in checks)
    elif checks:
        lines.append(
            "- An independent acceptance check will run after you stop. Reproduce the "
            "behavior and verify it yourself; the check command is not disclosed."
        )
    else:
        lines.append(
            "- No automated acceptance check was supplied. Reproduce the behavior and "
            "report exact evidence; the run will be marked unverified."
        )
    lines.extend(
        [
            "- Finish with a concise evidence report: changes made, commands run, observed "
            "output, and anything still unverified.",
        ]
    )
    if owned_paths:
        lines.append(
            "- This parallel slice owns only these paths: "
            + ", ".join(f"`{path}`" for path in owned_paths)
            + ". Do not modify any other path."
        )
    if use_pstack:
        lines.extend(
            [
                "",
                "Harness compatibility (verified in milestone 0):",
                "- This gateway rejects PStack's default `poteto-agent` model slug. For every "
                "`poteto-agent` spawn, use subagent_type `codepilot-worker` and pass no model "
                "override. It inherits this session's DeepSeek model and follows the same "
                "PStack skill. Keep the brief and acceptance criteria unchanged.",
            ]
        )
    if extra.strip():
        lines.extend(["", extra.strip()])
    return "\n".join(lines)


def build_argv(
    prompt: str,
    *,
    claude_bin: str = "claude",
    model: str | None = None,
    max_turns: int = 40,
    allowed_tools: tuple[str, ...] = (
        "Read",
        "Glob",
        "Grep",
        "Edit",
        "Write",
        "Bash",
        "Agent",
    ),
    permission_mode: str = "acceptEdits",
    add_dirs: tuple[Path, ...] = (),
    settings: Path | None = None,
    agents: Path | None = None,
    output_format: str = "stream-json",
) -> list[str]:
    argv = [
        claude_bin,
        "-p",
        prompt,
        "--output-format",
        output_format,
        "--max-turns",
        str(max_turns),
        "--permission-mode",
        permission_mode,
        "--allowedTools",
        ",".join(allowed_tools),
    ]
    if output_format == "stream-json":
        argv.append("--verbose")
    if model:
        argv.extend(["--model", model])
    for directory in add_dirs:
        argv.extend(["--add-dir", str(directory)])
    if settings:
        argv.extend(["--settings", str(settings)])
    if agents:
        argv.extend(["--agents", str(agents)])
    return argv


def parse_stream(stdout: str) -> tuple[list[dict], dict | None]:
    events: list[dict] = []
    result: dict | None = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        events.append(event)
        if event.get("type") == "result":
            result = event
    return events, result


def run_headless(
    prompt: str,
    *,
    cwd: str | Path,
    timeout: float,
    model: str | None = None,
    max_turns: int = 40,
    allowed_tools: tuple[str, ...] = (
        "Read",
        "Glob",
        "Grep",
        "Edit",
        "Write",
        "Bash",
        "Agent",
    ),
    permission_mode: str = "acceptEdits",
    add_dirs: tuple[Path, ...] = (),
    settings: Path | None = None,
    agents: Path | None = None,
    raw_stdout: Path | None = None,
    raw_stderr: Path | None = None,
) -> ClaudeRun:
    claude_bin = shutil.which("claude")
    if not claude_bin:
        raise ClaudeUnavailable("claude CLI not found on PATH")
    argv = build_argv(
        prompt,
        claude_bin=claude_bin,
        model=model,
        max_turns=max_turns,
        allowed_tools=allowed_tools,
        permission_mode=permission_mode,
        add_dirs=add_dirs,
        settings=settings,
        agents=agents,
    )
    result = proc.run(argv, cwd=cwd, timeout=timeout)
    if raw_stdout:
        raw_stdout.write_text(result.stdout)
    if raw_stderr:
        raw_stderr.write_text(result.stderr)
    events, final = parse_stream(result.stdout)
    return ClaudeRun(argv=argv, cwd=str(cwd), proc=result, events=events, result=final)