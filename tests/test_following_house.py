"""House trade-report picker: index parsing, member grouping, daily cache and saving one official report."""
import io
import zipfile
from datetime import date

import pytest

from holdview.following import house


def member(last, first, kind, doc, filed, district='CA11', prefix='Hon.'):
    return (f'<Member><Prefix>{prefix}</Prefix><Last>{last}</Last><First>{first}</First><Suffix />'
            f'<FilingType>{kind}</FilingType><StateDst>{district}</StateDst><Year>2026</Year>'
            f'<FilingDate>{filed}</FilingDate><DocID>{doc}</DocID></Member>')


def index_zip(*members, year=2026):
    xml = '﻿<?xml version="1.0" encoding="utf-8"?><FinancialDisclosure>' + ''.join(members) + '</FinancialDisclosure>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr(f'{year}FD.xml', xml.encode('utf-8'))
        archive.writestr(f'{year}FD.txt', 'ignored')
    return buffer.getvalue()


def test_parse_keeps_only_trade_reports_with_official_urls():
    rows = house.parse(index_zip(member('Pelosi', 'Nancy', 'P', '20035780', '11/6/2026'),
                                 member('Pelosi', 'Nancy', 'A', '10000001', '5/15/2026'),
                                 member('Doe', 'Jane', 'P', 'bad-id', '1/2/2026')), 2026)
    assert [r['doc_id'] for r in rows] == ['20035780']
    assert rows[0]['filed'] == '2026-11-06'
    assert rows[0]['url'] == 'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20035780.pdf'


def test_members_group_by_person_newest_report_first_and_cache_daily(demo):
    calls = []

    def fetch(url):
        calls.append(url)
        if '2026FD' in url:
            return index_zip(member('Pelosi', 'Nancy', 'P', '2', '11/6/2026'),
                             member('Pelosi', 'Nancy', 'P', '1', '1/23/2026'),
                             member('Taylor', 'David J.', 'P', '3', '3/1/2026', district='OH02'))
        return index_zip(member('Pelosi', 'Nancy', 'P', '9', '7/9/2025'), year=2025)

    result = house.members(demo, fetch=fetch, today=date(2026, 12, 6))
    pelosi = result['members'][0]
    assert pelosi['name'] == 'Nancy Pelosi' and pelosi['count'] == 3
    assert [r['filed'] for r in pelosi['reports']] == ['2026-11-06', '2026-01-23', '2025-07-09']
    assert pelosi['reports'][-1]['year'] == 2025
    assert result['members'][1]['name'] == 'David J. Taylor'
    house.members(demo, fetch=fetch, today=date(2026, 12, 6))
    assert len(calls) == 2, 'each year is downloaded at most once a day'


def test_failed_download_keeps_the_cached_index_and_reports_the_error(demo):
    house.index(demo, [2026], fetch=lambda url: index_zip(member('Pelosi', 'Nancy', 'P', '2', '11/6/2026')))
    path = demo.path('following/house-index-2026.v2.json')
    import os
    os.utime(path, (0, 0))  # make the cache stale

    def broken(url):
        raise OSError('offline')

    rows, errors = house.index(demo, [2026], fetch=broken)
    assert [r['doc_id'] for r in rows] == ['2'] and errors == ['2026: offline']


def test_save_report_stores_the_official_pdf_with_its_source_url(demo):
    from holdview.demo import sample_pdf
    seen = []

    def fetch(url):
        seen.append(url)
        return sample_pdf() + b"\n% distinct copy\n"

    row = house.save_report(demo, 2026, '20035780', 'Nancy Pelosi', '2026-11-06', fetch=fetch)
    assert seen == ['https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/20035780.pdf']
    assert row['source_url'] == seen[0] and row['report_date'] == '2026-11-06'
    assert row['provider'] == 'U.S. House Clerk' and row['path'].startswith('research/')


@pytest.mark.parametrize('year,doc', [('2026', '../x'), ('1999', '1'), ('2026', '')])
def test_save_report_only_builds_official_report_urls(demo, year, doc):
    with pytest.raises(ValueError):
        house.save_report(demo, year, doc, fetch=lambda url: b'')


def test_saving_a_report_already_in_sources_still_returns_its_official_url(demo):
    from holdview.demo import sample_pdf
    row = house.save_report(demo, 2026, '7', fetch=lambda url: sample_pdf())
    assert row['duplicate'] is True
    assert row['source_url'] == 'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/7.pdf'


def test_report_pdf_is_cached_privately_and_must_be_a_pdf(demo):
    from holdview.demo import sample_pdf
    calls = []

    def fetch(url):
        calls.append(url)
        return sample_pdf()

    assert house.report_pdf(demo, 2026, '5', fetch=fetch).startswith(b'%PDF-')
    assert house.report_pdf(demo, 2026, '5', fetch=fetch).startswith(b'%PDF-')
    assert len(calls) == 1 and demo.path('following/house-reports/2026-5.pdf').exists()
    assert not any(r['source_url'].endswith('/5.pdf') for r in demo.rows('research/index.csv')), 'viewing does not add to Sources'
    with pytest.raises(ValueError):
        house.report_pdf(demo, 2026, '6', fetch=lambda url: b'<html>not found</html>')


