import io
from datetime import timedelta

import pytest
from pypdf import PdfWriter

from holdview.demo import sample_pdf
from holdview.file_catalog import catalog,input_signature
from holdview.report_details import update_report
from holdview.research import upload_pdf,save_edit
from holdview.store import digest,markdown_record,now


def entry(store,path):
    return next(r for r in catalog(store) if r['path']==path)


def test_registered_web_archives_are_company_files_with_separate_text_versions(store):
    from test_web_original import save_capture
    older=save_capture(store,stamp='2026-11-29')
    newer=save_capture(store,stamp='2026-11-30')
    before=store.path(newer['archive']).read_bytes()
    files={row['path']:row for row in catalog(store)}
    original=files[newer['archive']];text=files[newer['context']]
    assert original['role']=='capture_archive' and original['type']=='mhtml'
    assert original['group']=='company' and original['tickers']==['NVDA']
    assert 'Original page' in original['title'] and 'Extracted text' in text['title']
    assert original['capture_context']==newer['context'] and text['capture_archive']==newer['archive']
    assert not original['editable'] and not original['renameable']
    assert files[older['archive']]['latest_path']==newer['archive']
    assert files[older['context']]['latest_path']==newer['context']
    assert store.path(newer['archive']).read_bytes()==before
    store.path(newer['archive']).unlink()
    assert newer['archive'] not in {row['path'] for row in catalog(store)}


def test_legacy_run_shortcuts_stay_in_data_without_hiding_user_notes(store):
    store.write('notes/orcl-review-run.md','# Review\n\nJob: 20261128T152216195741Z-685d4e9e\n')
    store.write('notes/morning-run.md','# Notes from my morning run\n\nRead the new report.')
    assert entry(store,'notes/orcl-review-run.md')['group']=='data'
    assert entry(store,'notes/morning-run.md')['group']=='research'


def pdf(store,name,day='',tickers='',provider='',series=''):
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()));writer.add_metadata({'/Title':name})
    data=io.BytesIO();writer.write(data)
    result=upload_pdf(store,name+'.pdf',data.getvalue(),day,tickers=tickers)
    return update_report(store,{'path':result['path'],'hash':result['hash'],'tickers':tickers,'report_date':day,'provider':provider,'report_type':series,'confirmed':True})


def test_catalog_uses_explicit_company_metadata_and_never_infers_report_dates(store):
    report=pdf(store,'NVDA CFRA filename alone')
    row=entry(store,report['path'])
    assert row['group']=='research' and not row['tickers']
    assert row['freshness']=='unknown' and 'not inferred from upload' in row['freshness_reason']
    original=store.path(report['path']).read_bytes()
    update_report(store,{'path':report['path'],'hash':report['hash'],'tickers':'NVDA','report_date':'','confirmed':True})
    assert entry(store,report['path'])['group']=='company'
    assert store.path(report['path']).read_bytes()==original
    with pytest.raises(ValueError,match='confirmation'):
        update_report(store,{'path':report['path'],'hash':report['hash']})


def test_report_company_can_come_from_a_hash_matching_saved_review_attachment(store):
    report=pdf(store,'Report with no ticker metadata')
    meta={'kind':'review','ticker':'ORCL','created':'2026-11-28T15:44:00Z',
          'attachments':[{'path':report['path'],'hash':report['hash']}]}
    store.write('reviews/linked-source.md',markdown_record(meta,'Saved review'))
    row=entry(store,report['path'])
    assert row['group']=='company' and row['tickers']==['ORCL']
    meta['attachments'][0]['hash']='different-source-bytes'
    store.write('reviews/linked-source.md',markdown_record(meta,'Saved review'))
    assert entry(store,report['path'])['group']=='research'


def test_same_day_review_titles_include_local_creation_time(store):
    for name,at in [('morning','2026-11-28T15:22:00Z'),('later','2026-11-28T15:44:00Z')]:
        store.write('reviews/'+name+'.md',markdown_record({'kind':'review','ticker':'ORCL','created':at},'Saved review'))
    assert entry(store,'reviews/morning.md')['title'] != entry(store,'reviews/later.md')['title']


def test_pdf_superseding_requires_same_publisher_series_ticker_and_known_dates(store):
    today=store.today();old=(today-timedelta(days=400)).isoformat()
    prior=pdf(store,'Old stock report',old,'NVDA','CFRA','Stock Report')
    other=pdf(store,'New earnings note',today.isoformat(),'NVDA','CFRA','Earnings Note')
    assert entry(store,prior['path'])['freshness']=='stale'
    current=pdf(store,'New stock report',today.isoformat(),'NVDA','CFRA','Stock Report')
    row=entry(store,prior['path'])
    assert row['freshness']=='superseded' and row['latest_path']==current['path']
    assert old in row['freshness_reason'] and today.isoformat() in row['freshness_reason']
    assert entry(store,other['path'])['freshness']=='current'


