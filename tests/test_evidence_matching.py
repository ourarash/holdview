import io
import json
from datetime import timedelta

import pytest
from pypdf import PdfWriter

from holdview.demo import sample_pdf
from holdview.evidence_requests import ingest_requests,requests_view
from holdview.evidence_matches import confirm_saved_source,confirmed_sources
from holdview.merrill_import import import_pack
from holdview.research import upload_pdf
from holdview.workflows import Jobs
from test_evidence_requests import emit,suggestion
from test_merrill import files
from test_workflows import RecordingRunner


def request(store,**changes):
    _,rows,notes=ingest_requests(store,emit([suggestion(source='merrill_research',need='CFRA stock report',affects=['bear'],match={'provider':'CFRA'},**changes)]),requested_by='synthetic-review')
    assert not notes
    return rows[0]


def status(store,row):
    requests_view(store)
    return json.loads(store.path('evidence/requests.json').read_text())[row['id']]


def report(store,name,url=''):
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()));writer.add_metadata({'/Title':name})
    output=io.BytesIO();writer.write(output)
    return upload_pdf(store,name,output.getvalue(),store.today().isoformat(),tickers='NVDA',source_url=url)


def test_same_ticker_and_date_do_not_satisfy_a_named_document_without_confirmation(demo):
    row=request(demo)
    wrong=report(demo,'NVDA Morningstar.pdf')
    correct=report(demo,'NVDA CFRA.pdf')
    originals={r['path']:demo.path(r['path']).read_bytes() for r in (wrong,correct)}
    assert status(demo,row)['status']=='open'
    data={'path':correct['path'],'fulfills':[row['id']],'tickers':'NVDA','report_date':demo.today().isoformat()}
    with pytest.raises(ValueError,match='confirmation'):
        confirm_saved_source(demo,data)
    confirm_saved_source(demo,{**data,'confirmed':True})
    resolved=status(demo,row)
    assert resolved['status']=='fetched' and resolved['attachments']==[{'path':correct['path'],'hash':correct['hash']}]
    assert originals=={r['path']:demo.path(r['path']).read_bytes() for r in (wrong,correct)}
    jobs=Jobs(demo,RecordingRunner())
    default,_=jobs.context('NVDA')
    assert any(r['path']==correct['path'] for r in json.loads(default)['attachments'])
    explicit,_=jobs.context('NVDA',[])
    assert not json.loads(explicit)['attachments'], 'Explicit source choices override the defaults'
    jobs.close()


def test_exact_source_url_can_match_but_another_url_cannot(demo):
    url='https://example.com/original-research'
    _,rows,_=ingest_requests(demo,'Original source: '+url+'\n'+emit([suggestion(source='web',url=url,need='The original research',match={'not_before':(demo.today()-timedelta(days=7)).isoformat()})]))
    row=rows[0]
    report(demo,'NVDA wrong.pdf','https://example.com/another-report')
    assert status(demo,row)['status']=='open'
    correct=report(demo,'NVDA right.pdf',url)
    assert status(demo,row)['attachments'][0]['path']==correct['path']


def test_confirmation_checks_provider_dates_ticker_and_hash(demo):
    row=request(demo)
    pdf=report(demo,'NVDA saved.pdf')
    reports=demo.rows('research/index.csv')
    next(r for r in reports if r['path']==pdf['path'])['provider']='Morningstar'
    demo.put_rows('research/index.csv',reports,list(dict.fromkeys(k for r in reports for k in r)))
    data={'path':pdf['path'],'fulfills':[row['id']],'tickers':'NVDA','report_date':demo.today().isoformat(),'confirmed':True}
    with pytest.raises(ValueError,match='provider'):
        confirm_saved_source(demo,data)
    with pytest.raises(ValueError,match='ticker'):
        confirm_saved_source(demo,{**data,'tickers':'MSFT'})
    with pytest.raises(ValueError,match='ticker, date and source URL text'):
        confirm_saved_source(demo,{**data,'tickers':['NVDA']})
    demo.path(pdf['path']).write_bytes(b'%PDF-changed')
    with pytest.raises(ValueError,match='unchanged'):
        confirm_saved_source(demo,data)


def test_recent_code_request_needs_a_known_recent_report_date(demo):
    row=next(r for r in requests_view(demo)['requests'] if r['ticker']=='NVDA' and r['type']=='research')
    pdf=report(demo,'NVDA candidate.pdf')
    with pytest.raises(ValueError,match='report date'):
        confirm_saved_source(demo,{'path':pdf['path'],'fulfills':[row['id']],'tickers':'NVDA','report_date':'','confirmed':True})
    assert status(demo,row)['status']=='open'


def test_realized_import_only_resolves_matching_ticker_and_year(store):
    import_pack(store,files('holdings.csv','lots.csv'))
    rows=[]
    for ticker,year in [('TEST-A',2026),('TEST-A',2025),('TEST-ETF',2026)]:
        _,accepted,notes=ingest_requests(store,emit([suggestion(ticker=ticker,source='merrill_realized',need='Realized lot history '+ticker+str(year),match={'tax_year':year})]))
        assert not notes;rows.extend(accepted)
    import_pack(store,files('realized.csv'))
    resolved=status(store,rows[0])
    assert resolved['status']=='fetched' and resolved['realized_rows']==2 and resolved['source_hashes']
    assert status(store,rows[1])['status']=='open'
    assert status(store,rows[2])['status']=='open', 'No matching lots means unavailable, never zero'
    assert all(r.get('source_hash') for r in store.rows('realized.csv'))
    _,later,_=ingest_requests(store,emit([suggestion(ticker='TEST-A',source='merrill_realized',need='Refresh the realized history again',match={'tax_year':2026})]))
    assert status(store,later[0])['status']=='open', 'An older import cannot pretend to be newly fetched'


def test_match_constraints_are_part_of_request_identity_and_realized_date_bounds(store):
    import_pack(store,files('holdings.csv','lots.csv'))
    _,rows,notes=ingest_requests(store,emit([
        suggestion(ticker='TEST-A',source='merrill_realized',need='Tax records',match={'tax_year':2026}),
        suggestion(ticker='TEST-A',source='merrill_realized',need='Tax records',match={'tax_year':2026,'not_before':'2026-11-21'}),
    ]))
    assert not notes and rows[0]['id']!=rows[1]['id']
    import_pack(store,files('realized.csv'))
    assert status(store,rows[0])['status']=='fetched'
    assert status(store,rows[1])['status']=='open'
