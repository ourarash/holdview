#!/usr/bin/env python3
"""Import broker downloads into the running Holdview, the way the Import dialog does; or print the refresh plan.

    python3 scripts/holdview_import.py plan
    python3 scripts/holdview_import.py positions FILE [--as-of YYYY-MM-DD] [--cash 725.50]
    python3 scripts/holdview_import.py lots FILE...          # Fidelity or Schwab lot files; Schwab Equity Details too
    python3 scripts/holdview_import.py activity FILE --start YYYY-MM-DD --end YYYY-MM-DD [--account ID]
    python3 scripts/holdview_import.py closed FILE

Each import prints one JSON line with Holdview's answer. An exact repeat is reported as a duplicate and adds nothing.
Standard library only; talks to http://127.0.0.1:8788 unless HOLDVIEW_URL says otherwise.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get('HOLDVIEW_URL', 'http://127.0.0.1:8788').rstrip('/')


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(URL + path, data=data, headers={'Content-Type': 'application/json', 'Origin': URL})
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        text = exc.read().decode(errors='replace')
        try:
            return {'error': json.loads(text).get('error', text)}
        except ValueError:
            return {'error': text[:500]}
    except urllib.error.URLError as exc:
        sys.exit(f'Holdview is not running at {URL} ({exc.reason}). Start it with: make run')


def content(path):
    path = Path(path).expanduser()
    if path.suffix.lower() == '.xlsx':
        converted = call('/api/import/xlsx', {'data': base64.b64encode(path.read_bytes()).decode()})
        if 'error' in converted:
            sys.exit(f"{path.name}: {converted['error']}")
        return converted['content'], path.with_suffix('.csv').name
    return path.read_text(encoding='utf-8-sig'), path.name


def send(path, metadata=None):
    text, name = content(path)
    result = call('/api/import', {'content': text, 'filename': name, **({'metadata': metadata} if metadata else {})})
    result.pop('state', None)
    print(json.dumps({'file': str(path), **result}))
    return 'error' not in result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('plan', help='What still needs downloading')
    positions = sub.add_parser('positions')
    positions.add_argument('file')
    positions.add_argument('--as-of', default='')
    positions.add_argument('--cash', default='', help='Equity Award Center cash, which its export leaves out')
    lots = sub.add_parser('lots')
    lots.add_argument('files', nargs='+')
    activity = sub.add_parser('activity')
    activity.add_argument('file')
    activity.add_argument('--start', required=True)
    activity.add_argument('--end', required=True)
    activity.add_argument('--account', default='', help="Schwab account the history belongs to, when its file name doesn't say")
    closed = sub.add_parser('closed')
    closed.add_argument('file')
    args = parser.parse_args(argv)
    if args.command == 'plan':
        print(json.dumps(call('/api/broker-refresh/plan'), indent=2))
        return 0
    if args.command == 'positions':
        metadata = {'part': 'positions', **({'as_of': args.as_of} if args.as_of else {}), **({'cash': args.cash} if args.cash else {})}
        return 0 if send(args.file, metadata) else 1
    if args.command == 'lots':
        ok = True
        for file in args.files:
            # A Schwab Equity Details spreadsheet holds both the holding and its lots: lots are its second part.
            ok &= send(file, {'part': 'lots'} if file.lower().endswith('.xlsx') else None)
        return 0 if ok else 1
    if args.command == 'activity':
        metadata = {'part': 'activity', 'coverage_start': args.start, 'coverage_end': args.end, **({'account': args.account} if args.account else {})}
        return 0 if send(args.file, metadata) else 1
    return 0 if send(args.file) else 1


if __name__ == '__main__':
    sys.exit(main())
