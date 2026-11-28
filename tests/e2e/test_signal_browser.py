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


def test_gauge_uses_shared_chart_math_explains_inputs_and_preserves_settings(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    row = page.locator('.holdings-table tr').filter(has=page.get_by_role('button', name='NVDA', exact=True))
    row.get_by_role('button', name='Open trend chart for NVDA', exact=True).click()
    gauge = page.get_by_label('Trend gauge', exact=True)
    expect(gauge).to_contain_text('of 3 directional groups')
    expect(gauge).to_contain_text('closed candle')
    gauge.get_by_role('button', name='Explain Momentum', exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('MACD = EMA')
    page.locator('#modalBody [data-signal-plot=momentum]').click()
    expect(page.get_by_label('Indicator pane', exact=True)).to_have_value('macd')
    page.get_by_role('button', name='Signal settings', exact=True).click()
    page.locator('#signalSettingsForm input[name=weight_trend]').fill('2')
    page.get_by_role('button', name='Save signal settings', exact=True).click()
    expect(page.get_by_label('Trend gauge', exact=True)).to_be_visible()
    page.reload()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.get_by_role('button', name='Signal settings', exact=True).click()
    expect(page.locator('#signalSettingsForm input[name=weight_trend]')).to_have_value('2')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    saved = app['store'].rows('signals/readings.csv')
    assert any(r['ticker']=='NVDA' and r['interval']=='1d' for r in saved)
    assert len({r['config_hash'] for r in saved if r['ticker']=='NVDA'}) >= 2

