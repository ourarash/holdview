"""Bind a local server and remember its identity for the source-checkout shortcuts."""
from __future__ import annotations

import errno
import json
import os
from pathlib import Path
import subprocess


def bind_local_server(app, preferred_port):
    from .server import make_server
    if not 0 <= preferred_port <= 65535:
        raise ValueError('Port must be between 0 and 65535')
    # Bind the real listener on each attempt, so another process cannot take
    # the port between a separate availability probe and server startup.
    candidates = [0] if preferred_port == 0 else [*range(preferred_port, min(preferred_port + 100, 65536)), 0]
    for port in candidates:
        try:
            return make_server(app, port)
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE or port == 0:
                raise


def record_path(workspace, preferred_port):
    return Path(workspace).expanduser().resolve() / f'.holdview-server-{preferred_port}.json'


def process_started(pid):
    try:
        result = subprocess.run(['ps', '-p', str(pid), '-o', 'lstart='],
                                capture_output=True, text=True, timeout=5,
                                env={**os.environ, 'LC_ALL': 'C', 'TZ': 'UTC'})
    except (OSError, subprocess.TimeoutExpired):
        raise ValueError(f'Could not verify when server PID {pid} started') from None
    if result.returncode or not result.stdout.strip():
        raise ValueError(f'Could not verify when server PID {pid} started')
    return result.stdout.strip()


def remember_server(store, preferred_port, port):
    record = {'pid': os.getpid(), 'port': port, 'started': process_started(os.getpid())}
    path = store.write(record_path(store.root, preferred_port).name, json.dumps(record))
    return path, record


def read_record(path):
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    except ValueError:
        raise ValueError('The saved server record is invalid; specify the actual port to stop it') from None
    if (not isinstance(raw, dict) or type(raw.get('pid')) is not int or raw['pid'] <= 1
            or type(raw.get('port')) is not int or not 1 <= raw['port'] <= 65535
            or not isinstance(raw.get('started'), str) or not raw['started']):
        raise ValueError('The saved server record is invalid; specify the actual port to stop it')
    return raw


def forget_server(path, record):
    try:
        if read_record(path) == record:
            path.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass  # Do not remove a newer server's record or mask shutdown cleanup.
