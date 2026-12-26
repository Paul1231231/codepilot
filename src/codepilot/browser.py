"""Runtime verification through Playwright, with optional app startup."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from . import proc

RUNTIME_DIR = Path(
    os.environ.get("CODEPILOT_RUNTIME_DIR", Path(__file__).resolve().parents[2] / "runtime")
)
VERIFY_SCRIPT = RUNTIME_DIR / "verify.mjs"


class BrowserUnavailable(RuntimeError):
    pass


class ServerError(RuntimeError):
    pass


def available() -> bool:
    node = proc.run(["node", "--version"], timeout=20)
    if not node.ok or not (RUNTIME_DIR / "node_modules" / "playwright").exists():
        return False
    return VERIFY_SCRIPT.exists()


def version() -> str | None:
    if not available():
        return None
    result = proc.run(
        ["node", "-e", "console.log(require('playwright/package.json').version)"],
        cwd=RUNTIME_DIR,
        timeout=20,
    )
    return result.stdout.strip() if result.ok else None


def _probe(url: str, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return 200 <= response.status < 500
    except urllib.error.HTTPError as exc:
        return 200 <= exc.code < 500
    except (urllib.error.URLError, OSError):
        return False


@dataclass
class Server:
    process: subprocess.Popen
    url: str
    log_path: Path
    _log_handle: object | None = None

    def stop(self) -> None:
        try:
            if self.process.poll() is None:
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                    self.process.wait(timeout=10)
                except ProcessLookupError:
                    pass
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.process.wait(timeout=5)
        finally:
            if self._log_handle is not None and not getattr(self._log_handle, "closed", True):
                self._log_handle.close()


def start_server(
    command: str,
    *,
    cwd: str | Path,
    url: str,
    ready_timeout: float = 30,
    log_path: str | Path | None = None,
) -> Server:
    if ready_timeout <= 0:
        raise ValueError("ready_timeout must be positive")
    target = Path(log_path) if log_path else Path(cwd) / ".codepilot-server.log"
    target.parent.mkdir(parents=True, exist_ok=True)
    log = target.open("w")
    process = subprocess.Popen(
        ["/bin/bash", "-c", command],
        cwd=str(cwd),
        stdout=log,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    deadline = time.monotonic() + ready_timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            log.close()
            tail = target.read_text(errors="replace")[-2000:]
            raise ServerError(f"server exited {process.returncode} before becoming ready:\n{tail}")
        if _probe(url):
            return Server(process=process, url=url, log_path=target, _log_handle=log)
        time.sleep(0.25)
    Server(process=process, url=url, log_path=target, _log_handle=log).stop()
    tail = target.read_text(errors="replace")[-2000:]
    raise ServerError(f"server did not become ready at {url} within {ready_timeout}s:\n{tail}")


def verify_spec(
    spec_path: str | Path,
    *,
    cwd: str | Path | None = None,
    timeout: float = 180,
) -> dict:
    if not available():
        raise BrowserUnavailable(
            "Playwright runtime is not installed; run `npm install` in runtime/ and "
            "`npx playwright install chromium`"
        )
    result = proc.run(
        ["node", str(VERIFY_SCRIPT), str(Path(spec_path).resolve())],
        cwd=cwd or RUNTIME_DIR,
        timeout=timeout,
    )
    if not result.stdout.strip():
        raise RuntimeError(f"playwright produced no output: {result.stderr[-2000:]}")
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"playwright output was not JSON: {result.stdout[:1000]}") from exc
    payload["exit_code"] = result.returncode
    payload["duration_s"] = result.duration_s
    payload["stderr"] = result.stderr[-4000:]
    return payload


def prepare_spec(
    source: dict,
    *,
    artifact_dir: Path,
    url: str | None = None,
) -> dict:
    spec = dict(source)
    if url:
        spec["url"] = url
    spec["artifact_dir"] = str(artifact_dir)
    return spec


def run(
    source: dict,
    *,
    cwd: str | Path,
    artifact_dir: Path,
    start_command: str | None = None,
    url: str | None = None,
    ready_timeout: float = 30,
    timeout: float = 180,
) -> dict:
    """Optionally start the app, run the spec, and always stop the server."""
    artifact_dir.mkdir(parents=True, exist_ok=True)
    effective_url = url or source.get("url")
    if start_command and not effective_url:
        raise ValueError("--start requires a URL")
    spec = prepare_spec(source, artifact_dir=artifact_dir, url=effective_url)
    spec_path = artifact_dir / "spec.json"
    spec_path.write_text(json.dumps(spec, indent=2) + "\n")

    server: Server | None = None
    try:
        if start_command:
            server = start_server(
                start_command,
                cwd=cwd,
                url=effective_url,
                ready_timeout=ready_timeout,
                log_path=artifact_dir / "server.log",
            )
        result = verify_spec(spec_path, cwd=cwd, timeout=timeout)
    finally:
        if server:
            server.stop()
    (artifact_dir / "browser.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def spec_from_feature_map(path: str | Path, feature: str) -> dict:
    """Read a feature from ``codepilot.features.json`` and return its spec."""
    data = json.loads(Path(path).read_text())
    features = data.get("features", [])
    for item in features:
        if item.get("name") == feature:
            merged = dict(data.get("defaults", {}))
            merged.update(item)
            default_steps = list(data.get("defaults", {}).get("steps", []))
            feature_steps = list(item.get("steps", []))
            if default_steps or feature_steps:
                merged["steps"] = default_steps + feature_steps
            return merged
    names = ", ".join(str(item.get("name")) for item in features) or "(none)"
    raise KeyError(f"feature {feature!r} not found; available: {names}")


def parsed_origin(url: str) -> str:
    parts = urlparse(url)
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else url