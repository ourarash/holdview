from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
import json

import pytest

from holdview.cases import create_case, get_case, list_cases, save_case, add_comment, delete_comment
from holdview.findings import view, action, add_finding
from holdview.portfolio import portfolio, pretrade
from holdview.portfolio_audit import audit, facts
from holdview.balances import tax_bucket


def item(store, identity='concentration:NVDA'):
    return next(i for i in view(store)['findings'] if i['id'] == identity)


def test_portfolio_reads_following_items_once_for_all_holdings(demo, monkeypatch):
    from holdview.following import service
    original = service.load
    reads = []
    def load(store, name, fallback):
        reads.append(name)
        return original(store, name, fallback)
    monkeypatch.setattr(service, 'load', load)
    p = portfolio(demo, raw=True)
    assert len(p['holdings']) > 1
    assert reads.count('items') == 1


def test_finding_event_selection_does_not_read_headline_archives(demo, monkeypatch):
    from holdview.events import portfolio_events
    p = portfolio(demo, raw=True)
    monkeypatch.setattr('holdview.news.load_news_record', lambda *args: pytest.fail('Findings read ordinary headline archives'))
    assert all(e['kind'] in {'filing', 'tax_lot'} for e in portfolio_events(demo, p, kinds={'filing', 'tax_lot'}))


def test_large_qualifying_batch_has_no_per_row_settings_reads(demo, monkeypatch):
    p = portfolio(demo, raw=True)
    today = demo.today()
    calls = []
    monkeypatch.setattr(demo, 'today', lambda: calls.append(1) or today)
    events = [dict(ticker='NVDA', kind='filing', title='Synthetic filing', date=today.isoformat(),
                   accession=f'synthetic-{i}', serious=True) for i in range(16_000)]
    monkeypatch.setattr('holdview.findings.portfolio_events', lambda *args, **kwargs: events)
    first = view(demo, p)
    assert len([i for i in first['findings'] if i['kind'] == 'filing']) == len(events)
    second = view(demo, p)
    assert len(second['history']) == len(first['history'])
    assert len(calls) < 20


def test_audit_reuses_the_current_portfolio_for_all_candidates(demo, monkeypatch):
    p = portfolio(demo, raw=True)
    expected = audit(demo, p)[0]
    monkeypatch.setattr('holdview.portfolio.portfolio', lambda *args, **kwargs: pytest.fail('Portfolio was rebuilt for a candidate'))
    result = audit(demo, p)[0]
    assert result == expected
    assert any(i['trade_candidates'] for i in result)


def test_filings_require_recent_dates_holdings_and_a_serious_issue(demo):
    today = demo.today()
    def filing(identity, days=0, **extra):
        return dict(ticker='NVDA', date=(today-timedelta(days=days)).isoformat(), form='8-K',
                    accession=identity, url='https://example.com/filing', items='4.02', **extra)
    archived = [filing(f'old-{n}', 365) for n in range(16_000)]
    recent = [filing('serious'), filing('boundary', 7), filing('expired', 8), filing('future', -1)]
    recent += [{**filing('routine'), 'items': '5.07'}, {**filing('quarterly'), 'form': '10-Q', 'items': ''},
               {**filing('not-held'), 'ticker': 'UNOWNED'}, {**filing('undated'), 'date': ''}]
    demo.put_rows('filings/events.csv', archived+recent)
    before = demo.path('filings/events.csv').read_bytes()
    result = view(demo)
    assert {i['id'] for i in result['findings'] if i['kind'] == 'filing'} == {'filing:NVDA:serious', 'filing:NVDA:boundary'}
    assert demo.path('filings/events.csv').read_bytes() == before


def test_clear_checks_that_were_never_problems_are_not_findings(demo):
    p = portfolio(demo, raw=True)
    p['settings']['position_cap_pct'] = 100
    assert any(i['state'] == 'clear' for i in audit(demo, p)[0])
    assert all(i['state'] != 'clear' for i in view(demo, p)['findings'])
    assert all(i['last_state'] != 'clear' for i in demo.rows('findings/queue.csv'))


def test_unneeded_old_events_are_retired_without_losing_user_work(demo):
    from holdview.findings import FIELDS, HISTORY
    base = {k: '' for k in FIELDS}
    old = {**base, 'id': 'filing:NVDA:old', 'class': 'event', 'last_state': 'active'}
    reviewed = {**old, 'id': 'filing:NVDA:reviewed', 'decision': 'reviewed'}
    clear = {**base, 'id': 'concentration:NEVER', 'class': 'condition', 'last_state': 'clear'}
    demo.put_rows('findings/queue.csv', [old, reviewed, clear], FIELDS)
    observed = {k: '' for k in HISTORY}
    demo.put_rows('findings/history.csv', [{**observed, 'id': old['id'], 'type': 'observed', 'to_state': 'active'},
        {**observed, 'id': clear['id'], 'type': 'observed', 'to_state': 'clear'}], HISTORY)
    history = demo.path('findings/history.csv').read_text()
    result = view(demo)
    saved = {i['id'] for i in demo.rows('findings/queue.csv')}
    assert old['id'] not in saved and clear['id'] not in saved and reviewed['id'] in saved
    assert not any(i['id'] in {old['id'], clear['id']} for i in result['findings']+result['history'])
    assert demo.path('findings/history.csv').read_text().startswith(history)