HEADER = 'ID Owner Asset Transaction\nType\nDate Notification\nDate\nAmount Cap.\nGains >\n$200?\n'


def test_parse_report_reads_the_transaction_table_as_plain_rows():
    # Text as pypdf gives it for an e-filed report: wrapped cells, and small-caps labels with null bytes.
    page = (
        'Name: Hon. Example Member\nTransactions\n' + HEADER +
        'SP Warner Bros. Discovery, Inc. - Series\nA Common Stock (WBD) [ST]\n'
        'S 10/07/2026 10/07/2026 $50,001 -\n$100,000\n'
        'F\x00\x00\x00 S\x00\x00\x00: New\nD\x00\x00\x00: Cash proceeds from a merger.\n'
        'JT Home Depot, Inc. (HD) [ST] S (partial) 09/14/2026 09/15/2026 $1,001 - $15,000\n'
        'F S: New\nS\x00\x00 O\x00: Family Trust\n'
        'Los Angeles, CA Tax & Revenue Notes [GS]\nP 06/24/2026 07/02/2026 Over $50,000,000\n'
        'Filing ID #20035780\n* For the complete list of asset type abbreviations\n'
    )
    rows = house.parse_report([page])
    assert [(r['type'], r['ticker'], r['owner'], r['traded'], r['amount']) for r in rows] == [
        ('sell', 'WBD', 'spouse', '2026-10-07', '$50,001 - $100,000'),
        ('partial sale', 'HD', 'joint', '2026-09-14', '$1,001 - $15,000'),
        ('buy', '', 'self', '2026-06-24', 'Over $50,000,000'),
    ]
    assert rows[0]['asset'] == 'Warner Bros. Discovery, Inc. - Series A Common Stock'
    assert rows[0]['description'] == 'Cash proceeds from a merger.'
    assert rows[1]['asset'] == 'Home Depot, Inc.' and rows[1]['subholding'] == 'Family Trust'
    assert rows[2]['asset_code'] == 'GS' and rows[2]['asset'] == 'Los Angeles, CA Tax & Revenue Notes'


def test_parse_report_joins_a_row_split_across_pages():
    first = HEADER + 'JT Devon Energy Corporation Common S (partial) 09/02/2026 09/15/2026 $100,001 -\n'
    second = HEADER + 'Stock (DVN) [ST] $250,000\nF S: New\nS O: Family Trust\n' \
        'Kenvue Inc. Common Stock (KVUE)\n[ST]\nP 06/16/2026 07/02/2026 $1,001 - $15,000\n'
    rows = house.parse_report([first, second])
    assert [(r['ticker'], r['asset'], r['amount'], r['owner']) for r in rows] == [
        ('DVN', 'Devon Energy Corporation Common Stock', '$100,001 - $250,000', 'joint'),
        ('KVUE', 'Kenvue Inc. Common Stock', '$1,001 - $15,000', 'self'),
    ]
    assert rows[0]['subholding'] == 'Family Trust'


def test_parse_report_is_empty_for_a_scanned_report():
    assert house.parse_report(['', '']) == []
    assert house.parse_report(['Some unrelated PDF text 01/02/2026']) == []


def test_report_trades_reads_the_cached_report(demo):
    from holdview.demo import sample_pdf
    result = house.report_trades(demo, 2026, '5', fetch=lambda url: sample_pdf())
    assert result == {'url': 'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/5.pdf', 'trades': []}


def test_following_a_member_pins_them_and_counts_reports_filed_since_you_looked(demo):
    from holdview.following.service import load, save
    year = demo.today().year

    def fetch(url):
        if f'{year}FD' in url:
            return index_zip(member('Pelosi', 'Nancy', 'P', '2', f'11/6/{year}'), member('Pelosi', 'Nancy', 'P', '1', f'1/23/{year}'), year=year)
        return index_zip(year=year - 1)

    pelosi = house.members(demo, fetch=fetch)['members'][0]
    assert pelosi['followed'] is False and pelosi['new'] == 0
    assert house.follow(demo, pelosi['id'], fetch=fetch) == {'followed': True, 'id': pelosi['id']}
    pelosi = house.members(demo, fetch=fetch)['members'][0]
    assert pelosi['followed'] is True and pelosi['new'] == 0, 'reports already filed when you follow are not new'
    # A report filed after you last looked counts as new until you open the member.
    rows = load(demo, 'house-follows', [])
    rows[0]['seen'] = f'{year}-02-01'
    save(demo, 'house-follows', rows)
    assert house.members(demo, fetch=fetch)['members'][0]['new'] == 1
    house.mark_seen(demo, pelosi['id'], pelosi['latest'])
    assert house.members(demo, fetch=fetch)['members'][0]['new'] == 0
    house.follow(demo, pelosi['id'], remove=True, fetch=fetch)
    assert house.followed(demo) == []
    with pytest.raises(ValueError):
        house.follow(demo, 'nobody|x|ZZ', fetch=fetch)
