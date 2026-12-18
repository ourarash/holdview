#!/usr/bin/env python3
"""Match saved import text to downloads and fill provenance metadata only.

Dry run by default. --apply changes only exports/imports.csv; it never imports
files again, moves originals, or rewrites financial data or frozen evidence.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from holdview.import_history import FIELDS
from holdview.imports import broker_reader
from holdview.store import Store
from holdview import fidelity, hsbc, merrill, schwab, schwab_awards


def fingerprint(text):
    # The same normalization used by the original read-only provenance trace.
    return hashlib.sha256(text.lstrip('\ufeff').replace('\r\n', '\n').encode()).hexdigest()


def details(text, filename, kind, account_ids):
    if 'Account Registration' in text[:2000] or 'COB Date' in text[:2000] or 'Symbol/CUSIP' in text[:2000]:
        parsed = merrill.parse(text)
        return 'Merrill', {r['account'] for r in parsed['rows']}
    reader = broker_reader(text, 'activity' if kind == 'transactions' else 'positions')
    if reader:
        if kind == 'transactions':
            parsed = reader.parse_activity(text, filename)
            accounts = set(parsed.get('covers') or parsed['accounts'])
        elif kind == 'lots' and reader is schwab_awards:
            accounts = {r['account'] for r in reader.parse_lots(text, filename)['lots']}
        else:
            accounts = {r['account'] for r in reader.parse(text, filename=filename)[0]}
        return reader.BROKER, accounts
    for module in (fidelity, hsbc, schwab):
        if module.detect_lots(text):
            parsed = module.parse_lots(text, account_ids) if module is schwab else module.parse_lots(text, filename)
            return module.BROKER, {r['account'] for r in parsed['lots']}
    raise ValueError('Could not identify a saved import; no metadata was written')


def backfill(store, downloads, *, apply=False):
    downloads = Path(downloads)
    candidates = {}
    for path in sorted([*downloads.glob('*'), *downloads.glob('*/*')]):
        if path.suffix.lower() not in {'.csv', '.xlsx'} or not path.is_file() or path.stat().st_size > 20_000_000:
            continue
        try:
            text = schwab_awards.xlsx_to_csv(path.read_bytes()) if path.suffix.lower() == '.xlsx' else path.read_text(encoding='utf-8-sig', errors='replace')
        except (OSError, ValueError):
            continue
        candidates.setdefault(fingerprint(text), []).append(path)
    registry = store.path('exports/imports.csv')
    with registry.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream); old_fields = reader.fieldnames or []; previous = list(reader)
    fields = list(dict.fromkeys(old_fields + FIELDS))
    rows = [{k: row.get(k, '') for k in fields} for row in previous]
    account_ids = [a['account'] for a in store.rows('accounts.csv') if a['broker'] == 'Schwab']
    matched = changed = 0
    for row in rows:
        if row['kind'] == 'prices':
            continue
        path = row.get('path') or f"exports/{row['hash']}.csv"
        text = store.path(path).read_text(encoding='utf-8', errors='replace')
        matches = candidates.get(fingerprint(text), [])
        if not matches:
            raise ValueError('A saved import has no identical download; no metadata was written')
        matched += 1
        # Prefer an original workbook over a converted CSV with the same table.
        original = next((p for p in matches if p.suffix.lower() == '.xlsx'), matches[0])
        broker, accounts = details(text, original.name, row['kind'], account_ids)
        additions = {'filename': original.name, 'broker': broker, 'accounts': json.dumps(sorted(accounts)),
                     'part': row['kind'], 'path': path}
        missing = {k: v for k, v in additions.items() if not row.get(k)}
        changed += bool(missing)
        row.update(missing)
    if apply and changed:
        with store.lock:
            if store.rows('exports/imports.csv') != previous:
                raise ValueError('Import registry changed during matching; try again')
            store.put_rows('exports/imports.csv', rows, fields)
    return {'matched': matched, 'updated': changed if apply else 0, 'would_update': changed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--workspace', required=True, type=Path)
    parser.add_argument('--downloads', required=True, type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not (args.workspace / 'exports/imports.csv').is_file():
        parser.error('Choose an existing workspace with an import registry')
    print(json.dumps(backfill(Store(args.workspace), args.downloads, apply=args.apply)))


if __name__ == '__main__':
    main()
