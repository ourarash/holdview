"""Schwab and Vanguard downloads through the import dialog, with no column mapping."""
import pytest
from playwright.sync_api import expect

from tests.test_schwab_vanguard import SCHWAB, SCHWAB_HISTORY, VANGUARD

pytestmark = pytest.mark.e2e_browser


def files(page, *named):
    page.get_by_role('button', name='Import positions or PDFs', exact=True).click()
    page.locator('#csvFile').set_input_files([{'name': n, 'mimeType': 'text/csv', 'buffer': t.encode()} for n, t in named])


@pytest.mark.parametrize('app', [False], indirect=True)
def test_schwab_positions_and_history_choose_the_account(browser_page, app):
    page = browser_page
    files(page, ('All-Accounts-Positions-2026-12-18-101623.csv', SCHWAB), ('export.csv', SCHWAB_HISTORY))
    preview = page.locator('#importPreview')
    expect(preview).to_contain_text('Schwab positions')
    expect(preview).to_contain_text('4 holdings in 2 accounts')
    expect(page.get_by_label('Tax treatment for Roth Contributory IRA', exact=True)).to_have_value('IRA')
    expect(preview).to_contain_text('Each history file is one Schwab account.')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(preview.locator('.callout')).to_contain_text('Choose the Schwab account for export.csv')
    page.get_by_label('Account for export.csv', exact=True).select_option(label='Individual')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('Imported Schwab 4 holdings and 5 activity rows')
    accounts = {a['account']: a for a in app['store'].rows('accounts.csv')}
    assert accounts['Individual ...123']['transactions_from'] == '2026-11-03'


@pytest.mark.parametrize('app', [False], indirect=True)
def test_vanguard_one_file_brings_holdings_and_activity(browser_page, app):
    page = browser_page
    files(page, ('OfxDownload.csv', VANGUARD))
    preview = page.locator('#importPreview')
    expect(preview).to_contain_text('Vanguard positions')
    expect(preview).to_contain_text('no download date')
    expect(preview).to_contain_text('no cost basis')
    page.get_by_label('Tax treatment for 87654321', exact=True).select_option('IRA')
    page.get_by_label('Activity from, OfxDownload.csv', exact=True).fill('2026-09-01')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('Imported Vanguard 3 holdings and 3 activity rows (Sep 1, 2026 to')
    accounts = {a['account']: a for a in app['store'].rows('accounts.csv')}
    assert accounts['87654321']['account_type'] == 'IRA' and accounts['12345678']['transactions_from'] == '2026-09-01'


@pytest.mark.parametrize('app', [False], indirect=True)
def test_hsbc_holdings_lots_history_and_realized_in_one_go(browser_page, app):
    from tests.test_hsbc import HISTORY, HOLDINGS, LOTS, REALIZED
    page = browser_page
    files(page, ('Holdings.csv', HOLDINGS), ('UnrealizedGainLoss_12_18_2026.csv', LOTS), ('History.csv', HISTORY),
          ('RealizedGainLoss_12_18_2026.csv', REALIZED))
    preview = page.locator('#importPreview')
    expect(preview).to_contain_text('HSBC positions')
    expect(preview).to_contain_text('All holdings in ABC123456 · 4 lots across 3 holdings')
    expect(preview).to_contain_text('transferred in without basis')
    expect(preview).to_contain_text('Each history file is one HSBC account.')
    expect(preview).to_contain_text('Realized gain or loss for 1 sale')
    expect(preview).not_to_contain_text('undefined')
    page.get_by_label('Activity from, History.csv', exact=True).fill('2024-12-19')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('Imported HSBC 5 holdings and 4 tax lots and 4 activity rows')
    sale = next(r for r in app['store'].rows('transactions.csv') if r['action'] == 'sell')
    assert sale['realized_gain'] == '9731.37'
