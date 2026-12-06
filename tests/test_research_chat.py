import json
import re
import threading
import time

import pytest

from holdview.job_activity import save_run
from holdview.research_threads import start_thread, record_event
from holdview.store import now, markdown_record
from holdview.workflows import Jobs


def saved_run(store, legacy=False):
    job = dict(id='research-chat-test', kind='brief', ticker='NVDA', status='completed', created=now(),
        roles=['bull','bear','risk','answer'], agent_calls={}, models=[], drafts={}, threads=[], activities=[],
        progress=[], text='Saved author answer', path='briefs/NVDA.md', agent_instructions='Original shared instructions.',
        provenance={'evidence':'reviews/frozen-chat.md', 'attachments':[]})
    store.write('reviews/frozen-chat.md', markdown_record({}, '# Frozen evidence\n\nUNIQUE_FROZEN_EVIDENCE'))
    store.write('briefs/NVDA.md', '# Untouched saved brief')
    for role, agent in [('bull','claude'),('bear','codex'),('risk','agy'),('answer','codex')]:
        request = 'Original task for '+role
        job['agent_calls'][role] = dict(agent=agent,status='completed',reported_model='model-'+role,
            task=request,effort='high',web=False)
        job['models'].append(dict(role=role,agent=agent,model='model-'+role))
        job['drafts'][role] = 'Original '+role+' analysis'
        if not legacy:
            thread = start_thread(store,job,role,agent,'UNIQUE_FROZEN_EVIDENCE\n'+request)
            job['agent_calls'][role]['call_id'] = thread['id']
            record_event(store,thread,dict(type='call.completed',text=job['drafts'][role],model='model-'+role))
    save_run(store,job)
    return job


def wait(jobs, ident):
    for _ in range(500):
        result = jobs.get(ident)
        if result['status'] not in {'queued','running'}:
            return result
        time.sleep(.01)
    raise AssertionError('Reply did not finish')


class Runner:
    def __init__(self):
        self.calls=[]
        self.lock=threading.Lock()

    def run(self,agent,prompt,**kwargs):
        role=re.search(r'original role: (\w+)\.',prompt)[1]
        with self.lock:
            self.calls.append(dict(agent=agent,prompt=prompt,role=role,**kwargs))
        kwargs['on_event']({'type':'response.delta','item_id':'reply','text':'Visible streamed reply'})
        return {'agent':agent,'model':kwargs['model'],'text':'Answer from '+role,'thread_id':'native-followup-'+role}


@pytest.mark.parametrize('legacy',[False,True])
def test_individual_replies_keep_agent_model_frozen_evidence_history_and_survive_restart(demo,legacy):
    parent=saved_run(demo,legacy)
    call='legacy-bear' if legacy else next(t['id'] for t in parent['threads'] if t['role']=='bear')
    before=demo.path('briefs/NVDA.md').read_bytes()
    original=demo.path('reviews/runs/'+parent['id']+'.json').read_bytes()
    runner=Runner();jobs=Jobs(demo,runner)
    first=wait(jobs,jobs.reply(dict(id=parent['id'],call=call,question='Explain the funding risk'))['id'])
    assert first['status']=='completed',first['error']
    assert runner.calls[0]['agent']=='codex' and runner.calls[0]['model']=='model-bear'
    assert runner.calls[0]['instructions']=='Original shared instructions.'
    assert 'UNIQUE_FROZEN_EVIDENCE' in runner.calls[0]['prompt']
    assert 'Original bear analysis' in runner.calls[0]['prompt']
    assert 'Original bull analysis' not in runner.calls[0]['prompt']
    second=wait(jobs,jobs.reply(dict(id=parent['id'],call=call,question='What would change that view?'))['id'])
    assert second['status']=='completed'
    assert 'Explain the funding risk' in runner.calls[1]['prompt'] and 'Answer from bear' in runner.calls[1]['prompt']
    assert demo.path('briefs/NVDA.md').read_bytes()==before
    assert demo.path('reviews/runs/'+parent['id']+'.json').read_bytes()==original
    jobs.close()
    reopened=Jobs(demo,Runner())
    view=reopened.thread(parent['id'],call)
    assert len(view['replies'])==2
    assert view['replies'][0]['turns'][0]['items'][-1]['text']=='Answer from bear'
    assert view['replies'][1]['question']=='What would change that view?'
    reopened.close()


