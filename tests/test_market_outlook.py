from datetime import datetime, timezone
import json
import math
import threading
from urllib.parse import unquote, urlparse

import pytest

from holdview.vix import HISTORY_URL as VIX_URL

VIX_CSV = "DATE,OPEN,HIGH,LOW,CLOSE\n12/10/2026,18,19,17,18\n12/11/2026,19,20,18,19\n"

from holdview.market_outlook import (CACHE, CALENDAR_URL, INSTRUMENTS, MarketOutlook,
    evidence_snapshot, market_session, outlook_view, parse_calendar, parse_quote)

NOW = datetime(2026, 12, 14, 16, tzinfo=timezone.utc)


def quote_payload(symbol, *, price=101, previous=100, stamp=None):
    return {'chart': {'result': [{'meta': {'symbol': symbol, 'regularMarketPrice': price,
        'regularMarketTime': (stamp or NOW).timestamp(), 'previousClose': previous,
        'shortName': 'Synthetic contract'}}]}}


def cached_market(current=NOW):
    return {'quotes': {symbol: parse_quote(symbol, quote_payload(symbol, stamp=current), current)
                       for symbol, _, _ in INSTRUMENTS},
            'calendar': {'from': '2026-12-13', 'through': '2026-12-19', 'fetched_at': current.isoformat(),
                'events': [{'title': 'Synthetic rate announcement', 'at': '2026-12-14T19:00:00+00:00',
                            'forecast': '4.00%', 'previous': '4.25%', 'actual': None,
                            'source': 'Forex Factory', 'source_url': 'https://www.forexfactory.com/calendar'}]}}


@pytest.mark.parametrize('stamp,phase', [
    ('2026-12-14T14:00:00+00:00', 'premarket'),
    ('2026-12-14T14:30:00+00:00', 'open'),
    ('2026-12-14T21:00:00+00:00', 'after_hours'),
    ('2026-12-25T16:00:00+00:00', 'closed'),  # Christmas, not just a weekday rule.
    ('2026-11-27T17:59:00+00:00', 'open'),
    ('2026-11-27T18:00:00+00:00', 'after_hours'),  # Actual early close.
    ('2026-03-09T13:29:00+00:00', 'premarket'),
    ('2026-03-09T13:30:00+00:00', 'open'),  # DST changes UTC opening time.
])
def test_regular_session_boundaries_holidays_early_closes_and_dst(stamp, phase):
    assert market_session(datetime.fromisoformat(stamp))['phase'] == phase


def test_quote_baseline_can_be_missing_without_becoming_zero():
    result = parse_quote('ES=F', quote_payload('ES=F', previous=None), NOW)
    assert result['price'] == 101
    assert result['change'] is None and result['change_pct'] is None
    assert result['may_be_delayed'] and result['source_url'].endswith('ES%3DF/')


@pytest.mark.parametrize('price', [None, 0, -1, math.nan, math.inf, True])
def test_invalid_quotes_are_rejected(price):
    with pytest.raises(ValueError):
        parse_quote('ES=F', quote_payload('ES=F', price=price), NOW)


def test_calendar_keeps_source_forecasts_separate_from_actual_results(store):
    parsed = parse_calendar([
        {'country': 'USD', 'date': '2026-12-14T14:00:00-05:00', 'title': 'Synthetic rate announcement',
         'forecast': '4.00%', 'previous': '4.25%', 'impact': 'High'},
        {'country': 'EUR', 'date': '2026-12-14T10:00:00+01:00', 'title': 'Foreign event'},
    ])
    assert len(parsed['events']) == 1
    event = parsed['events'][0]
    assert event['at'] == '2026-12-14T19:00:00+00:00' and event['actual'] is None
    assert event['forecast'] == '4.00%'
    store.write(CACHE, json.dumps({'calendar': {**parsed, 'fetched_at': NOW.isoformat()}}))
    view = outlook_view(store, current=datetime(2026, 12, 14, 20, tzinfo=timezone.utc))
    assert view['calendar']['events'][0]['elapsed'] is True
    assert 'not actual release results' in view['calendar']['coverage']


def test_partial_refresh_preserves_saved_quote_and_labels_it_stale(store):
    current = datetime.now(timezone.utc)
    store.write(CACHE, json.dumps(cached_market(current)))
    calls = []
    def fetch(url):
        calls.append(url)
        if url == VIX_URL:
            return VIX_CSV
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': current.isoformat(), 'title': 'Synthetic event'}]
        symbol = unquote(urlparse(url).path.rsplit('/', 1)[-1])
        if symbol == 'ES=F':
            raise ValueError('Synthetic outage')
        return quote_payload(symbol, price=102, stamp=current)
    service = MarketOutlook(store, fetcher=fetch)
    service.start(force=True)
    assert service.done.wait(5)
    rows = {r['symbol']: r for r in service.view()['quotes']}
    assert rows['ES=F']['price'] == 101 and rows['ES=F']['stale'] and rows['ES=F']['error']
    assert rows['NQ=F']['price'] == 102 and not rows['NQ=F']['error']
    service.start()
    assert len(calls) == 8  # A fresh attempt is cached even if one provider row failed.


