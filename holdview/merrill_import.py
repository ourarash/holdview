"""Validate an entire Merrill pack before committing any derived workspace state."""
import base64
from collections import defaultdict
from datetime import date
from decimal import Decimal
import json
import re

from . import merrill
from .store import csv_text, digest, now, uid

ACCOUNT_FIELDS = ['broker', 'account', 'account_type', 'as_of', 'transactions_from', 'transactions_through', 'lots_as_of', 'registration', 'nickname', 'owner']


def prepare(store, files, activity_accounts=None):
    from .imports import SCHEMAS
    if not files:
        raise ValueError('this needs one or more Merrill export files')
    types = {r['ticker']: r['asset_type'] for r in store.rows('asset-types.csv')}
    imported = {r['hash'] for r in store.rows('exports/imports.csv')}
    parsed, duplicates = [], 0
    for file in files:
        raw = base64.b64decode(file['data'], validate=True) if 'data' in file else file['content'].encode('utf-8')
        checksum = digest(raw)
        pack = merrill.parse(raw.decode('utf-8-sig'), asset_types=types)
        if checksum in imported or any(p['hash'] == checksum for p in parsed):
            duplicates += 1
            continue
        archive = file.get('archive_name', '')
        if archive and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.()-]{0,159}\.csv', archive):
            raise ValueError('this needs a clean CSV archive filename')
        parsed.append({**pack, 'archive_name':archive, 'raw': raw, 'hash': checksum, 'name': file.get('name', 'Merrill export.csv')})
    snap = store.snapshot()
    positions, lots = list(snap['positions']), list(snap['lots'])
    accounts = {(a['broker'], a['account']): dict(a) for a in store.rows('accounts.csv')}
    new_positions = [r for p in parsed if p['kind'] == 'positions' for r in p['rows']]
    scopes = {(r['broker'], r['account']) for r in new_positions}
    if len({(r['account'], r['ticker']) for r in new_positions}) != len(new_positions):
        raise ValueError('this needs one holdings file per account/COB date in a pack')
    positions = [r for r in positions if (r['broker'], r['account']) not in scopes] + new_positions
    for row in new_positions:
        key = row['broker'], row['account']
        old = accounts.get(key, {})
        accounts[key] = {**old, 'broker': key[0], 'account': key[1], 'account_type': row['account_type'], 'as_of': row['as_of'],
                         'registration': row['registration'], 'nickname': old.get('nickname') or row['registration'],
                         'transactions_from': old.get('transactions_from', ''), 'transactions_through': old.get('transactions_through', ''), 'lots_as_of': old.get('lots_as_of', '')}
    new_lots = [r for p in parsed if p['kind'] == 'lots' for r in p['rows']]
    lot_scopes = {(r['broker'], r['account']) for r in new_lots}
    if not lot_scopes.issubset(accounts):
        raise ValueError('this needs holdings for these accounts before importing tax lots')
    lots = [r for r in lots if (r['broker'], r['account']) not in lot_scopes] + new_lots
    for lot in new_lots:
        acct = accounts[lot['broker'], lot['account']]
        if lot['as_of'] != acct['as_of']:
            raise ValueError('this needs tax lots and holdings from the same COB Date')
        acct['lots_as_of'] = lot['as_of']
    fresh = {key for key, a in accounts.items() if a.get('lots_as_of') and a['lots_as_of'] == a['as_of']}
    enriched = []
    for key in accounts:
        subset = [r for r in positions if (r['broker'], r['account']) == key]
        if key in fresh and any(r.get('source_format') == 'merrill' for r in subset):
            subset = merrill.reconcile(subset, [r for r in lots if (r['broker'], r['account']) == key])
        else:
            subset = [{**r, 'cost_basis': '', 'basis_source': ''} if r.get('source_format') == 'merrill' else r for r in subset]
        enriched.extend(subset)
    positions = enriched
    securities, by_symbol = {}, {}
    for row in positions:
        if row.get('source_format') != 'merrill':
            continue
        if row['security_id'] in securities and securities[row['security_id']]['ticker'] != row['ticker']:
            raise ValueError('this needs an unambiguous Merrill Security # mapping')
        securities[row['security_id']] = row
        by_symbol[row['ticker']] = row
        if row['cusip'] and row['cusip'] != '--':
            by_symbol[row['cusip']] = row
    transactions = {r['_id']: r for r in store.rows('transactions.csv')}
    realized = {r['realized_id']: r for r in store.rows('realized.csv')}
    coverage = store.rows('activity-coverage.csv')
    warnings = []
    for pack in parsed:
        if pack['kind'] not in {'transactions', 'realized'}:
            continue
        if any((r['broker'], r['account']) not in accounts for r in pack['rows']):
            raise ValueError('this needs holdings for every account in this Merrill pack')
        if pack['kind'] == 'realized':
            for row in pack['rows']:
                row['source_hash'] = pack['hash']
                row['ticker'] = securities.get(row['security_id'], {}).get('ticker', '')
                realized[row['realized_id']] = row
            continue
        start, end = min(r['date'] for r in pack['rows']), max(r['date'] for r in pack['rows'])
        covered = set(activity_accounts) if activity_accounts is not None else {r['account'] for r in pack['rows']}
        if not covered.issubset({a[1] for a in accounts if a[0] == 'Merrill'}):
            raise ValueError('this needs imported Merrill accounts for the selected activity coverage')
        for identifier in covered:
            coverage.append({'broker': 'Merrill', 'account': identifier, 'start': start, 'end': end, 'source_hash': pack['hash']})
        for row in pack['rows']:
            mapped = by_symbol.get(row['ticker'])
            if mapped:
                row['ticker'], row['security_id'] = mapped['ticker'], mapped['security_id']
            transaction_id = digest(json.dumps([row['broker'], row['account'], row['transaction_id']], sort_keys=True))
            prior = transactions.get(transaction_id)
            if prior and prior.get('identical_group'):
                row['identical_group'] = prior['identical_group']
            if prior and prior.get('settled') == 'Settled':
                row['settled'] = 'Settled'
            transactions[transaction_id] = {**row, '_id': transaction_id}
    for key, acct in accounts.items():
        ranges = sorted((r['start'], r['end']) for r in coverage if (r['broker'], r['account']) == key)
        if ranges:
            acct['transactions_from'], acct['transactions_through'] = min(r[0] for r in ranges), max(r[1] for r in ranges)
            latest = ranges[0][1]
            for start, end in ranges[1:]:
                if (date.fromisoformat(start)-date.fromisoformat(latest)).days > 1:
                    warnings.append('Activity coverage needs an export for the missing period between '+latest+' and '+start)
                latest = max(latest, end)
    groups = {r['identical_group'] for r in transactions.values() if r.get('identical_group')}
    summary = {'positions': len(positions), 'lots': len(lots), 'activity_rows': len(transactions), 'realized_lots': len(realized),
               'identical_activity_groups': len(groups), 'identical_activity_rows': sum(bool(r.get('identical_group')) for r in transactions.values()),
               'unavailable_realized_gains': sum(r['realized_gain'] == '' for r in realized.values()),
               'unresolved_realized_symbols': sum(not r['ticker'] for r in realized.values()),
               'unclassified_positions': sum(r.get('asset_type') == 'unclassified' for r in positions),
               'reconciliation_failures': [], 'warnings': warnings, 'duplicate_files': duplicates}
    return {'parsed': parsed, 'positions': positions, 'lots': lots, 'accounts': list(accounts.values()), 'transactions': list(transactions.values()),
            'realized': list(realized.values()), 'coverage': coverage, 'summary': summary}


