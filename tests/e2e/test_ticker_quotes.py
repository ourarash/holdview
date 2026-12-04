import json
from datetime import datetime, time, timedelta, timezone

import pytest
from playwright.sync_api import expect

from holdview.store import now

pytestmark=pytest.mark.e2e_browser


def test_new_chart_trade_updates_header_and_survives_switching_tabs(browser_page,app):
    page=browser_page
    base='prices/cache/yahoo/1h/NVDA'
    # The demo includes today's daily close. Keep this trade newer in every timezone.
    trade_at=datetime.combine(app['store'].today()+timedelta(days=1),time(20),timezone.utc)
    stamp=int(trade_at.timestamp())
    app['store'].put_rows(base+'.csv',[dict(date=trade_at.isoformat(),timestamp=str(stamp),open='190',high='192',low='189',close='191',volume='1000')])
    app['store'].put_rows(base+'-source.csv',[dict(source='yahoo',quote_price='191.25',quote_timestamp=str(stamp+1),fetched=now())])
    page.route('**/api/prices/refresh',lambda route:route.fulfill(json={'cached':True}))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('.ticker-quote')).to_have_text('$191.25')
    expect(page.get_by_label('Quote freshness')).to_contain_text('$191.25')
    expect(page.locator('.ticker-quote-time')).to_contain_text('As of')
    page.get_by_role('button',name='Brief',exact=True).click()
    expect(page.locator('.ticker-quote')).to_have_text('$191.25')
    page.get_by_role('button',name='Chart & indicators',exact=True).click()
    expect(page.locator('.ticker-quote')).to_have_text('$191.25')
    expect(page.get_by_label('Quote freshness')).to_contain_text('$191.25')


def test_visible_ticker_refreshes_its_quote_and_keeps_it_on_failure(browser_page):
    page=browser_page;calls=[]
    def state(route):
        response=route.fetch();data=response.json();data['demo']=False
        route.fulfill(response=response,json=data)
    def quote(route):
        calls.append(route.request.post_data_json['ticker'])
        if len(calls)>1:return route.fulfill(status=503,json={'error':'Provider temporarily unavailable'})
        route.fulfill(json={'quote':dict(price='191.25',as_of='2099-01-02',timestamp='2099-01-02T20:00:00+00:00',kind='Last trade',source='yahoo')})
    page.route('**/api/state',state)
    page.route('**/api/quotes/refresh',quote)
    page.clock.install()
    page.goto(page.url.split('#')[0]+'#view=ticker&ticker=NVDA&tab=brief');page.reload()
    expect(page.locator('.ticker-quote')).to_have_text('$191.25')
    page.clock.run_for(61000)
    expect(page.locator('.ticker-quote-time')).to_contain_text('Update unavailable')
    expect(page.locator('.ticker-quote')).to_have_text('$191.25')
    assert len(calls)==2
    page.get_by_role('button',name='Home',exact=False).first.click()
    page.clock.run_for(61000)
    assert len(calls)==2
