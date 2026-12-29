import re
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
    expect(page.get_by_role('heading',name='Insiders, funds & Congress',exact=True)).to_be_visible()


def test_following_home_queue_details_filters_and_off_by_default_chart_markers(browser_page,app):
    seed(app);page=browser_page;page.reload()
    expect(page.locator('.session-queue')).to_contain_text('Insider buying')
    page.locator('.home-tabs [data-mode="news"]').click()
    expect(page.locator('.home-insiders')).to_contain_text('SYNTHETIC OWNER')
    page.locator('.home-insiders [data-follow-item-id]').first.click()
    expect(page.get_by_role('heading',name='Insiders, funds & Congress',exact=True)).to_be_visible()
    expect(page.locator('.following-item:focus')).to_have_count(1)
    expect(page.locator('.following-feed .following-item')).to_have_count(2)
    expect(page.locator('.following-feed')).to_contain_text('In your portfolio')
    expect(page.locator('.following-feed')).to_contain_text('2 days later')
    expect(page.locator('.following-routine')).to_contain_text('routine, planned or amended')
    page.get_by_label('Activity type',exact=True).select_option('sell')
    expect(page.locator('.following-feed')).to_contain_text('No matching activity')
    page.get_by_label('Activity type',exact=True).select_option('all')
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


def test_funds_tab_lists_known_funds_opens_a_profile_and_follows_without_the_sec(browser_page,app):
    holding=lambda ticker,issuer,value,weight,change='unchanged',pct=None,yours=False,option='':{
        'key':ticker+option,'issuer':issuer,'cusip':'000000001','option':option,'value':value,'previous_value':value,'weight':weight,
        'shares':10,'previous_shares':10,'change':change,'moved':0,'change_pct':pct,'ticker':ticker,'yours':yours}
    holdings=[holding('AAPL','Apple Inc',75.9e9,25,yours=True),holding('AXP','American Express Co',46.1e9,15.2),holding('KO','Coca Cola Co',34.4e9,11.3),
              holding('BAC','Bank of Amer Corp',24.8e9,8.2,'trimmed',-6),holding('CVX','Chevron Corporation',17.2e9,5.7),
              holding('OXY','Occidental Pete Corp',14.6e9,4.8),holding('MCO','Moodys Corp',11.3e9,3.7),holding('','Chubb Limited',11.2e9,3.7)]
    changes=[{**holdings[3],'moved':-1.5e9},{**holding('LEN','Lennar Corp',2.1e9,0.7,'added',98),'moved':1.1e9},
             {**holding('','Bending Spoons Spa',0.7e9,0.2,'new'),'moved':0.69e9}]
    profile={'manager':'Berkshire Hathaway Inc','quarter':'2026-09-30','previous_quarter':'2026-06-30','filed':'2026-11-16','source':'https://www.sec.gov/synthetic',
             'complete':True,'total':304.2e9,'previous_total':300e9,'positions':27,'counts':{'new':1,'added':3,'trimmed':6,'sold':0,'unchanged':17},
             'holdings':holdings,'changes':changes,'unmapped':0,'notes':[],'coverage':'US-listed stocks, options and convertible bonds.','overlap':['AAPL']}
    calls=[]
    page=browser_page
    page.route('**/api/following/funds/profile**',lambda route:(calls.append(route.request.url),route.fulfill(json=profile)))
    page.route('**/api/following/funds/search**',lambda route:route.fulfill(json={'results':[{'id':'0001649339','name':'Scion Asset Management, LLC','manager':''}]}))
    page.route('**/api/following/follow',lambda route:route.fulfill(json={'kind':'funds','id':'0001067983','name':'BERKSHIRE HATHAWAY INC'}))
    following(page)
    page.get_by_role('button',name='Funds',exact=True).click()
    funds=page.locator('#fundList')
    expect(funds).to_contain_text('Well-known funds')
    expect(funds).to_contain_text('Bill Ackman')
    expect(page.locator('.following-feed')).to_have_count(0)
    funds.locator('[data-fund-open="0001067983"]').click()
    body=funds.locator('.hp-body')
    expect(body).to_contain_text('$304.2B')
    expect(body).to_contain_text('Q3 2026')
    expect(body).to_contain_text('You both own AAPL')
    assert 'id=0001067983' in calls[0]
    expect(body.locator('.hp-wedge')).to_have_count(7)  # six largest plus everything else
    expect(body.locator('.hp-pie-key')).to_contain_text('2 other positions')
    expect(body.locator('.fp-row')).to_have_count(8)
    expect(body.locator('.fp-row',has_text='BAC')).to_contain_text('Trimmed 6%')
    body.locator('.hp-wedge').first.hover()
    expect(page.locator('.hp-tip')).to_contain_text('AAPL (Apple Inc): about $75.9B')
    funds.get_by_role('tab',name='Last quarter',exact=True).click()
    expect(body).to_contain_text('In Q3 2026 they opened 1 new position, added to 3, trimmed 6.')
    expect(body.locator('.fp-move')).to_have_count(3)
    expect(body.locator('.fp-move',has_text='BAC')).to_contain_text('−$1.5B')
    expect(body.locator('.fp-move .fp-half.buy i')).to_have_count(2)
    body.get_by_text('Show as table').click()
    expect(body.locator('.hp-table table')).to_contain_text('Bending Spoons Spa')
    # Follow pins the fund at the top under Following.
    funds.get_by_role('button',name='Follow Berkshire Hathaway',exact=True).click()
    expect(funds.locator('.house-following')).to_contain_text('Berkshire Hathaway')
    expect(funds.get_by_role('button',name='Unfollow Berkshire Hathaway',exact=True)).to_have_attribute('aria-pressed','true')
    # Funds not on the list come from a search of SEC 13F filers.
    page.locator('#fundFilter').fill('scion')
    expect(funds).not_to_contain_text('Well-known funds')
    funds.get_by_role('button',name=re.compile('Search all SEC 13F filers')).click()
    expect(funds).to_contain_text('Other funds that file 13F reports')
    expect(funds).to_contain_text('Scion Asset Management, LLC')


