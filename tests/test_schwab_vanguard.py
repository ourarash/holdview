"""Schwab and Vanguard downloads: recognized by their layout and imported without a column mapping."""
import pytest

from holdview import schwab, vanguard
from holdview.imports import import_csv, inspect_csv
from holdview.portfolio import portfolio
from holdview.store import Store

# Synthetic files in each broker's layout.
SCHWAB = '''"Positions for All-Accounts as of 10:16 AM ET, 2026/12/18"

"Individual ...123"
"Symbol","Description","Qty (Quantity)","Price","Price Chng % (Price Change %)","Price Chng $ (Price Change $)","Mkt Val (Market Value)","Day Chng % (Day Change %)","Day Chng $ (Day Change $)","Cost Basis","Gain % (Gain/Loss %)","Gain $ (Gain/Loss $)","Ratings","Reinvest?","Reinvest Capital Gains?","% of Acct (% of Account)","Security Type",
"AAPL","APPLE INC","10","$195.00","1.2%","$2.30","$1,950.00","1.2%","$23.00","$1,500.00","30%","$450.00","B","N","N","60%","Equity",
"SCHD","SCHWAB US DIVIDEND EQUITY ETF","20","$28.00","0.1%","$0.03","$560.00","0.1%","$0.60","$500.00","12%","$60.00","--","Y","N","17%","ETFs & Closed End Funds",
"AAPL 01/15/2027 250.00 C","CALL APPLE INC","1","$3.10","--","--","$310.00","--","--","$200.00","--","--","--","N","N","9%","Option",
"Cash & Cash Investments","--","--","--","--","--","$450.00","--","--","--","--","--","--","--","--","14%","Cash and Money Market",
"Account Total","--","--","--","--","--","$3,270.00","--","--","$2,200.00","--","--","--","--","--","--","--",

"Roth Contributory IRA ...456"
"Symbol","Description","Qty (Quantity)","Price","Price Chng % (Price Change %)","Price Chng $ (Price Change $)","Mkt Val (Market Value)","Day Chng % (Day Change %)","Day Chng $ (Day Change $)","Cost Basis","Gain % (Gain/Loss %)","Gain $ (Gain/Loss $)","Ratings","Reinvest?","Reinvest Capital Gains?","% of Acct (% of Account)","Security Type",
"SWTSX","SCHWAB TOTAL STOCK MARKET INDEX","50","$16.00","0.2%","$0.03","$800.00","0.2%","$1.50","$700.00","14%","$100.00","--","Y","Y","100%","Mutual Fund",
"Account Total","--","--","--","--","--","$800.00","--","--","$700.00","--","--","--","--","--","--","--",
'''
SCHWAB_HISTORY = '''"Date","Action","Symbol","Description","Quantity","Price","Fees & Comm","Amount"
"12/15/2026","Buy","AAPL","APPLE INC","2","$190.00","","-$380.00"
"12/12/2026 as of 12/11/2026","Qualified Dividend","SCHD","SCHWAB US DIVIDEND EQUITY ETF","","","","$5.10"
"12/01/2026","Sell","AAPL","APPLE INC","3","$180.00","$0.02","$539.98"
"11/20/2026","MoneyLink Transfer","","Tfr BANK OF EXAMPLE","","","","$1,000.00"
"11/03/2026","Bank Interest","","BANK INT 100126-103126 SCHWAB BANK","","","","$0.12"
"Transactions Total","","","","","","","$1,165.20"
'''
VANGUARD = '''Account Number,Investment Name,Symbol,Shares,Share Price,Total Value,
12345678,VANGUARD TOTAL STOCK MARKET ETF,VTI,20.0000,295.00,5900.00,
12345678,VANGUARD FEDERAL MONEY MARKET INVESTOR,VMFXX,1000.42,1.00,1000.42,
87654321,VANGUARD TARGET RETIREMENT 2050 FUND,VFIFX,100.0000,55.00,5500.00,



Account Number,Trade Date,Settlement Date,Transaction Type,Transaction Description,Investment Name,Symbol,Shares,Share Price,Principal Amount,Commissions and Fees,Net Amount,Accrued Interest,Account Type,
12345678,2026-12-10,2026-12-11,Buy,Buy,VANGUARD TOTAL STOCK MARKET ETF,VTI,1.0000,290.00,-290.00,0.0000,-290.00,0.0,CASH,
12345678,2026-12-10,2026-12-11,Sweep out,Sweep out of settlement fund,VANGUARD FEDERAL MONEY MARKET INVESTOR,VMFXX,-290.0000,1.00,290.00,0.0000,290.00,0.0,CASH,
12345678,2026-09-30,2026-09-30,Dividend,Dividend Received,VANGUARD TOTAL STOCK MARKET ETF,VTI,0.0000,0.00,18.40,0.0000,18.40,0.0,CASH,
'''


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def test_schwab_positions_preview_accounts_cash_and_skips():
    info = inspect_csv(SCHWAB, filename='All-Accounts-Positions-2026-12-18-101623.csv')
    assert (info['format'], info['broker'], info['as_of']) == ('schwab', 'Schwab', '2026-12-18')
    accounts = {a['account']: a for a in info['accounts']}
    assert {(a['name'], a['masked'], a['account_type'], a['holdings']) for a in accounts.values()} == {
        ('Individual', '123', 'taxable', 3), ('Roth Contributory IRA', '456', 'IRA', 1)}
    by = {(p['account'], p['ticker']): p for p in info['positions']}
    assert by[('Individual ...123', 'CASH')]['asset_type'] == 'cash' and by[('Individual ...123', 'CASH')]['shares'] == '450.00'
    assert by[('Individual ...123', 'SCHD')]['asset_type'] == 'etf' and by[('Roth Contributory IRA ...456', 'SWTSX')]['asset_type'] == 'fund'
    assert any('AAPL 01/15/2027' in w for w in info['warnings'])


