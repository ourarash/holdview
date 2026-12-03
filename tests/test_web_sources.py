import json

import pytest

from holdview.research import attach_context
from holdview.store import digest
from holdview.web_sources import saved_web_sources


def save_source(store, *, ticker='NVDA', stamp='2026-11-28', kind='merrill_stock_story'):
    """Synthetic capture: no broker session, holdings or balances."""
    base = f'research/web/{ticker}-{stamp}'
    archive = b'Synthetic single-file archive. Hidden script must not enter agent context.'
    record = {'ticker': ticker, 'kind': kind, 'captured': stamp + 'T12:00:00+00:00',
              'source_url': 'https://example.com/stock-story/' + ticker,
              'archive': base + '.mhtml', 'reader': base + '-reader.html',
              'context': base + '-context.md', 'hash': digest(archive)}
    store.path(record['archive']).parent.mkdir(parents=True, exist_ok=True)
    store.path(record['archive']).write_bytes(archive)
    store.write(record['reader'], '<!doctype html><title>Synthetic Stock Story</title><h1>Readable source</h1>')
    store.write(record['context'], '# Prepared source note\nSynthetic dated facts.\n')
    store.write(base + '-metadata.json', json.dumps(record))
    return record


def test_prepared_source_freezes_note_and_archive_identity_without_browser_state(store):
    source = save_source(store)
    assert saved_web_sources(store)[0]['available']
    evidence, = attach_context(store, [{'path': source['context']}])
    assert evidence['captured'] == source['captured']
    assert evidence['source_url'] == source['source_url']
    assert evidence['hash'] == digest(store.path(source['context']).read_bytes())
    assert evidence['archive_hash'] == source['hash']
    assert 'Synthetic dated facts' in evidence['text']
    assert 'Hidden script' not in evidence['text']
    store.path(source['archive']).write_text('Changed archive')
    with pytest.raises(ValueError, match='unchanged original'):
        attach_context(store, [{'path': source['context']}])


def test_unavailable_sources_and_invalid_paths_are_explicit(store):
    source = save_source(store)
    store.path(source['reader']).unlink()
    assert not saved_web_sources(store)[0]['available']
    path = store.path('research/web/NVDA-2026-11-28-metadata.json')
    source['context'] = 'research/web/../../../outside.md'
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError):
        saved_web_sources(store)


def test_legacy_fundamentals_label_is_corrected_without_rewriting_cited_evidence(store):
    source = save_source(store)
    path = store.path('research/web/NVDA-2026-11-28-metadata.json')
    source.update(name='NVDA · Merrill Stock Story', source_url='https://olui2.fs.ml.com/RIStocksUI/RIStocksFundamentals.aspx')
    path.write_text(json.dumps(source))
    originals = {key: store.path(source[key]).read_bytes() for key in ('archive', 'reader', 'context')}
    corrected, = saved_web_sources(store)
    assert corrected['name'] == 'NVDA · Merrill Fundamentals'
    assert corrected['kind'] == 'merrill_fundamentals'
    attached, = attach_context(store, [{'path': corrected['context']}])
    assert attached['kind'] == 'merrill_fundamentals'
    assert 'incorrect Stock Story label' in attached['identity_note']
    assert all(store.path(source[key]).read_bytes() == raw for key, raw in originals.items())


def test_unnamed_generic_capture_does_not_default_to_merrill(store):
    save_source(store, kind='web_capture')
    assert saved_web_sources(store)[0]['name'] == 'NVDA · Saved web page'