def test_group_addresses_one_several_or_everyone_and_summary_sees_the_completed_round(demo):
    parent=saved_run(demo)
    runner=Runner();jobs=Jobs(demo,runner)
    try:
        targeted=wait(jobs,jobs.reply(dict(id=parent['id'],call='group',question='@Claude Explain demand',targets=['bull']))['id'])
        assert targeted['status']=='completed' and [c['role'] for c in runner.calls]==['bull']
        together=wait(jobs,jobs.reply(dict(id=parent['id'],call='group',question='@all Challenge the conclusion',targets=['all']))['id'])
        assert together['status']=='completed',together['error']
        assert {c['role'] for c in runner.calls[1:]}=={'bull','bear','risk','answer'}
        assert runner.calls[-1]['role']=='answer'
        final=runner.calls[-1]['prompt']
        for role in ('bull','bear','risk'):
            assert 'Answer from '+role in final
        assert '@Claude Explain demand' in final
        assert [t['role'] for t in together['turns']]==['bull','bear','risk','answer']
        # Shared messages stay in Group, separate from private reviewer follow-ups.
        bear=next(t for t in parent['threads'] if t['role']=='bear')
        assert jobs.thread(parent['id'],bear['id'])['replies']==[]
        private=wait(jobs,jobs.reply(dict(id=parent['id'],call=bear['id'],question='Private follow-up'))['id'])
        assert private['status']=='completed'
        assert '@Claude Explain demand' not in runner.calls[-1]['prompt']
        assert len(jobs.thread(parent['id'],'group')['replies'])==2
    finally:
        jobs.close()


def test_busy_reply_can_be_stopped_and_preserves_partial_messages(demo):
    parent=saved_run(demo)
    ready=threading.Event()
    class SlowRunner(Runner):
        def run(self,agent,prompt,**kwargs):
            kwargs['on_event']({'type':'response.delta','item_id':'partial','text':'Preserved partial reply'})
            ready.set()
            assert kwargs['cancel'].wait(5)
            raise InterruptedError('Stopped by you')
    jobs=Jobs(demo,SlowRunner())
    try:
        call=next(t['id'] for t in parent['threads'] if t['role']=='bear')
        reply=jobs.reply(dict(id=parent['id'],call=call,question='Explain risk'))
        assert ready.wait(5)
        with pytest.raises(ValueError,match='Wait for this reply'):
            jobs.reply(dict(id=parent['id'],call=call,question='Duplicate submission'))
        jobs.stop(reply['id'])
        assert wait(jobs,reply['id'])['status']=='cancelled'
        view=jobs.thread(parent['id'],call)
        assert view['replies'][0]['turns'][0]['items'][0]['text']=='Preserved partial reply'
        assert view['replies'][0]['turns'][0]['status']=='cancelled'
    finally:
        jobs.close()


def test_group_provider_failure_keeps_other_answers_and_is_visible_to_the_summary(demo):
    parent=saved_run(demo)
    class PartialRunner(Runner):
        def run(self,agent,prompt,**kwargs):
            if agent=='claude':raise RuntimeError('Claude login expired')
            return super().run(agent,prompt,**kwargs)
    runner=PartialRunner();jobs=Jobs(demo,runner)
    try:
        reply=wait(jobs,jobs.reply(dict(id=parent['id'],call='group',question='Compare the evidence',targets=['all']))['id'])
        assert reply['status']=='failed' and 'Claude login expired' in reply['error']
        assert [t['status'] for t in reply['turns']]==['failed','completed','completed','completed']
        assert 'Claude login expired' in runner.calls[-1]['prompt']
        assert 'Answer from risk' in runner.calls[-1]['prompt']
    finally:
        jobs.close()
