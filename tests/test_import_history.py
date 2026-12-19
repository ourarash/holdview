"""Import provenance is metadata; source bytes and financial history stay stable."""
import importlib.util
import json
from pathlib import Path

import pytest

from holdview.file_catalog import catalog
from holdview.imports import import_csv
from holdview.merrill_import import import_pack
from holdview.store import csv_text
from tests.test_fidelity import CLOSED, Q4, SAMPLE
from tests.test_hsbc import HISTORY, HOLDINGS, REALIZED
from tests.test_merrill import files


def test_all_broker_originals_have_names_accounts_and_saved_paths(store):
    import_csv(store, {'content': SAMPLE, 'filename': '/private/Downloads/Positions.csv'})
    row = store.rows('exports/imports.csv')[0]
    assert (row['filename'], row['broker'], row['part']) == ('Positions.csv', 'Fidelity', 'positions')
    assert json.loads(row['accounts']) == ['222222222', 'Z11111111']
    assert store.path(row['path']).read_text() == SAMPLE
    item = next(f for f in catalog(store) if f['path'] == row['path'])
    assert (item['title'], item['group'], item['editable']) == ('Fidelity · Positions · Positions.csv', 'imports', False)
    import_pack(store, files('holdings.csv'))
    merrill = store.rows('exports/imports.csv')[-1]
    assert merrill['filename'] == 'holdings.csv' and merrill['broker'] == 'Merrill'
    assert json.loads(merrill['accounts']) == ['SYNTH-IRA-002', 'SYNTH-TAX-001']


@pytest.mark.parametrize('header_only', [False, True])
def test_legacy_registry_extension_preserves_old_facts(store, header_only):
    old = {'hash': 'old', 'kind': 'positions', 'rows': '1', 'created': '2000-01-01', 'snapshot': 'old-snapshot'}
    store.write('exports/imports.csv', csv_text([] if header_only else [old], list(old)))
    import_csv(store, {'content': SAMPLE, 'filename': 'New.csv'})
    rows = store.rows('exports/imports.csv')
    assert len(rows) == (1 if header_only else 2)
    if not header_only:
        assert {k: rows[0][k] for k in old} == old
        assert rows[0]['filename'] == ''


@pytest.mark.parametrize('positions,activity,realized,broker,part', [
    (SAMPLE, Q4, CLOSED, 'Fidelity', 'closed'),
    (HOLDINGS, HISTORY, REALIZED, 'HSBC', 'realized'),
])
def test_realized_sources_are_saved_once_and_repeat_cannot_rewrite_sales(store, positions, activity, realized, broker, part):
    import_csv(store, {'content': positions, 'filename': 'Positions.csv'})
    import_csv(store, {'content': activity, 'filename': 'History.csv'})
    result = import_csv(store, {'content': realized, 'filename': 'Gains.xlsx'})
    assert result['rows'] == 1
    row = store.rows('exports/imports.csv')[-1]
    assert (row['filename'], row['broker'], row['part'], row['kind']) == ('Gains.xlsx', broker, part, 'realized')
    assert json.loads(row['accounts'])
    assert store.path(row['path']).read_bytes() == realized.encode()
    transactions = store.path('transactions.csv').read_bytes()
    registry = store.path('exports/imports.csv').read_bytes()
    assert import_csv(store, {'content': realized, 'filename': 'Renamed.xlsx'})['duplicate']
    assert store.path('transactions.csv').read_bytes() == transactions
    assert store.path('exports/imports.csv').read_bytes() == registry


def test_unmatched_realized_sources_are_still_saved_for_later_inspection(store):
    result = import_csv(store, {'content': CLOSED, 'filename': 'Unmatched.csv'})
    assert result['rows'] == 0 and result['unresolved'] == ['NVDA']
    row = store.rows('exports/imports.csv')[0]
    assert row['rows'] == '1' and store.path(row['path']).read_bytes() == CLOSED.encode()