def test_congress_agent_proposes_then_user_confirms_original_pdf_ranges(browser_page,app):
    page=browser_page;page.route('**/api/following/house/profile**',lambda route:route.fulfill(json={'done':True,'error':'not in this test'}))
    following(page)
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


def test_house_member_picker_lists_filters_and_opens_a_report_for_the_agent(browser_page,app):
    import json
    store=app['store'];year=store.today().year
    url=lambda doc:f'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{doc}.pdf'
    def row(first,last,doc,filed,district):
        return {'first':first,'last':last,'name':f'Hon. {first} {last}','district':district,'year':year,'doc_id':doc,'filed':filed,'url':url(doc)}
    # Fresh daily caches, so the picker never downloads the real House index in tests.
    store.write(f'following/house-index-{year}.v2.json',json.dumps([row('Nancy','Pelosi','2',f'{year}-11-06','CA11'),row('Nancy','Pelosi','1',f'{year}-01-23','CA11'),
                                                               row('David J.','Taylor','3',f'{year}-03-01','OH02')]))
    store.write(f'following/house-index-{year-1}.v2.json','[]')
    source={**store.rows('research/index.csv')[0],'source_url':url('2')}
    saved=[]
    def save(route):
        saved.append(route.request.post_data_json);route.fulfill(json=source)
    page=browser_page;page.route('**/api/following/house/save',save)
    trades={'url':url('2'),'trades':[{'type':'sell','traded':f'{year}-10-07','notified':f'{year}-10-07','amount':'$50,001 - $100,000','owner':'spouse',
                                      'asset':'Warner Bros. Discovery, Inc. - Series A Common Stock','ticker':'WBD','asset_code':'ST','subholding':'','description':''}]}
    page.route('**/api/following/house/trades**',lambda route:route.fulfill(json=trades))
    page.route('**/api/following/house/profile**',lambda route:route.fulfill(json={'done':True,'error':'not in this test'}))
    following(page)
    page.get_by_role('button',name='Congress',exact=True).click()
    picker=page.locator('#houseMembers')
    expect(picker).to_contain_text('Nancy Pelosi')
    expect(picker).to_contain_text('2 reports')
    expect(picker).not_to_contain_text('Hon.')
    page.get_by_label('Filter House members',exact=True).fill('nan')
    expect(picker).not_to_contain_text('David J. Taylor')
    expect(page.get_by_label('Filter House members',exact=True)).to_be_focused()
    picker.locator('[data-house-member]',has_text='Nancy Pelosi').click();picker.get_by_role('tab',name='Reports',exact=True).click()
    # An unread report lists the trades read from its text, as plain rows that aren't tracked yet.
    reported=picker.locator('.house-reported')
    expect(reported).to_contain_text('1 trade in this report')
    expect(reported).to_contain_text('WBD')
    expect(reported).to_contain_text('Sold')
    expect(reported).to_contain_text('$50,001 - $100,000')
    expect(reported).to_contain_text('spouse')
    expect(picker.locator('canvas')).to_have_count(0)
    picker.get_by_role('button',name='Read with AI',exact=True).first.click()
    expect(page.get_by_role('heading',name='Read a selected filing',exact=True)).to_be_visible()
    expect(page.get_by_label('Official filing URL',exact=True)).to_have_value(url('2'))
    assert saved==[{'year':str(year),'doc_id':'2','name':'Nancy Pelosi','filed':f'{year}-11-06'}]


