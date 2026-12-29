"""Fidelity positions download: recognized by its columns and imported without a mapping."""
from datetime import date
from decimal import Decimal

import pytest

from holdview import fidelity
from holdview.imports import import_csv, inspect_csv
from holdview.portfolio import portfolio
from holdview.store import Store

# Synthetic file in Fidelity's layout: table, blank line, disclaimer text with the download date.
SAMPLE = '''\ufeffAccount Number,Account Name,Symbol,Description,Quantity,Last Price,Last Price Change,Current Value,Today's Gain/Loss Dollar,Today's Gain/Loss Percent,Total Gain/Loss Dollar,Total Gain/Loss Percent,Percent Of Account,Cost Basis Total,Average Cost Basis,Type
Z11111111,Individual,SPAXX**,HELD IN MONEY MARKET,,,,$1250.40,,,,,5.00%,,,Cash,
Z11111111,Individual,NVDA,NVIDIA CORPORATION COM,10,$148.00,+$1.20,"$1,480.00",+$12.00,+0.82%,+$480.00,+48.00%,60.00%,"$1,000.00",$100.00,Cash,
Z11111111,Individual,NVDA,NVIDIA CORPORATION COM,5,$148.00,+$1.20,$740.00,+$6.00,+0.82%,+$240.00,+48.00%,30.00%,$500.00,$100.00,Margin,
Z11111111,Individual,Pending Activity,,,,,$25.00,,,,,,,,,
Z11111111,Individual,-NVDA270115C200,NVDA JAN 15 2027 $200 CALL,-1,$3.10,,-$310.00,,,,,,,,Margin,
Z11111111,Individual,91282CJL6,UNITED STATES TREAS BILLS ZERO CPN,"5,000",$98.50,,"$4,925.00",,,,,,"$4,900.00",,Cash,
222222222,ROTH IRA,VTI,VANGUARD INDEX FDS TOTAL STK MKT ETF,20,$295.00,-$0.50,"$5,900.00",-$10.00,-0.17%,+$900.00,+18.00%,100.00%,"$5,000.00",$250.00,Cash,

"The data and information in this spreadsheet is provided to you solely for your use and is not for distribution."
"Brokerage services are provided by Fidelity Brokerage Services LLC (FBS), 900 Salem Street, Smithfield, RI 02917."
"Date downloaded Dec-18-2026 10:15 a.m ET"
'''


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / 'workspace')


def test_detects_and_previews_accounts_with_plain_types():
    result = inspect_csv(SAMPLE, filename='Portfolio_Positions_Dec-18-2026.csv')
    assert result['format'] == 'fidelity' and result['as_of'] == '2026-12-18'
    accounts = {a['account']: a for a in result['accounts']}
    assert accounts['Z11111111']['account_type'] == 'taxable' and accounts['Z11111111']['name'] == 'Individual'
    assert accounts['222222222']['account_type'] == 'IRA'
    assert any('NVDA270115C200' in w for w in result['warnings'])


def test_parse_merges_cash_and_margin_and_handles_money_market_and_bonds():
    rows, _, _ = fidelity.parse(SAMPLE, asset_types={'VTI': 'etf'})
    by = {(r['account'], r['ticker']): r for r in rows}
    assert set(by) == {('Z11111111', 'SPAXX'), ('Z11111111', 'NVDA'), ('Z11111111', '91282CJL6'), ('222222222', 'VTI')}
    nvda = by['Z11111111', 'NVDA']
    assert (nvda['shares'], nvda['cost_basis'], nvda['market_value']) == ('15', '1500.00', '2220.00')
    cash = by['Z11111111', 'SPAXX']
    assert (cash['asset_type'], cash['shares'], cash['price']) == ('money_market', '1250.40', '1')
    bill = by['Z11111111', '91282CJL6']
    assert bill['active_ticker'] == 'false' and Decimal(bill['shares']) * Decimal(bill['price']) == Decimal('4925.00')
    assert by['222222222', 'VTI']['asset_type'] == 'etf' and nvda['asset_type'] == 'unclassified'
    assert all(r['as_of'] == '2026-12-18' and r['broker'] == 'Fidelity' for r in rows)


def test_import_creates_fidelity_accounts_and_values_the_portfolio(store):
    result = import_csv(store, {'content': SAMPLE, 'filename': 'Portfolio_Positions_Dec-18-2026.csv',
                                'metadata': {'account_types': {'222222222': 'IRA'}}})
    assert result['rows'] == 4 and not result['duplicate']
    accounts = {a['account']: a for a in store.rows('accounts.csv')}
    assert accounts['Z11111111']['broker'] == 'Fidelity' and accounts['222222222']['account_type'] == 'IRA'
    again = import_csv(store, {'content': SAMPLE, 'filename': 'Portfolio_Positions_Dec-18-2026.csv'})
    assert again['duplicate']
    p = portfolio(store)
    values = {h['ticker']: h['value'] for h in p['holdings']}
    assert Decimal(str(values['91282CJL6'])) == Decimal('4925.00')
    assert Decimal(str(values['SPAXX'])) == Decimal('1250.40')


