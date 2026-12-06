from datetime import timedelta

import pytest
from playwright.sync_api import expect

from holdview.following import service
from test_following import four, report

pytestmark=pytest.mark.e2e_browser


def seed(app):
    store=app['store'];today=store.today()
    row={**four()[0],'ticker':'NVDA','traded':(today-timedelta(days=2)).isoformat(),'disclosed':today.isoformat(),'amount':'250001'}
    service.retain(store,[row,{**row,'id':'second-owner','person':'SYNTHETIC OWNER B','owners':[{'cik':'0000000999','name':'SYNTHETIC OWNER B'}]},
                          {**row,'id':'planned','planned':True,'routine':True}])


def following(page):
    page.get_by_role('button',name='Research',exact=True).click()
    page.get_by_role('combobox',name='Research area',exact=True).select_option('following')
    expect(page.get_by_role('heading',name='Following',exact=True)).to_be_visible()


def test_following_home_queue_details_filters_and_off_by_default_chart_markers(browser_page,app):
    seed(app);page=browser_page;page.reload()
    expect(page.locator('.session-queue')).to_contain_text('Insider buying')
    page.locator('.home-tabs [data-mode="news"]').click()
    expect(page.locator('.home-insiders')).to_contain_text('SYNTHETIC OWNER')
    page.locator('.home-insiders [data-follow-item-id]').first.click()
    expect(page.get_by_role('heading',name='Following',exact=True)).to_be_visible()
    expect(page.locator('.following-item:focus')).to_have_count(1)
    expect(page.locator('.following-feed .following-item')).to_have_count(2)
    expect(page.locator('.following-feed')).to_contain_text('In your portfolio')
    expect(page.locator('.following-feed')).to_contain_text('2 days later')
    expect(page.locator('.following-routine')).to_contain_text('routine, planned or amended')
    page.get_by_label('Following activity',exact=True).select_option('sell')
    expect(page.locator('.following-feed')).to_contain_text('No matching activity')
    page.get_by_label('Following activity',exact=True).select_option('all')
    page.locator('[data-follow-item="second-owner"]').get_by_role('button',name='Dismiss',exact=True).click()
    expect(page.locator('.following-feed .following-item')).to_have_count(1)
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('.following-strip')).to_contain_text('Who’s trading this')
    expect(page.locator('.following-strip')).to_contain_text('1 buy, 0 sales')
    page.locator('.indicator-settings > summary').click()
    expect(page.locator('#insiders')).not_to_be_checked()
    page.locator('#insiders').check()
    page.get_by_role('button',name='Close studies',exact=True).click()
    assert int(page.locator('#chartMount').get_attribute('data-marker-count'))>=1
    assert not page.get_by_role('button',name='Copy trade',exact=True).count()


def test_fund_source_is_opt_in_mapping_and_overlap_keep_unknowns_explicit(browser_page,app):
    store=app['store']
    service.save(store,'people',[{'kind':'funds','id':'0000000123','name':'SYNTHETIC FUND','created':'2026-01-01'}])
    service.save(store,'fund-0000000123',{'latest':report()})
    stock=next(r for r in report()['positions'] if not r['put_call'])
    service.retain(store,[{**stock,'id':'synthetic-fund-row','source_kind':'funds','manager_id':'0000000123','person':'SYNTHETIC FUND',
                           'source_url':'https://www.sec.gov/synthetic-13f.xml','type':'buy','routine':False,'change':'added',
                           'previous_shares':'20','current_shares':'25','cut_pct':None,'quarter':'2026-09-30','disclosed':'2026-11-01','traded':None}])
    page=browser_page;page.reload();following(page)
    page.get_by_role('button',name='Funds',exact=True).click()
    expect(page.locator('.following-page')).to_contain_text('Funds is off')
    page.get_by_role('button',name='Enable Funds',exact=True).click()
    expect(page.locator('.following-feed')).to_contain_text('CUSIP 000000001')
    expect(page.locator('.following-feed')).to_contain_text('Trade date unavailable')
    page.get_by_role('button',name='Identify this CUSIP',exact=True).click()
    dialog=page.get_by_role('dialog')
    dialog.get_by_label('Sourced ticker',exact=True).fill('NVDA')
    dialog.get_by_label('Mapping source URL',exact=True).fill('https://issuer.example/synthetic-cusip')
    dialog.get_by_role('button',name='Save mapping',exact=True).click()
    expect(page.locator('.following-feed')).to_contain_text('added NVDA')
    page.locator('.following-people > summary').click()
    page.get_by_role('button',name='Top 10 overlap',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('reported public 13F value')
    expect(page.locator('#modalBody')).to_contain_text('PUT')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('button',name='Disclosure outcomes',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Too few to trust')


def test_congress_agent_proposes_then_user_confirms_original_pdf_ranges(browser_page,app):
    page=browser_page;following(page)
    page.get_by_role('button',name='Congress',exact=True).click()
    page.get_by_role('button',name='Read a selected filing with AI',exact=True).click()
    page.get_by_label('Official filing URL',exact=True).fill('https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/synthetic.pdf')
    page.get_by_role('button',name='Propose transactions',exact=True).click()
    expect(page.get_by_role('heading',name='Confirm disclosed transactions',exact=True)).to_be_visible(timeout=15000)
    assert not service.items(app['store'])
    expect(page.locator('#confirmCongress')).to_contain_text('$1,001–$15,000')
    expect(page.locator('#confirmCongress')).to_contain_text('spouse')
    page.get_by_role('button',name='Confirm selected disclosures',exact=True).click()
    expect(page.locator('.following-feed')).to_contain_text('SYNTHETIC MEMBER')
    expect(page.locator('.following-feed')).to_contain_text('$1,001–$15,000')
    assert service.items(app['store'])[0]['amount_upper']=='15000'
    expect(page.get_by_role('button',name='Copy trade',exact=True)).to_have_count(0)


def test_following_sec_contact_is_a_small_explicit_setting(browser_page,app):
    from holdview.store import read_record, markdown_record
    meta,body=read_record(app['store'].path('settings.md'))
    meta['sec_user_agent']=''
    app['store'].write('settings.md',markdown_record(meta,body))
    page=browser_page;page.reload();following(page)
    page.get_by_role('button',name='Set SEC contact',exact=True).click()
    dialog=page.get_by_role('dialog')
    expect(dialog.get_by_role('textbox')).to_have_count(1)
    dialog.get_by_label('Name and contact email',exact=True).fill('Synthetic User synthetic@example.com')
    dialog.get_by_role('button',name='Save contact',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    expect(page.get_by_role('button',name='Set SEC contact',exact=True)).to_have_count(0)
    page.screenshot(path='/tmp/holdview-following.png')
