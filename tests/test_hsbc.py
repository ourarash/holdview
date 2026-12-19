"""HSBC Securities (Pershing NetXInvestor) exports, as Holdview sees them after .xlsx → CSV. Synthetic data only."""
from holdview import hsbc
from holdview.imports import import_csv
from holdview.store import Store

HOLDINGS = ''',Holdings
,Account Number: ABC123456
,Holdings as of : 12/18/2026

,Security ID,CUSIP,Account Number,Account Nickname/Title,Description,Asset Classification,Quantity,Custodian,Price,Price as of Date,Timezone,Change Price Amount,Change Price %,Market Value,Market Value Change,Gain/Loss $,Gain/Loss %,Activity Date
,AAPL,037833100,ABC123456,,APPLE INC COM,Equity,18,Pershing LLC,300,46374.6,ET,1,0.01,5400,10,3000,1.25,45420
,VOO,922908363,ABC123456,,VANGUARD INDEX FDS S&P 500 ETF SHS NEW,Equity,10,Pershing LLC,600,46374.6,ET,1,0.01,6000,10,500,0.09,45420
,VTTSX,92202E839,ABC123456,,VANGUARD TARGET RETIREMENT 2060 FUND,Other,20,Pershing LLC,60,46374.6,ET,0,0,1200,0,0,0,45420
,RUSD,PER981179,ABC123456,,HSBC US GOVT MONEY MARKET CL A,Unclassified,1000,Pershing LLC,1,46374.6,ET,0,0,1000,0,0,0,45420
,USD999997,USD999997,ABC123456,,U.S.DOLLARS CURRENCY,Other,50,Pershing LLC,1,46374.6,ET,0,0,50,0,0,0,45420
'''
LOTS = ''',Unrealized Gain Loss
,Account Number: ABC123456

,Security,Account Number,Account Nickname,Quantity,Unit Cost,Last Price,Total Cost,Market Value,Unrealized Gain/Loss ($),Unrealized Gain/Loss (%),Term,Covered/Noncovered,Opening Trade Date,Settlement Date,Opening Transaction,Original Quantity,Original Total Cost,Original Price,Original Adjusted Cost,Original Principal,Estimated Annual Income,Estimated Current Yield,Disposition Method,Pool Factor,Amortization to Date,Lot #,Symbol Description
,AAPL,ABC123456,N/A,18,133.33,300,2400,5400,3000,1.25,LONG,Noncovered,N/A,N/A,N/A,18,2400,0,2400,0,0,0,First In First Out,1,N/A,N/A,APPLE INC COM
,AAPL,ABC123456,N/A,10,120,300,1200,3000,1800,1.5,LONG,Noncovered,44328,45420,ALLOC,10,1200,0,1200,0,0,0,First In First Out,1,N/A,L1,APPLE INC COM
,AAPL,ABC123456,N/A,8,150,300,1200,2400,1200,1,LONG,Noncovered,44498,45420,ALLOC,8,1200,0,1200,0,0,0,First In First Out,1,N/A,L2,APPLE INC COM
,VOO,ABC123456,N/A,10,550,600,5500,6000,500,0.09,LONG,Covered,45719,45720,BUY,10,5500,550,5500,5500,0,0,First In First Out,1,N/A,L3,VOO
,VOO,ABC123456,N/A,10,550,600,5500,6000,500,0.09,LONG,Covered,45719,45720,BUY,10,5500,550,5500,5500,0,0,First In First Out,1,N/A,L3,VOO
,VTTSX,ABC123456,N/A,20,10,60,200,1200,1000,5,LONG,Noncovered,N/A,N/A,N/A,20,200,0,200,0,0,0,First In First Out,1,N/A,N/A,VTTSX
,VTTSX,ABC123456,N/A,18,0,60,0,1080,0,0,LONG,Noncovered,N/A,45420,TOA,18,0,0,0,0,0,0,First In First Out,1,N/A,N/A,VTTSX
,VTTSX,ABC123456,N/A,2,100,60,200,120,-80,-0.4,LONG,Noncovered,45657,45657,DVR,2,200,0,200,0,0,0,First In First Out,1,N/A,N/A,VTTSX
'''
HISTORY = ''',History
,Account: ABC123456

,Date,Type,Account Nickname,Security ID,Activity Description,Net Amount,Details,Trade Date,Quantity,Price,Principal,Commission / Fees,Settlement Date,Principal In Local Currency,Commission / Fees In Local Currency,Net Amount In Local Currency,Price In Local Currency,Cusip,Payee,Paid For,Request Reason
,46374,Cash,N/A,AAPL,Cash Dividend Received,4.68,18 Shrs Apple Inc Com,,0,0,0,0,46374,0,0,4.68,0,037833100,,,
,46042,Cash,N/A,VOO,Buy 10.00000 Share(s) Of Voo At 550.0000,-5500,Unsolicited Order,46042,10,550,-5500,0,46043,0,0,-5500,550,922908363,,,
,45826,Cash,N/A,TSLA,Sell -90.00000 Share(s) Of Tsla At 324.0000,29149.01,Unsolicited Order,45826,-90,324,29160,10.99,45828,0,0,29149.01,324,88160R101,,,
,46332,Cash,N/A,AAPL,Stock Split Received,0,Split,,30,0,0,0,46332,0,0,0,0,037833100,,,
'''
REALIZED = ''',Realized Gain Loss
,Account Number: ABC123456

,Security,Symbol Description,Account Number,Gain / Loss,Change (%),Opening Date,Cost Basis,Closing Date,Proceeds,Quantity,Term,Covered/Noncovered,Wash Sale Disallowance
,TSLA,TESLA INC COM,ABC123456,9731.37,0.5,Multiple,19417.64,Multiple,29149.01,90,MULTIPLE,Noncovered,0
,TSLA,TESLA INC COM,ABC123456,5000,0.4,05/03/2021,10000,06/18/2025,15000,45,LONG,Noncovered,0
,TSLA,TESLA INC COM,ABC123456,4731.37,0.5,05/07/2021,9417.64,06/18/2025,14149.01,45,LONG,Noncovered,0
'''


