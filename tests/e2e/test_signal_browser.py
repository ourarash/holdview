import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_rule_action_explains_concentration_and_sale_checks(browser_page):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    row = page.locator('.holdings-table tr').filter(has=page.get_by_role('button', name='NVDA', exact=True))
    expect(row.get_by_role('button', name='Holdview suggests: Consider trim', exact=True)).to_be_visible()
    row.get_by_role('button', name='Explain action for NVDA', exact=True).click()
    expect(page.get_by_role('heading', name='NVDA · Holdview suggests: Consider trim', exact=True)).to_be_visible()
    expect(page.locator('#modalBody')).to_contain_text('exceeds your 15% cap')
    expect(page.locator('#modalBody')).to_contain_text('Tax and execution context')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    row.get_by_role('button', name='NVDA', exact=True).click()
    expect(page.locator('.ticker-meta-line').get_by_role('button', name='Holdview suggests: Consider trim', exact=True)).to_be_visible()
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
    expect(page.locator('#modalBody')).to_contain_text('momentum line')
    page.locator('#modalBody [data-signal-plot=momentum]').click()
    expect(page.get_by_label('Indicator pane', exact=True)).to_have_value('macd')
    page.get_by_role('button', name='Signal settings', exact=True).click()
    page.locator('#signalSettingsForm input[name=weight_trend]').fill('2')
    page.get_by_role('button', name='Save signal settings', exact=True).click()
    expect(page.get_by_label('Trend gauge', exact=True)).to_be_visible()
    page.reload()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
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


def test_indicator_library_plots_exact_modules_without_changing_votes(browser_page, app):
    page=browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='Open trend chart for NVDA', exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
    before=app['store'].path('signals/preferences.json').read_text()
    page.locator('.indicator-settings > summary').click()
    page.locator('#ichimoku').check()
    page.get_by_role('button',name='Close studies',exact=True).click()
    expect(page.get_by_label('Ichimoku cloud; projected by candle index, without invented future dates',exact=True)).to_be_visible()
    page.locator('.indicator-settings > summary').click()
    page.get_by_role('button',name='Explain Ichimoku cloud',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Chikou')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    if page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_label('Indicator pane',exact=True).select_option('adx')
    expect(page.locator('#studyStatus')).to_be_empty()
    if page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_role('button',name='Explain selected pane',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('not confidence')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.locator('.indicator-settings > summary').click()
    page.locator('#vwap').check()
    page.get_by_role('button',name='Close studies',exact=True).click()
    expect(page.locator('#studyStatus')).to_contain_text('needs intraday candles')
    assert app['store'].path('signals/preferences.json').read_text()==before
    # Turning on a gauge module is explicit and distinct from drawing it.
    page.get_by_role('button',name='Signal settings',exact=True).click()
    page.locator('#signalSettingsForm summary').filter(has_text='Indicators and periods').click()
    page.locator('#signalSettingsForm input[value=atr]').check()
    page.get_by_role('button',name='Save signal settings',exact=True).click()
    expect(page.get_by_label('Trend gauge',exact=True)).to_be_visible()
    page.locator('.signal-modules summary').click()
    page.locator('.signal-modules').get_by_role('button',name='Average true range',exact=True).click()
    expect(page.get_by_label('Indicator pane',exact=True)).to_have_value('atr')
    expect(page.locator('#studyStatus')).to_contain_text('VWAP unavailable')


def test_action_details_show_source_and_review_freshness(browser_page, app):
    from holdview.store import digest, markdown_record, now
    from holdview.file_catalog import input_signature
    store=app['store']
    store.write('sources/synthetic-event.md','# Source\nA synthetic guidance change.')
    brief=store.path('briefs/NVDA.md')
    store.write('reviews/review-NVDA-actions.md',markdown_record({
        'kind':'review','ticker':'NVDA','created':now(),'snapshot':store.snapshot()['id'],
        'inputs_signature':input_signature(store,'NVDA'),'brief_hash':digest(brief.read_text() if brief.exists() else ''),
        'action_assessment':{'verdict':'Hold','reason':'Wait for the next report.','agreement':'Pass verdicts differ'},
        'action_events':[{'date':'2026-01-01','kind':'fact','reason':'A synthetic guidance change.',
                          'source':'sources/synthetic-event.md','source_hash':digest(store.path('sources/synthetic-event.md').read_bytes())}]
    },'# Review\nWait for the next report.'))
    page=browser_page
    page.reload()
    page.get_by_role('button',name='Portfolio',exact=True).click()
    row=page.locator('.holdings-table tr').filter(has=page.get_by_role('button',name='NVDA',exact=True))
    row.get_by_role('button',name='Explain action for NVDA',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Latest review')
    expect(page.locator('#modalBody')).to_contain_text('Pass verdicts differ')
    # The concentration rule remains dominant even with a Hold reviewer verdict.
    expect(page.locator('#modalBody')).to_contain_text('exceeds your 15% cap')