def test_headlines_and_position_changes_are_context_not_current_issues(demo, monkeypatch):
    today = demo.today()
    monkeypatch.setattr('holdview.findings.portfolio_events', lambda *args, **kwargs: [
        dict(ticker='NVDA', kind='news', date=today.isoformat(), title='Routine headline', event_id='news'),
        dict(ticker='NVDA', kind='position', date=today.isoformat(), title='New import', event_id='new'),
        dict(ticker='NVDA', kind='position', date=(today-timedelta(days=8)).isoformat(), title='Old import', event_id='old')])
    assert not any(i['kind'] in {'news', 'position'} for i in view(demo)['findings'])


def test_lot_waits_only_raise_findings_for_a_concentrated_holding(demo):
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    holding['lots'][0].update(term='short', days_to_long_term=5,
        long_term_on=(demo.today()+timedelta(days=5)).isoformat(), reconciled=True)
    assert any(i['kind'] == 'ltcg_wait' for i in view(demo, p)['findings'])
    p['settings']['position_cap_pct'] = 100
    assert not any(i['kind'] == 'ltcg_wait' for i in view(demo, p)['findings'])


def price(monkeypatch, value):
    from holdview.portfolio import latest_quote
    original = getattr(latest_quote, '_original', latest_quote)
    def quote(store, ticker, fallback=None):
        if ticker == 'NVDA':
            return {'price': value, 'as_of': store.today().isoformat(), 'kind': 'Test quote'}
        return original(store, ticker, fallback)
    quote._original = original
    monkeypatch.setattr('holdview.portfolio.latest_quote', quote)


def test_accept_is_quiet_for_small_moves_and_returns_for_material_change(demo, monkeypatch):
    action(demo, {'id': 'concentration:NVDA', 'action': 'accept', 'reason': 'Review later'})
    assert not item(demo)['visible']
    price(monkeypatch, 150)
    assert not item(demo)['visible']
    price(monkeypatch, 300)
    assert item(demo)['visible']
    assert item(demo)['visible']  # The resurfacing survives another view/restart.


def test_recurrence_requires_an_observed_clear_and_survives_restart(demo, monkeypatch):
    action(demo, {'id': 'concentration:NVDA', 'action': 'accept'})
    price(monkeypatch, 10)
    assert item(demo)['state'] == 'clear'
    price(monkeypatch, 148)
    assert item(demo)['visible']
    from holdview.store import Store
    assert item(Store(demo.root))['visible']


def test_missing_values_are_unavailable_but_stale_positions_remain_visible(demo, monkeypatch):
    today = demo.today()
    monkeypatch.setattr(demo, 'today', lambda: today + timedelta(days=21))
    result = view(demo)
    concentration = next(i for i in result['findings'] if i['id'] == 'concentration:NVDA')
    assert concentration['state'] == 'active' and concentration['visible']
    assert 'positions as of' in concentration['reason']
    assert any(i['kind'] == 'data' and i['priority'] == 'P0' and i['state'] == 'active' for i in result['findings'])
    p = portfolio(demo, raw=True)
    p['values_complete'] = False
    assert all(i['state'] == 'unavailable' for i in audit(demo, p)[0] if i['kind'] == 'concentration')


def test_missing_basis_does_not_hide_exposure_or_other_accounts_candidates(demo):
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    for lot in holding['lots']:
        if lot['account'] == 'Personal taxable':
            lot['cost_basis'] = None
    result = next(i for i in audit(demo, p)[0] if i['id'] == 'concentration:NVDA')
    assert result['state'] == 'active'
    assert result['trade_candidates']
    assert all(c['account'] == 'Rollover IRA' for c in result['trade_candidates'])
    assert any('basis' in l['note'] for l in result['lots'])


def test_candidates_use_exact_partial_lots_and_pass_existing_pretrade(demo):
    result = item(demo)
    candidates = result['trade_candidates']
    assert candidates[0]['account'] == 'Rollover IRA'
    for candidate in candidates:
        assert sum(Decimal(l['shares']) for l in candidate['lots']) == Decimal(candidate['shares'])
        assert pretrade(demo, candidate)['within_cap'] or len(candidates) > 1
    shares = sum(Decimal(c['shares']) for c in candidates)
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    assert (holding['value'] - shares * holding['price']) / p['total'] * 100 <= Decimal(str(p['settings']['position_cap_pct']))


