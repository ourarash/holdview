"""Stop only the Holdview server listening on the requested local port."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from holdview.server_runtime import record_path, read_record, process_started, forget_server
from holdview.workspace import MissingWorkspaceError, resolve_workspace


OTHER_COMMANDS = {'init', 'demo', 'status', 'import', 'import-merrill', 'merrill-research',
                  'review', 'brief', 'chat', 'group', 'digest', 'investigation', 'signal',
                  'transcript', 'journal', 'refresh'}


def is_holdview_server(command):
    try:
        args = shlex.split(command)
    except ValueError:
        return False
    if not args:
        return False
    executable = Path(args.pop(0)).name.lower()
    if re.fullmatch(r'python(?:\d+(?:\.\d+)*)?', executable):
        if args[:2] == ['-m', 'holdview']:
            args = args[2:]
        elif args and Path(args[0]).name == 'holdview':
            args = args[1:]
        else:
            return False
    elif executable != 'holdview':
        return False
    # ps prints argv without quoting paths containing spaces. The optional
    # workspace can span several words, but another subcommand must never be
    # mistaken for a server just because its question contains "serve".
    if args[:1] == ['--data']:
        args = args[2:]
        while args and args[0] not in {'serve', 'open', 'new'}:
            if args[0] in OTHER_COMMANDS or args[0].startswith('-'):
                return False
            args = args[1:]
    elif args and args[0].startswith('--data='):
        args = args[1:]
        while args and args[0] not in {'serve', 'open', 'new'}:
            if args[0] in OTHER_COMMANDS or args[0].startswith('-'):
                return False
            args = args[1:]
    return not args or args[0] in {'serve', 'open', 'new'}


def run_command(args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=5)
    except subprocess.TimeoutExpired:
        raise ValueError(f'{args[0]} timed out while checking the running server') from None


def listening_pids(port):
    if not shutil.which('lsof'):
        raise ValueError('Stopping Holdview requires lsof, which is included with macOS; install lsof on Linux')
    result = run_command(['lsof', '-nP', '-t', '-a', f'-iTCP:{port}', '-sTCP:LISTEN'])
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return set()
    if result.returncode or result.stderr.strip():
        raise ValueError('Could not inspect the listening server with lsof')
    values = result.stdout.split()
    if any(not p.isdecimal() or int(p) <= 1 for p in values):
        raise ValueError('lsof returned an invalid process ID; no process was stopped')
    return {int(p) for p in values}


def check_server(pid):
    result = run_command(['ps', '-ww', '-p', str(pid), '-o', 'uid=', '-o', 'command='])
    if result.returncode == 1 and not result.stdout.strip() and not result.stderr.strip():
        return False  # It exited between the port and process checks.
    fields = result.stdout.strip().split(None, 1)
    if (result.returncode or len(fields) != 2 or not fields[0].isdecimal()
            or int(fields[0]) != os.getuid() or not is_holdview_server(fields[1])):
        raise ValueError(f'Refusing to stop PID {pid}: it is not a Holdview server owned by your user')
    return True


def stop_server(port, *, expected_pid=None, expected_started=None):
    pids = listening_pids(port)
    if expected_pid is not None:
        pids &= {expected_pid}
    if not pids:
        return f'Holdview is not running on port {port}.'
    # Validate every listener before sending any signal; never kill by a broad
    # process-name match or by port number alone.
    targets = {pid for pid in pids if check_server(pid)}
    for pid in targets:
        if pid in listening_pids(port) and check_server(pid):
            if expected_started is not None and process_started(pid) != expected_started:
                return f'The saved Holdview instance is no longer running on port {port}.'
            try:
                os.kill(pid, signal.SIGINT)  # Same cleanup path as Ctrl-C.
            except ProcessLookupError:
                pass
    deadline = time.monotonic() + 10
    def still_exiting():
        if expected_pid is None or expected_started is None:
            return False
        try:
            return process_started(expected_pid) == expected_started
        except ValueError:
            return False
    while listening_pids(port) & targets or still_exiting():
        if time.monotonic() >= deadline:
            raise ValueError(f'Holdview on port {port} has not stopped after 10 seconds; check its terminal')
        time.sleep(.1)
    return f'Stopped Holdview on port {port}.'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8788)
    parser.add_argument('--workspace', type=Path, help='Use the actual port saved for this workspace')
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error('--port must be between 0 and 65535')
    try:
        try:
            path = record_path(resolve_workspace(args.workspace), args.port)
        except MissingWorkspaceError:
            path = None  # Its server record is gone too; a running server can still be stopped by port.
        record = read_record(path) if path else None
        if record:
            print(stop_server(record['port'], expected_pid=record['pid'], expected_started=record['started']))
            forget_server(path, record)
        elif args.port:
            print(stop_server(args.port))
        else:
            print('No saved Holdview instance is running for this workspace.')
    except (ValueError, OSError) as exc:
        print(f'Holdview: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
