"""Docker-isolated agent execution.

The container sees only the run worktree, the PStack plugin tree (read-only), the
per-run settings (read-only), and a writable scratch home. Host credentials are
passed as environment variables, never written to the image.
"""

from __future__ import annotations

import json
import os
import shlex
import uuid
from pathlib import Path

from . import checks, claude, proc, settings, worker

IMAGE = "codepilot-agent:dev"
DOCKERFILE = Path(__file__).resolve().parents[2] / "docker" / "agent.Dockerfile"


def available() -> bool:
    check = proc.run(["docker", "info", "--format", "{{.ServerVersion}}"], timeout=30)
    return check.ok


def image_exists() -> bool:
    return proc.run(["docker", "image", "inspect", IMAGE], timeout=30).ok


def build_image(*, force: bool = False, timeout: float = 1800) -> proc.ProcResult:
    if image_exists() and not force:
        return proc.run(["true"], timeout=5)
    return proc.run(
        ["docker", "build", "-f", str(DOCKERFILE), "-t", IMAGE, str(DOCKERFILE.parent)],
        timeout=timeout,
    )


def _pass_env(name: str, env_source: dict[str, str] | None = None) -> list[str]:
    """Pass an env var through by name so secrets never appear in argv or reports."""
    source = env_source if env_source is not None else os.environ
    return ["-e", name] if source.get(name) else []


def _host_settings_env() -> dict[str, str]:
    """Read env vars from ~/.claude/settings.json as fallback below process env."""
    merged = dict(os.environ)
    settings_path = Path.home() / ".claude" / "settings.json"
    if settings_path.exists():
        try:
            data = json.loads(settings_path.read_text())
        except (OSError, json.JSONDecodeError):
            data = {}
        for key, value in (data.get("env") or {}).items():
            merged.setdefault(key, str(value))
    return merged


def _container_settings(
    path: Path,
    *,
    subagent_model: str | None,
    allowed_dirs: tuple[str, ...] = (),
) -> Path:
    env = {
        "CODEPILOT_WORKTREE": "/workspace",
        "CODEPILOT_STATE_DIR": "/codepilot-run",
        "CODEPILOT_ALLOWED_DIRS": os.pathsep.join(allowed_dirs),
    }
    if subagent_model:
        env["CLAUDE_CODE_SUBAGENT_MODEL"] = subagent_model
    payload = {
        "env": env,
        "hooks": {
            "PreToolUse": [
                {
                    "hooks": [
                        {
                            "type": "command",
                            "command": (
                                "env PYTHONPATH=/codepilot-src "
                                "python3 -m codepilot.guard"
                            ),
                            "timeout": 10,
                        }
                    ]
                }
            ]
        },
    }
    path.write_text(json.dumps(payload, indent=2) + "\n")
    return path


def build_argv(
    prompt: str,
    *,
    worktree: Path,
    run_dir: Path,
    pstack_root: Path | None,
    run_id: str,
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
    subagent_model: str | None = None,
    name: str | None = None,
    write_files: bool = True,
    env_source: dict[str, str] | None = None,
) -> list[str]:
    docker_dir = run_dir / "docker"
    if write_files:
        docker_dir.mkdir(parents=True, exist_ok=True)
        home = docker_dir / "home"
        home.mkdir(exist_ok=True)
        _container_settings(
            docker_dir / "settings.json",
            subagent_model=subagent_model,
            allowed_dirs=("/pstack",) if pstack_root else (),
        )
        if pstack_root:
            worker.write_agents_file(docker_dir / "agents.json", Path("/pstack"))
    else:
        home = docker_dir / "home"

    container_name = name or f"codepilot-{run_id}"
    argv = [
        "docker",
        "run",
        "--rm",
        "--init",
        "--name",
        container_name,
        "--label",
        f"codepilot.run={run_id}",
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--pids-limit",
        "512",
        "-e",
        "HOME=/tmp/agent-home",
        "-v",
        f"{worktree.resolve()}:/workspace",
    ]
    if pstack_root:
        argv.extend(["-v", f"{pstack_root.resolve()}:/pstack:ro"])
    argv.extend(
        [
            "-v",
            f"{docker_dir.resolve()}:/codepilot-run:ro",
            "-v",
            f"{settings.package_src().resolve()}:/codepilot-src:ro",
            "-v",
            f"{home.resolve()}:/tmp/agent-home",
            "-w",
            "/workspace",
        ]
    )
    for name_to_pass in (
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_MODEL",
        "ANTHROPIC_DEFAULT_HAIKU_MODEL",
        "ANTHROPIC_DEFAULT_SONNET_MODEL",
        "ANTHROPIC_DEFAULT_OPUS_MODEL",
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS",
    ):
        argv.extend(_pass_env(name_to_pass, env_source))

    argv.append(IMAGE)
    argv.extend(
        [
            "claude",
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--max-turns",
            str(max_turns),
            "--permission-mode",
            "acceptEdits",
            "--allowedTools",
            ",".join(allowed_tools),
            "--settings",
            "/codepilot-run/settings.json",
        ]
    )
    if pstack_root:
        argv.extend(
            [
                "--add-dir",
                "/pstack",
                "--plugin-dir",
                "/pstack",
                "--agents",
                "/codepilot-run/agents.json",
            ]
        )
    if model:
        argv.extend(["--model", model])
    return argv