def test_account_type_override_and_missing_date():
    no_date = SAMPLE.split('\n\n')[0] + '\n'
    with pytest.raises(ValueError, match='downloaded'):
        fidelity.parse(no_date)
    rows, accounts, _ = fidelity.parse(no_date, as_of='2026-12-17', account_types={'Z11111111': 'IRA'})
    assert {a['account']: a['account_type'] for a in accounts}['Z11111111'] == 'IRA'
    assert {r['as_of'] for r in rows} == {'2026-12-17'}


def test_older_combined_account_column_and_lowercase_headers():
    old = SAMPLE.replace('Account Number,Account Name,', 'Account Name/Number,').replace('Z11111111,Individual,', 'Individual Z11111111,').replace('222222222,ROTH IRA,', 'ROTH IRA 222222222,')
    rows, accounts, _ = fidelity.parse(old)
    assert {a['account']: a['name'] for a in accounts} == {'Z11111111': 'Individual', '222222222': 'ROTH IRA'}
    assert len(rows) == 4


def test_current_lowercase_header_style():
    lower = SAMPLE.replace('Account Number,Account Name,Symbol,Description,Quantity,Last Price,Last Price Change,Current Value',
                           'Account number,Account name,Symbol,Description,Quantity,Last price,Last price change,Current value').replace('Cost Basis Total', 'Cost basis total')
    rows, accounts, _ = fidelity.parse(lower)
    assert len(rows) == 4 and {r['cost_basis'] for r in rows if r['ticker'] == 'NVDA'} == {'1500.00'}
    assert fidelity.account_type('USC 401(A)') == 'IRA' and fidelity.account_type('Individual - TOD', 'Z00000001') == 'taxable'
    assert fidelity.account_type('EXAMPLE CORPORATION', '12345') == 'IRA' and fidelity.account_type('Health Savings Account', '200000001') == 'IRA'


LOTS = '''\ufeffNVDA (NVIDIA CORPORATION COM)\r
Z11111111 (Individual)\r
\r
"Acquired","Term","$ Total gain/loss","% Total gain/loss","Current value","Quantity","Average cost basis","Cost basis total","Sale avail. date","Transfer avail. date","Share source","Grant date"\r
"01/05/2024","Long","+$480.00","+48.00%","$1,480.00","10","$100.00","$1,000.00","--","--","Purchase","--"\r
"11/05/2026","Short","+$240.00","+48.00%","$740.00","5","$100.00","$500.00","11/09/2026","11/09/2026","Restricted stock","11/05/2025"\r
"The data and information in this spreadsheet is provided to you solely for your use and is not for distribution."\r
\r
"Date downloaded Dec-18-2026 10:32 a.m ET"\r
'''


def test_tax_lots_file_parses_with_terms_and_stable_ids():
    parsed = fidelity.parse_lots(LOTS, 'NVDA_Tax_Lots_Acct_1111_Dec-18-2026.csv')
    assert (parsed['ticker'], parsed['account'], parsed['account_name'], parsed['as_of']) == ('NVDA', 'Z11111111', 'Individual', '2026-12-18')
    assert [(l['acquired'], l['shares'], l['cost_basis'], l['reported_term']) for l in parsed['lots']] == [
        ('2024-01-05', '10', '1000.00', 'long'), ('2026-11-05', '5', '500.00', 'short')]
    assert parsed['lots'][0]['lot_id'] == fidelity.parse_lots(LOTS)['lots'][0]['lot_id']
    assert inspect_csv(LOTS)['format'] == 'fidelity-lots'


def test_lots_import_after_positions_feeds_the_holding_and_keeps_other_holdings_lots(store):
    with pytest.raises(ValueError, match='positions'):
        import_csv(store, {'content': LOTS})
    import_csv(store, {'content': SAMPLE, 'filename': 'Portfolio_Positions_Dec-18-2026.csv'})
    assert import_csv(store, {'content': LOTS})['rows'] == 2
    other = LOTS.replace('NVDA (NVIDIA CORPORATION COM)', 'SPAXX** (HELD IN MONEY MARKET)')
    import_csv(store, {'content': other})
    lots = store.snapshot()['lots']
    assert sorted({l['ticker'] for l in lots}) == ['NVDA', 'SPAXX']
    nvda = next(h for h in portfolio(store)['holdings'] if h['ticker'] == 'NVDA')
    assert len(nvda['lots']) == 2


