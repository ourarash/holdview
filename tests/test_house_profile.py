import json
from datetime import date

import pytest

from holdview.following import house, house_profile


def page(*rows):
    """Fake text pieces (x, y, text), as pypdf reports them, top of the page first."""
    return sorted(rows, key=lambda f: (-f[1], f[0]))


PTR_HEAD = [(25, 503, 'ID'), (65, 503, 'Owner'), (104, 503, 'Asset'), (262, 503, 'Transaction'), (262, 492, 'Type'),
            (326, 503, 'Date'), (382, 503, 'Notification'), (382, 492, 'Date'), (447, 503, 'Amount'),
            (526, 503, 'Cap.'), (526, 492, 'Gains >'), (526, 481, '$200?')]


def test_trade_table_reads_columns_wrapped_cells_labels_and_rows_split_across_pages(monkeypatch):
    first = page(*PTR_HEAD,
                 (65, 459, 'SP'), (104, 459, 'Warner Bros. Discovery, Inc. - Series'), (262, 459, 'S'),
                 (326, 459, '10/07/2026'), (382, 459, '10/07/2026'), (447, 459, '$50,001 -'),
                 (104, 449, 'A Common Stock (WBD)'), (204, 449, '[ST]'), (447, 449, '$100,000'),
                 (104, 431, 'F S:'), (163, 431, 'New'), (104, 419, 'D:'), (158, 419, 'Cash proceeds from a merger.'),
                 (65, 380, 'JT'), (104, 380, 'Devon Energy Corporation Common'), (261, 380, 'S (partial)'),
                 (326, 380, '09/02/2026'), (382, 380, '09/15/2026'), (447, 380, '$100,001 -'),
                 (25, 300, '* For the complete list of asset type abbreviations'), (447, 300, '.'))
    second = page(*PTR_HEAD,
                  (104, 468, 'Stock (DVN)'), (154, 468, '[ST]'), (447, 468, '$250,000'),
                  (104, 451, 'S O:'), (169, 451, 'Family Trust'),
                  (104, 420, 'general Electric Company (gE)'), (262, 420, 'P'), (326, 420, '01/05/2016'),
                  (382, 420, '01/06/2016'), (447, 420, 'Over $50,000,000'))
    monkeypatch.setattr(house, '_fragments', lambda data: [first, second])
    rows = house.read_trades(b'')
    assert [(r['type'], r['ticker'], r['owner'], r['traded'], r['amount']) for r in rows] == [
        ('sell', 'WBD', 'spouse', '2026-10-07', '$50,001 - $100,000'),
        ('partial sale', 'DVN', 'joint', '2026-09-02', '$100,001 - $250,000'),
        ('buy', 'GE', 'self', '2016-01-05', 'Over $50,000,000'),
    ]
    assert rows[0]['asset'] == 'Warner Bros. Discovery, Inc. - Series A Common Stock'
    assert rows[0]['description'] == 'Cash proceeds from a merger.'
    assert rows[1]['asset'] == 'Devon Energy Corporation Common Stock' and rows[1]['subholding'] == 'Family Trust'
    assert rows[2]['asset'] == 'General Electric Company', 'older small-capitals text is tidied'


