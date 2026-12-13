import json

import pytest

from holdview.merrill_batch import MerrillBatch
from holdview.merrill_history import MerrillHistory
from holdview.store import uid


def receipt(store, ticker='NVDA', finished='2026-12-11T16:30:00+00:00', *, status='completed', include_story=True, **changes):
    record = {'ticker': ticker, 'finished': finished, 'status': status, 'capture_story': include_story,
              'reports': [{'provider': p, 'status': 'unchanged', 'path': f'research/{ticker}-{p}.pdf'}
                          for p in ['BofA', 'Morningstar', 'CFRA']], 'missing': [],
              'story': {'archive': f'research/{ticker}-synthetic.mhtml'} if include_story else {}}
    record.update(changes)
    path = f'research/collections/{ticker}-{uid()}.json'
    store.write(path, json.dumps(record))
    return path


def test_last_success_survives_newer_failure_and_distinguishes_pdf_only(store):
    full = receipt(store, finished='2026-12-11T08:30:00-08:00')
    pdfs = receipt(store, finished='2026-12-11T17:00:00+00:00', include_story=False)
    failure = receipt(store, finished='2026-12-11T18:00:00+00:00', status='partial')
    history = MerrillHistory(store).view()['NVDA']
    assert history['last_success']['run'] == pdfs
    assert history['last_success']['capture_story'] is False
    assert history['last_full_success']['run'] == full
    assert history['last_full_success']['finished'] == '2026-12-11T16:30:00.000000+00:00'
    assert history['latest_attempt']['run'] == failure
    assert history['latest_attempt']['status'] == 'partial'
    assert history['last_success']['unchanged'] == 3


@pytest.mark.parametrize('changes', [
    {'reports': []},
    {'missing': ['CFRA']},
    {'reports': [{'provider': 'BofA', 'status': 'error'}]},
    {'story': {'error': 'Capture failed'}},
    {'story': {}},
    {'error': 'Incomplete review'},
])
def test_incomplete_receipts_cannot_claim_success_even_if_labelled_completed(store, changes):
    good = receipt(store)
    receipt(store, finished='2026-12-11T18:00:00+00:00', **changes)
    history = MerrillHistory(store).view()['NVDA']
    assert history['last_success']['run'] == good
    assert history['latest_attempt']['status'] == 'partial'


def test_backfills_older_cli_receipts_and_has_no_fake_success_from_batch_end(store):
    path = receipt(store)
    record = json.loads(store.path(path).read_text())
    del record['capture_story']  # Older collectors recorded the archive, but no scope flag.
    store.write(path, json.dumps(record))
    receipt(store, ticker='ORCL', status='login_required')
    store.write('research/collections/batch-synthetic.json', json.dumps({
        'status': 'completed', 'finished': '2026-12-12T00:00:00+00:00', 'results': [{'ticker': 'NCLH', 'status': 'completed'}]}))
    history = MerrillBatch(store).status()['history']
    assert history['NVDA']['last_full_success']['run'] == path
    assert 'last_success' not in history['ORCL']
    assert 'NCLH' not in history


def test_cached_history_updates_for_new_receipts_and_removal_and_is_defensively_copied(store):
    old = receipt(store)
    index = MerrillHistory(store)
    snapshot = index.view()
    snapshot['NVDA']['last_success']['status'] = 'corrupted'
    assert index.view()['NVDA']['last_success']['status'] == 'completed'
    new = receipt(store, finished='2026-12-11T18:00:00+00:00')
    assert index.view()['NVDA']['last_success']['run'] == new
    store.path(new).unlink()
    assert index.view()['NVDA']['last_success']['run'] == old


def test_corrupt_or_undated_receipts_are_ignored_without_hiding_valid_history(store):
    valid = receipt(store)
    store.write('research/collections/NVDA-broken.json', '{')
    receipt(store, finished='2026-12-11T19:00:00')  # No timezone: do not invent a date.
    receipt(store, finished='not a date')
    record = json.loads(store.path(valid).read_text())
    store.write('research/collections/ORCL-mismatched.json', json.dumps(record))
    assert MerrillHistory(store).view()['NVDA']['last_success']['run'] == valid
    assert 'ORCL' not in MerrillHistory(store).view()