def test_house_report_chip_shows_trades_you_confirmed_from_it(browser_page,app):
    import json
    store=app['store'];year=store.today().year
    url=f'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/2.pdf'
    store.write(f'following/house-index-{year}.v2.json',json.dumps([{'first':'Nancy','last':'Pelosi','name':'Hon. Nancy Pelosi','district':'CA11',
                                                                  'year':year,'doc_id':'2','filed':f'{year}-11-06','url':url}]))
    store.write(f'following/house-index-{year-1}.v2.json','[]')
    service.retain(store,[{'id':'house-trade','source_kind':'congress','person':'Nancy Pelosi','person_id':'p','chamber':'house','owner':'spouse',
                           'ticker':'WBD','security':'Warner Bros. Discovery','type':'sell','traded':f'{year}-10-07','disclosed':f'{year}-11-06',
                           'amount_lower':'50001','amount_upper':'100000','range_label':'$50,001 - $100,000','source_url':url,'routine':False}])
    settings=service.settings(store);settings['sources']['congress']=True;service.save_settings(store,settings)
    page=browser_page;page.reload();page.route('**/api/following/house/profile**',lambda route:route.fulfill(json={'done':True,'error':'not in this test'}))
    following(page)
    page.get_by_role('button',name='Congress',exact=True).click()
    picker=page.locator('#houseMembers')
    picker.locator('[data-house-member]',has_text='Nancy Pelosi').click();picker.get_by_role('tab',name='Reports',exact=True).click()
    expect(picker.locator('.house-trades')).to_contain_text('WBD')
    expect(picker.locator('.house-trades')).to_contain_text('$50,001 - $100,000')
    expect(picker.locator('.house-trades')).to_contain_text('spouse')
    expect(picker.locator('.house-reported')).to_have_count(0)
    expect(picker.get_by_role('button',name='Read again',exact=True)).to_be_visible()
    # The ticker opens that stock's page, even for a stock you don't hold.
    picker.locator('.house-trades').get_by_role('button',name='WBD',exact=True).click()
    expect(page).to_have_url(re.compile(r'ticker=WBD'))


