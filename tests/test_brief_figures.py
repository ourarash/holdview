import io
import json
import threading
import time
from urllib.parse import quote

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from holdview.brief_figures import _candidates, enrich
from holdview.research import upload_pdf
from holdview.store import digest
from holdview.workflows import Jobs
from holdview.demo import sample_pdf


BODY = '# NVDA\n\n## Cash generation\n\n[Fact] Cash generation funds growth.\n\n## Risks\n\nDebt adds risk.\n'


def pdf(store, pages=1):
    writer = PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    while len(writer.pages) > 1:
        writer.remove_page(1)
    for _ in range(pages - 1):
        writer.add_page(writer.pages[0])
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 40 740 Td (Cash generation - 2026) Tj 0 -20 Td (Cash flow 10, capital spending 8) Tj ET')
    for page in writer.pages:
        page[NameObject('/Contents')] = writer._add_object(stream)
    output = io.BytesIO(); writer.write(output)
    return upload_pdf(store, 'NVDA - source.pdf', output.getvalue(), tickers='NVDA')


def selection(candidate='p1', rect=None):
    return json.dumps({'figures': [{'candidate': candidate, 'rect': rect or [.03, .02, .94, .3],
        'caption': 'Cash generation in 2026', 'reason': 'Shows cash available after spending.', 'after_heading': '## Cash generation'}],
        'reason': 'The source table supports the brief.'})


def test_agent_selects_checks_and_embeds_original_pixels_beside_explanation(demo):
    row = pdf(demo); calls, progress = [], []
    original = demo.path('briefs/NVDA.md').read_bytes() if demo.path('briefs/NVDA.md').exists() else None
    def ask(task, pictures):
        calls.append((task, pictures))
        for image in pictures:
            assert Image.open(image).width > 100
        return selection() if len(calls) == 1 else '{"approved":["c1"],"reason":"Complete table, labels and period are readable."}'
    body, report = enrich(demo, BODY, [row], ask, progress.append, threading.Event())
    assert len(calls) == 2 and len(calls[0][1]) == 1 and len(calls[1][1]) == 2
    assert all(not p.exists() for _, pictures in calls for p in pictures), 'Temporary renders must be cleaned up'
    assert report['status'] == 'completed' and len(report['figures']) == 1
    assert '/api/research/clip.png?id=' in body and '#page=1&clip=' in body
    assert body.index('![') < body.index('## Risks'), 'Keep excerpts next to the relevant explanation'
    assert digest(demo.path(row['path']).read_bytes()) == row['hash']
    assert (demo.path('briefs/NVDA.md').read_bytes() if demo.path('briefs/NVDA.md').exists() else None) == original
    info = json.loads(demo.path(f'research/clips/{report["figures"][0]["id"]}.json').read_text())
    assert info['source_hash'] == row['hash'] and info['page'] == 1
    assert 'Checking 1 crop' in progress[-2]['message']


@pytest.mark.parametrize('chosen,approved', [(selection('outside'), None), (selection(rect=[0, 0, 2, 1]), None),
    (selection(), '{"approved":[],"reason":"Crop loses the relevant footnote."}')])
def test_invalid_or_unapproved_crops_never_reach_the_brief(demo, chosen, approved):
    row = pdf(demo); replies = iter([chosen, approved])
    body, report = enrich(demo, BODY, [row], lambda *_: next(replies), lambda _: None, threading.Event())
    assert body == BODY and report['status'] == 'skipped' and report['notes']
    assert not demo.path('research/clips').exists()


def test_changed_sources_and_passage_only_attachments_are_not_rendered(demo):
    row = pdf(demo)
    def never(*_): raise AssertionError('Must not send ineligible PDF images')
    _, report = enrich(demo, BODY, [{**row, 'selection': True, 'page': 1}], never, lambda _: None, threading.Event())
    assert report['status'] == 'skipped' and 'passage' in report['notes'][0]
    demo.path(row['path']).write_bytes(b'changed')
    _, report = enrich(demo, BODY, [row], never, lambda _: None, threading.Event())
    assert report['status'] == 'skipped' and 'changed' in report['notes'][0]


def test_frozen_page_scope_and_citation_ranking_are_respected(demo, tmp_path):
    row = pdf(demo, 10)
    cited = BODY + f'\n[Source](<{quote(row["path"])}#page=10>)'
    pages, _ = _candidates(demo, [row], cited, tmp_path, threading.Event())
    assert len(pages) == 8 and pages[0]['page'] == 10
    pages, _ = _candidates(demo, [{**row, 'page': 4}], cited, tmp_path, threading.Event())
    assert [p['page'] for p in pages] == [4]


def test_source_changes_between_crop_check_and_save_are_rejected(demo):
    row = pdf(demo); calls = []
    def ask(*_):
        calls.append(1)
        if len(calls) == 1: return selection()
        demo.path(row['path']).write_bytes(b'changed')
        return '{"approved":["c1"],"reason":"Looks complete."}'
    with pytest.raises(ValueError, match='source PDF changed'):
        enrich(demo, BODY, [row], ask, lambda _: None, threading.Event())
    assert not demo.path('research/clips').exists()


@pytest.mark.parametrize('failure', [False, True])
def test_workflow_adds_figures_automatically_and_saves_text_if_visual_call_fails(demo, failure):
    row = pdf(demo)
    class Author:
        def __init__(self): self.calls = []
        def run(self, agent, prompt, **kwargs):
            self.calls.append((prompt, kwargs))
            if len(self.calls) == 1: text = BODY
            elif failure: raise RuntimeError('Vision provider is unavailable')
            elif len(self.calls) == 2: text = selection()
            else: text = '{"approved":["c1"],"reason":"Labels, period and data are intact."}'
            return dict(text=text, agent=agent, model='vision-test')
    author = Author(); jobs = Jobs(demo, author)
    started = jobs.submit('brief', dict(ticker='NVDA', agent='codex', attachments=[row], web=True))
    for _ in range(300):
        result = jobs.get(started['id'])
        if result['status'] not in {'queued', 'running'}: break
        time.sleep(.01)
    assert result['status'] == 'completed', result['error']
    saved = next(r for r in demo.records('briefs') if r['path'] == result['path'])
    assert saved['source_figures']['status'] == ('failed' if failure else 'completed')
    assert len(author.calls) == (2 if failure else 3)
    assert result['roles'] == ['answer', 'figures']
    assert 'Diagrams are optional' in author.calls[0][0]
    assert author.calls[1][1]['images'] and author.calls[1][1]['web'] is False
    assert ('clip.png?id=' in saved['body']) is not failure
    assert '[Fact] Cash generation funds growth.' in saved['body']
    if not failure:
        assert len(result['agent_calls']['figures']['previous_calls']) == 1
    jobs.close()
