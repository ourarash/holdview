"""Shared immediate account selection; every included account remains visible."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_today_account_picker_filters_snapshot_and_is_remembered(browser_page, app):
    page = browser_page
    bar = page.locator('.account-scope')
    expect(bar.locator('[data-hv-preset]')).to_have_text([
        'All accounts $76,240', 'Taxable $54,400', 'Retirement $21,840', 'Schwab $54,400', 'Merrill $21,840'], use_inner_text=True)
    expect(bar.locator('[data-selected-account]')).to_have_count(2)
    bar.locator('[data-hv-menu]').click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    menu.get_by_role('button', name='Show only Merrill Rollover IRA', exact=True).click()
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$21,840.00')
    expect(bar.locator('[data-selected-account]')).to_have_count(1)
    expect(menu.get_by_role('checkbox', name='Include Schwab Personal taxable', exact=True)).not_to_be_checked()
    menu.get_by_role('checkbox', name='Include Schwab Personal taxable', exact=True).check()
    expect(bar.locator('[data-selected-account]')).to_have_count(2)
    menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True).uncheck()
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$54,400.00')
    page.keyboard.press('Escape')
    expect(menu).to_be_hidden()
    page.reload()
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(page.locator('.card-subtitle').first).to_contain_text('Personal taxable')
    expect(page.locator('.holdings-table')).not_to_contain_text('MSFT')
    # Account buttons update immediately and remain available when excluded.
    account = page.get_by_role('button', name='Include Schwab Personal taxable', exact=True)
    account.click()
    expect(account).to_be_visible()
    expect(account).to_have_attribute('aria-pressed', 'false')
    expect(page.locator('.card-subtitle').first).to_contain_text('No accounts selected')
    page.get_by_role('button', name='Home', exact=False).first.click()
    expect(page.locator('.portfolio-movers')).to_contain_text('No accounts selected')
    page.wait_for_function("Math.abs(document.querySelector('.snapshot-card').getBoundingClientRect().height-document.querySelector('.portfolio-movers').getBoundingClientRect().height)<1")
    page.locator('.snapshot-card [data-hv-all]').click()
    expect(page.locator('[data-selected-account]')).to_have_count(2)


def test_person_filters_use_saved_names_on_both_pages(browser_page, app):
    state = app['api']('/api/state')['setup']
    for i, account in enumerate(state['accounts']):
        account['owner'] = ['Test Parent', 'Test Child'][i]
    app['api']('/api/setup', {'accounts': state['accounts'], 'confirm_accounts': True})
    page = browser_page
    page.reload()
    page.locator('.account-scope').get_by_role('button', name='Show Test Child’s accounts', exact=True).click()
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    selected_accounts = page.locator('[data-selected-account] .hv-chip-name')
    selected = selected_accounts.all_text_contents()
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(selected_accounts).to_have_text(selected)
    page.locator('[data-hv-menu]').press('ArrowDown')
    expect(page.get_by_role('searchbox', name='Find an account or broker')).to_be_focused()
    page.get_by_role('group', name='Include accounts', exact=True).get_by_role('button', name='Show Test Parent’s accounts', exact=True).click()
    expect(selected_accounts).not_to_have_text(selected)
    page.keyboard.press('Escape')
    page.get_by_role('button', name='Account names & owners', exact=True).click()
    dialog = page.locator('#settingsDialog')
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role('tab', name='Accounts', exact=True)).to_have_attribute('aria-selected', 'true')
    expect(dialog.get_by_role('heading', name='Settings', exact=True)).to_be_visible()
    expect(dialog.get_by_role('textbox', name='Owner name for Personal taxable', exact=True)).to_have_value('Test Parent')


def test_me_and_dependants_filters_use_saved_ownership(browser_page):
    page = browser_page
    bar = page.locator('.account-scope')
    mine = bar.get_by_role('button', name='Show my accounts', exact=True)
    dependants = bar.get_by_role('button', name='Show dependants’ accounts', exact=True)
    expect(mine).to_be_disabled()
    expect(dependants).to_be_disabled()
    page.get_by_role('button', name='Account names & owners', exact=True).click()
    dialog = page.locator('#settingsDialog')
    dialog.get_by_role('combobox', name='Ownership for Personal taxable', exact=True).select_option('me')
    dialog.get_by_role('combobox', name='Ownership for Rollover IRA', exact=True).select_option('dependants')
    dialog.get_by_role('button', name='Save changes', exact=True).click()
    expect(dialog.locator('#settingsSaveBtn')).to_have_text('Saved')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(mine).to_contain_text('$54,400')
    expect(dependants).to_contain_text('$21,840')
    mine.click()
    expect(mine).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$54,400.00')
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    dependants.press('Enter')
    expect(dependants).to_have_attribute('aria-pressed', 'true')
    expect(dependants).to_be_focused()
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$21,840.00')
    page.reload()
    expect(dependants).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(dependants).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.holdings-table')).not_to_contain_text('VTI')
    mine.click()
    expect(page.locator('.holdings-table')).not_to_contain_text('MSFT')


def test_arbitrary_subset_preserves_missing_prices_and_scoped_shares(browser_page, app):
    from holdview.imports import SCHEMAS
    from holdview.store import csv_text
    rows = [dict(zip(SCHEMAS['positions'][:9], ['Fidelity', 'Synthetic extra', 'taxable', '2026-11-27', 'NVDA', 'stock', '2', '148', '100'])),
            dict(zip(SCHEMAS['positions'][:9], ['Fidelity', 'Synthetic extra', 'taxable', '2026-11-27', 'UNKNOWN', 'stock', '1', '', '']))]
    app['api']('/api/import', {'kind': 'positions', 'content': csv_text(rows, SCHEMAS['positions'])})
    page = browser_page
    page.reload()
    # Reopening paints saved Today first; wait for this newly imported account
    # before choosing a subset from the refreshed account list.
    expect(page.locator('[data-hv-menu]')).to_contain_text('All 3 included')
    page.locator('[data-hv-menu]').click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    menu.get_by_role('button', name='None', exact=True).click()
    menu.get_by_role('checkbox', name='Include Fidelity Synthetic extra', exact=True).check()
    menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True).check()
    page.keyboard.press('Escape')
    expect(page.locator('[data-selected-account]')).to_have_count(2)
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('Unavailable')
    expect(page.locator('[data-hv-menu]')).to_contain_text('Known $')
    page.get_by_role('button', name='Portfolio', exact=True).click()
    nvda = page.locator('.holdings-table tbody tr').filter(has=page.get_by_role('button', name='NVDA', exact=True))
    expect(nvda.locator('td').nth(2)).to_have_text('62')
    expect(nvda.locator('td').nth(3)).to_have_text('$9,176.00')
    expect(page.locator('.holdings-table')).to_contain_text('UNKNOWN')
    expect(page.locator('.holdings-table')).not_to_contain_text('VTI')


def test_including_a_partial_broker_does_not_include_an_unrelated_account(browser_page, app):
    from holdview.imports import SCHEMAS
    from holdview.store import csv_text
    rows = [dict(zip(SCHEMAS['positions'][:9], [broker, account, 'taxable', '2026-11-27', 'VTI', 'etf', '1', '100', '80']))
            for broker, account in [('Schwab', 'Synthetic extra'), ('Fidelity', 'Synthetic other')]]
    app['api']('/api/import', {'kind': 'positions', 'content': csv_text(rows, SCHEMAS['positions'])})
    page = browser_page
    page.reload()
    expect(page.locator('[data-hv-menu]')).to_contain_text('All 4 included')
    page.locator('[data-hv-menu]').click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    menu.get_by_role('button', name='None', exact=True).click()
    menu.get_by_role('checkbox', name='Include Schwab Personal taxable', exact=True).check()
    menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True).check()
    menu.get_by_role('checkbox', name='Include all Schwab accounts', exact=True).check()
    expect(page.locator('[data-selected-account]')).to_have_count(3)
    expect(menu.get_by_role('checkbox', name='Include Fidelity Synthetic other', exact=True)).not_to_be_checked()

    # The broker checkbox changes its own accounts and reflects partial selections.
    broker = page.locator('.hv-selected-bar').get_by_role('checkbox', name='Include all Schwab accounts', exact=True)
    expect(broker).to_be_checked()
    broker.uncheck()
    expect(broker).to_be_focused()
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    expect(page.locator('.hv-selected-chip')).to_have_count(4)
    expect(menu.get_by_role('checkbox', name='Include all Schwab accounts', exact=True)).not_to_be_checked()
    expect(menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True)).to_be_checked()
    broker.press('Space')
    expect(broker).to_be_focused()
    expect(broker).to_be_checked()
    expect(page.locator('[data-selected-account]')).to_have_count(3)
    expect(menu.get_by_role('checkbox', name='Include all Schwab accounts', exact=True)).to_be_checked()
    expect(menu.get_by_role('checkbox', name='Include Fidelity Synthetic other', exact=True)).not_to_be_checked()
    page.get_by_role('button', name='Include Schwab Personal taxable', exact=True).click()
    expect(broker).to_have_js_property('indeterminate', True)
    expect(page.locator('[data-selected-account]')).to_have_count(2)
    broker.press('Space')
    expect(broker).to_be_checked()
    expect(broker).to_have_js_property('indeterminate', False)
    expect(page.locator('[data-selected-account]')).to_have_count(3)
    page.keyboard.press('Escape')
    page.get_by_role('button', name='Portfolio', exact=True).click()
    broker.uncheck()
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    expect(page.get_by_role('button', name='Include Merrill Rollover IRA', exact=True)).to_have_attribute('aria-pressed', 'true')
    expect(page.get_by_role('button', name='Include Fidelity Synthetic other', exact=True)).to_have_attribute('aria-pressed', 'false')
    page.reload()
    expect(broker).not_to_be_checked()
    expect(broker).to_have_js_property('indeterminate', False)


def test_account_buttons_stay_visible_and_included_section_is_collapsible(browser_page):
    page = browser_page
    bar = page.locator('.account-scope')
    details = bar.locator('.hv-selected-bar')
    summary = details.locator('summary')
    account = bar.get_by_role('button', name='Include Schwab Personal taxable', exact=True)
    expect(details).to_have_attribute('open', '')
    expect(bar.locator('.hv-selected-chip')).to_have_count(2)
    account.click()
    expect(account).to_have_attribute('aria-pressed', 'false')
    expect(account).to_be_focused()
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$21,840.00')
    account.press('Space')
    expect(account).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$76,240.00')

    summary.click()
    expect(details).not_to_have_attribute('open', '')
    expect(account).to_be_hidden()
    # Presets remain available and their rerender retains the collapsed section.
    bar.get_by_role('group', name='Account type', exact=True).get_by_role('button', name='Taxable $54,400', exact=True).click()
    expect(details).not_to_have_attribute('open', '')
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(details).not_to_have_attribute('open', '')
    summary.press('Enter')
    expect(details).to_have_attribute('open', '')
    expect(bar.locator('.hv-selected-chip')).to_have_count(2)
    expect(account).to_have_attribute('aria-pressed', 'true')
    expect(bar.get_by_role('button', name='Include Merrill Rollover IRA', exact=True)).to_have_attribute('aria-pressed', 'false')

    summary.click()
    expect(details).not_to_have_attribute('open', '')
    page.reload()
    expect(details).to_have_attribute('open', '')
    expect(account).to_have_attribute('aria-pressed', 'true')


def test_included_accounts_checkbox_selects_all_without_toggling_section(browser_page):
    page = browser_page
    bar = page.locator('.account-scope')
    details = bar.locator('.hv-selected-bar')
    master = bar.get_by_role('checkbox', name='Include all accounts', exact=True)
    expect(master).to_be_checked()
    master.uncheck()
    expect(page.locator('[data-selected-account]')).to_have_count(0)
    expect(details).to_have_attribute('open', '')
    expect(master).to_be_focused()
    master.press('Space')
    expect(page.locator('[data-selected-account]')).to_have_count(2)
    expect(details).to_have_attribute('open', '')
    bar.get_by_role('button', name='Include Schwab Personal taxable', exact=True).click()
    expect(master).to_have_js_property('indeterminate', True)
    details.locator('summary').click()
    expect(details).not_to_have_attribute('open', '')
    master.press('Space')
    expect(master).to_be_checked()
    expect(master).to_have_js_property('indeterminate', False)
    expect(page.locator('[data-selected-account]')).to_have_count(2)
    expect(details).not_to_have_attribute('open', '')
    bar.locator('[data-hv-menu]').click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    menu.get_by_role('button', name='None', exact=True).click()
    expect(master).not_to_be_checked()
    expect(master).to_have_js_property('indeterminate', False)
    menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True).check()
    expect(master).to_have_js_property('indeterminate', True)
    page.keyboard.press('Escape')
    page.reload()
    expect(master).to_have_js_property('indeterminate', True)
