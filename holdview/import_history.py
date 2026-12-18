"""Names and provenance for saved broker originals, separate from imported data."""
import csv
import json
from pathlib import PurePosixPath

from .store import now

FIELDS = ['hash', 'kind', 'rows', 'created', 'snapshot', 'filename', 'broker', 'accounts', 'part', 'path']
PARTS = {'positions': 'Positions', 'transactions': 'Activity', 'lots': 'Tax lots',
         'realized': 'Realized gains', 'closed': 'Closed positions', 'prices': 'Prices'}


def original_name(name):
    return ''.join(c for c in str(name or '').replace('\\', '/').rsplit('/', 1)[-1] if ord(c) >= 32)


def record_import(store, identity, kind, rows, snapshot='', *, filename='', broker='', accounts=(), part='', path=''):
    """Extend older registries without changing existing import facts or originals."""
    with store.lock:
        previous = store.rows('exports/imports.csv')
        registry = store.path('exports/imports.csv')
        old_fields = []
        if registry.exists():
            with registry.open(encoding='utf-8-sig', newline='') as source:
                old_fields = next(csv.reader(source), [])
        fields = list(dict.fromkeys(FIELDS + old_fields))
        row = {key: '' for key in fields}
        row.update(hash=identity, kind=kind, rows=str(rows), created=now(), snapshot=snapshot,
                   filename=original_name(filename), broker=broker,
                   accounts=json.dumps(sorted(set(accounts))), part=part or kind,
                   path=path or f'exports/{identity}.csv')
        if old_fields and old_fields != fields:
            store.put_rows('exports/imports.csv', [{k: r.get(k, '') for k in fields} for r in previous], fields)
        store.append('exports/imports.csv', row)
        return row


def originals(store):
    """Saved paths keep their identity; names are only display metadata."""
    result = {}
    for row in store.rows('exports/imports.csv'):
        path = row.get('path') or f"exports/{row['hash']}.csv"
        if not path.startswith('exports/') or '..' in PurePosixPath(path).parts:
            continue
        filename = original_name(row.get('filename'))
        title = ' · '.join(v for v in (row.get('broker'), PARTS.get(row.get('part') or row['kind'], row['kind'].title()), filename or PurePosixPath(path).name) if v)
        result[path] = {'name': filename or PurePosixPath(path).name, 'title': title,
                        'broker': row.get('broker') or 'Other imports', 'part': row.get('part') or row['kind'],
                        'imported': row['created'], 'import_accounts': row.get('accounts') or '[]'}
    return result
