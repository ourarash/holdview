"""Importing Fidelity's positions download from the import dialog, with no column mapping."""
import pytest
from playwright.sync_api import expect

from tests.test_fidelity import CLOSED, LOTS, Q3, Q4, SAMPLE

pytestmark = pytest.mark.e2e_browser


@pytest.mark.parametrize('app', [False], indirect=True)
def test_fidelity_positions_preview_account_types_and_import(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Import positions or PDFs', exact=True).click()
    page.locator('#csvFile').set_input_files({'name': 'Portfolio_Positions_Dec-18-2026.csv', 'mimeType': 'text/csv', 'buffer': SAMPLE.encode()})
    preview = page.locator('#importPreview')
    expect(preview).to_contain_text('4 holdings in 2 accounts')
    expect(page.locator('#fidelityAsOf')).to_have_value('2026-12-18')
    expect(page.get_by_label('Tax treatment for ROTH IRA', exact=True)).to_have_value('IRA')
    individual = page.get_by_label('Tax treatment for Individual', exact=True)
    expect(individual).to_have_value('taxable')
    expect(preview).to_contain_text('options and rows without a share count are not imported')
    individual.select_option('IRA')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('Imported Fidelity 4 holdings')
    accounts = {a['account']: a for a in app['store'].rows('accounts.csv')}
    assert accounts['Z11111111']['account_type'] == 'IRA' and accounts['Z11111111']['broker'] == 'Fidelity'
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(page.locator('.holdings-table')).to_contain_text('NVDA')
    expect(page.locator('.holdings-table')).to_contain_text('VTI')


@pytest.mark.parametrize('app', [False], indirect=True)
def test_fidelity_positions_and_tax_lots_import_together(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Import positions or PDFs', exact=True).click()
    page.locator('#csvFile').set_input_files([
        {'name': 'NVDA_Tax_Lots_Acct_1111_Dec-18-2026.csv', 'mimeType': 'text/csv', 'buffer': LOTS.encode()},
        {'name': 'Portfolio_Positions_Dec-18-2026.csv', 'mimeType': 'text/csv', 'buffer': SAMPLE.encode()}])
    expect(page.locator('.fidelity-lots')).to_contain_text('NVDA in Individual · 2 lots, 15 shares')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('Imported Fidelity 4 holdings and 2 tax lots')
    assert len(app['store'].snapshot()['lots']) == 2


@pytest.mark.parametrize('app', [False], indirect=True)
def test_fidelity_activity_and_closed_positions_import_with_coverage(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Import positions or PDFs', exact=True).click()
    files = [('Portfolio_Positions_Dec-18-2026.csv', SAMPLE), ('Accounts_History (2).csv', Q4), ('Accounts_History (1).csv', Q3),
             ('Portfolio_Positions_Dec-18-2026 (2).csv', CLOSED)]
    page.locator('#csvFile').set_input_files([{'name': n, 'mimeType': 'text/csv', 'buffer': t.encode()} for n, t in files])
    # Sorted by date, with Fidelity's quarter as the suggested coverage.
    expect(page.get_by_label('Activity from, Accounts_History (1).csv')).to_have_value('2026-07-01')
    expect(page.get_by_label('Activity to, Accounts_History (1).csv')).to_have_value('2026-09-30')
    expect(page.get_by_label('Activity to, Accounts_History (2).csv')).to_have_value('2026-12-18')
    expect(page.locator('#importPreview')).to_contain_text('Some rows repeat exactly')
    expect(page.locator('.fidelity-closed')).to_contain_text('NVDA 2026 · realized -$50.02')
    page.get_by_role('button', name='Import', exact=True).click()
    expect(page.locator('#toast, .toast').first).to_contain_text('7 activity rows (Jul 1, 2026 to Dec 18, 2026) and realized gains added to 1 sale')
    accounts = app['store'].rows('accounts.csv')
    assert {(a['transactions_from'], a['transactions_through']) for a in accounts} == {('2026-07-01', '2026-12-18')}
    sale = next(t for t in app['store'].rows('transactions.csv') if t['action'] == 'sell')
    assert sale['realized_gain'] == '-50.02'