def test_annual_report_reads_only_schedule_a_assets(monkeypatch):
    head = [(25, 418, 'Asset'), (241, 418, 'Owner'), (280, 418, 'Value of Asset'), (363, 418, 'Income Type(s)'),
            (445, 418, 'Income'), (534, 418, 'Tx. >'), (534, 407, '$1,000?')]
    one = page((22, 441, 'S A: A "U" I'), *head,
               (25, 385, 'Apple Inc. (AAPL)'), (160, 385, '[ST]'), (241, 385, 'SP'), (280, 385, '$5,000,001 -'),
               (280, 374, '$25,000,000'), (363, 385, 'Dividends'), (445, 385, '$50,001 -'), (445, 374, '$100,000'),
               (25, 340, '11 Zinfandel Lane - Home'), (174, 340, '[RP]'), (241, 340, 'JT'), (280, 340, '$1,000,001 -'),
               (280, 329, '$5,000,000'), (363, 340, 'Rent'), (445, 340, 'None'),
               (25, 320, 'L:'), (66, 320, 'St. Helena, CA'),
               (25, 300, 'Bank Checking Account [BA]'), (280, 300, 'None'), (363, 300, 'None'))
    two = page((22, 600, 'S B: T'), (25, 560, 'Asset'), (241, 560, 'Owner'),
               (25, 520, 'Microsoft (MSFT) [ST]'), (241, 520, 'SP'), (280, 520, '$1,001 - $15,000'))
    monkeypatch.setattr(house, '_fragments', lambda data: [one, two])
    rows = house.read_assets(b'')
    assert [(r['ticker'], r['owner'], r['low'], r['high'], r['asset_code']) for r in rows] == [
        ('AAPL', 'spouse', 5000001, 25000000, 'ST'),
        ('', 'joint', 1000001, 5000000, 'RP'),
        ('', 'self', None, None, 'BA'),
    ]
    assert rows[1]['location'] == 'St. Helena, CA'


def test_amount_bounds_and_midpoint_estimates():
    assert house.amount_bounds('$1,001 - $15,000') == (1001, 15000)
    assert house.amount_bounds('Over $50,000,000') == (50000000, None)
    assert house.amount_bounds('None') == (None, None)
    assert house_profile.mid(1001, 15000) == 8000.5
    assert house_profile.mid(50000000, None) == 50000000


@pytest.mark.parametrize('moves,reported,status', [
    ([], True, 'as reported'),
    ([{'type': 'buy', 'traded': '2026-02-01'}], True, 'added since'),
    ([{'type': 'buy', 'traded': '2026-02-01'}], False, 'bought since'),
    ([{'type': 'buy', 'traded': '2026-02-01'}, {'type': 'partial sale', 'traded': '2026-03-01'}], True, 'trimmed since'),
    ([{'type': 'buy', 'traded': '2026-02-01'}, {'type': 'sell', 'traded': '2026-03-01'}], True, 'sold since'),
    ([{'type': 'sell', 'traded': '2026-02-01'}, {'type': 'buy', 'traded': '2026-03-01'}], True, 'added since'),
])
def test_holding_status_follows_the_latest_trades(moves, reported, status):
    assert house_profile._status(moves, reported) == status