def test_following_a_house_member_pins_them_and_marks_new_reports(browser_page,app):
    import json
    store=app['store'];year=store.today().year
    url=lambda doc:f'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{doc}.pdf'
    row=lambda first,last,doc,filed,district:{'first':first,'last':last,'name':f'Hon. {first} {last}','district':district,'year':year,'doc_id':doc,'filed':filed,'url':url(doc)}
    store.write(f'following/house-index-{year}.v2.json',json.dumps([row('David J.','Taylor','3',f'{year}-03-01','OH02'),row('David J.','Taylor','4',f'{year}-04-01','OH02'),
                                                               row('Nancy','Pelosi','2',f'{year}-11-06','CA11')]))
    store.write(f'following/house-index-{year-1}.v2.json','[]')
    page=browser_page;page.route('**/api/following/house/trades**',lambda route:route.fulfill(json={'url':'','trades':[]}))
    page.route('**/api/following/house/profile**',lambda route:route.fulfill(json={'done':True,'error':'not in this test'}))
    following(page)
    page.get_by_role('button',name='Congress',exact=True).click()
    picker=page.locator('#houseMembers')
    expect(picker).to_contain_text('Follow members to keep them here')
    picker.get_by_role('button',name='Follow Nancy Pelosi',exact=True).click()
    pinned=picker.locator('.house-following')
    expect(pinned).to_contain_text('Nancy Pelosi')
    expect(pinned.get_by_role('button',name='Unfollow Nancy Pelosi',exact=True)).to_have_attribute('aria-pressed','true')
    expect(picker.locator('.house-new')).to_have_count(0)
    # A report filed after you last looked shows as new; opening the member clears it.
    follows=json.loads(store.path('following/house-follows.json').read_text());follows[0]['seen']=f'{year}-01-01'
    store.write('following/house-follows.json',json.dumps(follows))
    page.reload();following(page);page.get_by_role('button',name='Congress',exact=True).click()
    expect(picker.locator('.house-following .house-new')).to_have_text('1 new')
    picker.locator('.house-following').locator('[data-house-member]',has_text='Nancy Pelosi').click()
    expect(picker.locator('.house-new')).to_have_count(0)
    page.wait_for_timeout(300)
    assert json.loads(store.path('following/house-follows.json').read_text())[0]['seen']==f'{year}-11-06'
    picker.get_by_role('button',name='Unfollow Nancy Pelosi',exact=True).click()
    expect(picker.locator('.house-following')).to_have_count(0)
    assert json.loads(store.path('following/house-follows.json').read_text())==[]