def test_schwab_import_then_history_for_one_account(store):
    assert import_csv(store, {'content': SCHWAB, 'filename': 'All-Accounts-Positions-2026-12-18-101623.csv'})['rows'] == 4
    p = portfolio(store)
    assert {(s['name'], s['kind']) for s in p['balance_scopes'] if s['group'] == 'account'} == {
        ('Individual', 'Individual brokerage'), ('Roth Contributory IRA', 'Roth IRA')}
    info = inspect_csv(SCHWAB_HISTORY, filename='Individual_XXX123_Transactions_20261218-101900.csv')
    assert (info['format'], info['account'], info['start'], info['end'], info['sales']) == ('schwab-activity', 'Individual ...123', '2026-11-03', '2026-12-18', 1)
    # Without a title line or a telling file name, the account must be chosen.
    with pytest.raises(ValueError, match='Schwab account'):
        import_csv(store, {'content': SCHWAB_HISTORY, 'filename': 'export.csv'})
    result = import_csv(store, {'content': SCHWAB_HISTORY, 'filename': 'export.csv', 'metadata': {'account': 'Individual ...123'}})
    assert result['rows'] == 5
    rows = {r['description']: r for r in store.rows('transactions.csv')}
    assert rows['Qualified Dividend']['action'] == 'dividend' and rows['Qualified Dividend']['date'] == '2026-12-12'
    assert rows['MoneyLink Transfer']['action'] == 'deposit' and rows['Sell']['shares'] == '3'
    accounts = {a['account']: a for a in store.rows('accounts.csv')}
    assert (accounts['Individual ...123']['transactions_from'], accounts['Individual ...123']['transactions_through']) == ('2026-11-03', '2026-12-15')
    assert accounts['Roth Contributory IRA ...456']['transactions_from'] == ''  # A history file covers only its own account.


def test_vanguard_holdings_and_activity_from_one_file(store):
    info = inspect_csv(VANGUARD, filename='OfxDownload.csv')
    assert (info['format'], info['broker'], info['as_of']) == ('vanguard', 'Vanguard', '')
    assert info['activity']['rows'] == 3 and info['activity']['start'] == '2026-09-30'
    types = {p['ticker']: p['asset_type'] for p in info['positions']}
    assert types == {'VTI': 'etf', 'VMFXX': 'money_market', 'VFIFX': 'fund'}
    assert any('no cost basis' in w for w in info['warnings'])
    meta = {'as_of': '2026-12-18', 'account_types': {'87654321': 'IRA'}}
    assert import_csv(store, {'content': VANGUARD, 'filename': 'OfxDownload.csv', 'metadata': meta})['rows'] == 3
    result = import_csv(store, {'content': VANGUARD, 'filename': 'OfxDownload.csv',
                                'metadata': {'part': 'activity', 'coverage_start': '2026-09-01', 'coverage_end': '2026-12-18'}})
    assert result['rows'] == 3
    tx = {r['description']: r for r in store.rows('transactions.csv')}
    assert tx['Sweep out']['cash_sweep'] == 'true' and tx['Buy']['action'] == 'buy' and tx['Dividend']['amount'] == '18.40'
    accounts = {a['account']: a for a in store.rows('accounts.csv')}
    assert accounts['87654321']['account_type'] == 'IRA'
    # Both accounts were in the download, so both are covered even though only one had activity.
    assert {(a['transactions_from'], a['transactions_through']) for a in accounts.values()} == {('2026-09-01', '2026-12-18')}
    assert schwab.detect_text(VANGUARD) is False and vanguard.detect_text(SCHWAB) is False


