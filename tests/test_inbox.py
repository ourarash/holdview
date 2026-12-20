import io
import os
from pathlib import Path
from datetime import timedelta

import pytest
from pypdf import PdfWriter

from holdview.inbox import Inbox
from holdview.store import digest
from test_merrill import FIXTURES, change


def populated(store, tmp_path):
    folder=tmp_path/'watched';folder.mkdir()
    for name in ('holdings.csv','lots.csv','activity.csv','realized.csv'):
        (folder/name).write_bytes((FIXTURES/name).read_bytes())
    (folder/'holdings (1).csv').write_bytes((folder/'holdings.csv').read_bytes())
    # Same exact header, only the taxable account; all figures are synthetic.
    one=change('holdings.csv', lambda rows: rows.__setitem__(slice(1,None), [r for r in rows[1:] if r[7]=='SYNTH-TAX-001']))[0]['content']
    (folder/'holdings-taxable-only.csv').write_text(one)
    (folder/'unrecognized.csv').write_text('Unknown,Header\nthis,is untouched\n')
    writer=PdfWriter();writer.add_blank_page(width=200,height=200)
    buf=io.BytesIO();writer.write(buf)
    (folder/'optional.pdf').write_bytes(buf.getvalue())
    inbox=Inbox(store);inbox.configure(str(folder))
    return inbox,folder


def test_inbox_exact_detection_dedup_supersede_preview_and_safe_clean_copy(store,tmp_path):
    inbox,folder=populated(store,tmp_path)
    before={p.name:p.read_bytes() for p in folder.iterdir()}
    scan=inbox.scan()
    assert {r['kind'] for r in scan['candidates']}=={'positions','lots','transactions','realized','unknown','pdf'}
    assert len(scan['selected'])==4
    assert scan['preview']['summary']['reconciliation_failures']==[]
    assert next(r for r in scan['candidates'] if r['name']=='holdings-taxable-only.csv')['superseded']
    assert next(r for r in scan['candidates'] if r['kind']=='positions' and not r['superseded'])['copies']
    result=inbox.import_selected(scan['selected'])
    assert result['summary']['positions']==6 and result['summary']['lots']==7
    assert before=={p.name:p.read_bytes() for p in folder.iterdir()}
    originals=list(store.path('exports').glob('*.csv'))
    names={p.name for p in originals}
    assert any(n.startswith('Holdings_2026-11-27_') for n in names)
    assert any(n.startswith('TaxLots_2026-11-27_') for n in names)
    assert len(store.rows('inbox/imports.csv'))==4
    assert all(store.path(r['archive']).read_bytes()==before[r['original_name']] for r in store.rows('inbox/imports.csv'))
    after=inbox.scan()
    assert not after['selected']
    assert not store.rows('research/index.csv'), 'PDFs are never auto-imported'
    assert any(r['kind']=='unknown' for r in after['candidates'])


def test_pdf_requires_confirmation_and_ticker_with_unknown_date_preserved(store,tmp_path):
    inbox,folder=populated(store,tmp_path)
    ident=next(r['id'] for r in inbox.scan()['candidates'] if r['kind']=='pdf')
    with pytest.raises(ValueError,match='confirmation'):
        inbox.import_pdf({'id':ident,'tickers':'TEST-A'})
    with pytest.raises(ValueError,match='ticker'):
        inbox.import_pdf({'id':ident,'confirmed':True})
    result=inbox.import_pdf({'id':ident,'confirmed':True,'tickers':'TEST-A','report_date':'','source_url':'https://example.com/report'})
    assert result['report_date']=='' and result['tickers']=='TEST-A'
    assert result['source_url']=='https://example.com/report'
    assert store.path(result['path']).read_bytes()==(folder/'optional.pdf').read_bytes()
    assert not any(r['id']==ident for r in inbox.scan()['candidates'])


def test_unknown_csv_and_old_files_are_not_imported(store,tmp_path):
    inbox,folder=populated(store,tmp_path)
    scan=inbox.scan()
    unknown=next(r['id'] for r in scan['candidates'] if r['kind']=='unknown')
    with pytest.raises(ValueError,match='recognized'):
        inbox.import_selected([unknown])
    old=folder/'old.csv';old.write_bytes((FIXTURES/'holdings.csv').read_bytes())
    os.utime(old,(1,1))
    assert not any(r['name']=='old.csv' for r in inbox.scan()['candidates'])


def test_old_background_scan_cannot_supply_cache_after_folder_change(store,tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    old=tmp_path/'old';old.mkdir()
    new=tmp_path/'new';new.mkdir()
    inbox=Inbox(store);inbox.configure(str(old))
    started,release=Event(),Event()
    original=Path.iterdir

    def delayed(path):
        if path==old:
            started.set()
            assert release.wait(5)
        return original(path)

    monkeypatch.setattr(Path,'iterdir',delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending=pool.submit(inbox.scan)
        try:
            assert started.wait(5)
            inbox.configure(str(new))
        finally:
            release.set()
        pending.result(timeout=5)
    assert inbox.scan(use_cache=True)['folder']==str(new)


def test_changed_files_and_bad_reconciliation_stop_without_import(store,tmp_path):
    inbox,folder=populated(store,tmp_path)
    bad=change('lots.csv',lambda rows:rows[1].__setitem__(9,'999'))[0]['content']
    (folder/'lots.csv').write_text(bad)
    result=inbox.scan()
    assert result['error'].startswith('this needs')
    with pytest.raises(ValueError):
        inbox.import_selected(result['selected'])
    assert not store.rows('snapshots/index.csv')
    assert not store.rows('exports/imports.csv')


def test_pdf_can_explicitly_fulfill_a_request_but_wrong_ticker_stops_before_copy(store,tmp_path):
    from holdview.evidence_requests import ingest_requests,requests_view
    from test_evidence_requests import emit,suggestion
    inbox,folder=populated(store,tmp_path)
    _,requests,_=ingest_requests(store,emit([suggestion(ticker='TEST-A',source='merrill_research',need='A CFRA report',match={'provider':'CFRA'})]))
    ident=next(r['id'] for r in inbox.scan()['candidates'] if r['kind']=='pdf')
    data={'id':ident,'confirmed':True,'tickers':'OTHER','report_date':store.today().isoformat(),'fulfills':[requests[0]['id']]}
    with pytest.raises(ValueError,match='ticker'):
        inbox.import_pdf(data)
    assert not store.rows('research/index.csv')
    imported=inbox.import_pdf({**data,'tickers':'TEST-A'})
    requests_view(store)
    import json
    saved=json.loads(store.path('evidence/requests.json').read_text())
    assert saved[requests[0]['id']]['status']=='fetched'
    assert saved[requests[0]['id']]['attachments'][0]['path']==imported['path']
    assert store.path(imported['path']).read_bytes()==(folder/'optional.pdf').read_bytes()