def test_house_member_profile_shows_charts_holdings_and_returns_with_table_views(browser_page,app):
    import json
    store=app['store'];year=store.today().year
    url=lambda doc:f'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/{year}/{doc}.pdf'
    store.write(f'following/house-index-{year}.v2.json',json.dumps([{'first':'Nancy','last':'Pelosi','name':'Hon. Nancy Pelosi','district':'CA11',
                                                                     'year':year,'doc_id':'2','filed':f'{year}-11-06','url':url('2'),'kind':'P'}]))
    store.write(f'following/house-index-{year-1}.v2.json','[]')
    done={'member':{'id':'nancy|pelosi|CA','name':'Nancy Pelosi','district':'CA11'},'done':True,
          'progress':{'reports':2,'read':2,'unreadable':1,'pending':0},'unreadable':[],
          'years':[{'year':year-1,'buy':80000,'sell':0,'buys':1,'sells':0,'reports':1,'unreadable':1},
                   {'year':year,'buy':75000,'sell':32500,'buys':1,'sells':1,'reports':1,'unreadable':0}],
          'totals':{'trades':3,'buy':155000,'sell':32500,'first':f'{year-1}-02-01','last':f'{year}-10-07'},
          'sectors':[{'sector':'Technology','trades':2,'estimate':150000},{'sector':'Unclassified','trades':1,'estimate':32500}],
          'returns':{'points':[{'ticker':'NVDA','asset':'NVIDIA','type':'buy','filed':f'{year}-02-10','traded':f'{year}-01-20','from':f'{year}-02-10','stock':0.5,'market':0.1,'edge':0.4},
                               {'ticker':'AAPL','asset':'Apple','type':'sell','filed':f'{year}-02-10','traded':f'{year}-01-21','from':f'{year}-02-10','stock':-0.1,'market':0.1,'edge':0.2}],
                     'summary':{'buy':{'count':1,'beat':1,'median_edge':0.4},'sell':{'count':1,'beat':1,'median_edge':0.2}},'as_of':f'{year}-12-04','from':f'{year-5}-12-06'},
          'holdings':{'year':year-1,'filed':f'{year}-05-15','url':'https://example.test/annual.pdf','as_of':f'{year-1}-12-31','readable':True,'overlap':['NVDA'],
                      'assets':[{'asset':'Apple','ticker':'AAPL','asset_code':'ST','owner':'spouse','value':'$1,000,001 - $5,000,000','low':1000001,'high':5000000,'estimate':3000000,'status':'sold since','since':[],'yours':False},
                                {'asset':'NVIDIA','ticker':'NVDA','asset_code':'ST','owner':'spouse','value':'Bought since','low':None,'high':None,'estimate':75000,'status':'bought since','since':[],'yours':True},
                                {'asset':'11 Zinfandel Lane','ticker':'','asset_code':'RP','owner':'joint','value':'$5,000,001 - $25,000,000','low':5000001,'high':25000000,'estimate':15000000,'status':'as reported','since':[],'yours':False}]},
          'trades':[],'errors':[],'source':''}
    calls=[]
    def profile(route):
        calls.append(route.request.url)
        # The first answer is partial, so the page shows progress and asks again.
        route.fulfill(json={**done,'done':False,'progress':{'reports':2,'read':1,'unreadable':0,'pending':1}} if len(calls)==1 else done)
    page=browser_page;page.route('**/api/following/house/profile**',profile)
    page.route('**/api/following/house/trades**',lambda route:route.fulfill(json={'url':url('2'),'trades':[]}))
    following(page);page.get_by_role('button',name='Congress',exact=True).click()
    picker=page.locator('#houseMembers')
    picker.locator('[data-house-member]',has_text='Nancy Pelosi').click()
    body=picker.locator('.hp-body')
    expect(body).to_contain_text('$188K')
    expect(body).to_contain_text('trades in 2 reports')
    assert len(calls)>=2 and 'id=nancy%7Cpelosi%7CCA' in calls[0]
    expect(body.locator('.hp-col')).to_have_count(2)
    expect(body.locator('.hp-flag').first).to_be_visible()
    body.locator('.hp-col').first.hover()
    expect(page.locator('.hp-tip')).to_contain_text('1 paper report not counted')
    body.get_by_text('Show as table').first.click()
    expect(body.locator('.hp-table table').first).to_contain_text('$80K')
    picker.get_by_role('tab',name='Holdings',exact=True).click()
    expect(body).to_contain_text('You both own NVDA')
    expect(body.locator('.hp-holdings').first).to_contain_text('Sold since')
    expect(body.locator('.hp-holdings').first).to_contain_text('New since')
    expect(body.locator('.hp-other')).to_contain_text('Other assets (1)')
    # The pie leaves out holdings sold since the annual report and groups everything that isn't a stock.
    expect(body.locator('.hp-wedge')).to_have_count(2)
    key=body.locator('.hp-pie-key')
    expect(key).to_contain_text('NVDA');expect(key).to_contain_text('Not stocks');expect(key).not_to_contain_text('AAPL')
    expect(key.locator('li',has_text='Not stocks')).to_contain_text('100%')
    expect(key.locator('li',has_text='NVDA')).to_contain_text('1%')
    body.locator('.hp-wedge').nth(1).hover()
    expect(page.locator('.hp-tip')).to_contain_text('Not stocks: about $15M')
    picker.get_by_role('tab',name='Copying returns',exact=True).click()
    expect(body).to_contain_text('1 of 1 buys')
    expect(body.locator('.hp-pt')).to_have_count(2)
    picker.get_by_role('tab',name='Reports',exact=True).click()
    expect(picker.get_by_role('button',name='Read with AI',exact=True)).to_be_visible()
    expect(page.locator('.hp-body')).to_have_count(0)


