"""The broker refresh plan: what still needs downloading, from what Holdview already has. Synthetic files only."""
from datetime import date

from holdview.broker_refresh import refresh_plan
from holdview.imports import import_csv
from holdview.schwab_awards import xlsx_to_csv
from holdview.store import Store
from tests.test_schwab_vanguard import AWARD_HISTORY, AWARDS, LOT_DETAILS, SCHWAB, SCHWAB_HISTORY, _xlsx

LOT_AAPL = LOT_DETAILS.replace('ACME', 'AAPL').replace('"2","$15.00"', '"10","$15.00"').replace(
    '"03/02/2026","1","$15.00","$12.50","$15.00","$12.50","$2.50","20%","Short Term"\n', '')


def kinds(plan):
    return [(s['broker'], s['kind'], s.get('ticker', ''), s.get('start', ''), s.get('end', '')) for s in plan['steps']]


def schwab_store(tmp_path):
    store = Store(tmp_path)
    import_csv(store, {'content': SCHWAB, 'filename': 'All-Accounts-Positions-2026-12-18-101623.csv'})
    for account in ('Individual ...123', 'Roth Contributory IRA ...456'):
        import_csv(store, {'content': SCHWAB_HISTORY if account.startswith('Ind') else SCHWAB_HISTORY.split('\n')[0] + '\n',
                           'filename': 'export.csv',
                           'metadata': {'account': account, 'coverage_start': '2026-01-01', 'coverage_end': '2026-12-18'}})
    return store


def test_a_fresh_import_needs_only_the_missing_lots(tmp_path):
    store = schwab_store(tmp_path)
    plan = refresh_plan(store, date(2026, 12, 18))
    # Positions and history are from today; the taxable AAPL and SCHD have no lots yet, and IRA lots aren't needed.
    assert kinds(plan) == [('Schwab', 'lots', 'AAPL', '', ''), ('Schwab', 'lots', 'SCHD', '', '')]
    assert plan['up_to_date'] == {'Schwab': False}


def test_matching_lots_drop_out_and_later_days_ask_only_for_what_is_new(tmp_path):
    store = schwab_store(tmp_path)
    import_csv(store, {'content': LOT_AAPL.replace('...123', '...123'), 'filename': 'Lot-Details.csv'})
    assert [s['ticker'] for s in refresh_plan(store, date(2026, 12, 18))['steps']] == ['SCHD']
    later = refresh_plan(store, date(2027, 1, 8))
    assert ('Schwab', 'activity', '', '2026-12-19', '2027-01-08') in kinds(later)
    assert sum(s['kind'] == 'positions' for s in later['steps']) == 2  # One file per Schwab account.


def test_award_details_are_needed_again_only_after_a_vest_or_sale(tmp_path):
    store = Store(tmp_path)
    text, name = xlsx_to_csv(_xlsx(AWARDS)), 'EquityAwardsCenter_EquityDetails_2026121810187.csv'
    import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'positions'}})
    import_csv(store, {'content': text, 'filename': name, 'metadata': {'part': 'lots'}})
    history = AWARD_HISTORY.replace('"12/14/2026","Dividend"', '"12/14/2025","Dividend"')
    import_csv(store, {'content': history, 'filename': 'EquityAwardsCenter_Transactions_20261218185825.csv',
                       'metadata': {'part': 'activity', 'account': 'Equity Awards', 'coverage_start': '2022-12-18', 'coverage_end': '2026-12-18'}})
    assert refresh_plan(store, date(2026, 12, 18))['steps'] == []
    # A vest after the lots were exported means the Equity Details export is out of date.
    vest = '"12/20/2026","Deposit","ACME","RS","3","","","","","","","","","","","","","","","","","","","","",""\n' \
           '"","","","","","","","","01/10/2023","A100","12/20/2026","$90.00","","","","","","","","","","","","","",""\n'
    later = AWARD_HISTORY.split('\n')[0] + '\n' + vest
    import_csv(store, {'content': later, 'filename': 'EquityAwardsCenter_Transactions_20261222120000.csv',
                       'metadata': {'part': 'activity', 'account': 'Equity Awards', 'coverage_start': '2026-12-19', 'coverage_end': '2026-12-22'}})
    steps = refresh_plan(store, date(2026, 12, 22))['steps']
    assert [s['kind'] for s in steps if s['kind'].startswith('award')] == ['award-details']
    assert not steps[-1].get('cash_only')