ACTIVITY_HEAD = '\ufeff\r\n\r\nRun Date,Account,Account Number,Action,Symbol,Description,Type,Price ($),Quantity,Commission ($),Fees ($),Accrued Interest ($),Amount ($),Settlement Date\r\n'
ACTIVITY_FOOT = '\r\n\r\n"The data and information in this spreadsheet is provided to you solely for your use."\r\n\r\n"Date downloaded 12/18/2026 07:41 am"\r\n'
Q3 = ACTIVITY_HEAD + '''09/30/2026,ROTH IRA,222222222,DIVIDEND RECEIVED VANGUARD TOTAL STOCK (VTI) (Cash),VTI,VANGUARD TOTAL STK,Cash,"",0,"","","",12.5,""\r
07/06/2026,ROTH IRA,222222222,YOU BOUGHT VANGUARD TOTAL STOCK (VTI) (Cash),VTI,VANGUARD TOTAL STK,Cash,290,1,"","","",-290,07/07/2026\r
07/06/2026,ROTH IRA,222222222,YOU BOUGHT VANGUARD TOTAL STOCK (VTI) (Cash),VTI,VANGUARD TOTAL STK,Cash,290,1,"","","",-290,07/07/2026\r''' + ACTIVITY_FOOT
Q4 = ACTIVITY_HEAD + '''11/09/2026,Individual,Z11111111,JOURNALED RSU FEDERAL (Cash),"",No Description,Cash,"",0,"","","",-300,""\r
11/06/2026,Individual,Z11111111,YOU SOLD AVERAGE PRICE TRADE DETAILS ON REQUEST (NVDA) (Cash),NVDA,NVIDIA CORPORATION COM,Cash,140,-5,"",0.02,"",699.98,11/09/2026\r
11/05/2026,Individual,Z11111111,YOU BOUGHT RSU#### NVIDIA CORPORATION COM (NVDA) (Cash),NVDA,NVIDIA CORPORATION COM,Cash,"",15,"","","",0.00,11/06/2026\r
10/15/2026,ROTH IRA,222222222,Contributions,"","","","",1.5,"","","",100,""\r''' + ACTIVITY_FOOT
CLOSED = '''\ufeffAccount number,Account name,Symbol,Description,Cost basis,Proceeds,Short-term gain/loss,Long-term gain/loss,Total term gain/loss\r
Z11111111,Individual,NVDA,NVIDIA CORPORATION COM,$750.00,$699.98,-$50.02,--,-$50.02,\r
\r
"Date downloaded Dec-18-2026 10:34 a.m ET"\r
'''


def test_activity_maps_actions_ids_and_quarter_coverage():
    parsed = fidelity.parse_activity(Q4, 'Accounts_History.csv')
    assert (parsed['start'], parsed['end'], parsed['downloaded']) == ('2026-10-01', '2026-12-18', '2026-12-18')
    by_action = {r['action']: r for r in parsed['rows']}
    assert set(by_action) == {'journal', 'sell', 'buy', 'deposit'}
    sale = by_action['sell']
    assert (sale['shares'], sale['source_quantity'], sale['amount'], sale['realized_gain']) == ('5', '-5', '699.98', '')
    assert by_action['buy']['shares'] == '15' and by_action['deposit']['ticker'] == ''
    q3 = fidelity.parse_activity(Q3)
    assert (q3['start'], q3['end']) == ('2026-07-01', '2026-09-30')
    buys = [r for r in q3['rows'] if r['action'] == 'buy']
    assert len({r['transaction_id'] for r in buys}) == 2 and buys[0]['identical_group'] and buys[0]['identical_group'] == buys[1]['identical_group']
    assert fidelity.parse_activity(Q3)['rows'][0]['transaction_id'] == q3['rows'][0]['transaction_id']
    assert inspect_csv(Q4)['format'] == 'fidelity-activity' and inspect_csv(CLOSED)['format'] == 'fidelity-closed'
    assert not fidelity.detect_text(CLOSED)


