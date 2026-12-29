"""Restart Holdview: the server starts itself again in place."""
from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from holdview import server_runtime as runtime
from holdview.cli import main
from holdview.remote import LAPTOP_ONLY_PATHS
from holdview.server import App, make_server


def _post(base: str, path: str, token: str | None = None) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json"}
    if token is not None:
        headers["X-Holdview-Session"] = token
    request = urllib.request.Request(base + path, data=b"{}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


@pytest.fixture
def running_app(store):
    app = App(store, session_token="token")
    httpd = make_server(app, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()
    app.jobs.close()


def test_restart_is_unavailable_without_a_running_server(running_app):
    _, base = running_app
    status, body = _post(base, "/api/restart", "token")
    assert status == 404 and body["ok"] is False


def test_restart_needs_the_page_token(running_app):
    app, base = running_app
    calls: list[int] = []
    app.request_restart = lambda: calls.append(1)
    assert _post(base, "/api/restart", "wrong")[0] == 403
    assert _post(base, "/api/restart", None)[0] == 403
    assert calls == []


def test_restart_is_refused_while_an_agent_is_working(running_app):
    app, base = running_app
    calls: list[int] = []
    app.request_restart = lambda: calls.append(1)
    app.jobs.jobs["job-1"] = {"id": "job-1", "status": "running"}
    status, body = _post(base, "/api/restart", "token")
    assert status == 409 and "agent" in body["error"] and calls == []

    app.jobs.jobs["job-1"]["status"] = "completed"
    assert _post(base, "/api/restart", "token") == (200, {"ok": True})
    deadline = time.monotonic() + 5
    while not calls and time.monotonic() < deadline:
        time.sleep(0.01)
    assert calls == [1]


def test_restart_works_from_the_phone_too():
    assert "/api/restart" not in LAPTOP_ONLY_PATHS


def test_restart_command_keeps_workspace_options_and_the_port_in_use(tmp_path: Path):
    argv = runtime.restart_argv(tmp_path, 8790, remote=True, remote_https_port=8443)
    assert argv[:4] == [sys.executable, "-m", "holdview", "--data"]
    assert argv[argv.index("--data") + 1] == str(tmp_path.resolve())
    assert argv[argv.index("--port") + 1] == "8790"
    assert "--no-browser" in argv
    assert "--remote" in argv
    assert argv[argv.index("--remote-https-port") + 1] == "8443"

    plain = runtime.restart_argv(tmp_path, 8788)
    assert "--remote" not in plain and "--remote-https-port" not in plain


def test_cli_shuts_down_cleanly_then_restarts_on_the_same_port(store, monkeypatch: pytest.MonkeyPatch):
    restarted: list[list[str]] = []
    monkeypatch.setattr(runtime, "restart_process", restarted.append)
    app = App(store, session_token="token")
    httpd = make_server(app, 0)
    port = httpd.server_address[1]
    monkeypatch.setattr("holdview.server.App", lambda s, **kwargs: app)
    monkeypatch.setattr("holdview.server.make_server", lambda a, p, **kw: httpd)

    thread = threading.Thread(
        target=main,
        args=(["--data", str(store.root), "serve", "--port", str(port), "--no-browser"],),
        daemon=True,
    )
    thread.start()
    record = runtime.record_path(store.root, port)
    deadline = time.monotonic() + 10
    while not record.is_file() and time.monotonic() < deadline:
        time.sleep(0.02)
    assert record.is_file()

    assert _post(f"http://127.0.0.1:{port}", "/api/restart", "token") == (200, {"ok": True})
    thread.join(timeout=10)
    assert not thread.is_alive()
    assert not record.exists()
    assert len(restarted) == 1
    argv = restarted[0]
    assert argv[argv.index("--port") + 1] == str(port)
    assert argv[argv.index("--data") + 1] == str(store.root.resolve())
    assert "--no-browser" in argv


def test_session_check_tells_an_old_page_when_a_new_run_answers(running_app):
    _, base = running_app

    def current(token: str) -> bool:
        with urllib.request.urlopen(base + "/api/session?token=" + token, timeout=10) as response:
            body = json.loads(response.read())
            assert response.headers["Cache-Control"] == "no-store"
        assert set(body) == {"ok", "current"}
        return body["current"]

    assert current("token") is True
    assert current("older-run") is False
    assert current("") is False


def test_index_embeds_the_current_session_token(running_app):
    _, base = running_app
    with urllib.request.urlopen(base + "/", timeout=10) as response:
        html = response.read().decode("utf-8")
    assert '<meta name="holdview-session" content="token" />' in html
