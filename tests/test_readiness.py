from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal

import pytest

from holdview.cases import create_case, get_case, save_case
from holdview.findings import meaningful
from holdview.portfolio_audit import audit
from holdview.portfolio import portfolio
from holdview.readiness import account_readiness

TODAY = date(2026, 12, 20)


def inputs(**changes):
    account = dict(broker='Schwab', account='Synthetic account', account_type='taxable', as_of=TODAY.isoformat(), lots_as_of=TODAY.isoformat())
    position = dict(broker=account['broker'], account=account['account'], ticker='SYNTH', asset_type='stock', as_of=account['as_of'],
                    shares=Decimal(10), price=Decimal(20), value=Decimal(200), cost_basis=Decimal(100),
                    price_as_of=account['as_of'], lots_match=True, lots_fresh=True)
    position.update(changes)
    lot = dict(broker=account['broker'], account=account['account'], ticker='SYNTH', shares=Decimal(10), cost_basis=Decimal(100))
    return account, [dict(ticker='SYNTH', accounts=[position], lots=[lot])]


def test_readiness_names_missing_values_and_offers_scoped_quote_refresh():
    account, holdings = inputs(price=None, value=None)
    result = account_readiness(account, holdings, TODAY, False)
    check = next(c for c in result['checks'] if c['kind'] == 'values')
    assert result['priority'] == 'P0'
    assert check['status'] == 'missing'
    assert check['affected'] == [dict(ticker='SYNTH', description='', detail='Price is missing')]
    assert check['actions'] == [dict(type='prices', label='Refresh market prices', tickers=['SYNTH'])]


@pytest.mark.parametrize('changes', [dict(active_ticker='false'), dict(asset_type='cash')])
def test_missing_unquoted_or_cash_value_has_an_import_remedy(changes):
    account, holdings = inputs(price=None, value=None, **changes)
    check = account_readiness(account, holdings, TODAY, False)['checks'][1]
    assert [a['type'] for a in check['actions']] == ['import']
    assert check['actions'][0]['context']['account'] == account['account']


def test_lot_reconciliation_uses_only_this_accounts_shares_and_dates():
    account, holdings = inputs(lots_match=False, lots_fresh=False)
    account['lots_as_of'] = '2026-12-01'
    holdings[0]['lots'][0]['shares'] = Decimal(7)
    other = deepcopy(holdings[0])
    other['accounts'][0]['account'] = other['lots'][0]['account'] = 'Different account'
    other['lots'][0]['shares'] = Decimal(3)
    result = account_readiness(account, holdings+[other], TODAY, False)
    check = next(c for c in result['checks'] if c['kind'] == 'lots')
    assert result['priority'] == 'P1'
    assert check['affected'] == [dict(ticker='SYNTH', description='', detail='Lots total 7 shares; position has 10 shares; Lots as of 2026-12-01; positions as of 2026-12-20')]
    assert check['actions'][0]['context']['kind'] == 'lots'


def test_basis_only_is_p1_and_retirement_missing_lots_are_optional():
    account, holdings = inputs(cost_basis=None)
    holdings[0]['lots'][0]['cost_basis'] = None
    result = account_readiness(account, holdings, TODAY, False)
    assert result['priority'] == 'P1'
    assert result['checks'][2]['affected'][0]['detail'] == 'Position cost basis is missing; Cost basis missing on 1 lot(s)'
    account['account_type'] = 'IRA'
    holdings[0]['lots'] = []
    holdings[0]['accounts'][0].update(lots_match=None, lots_fresh=False)
    result = account_readiness(account, holdings, TODAY, False)
    assert result['state'] == 'clear'
    assert [c['status'] for c in result['checks'][2:]] == ['optional', 'optional']


def test_stale_position_confirmation_does_not_confirm_old_prices():
    account, holdings = inputs(price_as_of='2026-12-01')
    account['as_of'] = '2026-12-01'
    result = account_readiness(account, holdings, TODAY, True)
    assert result['checks'][0]['status'] == 'confirmed'
    assert result['priority'] == 'P1'
    holdings[0]['accounts'][0]['price_as_of'] = TODAY.isoformat()
    assert account_readiness(account, holdings, TODAY, True)['priority'] == 'P2'


def test_stale_details_do_not_resurface_every_day_or_change_existing_baselines():
    account, holdings = inputs()
    account['as_of'] = '2026-12-01'
    result = account_readiness(account, holdings, TODAY, False)
    baseline = result['measures']
    assert baseline['issues'] == ['stale']
    current = account_readiness(account, holdings, TODAY+timedelta(days=1), False)
    assert current['reason'] != result['reason']
    assert not meaningful(dict(kind='data', measures=current['measures']), baseline, {})


def test_readiness_evidence_uses_each_accounts_own_position_date(demo):
    p = portfolio(demo, raw=True)
    accounts = p['snapshot']['accounts']
    accounts[0]['as_of'] = '2026-12-01'
    accounts[1]['as_of'] = '2026-12-19'
    checks = [i for i in audit(demo, p)[0] if i['kind'] == 'data']
    for account in accounts:
        check = next(i for i in checks if i['accounts'] == [dict(broker=account['broker'], account=account['account'])])
        assert check['as_of'] == account['as_of']
        assert account['as_of'] in check['data_checks'][0]['current']


def test_case_priority_is_editable_persists_and_rejects_invalid_values_atomically(demo):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    saved = save_case(demo, dict(id=case['id'], hash=case['hash'], priority='P2'))
    assert saved['priority'] == 'P2' and saved['status'] == 'open'
    assert saved['body'] == case['body'] and saved['comments'] == case['comments']
    before = demo.path(saved['path']).read_bytes()
    history = demo.path('findings/history.csv').read_bytes()
    with pytest.raises(ValueError, match='Choose P0, P1 or P2'):
        save_case(demo, dict(id=saved['id'], hash=saved['hash'], priority='urgent', status='closed'))
    assert demo.path(saved['path']).read_bytes() == before
    assert demo.path('findings/history.csv').read_bytes() == history
    assert get_case(demo, saved['id'])['priority'] == 'P2'
