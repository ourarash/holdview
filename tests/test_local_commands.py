"""Local launch shortcuts stop only the selected Holdview listener."""
from importlib.util import module_from_spec, spec_from_file_location
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location('stop_holdview', ROOT / 'scripts/stop_holdview.py')
commands = module_from_spec(spec)
spec.loader.exec_module(commands)


@pytest.mark.parametrize('command', [
    '/code/.venv/bin/holdview --data /tmp/workspace serve --port 8788',
    '/code/.venv/bin/python /code/.venv/bin/holdview --data=/tmp/workspace serve',
    '/usr/bin/python3.13 -m holdview --data /tmp/workspace serve --no-browser',
    '/usr/bin/python3 -m holdview --data /tmp/private workspace serve --port 8788',
    'holdview serve',
    'holdview',
    'holdview --data /tmp/workspace open /tmp/workspace --no-browser',
    'holdview new /tmp/empty --no-browser',
])
def test_recognizes_server_entry_points(command):
    assert commands.is_holdview_server(command)


@pytest.mark.parametrize('command', [
    'python3 -m http.server 8788',
    'python3 notes.py holdview serve',
    'other-app --description "holdview serve"',
    'holdview chat "serve"',
    'holdview --data /tmp/workspace status',
    'holdview --data /tmp/private workspace chat serve',
    'uv run holdview serve',  # The wrapper is not the process owning the socket.
    'holdview serve "',
])
def test_rejects_other_processes_and_non_server_commands(command):
    assert not commands.is_holdview_server(command)


def test_checks_every_listener_before_signalling_anything(monkeypatch):
    monkeypatch.setattr(commands, 'listening_pids', lambda port: {100, 200})
    def inspect(args):
        command = 'holdview serve' if args[args.index('-p') + 1] == '100' else 'python3 -m http.server'
        return SimpleNamespace(returncode=0, stdout=f'{os.getuid()} {command}', stderr='')
    monkeypatch.setattr(commands, 'run_command', inspect)
    monkeypatch.setattr(commands.os, 'kill', lambda *args: pytest.fail('Must not signal any process'))
    with pytest.raises(ValueError, match='Refusing to stop PID 200'):
        commands.stop_server(8788)


def test_refuses_another_users_server(monkeypatch):
    monkeypatch.setattr(commands, 'run_command', lambda args: SimpleNamespace(
        returncode=0, stdout=f'{os.getuid() + 1} holdview serve', stderr=''))
    with pytest.raises(ValueError, match='owned by your user'):
        commands.check_server(100)


def test_empty_port_is_a_successful_no_op(monkeypatch, capsys):
    monkeypatch.setattr(commands, 'listening_pids', lambda port: set())
    monkeypatch.setattr(commands.os, 'kill', lambda *args: pytest.fail('Nothing should be stopped'))
    assert commands.main(['--port', '8788']) == 0
    assert 'not running' in capsys.readouterr().out


def test_stop_uses_the_same_remembered_workspace_when_not_explicit(tmp_path, monkeypatch):
    from holdview.workspace import remember_workspace
    from holdview.server_runtime import remember_server
    from holdview.store import Store
    store = Store(tmp_path / 'remembered')
    remember_workspace(store.root)
    _, record = remember_server(store, 8788, 8792)
    calls = []
    monkeypatch.setattr(commands, 'stop_server', lambda port, **kw: calls.append((port, kw)) or 'Stopped')
    assert commands.main([]) == 0
    assert calls == [(8792, {'expected_pid': record['pid'], 'expected_started': record['started']})]


def test_stop_still_uses_the_port_when_the_last_workspace_is_missing(tmp_path, monkeypatch):
    from holdview.workspace import remember_workspace
    monkeypatch.chdir(tmp_path)
    remember_workspace(tmp_path / 'moved')
    calls = []
    monkeypatch.setattr(commands, 'stop_server', lambda port, **kw: calls.append((port, kw)) or 'Stopped')
    assert commands.main([]) == 0
    assert calls == [(8788, {})]
    assert not (tmp_path / 'moved').exists()


def test_signals_only_a_verified_listener_and_waits_for_its_port_to_close(monkeypatch):
    snapshots = iter([{100}, {100}, {100}, set()])
    monkeypatch.setattr(commands, 'listening_pids', lambda port: next(snapshots))
    monkeypatch.setattr(commands, 'check_server', lambda pid: True)
    signals = []
    monkeypatch.setattr(commands.os, 'kill', lambda pid, signum: signals.append((pid, signum)))
    monkeypatch.setattr(commands.time, 'sleep', lambda delay: None)
    assert commands.stop_server(8788) == 'Stopped Holdview on port 8788.'
    assert signals == [(100, signal.SIGINT)]


