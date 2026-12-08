import json

import pytest

from holdview.following import by_ticker, funds, service


def holding(ticker, value, weight, change='unchanged', option=''):
    return {'key': ticker+option, 'issuer': ticker+' Inc', 'cusip': '000000001', 'option': option, 'value': value, 'previous_value': value,
            'weight': weight, 'shares': 10, 'previous_shares': 10, 'change': change, 'moved': 0, 'change_pct': None, 'ticker': ticker}


def cache_profile(store, ident, holdings, changes=(), checked='2026-12-07'):
    profile = {'manager': 'X', 'quarter': '2026-09-30', 'filed': '2026-11-14', 'holdings': holdings, 'changes': list(changes)}
    service.save(store, f'fund-profile/{ident}', {'v': funds.PROFILE_VERSION, 'checked': checked, 'accession': 'a', 'profile': profile})


def test_insiders_funds_and_congress_for_one_ticker(demo):
    service.retain(demo, [
        {'id': 'b1', 'source_kind': 'insiders', 'ticker': 'ORCL', 'type': 'buy', 'routine': False, 'person': 'RUSCKOWSKI STEPHEN H',
         'amount': '3483800', 'shares': '25000', 'price': '139.35', 'traded': '2026-11-29', 'disclosed': '2026-12-01'},
        {'id': 's1', 'source_kind': 'insiders', 'ticker': 'ORCL', 'type': 'sell', 'routine': False, 'person': 'Smith Maria',
         'amount': '399123', 'shares': '2631', 'traded': '2026-06-01', 'disclosed': '2026-06-02'},  # older than 90 days
        {'id': 'r1', 'source_kind': 'insiders', 'ticker': 'ORCL', 'type': 'sell', 'routine': True, 'person': 'X', 'traded': '2026-11-01'},
        {'id': 'o1', 'source_kind': 'insiders', 'ticker': 'AAPL', 'type': 'buy', 'routine': False, 'person': 'Y', 'traded': '2026-11-01'},
    ])
    cache_profile(demo, '0001067983', [holding('AAPL', 75e9, 25), holding('ORCL', 3e9, 1.0, 'added')])
    cache_profile(demo, '0002026053', [holding('ORCL', 2e9, 6.5)])
    cache_profile(demo, '0001350694', [holding('MSFT', 1e9, 2)], changes=[{**holding('ORCL', 0, 0, 'sold'), 'previous_value': 5e8, 'moved': -5e8}])
    # House: the index names the member; the cached report holds the trades.
    demo.write('following/house-index-2026.v2.json', json.dumps([{'first': 'Nancy', 'last': 'Pelosi', 'name': 'Hon. Nancy Pelosi', 'district': 'CA11',
                                                               'year': 2026, 'doc_id': '20030001', 'filed': '2026-02-01', 'kind': 'P', 'url': 'https://example.test/r.pdf'}]))
    service.save(demo, 'house-profile/ptr-2026-20030001', {'v': 3, 'readable': True, 'trades': [
        {'type': 'buy', 'traded': '2026-01-16', 'amount': '$250,001 - $500,000', 'owner': 'spouse', 'ticker': 'ORCL', 'asset_code': 'ST'},
        {'type': 'sell', 'traded': '2026-01-10', 'amount': '$1,001 - $15,000', 'owner': 'spouse', 'ticker': 'AAPL', 'asset_code': 'ST'}]})

    a = by_ticker.activity(demo, 'orcl', today='2026-12-07')
    assert a['ticker'] == 'ORCL'
    i = a['insiders']
    assert i['count'] == 2 and i['routine'] == 1 and [t['id'] for t in i['trades']] == ['b1', 's1']
    assert i['bought_90d'] == 3483800 and i['sold_90d'] == 0 and i['buyers_90d'] == 1
    # Sorted by share of each fund's portfolio; a fund that sold out comes last.
    assert [(r['fund'], r['change']) for r in a['funds']] == [('Pershing Square', 'unchanged'), ('Berkshire Hathaway', 'added'), ('Bridgewater Associates', 'sold')]
    assert a['funds_pending'] == len(funds.KNOWN) - 3 and a['funds_checked'] == 3
    c = a['congress']
    assert c['count'] == 1 and c['trades'][0]['member'] == 'Nancy Pelosi' and c['trades'][0]['member_id'] == 'nancy|pelosi|CA'
    assert c['reports_read'] == 1


def test_build_loads_unchecked_fund_reports_within_the_time_budget(demo, monkeypatch):
    calls = []
    def fake_profile(store, ident, **kw):
        calls.append(ident)
        cache_profile(store, ident, [holding('NVDA', 1e9, 3)])
    monkeypatch.setattr(funds, 'profile', fake_profile)
    a = by_ticker.activity(demo, 'NVDA', build=True, budget=60, today='2026-12-07')
    assert len(calls) == len(funds.KNOWN) and a['funds_pending'] == 0 and len(a['funds']) == len(funds.KNOWN)
    # Checked today: nothing is loaded again.
    by_ticker.activity(demo, 'NVDA', build=True, budget=60, today='2026-12-07')
    assert len(calls) == len(funds.KNOWN)
    # No time left: everything not checked today is reported as pending for the next call.
    a = by_ticker.activity(demo, 'NVDA', build=True, budget=0, today='2026-12-08')
    assert a['funds_pending'] == len(funds.KNOWN)


def test_ticker_check_reads_sec_filings_and_records_status(demo):
    class Client:
        def insiders(self, ticker, since, limit):
            assert ticker == 'ORCL' and limit == 40
            return [{'id': 'n1', 'source_kind': 'insiders', 'ticker': 'ORCL', 'type': 'buy', 'routine': False, 'traded': '2026-12-01'}], {'filings_read': 3, 'limited': False}
    assert by_ticker.refresh_insiders(demo, 'orcl', client=Client())['filings_read'] == 3
    assert any(r['id'] == 'n1' for r in service.items(demo))
    assert service.load(demo, 'status', {})['insiders:ORCL']['error'] is None
    with pytest.raises(ValueError, match='Demo'):
        by_ticker.refresh_insiders(demo, 'ORCL')
    with pytest.raises(ValueError, match='ticker'):
        by_ticker.activity(demo, 'not a ticker')
