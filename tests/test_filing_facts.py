import json

import pytest

from holdview import market
from holdview.filing_facts import clean_filing, describe, key_numbers, read_filing
from holdview.portfolio_briefing import _what_changed

UA = 'Synthetic Tester synthetic@example.com'


def test_8k_item_codes_become_plain_labels_and_flags():
    assert describe({'form': '8-K', 'items': '2.02,9.01'})['label'] == 'Earnings results'
    both = describe({'form': '8-K', 'items': '5.02,7.01,9.01'})
    assert both['label'] == 'Executive or director change · Investor presentation or announcement'
    assert not both['routine'] and not both['serious']
    vote = describe({'form': '8-K', 'items': '5.07'})
    assert vote['label'] == 'Shareholder vote results' and vote['routine']
    assert describe({'form': '8-K', 'items': '4.02,9.01'})['serious']
    assert describe({'form': '8-K', 'items': ''})['label'] == 'Event report'
    assert describe({'form': '10-Q'})['label'] == 'Quarterly report'


def test_quarterly_report_numbers_compare_with_a_year_earlier():
    facts = {'metrics': {
        'revenue_latest': {'accession': 'A-2', 'period_end': '2026-07-26', 'history': [
            {'period_end': '2025-07-27', 'value': 46.743e9}, {'period_end': '2026-04-26', 'value': 81.6e9},
            {'period_end': '2026-07-26', 'value': 96.221e9}]},
        'diluted_eps_latest': {'accession': 'A-2', 'period_end': '2026-07-26', 'history': [
            {'period_end': '2025-07-27', 'value': 1.08}, {'period_end': '2026-07-26', 'value': 1.85}]},
    }}
    row = {'form': '10-Q', 'accession': 'A-2', 'report_date': '2026-07-26'}
    assert key_numbers(row, facts) == 'Revenue $96.2B (+106% vs a year earlier) · EPS $1.85 (+71% vs a year earlier)'
    # An older filing is matched by its period, not by being the latest.
    assert key_numbers({'form': '10-Q', 'accession': 'A-1', 'report_date': '2026-04-26'}, facts) == 'Revenue $81.6B'
    assert key_numbers({'form': '8-K', 'accession': 'A-2'}, facts) == ''
    # Without a stored period only the filing the figures came from gets numbers.
    assert key_numbers({'form': '10-Q', 'accession': 'A-0'}, facts) == ''
    older = {'metrics': {'revenue_latest': {'accession': 'W-1', 'period_end': '2026-10-31', 'value': 186.757e9},
                         'revenue_yoy_pct': {'value': 5.06}, 'diluted_eps_latest': {'accession': 'W-1', 'period_end': '2026-10-31', 'value': 0.62},
                         'eps_yoy_pct': {'value': -19.48}}}
    assert key_numbers({'form': '10-Q', 'accession': 'W-1'}, older) == 'Revenue $186.8B (+5% vs a year earlier) · EPS $0.62 (-19% vs a year earlier)'


def test_clean_filing_keeps_text_and_tables_and_drops_hidden_xbrl():
    raw = ('<html><head><style>p{}</style></head><body><div style="display:none"><ix:header>hidden facts</ix:header></div>'
           '<div><b>Item 2.02 Results</b></div><div>Revenue grew.</div><script>bad()</script>'
           '<table><tr><td></td></tr><tr><td>Revenue</td><td>$96.2</td></tr></table><div>Table of Contents</div><div>3</div></body></html>')
    html, text = clean_filing(raw)
    assert 'hidden facts' not in html and 'bad()' not in html and '<script' not in html and 'style' not in html
    assert '<b>Item 2.02 Results</b>' in html and '<td>Revenue</td><td>$96.2</td>' in html
    assert 'Revenue grew.' in text and 'Revenue | $96.2' in text
    assert 'Table of Contents' not in html + text and '<p>3</p>' not in html