def _xlsx(rows):
    """A minimal one-sheet workbook with inline strings, the way the Equity Award Center writes text cells."""
    import io
    import zipfile
    from xml.sax.saxutils import escape
    cells = ''.join('<row r="%d">%s</row>' % (r + 1, ''.join(
        '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (chr(65 + c), r + 1, escape(v)) for c, v in enumerate(row)))
        for r, row in enumerate(rows))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as book:
        book.writestr('xl/worksheets/sheet1.xml', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>' % cells)
    return out.getvalue()


AWARDS = [
    ['Award Date', 'Symbol', 'Award ID', 'Share Type', 'Market Value', 'Date Holding Period Met', 'Deposit Date', 'Date Acquired', 'Acquisition Price', 'Shares', 'Available to Sell'],
    ['01-10-2023', 'ACME', 'A100', 'Restricted Stock', '0', 'N/A', '03-28-2023', '03-25-2023', '50.00', '10', '0'],
    ['01-10-2023', 'ACME', 'A100', 'Restricted Stock', '1500', 'N/A', '06-28-2024', '06-25-2024', '80.00', '10', '6'],
    ['02-01-2024', 'ACME', 'B200', 'Restricted Stock', '1000', 'N/A', '06-28-2024', '06-25-2024', '80.00', '4', '4'],
    [],
    ['This document does not replace the official statements.'],
]


def test_equity_award_details_become_one_holding_and_its_vest_lots(tmp_path):
    from holdview.imports import import_csv, inspect_csv
    from holdview.portfolio import lot_origin
    from holdview.schwab_awards import xlsx_to_csv
    from holdview.store import Store
    text = xlsx_to_csv(_xlsx(AWARDS))
    name = 'EquityAwardsCenter_EquityDetails_2026121810187.csv'
    info = inspect_csv(text, filename=name)
    assert info['broker'] == 'Schwab' and info['as_of'] == '2026-12-18'
    assert info['positions'] == [{'account': 'Equity Awards', 'ticker': 'ACME', 'description': 'ACME from stock awards', 'shares': '10',
                                  'market_value': '2500', 'cost_basis': '800.00', 'asset_type': 'stock'}]
    assert info['lots'] == {'count': 2, 'first': '2024-06-25', 'last': '2024-06-25', 'awards': 2}
    store = Store(tmp_path)
    assert import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'positions'}})['rows'] == 1
    assert import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'lots'}})['rows'] == 2
    lots = store.snapshot()['lots']
    assert sorted((l['award_id'], l['shares'], l['cost_basis']) for l in lots) == [('A100', '6', '480.00'), ('B200', '4', '320.00')]
    first = next(l for l in lots if l['award_id'] == 'A100')
    assert lot_origin(first, []) == {'origin': 'RSU vest', 'origin_detail': 'Award A100 granted Jan 10, 2023; 6 of 10 vested shares held'}


def test_equity_award_cash_is_entered_because_the_export_has_none(tmp_path):
    from holdview.imports import import_csv
    from holdview.schwab_awards import xlsx_to_csv
    from holdview.store import Store
    text, name = xlsx_to_csv(_xlsx(AWARDS)), 'EquityAwardsCenter_EquityDetails_2026121810187.csv'
    store = Store(tmp_path)
    import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'positions'}})
    again = import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'positions', 'cash': '725.50'}})
    assert not again['duplicate'] and again['rows'] == 2
    cash = next(p for p in store.snapshot()['positions'] if p['ticker'] == 'CASH')
    assert (cash['account'], cash['asset_type'], cash['market_value']) == ('Equity Awards', 'cash', '725.50')


LOT_DETAILS = '''"ACME Lot Details for  ...123 as of 01:47 PM ET, 12/18/2026","","","","","","","",""
"","","","","","","","",""
"Open Date","Quantity","Price","Cost/Share","Market Value","Cost Basis","Gain/Loss ($)","Gain/Loss (%)","Holding Period"
"10/28/2024","2","$15.00","$10.00","$30.00","$20.00","$10.00","50%","Long Term"
"03/02/2026","1","$15.00","$12.50","$15.00","$12.50","$2.50","20%","Short Term"
"Total","3","--","$10.83","$45.00","$32.50","$12.50","38.46%","--"
'''


