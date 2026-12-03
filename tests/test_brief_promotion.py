import json
import time

import pytest

from holdview.brief_changes import changes_view, resolve_change
from holdview.store import digest, markdown_record, read_record
from holdview.workflows import Jobs

BODY='''# TEST

## Assessment

[Inference] Wait before adding until the recovery produces cash.

[Fact] Earnings beat expectations in the latest quarter.

[Inference] Weak pricing and heavy ship spending remain concerns.

[Inference] Stronger bookings need to become cash after spending.

## What to watch

A sustained surplus after spending would help.
'''


def summary():
    def point(text):return dict(text=text,quote=text)
    return dict(title='Cash still needs to improve',summary='The earnings beat helps; cash generation is still the test.',
        view='Wait before adding',support=point('Earnings beat expectations in the latest quarter.'),
        concern=point('Weak pricing and heavy ship spending remain concerns.'),
        test=point('Stronger bookings need to become cash after spending.'),
        watch=[dict(label='Cash generation',**point('A sustained surplus after spending would help.'))],chart=None)


def saved_answer(store):
    store.write('briefs/TEST.md','# TEST\n\nEarlier brief.')
    payload=dict(policy_status={'policy_known':False},signals=[],attachments=[],added_for_discussion=[])
    store.write('reviews/inputs.md',markdown_record({},'```json\n'+json.dumps(payload)+'\n```'))
    path='chats/answer.md'
    store.write(path,markdown_record(dict(kind='chat',agent='codex',ticker='TEST',evidence='reviews/inputs.md',
        question='Please explain the report.',conversation_id='same-chat',history=[],brief_hash=digest(store.path('briefs/TEST.md').read_bytes())),
        'The saved file remains unchanged because this session is read-only.\n\n'+BODY))
    return dict(path=path,hash=digest(store.path(path).read_bytes()),ticker='TEST',kind='brief')


def finish(jobs,request):
    job=jobs.submit_saved_brief(request)
    for _ in range(300):
        job=jobs.get(job['id'])
        if job['status'] not in {'queued','running'}:return job
        time.sleep(.01)
    raise AssertionError('Brief promotion did not finish')


def test_applying_chat_prepares_verified_visuals_preserves_research_and_supports_undo(store):
    request=saved_answer(store);original=store.path('briefs/TEST.md').read_bytes();transcript=store.path(request['path']).read_bytes()
    class Presenter:
        def run(self,agent,prompt,**kwargs):
            assert 'Do not rewrite the brief, add research' in prompt
            assert BODY in prompt and not kwargs.get('web')
            return dict(text='```holdview-overview\n'+json.dumps(summary())+'\n```',agent=agent,model='test')
    jobs=Jobs(store,Presenter());job=finish(jobs,request)
    assert job['status']=='completed',job['error']
    meta,body=read_record(store.path('briefs/TEST.md'))
    assert body.strip()==BODY.strip() and meta['brief_overview']['support']['quote']
    assert meta['from_discussion']==request['path'] and job['chat_result']['updated_brief']=='briefs/TEST.md'
    assert store.path(request['path']).read_bytes()==transcript
    change=next(c for c in changes_view(store) if c['id']==job['id'])
    resolve_change(store,dict(id=change['id'],hash=change['current_hash'],action='undo'))
    assert store.path('briefs/TEST.md').read_bytes()==original
    jobs.close()


@pytest.mark.parametrize('changed',[False,True])
def test_plain_promotion_can_be_upgraded_but_later_human_edits_are_protected(store,changed):
    request=saved_answer(store)
    raw=read_record(store.path(request['path']))[1]
    store.write('briefs/TEST.md',markdown_record(dict(kind='brief',from_discussion=request['path']),raw+('\nA later human edit.' if changed else '')))
    before=store.path('briefs/TEST.md').read_bytes()
    class Presenter:
        def run(self,agent,prompt,**kwargs):return dict(text='```holdview-overview\n'+json.dumps(summary())+'\n```',agent=agent,model='test')
    jobs=Jobs(store,Presenter());job=finish(jobs,request)
    assert job['status']=='completed',job['error']
    assert job['chat_result']['proposed']==changed
    if changed:assert store.path('briefs/TEST.md').read_bytes()==before
    else:assert read_record(store.path('briefs/TEST.md'))[0]['brief_overview']
    jobs.close()


def test_unverifiable_visuals_never_replace_the_brief(store):
    request=saved_answer(store);before=store.path('briefs/TEST.md').read_bytes()
    class BadPresenter:
        def run(self,agent,prompt,**kwargs):return dict(text='No valid overview returned.',agent=agent,model='test')
    jobs=Jobs(store,BadPresenter());job=finish(jobs,request)
    assert job['status']=='failed' and 'visual summary could not be checked' in job['error']
    assert store.path('briefs/TEST.md').read_bytes()==before
    jobs.close()


def test_promoted_answer_uses_original_and_added_pdf_sources_for_automatic_excerpts(store,monkeypatch):
    request=saved_answer(store)
    original=dict(path='research/original.pdf',hash='original-hash',text='Original dated evidence')
    added=dict(path='research/added.pdf',hash='added-hash',text='Evidence added to the discussion')
    store.write('reviews/inputs.md',markdown_record({},'```json\n'+json.dumps(dict(policy_status={'policy_known':True},signals=[],attachments=[original],added_for_discussion=[added]))+'\n```'))
    seen=[]
    def enrich(store,body,sources,ask,progress,cancel):
        seen.extend(sources)
        report=dict(status='completed',message='Checked the source excerpts.',figures=[],notes=[])
        progress(report)
        return body,report
    monkeypatch.setattr('holdview.brief_figures.enrich',enrich)
    class Presenter:
        def run(self,agent,prompt,**kwargs):return dict(text='```holdview-overview\n'+json.dumps(summary())+'\n```',agent=agent,model='test')
    jobs=Jobs(store,Presenter());job=finish(jobs,request)
    assert job['status']=='completed',job['error']
    assert seen==[original,added]
    assert read_record(store.path('briefs/TEST.md'))[0]['source_figures']['status']=='completed'
    jobs.close()


def test_material_opening_text_and_code_examples_are_not_stripped(store):
    from holdview.discussions import brief_from_answer
    request=saved_answer(store);meta,_=read_record(store.path(request['path']))
    for text in ('An important investment conclusion.\n\n'+BODY,'Example only:\n\n```markdown\n'+BODY+'\n```'):
        store.write(request['path'],markdown_record(meta,text))
        request['hash']=digest(store.path(request['path']).read_bytes())
        assert brief_from_answer(store,request)['body'].strip()==text.strip()
