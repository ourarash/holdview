from decimal import Decimal as D
from pathlib import Path

import pytest

from holdview.following import funds, service
from holdview.following.parsers import form13f

FIX = Path(__file__).parent/'fixtures'/'following'
COVER = FIX.joinpath('13f-cover.xml').read_text()
TABLE = FIX.joinpath('13f-table.xml').read_text()


def parse(cover=COVER, table=TABLE, filed='2026-11-01'):
    return form13f(cover, table, filed=filed, source='https://www.sec.gov/synthetic-13f.xml', accession='0000000123-26-000002')


def test_13f_new_holdings_amendment_rounding_and_values_filed_in_thousands():
    amended = COVER.replace('<isAmendment>false</isAmendment>', '<isAmendment>true</isAmendment><amendmentInfo><amendmentType>NEW HOLDINGS</amendmentType></amendmentInfo>')
    assert parse(amended)['amendment'] == 'NEW HOLDINGS'
    other = COVER.replace('<isAmendment>false</isAmendment>', '<isAmendment>true</isAmendment><amendmentInfo><amendmentType>OTHER</amendmentType></amendmentInfo>')
    with pytest.raises(ValueError, match='amendment'):
        parse(other)
    # Rows are rounded one by one, so the total may be off by up to one unit per row; more than that still fails.
    assert parse(COVER.replace('<tableValueTotal>350', '<tableValueTotal>352'))['positions']
    with pytest.raises(ValueError, match='all 13F'):
        parse(COVER.replace('<tableValueTotal>350', '<tableValueTotal>360'))
    # A post-2023 report whose stock prices come out under a dollar was filed in thousands.
    cheap = TABLE.replace('<sshPrnamt>10<', '<sshPrnamt>1000<').replace('<sshPrnamt>15<', '<sshPrnamt>1500<')
    report = parse(table=cheap)
    stock = next(r for r in report['positions'] if not r['put_call'])
    assert stock['value'] == 250000 and 'thousands' in report['value_note']
    assert parse()['value_note'] == ''


def position(cusip, issuer, shares, value, put_call=''):
    return {'key': cusip+put_call, 'cusip': cusip, 'issuer': issuer, 'class': 'COM', 'share_type': 'SH', 'put_call': put_call,
            'shares': D(shares), 'value': D(value)}


def report(quarter, positions, accession, complete=True):
    return {'manager': 'SYNTHETIC FUND LLC', 'quarter': quarter, 'disclosed': '2026-11-14', 'complete': complete,
            'positions': positions, 'accession': accession, 'source_url': 'https://www.sec.gov/synthetic', 'value_note': '',
            'coverage': 'Public 13F long positions only.'}


class FakeSEC:
    def __init__(self):
        self.fund_calls = 0
        self.latest = report('2026-09-30', [
            position('AAA111101', 'ALPHA CORP', 100, 10000),           # class A
            position('AAA111202', 'ALPHA CORP', 50, 5000),             # class C, same company
            position('AAA111101', 'ALPHA CORP', 10, 1000, 'PUT'),      # options stay apart
            position('BBB222101', 'BETA INC', 30, 3000),               # trimmed from 60
            position('CCC333101', 'GAMMA HLDGS', 20, 2000),            # new
        ], '0000000777-26-000009')
        self.previous = report('2026-06-30', [
            position('AAA111101', 'ALPHA CORP', 80, 7000),
            position('AAA111202', 'ALPHA CORP', 50, 4000),
            position('AAA111101', 'ALPHA CORP', 10, 900, 'PUT'),
            position('BBB222101', 'BETA INC', 60, 5400),
            position('DDD444101', 'DELTA CO', 40, 4000),               # sold out
        ], '0000000777-26-000005')

    def submissions(self, ident):
        return {'name': 'SYNTHETIC FUND LLC', 'filings': {'recent': {'form': ['13F-HR', '13F-HR'], 'accessionNumber': [self.latest['accession'], self.previous['accession']],
                                                                     'filingDate': ['2026-11-14', '2026-08-14'], 'primaryDocument': ['a.xml', 'b.xml']}}}

    def fund(self, ident):
        self.fund_calls += 1
        return self.latest, self.previous

    def search_managers(self, query, form='13F-HR', listed=True):
        assert listed is False and form == '13F-HR'
        return [{'cik': '0001350694', 'name': 'Bridgewater Associates, LP'}, {'cik': '0001600319', 'name': 'BRIDGEWATER ADVISORS INC'}]


def figi(batch):
    return {'AAA111101': 'ALPA', 'BBB222101': 'BETA', 'DDD444101': 'DELT'}


