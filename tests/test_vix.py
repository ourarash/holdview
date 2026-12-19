"""Only synthetic Cboe-shaped data; no public-provider requests."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from holdview import vix
from holdview.market_outlook import CACHE, MarketOutlook, outlook_view
from test_market_outlook import VIX_CSV, CALENDAR_URL, quote_payload

NOW = datetime(2026, 12, 14, 22, tzinfo=timezone.utc)
CLOSE = datetime(2026, 12, 14, 21, tzinfo=timezone.utc)


def test_vix_parser_sorts_limits_and_rejects_bad_closes():
    start = datetime(2026, 10, 1)
    rows = [(start + timedelta(days=i)).strftime('%m/%d/%Y') + f',1,1,1,{10+i/10}' for i in range(70)]
    text = 'DATE,OPEN,HIGH,LOW,CLOSE\n' + '\n'.join(reversed(rows))
    text += '\n12/15/2026,1,1,1,99\n12/14/2026,1,1,1,nan\n12/13/2026,1,1,1,-1\ninvalid,1,1,1,15\n'
    points = vix.parse_history(text, NOW)
    assert len(points) == 30
    assert points[0]['date'] == '2026-11-10' and points[-1]['date'] == '2026-12-09'
    assert points[-1]['close'] == 16.9
    for text in ('<html>Error</html>', 'DATE,CLOSE\n12/14/2026,NaN\n', 'DATE,CLOSE\n12/14/2026,0\n', {}):
        with pytest.raises(ValueError):
            vix.parse_history(text, NOW)


def test_vix_dates_changes_and_unknown_baselines_remain_explicit(store):
    points = vix.parse_history(VIX_CSV, NOW)
    record = {'points': points, 'fetched_at': NOW.isoformat()}
    during_session = datetime(2026, 12, 14, 16, tzinfo=timezone.utc)
    store.write(CACHE, json.dumps({'vix': record}))
    view = outlook_view(store, current=during_session)['vix']
    assert view['value'] == 19 and view['change'] == 1
    assert view['change_pct'] == pytest.approx(100/18)
    assert view['as_of'] == '2026-12-11' and not view['stale']
    assert outlook_view(store, current=NOW)['vix']['stale']
    assert vix.view({'points': points[-1:]}, CLOSE)['change'] is None
    empty = vix.view({}, CLOSE)
    assert empty['value'] is None and empty['change_pct'] is None and empty['points'] == []


def test_daily_cache_retries_missed_closes_hourly_and_keeps_weekend_data_current():
    record = {'points': vix.parse_history(VIX_CSV, NOW), 'attempted_at': NOW.isoformat()}
    assert not vix.refresh_due(record, NOW, CLOSE)
    assert vix.refresh_due(record, NOW + timedelta(hours=1), CLOSE)
    assert vix.refresh_due(record, NOW, CLOSE, force=True)
    friday_close = datetime(2026, 12, 11, 21, tzinfo=timezone.utc)
    saturday = datetime(2026, 12, 12, 16, tzinfo=timezone.utc)
    assert not vix.refresh_due({'points': record['points']}, saturday, friday_close)
    assert vix.refresh_due({**record, 'error': 'outage'}, NOW + timedelta(hours=1), friday_close)


def test_vix_outage_does_not_erase_saved_closes_or_other_market_data(store, monkeypatch):
    points = vix.parse_history(VIX_CSV, NOW)
    store.write(CACHE, json.dumps({'vix': {'points': points, 'fetched_at': NOW.isoformat()}}))
    def fetch(url):
        if url == vix.HISTORY_URL:
            raise OSError('Synthetic VIX outage')
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': NOW.isoformat(), 'title': 'Synthetic event'}]
        from urllib.parse import unquote, urlparse
        return quote_payload(unquote(urlparse(url).path.rsplit('/', 1)[-1]), stamp=NOW)
    service = MarketOutlook(store, fetcher=fetch)
    service._run(force=True)
    saved = service.view()['vix']
    assert saved['points'] == points and saved['value'] == 19 and saved['error'] and saved['stale']
    assert all(q.get('price') == 101 for q in service.view()['quotes'])
    assert not service.view()['error']


def test_vix_success_is_cached_and_frozen_in_evidence(store):
    from holdview.market_outlook import evidence_snapshot
    def fetch(url):
        if url == vix.HISTORY_URL:
            return VIX_CSV
        if url == CALENDAR_URL:
            return [{'country': 'USD', 'date': NOW.isoformat(), 'title': 'Synthetic event'}]
        from urllib.parse import unquote, urlparse
        return quote_payload(unquote(urlparse(url).path.rsplit('/', 1)[-1]), stamp=NOW)
    MarketOutlook(store, fetcher=fetch)._run(force=True)
    saved = evidence_snapshot(store, current=NOW)
    before = store.path(saved['path']).read_bytes()
    payload = json.loads(before.decode().split('```json\n', 1)[1].split('\n```', 1)[0])
    assert payload['market']['vix']['value'] == 19
    assert payload['market']['vix']['source'] == 'Cboe'
    store.write(CACHE, '{}')
    assert store.path(saved['path']).read_bytes() == before