def preview(store, files, activity_accounts=None):
    result = prepare(store, files, activity_accounts)
    return {'summary': result['summary'], 'files': [{'name': p['name'], 'kind': p['kind'], 'rows': len(p['rows']), 'as_of': p['as_of']} for p in result['parsed']],
            'accounts': [{'account': a['account'], 'label': a['nickname'], 'account_type': a['account_type'], 'as_of': a['as_of'], 'transactions_from':a.get('transactions_from',''), 'transactions_through':a.get('transactions_through',''), 'lots_as_of':a.get('lots_as_of','')} for a in result['accounts']],
            'positions': [{k: r.get(k, '') for k in ('ticker', 'description', 'asset_type', 'registration', 'shares', 'market_value', 'cost_basis', 'active_ticker')} for r in result['positions']]}


def import_pack(store, files, activity_accounts=None):
    from .imports import SCHEMAS
    from .import_history import record_import
    with store.lock:
        result = prepare(store, files, activity_accounts)
        if not result['parsed']:
            return {'duplicate': True, 'summary': result['summary'], 'message': 'Already imported; originals and snapshots preserved'}
        ident = uid()
        base = 'snapshots/' + ident
        for pack in result['parsed']:
            target = store.path('exports/'+(pack.get('archive_name') or pack['hash']+'.csv'))
            if target.exists() and target.read_bytes() != pack['raw']:
                raise ValueError('this needs the unchanged original export; stored content differs')
        def normalized(rows, fields):
            return [{key: row.get(key, '') for key in fields} for row in rows]
        positions = normalized(result['positions'], SCHEMAS['positions'])
        lots = normalized(result['lots'], SCHEMAS['lots'])
        accounts = normalized(result['accounts'], ACCOUNT_FIELDS)
        store.write(base+'-positions.csv', csv_text(positions, SCHEMAS['positions']), immutable=True)
        store.write(base+'-lots.csv', csv_text(lots, SCHEMAS['lots']), immutable=True)
        store.write(base+'-accounts.csv', csv_text(accounts, ACCOUNT_FIELDS), immutable=True)
        store.put_rows('transactions.csv', sorted(normalized(result['transactions'], SCHEMAS['transactions']+['_id']), key=lambda r:(r['date'],r['_id'])), SCHEMAS['transactions']+['_id'])
        store.put_rows('realized.csv', sorted(result['realized'], key=lambda r:(r['sold'],r['realized_id'])), merrill.REALIZED_FIELDS)
        store.put_rows('accounts.csv', accounts, ACCOUNT_FIELDS)
        store.put_rows('activity-coverage.csv', result['coverage'], ['broker','account','start','end','source_hash'])
        for pack in result['parsed']:
            target = store.path('exports/'+(pack.get('archive_name') or pack['hash']+'.csv'))
            if not target.exists():
                with target.open('xb') as f:
                    f.write(pack['raw'])
            record_import(store, pack['hash'], pack['kind'], len(pack['rows']), ident,
                          filename=pack['name'], broker='Merrill', accounts={r['account'] for r in pack['rows']},
                          path=str(target.relative_to(store.root)))
        store.append('snapshots/index.csv', {'id': ident, 'created': now(), 'import_hash': digest(json.dumps([p['hash'] for p in result['parsed']]))})
        return {'duplicate': False, 'import_ids': [p['hash'] for p in result['parsed']], 'rows': sum(len(p['rows']) for p in result['parsed']), 'snapshot': ident, 'summary': result['summary'],
                'message': 'Imported Merrill pack: '+', '.join(f'{result["summary"][k]} {k.replace("_", " ")}' for k in ('positions','lots','activity_rows','realized_lots'))}
