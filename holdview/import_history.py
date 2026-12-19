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


def history(store):
    """Read saved import metadata without changing originals or current positions."""
    snapshot_ids = {r['id'] for r in store.rows('snapshots/index.csv')}
    records = []
    for row in reversed(store.rows('exports/imports.csv')):
        try:
            accounts = json.loads(row.get('accounts') or '[]')
        except (TypeError, ValueError):
            accounts = []
        if not isinstance(accounts, list):
            accounts = []
        path = row.get('path') or f"exports/{row['hash']}.csv"
        if not path.startswith('exports/') or '..' in PurePosixPath(path).parts:
            continue
        part = PARTS.get(row.get('part') or row['kind'], row['kind'].title())
        records.append({**row, 'path': path, 'accounts': accounts,
                        'rows': int(row.get('rows') or 0),
                        'label': original_name(row.get('filename')) or part + ' import',
                        'part_label': part,
                        'can_compare': row['kind'] == 'positions' and row.get('snapshot') in snapshot_ids})
    return {'records': records}


def comparison(store, identity):
    """Compare the saved snapshot for this import, never today's quotes or positions."""
    from collections import defaultdict
    from decimal import Decimal

    def number(value):
        return Decimal(str(value or '0').replace(',', ''))

    def imported_value(row):
        if row.get('source_format') == 'merrill':
            return number(row['market_value']) if row.get('market_value') else None
        return number(row['shares']) * number(row['price']) if row.get('price') else None

    record = next((r for r in history(store)['records'] if r['hash'] == identity), None)
    if not record:
        raise ValueError('Import not found')
    if not record['can_compare']:
        return {'record': record, 'portfolio': None,
                'message': f"Saved {record['rows']} {record['part_label'].lower()} rows. Open the saved original for details; a positions comparison is not available for this file."}
    index = store.rows('snapshots/index.csv')
    at = next(i for i, r in enumerate(index) if r['id'] == record['snapshot'])
    # Store.path also enforces workspace containment for older registry values.
    current = store.rows('snapshots/' + record['snapshot'] + '-positions.csv')
    previous = store.rows('snapshots/' + index[at - 1]['id'] + '-positions.csv') if at else []
    accounts = store.rows('snapshots/' + record['snapshot'] + '-accounts.csv')
    labels = {(r['broker'], r['account']): r for r in store.rows('accounts.csv')}
    accounts = [{**a, **{k: v for k, v in labels.get((a['broker'], a['account']), {}).items()
                        if k in {'nickname', 'registration', 'owner'}}} for a in accounts]
    brokers = set(record.get('broker', '').split(', ')) - {''}
    touched = set(record['accounts'])

    def included(row):
        return (not touched or row['account'] in touched) and (not brokers or row['broker'] in brokers)

    old = {(r['broker'], r['account'], r['ticker']): r for r in previous if included(r)}
    changes = []
    threshold = number(store.settings()['price_move_pct'])

    def change(row, kind, detail, **values):
        changes.append({'ticker': row['ticker'], 'kind': kind, 'broker': row['broker'],
                        'account': row['account'], 'detail': detail,
                        **{k: str(v) for k, v in values.items()}})

    for row in current:
        if not included(row):
            continue
        earlier = old.pop((row['broker'], row['account'], row['ticker']), None)
        if earlier is None:
            change(row, 'new_position', 'First seen in this import')
            continue
        before, after = number(earlier['shares']), number(row['shares'])
        if after != before:
            change(row, 'shares', f'Shares changed by {after-before:+}; confirm against account activity',
                   before=before, after=after, delta=after-before)
        if row.get('price') and earlier.get('price') and number(earlier['price']):
            before, after = number(earlier['price']), number(row['price'])
            move = (after / before - 1) * 100
            if abs(move) >= threshold:
                change(row, 'price', f'Imported price moved {move:+.2f}%', before=before, after=after, delta=move)
    for row in old.values():
        change(row, 'removed_position', 'No longer in this import; confirm against account activity')

    values, old_values = defaultdict(Decimal), defaultdict(Decimal)
    holdings = {}
    complete = all(imported_value(r) is not None for r in current)
    old_complete = all(imported_value(r) is not None for r in previous)
    for row in current:
        h = holdings.setdefault(row['ticker'], {'ticker': row['ticker'], 'asset_type': row['asset_type'],
                                                'accounts': [], 'weight_total': None})
        h['accounts'].append({'broker': row['broker'], 'account': row['account'], 'shares': row['shares']})
        value = imported_value(row)
        if value is not None:
            values[row['ticker']] += value
    for row in previous:
        value = imported_value(row)
        if value is not None:
            old_values[row['ticker']] += value
    total, old_total = sum(values.values(), Decimal(0)), sum(old_values.values(), Decimal(0))
    for ticker, h in holdings.items():
        h['weight_total'] = str(values[ticker] / total * 100) if complete and total else None
        if complete and old_complete and total and old_total and ticker in old_values:
            before, after = old_values[ticker] / old_total * 100, values[ticker] / total * 100
            shift = after - before
            if abs(shift) >= Decimal('.01'):
                changes.append({'ticker': ticker, 'kind': 'weight', 'account': 'All accounts',
                                'before': str(before), 'after': str(after), 'delta': str(shift),
                                'detail': f'Weight shifted {shift:+.2f} percentage points of total portfolio'})
    return {'record': record, 'portfolio': {'snapshot': {'accounts': accounts},
            'holdings': list(holdings.values()), 'changes': changes, 'baseline': not previous},
            'previous_imported_at': index[at - 1]['created'] if at else None}