def test_partial_sale_does_not_count_as_new_acquisition(demo):
    action(demo, {'id': 'concentration:NVDA', 'action': 'accept'})
    from holdview.findings import meaningful
    current = item(demo)
    baseline = dict(current['measures'])
    current['measures']['lot_ids'] = ['a changed broker hash']
    assert not meaningful(current, baseline, {})
    current['measures']['newest_acquisition'] = demo.today().isoformat()
    assert meaningful(current, baseline, {})


def test_concurrent_views_write_each_observation_once(demo):
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _: view(demo), range(8)))
    history = demo.rows('findings/history.csv')
    keys = [(h['id'], h['from_state'], h['to_state']) for h in history]
    assert len(keys) == len(set(keys))


def test_snooze_date_and_aging_data_do_not_prompt_every_day(demo, monkeypatch):
    today = demo.today()
    action(demo, {'id': 'concentration:NVDA', 'action': 'snooze', 'until': (today+timedelta(days=3)).isoformat()})
    assert not item(demo)['visible']
    monkeypatch.setattr(demo, 'today', lambda: today+timedelta(days=3))
    assert item(demo)['visible']
    monkeypatch.setattr(demo, 'today', lambda: today+timedelta(days=21))
    data = next(i for i in view(demo)['findings'] if i['kind'] == 'data' and i['state'] == 'active')
    action(demo, {'id': data['id'], 'action': 'dismiss'})
    monkeypatch.setattr(demo, 'today', lambda: today+timedelta(days=22))
    assert not item(demo, data['id'])['visible']


def test_cases_close_with_active_findings_and_remember_conclusions(demo, monkeypatch):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    assert not item(demo)['visible']
    case = add_comment(demo, {'id': case['id'], 'text': 'I may wait; no trade is required.'})
    case = save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed', 'resolution': 'Wait for more information'})
    assert case['status'] == 'closed'
    assert item(demo)['state'] == 'active' and not item(demo)['visible']
    price(monkeypatch, 300)
    assert item(demo)['visible']
    assert item(demo)['visible']
    updated = get_case(demo, case['id'])
    assert updated['status'] == 'closed' and updated['resolution'] == 'Wait for more information'
    assert len([c for c in updated['comments'] if 'another look' in c['body']]) == 1


def test_closed_case_recurrence_stays_visible_until_reviewed(demo, monkeypatch):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed'})
    price(monkeypatch, 10)
    assert item(demo)['state'] == 'clear'
    price(monkeypatch, 148)
    assert item(demo)['visible']
    assert item(demo)['visible']


def test_case_save_refuses_stale_edits_and_paths(demo):
    case = create_case(demo, {})
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'body': 'New conclusion'})
    with pytest.raises(ValueError, match='changed'):
        save_case(demo, {'id': case['id'], 'hash': case['hash'], 'body': 'Old tab'})
    with pytest.raises(ValueError):
        get_case(demo, '../notes')


def test_legacy_case_reference_supports_saving_and_editing_comments(demo):
    from holdview.cases import edit_comment
    from holdview.store import markdown_record, read_record
    created = create_case(demo, {'title': 'Legacy case'})
    old_path = demo.path(created['path'])
    meta, body = read_record(old_path)
    legacy_id = 'legacy-case-folder'
    meta['id'] = legacy_id
    old_path.parent.rename(demo.path('cases/'+legacy_id))
    demo.write('cases/'+legacy_id+'/case.md', markdown_record(meta, body))
    reference = created['number'].lower()
    current = get_case(demo, reference)
    saved = save_case(demo, {'id': reference, 'hash': current['hash'], 'priority': 'P2'})
    assert saved['id'] == legacy_id and saved['priority'] == 'P2'
    commented = add_comment(demo, {'id': reference, 'text': 'Original note'})
    edited = edit_comment(demo, {'id': reference, 'path': commented['comments'][0]['path'], 'text': 'Edited note'})
    assert edited['comments'][0]['body'].strip() == 'Edited note'


@pytest.mark.parametrize('name,kind,expected', [('Roth 401(k)', 'IRA', 'tax_free'), ('HSA', 'IRA', 'tax_free'), ('Traditional IRA', 'IRA', 'tax_deferred'), ('Individual', 'taxable', 'taxable')])
def test_tax_buckets_and_override(name, kind, expected):
    account = {'broker': 'Synthetic', 'account': name, 'account_type': kind}
    assert tax_bucket(account) == expected
    assert tax_bucket({**account, 'tax_bucket': 'tax_free'}) == 'tax_free'