def test_hsbc_holdings_cash_and_unknown_basis():
    positions, accounts, warnings = hsbc.parse(HOLDINGS)
    by = {p['ticker']: p for p in positions}
    assert accounts[0]['name'] == 'Brokerage Account' and positions[0]['as_of'] == '2026-12-18'
    assert (by['AAPL']['cost_basis'], by['VOO']['asset_type'], by['RUSD']['asset_type'], by['CASH']['asset_type']) == ('2400', 'etf', 'money_market', 'cash')
    assert by['VTTSX']['cost_basis'] == '' and any('VTTSX' in w for w in warnings)


def test_hsbc_lots_skip_totals_and_undated_transfers():
    parsed = hsbc.parse_lots(LOTS, 'UnrealizedGainLoss_12_18_2026.xlsx')
    lots = [(l['ticker'], l['acquired'], l['shares']) for l in parsed['lots']]
    # The total line opens each holding, even when it repeats a single lot; the 18 undated VTTSX shares aren't a lot.
    assert lots == [('AAPL', '2021-05-12', '10'), ('AAPL', '2021-10-29', '8'), ('VOO', '2025-03-03', '10'), ('VTTSX', '2024-12-31', '2')]
    assert parsed['as_of'] == '2026-12-18' and 'VTTSX 18' in parsed['warnings'][0]


def test_hsbc_history_and_realized_gains_import(tmp_path):
    store = Store(tmp_path)
    holdings = HOLDINGS.replace(',VTTSX,', ',TSLA,', 1)
    import_csv(store, {'content': holdings, 'filename': 'Holdings.csv'})
    result = import_csv(store, {'content': HISTORY, 'filename': 'History.csv',
                                'metadata': {'part': 'activity', 'coverage_start': '2024-12-19', 'coverage_end': '2026-12-18'}})
    assert result['rows'] == 4
    actions = {r['action'] for r in store.rows('transactions.csv')}
    assert actions == {'dividend', 'buy', 'sell', 'split'}
    filled = import_csv(store, {'content': REALIZED, 'filename': 'RealizedGainLoss.csv'})
    assert filled['rows'] == 1
    sale = next(r for r in store.rows('transactions.csv') if r['action'] == 'sell')
    assert (sale['date'], sale['realized_gain']) == ('2025-06-18', '9731.37')


def test_saved_tax_treatment_survives_reimport_and_can_be_changed(tmp_path):
    from holdview.imports import inspect_csv
    store = Store(tmp_path)
    import_csv(store, {'content': HOLDINGS, 'filename': 'Holdings.csv'})
    assert store.rows('accounts.csv')[0]['account_type'] == 'taxable'
    # HSBC's files don't say an account is an IRA: choosing IRA for the same file is a new import, not a duplicate.
    retyped = import_csv(store, {'content': HOLDINGS, 'filename': 'Holdings.csv', 'metadata': {'account_types': {'ABC123456': 'IRA'}}})
    assert not retyped['duplicate']
    assert store.rows('accounts.csv')[0]['account_type'] == 'IRA'
    # A later download with no stated treatment keeps the IRA, in the dialog's preview and in the import.
    newer = HOLDINGS.replace('12/18/2026', '12/19/2026')
    assert inspect_csv(newer, accounts=store.rows('accounts.csv'))['accounts'][0]['account_type'] == 'IRA'
    import_csv(store, {'content': newer, 'filename': 'Holdings.csv'})
    assert store.rows('accounts.csv')[0]['account_type'] == 'IRA'
    assert import_csv(store, {'content': newer, 'filename': 'Holdings.csv'})['duplicate']
