import base64
import json
from io import BytesIO

import pytest
from PIL import Image

from holdview.chat_images import context, image_file, resolve, upload
from holdview.workflows import Jobs
from test_chat_skills import CatalogRunner, finish


def pasted(store):
    stream = BytesIO(); Image.new('RGB', (24, 18), 'red').save(stream, format='PNG')
    raw = stream.getvalue()
    return upload(store, {'name': 'Screenshot.png', 'data': 'data:image/png;base64,' + base64.b64encode(raw).decode()}), raw


def test_upload_keeps_original_bytes_and_validates_image_paths(store):
    image, raw = pasted(store)
    assert store.path(image['path']).read_bytes() == raw
    assert image['width'] == 24 and image['height'] == 18
    assert resolve(store, [image]) == [image]
    assert image_file(store, image['path']) == store.path(image['path'])
    for path in ('../../private.png', 'claims/captures/other.png', 'chats/images/no-hash.png'):
        with pytest.raises(ValueError): resolve(store, [{**image, 'path': path}])
        with pytest.raises(ValueError): image_file(store, path)
    with pytest.raises(ValueError, match='changed'): resolve(store, [{**image, 'hash': 'incorrect'}])
    with pytest.raises(ValueError, match='five'): resolve(store, [image] * 6)


@pytest.mark.parametrize('data', ['invalid', 'data:image/png;base64,invalid', 'data:text/html;base64,PHNjcmlwdD4=', 'data:image/png;base64,aGVsbG8='])
def test_upload_rejects_non_images(store, data):
    with pytest.raises(ValueError, match='valid PNG'): upload(store, {'data': data})


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_images_reach_every_agent_and_survive_followup_context(demo, agent):
    image, _ = pasted(demo)
    runner = CatalogRunner(); jobs = Jobs(demo, runner)
    try:
        first = finish(jobs, jobs.submit('chat', {'agent': agent, 'images': [image], 'question': ''}))
        assert runner.calls[0][1]['images'] == [demo.path(image['path'])]
        saved = json.loads(demo.path(first['context_paths']['answer']).read_text())
        assert saved['images'] == [image]
        record = next(r for r in demo.records('chats') if r['path'] == first['path'])
        assert record['images'] == [image]
        finish(jobs, jobs.submit('chat', {'agent': agent, 'question': 'What changed?',
            'history': [{'role': 'user', 'text': 'Review this image', 'images': [image]}]}))
        assert runner.calls[1][1]['images'] == [demo.path(image['path'])]
    finally: jobs.close()


def test_group_and_research_replies_deliver_images_to_all_recipients(demo):
    from test_research_chat import saved_run, Runner as ResearchRunner
    image, _ = pasted(demo)
    runner = CatalogRunner(); jobs = Jobs(demo, runner)
    try:
        finish(jobs, jobs.submit('group', {'agent': 'claude', 'participants': ['claude', 'agy'], 'question': 'Compare this image', 'images': [image]}))
        assert len(runner.calls) == 3 and all(call[1]['images'] == [demo.path(image['path'])] for call in runner.calls)
    finally: jobs.close()
    parent = saved_run(demo)
    runner = ResearchRunner(); jobs = Jobs(demo, runner)
    try:
        reply = finish(jobs, jobs.reply({'id': parent['id'], 'call': 'group', 'targets': ['all'], 'question': '', 'images': [image]}))
        assert reply['images'] == [image]
        assert len(runner.calls) == 4 and all(call['images'] == [demo.path(image['path'])] for call in runner.calls)
    finally: jobs.close()


def test_image_context_deduplicates_prior_messages(store):
    image, _ = pasted(store)
    assert context(store, [image], [{'images': [image]}]) == [image]
