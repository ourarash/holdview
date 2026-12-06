import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def test_daily_update_leaves_cached_dashboard_visible_and_progress_is_inspectable(browser_page,app):
    page=browser_page;starts=[];polls=[]
    running={'id':'daily-test','status':'running','day':'2026-11-30','phase':'prices','stage':'Checking latest available market prices…','timezone':'America/Los_Angeles'}
    def start(route):
        starts.append({'body':route.request.post_data_json,'cached_visible':page.locator('.snapshot-card').count()>0})
        route.fulfill(json=running)
    page.route('**/api/refresh/start',start)
    page.route('**/api/refresh/status',lambda route:polls.append(route))
    page.reload()
    expect(page.get_by_role('region',name='Asset mix',exact=True)).to_be_visible()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Checking latest available market prices')
    expect(page.locator('#modal')).not_to_be_visible()
    assert starts==[{'body':{'force':False},'cached_visible':True}]
    page.get_by_role('button',name='View refresh progress',exact=True).click()
    expect(page.locator('#modalTitle')).to_have_text('Prices and filings')
    expect(page.locator('#modalBody')).to_contain_text('Saved data stays visible')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.wait_for_function('document.querySelector("#refreshDataButton").getAttribute("aria-busy")==="true"')
    page.wait_for_timeout(1700)
    assert polls
    done={**running,'status':'complete','finished_at':'2026-11-30T17:05:00+00:00','tickers':{'NVDA':{'prices':'updated','filings':'updated'}}}
    for route in polls:route.fulfill(json=done)
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Prices and filings checked')
    expect(page.get_by_role('button',name='Refresh prices and filings',exact=True)).to_be_visible()


