import json
import threading
import time

import pytest

from holdview.merrill_batch import MerrillBatch, STATE_PATH


def settled(batch):
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        state = batch.status()
        if state['status'] not in {'running', 'stopping'}:
            return state
        time.sleep(.01)
    pytest.fail('Synthetic collector did not finish')


def test_only_selected_symbols_are_collected_once_and_transcript_survives_restart(store):
    calls = []
    def collect(_, ticker, **kwargs):
        calls.append(ticker)
        kwargs['on_progress']('Scrolling ' + ticker)
        return {'status': 'completed'}
    batch = MerrillBatch(store, collector=collect)
    batch.start([' nvda ', 'ORCL', 'NVDA'], prompt='My collection request')
    state = settled(batch)
    assert calls == ['NVDA', 'ORCL']
    assert state['status'] == 'completed' and state['completed'] == 2
    restored = MerrillBatch(store, collector=collect).status()
    assert restored == state
    assert restored['events'][0]['text'] == 'My collection request'
    assert any(e['text'] == 'Scrolling NVDA' for e in state['events'])


@pytest.mark.parametrize('selection', [[], 'NVDA', ['NVDA', 'bad/ticker']])
def test_invalid_or_empty_explicit_selection_never_falls_back_to_holdings(demo, selection):
    batch = MerrillBatch(demo, collector=lambda *_: pytest.fail('Must not collect'))
    with pytest.raises(ValueError):
        batch.start(selection)
    assert batch.status()['status'] == 'idle'


def test_stop_interrupts_current_stock_blocks_overlap_and_resume_skips_completed(store):
    entered, release = threading.Event(), threading.Event()
    calls = []
    def collect(_, ticker, *, should_stop, on_progress, **kwargs):
        calls.append(ticker)
        if len(calls) == 2:
            on_progress('Downloading ORCL')
            entered.set()
            assert release.wait(3)
            assert should_stop()
            return {'status': 'stopped', 'reports': [{'status': 'imported', 'path': 'synthetic.pdf'}]}
        return {'status': 'completed'}
    batch = MerrillBatch(store, collector=collect)
    first = batch.start(['NVDA', 'ORCL', 'NCLH'])
    assert entered.wait(3)
    stopped = batch.stop(first['id'])
    assert stopped['status'] == 'stopping'
    assert batch.start(['AAPL'])['id'] == first['id']
    release.set()
    state = settled(batch)
    assert state['status'] == 'stopped' and state['completed'] == 1
    assert state['results'][-1]['imported'] == 1
    assert calls == ['NVDA', 'ORCL']
    batch.resume(first['id'])
    state = settled(batch)
    assert state['status'] == 'completed' and state['completed'] == 3
    assert calls == ['NVDA', 'ORCL', 'ORCL', 'NCLH']
    with pytest.raises(ValueError, match='No unfinished'):
        batch.resume(first['id'])
    with pytest.raises(ValueError, match='replaced'):
        batch.stop('stale-thread-id')


def test_stop_during_last_stock_does_not_report_completed(store):
    entered, release = threading.Event(), threading.Event()
    def collect(*_, **kwargs):
        entered.set()
        assert release.wait(3)
        return {'status': 'completed'}
    batch = MerrillBatch(store, collector=collect)
    batch.start(['NVDA'])
    assert entered.wait(3)
    batch.stop()
    release.set()
    assert settled(batch)['status'] == 'stopped'


def test_partial_results_are_incomplete_and_retryable(store):
    batch = MerrillBatch(store, collector=lambda *_, **kwargs: {'status': 'partial', 'missing': ['CFRA']})
    batch.start(['NVDA'])
    state = settled(batch)
    assert state['status'] == 'partial'
    assert state['results'][0]['missing'] == ['CFRA']


def test_app_restart_preserves_activity_and_marks_interrupted_work_stopped(store):
    store.write(STATE_PATH, json.dumps({'id': 'synthetic-run', 'status': 'running',
        'tickers': ['NVDA'], 'capture_story': True, 'events': [], 'results': []}))
    batch = MerrillBatch(store, collector=lambda *_, **kwargs: {'status': 'completed'})
    assert batch.status()['status'] == 'stopped'
    assert 'restart' in batch.status()['events'][-1]['text']
    batch.resume('synthetic-run')
    assert settled(batch)['status'] == 'completed'


def test_all_cached_collection_marks_recent_without_new_imports_and_tracks_story_path(store):
    def collect(*_, **__):
        return {
            'status': 'completed',
            'finished': '2026-12-13T18:00:00+00:00',
            'reports': [{'provider': 'BofA', 'status': 'unchanged', 'path': 'research/NVDA-bofa.pdf'}],
            'story': {'archive': 'research/web/nvda-story.mhtml', 'context': 'research/web/nvda-story-context.md', 'duplicate': True},
        }
    batch = MerrillBatch(store, collector=collect)
    batch.start(['NVDA'])
    state = settled(batch)
    assert state['status'] == 'completed'
    assert state['results'][0]['story_archive'] == 'research/web/nvda-story.mhtml'
    assert state['results'][0]['story_status'] == 'unchanged'
    assert 'marked recent' in state['events'][-1]['text']


