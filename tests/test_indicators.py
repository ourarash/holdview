from decimal import Decimal as D

import pytest

from holdview.indicators import compute, parameters
from holdview.market import adjusted_chart_rows


def series(direction=1, n=300):
    return [{'date': str(i), 'open': str(1000+direction*i), 'high': str(1001+direction*i),
             'low': str(999+direction*i), 'close': str(1000+direction*i), 'volume': '100'} for i in range(n)]


@pytest.mark.parametrize('direction', [-1, 0, 1])
def test_decimal_indicators_on_known_synthetic_trends(direction):
    rows = series(direction)
    result = compute(rows)
    last = result[-1]
    assert last['sma50'] == sum((D(r['close']) for r in rows[-50:]), D(0))/50
    assert last['rsi'] == {1: D(100), 0: D(50), -1: D(0)}[direction]
    assert last['roc_long'] == 100*(D(rows[-1]['close'])/D(rows[-253]['close'])-1)
    assert all(result[0][key] is None for key in ('sma50', 'sma200', 'macd', 'rsi', 'bb_upper', 'trailing_high'))
    assert result[198]['sma200'] is None


def test_split_adjustments_are_exact_and_do_not_create_a_false_cliff():
    rows = series(n=300)
    for i, row in enumerate(rows):
        close = row['close']
        row['adjusted_close'] = close
        if i < 150:
            for key in ('open', 'high', 'low', 'close'):
                row[key] = str(D(row[key])*10)
    adjusted, complete = adjusted_chart_rows(rows)
    assert complete
    assert D(adjusted[149]['close']) == D('1149')
    assert compute(adjusted)[-1]['rsi'] == 100
    assert compute(adjusted)[-1]['sma50'] == compute(series())[-1]['sma50']


def test_unknown_parameters_and_missing_values_do_not_become_zero():
    for p in ({'bogus': {}}, {'sma': {'fast': 200, 'slow': 50}}, {'rsi': {'period': 2.5}},
              {'bollinger': {'multiplier': 'NaN'}}):
        with pytest.raises(ValueError):
            parameters(p)
    rows = series(n=300)
    rows[-1]['close'] = ''
    result = compute(rows)[-1]
    assert result['sma50'] is None and result['rsi'] is None and result['macd'] is None