def test_new_upload_of_an_old_report_does_not_invalidate_a_review(store):
    day=store.today().isoformat()
    store.write('reviews/review-NVDA-synthetic.md',markdown_record({'kind':'review','ticker':'NVDA','created':now(),'inputs_signature':input_signature(store,'NVDA')},'Saved analysis'))
    pdf(store,'Old published report',(store.today()-timedelta(days=30)).isoformat(),'NVDA','CFRA','Stock Report')
    assert entry(store,'reviews/review-NVDA-synthetic.md')['freshness']=='current'
    yesterday=(store.today()-timedelta(days=1)).isoformat()
    store.write('briefs/NVDA.md',markdown_record({'kind':'brief','ticker':'NVDA','created':yesterday},'# NVDA'))
    pdf(store,'New published report',day,'NVDA','Morningstar','Equity Report')
    row=entry(store,'briefs/NVDA.md')
    assert row['freshness']=='new_evidence' and row['freshness_label']=='New report'
    assert yesterday in row['freshness_reason'] and day in row['freshness_reason']


def test_signatures_compare_scoped_decimal_facts_and_ignore_snapshot_churn(demo):
    before=input_signature(demo,'NVDA');snap=demo.snapshot()
    fields=list(snap['positions'][0]);positions=snap['positions']
    for row in positions:
        row['shares']=row['shares']+'.00' if '.' not in row['shares'] else row['shares']+'00'
        row['as_of']='2026-11-28'
    demo.put_rows('snapshots/'+snap['id']+'-positions.csv',positions,fields)
    assert input_signature(demo,'NVDA')==before
    # A new snapshot ID with identical facts must not invalidate the review.
    index=demo.rows('snapshots/index.csv');copy={**index[-1],'id':'synthetic-identical-snapshot','created':now()}
    for kind in ('positions','lots','accounts'):
        demo.put_rows('snapshots/'+copy['id']+'-'+kind+'.csv',demo.rows('snapshots/'+snap['id']+'-'+kind+'.csv'))
    demo.put_rows('snapshots/index.csv',index+[copy])
    assert input_signature(demo,'NVDA')==before
    snap=demo.snapshot();positions=snap['positions']
    meta={'kind':'review','ticker':'NVDA','created':now(),'inputs_signature':before}
    demo.write('reviews/review-NVDA-stable.md',markdown_record(meta,'Saved analysis'))
    transactions=demo.rows('transactions.csv')
    transactions.append({**transactions[0],'ticker':'MSFT','shares':'17'})
    demo.put_rows('transactions.csv',transactions)
    assert entry(demo,'reviews/review-NVDA-stable.md')['freshness']=='current'
    row=next(r for r in positions if r['ticker']=='NVDA');row['shares']='999'
    demo.put_rows('snapshots/'+snap['id']+'-positions.csv',positions,fields)
    assert entry(demo,'reviews/review-NVDA-stable.md')['freshness']=='changed'


def test_partial_update_keeps_old_reviewer_dates_and_relevant_input_flags(demo):
    yesterday=(demo.today()-timedelta(days=2)).isoformat()
    original=input_signature(demo,'NVDA')
    demo.write('reviews/review-NVDA-partial.md',markdown_record({'kind':'review','ticker':'NVDA','created':now(),'inputs_signature':original,'retained_contexts':{'bull':{'created':yesterday,'inputs_signature':{**original,'lots':'synthetic-earlier-hash'}}}},'Saved partial analysis'))
    row=entry(demo,'reviews/review-NVDA-partial.md')
    assert row['freshness']=='changed' and 'Bull pass' in row['freshness_reason'] and yesterday in row['freshness_reason']
    demo.put_rows('filings/events.csv',[{'ticker':'NVDA','form':'10-Q','date':(demo.today()-timedelta(days=1)).isoformat(),'url':'https://example.com/filing'}])
    row=entry(demo,'reviews/review-NVDA-partial.md')
    assert 'Bull pass' in row['freshness_reason'] and 'new filing' in row['freshness_reason']


def test_different_review_focus_and_digest_sources_are_not_superseded(store):
    for name,focus in [('older','Tax placement'),('newer','Business outlook')]:
        store.write('reviews/review-NVDA-'+name+'.md',markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-27T10:00:00+00:00' if name=='older' else now(),'focus':focus},'Saved analysis'))
    assert not entry(store,'reviews/review-NVDA-older.md')['older']
    # A manual edit is a recorded update time, not a guessed upload/report date.
    store.write('briefs/NVDA.md',markdown_record({'kind':'brief','ticker':'NVDA','created':'2025-01-01'},'# Old note'))
    old=store.path('briefs/NVDA.md').read_text()
    assert entry(store,'briefs/NVDA.md')['freshness']=='stale'
    save_edit(store,'briefs/NVDA.md',old+'\nA manual update.',digest(old))
    assert entry(store,'briefs/NVDA.md')['freshness']=='current'


def test_capture_times_compare_instants_and_legacy_null_context_is_unavailable(store):
    from test_web_sources import save_source
    save_source(store)
    path='reviews/review-NVDA-legacy.md'
    meta={'kind':'review','ticker':'NVDA','created':'2026-11-28T12:00:00Z',
          'retained_contexts':{'bull':{'created':'2026-11-28T12:00:00Z','snapshot':None,'inputs_signature':None,'attachments':None}}}
    store.write(path,markdown_record(meta,'Saved analysis'))
    assert entry(store,path)['freshness']=='current', 'Identical instants are not newer, including Z versus +00:00'
    meta['retained_contexts']['bull']['created']='2026-11-28T02:00:00-08:00'
    store.write(path,markdown_record(meta,'Saved analysis'))
    row=entry(store,path)
    assert row['freshness']=='new_evidence' and 'Bull pass' in row['freshness_reason']