def test_stock_market_tab_shows_insiders_funds_and_congress_and_the_fund_filter_takes_a_ticker(browser_page,app):
    activity={'ticker':'NVDA','errors':[],'funds_pending':0,'funds_checked':17,
              'insiders':{'trades':[{'id':'t1','person':'STEVENS MARK A','owners':[{'director':True}],'type':'sell','shares':'10000','price':'220.42',
                                     'amount':'2204200','traded':'2026-09-18','disclosed':'2026-09-19','planned':False,'source_url':'https://www.sec.gov/synthetic'}],
                          'count':1,'routine':4,'bought_90d':0,'sold_90d':2204200,'buyers_90d':0,'sellers_90d':1,'checked':None},
              'funds':[{'fund_id':'0001167483','fund':'Tiger Global','manager':'Chase Coleman','followed':False,'option':'','value':3e9,'weight':13.6,
                        'change':'added','change_pct':7,'moved':2e8,'quarter':'2026-09-30','filed':'2026-11-14'}],
              'congress':{'trades':[{'member':'Nancy Pelosi','member_id':'nancy|pelosi|CA','district':'CA11','type':'buy','amount':'$250,001 - $500,000',
                                     'owner':'spouse','traded':'2026-01-16','filed':'2026-02-01','url':'https://example.test/r.pdf','asset_code':'ST'}],'count':1,'reports_read':65}}
    calls=[]
    page=browser_page
    page.route('**/api/following/ticker?**',lambda route:(calls.append(route.request.url),route.fulfill(json=activity)))
    page.route('**/api/following/ticker/insiders',lambda route:route.fulfill(json={'filings_read':3}))
    page.route('**/api/following/funds/profile**',lambda route:route.fulfill(json={'error':'not in this test'},status=400))
    page.locator('#activityBar button[data-view="portfolio"]').click()
    page.locator('.holdings-table .ticker-link',has_text='NVDA').first.click()
    page.locator('.ws-subtabs button[data-tab="market"]').click()
    card=page.locator('[data-ticker-activity="NVDA"]')
    expect(card).to_contain_text('Insiders, funds & Congress')
    assert 'ticker=NVDA' in calls[0] and 'build=1' in calls[0]
    expect(card.get_by_role('tab',name='Insiders 1')).to_be_visible()
    expect(card).to_contain_text('Mark A Stevens')  # SEC's LAST FIRST order, shown the usual way
    expect(card).to_contain_text('Sold $2.2M')
    expect(card).to_contain_text('4 routine filings')
    card.get_by_role('button',name='Check for new filings',exact=True).click()
    expect(page.locator('.toast').last).to_contain_text('Read 3 recent NVDA filings')
    card.get_by_role('tab',name='Funds 1').click()
    expect(card.locator('.ta-fund')).to_contain_text('Tiger Global')
    expect(card.locator('.ta-fund')).to_contain_text('13.6%')
    expect(card.locator('.ta-fund')).to_contain_text('Added 7%')
    card.get_by_role('tab',name='Congress 1').click()
    expect(card.locator('.ta-amt')).to_have_text('$250K–$500K')
    # The fund filter in Insiders, funds & Congress takes a ticker too.
    following(page)
    page.get_by_role('button',name='Funds',exact=True).click()
    page.locator('#fundFilter').fill('NVDA')
    block=page.locator('.ta-filter-block')
    expect(block).to_contain_text('Funds holding NVDA')
    expect(block).to_contain_text('Tiger Global')
    block.get_by_role('button',name='Tiger Global',exact=True).click()
    expect(page.locator('#fundList li.open')).to_contain_text('Tiger Global')