SAVED_RUN = {'status': 'needs_review',
             'reports': [{'provider': 'BofA', 'status': 'unconfirmed', 'review_id': 'r1', 'path': 'research/review/NVDA/b.pdf'},
                         {'provider': 'Morningstar', 'status': 'unchanged', 'path': 'research/NVDA/reports/m.pdf'},
                         {'provider': 'CFRA', 'status': 'unchanged', 'path': 'research/NVDA/reports/c.pdf'}],
             'story': {'archive': 'research/web/nvda.mhtml', 'context': 'research/web/nvda.md', 'duplicate': False}}


def test_a_report_waiting_for_a_check_finishes_the_run_without_offering_a_retry(store):
    batch = MerrillBatch(store, collector=lambda *_a, **_k: dict(SAVED_RUN))
    batch.start(['NVDA'])
    state = settled(batch)
    assert state['status'] == 'needs_review'
    assert state['events'][-1]['text'] == 'Collection finished. One report needs your check: keep it or discard it above.'
    assert 'Continue' not in state['events'][-1]['text']
    with pytest.raises(ValueError, match='No unfinished stocks'):
        batch.resume()


def test_deciding_the_last_flagged_report_completes_the_collection(store, monkeypatch):
    import holdview.merrill_batch as module
    monkeypatch.setattr(module, 'decide_review', lambda _s, review_id, decision: {
        'id': review_id, 'status': 'discarded' if decision == 'discard' else 'kept', 'library_path': 'research/NVDA/reports/b.pdf'})
    batch = MerrillBatch(store, collector=lambda *_a, **_k: dict(SAVED_RUN))
    batch.start(['NVDA'])
    settled(batch)
    state = batch.review('r1', 'discard')
    assert state['status'] == 'completed' and state['results'][0]['status'] == 'completed'
    assert state['events'][-1]['text'] == 'All reports checked. Collection complete.'


def test_a_retry_that_fails_early_keeps_what_the_earlier_attempt_saved(store):
    runs = iter([{'status': 'partial', 'reports': SAVED_RUN['reports'][1:] + [{'provider': 'BofA', 'status': 'error', 'error': 'x'}],
                  'story': SAVED_RUN['story']},
                 {'status': 'needs_attention', 'error': 'The Stock Story report links are unavailable.'}])
    batch = MerrillBatch(store, collector=lambda *_a, **_k: next(runs))
    batch.start(['NVDA'])
    assert settled(batch)['status'] == 'partial'
    batch.resume()
    state = settled(batch)
    [row] = state['results']
    assert row['status'] == 'needs_attention'
    assert {r['provider']: r['status'] for r in row['reports']} == {'Morningstar': 'unchanged', 'CFRA': 'unchanged'}
    assert row['story'] and row['story_archive'] == 'research/web/nvda.mhtml' and row['unchanged'] == 2


def test_stocks_a_stopped_retry_never_reached_keep_their_earlier_result(store):
    runs = iter([{'status': 'partial', 'missing': ['CFRA']}, {'status': 'partial', 'missing': ['CFRA']},
                 {'status': 'login_required', 'error': 'Sign in'}])
    batch = MerrillBatch(store, collector=lambda *_a, **_k: next(runs))
    batch.start(['NVDA', 'ORCL'])
    settled(batch)
    batch.resume()
    state = settled(batch)
    assert state['status'] == 'login_required'
    assert {r['ticker']: r['status'] for r in state['results']} == {'NVDA': 'login_required', 'ORCL': 'partial'}


def test_an_app_restart_during_a_retry_keeps_the_earlier_result(store):
    entered, release = threading.Event(), threading.Event()
    runs = iter([dict(SAVED_RUN, status='partial', missing=['CFRA']), None])
    def collect(*_a, **_k):
        run = next(runs)
        if run is None:
            entered.set(); release.wait(3)
            return {'status': 'stopped'}
        return run
    batch = MerrillBatch(store, collector=collect)
    batch.start(['NVDA'])
    settled(batch)
    batch.resume()
    assert entered.wait(3)
    restarted = MerrillBatch(store).status()  # the app restarts while the retry runs
    release.set()
    assert restarted['status'] == 'stopped'
    [row] = restarted['results']
    assert row['status'] == 'partial' and row['story_archive'] == 'research/web/nvda.mhtml'


def test_a_decision_made_during_a_retry_is_not_lost(store, monkeypatch):
    import holdview.merrill_batch as module
    monkeypatch.setattr(module, 'decide_review', lambda _s, review_id, decision: {
        'id': review_id, 'status': 'discarded', 'library_path': ''})
    entered, release = threading.Event(), threading.Event()
    runs = iter([dict(SAVED_RUN, status='partial', missing=['X']), None])
    def collect(*_a, **_k):
        run = next(runs)
        if run is None:
            entered.set(); release.wait(3)
            return {'status': 'needs_attention', 'error': 'Links unavailable'}
        return run
    batch = MerrillBatch(store, collector=collect)
    batch.start(['NVDA'])
    settled(batch)
    batch.resume()
    assert entered.wait(3)
    batch.review('r1', 'discard')
    release.set()
    [row] = settled(batch)['results']
    assert {r['provider']: r['status'] for r in row['reports']}['BofA'] == 'discarded'
