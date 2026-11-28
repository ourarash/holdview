from copy import deepcopy
from datetime import timedelta
from decimal import Decimal as D

from holdview.actions import action_for, tax_context
from holdview.portfolio import portfolio


def test_caps_beat_trend_and_due_triggers_and_use_exact_math(demo):
    p = portfolio(demo, raw=True)
    q = next(q for q in p['queue'] if q['ticker'] == 'NVDA')
    q['triggers'].append('Re-check due')
    result = action_for(demo, 'NVDA', p, {'score': D('1'), 'label': 'Strong'})
    assert result['label'] == 'Consider trim'
    assert result['layer'] == 'rules'
    assert any(c['text'] == 'Re-check due' for c in result['all_chips'])
    assert isinstance(result['chips'][0]['value'], D)
    assert result['tax']
    assert 'No trade' not in result['label']


def test_unknown_classifications_and_values_remain_unavailable(demo):
    p = portfolio(demo, raw=True)
    h = next(h for h in p['holdings'] if h['ticker'] == 'NVDA')
    h.update(asset_type='unclassified', weight_total=None)
    next(q for q in p['queue'] if q['ticker'] == 'NVDA')['triggers'] = []
    result = action_for(demo, 'NVDA', p)
    assert result['label'] == 'Hold'
    assert result['unavailable']
    assert not any('0%' in c['text'] for c in result['chips'])


def test_trend_never_creates_trim_or_add_and_due_dates_require_review(demo):
    p = portfolio(demo, raw=True)
    for h in p['holdings']:
        h['weight_total'] = D('1')
    for sector in p['sectors']:
        sector['weight_stocks'] = D('1')
    q = next(q for q in p['queue'] if q['ticker'] == 'NVDA')
    q['triggers'] = []
    assert action_for(demo, 'NVDA', p, {'score': D('-1'), 'label': 'Weak'})['label'] == 'Watch'
    assert action_for(demo, 'NVDA', p, {'score': D('1'), 'label': 'Strong'})['label'] == 'Hold'
    q['triggers'] = ['Journal/watchlist trigger hit']
    assert action_for(demo, 'NVDA', p, {'score': D('1'), 'label': 'Strong'})['label'] == 'Review now'


def test_tax_chips_do_not_assume_sale_quantity_or_short_term_tax_rate(demo):
    today = demo.today()
    h = {'ticker': 'SYNTH', 'accounts': [{'account_type': 'taxable', 'lots_match': True, 'lots_fresh': True}],
         'lots': [{'reconciled': True, 'term': 'short', 'shares': D('1.125'), 'gain': D('10.01'),
                   'days_to_long_term': 12, 'long_term_on': (today + timedelta(days=12)).isoformat()}]}
    tax = tax_context(demo, h)
    assert tax[0]['shares'] == D('1.125')
    assert any('selected lots' in c['text'] for c in tax)
    assert not any('$' in c['text'] for c in tax)
    missing = deepcopy(h)
    missing['accounts'][0]['lots_fresh'] = False
    assert any(c['kind'] == 'unavailable' for c in tax_context(demo, missing))
