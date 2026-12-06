import json
import time

import pytest

from holdview.job_activity import save_run
from holdview.workflows import Jobs


class Runner:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    def run(self,agent,prompt,**kwargs):
        self.calls.append((agent,prompt))
        if self.fail:
            text='I cannot complete this request because the incoming prompt was truncated by 900 bytes.'
        else:
            text='## Position\n\n[Inference] A conditional risk assessment based on the supplied evidence.\n\n## Evidence\n\n[Fact] Frozen figures retain their original dates.\n\n## Risks\n\n[Inference] Funding and execution remain the central tests.\n\n## Missing evidence\n\nThe policy and customer protections remain unknown.\n\n## Proposed action\n\n[Inference] Watch the dated evidence before deciding.'
        return {'agent':agent,'model':'test-model','text':text,'thread_id':'test-session'}


def wait(jobs,ident):
    for _ in range(500):
        job=jobs.get(ident)
        if job['status'] not in {'queued','running'}:return job
        time.sleep(.01)
    raise AssertionError('Run did not finish')


def prior_failed_run(store):
    jobs=Jobs(store,Runner())
    parent=wait(jobs,jobs.submit('brief',{'ticker':'NVDA','depth':'panel','agent':'codex','roles':{'bull':'codex','bear':'claude','risk':'agy'}})['id'])
    assert parent['status']=='completed',parent['error']
    jobs.close()
    parent['drafts']['risk']=' bytes before reaching the task instructions.'
    parent['threads']=[t for t in parent['threads'] if t['role']!='risk']
    stamp=parent['agent_calls']['risk']['started_at']
    parent['activities'] += [{'role':'risk','kind':'message','at':stamp,'text':'I cannot complete this request because the incoming prompt was truncated by 329121'},
        {'role':'risk','kind':'message','at':stamp,'text':' bytes before reaching the task instructions.'}]
    save_run(store,parent)
    return parent


def test_targeted_agy_rerun_preserves_other_roles_brief_history_and_frozen_sources(demo):
    parent=prior_failed_run(demo);before=demo.path(parent['path']).read_bytes()
    runner=Runner();jobs=Jobs(demo,runner)
    try:
        assert jobs.get(parent['id'])['agent_calls']['risk']['status']=='incomplete'
        done=wait(jobs,jobs.rerun_role({'id':parent['id'],'role':'risk'})['id'])
        assert done['status']=='completed',done['error']
        assert len(runner.calls)==1 and runner.calls[0][0]=='agy'
        assert 'Review NVDA from the risk perspective.' in runner.calls[0][1]
        assert done['agent_calls']['risk']['status']=='completed' and done['incomplete_roles']==[]
        assert done['agent_calls']['risk']['previous_calls'][-1]['status']=='incomplete'
        assert len([t for t in done['threads'] if t['role']=='risk'])==2
        for role in ('bull','bear','answer'):
            assert done['drafts'][role]==parent['drafts'][role]
        assert demo.path(parent['path']).read_bytes()==before
        assert done['summary_stale_roles']==['risk']
        assert demo.path(done['reruns'][-1]['path']).is_file()
        assert list(demo.path('reviews/runs/revisions/_').parent.glob('*.json'))
    finally:jobs.close()


def test_incomplete_rerun_is_failed_and_never_replaces_the_saved_brief(demo):
    parent=prior_failed_run(demo);before=demo.path(parent['path']).read_bytes()
    jobs=Jobs(demo,Runner(fail=True))
    try:
        done=wait(jobs,jobs.rerun_role({'id':parent['id'],'role':'risk'})['id'])
        assert done['status']=='failed' and done['agent_calls']['risk']['status']=='failed'
        assert done['reruns'][-1]['status']=='failed'
        assert 'did not complete' in done['error']
        assert demo.path(parent['path']).read_bytes()==before
    finally:jobs.close()
