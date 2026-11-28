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


def test_ask_about_signal_attaches_an_immutable_snapshot_to_group(browser_page, app):
    import json
    import re
    page=browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='Open trend chart for NVDA', exact=True).click()
    expect(page.get_by_label('Trend gauge', exact=True)).to_be_visible()
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    page.get_by_role('tab', name='Group', exact=True).click()
    page.get_by_label('Trend gauge', exact=True).get_by_role('button', name='Ask about this signal', exact=True).click()
    expect(page.locator('#groupInput')).to_have_value(re.compile('Do you agree with this signal for NVDA'))
    expect(page.locator('#agentContexts')).to_contain_text('NVDA · 1d signal')
    page.get_by_role('button', name=re.compile('Participants')).click()
    page.get_by_role('dialog', name='Group participants', exact=True).get_by_label('Participant 2 agent', exact=True).select_option('codex')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/jobs')) as sent:
        page.locator('#groupInput').press('Enter')
    attachment=next(a for a in sent.value.post_data_json['attachments'] if a.get('kind')=='signal')
    expect(page.locator('#groupBody .markdown').filter(has_text='No trade was placed')).to_have_count(3,timeout=15000)
    captures=app['store'].rows('signals/captures.csv')
    assert captures[0]['path']==attachment['path']
    contexts=list(app['workspace'].glob('reviews/evidence-*.md'))
    body=contexts[-1].read_text().split('```json\n',1)[1]
    frozen=json.JSONDecoder().raw_decode(body)[0]
    assert frozen['signals'][0]['capture_path']==attachment['path']
    assert frozen['signals'][0]['metrics']['rsi']