def run_claude(
    prompt: str,
    *,
    worktree: Path,
    run_dir: Path,
    pstack_root: Path | None,
    run_id: str,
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
    subagent_model: str | None = None,
    raw_stdout: Path | None = None,
    raw_stderr: Path | None = None,
) -> claude.ClaudeRun:
    if not available():
        raise RuntimeError("Docker daemon is not reachable")
    if not image_exists():
        build = build_image()
        if not build.ok:
            raise RuntimeError(f"docker image build failed: {build.stderr[-1000:]}")
    name = f"codepilot-{run_id}"
    host_env = _host_settings_env()
    argv = build_argv(
        prompt,
        worktree=worktree,
        run_dir=run_dir,
        pstack_root=pstack_root,
        run_id=run_id,
        model=model,
        max_turns=max_turns,
        allowed_tools=allowed_tools,
        subagent_model=subagent_model,
        name=name,
        env_source=host_env,
    )
    result = proc.run(argv, cwd=worktree, env=host_env, timeout=timeout)
    if result.timed_out:
        proc.run(["docker", "rm", "-f", name], timeout=30)
    if raw_stdout:
        raw_stdout.write_text(result.stdout)
    if raw_stderr:
        raw_stderr.write_text(result.stderr)
    events, final = claude.parse_stream(result.stdout)
    return claude.ClaudeRun(argv=argv, cwd=str(worktree), proc=result, events=events, result=final)


def describe() -> str:
    return shlex.join(
        [
            "docker",
            "run",
            "--rm",
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "-v",
            "<worktree>:/workspace",
            "-v",
            "<pstack>:/pstack:ro",
            IMAGE,
            "claude",
            "-p",
            "<prompt>",
        ]
    )


def check_argv(check: checks.Check, worktree: Path, *, name: str | None = None) -> list[str]:
    argv = [
        "docker",
        "run",
        "--rm",
        "--init",
    ]
    if name:
        argv.extend(["--name", name])
    argv.extend(
        [
            "--user",
            f"{os.getuid()}:{os.getgid()}",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            "512",
            "-e",
            "HOME=/tmp/agent-home",
            "-v",
            f"{worktree.resolve()}:/workspace",
            "-w",
            "/workspace",
            IMAGE,
            "/bin/bash",
            "-c",
            check.command,
        ]
    )
    return argv


def run_check(check: checks.Check, worktree: Path) -> checks.CheckResult:
    name = f"codepilot-check-{uuid.uuid4().hex[:12]}"
    result = proc.run(check_argv(check, worktree, name=name), timeout=check.timeout_s)
    if result.timed_out:
        proc.run(["docker", "rm", "-f", name], timeout=30)
    return checks.CheckResult(
        name=check.name,
        command=check.command,
        returncode=result.returncode,
        duration_s=result.duration_s,
        timed_out=result.timed_out,
        stdout=result.stdout,
        stderr=result.stderr,
    )


def run_checks(checks_list: list[checks.Check], worktree: Path) -> list[checks.CheckResult]:
    return [run_check(check, worktree) for check in checks_list]