def test_facts_rebuild_and_files_catalog_keeps_new_roots(demo, monkeypatch):
    before = facts(demo)
    price(monkeypatch, 300)
    after = facts(demo)
    assert before != after and len(after.encode()) <= 12_000
    create_case(demo, {})
    from holdview.file_catalog import catalog
    records = catalog(demo)
    assert next(r for r in records if r['path'] == 'portfolio/facts.md')['group'] == 'findings'
    assert any(r['group'] == 'cases' for r in records)


def test_tax_override_survives_setup_goals_and_reimport(demo):
    from holdview.imports import import_csv, SCHEMAS
    from holdview.onboarding import save_setup, save_goals
    from holdview.store import csv_text
    accounts = demo.rows('accounts.csv')
    accounts[0]['tax_bucket'] = 'tax_free'
    chosen = accounts[0]['broker'], accounts[0]['account']
    demo.put_rows('accounts.csv', accounts, list(dict.fromkeys(k for a in accounts for k in a)))
    save_setup(demo, {'accounts': accounts, 'confirm_accounts': True})
    save_goals(demo, {'horizon': 'Long term'})
    positions = [{k: r.get(k, '') for k in SCHEMAS['positions']} for r in demo.snapshot()['positions']]
    positions[0]['shares'] = str(Decimal(positions[0]['shares']) + 1)
    import_csv(demo, {'kind': 'positions', 'content': csv_text(positions, SCHEMAS['positions'])})
    assert next(a for a in demo.rows('accounts.csv') if (a['broker'], a['account']) == chosen)['tax_bucket'] == 'tax_free'


def test_case_can_close_with_unavailable_exposure(demo, monkeypatch):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    p = portfolio(demo, raw=True)
    p['values_complete'] = False
    monkeypatch.setattr('holdview.findings.portfolio', lambda *args, **kwargs: p)
    closed = save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed', 'resolution': 'Need more data'})
    assert closed['status'] == 'closed'
    assert item(demo)['state'] == 'unavailable'
    assert not item(demo)['visible']


def test_new_lot_wait_occurrence_returns_without_duplicate_history(demo, monkeypatch):
    occurrence = [(demo.today()+timedelta(days=5)).isoformat()]
    monkeypatch.setattr('holdview.findings.portfolio_events', lambda *args, **kwargs: [dict(
        ticker='NVDA', kind='tax_lot', date=demo.today().isoformat(), title='Lot nearing long-term date',
        broker='Schwab', account='Synthetic', lot_id='test-lot', long_term_on=occurrence[0])])
    identity = 'ltcg_wait:NVDA:Schwab:Synthetic:test-lot'
    action(demo, {'id': identity, 'action': 'review'})
    assert not item(demo, identity)['visible']
    occurrence[0] = (demo.today()+timedelta(days=6)).isoformat()
    assert item(demo, identity)['visible']
    item(demo, identity)
    observed = [h for h in demo.rows('findings/history.csv') if h['id'] == identity and h['type'] == 'observed']
    assert len(observed) == 2


def test_copying_an_older_reply_keeps_its_original_provenance(demo):
    from holdview.store import markdown_record
    first = dict(kind='chat', chat_schema=1, conversation_id='synthetic-conversation', question='First question',
                 history=[], agent='codex', agents=[{'role': 'answer', 'model': 'first-model'}],
                 created='2026-01-01T12:00:00Z', snapshot='first-snapshot')
    demo.write('chats/first.md', markdown_record(first, 'First reply'))
    history = [{'role': 'user', 'text': 'First question'}, {'role': 'assistant', 'text': 'First reply', 'agent': 'codex'}]
    demo.write('chats/second.md', markdown_record({**first, 'history': history, 'question': 'Next question',
               'created': '2026-02-01T12:00:00Z', 'snapshot': 'second-snapshot'}, 'Second reply'))
    case = create_case(demo, {})
    saved = add_comment(demo, {'id': case['id'], 'source': 'chats/second.md', 'message': 1})
    comment = saved['comments'][0]
    assert comment['source'] == 'chats/first.md' and comment['snapshot'] == 'first-snapshot'
    assert comment['source_created'] == first['created'] and comment['model'] == 'first-model'


def test_case_chat_keeps_full_transcript_with_a_bounded_prompt(demo):
    import time
    from holdview.workflows import Jobs
    from holdview.store import read_record
    prompts = []
    class Runner:
        def run(self, agent, prompt, **kwargs):
            prompts.append(prompt)
            return dict(text='A useful conclusion.', agent=agent, model='synthetic', thread_id='test')
    case = create_case(demo, {})
    history = [{'role': 'user' if n % 2 == 0 else 'assistant', 'text': f'EARLY_TURN_{n}_END'} for n in range(40)]
    jobs = Jobs(demo, Runner())
    job = jobs.submit('chat', {'case': case['id'], 'agent': 'codex', 'question': 'Continue the case', 'history': history})
    for _ in range(200):
        result = jobs.get(job['id'])
        if result['status'] not in {'queued', 'running'}:
            break
        time.sleep(.01)
    assert result['status'] == 'completed', result
    record, _ = read_record(demo.path(result['path']))
    assert record['history'] == history
    assert 'EARLY_TURN_0_END' not in prompts[0] and 'EARLY_TURN_39_END' in prompts[0]


