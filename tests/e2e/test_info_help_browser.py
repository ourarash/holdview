import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def test_info_buttons_explain_on_click_without_hover_tooltips(browser_page):
    page=browser_page
    freshness=page.locator('.freshness-pill:visible').first
    expect(freshness).to_be_visible()
    assert freshness.get_attribute('title') is None
    freshness.click()
    expect(page.get_by_role('dialog')).to_be_visible()
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.get_by_label('Trend gauge',exact=True)).to_be_visible()
    expect(page.locator('.signal-info[title], .signal-input [title], .dial-button[title], .trend-dial title')).to_have_count(0)
    expect(page.locator('[role=tooltip]')).to_have_count(0)
    page.get_by_label('Trend gauge',exact=True).get_by_role('button',name='Explain Momentum',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('MACD = EMA')
