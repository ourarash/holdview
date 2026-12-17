import errno
import json
import os
from types import SimpleNamespace

import pytest

from holdview import server_runtime as runtime
from holdview.cli import main


def test_binding_skips_occupied_ports_without_a_probe_race(monkeypatch):
    attempts = []
    server = object()
    def bind(app, port):
        attempts.append(port)
        if port in {8788, 8789}:
            raise OSError(errno.EADDRINUSE, 'Address in use')
        return server
    monkeypatch.setattr('holdview.server.make_server', bind)
    assert runtime.bind_local_server(None, 8788) is server
    assert attempts == [8788, 8789, 8790]


@pytest.mark.parametrize('preferred', [0, 65535])
def test_ephemeral_selection_and_upper_port_boundary(monkeypatch, preferred):
    attempts = []
    def bind(app, port):
        attempts.append(port)
        if port:
            raise OSError(errno.EADDRINUSE, 'Address in use')
        return 'server'
    monkeypatch.setattr('holdview.server.make_server', bind)
    assert runtime.bind_local_server(None, preferred) == 'server'
    assert attempts == ([0] if preferred == 0 else [65535, 0])


def test_non_conflict_errors_are_not_hidden_by_port_fallback(monkeypatch):
    attempts = []
    def bind(app, port):
        attempts.append(port)
        raise OSError(errno.EACCES, 'Permission denied')
    monkeypatch.setattr('holdview.server.make_server', bind)
    with pytest.raises(OSError, match='Permission denied'):
        runtime.bind_local_server(None, 8788)
    assert attempts == [8788]


def test_runtime_record_tracks_the_process_and_preserves_a_newer_instance(store):
    path, record = runtime.remember_server(store, 8788, 8790)
    assert runtime.read_record(path) == record
    assert record['pid'] == os.getpid() and record['port'] == 8790
    newer = {**record, 'pid': record['pid'] + 1, 'port': 8791}
    path.write_text(json.dumps(newer))
    runtime.forget_server(path, record)
    assert runtime.read_record(path) == newer
    runtime.forget_server(path, newer)
    assert runtime.read_record(path) is None


@pytest.mark.parametrize('raw', ['{', '[]', '{"pid":true,"port":8788,"started":"today"}'])
def test_invalid_runtime_record_is_not_used_to_stop_a_process(tmp_path, raw):
    path = tmp_path / 'record.json'
    path.write_text(raw)
    with pytest.raises(ValueError, match='saved server record is invalid'):
        runtime.read_record(path)


def test_cli_opens_the_actual_port_and_cleans_its_runtime_record(store, monkeypatch, capsys):
    closed = []
    app = SimpleNamespace(jobs=SimpleNamespace(close=lambda: closed.append('jobs')))
    def serve_forever(**kwargs):
        record = runtime.read_record(runtime.record_path(store.root, 8788))
        assert record['port'] == 8790
        raise KeyboardInterrupt
    server = SimpleNamespace(server_address=('127.0.0.1', 8790), serve_forever=serve_forever,
                             server_close=lambda: closed.append('server'))
    def bind(app, port):
        if port != 8790:
            raise OSError(errno.EADDRINUSE, 'Address in use')
        return server
    monkeypatch.setattr('holdview.server.App', lambda store, **kwargs: app)
    monkeypatch.setattr('holdview.server.make_server', bind)
    opened = []
    monkeypatch.setattr('holdview.cli.webbrowser.open', opened.append)
    main(['--data', str(store.root), 'serve'])
    assert opened == ['http://127.0.0.1:8790']
    assert 'using 8790 instead' in capsys.readouterr().out
    assert closed == ['server', 'jobs']
    assert not runtime.record_path(store.root, 8788).exists()