def test_schwab_lot_details_find_their_account_by_its_last_digits():
    from holdview.schwab import detect_lots, parse_lots
    assert detect_lots(LOT_DETAILS)
    parsed = parse_lots(LOT_DETAILS, ['Individual ...999', 'Individual ...123'])
    assert (parsed['ticker'], parsed['account'], parsed['account_name'], parsed['as_of']) == ('ACME', 'Individual ...123', 'Individual', '2026-12-18')
    assert [(l['acquired'], l['shares'], l['cost_basis'], l['reported_term']) for l in parsed['lots']] == [
        ('2024-10-28', '2', '20.00', 'long'), ('2026-03-02', '1', '12.50', 'short')]
    import pytest
    with pytest.raises(ValueError, match='positions for account'):
        parse_lots(LOT_DETAILS, ['Individual ...999'])


AWARD_HISTORY = '''"Date","Action","Symbol","Description","Quantity","FeesAndCommissions","DisbursementElection","Amount","AwardDate","AwardId","VestDate","VestFairMarketValue","Type","Shares","SalePrice","SubscriptionDate","SubscriptionFairMarketValue","PurchaseDate","PurchasePrice","PurchaseFairMarketValue","DispositionType","GrantId","GrossProceeds","TotalCostBasis","RealizedGainLoss","HoldingPeriod"
"12/14/2026","Dividend","ACME","Credit","","","","$12.00","","","","","","","","","","","","","","","","","",""
"07/02/2024","Journal","ACME","Journal To Account ...123","","","","-$1,499.00","","","","","","","","","","","","","","","","","",""
"07/01/2024","Sale","ACME","Share Sale","15","$1.00","Journal","$1,499.00","","","","","","","","","","","","","","","","","",""
"","","","","","","","","","","05/25/2020","$50.00","RS","10","$100.00","","","","","","","A100","","$500.00","$500.00","LONG TERM"
"","","","","","","","","","","06/25/2021","$60.00","RS","5","$100.00","","","","","","","A100","","$300.00","$200.00","LONG TERM"
"06/27/2024","Deposit","ACME","RS","6","","","","","","","","","","","","","","","","","","","","",""
"","","","","","","","","01/10/2023","A100","06/25/2024","$80.00","","","","","","","","","","","","","",""
'''


def test_equity_award_history_reads_vests_sales_and_their_gains():
    from holdview.schwab_awards import detect_activity, parse_activity
    assert detect_activity(AWARD_HISTORY)
    parsed = parse_activity(AWARD_HISTORY, 'EquityAwardsCenter_Transactions_20261218185825.csv')
    assert (parsed['start'], parsed['end'], parsed['covers']) == ('2024-06-27', '2026-12-18', ['Equity Awards'])
    by = {r['action']: r for r in parsed['rows']}
    assert (by['buy']['shares'], by['buy']['price'], by['buy']['description']) == ('6', '80.00', 'RSU vest · award A100 granted 01/10/2023')
    assert (by['sell']['shares'], by['sell']['price'], by['sell']['realized_gain']) == ('15', '100.00', '700.00')
    assert by['dividend']['amount'] == '12.00' and by['journal']['amount'] == '-1499.00'


VANGUARD_PLAN = '''Plan Number,Plan Name,Fund Name,Shares,Price,Total Value,
11111,EXAMPLE CO 401(K) PLAN,Target Retire 2050 Tr,100.000,150.00000000,15000.00,


Account Number,Trade Date,Run Date,Transaction Activity,Transaction Description,Investment Name,Share Price,Transaction Shares,Dollar Amount,
''' + ''.join(line * 3 for line in [
    '11111,06/20/2026,06/20/2026,114001,Purchase,Target Retire 2050 Tr,150.000000,2.00000,300.00,\n',
    '11111,06/20/2026,06/20/2026,114001,Purchase,Target Retire 2050 Tr,150.000000,1.00000,150.00,\n',
    '11111,09/08/2026,09/08/2026,245026,Investment Expense,Target Retire 2050 Tr,160.000000,0.00500,0.8,\n'])


def test_vanguard_workplace_plan_reads_its_fund_and_folds_a_repeated_history():
    from holdview import vanguard
    positions, accounts, _ = vanguard.parse(VANGUARD_PLAN, as_of='2026-12-18')
    assert accounts[0]['name'] == 'EXAMPLE CO 401(K) PLAN' and accounts[0]['account_type'] == 'IRA'
    fund = positions[0]
    assert (fund['ticker'], fund['asset_type'], fund['active_ticker'], fund['market_value']) == ('TAR-RET-2050-TR', 'fund', 'false', '15000.00')
    activity = vanguard.parse_activity(VANGUARD_PLAN)
    # Every line came three times: one copy of each is kept, contribution and match stay apart.
    assert [(r['action'], r['amount']) for r in activity['rows']] == [('deposit', '300.00'), ('deposit', '150.00'), ('fee', '-0.8')]
    assert '3 times' in activity['note']