def test_read_filing_adds_the_press_release_caches_and_refuses_other_hosts(store):
    row = {'ticker': 'NVDA', 'form': '8-K', 'items': '2.02,9.01', 'date': '2026-08-26', 'accession': '0001-26-000075',
           'url': 'https://www.sec.gov/Archives/edgar/data/1/000126000075/nvda-8k.htm'}
    calls = []

    def fetch(url, agent, accept='text/html'):
        calls.append(url)
        if url.endswith('index.json'):
            return json.dumps({'directory': {'item': [{'name': 'nvda-8k.htm'}, {'name': 'q2fy27pr-ex99_1.htm'}]}}).encode()
        if 'ex99' in url:
            return b'<p>Record revenue of $96.2 billion.</p>'
        return b'<p>Item 2.02 Results of Operations.</p>'

    res = read_filing(store, row, user_agent=UA, fetch=fetch)
    assert res['path'] == 'filings/text/NVDA-0001-26-000075.md'
    assert '<h2>Press release</h2>' in res['html'] and 'Record revenue' in res['html']
    saved = store.path(res['path']).read_text()
    assert 'kind: sec_filing' in saved and 'about: Earnings results' in saved and 'Record revenue of $96.2 billion.' in saved
    before = len(calls)
    assert read_filing(store, row, user_agent=UA, fetch=fetch)['hash'] == res['hash'] and len(calls) == before
    with pytest.raises(ValueError, match='SEC_USER_AGENT'):
        read_filing(store, {**row, 'accession': 'other'}, user_agent='', fetch=fetch)
    from holdview.filing_facts import _sec_get
    with pytest.raises(ValueError, match='Only SEC filings'):
        _sec_get('https://example.com/x.htm', UA)


def test_refresh_filings_keeps_item_codes_and_backfills_saved_rows(store, monkeypatch):
    store.put_rows('filings/tickers.csv', [{'ticker': 'NVDA', 'cik': '1045810', 'name': 'NVIDIA'}])
    store.put_rows('filings/events.csv', [{'ticker': 'NVDA', 'date': '2026-05-01', 'form': '8-K', 'accession': 'old-1', 'url': 'u', 'first_seen': 'x'}],
                   ['ticker', 'date', 'form', 'accession', 'url', 'first_seen'])
    recent = {'accessionNumber': ['old-1', 'new-2'], 'form': ['8-K', '10-Q'], 'filingDate': ['2026-05-01', '2026-08-26'],
              'primaryDocument': ['a.htm', 'b.htm'], 'items': ['5.07', ''], 'reportDate': ['2026-04-30', '2026-07-26']}
    monkeypatch.setattr(market, 'fetch_json', lambda url, headers=None: {'sic': '3674', 'filings': {'recent': recent}})
    monkeypatch.setenv('SEC_USER_AGENT', UA)
    market.refresh_filings(store, 'NVDA')
    rows = {r['accession']: r for r in store.rows('filings/events.csv')}
    assert rows['old-1']['items'] == '5.07' and rows['old-1']['report_date'] == '2026-04-30' and rows['old-1']['first_seen'] == 'x'
    assert rows['new-2']['report_date'] == '2026-07-26'


def test_home_filing_rows_carry_label_flags_and_accession(store):
    from datetime import date
    store.put_rows('filings/events.csv', [
        {'ticker': 'NVDA', 'date': '2026-12-04', 'form': '8-K', 'accession': 'acc-1', 'url': 'https://www.sec.gov/x.htm',
         'first_seen': 'x', 'items': '4.02,9.01', 'report_date': ''}])
    rows = _what_changed(store, {'holdings': [{'ticker': 'NVDA', 'weight_total': 5}]}, {'NVDA'}, today=date(2026, 12, 6), pos_cap=10)
    filing = next(r for r in rows if r['kind'] == 'filing')
    assert filing['label'] == 'Past results can no longer be relied on' and filing['serious'] and filing['accession'] == 'acc-1'
