from datetime import timedelta

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_pretrade_uses_upcoming_vests_you_enter(browser_page, app):
    page = browser_page
    page.evaluate("document.body.insertAdjacentHTML('beforeend', '<button id=\"openPretrade\" data-action=\"pretrade\" data-symbol=\"NVDA\">x</button>')")
    page.locator('#openPretrade').dispatch_event('click')
    form = page.locator('#pretradeForm')
    form.locator('[name="account_key"]').select_option(value='["Schwab","Personal taxable"]')
    form.locator('#pretradePlanned summary').click()
    form.get_by_role('button', name='Add date').click()
    expect(page.locator('#plannedError')).to_contain_text('date first')
    soon = (app['store'].today() + timedelta(days=10)).isoformat()
    page.locator('#plannedDate').fill(soon)
    form.get_by_role('button', name='Add date').click()
    expect(page.locator('#plannedList')).to_contain_text(f'RSU vest · {soon}')
    form.locator('[name="shares"]').fill('5')
    form.locator('[name="price"]').fill('1')
    form.locator('[data-lot]').first.fill('5')
    form.get_by_role('button', name='Calculate before / after').click()
    expect(page.locator('#pretradeResult .callout')).to_contain_text(f'RSU vest on {soon}')
    page.locator('[data-planned-remove]').click()
    page.get_by_role('button', name='Confirm remove').click()
    expect(page.locator('#plannedList')).to_contain_text('None entered for NVDA')
    assert app['store'].rows('planned-acquisitions.csv') == []
