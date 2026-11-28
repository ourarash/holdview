import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_rule_action_explains_concentration_and_sale_checks(browser_page):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    row = page.locator('.holdings-table tr').filter(has=page.get_by_role('button', name='NVDA', exact=True))
    expect(row.get_by_role('button', name='Consider trim', exact=True)).to_be_visible()
    row.get_by_role('button', name='Explain action for NVDA', exact=True).click()
    expect(page.get_by_role('heading', name='NVDA · Consider trim', exact=True)).to_be_visible()
    expect(page.locator('#modalBody')).to_contain_text('exceeds your 15% cap')
    expect(page.locator('#modalBody')).to_contain_text('Tax and execution context')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    row.get_by_role('button', name='NVDA', exact=True).click()
    expect(page.locator('.ticker-title-line').get_by_role('button', name='Consider trim', exact=True)).to_be_visible()
    expect(page.get_by_label('Before a sale', exact=True)).to_be_visible()