def test_producers_are_complete_and_lots_have_account_identity(demo):
    from holdview.events import portfolio_events
    from holdview.portfolio_briefing import home_radar
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    sample = dict(holding['lots'][0], term='short', days_to_long_term=5, long_term_on=(demo.today()+timedelta(days=5)).isoformat(), reconciled=True)
    holding['lots'] = [{**sample, 'lot_id': str(i)} for i in range(8)]
    events = portfolio_events(demo, p)
    lots = [e for e in events if e['kind'] == 'tax_lot']
    assert len(lots) == 8
    assert all(e['broker'] and e['account'] and e['lot_id'] for e in lots)
    assert len(home_radar(demo, p)['what_changed']) <= 5


def test_snoozed_resurfaced_closed_case_finding_returns_on_until(demo, monkeypatch):
    today = demo.today()
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed', 'resolution': 'Hold for now'})
    price(monkeypatch, 300)
    assert item(demo)['visible']
    action(demo, {'id': 'concentration:NVDA', 'action': 'snooze', 'until': (today + timedelta(days=3)).isoformat()})
    assert not item(demo)['visible']
    monkeypatch.setattr(demo, 'today', lambda: today + timedelta(days=3))
    assert item(demo)['visible']


def test_noop_views_do_not_rewrite_queue_or_facts_on_disk(demo):
    view(demo)
    queue_stat = demo.path('findings/queue.csv').stat().st_mtime_ns
    facts_stat = demo.path('portfolio/facts.md').stat().st_mtime_ns
    view(demo)
    assert demo.path('findings/queue.csv').stat().st_mtime_ns == queue_stat
    assert demo.path('portfolio/facts.md').stat().st_mtime_ns == facts_stat


def test_zero_share_lot_does_not_crash_audit(demo):
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    holding['lots'][0]['shares'] = Decimal(0)
    result = next(i for i in audit(demo, p)[0] if i['id'] == 'concentration:NVDA')
    assert any(l.get('note') == 'Lot has zero shares' for l in result['lots'])


def test_case_list_reflects_newer_thread_activity_without_breaking_save_hash(demo):
    import time
    from holdview.workflows import Jobs
    class Runner:
        def run(self, agent, prompt, **kwargs):
            return dict(text='Thread reply.', agent=agent, model='synthetic', thread_id='test')
    case = create_case(demo, {})
    before_hash = case['hash']
    time.sleep(0.02)
    jobs = Jobs(demo, Runner())
    job = jobs.submit('chat', {'case': case['id'], 'agent': 'codex', 'question': 'Check in', 'history': []})
    for _ in range(200):
        result = jobs.get(job['id'])
        if result['status'] not in {'queued', 'running'}:
            break
        time.sleep(.01)
    assert result['status'] == 'completed'
    listed = next(c for c in list_cases(demo) if c['id'] == case['id'])
    assert listed['updated'] > case['updated']
    saved = save_case(demo, {'id': case['id'], 'hash': before_hash, 'body': 'Updated notes'})
    assert saved['body'].strip() == 'Updated notes'


def test_ira_without_lots_or_basis_is_not_blocked_and_suggests_tax_advantaged_sale(demo):
    from holdview.imports import SCHEMAS
    from holdview.store import csv_text
    lots = [r for r in demo.snapshot()['lots'] if r['account'] != 'Rollover IRA']
    demo.put_rows('lots.csv', lots, SCHEMAS['lots'])
    snap_id = demo.snapshot()['id']
    demo.write(f'snapshots/{snap_id}-lots.csv', csv_text(lots, SCHEMAS['lots']))
    positions = demo.snapshot()['positions']
    for r in positions:
        if r['account'] == 'Rollover IRA':
            r['cost_basis'] = ''
    demo.write(f'snapshots/{snap_id}-positions.csv', csv_text(positions, SCHEMAS['positions']))
    result = view(demo)
    assert not any(i['kind'] == 'data' and i['accounts'][0]['account'] == 'Rollover IRA' for i in result['findings'])
    ira_data = next(i for i in audit(demo)[0] if i['kind'] == 'data' and i['accounts'][0]['account'] == 'Rollover IRA')
    assert ira_data['state'] == 'clear'
    conc = next(i for i in result['findings'] if i['id'] == 'concentration:NVDA')
    assert conc['trade_candidates'] and conc['trade_candidates'][0]['account'] == 'Rollover IRA'
    assert conc['trade_candidates'][0]['lots'] == []
    assert pretrade(demo, conc['trade_candidates'][0])['realized_gain'] is None


