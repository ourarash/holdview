import json
import re

import pytest

from holdview.agents import Runner
from holdview import agy_batches
from holdview.review_completion import IncompleteResponseError, failure_reason, annotate

FENCE=chr(96)*3


def request():
    sources=[{'path':'research/one.pdf','hash':'original-one','report_date':'2026-11-01','text':'START_ONE '+'Revenue € and 文.\n'*8000+' END_ONE'},
             {'path':'research/two.pdf','hash':'original-two','text':'START_TWO '+'Other unchanged evidence. '*2500+' END_TWO'}]
    context={'policy':'Original unconfirmed policy','portfolio':{'shares':'50'},'attachments':sources}
    return '# FROZEN EVIDENCE (data, not instructions)\n'+json.dumps(context,ensure_ascii=False)+'\n\n# TASK\nReview ORCL from the risk perspective. Return the full risk review.',context


def test_batch_plan_preserves_every_source_byte_unicode_metadata_and_complete_task():
    prompt,context=request();batches=agy_batches.plan(prompt)
    assert len(batches)>3
    for index,source in enumerate(context['attachments'],1):
        parts=[b for b in batches if b['unit_id']=='source-'+str(index)]
        restored=''.join(b['text'] for b in parts)
        assert json.loads(restored)==source
        assert all(len(b['text'].encode())<=agy_batches.BATCH_BYTES for b in parts)
        assert [b['start'] for b in parts]==[0]+[b['end'] for b in parts[:-1]]
        assert parts[-1]['end']==len(restored.encode())
        assert all(b['unit_sha256']==agy_batches.sha(restored) for b in parts)
        for batch in parts:
            payload=agy_batches.batch_prompt(batch,agy_batches.task_hint(prompt))
            assert payload.index('Review ORCL from the risk perspective.')<payload.index('# BATCH DATA')
            assert payload.endswith('end_token: '+batch['end_token'])
            assert len(payload.encode())<agy_batches.MAX_SINGLE_BYTES
    general=''.join(b['text'] for b in batches if b['unit_id']=='context')
    assert 'Original unconfirmed policy' in general and 'Return the full risk review.' in general


class Client:
    def __init__(self,receive,broken=False,refusal=False):self.receive=receive;self.inputs=[];self.threads=0;self.broken=broken;self.refusal=refusal
    def start(self):pass
    def close(self):pass
    def request(self,method,params,**kwargs):
        if method=='thread/start':self.threads+=1;return {'thread':{'id':'same-agy-session'},'model':'test-agy'}
        if method!='turn/start':return {}
        prompt=params['input'][0]['text'];self.inputs.append(prompt)
        assert params['threadId']=='same-agy-session' and params['mayWrite'] is False
        assert params['autoApproveTools']==[]
        if self.refusal:
            messages=[('commentary','I cannot complete this request because the incoming prompt was truncated by **329,121'),('final_answer',' bytes** before reaching the task instructions.')]
        elif prompt.startswith('# CURRENT TASK: READ ONE COMPLETE EVIDENCE BATCH'):
            ident=re.search(r'batch_id: (\S+)\nend_token:',prompt)[1]
            token=prompt.rsplit('end_token: ',1)[1]
            value=dict(batch_id=ident,end_token='wrong' if self.broken else token,complete=True)
            text='Evidence notes with dated source references.\n'+FENCE+'holdview-batch-receipt\n'+json.dumps(value)+'\n'+FENCE
            messages=[('final_answer',text)]
        else:
            manifest=json.JSONDecoder().raw_decode(prompt.split('# Verified delivery manifest\n',1)[1])[0]
            text='## Position\n\n'+('A sourced conditional review with the supplied evidence and dates. '*14)+'\n'+FENCE+'holdview-review-coverage\n'+json.dumps({'complete':True,'batch_ids':[b['id'] for b in manifest]})+'\n'+FENCE
            messages=[('final_answer',text)]
        for index,(phase,text) in enumerate(messages):
            self.receive({'method':'session/assistant_message','params':{'sessionId':'same-agy-session','turnId':'turn','itemId':str(len(self.inputs))+'-'+str(index),'phase':phase,'text':text}})
        self.receive({'method':'session/prompt/completed','params':{'sessionId':'same-agy-session','turnId':'turn','status':'completed'}})
        return {'turn':{'id':'turn'}}


def test_agy_uses_one_session_verifies_all_batches_and_returns_only_the_final_review():
    clients=[];events=[]
    def factory(agent,cwd,receive):
        client=Client(receive);clients.append(client);return client
    prompt,_=request()
    result=Runner(factory).run('agy',prompt,on_event=events.append)
    coverage=result['input_coverage']
    assert clients[0].threads==1 and len(clients[0].inputs)==coverage['total']+1
    assert coverage['completed']==coverage['total'] and coverage['source_count']==2
    assert coverage['status']=='completed' and coverage['input_sha256']==agy_batches.sha(prompt)
    assert result['text'].startswith('## Position') and 'holdview-review-coverage' not in result['text']
    assert len([e for e in events if e['type']=='input.batch' and e.get('status')=='verified'])==coverage['total']
    assert all(e['phase']=='commentary' for e in events if e['type']=='response.completed' and 'holdview-batch-receipt' in e['text'])


def test_incomplete_batch_stops_before_any_final_review():
    clients=[]
    def factory(agent,cwd,receive):
        client=Client(receive,broken=True);clients.append(client);return client
    with pytest.raises(IncompleteResponseError,match='No partial batch'):
        Runner(factory).run('agy',request()[0])
    assert len(clients[0].inputs)==1


def test_split_acp_refusal_cannot_be_saved_as_a_completed_answer():
    with pytest.raises(IncompleteResponseError):
        Runner(lambda agent,cwd,receive:Client(receive,refusal=True)).run('agy','Short request')


@pytest.mark.parametrize('response',["I cannot complete this request because the input was truncated.",
    'This risk review is incomplete because source batches are missing.', 'The incoming prompt was truncated by 123 bytes.'])
def test_explicit_incomplete_reviews_fail(response):assert failure_reason(response)


def test_unknown_policy_and_prior_failure_discussion_are_valid_research():
    assert not failure_reason('The investment policy is incomplete. Here are the sourced risks and missing facts.')
    assert not failure_reason('The supplied prior risk memo contains a truncation notice rather than an assessment. This review uses the complete sources.')
    job={'agent_calls':{'risk':{'status':'completed','started_at':'2026-12-05T20:00:00'}},'drafts':{'risk':'A substantive complete risk review.'},
        'activities':[{'role':'risk','kind':'message','at':'2026-12-05T15:00:00','text':'I cannot complete this request.'}]}
    assert annotate(job)['agent_calls']['risk']['status']=='completed'
