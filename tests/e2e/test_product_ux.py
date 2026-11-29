import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def test_cached_candles_do_not_wait_for_indicators_or_workspace_refresh(browser_page):
    page=browser_page;held=[];requests=[]
    page.route('**/api/signals/read',lambda route:held.append(route))
    page.on('request',lambda r:requests.append(r.url))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    assert not any(url.endswith('/api/state') for url in requests)
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','false')
    page.wait_for_function('document.querySelector("#chartMount canvas") !== null')
    for route in held:route.continue_()
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','true')
    before=len(requests)
    page.get_by_role('button',name='Explain Trend',exact=True).click()
    page.locator('#modalBody [data-signal-plot=trend]').click()
    expect(page.locator('#sma50')).to_be_checked()
    expect(page.locator('#sma200')).to_be_checked()
    assert len(requests)==before


def test_loading_message_is_selectable_and_panel_width_survives_reload(browser_page):
    page=browser_page;held=[]
    page.route('**/api/state',lambda route:held.append(route))
    page.reload(wait_until='domcontentloaded')
    message=page.get_by_role('status').filter(has_text='Opening your workspace')
    expect(message).to_be_visible()
    assert not message.evaluate('(el)=>!!el.closest("[inert]")')
    rect=message.bounding_box()
    page.mouse.move(rect['x']+20,rect['y']+rect['height']/2)
    page.mouse.down();page.mouse.move(rect['x']+260,rect['y']+rect['height']/2,steps=12);page.mouse.up()
    assert 'Opening' in page.evaluate('getSelection().toString()')
    for route in held:route.continue_()
    page.unroute('**/api/state')
    page.locator('#appShell:not([inert])').wait_for()
    handle=page.get_by_role('separator',name='Resize Files panel',exact=True)
    before=page.locator('.repo-sidebar').bounding_box()['width']
    handle.focus();handle.press('ArrowRight')
    expect(handle).to_have_attribute('aria-valuenow',str(round(before+20)))
    page.reload();page.locator('#appShell:not([inert])').wait_for()
    assert round(page.locator('.repo-sidebar').bounding_box()['width'])==round(before+20)


def test_home_leads_with_account_diagrams_and_ticker_requests_are_secondary(browser_page,app):
    page=browser_page
    expect(page.locator('#mainContent > .card').first).to_have_class('card snapshot-card')
    expect(page.get_by_role('region',name='Asset mix',exact=True)).to_be_visible()
    expect(page.get_by_role('region',name='Largest holdings',exact=True)).to_be_visible()
    assert 'Before you decide' not in page.locator('#mainContent').inner_text()
    page.get_by_role('button',name='NVDA',exact=True).first.click()
    expect(page.locator('.review-view > .card-header')).to_be_visible()
    expect(page.locator('.review-document-coverage')).not_to_have_attribute('open','')
    page.get_by_role('button',name='Chart & indicators',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
    assert page.locator('#chartMount').bounding_box()['y'] < 620
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.screenshot(path='/tmp/holdview-home-chart-desktop.png')
    page.get_by_role('button',name='Close agents',exact=True).click()
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth+1')
    page.screenshot(path='/tmp/holdview-chart-phone.png')
    page.goto(app['url']+'/#view=home')
    expect(page.get_by_role('region',name='Asset mix',exact=True)).to_be_visible()
    assert page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth+1')
    page.screenshot(path='/tmp/holdview-home-phone.png')