def test_add_comment_rejects_traversal_and_closing_resets_snooze_decision(demo, monkeypatch):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    with pytest.raises(ValueError, match='Choose a saved chat turn'):
        add_comment(demo, {'id': case['id'], 'source': 'cases/x/threads/../../AGENTS.md'})
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed'})
    price(monkeypatch, 300)
    assert item(demo)['visible']
    action(demo, {'id': 'concentration:NVDA', 'action': 'snooze', 'until': (demo.today() + timedelta(days=3)).isoformat()})
    reopened = save_case(demo, {'id': case['id'], 'hash': get_case(demo, case['id'])['hash'], 'status': 'open'})
    saved = save_case(demo, {'id': case['id'], 'hash': reopened['hash'], 'status': 'closed'})
    row = next(r for r in demo.rows('findings/queue.csv') if r['id'] == 'concentration:NVDA')
    assert row['decision'] == 'case' and row['until'] == ''


def test_edit_comment_preserves_frontmatter_and_blocks_system_notes(demo):
    from holdview.cases import edit_comment
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    system_note = next(c for c in case['comments'] if c['author'] == 'holdview')
    with pytest.raises(ValueError, match='Holdview system notes'):
        edit_comment(demo, {'id': case['id'], 'path': system_note['path'], 'text': 'Tampered'})
    with_user = add_comment(demo, {'id': case['id'], 'text': 'Original note'})
    user_note = next(c for c in with_user['comments'] if c['author'] == 'you')
    edited = edit_comment(demo, {'id': case['id'], 'path': user_note['path'], 'text': 'Revised note'})
    updated_note = next(c for c in edited['comments'] if c['path'] == user_note['path'])
    assert updated_note['body'].strip() == 'Revised note' and updated_note['author'] == 'you'


def test_unclassified_holdings_are_one_low_priority_task_not_stale_data(demo):
    p = portfolio(demo, raw=True)
    holding = next(h for h in p['holdings'] if h['accounts'] and h['asset_type'] not in {'cash', 'money_market'})
    for account in holding['accounts']:
        account['asset_type'] = 'unclassified'
    result = view(demo, p)
    data = [i for i in result['findings'] if i['kind'] == 'data']
    assert not any('Unclassified' in i['reason'] or 'unclassified' in json.dumps(i['measures']).lower() for i in data)
    task = next(i for i in result['findings'] if i['id'] == 'classify:portfolio')
    assert (task['priority'], task['state'], task['tickers']) == ('P2', 'active', [holding['ticker']])
    assert task['title'].startswith('Classify holdings')


def test_history_is_appended_without_rewriting_earlier_rows(demo, monkeypatch):
    view(demo)
    before = demo.path('findings/history.csv').read_text()
    action(demo, {'id': 'concentration:NVDA', 'action': 'accept', 'reason': 'Keep it'})
    price(monkeypatch, 10)
    view(demo)
    after = demo.path('findings/history.csv').read_text()
    assert after.startswith(before) and len(after) > len(before)


def test_saving_or_reopening_a_case_acknowledges_a_flagged_change(demo, monkeypatch):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    price(monkeypatch, 300)
    assert item(demo)['visible'] and item(demo)['has_change']
    case = get_case(demo, case['id'])
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'body': case['body'] + '\nLooked at the new weight.\n'})
    assert not item(demo)['visible']
    assert any(h['note'].startswith('Reviewed change in case') for h in demo.rows('findings/history.csv'))
    case = get_case(demo, case['id'])
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'closed'})
    price(monkeypatch, 600)
    assert item(demo)['visible']
    case = get_case(demo, case['id'])
    save_case(demo, {'id': case['id'], 'hash': case['hash'], 'status': 'open'})
    assert not item(demo)['visible']
    assert any(h['note'].startswith('Reopened case') for h in demo.rows('findings/history.csv'))


def test_last_checked_advances_without_rewriting_saved_review_state(demo, monkeypatch):
    day = demo.today().isoformat()
    p = portfolio(demo, raw=True)
    monkeypatch.setattr('holdview.findings.now', lambda: day+'T16:05:00+00:00')
    first = view(demo, p)
    queue = demo.path('findings/queue.csv').read_bytes()
    history = demo.path('findings/history.csv').read_bytes()
    monkeypatch.setattr('holdview.findings.now', lambda: day+'T16:06:00+00:00')
    second = view(demo, p)
    assert all(i['last_checked'] == day+'T16:06:00+00:00' for i in second['findings'])
    assert {i['id']: i['last_seen'] for i in first['findings']} == {i['id']: i['last_seen'] for i in second['findings']}
    assert demo.path('findings/queue.csv').read_bytes() == queue
    assert demo.path('findings/history.csv').read_bytes() == history