def test_profile_combines_reports_annual_holdings_sectors_and_returns(demo, monkeypatch):
    member = {'first': 'Nancy', 'last': 'Pelosi', 'district': 'CA11', 'name': 'Hon. Nancy Pelosi'}
    rows = [
        {**member, 'year': 2025, 'doc_id': '1', 'filed': '2025-03-01', 'kind': 'P', 'url': 'https://example.test/1.pdf'},
        {**member, 'year': 2026, 'doc_id': '2', 'filed': '2026-02-10', 'kind': 'P', 'url': 'https://example.test/2.pdf'},
        {**member, 'year': 2026, 'doc_id': '3', 'filed': '2026-04-01', 'kind': 'P', 'url': 'https://example.test/3.pdf'},
        {**member, 'year': 2025, 'doc_id': '9', 'filed': '2026-05-15', 'kind': 'O', 'url': 'https://example.test/9.pdf'},
        {'first': 'Other', 'last': 'Member', 'district': 'OH02', 'name': 'x', 'year': 2026, 'doc_id': '4', 'filed': '2026-01-01',
         'kind': 'P', 'url': 'u'},
    ]
    monkeypatch.setattr(house, 'index', lambda store, years, fetch=None: (rows, []))
    trades = {
        '1': [{'type': 'buy', 'traded': '2025-02-01', 'amount': '$1,001 - $15,000', 'ticker': 'AAPL', 'asset': 'Apple', 'asset_code': 'ST', 'owner': 'spouse'}],
        '2': [{'type': 'buy', 'traded': '2026-01-20', 'amount': '$50,001 - $100,000', 'ticker': 'NVDA', 'asset': 'NVIDIA', 'asset_code': 'ST', 'owner': 'spouse'},
              {'type': 'sell', 'traded': '2026-01-21', 'amount': '$15,001 - $50,000', 'ticker': 'AAPL', 'asset': 'Apple', 'asset_code': 'ST', 'owner': 'spouse'}],
        '3': [],  # a scanned paper report: nothing readable
    }
    monkeypatch.setattr(house, 'report_pdf', lambda store, year, doc, fetch=None: doc.encode())
    monkeypatch.setattr(house, 'read_trades', lambda data: trades[data.decode()])
    monkeypatch.setattr(house, 'read_assets', lambda data: [
        {'asset': 'Apple', 'ticker': 'AAPL', 'asset_code': 'ST', 'owner': 'spouse', 'value': '$1,000,001 - $5,000,000', 'low': 1000001, 'high': 5000000},
        {'asset': 'Microsoft', 'ticker': 'MSFT', 'asset_code': 'ST', 'owner': 'spouse', 'value': '$15,001 - $50,000', 'low': 15001, 'high': 50000}])
    closes = {'SPY': {'2026-02-10': 100.0, '2026-12-04': 110.0}, 'NVDA': {'2026-02-10': 50.0, '2026-12-04': 75.0},
              'AAPL': {'2026-02-10': 200.0, '2026-12-04': 180.0}}
    monkeypatch.setattr(house_profile, '_closes', lambda store, ticker, today: closes.get(ticker, {}))

    class FakeSEC:
        def company(self, ticker):
            return {'cik': ticker}

        def submissions(self, cik):
            return {'sic': 3674 if cik == 'NVDA' else 3571}

    result = house_profile.profile(demo, 'nancy|pelosi|CA', held=['NVDA'], fetch=lambda url: b'%PDF-1.4 fake',
                                   sec=FakeSEC(), today=date(2026, 12, 6))
    assert result['done'] is True
    assert result['member'] == {'id': 'nancy|pelosi|CA', 'name': 'Nancy Pelosi', 'district': 'CA11'}
    assert result['progress'] == {'reports': 3, 'read': 3, 'unreadable': 1, 'pending': 0}
    assert result['totals']['trades'] == 3 and result['totals']['buy'] == 8000.5 + 75000.5
    assert [(y['year'], y['buys'], y['sells'], y['unreadable']) for y in result['years']] == [(2025, 1, 0, 0), (2026, 1, 1, 1)]
    holdings = {a['ticker']: a for a in result['holdings']['assets']}
    assert holdings['AAPL']['status'] == 'sold since' and holdings['MSFT']['status'] == 'as reported'
    assert holdings['NVDA']['status'] == 'bought since' and holdings['NVDA']['yours'] is True
    assert result['holdings']['overlap'] == ['NVDA']
    points = {p['ticker']: p for p in result['returns']['points']}
    assert points['NVDA']['edge'] == pytest.approx(0.5 - 0.1), 'bought: stock +50% vs market +10%'
    assert points['AAPL']['edge'] == pytest.approx(0.1 - (-0.1)), 'sold: market +10% vs stock -10%'
    assert result['returns']['summary']['buy'] == {'count': 1, 'beat': 1, 'median_edge': 0.4}
    assert {s['sector'] for s in result['sectors']} >= {'Technology'}
    # Read reports are kept, so a second call does not read the PDFs again.
    monkeypatch.setattr(house, 'read_trades', lambda data: pytest.fail('should use the cached reading'))
    assert house_profile.profile(demo, 'nancy|pelosi|CA', fetch=lambda url: b'', sec=FakeSEC(), today=date(2026, 12, 6))['totals']['trades'] == 3


def test_profile_needs_a_member_in_the_index(demo, monkeypatch):
    monkeypatch.setattr(house, 'index', lambda store, years, fetch=None: ([], []))
    with pytest.raises(ValueError):
        house_profile.profile(demo, 'nobody|x|ZZ', today=date(2026, 12, 6))