def test_profile_groups_by_company_keeps_options_apart_and_explains_changes(demo):
    sec = FakeSEC()
    p = funds.profile(demo, '777', held=['ALPA', 'DELT'], sec=sec, figi=figi, today='2026-12-07')
    names = [(h['issuer'], h['option']) for h in p['holdings']]
    assert names == [('Alpha Corp', ''), ('Beta Inc', ''), ('Gamma Hldgs', ''), ('Alpha Corp', 'put')]
    alpha = p['holdings'][0]
    assert alpha['value'] == 15000 and alpha['ticker'] == 'ALPA' and alpha['yours'] and alpha['change'] == 'added'
    assert p['holdings'][-1]['yours'] is False  # puts are not your shares
    assert p['total'] == 21000 and p['positions'] == 4
    assert p['counts'] == {'new': 1, 'added': 1, 'trimmed': 1, 'sold': 1, 'unchanged': 1}
    moves = {h['issuer']: h for h in p['changes']}
    assert moves['Delta Co']['change'] == 'sold' and moves['Delta Co']['moved'] == -4000
    assert moves['Beta Inc']['moved'] == -3000 and moves['Beta Inc']['change_pct'] == -50
    assert moves['Gamma Hldgs']['change'] == 'new' and moves['Gamma Hldgs']['ticker'] is None
    assert p['overlap'] == ['ALPA'] and p['unmapped'] == 0
    assert not any(k.startswith('_') for k in p)
    # Same day: served from the cache without asking the SEC again.
    funds.profile(demo, '777', held=[], sec=sec, figi=figi, today='2026-12-07')
    assert sec.fund_calls == 1
    # Next day, same report: one submissions check, no rebuild.
    funds.profile(demo, '777', held=[], sec=sec, figi=figi, today='2026-12-08')
    assert sec.fund_calls == 1


def test_profile_without_confirmed_comparison_does_not_call_missing_positions_sold(demo):
    sec = FakeSEC()
    sec.latest['complete'] = False
    p = funds.profile(demo, '777', sec=sec, figi=figi, today='2026-12-07')
    assert p['counts']['sold'] == 0 and p['counts']['new'] == 0
    assert any('confidential' in n for n in p['notes'])


def test_ticker_lookup_resumes_after_a_failure_and_prefers_confirmed_mappings(demo):
    service.save(demo, 'cusips', {'BBB222101': {'ticker': 'BETX', 'source': 'https://issuer.example'}})
    calls = []
    def flaky(batch):
        calls.append(batch)
        raise ValueError('rate limited')
    p = funds.profile(demo, '777', sec=FakeSEC(), figi=flaky, today='2026-12-07')
    assert p['unmapped'] == 3 and next(h for h in p['holdings'] if h['issuer'] == 'Beta Inc')['ticker'] == 'BETX'
    p = funds.profile(demo, '777', sec=FakeSEC(), figi=figi, today='2026-12-07')
    assert p['unmapped'] == 0 and p['holdings'][0]['ticker'] == 'ALPA'


def test_following_a_fund_records_its_changes_in_the_feed_once(demo):
    service.save(demo, 'people', [{'kind': 'funds', 'id': '0000000777', 'name': 'SYNTHETIC FUND LLC'}])
    sec = FakeSEC()
    funds.profile(demo, '777', sec=sec, figi=figi, today='2026-12-07')
    rows = [r for r in service.items(demo) if r['source_kind'] == 'funds']
    assert {r['change'] for r in rows} >= {'new', 'added', 'trimmed', 'exited'}
    assert next(r for r in rows if r['cusip'] == 'AAA111101' and not r['put_call'])['ticker'] == 'ALPA'  # OpenFIGI fills the feed too
    funds.profile(demo, '777', sec=sec, figi=figi, today='2026-12-08')
    assert len([r for r in service.items(demo) if r['source_kind'] == 'funds']) == len(rows)


def test_list_pins_followed_funds_and_search_returns_13f_filers_once(demo):
    service.save(demo, 'people', [{'kind': 'funds', 'id': '0002026053', 'name': 'PERSHING SQUARE INC.'},
                                  {'kind': 'funds', 'id': '0000000777', 'name': 'SYNTHETIC FUND LLC'}])
    rows = funds.funds(demo)['funds']
    assert [r['name'] for r in rows[:2]] == ['Pershing Square', 'Synthetic Fund LLC'] and rows[0]['manager'] == 'Bill Ackman'
    assert not rows[2]['followed']
    found = funds.search(demo, 'bridgewater', sec=FakeSEC())
    assert [r['id'] for r in found] == ['0001350694', '0001600319']  # the known entry, then the other filer; no duplicate
    assert found[0]['manager'] and found[1]['name'] == 'Bridgewater Advisors Inc'
    assert funds.search(demo, 'buffett', sec=FakeSEC())[0]['name'] == 'Berkshire Hathaway'


def test_following_a_fund_turns_the_funds_source_on(demo):
    class Client:
        def submissions(self, ident):
            return {'name': 'SYNTHETIC FUND LLC', 'filings': {'recent': {'form': ['13F-HR']}}}
    service.save_settings(demo, {'sources': {'insiders': True, 'funds': False, 'congress': False}})
    service.follow(demo, 'funds', '777', client=Client())
    assert service.settings(demo)['sources']['funds'] is True


@pytest.mark.parametrize('raw,shown', [('APPLE INC', 'Apple Inc'), ('BANK AMER CORP', 'Bank Amer Corp'), ('STATE STR SPDR S&P 500 ETF T', 'State Str SPDR S&P 500 ETF T'),
                                       ('Netflix Inc.', 'Netflix Inc.'), ('BANK OF AMERICA', 'Bank of America')])
def test_title_case_for_sec_names(raw, shown):
    assert funds._title(raw) == shown