def test_finding_data_dates_identify_the_sources_used_by_each_check(demo, monkeypatch):
    p = portfolio(demo, raw=True)
    account_dates = {}
    lot_dates = {}
    for n, account in enumerate(p['snapshot']['accounts']):
        key = account['broker'], account['account']
        account['as_of'] = account_dates[key] = ['2026-11-27', '2026-12-18'][n % 2]
        account['lots_as_of'] = lot_dates[key] = ['2026-11-26', '2026-12-17'][n % 2]
    for holding in p['holdings']:
        for account in holding['accounts']:
            account['price_as_of'] = account_dates[account['broker'], account['account']]
    owner = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')['accounts'][0]
    key = owner['broker'], owner['account']
    filed_on = (demo.today()-timedelta(days=1)).isoformat()
    monkeypatch.setattr('holdview.findings.portfolio_events', lambda *args, **kwargs: [
        dict(ticker='NVDA', kind='filing', date=filed_on, title='Serious filing', accession='dated-source', serious=True),
        dict(ticker='NVDA', kind='tax_lot', date=demo.today().isoformat(), title='Lot timing', broker=key[0], account=key[1],
             lot_id='dated-lot', long_term_on=(demo.today()+timedelta(days=5)).isoformat()),
    ])
    items = view(demo, p)['findings']
    concentration = next(i for i in items if i['id'] == 'concentration:NVDA')
    assert concentration['data_dates']['Holdings'] == sorted(set(account_dates.values()))
    assert concentration['data_dates']['Prices'] == sorted(set(account_dates.values()))
    account_finding = next(i for i in items if i['kind'] == 'data' and i['accounts'] == [dict(broker=key[0], account=key[1])])
    assert account_finding['data_dates']['Holdings'] == [account_dates[key]]
    assert account_finding['data_dates']['Prices'] == [account_dates[key]]
    filing = next(i for i in items if i['kind'] == 'filing')
    assert filing['data_dates'] == {'Filed': [filed_on]}
    lot_wait = next(i for i in items if i['kind'] == 'ltcg_wait')
    assert lot_wait['data_dates'] == {'Holdings': [account_dates[key]], 'Tax lots': [lot_dates[key]]}


def test_missing_prices_do_not_appear_fresh_just_because_a_quote_date_exists(demo):
    p = portfolio(demo, raw=True)
    for holding in p['holdings']:
        for account in holding['accounts']:
            account.update(price=None, value=None, price_as_of=demo.today().isoformat())
    p['values_complete'] = False
    concentration = next(i for i in view(demo, p)['findings'] if i['id'] == 'concentration:NVDA')
    assert concentration['state'] == 'unavailable'
    assert concentration['data_dates']['Prices'] == ['']


def test_concentration_prices_isolate_target_ticker_from_older_other_holdings(demo):
    p = portfolio(demo, raw=True)
    today_iso = demo.today().isoformat()
    old_iso = '2026-11-27'
    for holding in p['holdings']:
        date_for_ticker = today_iso if holding['ticker'] == 'NVDA' else old_iso
        for account in holding['accounts']:
            account['price_as_of'] = date_for_ticker
    concentration = next(i for i in view(demo, p)['findings'] if i['id'] == 'concentration:NVDA')
    assert concentration['data_dates']['Prices'] == [today_iso]
    assert concentration['data_dates']['Other portfolio prices'] == [old_iso, today_iso]


def test_agent_suggestion_add_resolve_and_case_with_chat_provenance(demo):
    from holdview.store import markdown_record
    chat_path = 'chats/chat-review-1.md'
    demo.write(chat_path, markdown_record({
        'kind': 'chat',
        'conversation_id': 'conv-review-1',
        'agent': 'claude',
        'model': 'claude-sonnet',
        'created': '2026-12-20T09:00:00+00:00',
        'question': 'Review my portfolio',
        'history': [],
    }, 'Consider reviewing fund overlap between account holdings.'), immutable=True)

    added = add_finding(demo, {
        'title': 'Check fund overlap',
        'priority': 'P1',
        'quote': 'Consider reviewing fund overlap between account holdings.',
        'source': chat_path,
        'message': 1,
    })
    item = added['finding']
    assert item['id'].startswith('manual:')
    assert item['class'] == 'manual'
    assert item['kind'] == 'agent_suggestion'
    assert item['source']['source'] == chat_path
    assert item['source']['agent'] == 'claude'
    assert item['source']['model'] == 'claude-sonnet'
    assert item['source']['review_date'] == '2026-12-20'
    assert (demo.root / item['path']).is_file()

    # Only manual findings use Resolved; events use Reviewed.
    with pytest.raises(ValueError, match='Only agent suggestions use Resolved'):
        action(demo, {'id': 'concentration:NVDA', 'action': 'resolve'})
    with pytest.raises(ValueError, match='Only events use Reviewed'):
        action(demo, {'id': item['id'], 'action': 'review'})

    resolved = action(demo, {'id': item['id'], 'action': 'resolve'})
    resolved_item = next(i for i in resolved['findings'] if i['id'] == item['id'])
    assert resolved_item['decision'] == 'resolved'
    assert not resolved_item['visible']

    # Work through in a case creates both finding and case with source link.
    with_case = add_finding(demo, {
        'title': 'Evaluate cash drag',
        'priority': 'P2',
        'quote': 'Idle cash may be above your stated target.',
        'source': chat_path,
        'message': 1,
        'create_case': True,
    })
    case = with_case['case']
    assert with_case['finding']['id'] in case['findings']
    assert chat_path in case['body']
    assert case['comments'][0]['source'] == chat_path


