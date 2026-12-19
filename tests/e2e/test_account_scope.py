"""Shared immediate account selection; every included account remains visible."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_today_account_picker_filters_snapshot_and_is_remembered(browser_page, app):
    page = browser_page
    bar = page.locator('.account-scope')
    expect(bar.locator('.scope-pill')).to_have_text([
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
    # The visible chip excludes its account immediately, with no Apply step.
    page.get_by_role('button', name='Exclude Schwab Personal taxable', exact=True).click()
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
    selected = page.locator('.hv-selected-chips').inner_text()
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(page.locator('.hv-selected-chips')).to_have_text(selected, use_inner_text=True)
    page.locator('[data-hv-menu]').press('ArrowDown')
    expect(page.get_by_role('searchbox', name='Find an account or broker')).to_be_focused()
    page.get_by_role('group', name='Include accounts', exact=True).get_by_role('button', name='Show Test Parent’s accounts', exact=True).click()
    expect(page.locator('.hv-selected-chips')).not_to_have_text(selected, use_inner_text=True)
    page.keyboard.press('Escape')
    page.get_by_role('button', name='Account names & owners', exact=True).click()
    expect(page.locator('#mainContent .setup-rename')).to_have_attribute('open', '')
    expect(page.get_by_role('dialog')).not_to_be_visible()
    expect(page.get_by_role('heading', name='Settings', exact=True)).to_be_visible()
    expect(page.get_by_role('textbox', name='Owner name for Personal taxable', exact=True)).to_have_value('Test Parent')


def test_arbitrary_subset_preserves_missing_prices_and_scoped_shares(browser_page, app):
    from holdview.imports import SCHEMAS
    from holdview.store import csv_text
    rows = [dict(zip(SCHEMAS['positions'][:9], ['Fidelity', 'Synthetic extra', 'taxable', '2026-11-27', 'NVDA', 'stock', '2', '148', '100'])),
            dict(zip(SCHEMAS['positions'][:9], ['Fidelity', 'Synthetic extra', 'taxable', '2026-11-27', 'UNKNOWN', 'stock', '1', '', '']))]
    app['api']('/api/import', {'kind': 'positions', 'content': csv_text(rows, SCHEMAS['positions'])})
    page = browser_page
    page.reload()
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
    page.locator('[data-hv-menu]').click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    menu.get_by_role('button', name='None', exact=True).click()
    menu.get_by_role('checkbox', name='Include Schwab Personal taxable', exact=True).check()
    menu.get_by_role('checkbox', name='Include Merrill Rollover IRA', exact=True).check()
    menu.get_by_role('checkbox', name='Include all Schwab accounts', exact=True).check()
    expect(page.locator('[data-selected-account]')).to_have_count(3)
    expect(menu.get_by_role('checkbox', name='Include Fidelity Synthetic other', exact=True)).not_to_be_checked()
