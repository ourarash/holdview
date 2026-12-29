import json

import pytest

from holdview.fundamentals import cash_flow_history, load_fundamentals_record, refresh_fundamentals
from holdview.price_expectations import expectations, for_agents, required_growth, summarize, value_at


def row(start, end, value, form='10-K'):
    return {'start': start, 'end': end, 'val': value, 'form': form, 'filed': end, 'accn': f'a-{end}'}


def point(end, value):
    return {'end': end, 'val': value, 'form': '10-Q', 'filed': end, 'accn': f'a-{end}'}


def facts(*, debt=100.0, capex_tag='PaymentsToAcquirePropertyPlantAndEquipment', capex_now=90.0):
    def flow(values, before, now):
        rows = [row(f'{y}-01-01', f'{y}-12-31', v) for y, v in values.items()]
        return {'units': {'USD': rows + [row('2025-01-01', '2025-09-30', before, '10-Q'), row('2026-01-01', '2026-09-30', now, '10-Q')]}}
    gaap = {
        'Revenues': flow({2022: 800.0, 2023: 900.0, 2024: 1000.0, 2025: 1100.0}, 800.0, 900.0),
        'NetCashProvidedByUsedInOperatingActivities': flow({2022: 240.0, 2023: 270.0, 2024: 300.0, 2025: 330.0}, 240.0, 270.0),
        capex_tag: flow({2022: 80.0, 2023: 90.0, 2024: 100.0, 2025: 110.0}, 80.0, capex_now),
        'CashAndCashEquivalentsAtCarryingValue': {'units': {'USD': [point('2026-09-30', 50.0)]}},
        'MarketableSecuritiesCurrent': {'units': {'USD': [point('2026-09-30', 50.0)]}},
        'WeightedAverageNumberOfDilutedSharesOutstanding': {'units': {'shares': [row('2026-07-01', '2026-09-30', 100.0, '10-Q')]}},
    }
    gaap['Revenues']['units']['USD'].append(row('2026-07-01', '2026-09-30', 320.0, '10-Q'))
    if debt is not None:
        gaap['LongTermDebt'] = {'units': {'USD': [point('2026-09-30', debt)]}}
    return {'facts': {'us-gaap': gaap}}


def saved(store, payload):
    refresh_fundamentals(store, ['TEST'], force=True, sec_fetcher=lambda *a, **k: payload)
    return load_fundamentals_record(store, 'TEST')


def test_latest_twelve_months_adds_this_year_and_drops_last_years_months():
    flow = cash_flow_history(facts())
    assert [y['period_end'][:4] for y in flow['years']] == ['2022', '2023', '2024', '2025']
    assert flow['latest'] == {'period_end': '2026-09-30', 'revenue': 1200.0, 'operating_cash_flow': 360.0, 'capital_spending': 120.0, 'stock_pay': None}
    assert cash_flow_history(facts(capex_tag='PaymentsToAcquireProductiveAssets'))['latest']['capital_spending'] == 120.0
    missing = cash_flow_history(facts(capex_tag='SomethingElse'))
    assert missing['years'] == [] and missing['latest'] == {}


@pytest.mark.parametrize('growth', [-0.05, 0.0, 0.12, 0.3])
def test_solver_recovers_the_growth_that_made_the_value(growth):
    assert required_growth(value_at(growth, 1000, 0.2, 0.09), 1000, 0.2, 0.09) == pytest.approx(growth, abs=1e-6)


def test_solver_limits():
    # With no growth now or later, the value is simply yearly cash divided by the return.
    assert value_at(0, 1000, 0.1, 0.10, later_growth=0) == pytest.approx(1000)
    assert required_growth(1000, 1000, -0.1, 0.09) is None
    assert required_growth(1e12, 1000, 0.1, 0.09) == float('inf')


def test_card_figures_and_agent_copy(store):
    result = expectations(store, 'TEST', price=50, record=saved(store, facts()))
    # 5,000 of shares + 100 debt - 50 cash - 50 investments = 5,000 to justify.
    assert result['available'] and result['inputs']['market_value'] == 5000
    growth = result['rows'][0]['growth_needed_pct']
    assert value_at(growth['9%'] / 100, 1200, 0.2, 0.09) == pytest.approx(5000, rel=0.01)
    assert growth['8%'] < growth['9%'] < growth['10%']
    assert 'not a forecast' in for_agents(result)['how_to_use']


def test_heavy_spending_shows_no_answer_today_but_keeps_the_average(store):
    rows = expectations(store, 'TEST', price=50, record=saved(store, facts(capex_now=600.0)))['rows']
    assert rows[0]['growth_needed_pct']['9%'] is None and isinstance(rows[1]['growth_needed_pct']['9%'], float)


def test_says_why_when_it_cannot_calculate(store):
    assert 'no debt figure' in expectations(store, 'TEST', price=50, record=saved(store, facts(debt=None)))['reason']
    store.path('research/fundamentals/TEST.json').unlink()
    record = saved(store, facts())
    assert 'no saved share price' in expectations(store, 'TEST', record=record)['reason']
    small = {**record, 'metrics': {**record['metrics'], 'market_cap_m': {'value': 0.001}}}
    assert 'market value' in expectations(store, 'TEST', price=50, record=small)['reason']
    store.put_rows('sectors.csv', [{'ticker': 'TEST', 'sic': '6021'}], ['ticker', 'sic'])
    assert 'Banks' in expectations(store, 'TEST', price=50, record=record)['reason']
    assert for_agents(None) is None and expectations(store, 'NONE', price=50) is None


def test_records_saved_before_cash_flow_are_fetched_once_more(store):
    saved(store, facts())
    path = 'research/fundamentals/TEST.json'
    record = json.loads(store.path(path).read_text())
    record.pop('cash_flow')
    store.write(path, json.dumps(record))
    assert expectations(store, 'TEST', price=50)['needs_refresh'] is True
    calls = []

    def fetch(*args, **kwargs):
        calls.append(1)
        return facts()

    refresh_fundamentals(store, ['TEST'], sec_fetcher=fetch)
    refresh_fundamentals(store, ['TEST'], sec_fetcher=fetch)
    assert len(calls) == 1 and load_fundamentals_record(store, 'TEST')['cash_flow']['latest']


@pytest.mark.parametrize('today,average,best,past,expected', [
    (6.8, 6.4, 5.2, 68.6, 'less growth than'),
    (31.8, 32.6, 31.3, 34.9, 'keep growing very fast'),
    (11.0, 11.0, 10.0, 11.0, 'keep up its past growth'),
    (34.0, 11.8, 9.3, 11.8, 'returns to its recent average'),
    (None, 'over_50', 8.7, 12.2, 'returns to its best recent year'),
    (12.9, 13.6, 12.9, 5.0, 'more growth than'),
    (None, None, None, 5.0, 'more growth than'),
])
def test_conclusion_matches_the_numbers(today, average, best, past, expected):
    rows = [{'case': k, 'cash_per_100_sales': 4.2 if v else -5.0, 'growth_needed_pct': {'9%': v}}
            for k, v in (('today', today), ('average', average), ('best', best))]
    result = summarize(rows, past, 4)
    assert expected in result['title'] and result['watch']
    assert 'None' not in str(result) and 'over_50' not in str(result)
    assert summarize(rows, None, 4) is None
