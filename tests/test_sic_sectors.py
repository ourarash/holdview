from datetime import datetime, timezone

import pytest

from holdview import market
from holdview.market import SIC_SECTORS, sic_sector

UA = 'Synthetic Tester synthetic@example.com'

# The table as it stood before the gap-filling ranges were added.
ORIGINAL = [(100, 999, "Consumer Staples"), (1000, 1499, "Materials"), (1300, 1399, "Energy"),
            (1500, 1799, "Industrials"), (2000, 2199, "Consumer Staples"), (2200, 2399, "Consumer Discretionary"),
            (2800, 2829, "Materials"), (2830, 2839, "Healthcare"), (2900, 2999, "Energy"),
            (3500, 3599, "Industrials"), (3570, 3579, "Technology"), (3660, 3699, "Technology"),
            (3840, 3859, "Healthcare"), (4000, 4799, "Industrials"), (4800, 4899, "Communication Services"),
            (4900, 4999, "Utilities"), (5000, 5199, "Industrials"), (5200, 5999, "Consumer Discretionary"),
            (6000, 6499, "Financials"), (6500, 6599, "Real Estate"), (6700, 6799, "Financials"),
            (7000, 7299, "Consumer Discretionary"), (7370, 7379, "Technology"), (8000, 8099, "Healthcare")]


def _rows(ranges):
    return [{'sic_from': str(lo), 'sic_through': str(hi), 'sector': s} for lo, hi, s in ranges]


@pytest.mark.parametrize('sic, sector', [
    (7389, 'Industrials'),             # Visa, PayPal, Uber: misc business services
    (3711, 'Consumer Discretionary'),  # Tesla: motor vehicles
    (3714, 'Consumer Discretionary'),  # auto parts
    (7841, 'Communication Services'),  # Netflix: video rental / streaming
    (7990, 'Consumer Discretionary'),  # amusement and recreation
    (3620, 'Industrials'),             # Bloom Energy: electrical industrial apparatus
    (3621, 'Industrials'),
    (3630, 'Consumer Discretionary'),  # household appliances
    (2844, 'Consumer Staples'),        # cosmetics and toiletries
    (3021, 'Consumer Discretionary'),  # footwear
    (3721, 'Industrials'),             # aircraft
    (3812, 'Industrials'),             # defense electronics
    (3826, 'Healthcare'),              # laboratory analytical instruments
    (3825, 'Technology'),              # measuring instruments
    (3944, 'Consumer Discretionary'),  # games and toys
    (7311, 'Communication Services'),  # advertising agencies
    (8731, 'Healthcare'),              # commercial biological research
    (8711, 'Industrials'),             # engineering services
])
def test_common_codes_that_were_unclassified_now_map(sic, sector):
    assert sic_sector(sic, _rows(ORIGINAL)) == 'unclassified'
    assert sic_sector(sic) == sector


def test_no_code_the_original_table_mapped_changes_sector():
    original = _rows(ORIGINAL)
    for sic in range(10000):
        before = sic_sector(sic, original)
        if before != 'unclassified':
            assert sic_sector(sic) == before, sic
    assert SIC_SECTORS[:len(ORIGINAL)] == ORIGINAL


def test_disney_cable_code_was_already_mapped():
    assert sic_sector(4841) == sic_sector(4841, _rows(ORIGINAL)) == 'Communication Services'


def test_unmapped_codes_stay_unclassified():
    assert sic_sector(0) == 'unclassified'
    assert sic_sector(9995) == 'unclassified'


def _fake_sec(monkeypatch, sic):
    recent = {'accessionNumber': [], 'form': [], 'filingDate': [], 'primaryDocument': []}
    monkeypatch.setattr(market, 'fetch_json', lambda url, headers=None: {'sic': str(sic), 'filings': {'recent': recent}})
    monkeypatch.setenv('SEC_USER_AGENT', UA)


def test_refresh_adds_new_ranges_to_a_saved_mapping_and_keeps_saved_rows(store, monkeypatch):
    saved = _rows(ORIGINAL)
    saved[0] = {**saved[0], 'sector': 'Agriculture'}  # a saved row wins over the built-in one
    store.put_rows('sic-sectors.csv', saved)
    store.put_rows('filings/tickers.csv', [{'ticker': 'TSLA', 'cik': '1318605', 'name': 'Tesla'}])
    _fake_sec(monkeypatch, 3711)
    assert market.refresh_filings(store, 'TSLA')['sector'] == 'Consumer Discretionary'
    mapping = store.rows('sic-sectors.csv')
    assert mapping[0]['sector'] == 'Agriculture' and len(mapping) == len(SIC_SECTORS)
    assert {r['ticker']: r['sector'] for r in store.rows('sectors.csv')}['TSLA'] == 'Consumer Discretionary'


def test_recently_checked_unclassified_row_is_rederived_without_calling_sec(store, monkeypatch):
    store.put_rows('sic-sectors.csv', _rows(ORIGINAL))
    store.put_rows('sectors.csv', [{'ticker': 'V', 'sic': '7389', 'sector': 'unclassified', 'source': 'SEC EDGAR fixed SIC mapping', 'as_of': '2026-01-01'},
                                   {'ticker': 'ZZZ', 'sic': '9995', 'sector': 'unclassified', 'source': 'SEC EDGAR fixed SIC mapping', 'as_of': '2026-01-01'}])
    checked = datetime.now(timezone.utc).isoformat()
    store.put_rows('filings/status.csv', [{'ticker': 'V', 'checked_at': checked}, {'ticker': 'ZZZ', 'checked_at': checked}])
    monkeypatch.setenv('SEC_USER_AGENT', UA)
    monkeypatch.setattr(market, 'fetch_json', lambda *a, **k: pytest.fail('should not call SEC'))
    result = market.refresh_filings(store, 'V', max_age_seconds=21600)
    assert result['cached'] and result['sector'] == 'Industrials'
    assert market.refresh_filings(store, 'ZZZ', max_age_seconds=21600)['sector'] == 'unclassified'
    sectors = {r['ticker']: r for r in store.rows('sectors.csv')}
    assert sectors['V']['sector'] == 'Industrials' and sectors['V']['sic'] == '7389'
    assert sectors['ZZZ']['sector'] == 'unclassified'