def test_manual_refresh_opens_progress_and_keeps_partial_results_visible_for_retry(browser_page):
    page=browser_page;manual=[]
    def start(route):
        force=route.request.post_data_json['force']
        if not force:return route.fulfill(json={'status':'disabled','stage':'Demo workspace uses saved data.'})
        manual.append(1)
        route.fulfill(json={'id':'manual-'+str(len(manual)),'status':'partial' if len(manual)==1 else 'complete','finished_at':'2026-11-30T17:05:00+00:00','timezone':'America/Los_Angeles','summary':{'sec_contact_needed':True},'tickers':{'NVDA':{'prices':'error' if len(manual)==1 else 'updated','price_error':'Provider unavailable' if len(manual)==1 else '', 'filings':'skipped: set SEC contact to fetch filings and sectors'}}})
    page.route('**/api/refresh/start',start)
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('SEC filings skipped (optional)')
    expect(page.locator('#modal')).to_be_visible()
    expect(page.locator('.refresh-progress-caption')).to_contain_text('1 source unavailable')
    expect(page.get_by_role('progressbar',name='Refresh finished',exact=True)).to_be_in_viewport()
    expect(page.locator('#modalBody')).to_contain_text('Provider unavailable')
    expect(page.locator('#modalBody')).to_contain_text('Optional filing checks were skipped')
    expect(page.get_by_role('button',name='Enable filing checks (optional)',exact=True)).to_be_visible()
    page.get_by_role('button',name='Retry refresh',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Checked successfully')
    assert len(manual)==2


def test_refresh_control_and_status_fit_phone_width(browser_page):
    page=browser_page;page.set_viewport_size({'width':390,'height':844})
    page.route('**/api/refresh/start',lambda route:route.fulfill(json={'status':'complete','id':'phone-test','finished_at':'2026-11-30T17:05:00+00:00','timezone':'America/Los_Angeles'}))
    page.reload()
    expect(page.get_by_role('button',name='Refresh prices and filings',exact=True)).to_be_in_viewport()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Prices and filings checked')
    assert page.locator('body').evaluate('(el)=>el.scrollWidth<=innerWidth+1')
    page.screenshot(path='/tmp/holdview-daily-refresh-phone.png')


def test_filing_progress_uses_actual_counts_and_shows_completion(browser_page):
    page=browser_page
    value={'id':'filing-progress','status':'running','phase':'filings','stage':'Checking SEC filings · TEST · 4 of 8','completed':3,'total':8,'timezone':'America/Los_Angeles'}
    page.route('**/api/refresh/start',lambda route:route.fulfill(json=value))
    page.route('**/api/refresh/status',lambda route:route.fulfill(json={**value,'status':'complete','finished_at':'2026-11-30T17:05:00+00:00'}))
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    bar=page.get_by_role('progressbar',name='Refresh progress',exact=True)
    expect(bar).to_have_attribute('max','8')
    expect(bar).to_have_attribute('value','3')
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Refresh complete',timeout=5000)
    expect(bar).to_have_count(0)


def test_old_server_response_is_explained_without_an_unknown_action_banner(browser_page):
    page=browser_page
    page.route('**/api/refresh/start',lambda route:route.fulfill(status=404,json={'error':'Unknown action'}))
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Reload the page to enable the new refresh service')
    expect(page.locator('#notice')).to_be_empty()
    expect(page.locator('.snapshot-card')).to_be_visible()


def test_chart_data_stays_open_when_background_calculations_finish(browser_page):
    page=browser_page;held=[]
    page.route('**/api/signals/read',lambda route:held.append(route))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.locator('#chartDataDetails summary').click()
    expect(page.locator('#chartDataDetails')).to_have_attribute('open','')
    page.wait_for_timeout(200)
    assert held
    for route in held:route.continue_()
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','true')
    expect(page.locator('#chartDataDetails')).to_have_attribute('open','')
    expect(page.get_by_role('button',name='Download chart CSV',exact=True)).to_be_visible()


def test_top_refresh_control_opens_a_large_visible_progress_bar(browser_page):
    page=browser_page
    value={'id':'below-fold','status':'running','phase':'prices','stage':'Checking available prices…'}
    page.route('**/api/refresh/start',lambda route:route.fulfill(json=value))
    page.route('**/api/refresh/status',lambda route:route.fulfill(json=value))
    refresh=page.get_by_role('button',name='Refresh prices and filings',exact=True)
    expect(refresh).to_be_in_viewport()
    expect(page.get_by_role('button',name='Refresh all',exact=True)).to_have_count(0)
    refresh.click()
    bar=page.get_by_role('progressbar',name='Refresh progress',exact=True)
    expect(bar).to_be_in_viewport()
    rect=bar.bounding_box()
    assert rect['height']>=10 and rect['width']>=400
    expect(page.locator('#modalBody')).to_contain_text('Checking available prices')
    page.screenshot(path='/tmp/holdview-visible-refresh-desktop.png')


def test_manual_progress_is_visible_on_phone(browser_page):
    page=browser_page;page.set_viewport_size({'width':390,'height':844})
    value={'id':'phone-progress','status':'running','phase':'prices','stage':'Checking available prices…'}
    page.route('**/api/refresh/start',lambda route:route.fulfill(json=value))
    page.route('**/api/refresh/status',lambda route:route.fulfill(json=value))
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    bar=page.get_by_role('progressbar',name='Refresh progress',exact=True)
    expect(bar).to_be_in_viewport()
    assert bar.bounding_box()['height']>=10
    assert page.locator('#modal').evaluate('(el)=>el.scrollWidth<=el.clientWidth+1')
    page.screenshot(path='/tmp/holdview-visible-refresh-phone.png')


def test_manual_click_during_daily_check_still_requests_a_fresh_run(browser_page):
    page=browser_page;auto=[];requests=[]
    value={'id':'new-manual','status':'running','phase':'prices','stage':'Checking fresh prices…'}
    def start(route):
        force=route.request.post_data_json['force'];requests.append(force)
        if force:route.fulfill(json=value)
        else:auto.append(route)
    page.route('**/api/refresh/start',start)
    page.route('**/api/refresh/status',lambda route:route.fulfill(json=value))
    page.reload()
    expect(page.get_by_role('button',name='View refresh progress',exact=True)).to_be_visible()
    page.get_by_role('button',name='View refresh progress',exact=True).click()
    expect(page.get_by_role('progressbar',name='Refresh progress',exact=True)).to_be_in_viewport()
    assert auto
    auto[0].fulfill(json={'id':'old-daily-check','status':'complete','finished_at':'2026-11-30T17:05:00+00:00'})
    expect(page.locator('#modalBody')).to_contain_text('Checking fresh prices')
    assert requests==[False,True]


def test_optional_filings_and_import_without_active_ticker_are_skips_not_errors(browser_page):
    page=browser_page
    value={'id':'optional-checks','status':'complete','finished_at':'2026-12-01T17:05:00+00:00',
           'summary':{'prices_updated':41,'filings_updated':0,'prices_skipped':1,'tickers_with_errors':0,'sec_contact_needed':True},
           'tickers':{'33813J106':{'name':'FISKER INC','prices':'skipped','price_skip_reason':'no_active_ticker',
                                  'price_note':'No active ticker was supplied in the import. The imported holding and value are preserved.',
                                  'filings':'skipped: no active ticker in import'}}}
    page.route('**/api/refresh/start',lambda route:route.fulfill(json=value))
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    expect(page.locator('.refresh-progress-caption')).to_contain_text('Refresh complete')
    expect(page.locator('#modalBody')).not_to_contain_text('source unavailable')
    expect(page.locator('#modalBody')).not_to_contain_text('0 filing checks completed')
    expect(page.locator('#modalBody')).to_contain_text('Skipped — optional setup is off')
    expect(page.locator('#modalBody')).to_contain_text('FISKER INC (33813J106)')
    expect(page.locator('#modalBody')).to_contain_text('imported holding and value are preserved')
    expect(page.get_by_role('button',name='Retry refresh',exact=True)).to_have_count(0)
    page.get_by_role('button',name='Done',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()


def test_news_unavailable_shows_on_refresh_strip_while_keeping_core_complete(browser_page):
    page=browser_page
    value={'id':'news-warn','status':'complete','finished_at':'2026-12-06T11:05:00+00:00','timezone':'America/Los_Angeles',
           'summary':{'prices_updated':5,'filings_updated':5,'prices_skipped':0,'tickers_with_errors':0,'sec_contact_needed':False,
                      'news_updated':0,'news_errors':2,'macro_news_status':'error','news_unavailable':True},
           'tickers':{'NVDA':{'prices':'updated','filings':'updated'}}}
    page.route('**/api/refresh/start',lambda route:route.fulfill(json=value))
    page.get_by_role('button',name='Refresh prices and filings',exact=True).click()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('Refreshed')
    expect(page.locator('#dataRefreshStrip')).to_contain_text('1 source needs attention')
    expect(page.locator('#modalBody')).to_contain_text('News unavailable (cached items preserved)')
    page.get_by_role('button',name='Done',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
