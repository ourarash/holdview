import json

import pytest

from holdview.demo import sample_pdf
from holdview.file_organization import apply, preview, rollback
from holdview.research import attach_context, pdf_pages, upload_pdf
from holdview.store import Store, digest, markdown_record


def old_report(store):
    raw=sample_pdf();path='research/012345abcdef-PdfLoader_1.pdf'
    store.path(path).write_bytes(raw)
    store.put_rows('research/index.csv',[{'path':path,'name':'Old download.pdf','hash':digest(raw),'pages':'2','tickers':'NVDA','provider':'Synthetic Publisher','report_type':'Research Report','report_date':'2026-11-20','uploaded':'2026-11-21'}])
    return path,raw


def test_migration_preserves_original_identity_bytes_context_and_restart(store):
    path,raw=old_report(store)
    old_review='reviews/review-NVDA-20261101T000000000000Z-abc.md'
    store.write(old_review,markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-01','attachments':[{'path':path,'hash':digest(raw)}]},'Earlier saved opinion'))
    before=store.path(old_review).read_bytes()
    plan=preview(store)
    assert any(m['new'].startswith('research/NVDA/reports/') for m in plan['moves'])
    result=apply(store,plan['signature'])
    assert result['moved']==2
    fresh=Store(store.root)
    assert fresh.path(path).read_bytes()==raw
    assert fresh.path(old_review).read_bytes()==before
    assert fresh.records('reviews')[0]['path']==old_review
    assert fresh.records('reviews')[0]['location'].startswith('reviews/NVDA/')
    assert pdf_pages(fresh,path)[0]['text']
    assert attach_context(fresh,[{'path':path,'hash':digest(raw)}])[0]['hash']==digest(raw)
    assert upload_pdf(fresh,'Another supplied name.pdf',raw)['duplicate']
    assert not preview(fresh)['moves']
    rollback(fresh,result['manifest'])
    assert (store.root/path).read_bytes()==raw and (store.root/old_review).read_bytes()==before


def test_preview_is_guarded_and_partial_move_failure_rolls_back(store,monkeypatch):
    import holdview.file_organization as module
    path,raw=old_report(store)
    store.write('reviews/review-NVDA-old.md',markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-01'},'Saved review'))
    plan=preview(store)
    with pytest.raises(ValueError,match='fresh'):apply(store,'stale')
    replace=module.os.replace
    def fail(source,target):
        if '/reviews/NVDA/' in str(target):raise OSError('Simulated interrupted move')
        return replace(source,target)
    monkeypatch.setattr(module.os,'replace',fail)
    with pytest.raises(OSError,match='Simulated'):apply(store,plan['signature'])
    assert (store.root/path).read_bytes()==raw
    assert json.loads((store.root/'research/aliases.json').read_text())=={}


def test_untrusted_alias_cannot_escape_workspace(store):
    store.write('research/aliases.json',json.dumps({'research/old.pdf':'../../outside.pdf'}))
    with pytest.raises(ValueError,match='inside'):store.path('research/old.pdf')
    store.write('research/aliases.json',json.dumps({'research/a.pdf':'research/b.pdf','research/b.pdf':'research/a.pdf'}))
    with pytest.raises(ValueError,match='loops'):store.path('research/a.pdf')


def test_new_imports_use_printed_metadata_and_keep_opaque_input_unfiled(store):
    from holdview.pdf_identity import prepare_pdf
    import io
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject,NameObject
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 16 Tf 40 760 Td (CFRA Stock Report) Tj 0 -24 Td (Ticker: NVDA) Tj 0 -24 Td (Report Date: 2026-11-20) Tj ET')
    writer.pages[0][NameObject('/Contents')]=writer._add_object(stream)
    output=io.BytesIO();writer.write(output);raw=output.getvalue()
    proposed=prepare_pdf(store,'PdfLoader_2.pdf',raw)
    assert proposed['tickers']=='NVDA' and proposed['provider']=='CFRA'
    assert proposed['metadata_evidence']['tickers']['page']==1
    result=upload_pdf(store,'PdfLoader_2.pdf',raw)
    assert result['path']=='research/NVDA/reports/2026-11-20 - CFRA - Stock Report.pdf'
    assert result['original_name']=='PdfLoader_2.pdf' and store.path(result['path']).read_bytes()==raw
    unknown=prepare_pdf(store,'NVDA-2026-11-20.pdf',sample_pdf())
    assert unknown['tickers']=='' and unknown['report_date']==''
    opaque=prepare_pdf(store,'PdfLoader_1.pdf',sample_pdf())
    assert opaque['location'].startswith('research/unfiled/') and 'PdfLoader' not in opaque['location']


def test_restart_recovers_a_process_interrupted_between_moves(store):
    import os
    from holdview.store import now
    path,raw=old_report(store)
    store.write('reviews/review-NVDA-old.md',markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-01'},'Saved review'))
    plan=preview(store);manifest='research/migrations/interrupted.json'
    ledger={**plan,'created':now(),'index_before':store.path('research/index.csv').read_text(),'status':'prepared'}
    store.write(manifest,json.dumps(ledger))
    store.write('research/aliases.json',json.dumps({m['old']:m['new'] for m in plan['moves']}))
    move=plan['moves'][0];target=store.root/move['new'];target.parent.mkdir(parents=True,exist_ok=True)
    os.replace(store.root/move['old'],target)
    fresh=Store(store.root)
    assert fresh.path(path).read_bytes()==raw
    assert preview(fresh)['pending_migration']==manifest
    rollback(fresh,manifest)
    assert (store.root/path).read_bytes()==raw
    assert json.loads((store.root/'research/aliases.json').read_text())=={}


def test_multicompany_collisions_and_later_research_guard_rollback(store):
    import io
    from pypdf import PdfWriter
    from holdview.files import rename_file
    raw=sample_pdf()
    one=upload_pdf(store,'shared.pdf',raw,tickers='NVDA,ORCL')
    assert one['path'].startswith('research/shared/')
    writer=PdfWriter(clone_from=io.BytesIO(raw));writer.add_metadata({'/Title':'Separate contents'})
    output=io.BytesIO();writer.write(output)
    two=upload_pdf(store,'shared.pdf',output.getvalue(),tickers='NVDA,ORCL')
    assert two['path']!=one['path'] and '(2)' in two['path']
    rename_file(store,one['path'],'My corrected title.pdf',one['hash'])
    assert upload_pdf(store,'A different download.pdf',raw)['name']=='My corrected title.pdf'
    plan=preview(store);result=apply(store,plan['signature'])
    store.write('notes/later-research.md','A later saved discussion with source links.')
    with pytest.raises(ValueError,match='later research'):rollback(store,result['manifest'])
    assert store.path(one['path']).read_bytes()==raw


def test_capture_bundle_and_reopened_review_keep_their_original_references(store):
    from holdview.web_sources import saved_web_sources
    from holdview.workflows import Jobs
    archive='research/web/capture-original.html';reader='research/web/capture-reader.html';context='research/web/capture-source.md'
    for path,body in [(archive,'<html>Original saved page</html>'),(reader,'Readable original'),(context,'# Prepared source\n\nOriginal text.')]:store.write(path,body)
    store.write('research/web/capture-metadata.json',json.dumps({'ticker':'NVDA','kind':'merrill_stock_story','captured':'2026-11-20','source_url':'https://example.com/original','archive':archive,'reader':reader,'context':context,'hash':digest(store.path(archive).read_bytes())}))
    ident='20261120T000000000000Z-abcdef12';old='reviews/review-NVDA-'+ident+'.md'
    store.write(old,markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-20','attachments':[{'path':context,'hash':digest(store.path(context).read_bytes())}]},'Saved source-backed opinion'))
    plan=preview(store);result=apply(store,plan['signature'])
    fresh=Store(store.root);source=saved_web_sources(fresh)[0]
    assert source['available'] and source['context']==context
    assert '/NVDA/captures/' in str(fresh.path(context))
    assert fresh.path(archive).read_text()=='<html>Original saved page</html>'
    assert Jobs(fresh).get(ident)['path']==old
    rollback(fresh,result['manifest'])
    assert saved_web_sources(fresh)[0]['available']