def test_missing_lsof_and_inspection_errors_do_not_look_like_an_empty_port(monkeypatch):
    monkeypatch.setattr(commands.shutil, 'which', lambda name: None)
    with pytest.raises(ValueError, match='requires lsof'):
        commands.listening_pids(8788)
    monkeypatch.setattr(commands.shutil, 'which', lambda name: '/usr/sbin/lsof')
    monkeypatch.setattr(commands, 'run_command', lambda args: SimpleNamespace(
        returncode=1, stdout='', stderr='permission denied'))
    with pytest.raises(ValueError, match='Could not inspect'):
        commands.listening_pids(8788)


def wait_for_port(process, port_file):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if port_file.is_file() and port_file.read_text():
            return int(port_file.read_text())
        if process.poll() is not None:
            pytest.fail(str(process.communicate()))
        time.sleep(.05)
    pytest.fail('Temporary server did not start')


def cleanup(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
    try:
        process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()


@pytest.mark.skipif(not shutil.which('make') or not shutil.which('lsof'), reason='Requires make and lsof')
@pytest.mark.parametrize('occupied', [False, True])
@pytest.mark.parametrize('remembered', [False, True])
def test_make_shortcuts_launch_and_stop_a_real_server_in_a_temporary_workspace(tmp_path, occupied, remembered):
    port_file = tmp_path / 'port'
    env = {**os.environ, 'HOLDVIEW_E2E': '1', 'HOLDVIEW_TEST_ROOT': str(tmp_path)}
    # Python stands in for uv after launch arguments have been checked below;
    # this exercises make's real variable forwarding without syncing packages.
    launcher = tmp_path / 'fake-uv'
    launcher.write_text('#!' + sys.executable + '\nimport os,sys\n'
                        'assert sys.argv[1:5] == ["run", "--extra", "claude", "holdview"]\n'
                        'os.execv(sys.executable, [sys.executable, "-m", "holdview", *sys.argv[5:]])\n')
    launcher.chmod(0o755)
    blocker = socket.socket()
    if occupied:
        blocker.bind(('127.0.0.1', 0))
        blocker.listen()
    preferred = blocker.getsockname()[1] if occupied else 0
    workspace = tmp_path / 'private workspace'
    workspace_args = [f'WORKSPACE={workspace}']
    if remembered:
        from holdview.workspace import remember_workspace
        workspace.mkdir()
        remember_workspace(workspace)
        workspace_args = []
    process = subprocess.Popen([
        'make', '--no-print-directory', 'run', f'UV={launcher}',
        *workspace_args, f'PORT={preferred}',
        f'ARGS=--no-browser --port-file {port_file}',
    ], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        port = wait_for_port(process, port_file)
        if occupied:
            assert port != preferred
        stopped = subprocess.run([
            'make', '--no-print-directory', 'stop', f'PORT={preferred}',
            *workspace_args, f'PYTHON={sys.executable}',
        ], cwd=ROOT, env=env, capture_output=True, text=True, timeout=20)
        assert stopped.returncode == 0, stopped.stderr
        assert f'Stopped Holdview on port {port}' in stopped.stdout
        assert process.wait(timeout=10) == 0
        assert (tmp_path / 'private workspace' / 'AGENTS.md').is_file()
        if occupied:
            with socket.create_connection(('127.0.0.1', preferred), timeout=1):
                pass  # The original, unrelated listener is still open.
    finally:
        cleanup(process)
        blocker.close()


def test_saved_process_identity_cannot_signal_a_reused_pid(monkeypatch):
    monkeypatch.setattr(commands, 'listening_pids', lambda port: {100})
    monkeypatch.setattr(commands, 'check_server', lambda pid: True)
    monkeypatch.setattr(commands, 'process_started', lambda pid: 'new process')
    monkeypatch.setattr(commands.os, 'kill', lambda *args: pytest.fail('PID was reused'))
    assert 'no longer running' in commands.stop_server(8790, expected_pid=100, expected_started='old process')


def test_saved_port_does_not_target_a_different_listener(monkeypatch):
    monkeypatch.setattr(commands, 'listening_pids', lambda port: {200})
    monkeypatch.setattr(commands.os, 'kill', lambda *args: pytest.fail('Different instance'))
    assert 'not running' in commands.stop_server(8790, expected_pid=100)


@pytest.mark.skipif(not shutil.which('lsof'), reason='Requires lsof')
def test_refuses_to_stop_a_real_unrelated_listener(tmp_path):
    port_file = tmp_path / 'other-port'
    code = ('from http.server import HTTPServer,SimpleHTTPRequestHandler;from pathlib import Path;import sys;'
            'server=HTTPServer(("127.0.0.1",0),SimpleHTTPRequestHandler);'
            'Path(sys.argv[1]).write_text(str(server.server_port));server.serve_forever()')
    process = subprocess.Popen([sys.executable, '-c', code, str(port_file)], cwd=tmp_path,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        port = wait_for_port(process, port_file)
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/stop_holdview.py'), '--port', str(port)],
                                capture_output=True, text=True, timeout=10)
        assert result.returncode == 1 and 'Refusing to stop' in result.stderr
        assert process.poll() is None
    finally:
        cleanup(process)
