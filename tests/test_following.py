from copy import deepcopy
from datetime import timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest

from holdview.following.parsers import form4, form13f, fund_diff
from holdview.following.sec import SEC
from holdview.following import service
from holdview.portfolio import portfolio

FIX=Path(__file__).parent/'fixtures/following'


def four(**kwargs):
    return form4(FIX.joinpath('form4.xml').read_bytes(),accession='0000000123-26-000001',disclosed='2026-01-06',source='https://www.sec.gov/synthetic.xml',**kwargs)


def report(filed='2026-11-01',cover=None,table=None):
    return form13f(cover or FIX.joinpath('13f-cover.xml').read_text(),table or FIX.joinpath('13f-table.xml').read_text(),
                   filed=filed,source='https://www.sec.gov/synthetic-13f.xml',accession='0000000123-26-000002')


def test_form4_exact_numbers_missing_price_and_unknown_plan_flag():
    rows=four(issuer_cik='123')
    assert rows[0]['amount']==D('31.28125')
    assert rows[0]['planned'] is None and rows[0]['routine'] is False
    assert rows[1]['price'] is None and rows[1]['amount'] is None
    assert rows[1]['footnote_refs']==['F1'] and 'F1' in rows[1]['footnotes']
    assert rows[2]['routine'] is True and rows[2]['price']==0
    with pytest.raises(ValueError,match='requested issuer'):four(issuer_cik='999')
    with pytest.raises(ValueError,match='structured SEC XML'):form4('<html>preview',accession='',disclosed='',source='')
    amended=FIX.joinpath('form4.xml').read_text().replace('<documentType>4</documentType>','<documentType>4/A</documentType><aff10b5One>true</aff10b5One>')
    assert all(r['routine'] and r['planned'] is True for r in form4(amended,accession='a',disclosed='2026-01-06',source='https://www.sec.gov/synthetic.xml'))


def test_13f_unit_transition_aggregates_duplicates_but_never_mixes_options():
    current=report()
    assert len(current['positions'])==2
    stock=next(r for r in current['positions'] if not r['put_call'])
    assert stock['shares']==25 and stock['value']==250
    assert next(r for r in current['positions'] if r['put_call'])['shares']==5
    assert sum(r['value'] for r in report('2023-01-02')['positions'])==350000
    assert sum(r['value'] for r in report('2023-01-03')['positions'])==350
    incomplete=FIX.joinpath('13f-cover.xml').read_text().replace('<tableEntryTotal>3','<tableEntryTotal>4')
    with pytest.raises(ValueError,match='all 13F'):report(cover=incomplete)


def test_13f_diffs_do_not_infer_exits_from_confidential_or_incomplete_reports():
    latest=report();prior=deepcopy(latest);prior['quarter']='2026-06-30'
    prior['positions']=[{**latest['positions'][0],'shares':D(20)},
                        {**latest['positions'][0],'key':'old-only','cusip':'000000002','shares':D(5)}]
    changes=fund_diff(latest,prior)
    assert {r['change'] for r in changes}=={'added','new','exited'}
    latest['complete']=False
    assert not any(r['change']=='exited' for r in fund_diff(latest,prior))


def test_following_refresh_keeps_cached_rows_on_failure_and_never_contacts_sec_in_demo(demo):
    p=portfolio(demo,raw=True)
    class Source:
        def insiders(self,ticker,since,limit):
            return [{**four()[0],'ticker':ticker,'id':ticker+'-synthetic'}],{'limited':False}
    result=service.refresh(demo,p=p,client=Source())
    assert result['statuses'] and service.items(demo)
    baseline=demo.path('following/items.json').read_bytes()
    class Failed:
        def insiders(self,*args):raise ValueError('This needs an available SEC source')
    service.refresh(demo,p=p,client=Failed())
    assert demo.path('following/items.json').read_bytes()==baseline
    assert all(r['error'] for r in service.load(demo,'status',{}).values())
    assert 'live SEC refresh is disabled' in service.refresh(demo,p=p)['message']


