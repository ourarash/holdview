from datetime import datetime, timedelta
from decimal import Decimal as D

import pytest

from holdview.indicators import MODULES, compute, parameters
from holdview.market import adjusted_chart_rows
from holdview.signal_config import defaults, save_config
from holdview.signals import gauge, reading
from test_indicators import series

EXTRA = ('ichimoku', 'sequential', 'stochastic', 'adx', 'atr', 'obv', 'vwap')


@pytest.mark.parametrize('direction', [-1, 0, 1])
def test_library_synthetic_trends_flat_and_full_seeds(direction):
    rows = series(direction)
    result = compute(rows)
    last = result[-1]
    assert last['atr'] == 2
    assert last['adx'] == (100 if direction else 0)
    assert last['obv'] == direction*29900
    assert last['obv_change'] == direction*2000
    assert last['cloud_a'] is not None and last['cloud_b'] is not None
    assert last['stoch_k'] == (D(100)*14/15 if direction > 0 else D(100)/15 if direction < 0 else 50)
    assert last['vwap'] is None  # Session VWAP never pretends to be a daily indicator.
    for key, first in [('atr', 13), ('adx', 27), ('stoch_d', 17), ('cloud_b', 77), ('obv_change', 20)]:
        assert result[first-1][key] is None
        assert result[first][key] is not None


def test_each_added_price_indicator_uses_split_adjusted_series():
    rows = series()
    split = [dict(r, adjusted_close=r['close']) for r in rows]
    for row in split[:150]:
        for field in ('open', 'high', 'low', 'close'):
            row[field] = str(D(row[field])*10)
    adjusted, complete = adjusted_chart_rows(split)
    assert complete
    a, b = compute(rows), compute(adjusted)
    for name in EXTRA:
        for field in MODULES[name].SPEC['fields']:
            assert a[-1][field] == b[-1][field], (name, field)


def test_sequential_interrupted_setup_perfected_nine_and_countdown_thirteen():
    calc = MODULES['sequential'].compute
    rows = series(-1, 30)
    result = calc(rows, {})
    assert result[12]['seq_setup'] == 9 and result[12]['seq_perfected'] is True
    assert result[12]['seq_countdown'] == 1
    assert result[24]['seq_countdown'] == 13
    assert result[24]['seq_direction'] == -1
    interrupted = series(-1, 20)
    interrupted[8]['close'] = '2000'
    result = calc(interrupted, {})
    assert result[8]['seq_setup'] == 1 and result[8]['seq_direction'] == 1
    assert not any(r['seq_setup'] == 9 for r in result[:17])
    # Countdown comparisons need not be consecutive. A close equal to the old
    # low qualifies; a close above it pauses rather than erasing the count.
    paused = series(-1, 30)
    paused[20]['close'] = '984.5'
    paused[20]['high'] = '985.5'
    result = calc(paused, {})
    assert result[20]['seq_countdown'] == 0
    assert any(r['seq_countdown'] == 13 for r in result[25:])


def test_missing_volume_does_not_rebase_obv_or_fill_zero():
    rows = series(n=30)
    rows[5]['volume'] = ''
    calculated = compute(rows)
    assert calculated[4]['obv'] == 400
    assert all(r['obv'] is None for r in calculated[5:])


def intraday(start='2026-11-24T09:30:00-05:00', n=3):
    first = datetime.fromisoformat(start)
    return [{**row, 'date': (first+timedelta(minutes=i)).isoformat()} for i, row in enumerate(series(n=n))]


def test_vwap_is_session_anchored_requires_open_and_preserves_missing_data():
    rows = intraday()+intraday('2026-11-25T09:30:00-05:00')
    result = compute(rows, interval='1m', session_open='09:30:00')
    assert [r['vwap'] for r in result] == [D(1000), D('1000.5'), D(1001)]*2
    assert all(r['vwap'] is None for r in compute(rows, interval='1m'))
    result = compute(rows[1:], interval='1m', session_open='09:30:00')
    assert result[0]['vwap'] is None and result[1]['vwap'] is None
    assert result[2]['vwap'] == 1000
    rows[1]['volume'] = ''
    result = compute(rows, interval='1m', session_open='09:30:00')
    assert result[1]['vwap'] is None and result[2]['vwap'] is None
    assert result[3]['vwap'] == 1000
    result = compute(intraday(n=4)[::2], interval='1m', session_open='09:30:00')
    assert result[0]['vwap'] == 1000 and result[1]['vwap'] is None


def test_context_indicators_do_not_add_votes_and_settings_start_distinct_series(demo):
    choices = defaults()
    base = gauge(series(), choices)
    choices['enabled'] += ['adx', 'ichimoku', 'atr', 'obv']
    added = gauge(series(), choices)
    assert added['score'] == base['score']
    assert added['modules']['atr']['group'] is None and added['modules']['atr']['score'] is None
    trend = next(g for g in added['inputs'] if g['key'] == 'trend')
    assert set(trend['modules']) == {'sma', 'adx', 'ichimoku'}
    before = reading(demo, 'NVDA')['config_hash']
    save_config(demo, 'NVDA', {'enabled': choices['enabled'], 'parameters': {'adx': {'period': 10}}})
    after = reading(demo, 'NVDA')
    assert after['config_hash'] != before
    assert after['modules']['adx']['parameters']['period'] == 10
    for bad in ({'stochastic': {'low': 90, 'high': 80}}, {'adx': {'strength': 0}}, {'vwap': {'period': 5}}):
        with pytest.raises(ValueError):
            parameters(bad)