def test_activity_import_covers_every_fidelity_account_and_closed_positions_fill_the_sale(store, monkeypatch):
    import_csv(store, {'content': SAMPLE, 'filename': 'Portfolio_Positions_Dec-18-2026.csv'})
    assert import_csv(store, {'content': Q3})['rows'] == 3
    assert import_csv(store, {'content': Q4})['rows'] == 4
    accounts = {a['account']: a for a in store.rows('accounts.csv')}
    # Z11111111 had no Q3 rows, yet the all-accounts download covered it, so its history has no gap.
    assert {(a['transactions_from'], a['transactions_through']) for a in accounts.values()} == {('2026-07-01', '2026-12-18')}
    result = import_csv(store, {'content': CLOSED})
    assert result['rows'] == 1 and not result['unresolved']
    sale = next(t for t in store.rows('transactions.csv') if t['action'] == 'sell')
    assert sale['realized_gain'] == '-50.02' and 'short-term' in sale['description2']
    from holdview.portfolio import wash_checks
    flagged = wash_checks(store, date(2026, 12, 18))['checks']
    assert [(c['ticker'], c['status']) for c in flagged] == [('NVDA', 'Potential wash sale')]

    # A sell-to-cover: 5 of the 15 vested shares sold, 10 still held at the same $150 basis.
    snap = store.snapshot()
    lot = {'broker': 'Fidelity', 'account': 'Z11111111', 'ticker': 'NVDA', 'acquired': '2026-11-05', 'shares': '10', 'cost_basis': '1500'}
    monkeypatch.setattr(store, 'snapshot', lambda *a, **k: {**snap, 'lots': [lot]})
    check = wash_checks(store, date(2026, 12, 18))['checks'][0]
    assert check['status'] != 'Potential wash sale' and not check['matches']
    assert [t['date'] for t in check['same_lot']] == ['2026-11-05']
    assert wash_checks(store, date(2026, 11, 20))['checks'][0]['status'] == 'Window open'
    # A different basis means other shares were sold, so the vest is a replacement.
    lot['cost_basis'] = '1400'
    assert wash_checks(store, date(2026, 12, 18))['checks'][0]['status'] == 'Potential wash sale'
    # Another purchase in the window still flags a sale from the vest.
    lot['cost_basis'] = '1500'
    rows = store.rows('transactions.csv')
    vest = next(t for t in rows if t['action'] == 'buy' and t['ticker'] == 'NVDA')
    store.put_rows('transactions.csv', rows + [{**vest, 'date': '2026-11-20', 'shares': '2', 'transaction_id': 'later'}])
    check = wash_checks(store, date(2026, 12, 18))['checks'][0]
    assert check['status'] == 'Potential wash sale' and [t['date'] for t in check['matches']] == ['2026-11-20']


def test_accounts_show_by_name_with_what_they_are(store):
    from holdview.balances import account_kind
    import_csv(store, {'content': SAMPLE, 'filename': 'Portfolio_Positions_Dec-18-2026.csv'})
    scopes = {s['key']: s for s in portfolio(store)['balance_scopes']}
    accounts = [s for s in scopes.values() if s['group'] == 'account']
    assert {(s['name'], s['kind'], s['masked']) for s in accounts} == {
        ('Individual', 'Individual brokerage', '••1111'), ('ROTH IRA', 'Roth IRA', '••2222')}
    assert scopes['IRA']['label'] == 'Retirement accounts' and not any(s['group'] == 'broker' for s in scopes.values())
    # The name is saved on the account too, and older workspaces fall back to the holdings' account name.
    assert {a['registration'] for a in store.rows('accounts.csv')} == {'Individual', 'ROTH IRA'}
    kind = lambda name, number='Z1', t='IRA', broker='Fidelity': account_kind({'broker': broker, 'account': number, 'account_type': t}, name)
    assert [kind('USC 403B TDA PLAN'), kind('USC 401(A)'), kind('Health Savings Account'), kind('ORACLE CORPORATION', '35004'),
            kind('CMA-Edge', t='taxable', broker='Merrill'), kind('Something', t='taxable')] == [
        '403(b) plan', '401(a) plan', 'Health savings account', 'Workplace plan', 'Cash management account', 'Taxable brokerage']


def test_rsu_and_espp_lots_say_where_they_came_from():
    from holdview.portfolio import lot_origin
    t = lambda **k: {'broker': 'Fidelity', 'account': 'Z1', 'ticker': 'ORCL', 'shares': '', 'price': '', 'amount': '', **k}
    activity = [t(date='2026-11-05', action='buy', shares='1110', description='YOU BOUGHT RSU#### ORACLE CORP (ORCL) (Cash)'),
                t(date='2026-11-06', action='sell', shares='412', amount='47855.16', description='YOU SOLD'),
                t(date='2026-11-09', action='journal', ticker='', amount='-30000', description='JOURNALED RSU FEDERAL (Cash)'),
                t(date='2026-10-02', action='buy', shares='90', price='130.9', description='YOU BOUGHT ESPP### AS OF 09-30-26 ORACLE CORP (ORCL) (Cash)')]
    lot = lambda acquired: {'broker': 'Fidelity', 'account': 'Z1', 'ticker': 'ORCL', 'acquired': acquired}
    assert lot_origin(lot('2026-11-05'), activity) == {'origin': 'RSU vest', 'origin_detail':
        '1,110 shares vested; 412 sold Nov 6 for $47,855.16 to cover $30,000.00 of tax withholding'}
    assert lot_origin(lot('2026-09-30'), activity)['origin_detail'] == 'Bought at $130.90 a share through the stock purchase plan'
    assert lot_origin(lot('2026-01-02'), activity) == {}