def test_cluster_large_buy_and_fund_cut_require_sourced_current_held_activity(demo):
    today=demo.today().isoformat()
    base={**four()[0],'ticker':'NVDA','traded':today,'disclosed':today,'amount':'250000.01'}
    service.retain(demo,[base])
    h=portfolio(demo,raw=True)['holdings'][0]
    events=service.triggers(demo,'NVDA',h,None)
    assert len(events)==1 and 'open-market' in events[0]['text']
    second={**base,'id':'second','owners':[{'cik':'0000000999','name':'SYNTHETIC OWNER B'}]}
    service.retain(demo,[second])
    assert any('2 independent' in e['text'] for e in service.triggers(demo,'NVDA',h,None))
    assert service.triggers(demo,'NVDA',None,None)==[]
    assert not service.triggers(demo,'NVDA',h,{'created':'9999-01-01'})
    service.action(demo,'second','dismiss')
    assert not any('independent' in e['text'] for e in service.triggers(demo,'NVDA',h,None))


def test_unmatched_cusips_remain_unmatched_and_options_do_not_get_stock_overlap(demo):
    service.save(demo,'fund-0000000123',{'latest':report()})
    value=service.overlap(demo,'123',portfolio(demo,raw=True))
    assert all(r['ticker'] is None and r['your_weight'] is None for r in value['positions'])
    service.map_cusip(demo,{'cusip':'000000001','ticker':'NVDA','source':'https://issuer.example/synthetic-security'})
    value=service.overlap(demo,'123',portfolio(demo,raw=True))
    assert any(r['your_weight'] is not None for r in value['positions'] if not r['put_call'])
    assert all(r['your_weight'] is None for r in value['positions'] if r['put_call'])


def test_xsl_form4_path_loads_original_xml_and_caches_it(demo):
    class Source(SEC):
        def __init__(self):self.store=demo;self.calls=[]
        def get(self,url,**kwargs):self.calls.append(url);return FIX.joinpath('form4.xml').read_bytes()
    source=Source()
    content,url=source.raw_filing('123','0000000123-26-000001','xslF345X05/ownership.xml')
    assert url.endswith('/000000012326000001/ownership.xml') and b'ownershipDocument' in content
    source.raw_filing('123','0000000123-26-000001','xslF345X05/ownership.xml')
    assert len(source.calls)==1


def test_congress_proposals_need_exact_page_quote_and_confirmation(demo):
    import json
    from holdview.following.congress import candidates, propose, confirm
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf, pdf_pages
    source=upload_pdf(demo,'synthetic-congress.pdf',sample_pdf())
    quote=' '.join(pdf_pages(demo,source['path'])[0]['text'].split())
    item={'member':'SYNTHETIC MEMBER','chamber':'house','owner':'spouse','ticker':'NVDA','security':'Synthetic security',
          'type':'buy','traded':'2026-01-01','disclosed':'2026-01-02','amount_lower':'1001','amount_upper':'15000',
          'range_label':'$1,001 - $15,000','page':1,'quote':quote}
    def response(row):return '```holdview-congress\n'+json.dumps([row])+'\n```'
    rows=candidates(demo,response(item),source,'https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/synthetic.pdf')
    assert not service.items(demo)
    assert rows[0]['amount_lower']=='1001' and rows[0]['owner']=='spouse'
    propose(demo,'synthetic-proposal',rows)
    confirmed=confirm(demo,'synthetic-proposal',[rows[0]['id']])
    assert confirmed['imported']==1 and service.items(demo)[0]['amount_upper']=='15000'
    confirm(demo,'synthetic-proposal',[rows[0]['id']])
    assert len(service.items(demo))==1
    with pytest.raises(ValueError,match='exact quote'):
        candidates(demo,response({**item,'quote':'NOT IN THE PDF'}),source,'https://disclosures-clerk.house.gov/synthetic.pdf')
    with pytest.raises(ValueError,match='official House'):
        candidates(demo,response(item),source,'https://third-party.example/trade')
    demo.write(source['path'],'Changed bytes')
    with pytest.raises(ValueError,match='unchanged cited'):
        confirm(demo,'synthetic-proposal',[rows[0]['id']])