def test_global_fact_pack_trims_oversized_raw_history(demo):
    from holdview.workflows import Jobs
    # Write enough transaction rows to blow past the 350k character limit.
    big_rows = [
        {'broker': 'Schwab', 'account': 'Personal taxable', 'date': '2026-12-01', 'ticker': 'NVDA',
         'action': 'BUY', 'shares': '1', 'price': '100', 'amount': '-100',
         'realized_gain': '', 'cash_sweep': 'no'}
        for _ in range(6000)
    ]
    demo.put_rows('transactions.csv', big_rows, list(big_rows[0].keys()))
    wf = Jobs(demo)
    text, _ = wf.context(ticker='', attachments=[])
    assert len(text) <= 350_000
    payload = json.loads(text)
    assert 'transactions' in payload.get('trimmed_for_size', {})
    assert len(payload['transactions']['rows']) == 200


def test_new_cases_and_comments_use_clean_numbered_paths(demo):
    created = create_case(demo, {'title': 'Clean paths check', 'description': 'Simple description.'})
    number = created['number']
    assert created['id'] == number
    assert created['path'] == f'cases/{number}/case.md'
    assert '## Plan or conclusion' not in created['body']
    c1 = add_comment(demo, {'id': number, 'text': 'First comment'})
    c2 = add_comment(demo, {'id': number, 'text': 'Second comment'})
    assert c1['comments'][0]['path'] == f'cases/{number}/comments/1.md'
    assert c1['comments'][0]['number'] == 1
    assert c2['comments'][1]['path'] == f'cases/{number}/comments/2.md'
    assert c2['comments'][1]['number'] == 2
    deleted = delete_comment(demo, {'id': number, 'path': c1['comments'][0]['path']})
    assert [c['number'] for c in deleted['comments']] == [2]
    deleted = delete_comment(demo, {'id': number, 'path': c2['comments'][1]['path']})
    assert deleted['comments'] == []
    added = add_comment(demo, {'id': number, 'text': 'Third comment'})
    assert added['comments'][0]['number'] == 3
    assert added['comments'][0]['path'] == f'cases/{number}/comments/3.md'


def test_delete_conversation_archives_global_and_case_threads(demo):
    from holdview.server import App
    from holdview.store import markdown_record
    app = App(demo)
    demo.write('chats/chat-arch-1.md', markdown_record({
        'kind': 'chat',
        'conversation_id': 'conv-arch-1',
        'agent': 'codex',
        'created': '2026-12-21T01:00:00+00:00',
        'question': 'Global Q',
        'history': [],
    }, 'Global A'), immutable=True)
    assert any(c['id'] == 'conv-arch-1' for c in app.conversations('chat'))
    res = app.delete_conversation('chat', 'conv-arch-1')
    assert res['archived'] == 1
    assert res['folder'] == 'archive/chats'
    assert not any(c['id'] == 'conv-arch-1' for c in app.conversations('chat'))
    assert (demo.root / 'archive/chats/chat-arch-1.md').is_file()

    case = create_case(demo, {'title': 'Archive thread test'})
    demo.write(f"cases/{case['id']}/threads/chat-case-1.md", markdown_record({
        'kind': 'chat',
        'conversation_id': 'conv-case-1',
        'agent': 'claude',
        'created': '2026-12-21T02:00:00+00:00',
        'question': 'Case Q',
        'history': [],
    }, 'Case A'), immutable=True)
    assert any(c['id'] == 'conv-case-1' for c in app.conversations('chat', case['id']))
    res2 = app.delete_conversation('chat', 'conv-case-1', case['id'])
    assert res2['archived'] == 1
    assert res2['folder'] == f"archive/cases/{case['id']}/threads"
    assert not any(c['id'] == 'conv-case-1' for c in app.conversations('chat', case['id']))
    assert (demo.root / f"archive/cases/{case['id']}/threads/chat-case-1.md").is_file()