def test_backfill_matches_normalized_text_and_only_changes_registry_metadata(store, tmp_path):
    spec = importlib.util.spec_from_file_location('backfill_import_names', Path(__file__).parents[1] / 'scripts/backfill_import_names.py')
    helper = importlib.util.module_from_spec(spec); spec.loader.exec_module(helper)
    import_csv(store, {'content': SAMPLE})
    rows = store.rows('exports/imports.csv')
    fields = ['hash', 'kind', 'rows', 'created', 'snapshot']
    store.put_rows('exports/imports.csv', [{k: r[k] for k in fields} for r in rows], fields)
    before = {str(p.relative_to(store.root)): p.read_bytes() for p in store.root.rglob('*') if p.is_file()}
    downloads = tmp_path / 'synthetic-downloads'; downloads.mkdir()
    with pytest.raises(ValueError, match='no identical download'):
        helper.backfill(store, downloads, apply=True)
    (downloads / 'Readable.csv').write_bytes(SAMPLE.lstrip('\ufeff').replace('\n', '\r\n').encode())
    assert helper.backfill(store, downloads) == {'matched': 1, 'updated': 0, 'would_update': 1}
    assert store.path('exports/imports.csv').read_bytes() == before['exports/imports.csv']
    assert helper.backfill(store, downloads, apply=True)['updated'] == 1
    for path, content in before.items():
        if path != 'exports/imports.csv':
            assert store.path(path).read_bytes() == content
    saved = store.rows('exports/imports.csv')[0]
    assert {k: saved[k] for k in fields} == {k: rows[0][k] for k in fields}
    assert saved['filename'] == 'Readable.csv' and saved['broker'] == 'Fidelity'


def test_history_compares_the_selected_saved_import_not_live_positions(store):
    from holdview.import_history import comparison, history
    from holdview.imports import SCHEMAS
    base = {'account': 'SYNTH-SAME', 'account_type': 'taxable', 'as_of': '2026-11-01',
            'ticker': 'TEST', 'asset_type': 'stock', 'shares': '2', 'price': '10', 'cost_basis': '12'}
    def positions(rows, name):
        return import_csv(store, {'kind': 'positions', 'filename': name,
                                 'content': csv_text(rows, SCHEMAS['positions'])})
    first = positions([{**base, 'broker': b} for b in ('Schwab', 'Merrill')], 'First.csv')
    second = positions([{**base, 'broker': 'Schwab', 'shares': '3', 'price': '12'}], 'Second.csv')
    identity = second['import_ids'][0]
    before = comparison(store, identity)
    shares = [c for c in before['portfolio']['changes'] if c['kind'] == 'shares']
    assert [(c['broker'], c['before'], c['after'], c['delta']) for c in shares] == [('Schwab', '2', '3', '1')]
    positions([{**base, 'broker': 'Schwab', 'shares': '9', 'price': '100'}], 'Third.csv')
    assert comparison(store, identity) == before
    assert history(store)['records'][0]['label'] == 'Third.csv'
    assert comparison(store, first['import_ids'][0])['portfolio']['baseline']


def test_history_does_not_invent_weights_when_import_prices_are_missing(store):
    from holdview.import_history import comparison
    from holdview.imports import SCHEMAS
    row = {'broker': 'Schwab', 'account': 'SYNTH', 'account_type': 'taxable', 'as_of': '2026-11-01',
           'ticker': 'TEST', 'asset_type': 'stock', 'shares': '2', 'price': '10', 'cost_basis': ''}
    missing = {**row, 'ticker': 'UNKNOWN', 'price': ''}
    for shares in ('2', '3'):
        result = import_csv(store, {'kind': 'positions', 'content': csv_text([{**row, 'shares': shares}, missing], SCHEMAS['positions'])})
    saved = comparison(store, result['import_ids'][0])['portfolio']
    assert not any(c['kind'] == 'weight' for c in saved['changes'])
    assert all(h['weight_total'] is None for h in saved['holdings'])
    with pytest.raises(ValueError, match='Import not found'):
        comparison(store, '../unknown')


def test_account_owners_are_explicit_and_survive_subsequent_imports(store):
    from holdview.onboarding import save_setup, setup_state
    import_pack(store, files('holdings.csv'))
    accounts = setup_state(store)['accounts']
    assert all(not a.get('owner') for a in accounts)
    for i, account in enumerate(accounts):
        account['owner'] = ['Test Parent', 'Test Child'][i]
    save_setup(store, {'accounts': accounts, 'confirm_accounts': True})
    expected = {(a['broker'], a['account']): a['owner'] for a in accounts}
    # A fresh native pack must preserve owners alongside nicknames.
    pack = files('holdings.csv')
    pack[0]['content'] = pack[0]['content'].replace('11/27/2026', '11/28/2026')
    assert not import_pack(store, pack)['duplicate']
    assert {(a['broker'], a['account']): a['owner'] for a in store.rows('accounts.csv')} == expected
