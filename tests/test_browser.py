import json
import socket

from codepilot import browser


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_feature_map_merges_defaults(tmp_path):
    path = tmp_path / "codepilot.features.json"
    path.write_text(
        json.dumps(
            {
                "defaults": {
                    "viewport": {"width": 800, "height": 600},
                    "steps": [{"action": "goto", "url": "/"}],
                },
                "features": [
                    {
                        "name": "reveal",
                        "url": "http://localhost:3000",
                        "steps": [{"action": "click", "selector": "#x"}],
                    }
                ],
            }
        )
    )
    spec = browser.spec_from_feature_map(path, "reveal")
    assert spec["viewport"]["width"] == 800
    assert spec["url"] == "http://localhost:3000"
    assert [step["action"] for step in spec["steps"]] == ["goto", "click"]
    try:
        browser.spec_from_feature_map(path, "missing")
    except KeyError as exc:
        assert "available: reveal" in str(exc)
    else:
        raise AssertionError("expected KeyError")


def test_browser_run_starts_app_clicks_and_screenshots(tmp_path):
    (tmp_path / "index.html").write_text(
        """<!doctype html>
<html><body>
<button id="reveal" onclick="document.getElementById('out').textContent='Hello Ada'">
  Reveal
</button>
<div id="out"></div>
</body></html>"""
    )
    port = free_port()
    source = {
        "url": f"http://127.0.0.1:{port}/",
        "steps": [
            {"action": "goto", "url": "/"},
            {"action": "click", "selector": "#reveal"},
            {"action": "expect_text", "selector": "#out", "text": "Hello Ada"},
            {"action": "screenshot", "path": "final.png"},
        ],
    }
    artifacts = tmp_path / "artifacts"
    result = browser.run(
        source,
        cwd=tmp_path,
        artifact_dir=artifacts,
        start_command=f"python3 -m http.server {port} --bind 127.0.0.1",
        ready_timeout=10,
        timeout=60,
    )
    assert result["ok"] is True, result
    assert result["failure"] is None
    assert (artifacts / "final.png").exists()
    assert (artifacts / "browser.json").exists()
    assert (artifacts / "server.log").exists()


def test_start_server_early_exit_and_invalid_timeout(tmp_path):
    try:
        browser.start_server("true", cwd=tmp_path, url="http://127.0.0.1:1/", ready_timeout=0)
    except ValueError as exc:
        assert "positive" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    try:
        browser.start_server(
            "echo boom && exit 3",
            cwd=tmp_path,
            url="http://127.0.0.1:1/",
            ready_timeout=5,
            log_path=tmp_path / "srv.log",
        )
    except browser.ServerError as exc:
        assert "exited 3" in str(exc)
        assert "boom" in str(exc)
    else:
        raise AssertionError("expected ServerError")