def test_following_facts_are_in_reviews_overviews_and_source_flags_are_explicit(demo):
    import json
    from holdview.workflows import Jobs
    from holdview.onboarding import overview_pack
    service.retain(demo,[{**four()[0],'ticker':'NVDA'}])
    assert json.loads(Jobs(demo).context('NVDA')[0])['following']['items'][0]['ticker']=='NVDA'
    assert json.loads(overview_pack(demo)[0])['following']['items']
    assert service.settings(demo)['sources']=={'insiders':True,'funds':False,'congress':False}
    with pytest.raises(ValueError,match='Following settings'):service.save_settings(demo,{'unknown':True})
    with pytest.raises(ValueError,match='positive'):service.save_settings(demo,{'large_amount':'NaN'})


def test_disclosure_scorecard_never_scores_from_private_trade_date_or_invents_missing_returns(demo):
    from holdview.following.scorecard import scorecard
    from holdview.market import prices_for_chart
    service.save(demo,'people',[{'kind':'insiders','id':'0000000456','name':'SYNTHETIC OWNER','created':'2026-01-01'}])
    prices=prices_for_chart(demo,'SPY')['rows']
    # A late disclosure begins at the next observed session open, not the trade.
    disclosed=prices[10]['date']
    service.retain(demo,[{**four()[0],'ticker':'NVDA','traded':prices[0]['date'],'disclosed':disclosed}])
    result=scorecard(demo,'insiders','456')
    record=result['records'][0]
    assert record['samples']==1 and record['too_few'] is True
    outcome=record['outcomes'][0]
    assert outcome['entry']==prices[11]['date'] and outcome['entry']>disclosed
    assert isinstance(record['average_vs_spy_pct'],D)
    service.retain(demo,[{**four()[0],'id':'missing-history','ticker':'UNKNOWN','disclosed':disclosed}])
    result=scorecard(demo,'insiders','456')
    assert result['records'][0]['samples']==1 and result['excluded']
    assert 'next cached SPY session open strictly after disclosure' in result['methodology']


def test_fund_previous_quarter_exit_cannot_trigger_after_reentry(demo):
    service.save(demo,'people',[{'kind':'funds','id':'0000000123','name':'SYNTHETIC FUND'}])
    service.save_settings(demo,{'sources':{'insiders':True,'funds':True,'congress':False}})
    service.map_cusip(demo,{'cusip':'000000001','ticker':'NVDA','source':'https://issuer.example/security'})
    base={'source_kind':'funds','manager_id':'0000000123','person':'SYNTHETIC FUND','source_url':'https://www.sec.gov/synthetic.xml',
          'ticker':None,'cusip':'000000001','put_call':'','share_type':'SH','disclosed':demo.today().isoformat(),'routine':False}
    service.retain(demo,[{**base,'id':'old-exit','quarter':'2026-06-30','type':'sell','change':'exited','cut_pct':'100'},
                          {**base,'id':'new-entry','quarter':'2026-09-30','type':'buy','change':'new','cut_pct':None}])
    assert service.triggers(demo,'NVDA',{'ticker':'NVDA'},None)==[]


def test_sec_name_search_uses_reported_names_and_ciks(demo):
    class Source(SEC):
        def __init__(self):self.store=demo
        def get(self,url,**kwargs):
            if url.endswith('company_tickers.json'):
                return {'0':{'ticker':'FICT','cik_str':123,'title':'SYNTHETIC LISTED MANAGER'}}
            return {'hits':{'hits':[{'_source':{'display_names':['ALPHA SYNTHETIC MANAGER (CIK 0000000456)','UNRELATED FILER (CIK 0000000999)']}}]}}
    source=Source()
    assert source.search_managers('SYNTHETIC LISTED')[0]['cik']=='0000000123'
    assert source.search_managers('ALPHA SYNTHETIC')==[{'cik':'0000000456','name':'ALPHA SYNTHETIC MANAGER'}]
