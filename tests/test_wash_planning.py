from datetime import date, timedelta

import pytest

from holdview.actions import tax_context
from holdview.imports import SCHEMAS
from holdview.portfolio import portfolio, pretrade, save_planned, wash_clear_date
from holdview.portfolio_audit import tax_facts

SALE = {'ticker': 'NVDA', 'action': 'sell', 'shares': '5', 'price': '1', 'broker': 'Schwab', 'account': 'Personal taxable'}


def lot_of(store):
    return next(l for l in store.snapshot()['lots'] if l['ticker'] == 'NVDA' and l['account'] == 'Personal taxable')


def recent_lot(store, days=5):
    """Make one NVDA lot a recent vest, with the purchase that brought it."""
    meta = store.rows('snapshots/index.csv')[-1]['id']
    lots = store.rows(f'snapshots/{meta}-lots.csv')
    lot = next(l for l in lots if l['ticker'] == 'NVDA' and l['account'] == 'Personal taxable')
    lot['acquired'] = (store.today() - timedelta(days=days)).isoformat()
    store.put_rows(f'snapshots/{meta}-lots.csv', lots, list(lots[0]))
    buy = {'broker': 'Schwab', 'account': 'Personal taxable', 'date': lot['acquired'], 'ticker': 'NVDA', 'action': 'buy',
           'shares': lot['shares'], 'price': '', 'amount': '0', 'realized_gain': '', 'transaction_id': 'vest'}
    add(store, buy)
    return lot, buy


def add(store, row):
    store.put_rows('transactions.csv', store.rows('transactions.csv') + [row], SCHEMAS['transactions'] + ['_id'])


def sell(store, lot):
    return pretrade(store, {**SALE, 'lots': [{'lot_id': lot['lot_id'], 'shares': '5'}]})


def test_a_vest_is_not_its_own_replacement_but_another_buy_is(demo):
    lot, buy = recent_lot(demo)
    result = sell(demo, lot)
    assert result['realized_gain'] < 0 and result['wash_conflicts'] == [] and result['wash_note'] is None
    other = (demo.today() - timedelta(days=2)).isoformat()
    add(demo, {**buy, 'account': 'Rollover IRA', 'broker': 'Merrill', 'date': other, 'shares': '3', 'transaction_id': 'ira'})
    result = sell(demo, lot)
    assert [m['date'] for m in result['wash_conflicts'][0]['matches']] == [other]
    assert f'on or after {demo.today() + timedelta(days=29)}' in result['wash_note']


def test_planned_vest_warns_only_inside_the_window_and_can_be_removed(demo):
    lot = lot_of(demo)
    today = demo.today()
    save_planned(demo, {'ticker': 'nvda', 'date': (today + timedelta(days=45)).isoformat(), 'kind': 'RSU vest'})
    assert sell(demo, lot)['wash_note'] is None
    soon = {'ticker': 'NVDA', 'date': (today + timedelta(days=10)).isoformat(), 'kind': 'RSU vest'}
    save_planned(demo, soon)
    assert len(save_planned(demo, soon)['planned']) == 2
    result = sell(demo, lot)
    assert result['wash_conflicts'][0]['status'].startswith('Upcoming vest')
    # Ten days out clears on day 41, which the day-45 vest pushes to day 76.
    assert f'on or after {today + timedelta(days=76)}' in result['wash_note']
    holding = next(h for h in portfolio(demo, raw=True)['holdings'] if h['ticker'] == 'NVDA')
    for l in holding['lots']:
        l['gain'] = -1
    assert any(c['kind'] == 'wash' and soon['date'] in c['text'] for c in tax_context(demo, holding))
    tax_facts(demo)
    assert f"NVDA RSU vest on {soon['date']}" in demo.path('portfolio/tax-facts.md').read_text()
    save_planned(demo, {**soon, 'operation': 'remove'})
    assert sell(demo, lot)['wash_note'] is None
    with pytest.raises(ValueError, match='today onward'):
        save_planned(demo, {**soon, 'date': (today - timedelta(days=1)).isoformat()})
    with pytest.raises(ValueError, match='Choose RSU'):
        save_planned(demo, {**soon, 'kind': 'gift'})


def test_clear_date_is_the_31st_day_after():
    assert wash_clear_date([date(2026, 12, 1)], []) == date(2027, 1, 1)


def test_ira_sales_stay_out_of_taxable_totals(demo):
    base = {'date': demo.today().isoformat(), 'ticker': 'NVDA', 'action': 'sell', 'shares': '1', 'price': '1', 'amount': '1'}
    add(demo, {**base, 'broker': 'Merrill', 'account': 'Rollover IRA', 'realized_gain': '-777.77', 'transaction_id': 'a'})
    add(demo, {**base, 'broker': 'Schwab', 'account': 'Personal taxable', 'realized_gain': '-12.34', 'transaction_id': 'b'})
    tax_facts(demo)
    text = demo.path('portfolio/tax-facts.md').read_text()
    assert '-12.34' in text and '-777.77' not in text