def test_an_empty_history_download_still_covers_its_period(tmp_path):
    store = schwab_store(tmp_path)
    empty = SCHWAB_HISTORY.split('\n')[0] + '\n'
    meta = {'account': 'Individual ...123', 'coverage_start': '2026-12-19', 'coverage_end': '2027-01-08'}
    assert import_csv(store, {'content': empty, 'filename': 'export.csv', 'metadata': meta})['rows'] == 0
    account = next(a for a in store.rows('accounts.csv') if a['account'] == 'Individual ...123')
    assert account['transactions_through'] == '2027-01-08'
    # The same empty file for the next period is a new import, not a duplicate.
    nxt = {**meta, 'coverage_start': '2027-01-09', 'coverage_end': '2027-01-20'}
    assert not import_csv(store, {'content': empty, 'filename': 'export.csv', 'metadata': nxt})['duplicate']
    # Without stated dates an empty file is still refused.
    import pytest
    with pytest.raises(ValueError, match='no rows'):
        import_csv(store, {'content': empty, 'filename': 'export.csv', 'metadata': {'account': 'Individual ...123'}})


def test_the_import_helper_sends_dated_activity_and_spreadsheet_lots(monkeypatch, tmp_path, capsys):
    import importlib.util
    import json
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('holdview_import', Path(__file__).parents[1] / 'scripts/holdview_import.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    sent = []
    monkeypatch.setattr(helper, 'call', lambda path, body=None: sent.append((path, body)) or ({'content': 'a,b\n'} if path.endswith('xlsx') else {'rows': 1}))
    history = tmp_path / 'Individual_XXX123_Transactions_20270108-090000.csv'
    history.write_text(SCHWAB_HISTORY)
    assert helper.main(['activity', str(history), '--start', '2026-12-19', '--end', '2027-01-08']) == 0
    assert sent[-1][1]['metadata'] == {'part': 'activity', 'coverage_start': '2026-12-19', 'coverage_end': '2027-01-08'}
    book = tmp_path / 'EquityAwardsCenter_EquityDetails_20270108.xlsx'
    book.write_bytes(b'not really a workbook')
    assert helper.main(['lots', str(book)]) == 0
    assert [p for p, _ in sent[-2:]] == ['/api/import/xlsx', '/api/import']
    assert sent[-1][1]['metadata'] == {'part': 'lots'} and sent[-1][1]['filename'].endswith('.csv')
    assert json.loads(capsys.readouterr().out.splitlines()[-1])['rows'] == 1


def test_vanguard_and_hsbc_join_the_plan_and_basisless_shares_never_ask_for_lots(tmp_path):
    from tests.test_hsbc import HISTORY as HSBC_HISTORY, HOLDINGS as HSBC_HOLDINGS, LOTS as HSBC_LOTS
    from tests.test_schwab_vanguard import VANGUARD_PLAN
    store = Store(tmp_path)
    import_csv(store, {'content': VANGUARD_PLAN, 'filename': 'OfxDownload.csv', 'metadata': {'part': 'positions', 'as_of': '2026-12-18'}})
    import_csv(store, {'content': VANGUARD_PLAN, 'filename': 'OfxDownload.csv',
                       'metadata': {'part': 'activity', 'coverage_start': '2026-06-20', 'coverage_end': '2026-12-18'}})
    import_csv(store, {'content': HSBC_HOLDINGS, 'filename': 'Holdings.csv'})
    import_csv(store, {'content': HSBC_LOTS, 'filename': 'UnrealizedGainLoss_12_18_2026.csv'})
    import_csv(store, {'content': HSBC_HISTORY.replace('46332', '46373'), 'filename': 'History.csv',
                       'metadata': {'part': 'activity', 'coverage_start': '2024-12-19', 'coverage_end': '2026-12-18'}})
    plan = refresh_plan(store, date(2026, 12, 18))
    # VTTSX has shares with no basis (no lots possible), so only the sale without a gain is left to fetch.
    assert [(s['broker'], s['kind']) for s in plan['steps']] == [('HSBC', 'closed')]
    later = refresh_plan(store, date(2027, 1, 8))
    assert [(s['broker'], s['kind'], s.get('start', '')) for s in later['steps'] if s['kind'] != 'closed'] == [
        ('Vanguard', 'positions', ''), ('Vanguard', 'activity', '2026-12-19'), ('HSBC', 'positions', ''), ('HSBC', 'activity', '2026-12-19')]
