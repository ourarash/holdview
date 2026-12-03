import time
from datetime import date,timedelta
from urllib.error import HTTPError
from urllib.request import Request,urlopen

import pytest

from test_web_sources import save_source


def test_prepared_web_source_reader_is_sandboxed_and_archive_download_is_original(app):
    from urllib.parse import quote
    source = save_source(app['store'])
    assert app['api']('/api/state')['web_sources'][0]['available']
    with urlopen(app['url'] + '/api/research/reader?path=' + quote(source['reader'])) as response:
        assert 'sandbox ' in response.headers['Content-Security-Policy']
        assert "default-src 'none'" in response.headers['Content-Security-Policy']
        assert b'Readable source' in response.read()
    with urlopen(app['url'] + '/api/research/archive?path=' + quote(source['archive'])) as response:
        assert response.headers['Content-Disposition'].startswith('attachment;')
        assert response.read() == app['store'].path(source['archive']).read_bytes()
    for path in ('research/web/unregistered.html', '../../settings.md'):
        with pytest.raises(HTTPError) as error:
            urlopen(app['url'] + '/api/research/reader?path=' + quote(path))
        assert error.value.code == 400


def test_legacy_fundamentals_reader_corrects_display_only(app):
    import json
    from urllib.parse import quote
    source = save_source(app['store'])
    source['source_url'] = 'https://olui2.fs.ml.com/RIStocksUI/RIStocksFundamentals.aspx'
    app['store'].write('research/web/NVDA-2026-11-28-metadata.json', json.dumps(source))
    document = '<title>NVDA · Merrill Stock Story</title><body><header><h1>NVDA · Merrill Stock Story</h1></header><main>Saved results</main></body>'
    app['store'].write(source['reader'], document)
    with urlopen(app['url'] + '/api/research/reader?path=' + quote(source['reader'])) as response:
        shown = response.read().decode()
        assert '<title>NVDA · Merrill Fundamentals</title>' in shown
        assert '<header><h1>NVDA · Merrill Fundamentals</h1>' in shown
        assert 'Label corrected' in shown and 'Saved results' in shown
    assert app['store'].path(source['reader']).read_text() == document


def test_real_cli_state_import_journal_and_protected_files(app):
    api=app['api']; state=api('/api/state')
    assert state['demo'] and state['portfolio']['total']==76240
    result=api('/api/journal',{'ticker':'NVDA','action':'hold','reason':'Thesis reaffirmed','recheck':(date.today()+timedelta(days=30)).isoformat()})
    assert result['snapshot']
    assert api('/api/state')['journal'][0]['reason']=='Thesis reaffirmed'
    with pytest.raises(HTTPError) as error:
        api('/api/files/save',{'path':'exports/anything.csv','content':'overwrite','hash':''})
    assert error.value.code==400
    with pytest.raises(HTTPError) as error:
        with urlopen(Request(app['url']+'/api/state',headers={'Host':'attacker.example'})):pass
    assert error.value.code==403


def test_agent_protocol_review_and_failure_are_persisted_or_reported(app):
    api=app['api']
    job=api('/api/jobs',{'kind':'review','ticker':'NVDA','agent':'codex','roles':{'bull':'codex','bear':'codex','risk':'codex'}})
    for _ in range(150):
        result=api('/api/job?id='+job['id'])
        if result['status'] not in {'queued','running'}:break
        time.sleep(.05)
    assert result['status']=='completed',result
    assert (app['workspace']/result['path']).exists()
    assert len(result['models'])==4
    failed=api('/api/jobs',{'kind':'chat','agent':'codex','question':'FAIL_REQUEST'})
    for _ in range(100):
        result=api('/api/job?id='+failed['id'])
        if result['status'] not in {'queued','running'}:break
        time.sleep(.05)
    assert result['status']=='failed'
    assert 'Intentional test failure' in result['error']
