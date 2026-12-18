"""The account picker on Today and Portfolio: one-tap groups, a tile per account, shared and remembered."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_today_account_picker_filters_snapshot_and_is_remembered(browser_page, app):
    page = browser_page
    bar = page.locator('.account-scope')
    expect(bar.locator('.scope-pill')).to_have_text([
        'All accounts $76,240', 'Taxable $54,400', 'Retirement $21,840', 'Schwab $54,400', 'Merrill $21,840'], use_inner_text=True)
    ira = bar.locator('.account-tile', has_text='Rollover IRA')
    expect(ira).to_contain_text('Rollover IRA · Retirement')
    ira.click()
    expect(ira).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.snapshot-card .card-subtitle')).to_contain_text('Merrill · Rollover IRA · 2 holdings · 1 account')
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$21,840.00')
    # A group fades the accounts outside it.
    bar.locator('.scope-pill[data-account-scope=taxable]').click()
    expect(bar.locator('.account-tile.is-outside')).to_have_count(1)
    expect(bar.locator('.account-tile.is-outside')).to_contain_text('Rollover IRA')
    # Remembered across a reload, and shared with Portfolio.
    page.reload()
    expect(page.locator('.scope-pill[data-account-scope=taxable]')).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(page.locator('.card-subtitle').first).to_contain_text('Taxable accounts')
    expect(page.locator('.holdings-table')).not_to_contain_text('MSFT')
    # Collapsing the list keeps a chosen account visible as its own pill.
    page.locator('.account-tile', has_text='Personal taxable').click()
    page.get_by_role('button', name='Hide accounts', exact=True).click()
    expect(page.locator('.account-tile')).to_have_count(0)
    expect(page.locator('.scope-pill.active')).to_contain_text('Personal taxable')
    page.get_by_role('button', name='All 2 accounts', exact=True).click()
    page.get_by_role('button', name='Rename accounts', exact=True).click()
    expect(page.locator('dialog .setup-rename')).to_have_attribute('open', '')