def test_demo_and_e2e_never_contact_live_providers(store, monkeypatch):
    monkeypatch.setenv('HOLDVIEW_E2E', '1')
    monkeypatch.setattr('holdview.market_outlook.fetch_public_json', lambda url: pytest.fail('No live provider'))
    monkeypatch.setattr('holdview.vix.fetch_history', lambda url: pytest.fail('No live VIX provider'))
    assert MarketOutlook(store).start(force=True)['running'] is False


def test_overlapping_refresh_requests_share_one_provider_batch(store):
    entered, release = threading.Event(), threading.Event()
    calls = []
    current = datetime.now(timezone.utc)
    def fetch(url):
        calls.append(url)
        entered.set()
        assert release.wait(3)
        if url == VIX_URL:
            return VIX_CSV
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': current.isoformat(), 'title': 'Synthetic event'}]
        symbol = unquote(urlparse(url).path.rsplit('/', 1)[-1])
        return quote_payload(symbol, stamp=current)
    service = MarketOutlook(store, fetcher=fetch)
    try:
        service.start(force=True)
        assert entered.wait(3)
        service.start(force=True)
    finally:
        release.set()
    assert service.done.wait(5)
    assert len(calls) == 8


def test_news_outage_does_not_erase_new_market_quotes(store, monkeypatch):
    current = datetime.now(timezone.utc)
    def fetch(url):
        if url == VIX_URL:
            return VIX_CSV
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': current.isoformat(), 'title': 'Synthetic event'}]
        symbol = unquote(urlparse(url).path.rsplit('/', 1)[-1])
        return quote_payload(symbol, price=105, stamp=current)
    monkeypatch.setattr('holdview.market_outlook.fetch_public_json', fetch)
    monkeypatch.setattr('holdview.vix.fetch_history', lambda url: VIX_CSV)
    def fail(*args, **kwargs):
        raise OSError('Synthetic news outage')
    monkeypatch.setattr('holdview.news.refresh_macro_news', fail)
    service = MarketOutlook(store)
    service._run()
    view = service.view()
    assert all(row['price'] == 105 for row in view['quotes'])
    assert view['news_error'] and not view['error']


def test_context_freezes_futures_news_calendar_and_holdings(demo):
    from holdview.research import attach_context
    demo.write(CACHE, json.dumps(cached_market()))
    demo.write('research/news/MACRO.json', json.dumps({'fetched_at': NOW.isoformat(), 'items': [
        {'title': 'Synthetic overnight story', 'published_at': '2026-12-13T22:00:00+00:00',
         'url': 'https://example.com/overnight', 'source': 'Synthetic News'},
        {'title': 'Synthetic session story', 'published_at': '2026-12-14T15:00:00+00:00',
         'url': 'https://example.com/session', 'source': 'Synthetic News'},
        {'title': 'Future story excluded', 'published_at': '2026-12-15T15:00:00+00:00',
         'url': 'https://example.com/future', 'source': 'Synthetic News'},
    ]}))
    demo.put_rows('calendar.csv', [{'ticker': 'NVDA', 'date': '2026-12-14', 'status': 'estimated',
                                  'source': 'https://example.com/earnings', 'confirmed_at': ''}])
    saved = evidence_snapshot(demo, current=NOW)
    from holdview.files import capabilities
    assert not capabilities(saved['path'])['editable'] and not capabilities(saved['path'])['renameable']
    before = demo.path(saved['path']).read_bytes()
    text = before.decode()
    payload = json.loads(text.split('```json\n', 1)[1].split('\n```', 1)[0])
    assert payload['news']['overnight'][0]['title'] == 'Synthetic overnight story'
    assert payload['news']['regular_session'][0]['title'] == 'Synthetic session story'
    assert 'Future story excluded' not in text
    assert payload['holdings'] and payload['holdings_snapshot']
    assert payload['calendar']['saved_earnings'][0]['status'] == 'estimated'
    assert payload['calendar']['economic']['events'][0]['actual'] is None
    assert 'rest of today' in saved['prompt']
    demo.write(CACHE, json.dumps({'quotes': {}}))
    evidence = attach_context(demo, [{'path': saved['path'], 'hash': saved['hash']}])
    assert evidence and demo.path(saved['path']).read_bytes() == before


