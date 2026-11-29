import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from holdview.signal_config import defaults, save_config
from holdview.signal_scorecard import scorecard
from holdview.signals import gauge, reading, bar_complete


def rows(n=400, direction=1):
    output = []
    day = date(2023, 1, 2)
    while len(output) < n:
        if day.weekday() < 5:
            close = D(1000)+direction*D(len(output))/10
            output.append({'date': day.isoformat(), 'open': str(close), 'high': str(close+D('.01')),
                           'low': str(close-D('.01')), 'close': str(close), 'adjusted_close': str(close), 'volume': '100'})
        day += timedelta(days=1)
    return output


def test_directional_dial_does_not_cancel_a_trend_with_overbought_stretch():
    result = gauge(rows(), defaults())
    assert result['score'] > D('.8')
    assert result['label'] == 'Strong trend' and result['available'] == 3
    assert result['stretch_label'] == 'Overbought'
    assert next(i['score'] for i in result['inputs'] if i['key'] == 'stretch') < 0
    assert gauge(rows(direction=-10), defaults())['label'] == 'Weak trend'
    flat = gauge(rows(direction=0), defaults())
    assert next(i['score'] for i in flat['inputs'] if i['key'] == 'stretch') == 0
    assert gauge(rows(n=20), defaults())['score'] is None


def test_readings_deduplicate_by_closed_bar_config_and_preserve_exact_parameters(store):
    prices = rows()
    store.put_rows('prices/TEST.csv', prices)
    first = reading(store, 'TEST')
    saved = store.path('signals/readings.csv').read_bytes()
    again = reading(store, 'TEST', log_source='batch')
    assert first['config_hash'] == again['config_hash']
    assert store.path('signals/readings.csv').read_bytes() == saved
    assert store.rows('signals/readings.csv')[0]['source'] == 'on_demand'
    save_config(store, 'TEST', {'weights': {'trend': '2', 'momentum': '1', 'drawdown': '1'}})
    changed = reading(store, 'TEST')
    assert first['config_hash'] != changed['config_hash']
    assert len(store.rows('signals/readings.csv')) == 2
    assert json.loads(store.rows('signals/readings.csv')[0]['params_json'])['weights']['trend'] == '1'


def test_equivalent_numeric_settings_and_automatic_source_do_not_fork_series(demo):
    first = reading(demo, 'NVDA')
    from holdview.signal_config import config
    choice = config(demo, 'NVDA')
    choice['weights']['trend'] = '1.0'
    choice['parameters']['bollinger']['multiplier'] = '2.00'
    choice['enabled'].reverse()
    save_config(demo, 'NVDA', {**choice, 'source': 'local'})
    assert reading(demo, 'NVDA')['config_hash'] == first['config_hash']


def test_settings_are_per_ticker_and_interval_and_never_silently_accept_unknowns(store):
    save_config(store, 'TEST', {'interval': '1h', 'source': 'yahoo', 'weights': {'trend': '2', 'momentum': '1', 'drawdown': '0'}})
    from holdview.signal_config import config
    assert config(store, 'TEST')['interval'] == '1h'
    save_config(store, 'TEST', {'parameters': {'rsi': {'period': 20}}})
    assert config(store, 'TEST')['parameters']['roc']['long'] == 35
    assert config(store, 'TEST', '1d')['parameters']['roc']['long'] == 252
    assert config(store, 'OTHER')['interval'] == '1d'
    for data in ({'interval': '2d'}, {'enabled': ['unknown']}, {'thresholds': {}}, {'horizons': [0]},
                 {'weights': {'trend': 0, 'momentum': 0, 'drawdown': 0}}, {'parameters': {'rsi': {'period': 'unknown'}}}):
        with pytest.raises(ValueError):
            save_config(store, 'TEST', data)


def test_live_candles_are_explicitly_excluded_until_closed(store, monkeypatch):
    current = datetime(2025, 1, 2, 15, 31, tzinfo=timezone.utc)
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return current.astimezone(tz) if tz else current.replace(tzinfo=None)
    monkeypatch.setattr('holdview.signals.datetime', FixedDateTime)
    prices = rows()
    prices.append({**prices[-1], 'date': current.date().isoformat()})
    store.put_rows('prices/TEST.csv', prices)
    result = reading(store, 'TEST')
    assert result['live_bars_excluded'] == 1
    assert result['bar_date'] == prices[-2]['date']
    assert len(result['rows']) == len(prices)
    current = datetime(2024, 1, 2, 15, 31, tzinfo=timezone.utc)
    bar = {'date': '2024-01-02T15:30:00+00:00', 'timestamp': str(int(current.timestamp())-60)}
    assert bar_complete(bar, '1m', {}, current)
    assert not bar_complete(bar, '5m', {}, current)


def test_scorecard_uses_exact_horizons_separate_configs_and_flags_overlap(store):
    full = rows(n=420)
    spy = rows(n=420, direction=0)
    for end in range(300, 332):
        store.put_rows('prices/TEST.csv', full[:end])
        reading(store, 'TEST', log_source='batch')
    store.put_rows('prices/TEST.csv', full)
    store.put_rows('prices/SPY.csv', spy)
    result = scorecard(store, 'TEST', '1d')
    strong = next(r for r in result['records'] if r['kind'] == 'gauge' and r['horizon'] == 5)
    assert strong['samples'] == 32 and strong['hit_rate_pct'] == 100
    assert strong['overlapping_windows'] and not strong['too_few'] and not strong['no_edge']
    expected = sum((100*(D(full[end+4]['close'])/D(full[end-1]['close'])-1) for end in range(300, 332)), D(0))/32
    assert strong['average_vs_spy_pct'] == expected
    assert next(r for r in result['records'] if r['kind'] == 'action')['hit_rate_pct'] is None  # Watch has no trade direction.
    assert any(r['kind'] == 'indicator' and r['label'].startswith('rsi:') for r in result['records'])
    for row in full[333:]:
        for key in ('open', 'high', 'low', 'close', 'adjusted_close'):
            row[key] = '100'
    store.put_rows('prices/TEST.csv', full)
    after = scorecard(store, 'TEST', '1d')
    assert next(r for r in after['records'] if r['kind'] == 'gauge' and r['horizon'] == 5)['no_edge']


def test_missing_adjustments_are_excluded_and_small_samples_are_not_confidence(store):
    full = rows()
    store.put_rows('prices/TEST.csv', full[:300])
    reading(store, 'TEST')
    store.put_rows('prices/TEST.csv', full)
    store.put_rows('prices/SPY.csv', rows(direction=0))
    assert all(r['too_few'] for r in scorecard(store, 'TEST')['records'])
    for r in full:
        r['adjusted_close'] = ''
    store.put_rows('prices/UNKNOWN.csv', full[:300])
    reading(store, 'UNKNOWN')
    result = scorecard(store, 'UNKNOWN')
    assert not result['records']
    assert result['excluded']['Incomplete candle or adjustment data unavailable'] == 3