def test_refresh_adds_live_day_moves_for_held_tickers_and_keeps_old_ones_on_failure(demo):
    from holdview.market_outlook import holding_tickers, yahoo_symbol
    tickers = holding_tickers(demo)
    assert tickers and len(tickers) == len(set(tickers))
    current = datetime.now(timezone.utc)
    failing = tickers[-1]
    demo.write(CACHE, json.dumps({'holdings': {failing: {'price': 50, 'previous_close': 49, 'change': 1,
        'change_pct': 2.04, 'as_of': current.isoformat(), 'source': 'Yahoo Finance'}, 'SOLD': {'price': 1}}}))
    calls = []
    def fetch(url):
        calls.append(url)
        if url == VIX_URL:
            return VIX_CSV
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': current.isoformat(), 'title': 'Synthetic event'}]
        symbol = unquote(urlparse(url).path.rsplit('/', 1)[-1])
        if symbol == yahoo_symbol(failing):
            raise ValueError('Synthetic outage')
        return quote_payload(symbol, price=110, previous=100, stamp=current)
    service = MarketOutlook(demo, fetcher=fetch)
    service.start(force=True)
    assert service.done.wait(5)
    held = service.view()['holdings']
    assert len(calls) == 8 + len(tickers)
    assert set(held) == set(tickers)  # A position no longer held drops out.
    first = held[tickers[0]]
    assert first['change'] == 10 and round(first['change_pct'], 6) == 10 and not first['stale']
    assert held[failing]['price'] == 50 and held[failing]['stale'] and held[failing]['error']


def test_yahoo_symbols_use_dashes_for_share_classes():
    from holdview.market_outlook import yahoo_symbol
    assert yahoo_symbol('brk.b') == 'BRK-B' and yahoo_symbol('AAPL') == 'AAPL'


@pytest.mark.parametrize('current,closing,old', [
    # Wednesday 10:52 PM ET: the indexes last printed just after today's 4 PM close.
    (datetime(2026, 12, 17, 3, 52, tzinfo=timezone.utc), datetime(2026, 12, 16, 21, 36, tzinfo=timezone.utc),
     datetime(2026, 12, 15, 21, 36, tzinfo=timezone.utc)),
    # Saturday: Friday's close is the latest price there is.
    (datetime(2026, 12, 19, 15, tzinfo=timezone.utc), datetime(2026, 12, 18, 21, 1, tzinfo=timezone.utc),
     datetime(2026, 12, 17, 21, 1, tzinfo=timezone.utc)),
])
def test_closing_prints_are_not_stale_outside_regular_hours(store, current, closing, old):
    quotes = {symbol: parse_quote(symbol, quote_payload(symbol, stamp=closing), closing) for symbol, _, _ in INSTRUMENTS}
    quotes['^DJI'] = parse_quote('^DJI', quote_payload('^DJI', stamp=old), old)
    holdings = {'NEW': {'price': 10, 'as_of': closing.isoformat()}, 'OLD': {'price': 10, 'as_of': old.isoformat()}}
    store.write(CACHE, json.dumps({'quotes': quotes, 'holdings': holdings}))
    view = outlook_view(store, current=current)
    rows = {r['symbol']: r for r in view['quotes']}
    assert view['session']['phase'] in {'after_hours', 'closed'}
    assert not rows['^GSPC']['stale'] and rows['^GSPC']['at_close']
    assert rows['^DJI']['stale'] and not rows['^DJI']['at_close']  # A missed close is still stale.
    assert rows['ES=F']['stale'] and not rows['ES=F']['at_close']  # Futures trade overnight, so hours-old is stale.
    assert not view['holdings']['NEW']['stale'] and view['holdings']['OLD']['stale']


def test_regular_hours_keep_the_thirty_minute_rule(store):
    current = datetime(2026, 12, 16, 17, tzinfo=timezone.utc)
    stamp = datetime(2026, 12, 16, 16, tzinfo=timezone.utc)
    store.write(CACHE, json.dumps({'quotes': {'^GSPC': parse_quote('^GSPC', quote_payload('^GSPC', stamp=stamp), stamp)}}))
    row = next(r for r in outlook_view(store, current=current)['quotes'] if r['symbol'] == '^GSPC')
    assert row['stale'] and not row['at_close']


def test_quote_keeps_the_exchange_delay_yahoo_reports():
    payload = quote_payload('ES=F')
    payload['chart']['result'][0]['meta']['exchangeDataDelayedBy'] = 10
    assert parse_quote('ES=F', payload, NOW)['delay_minutes'] == 10
    # Missing or nonsense values are unknown, not zero.
    assert parse_quote('ES=F', quote_payload('ES=F'), NOW)['delay_minutes'] is None
    payload['chart']['result'][0]['meta']['exchangeDataDelayedBy'] = 'soon'
    assert parse_quote('ES=F', payload, NOW)['delay_minutes'] is None
