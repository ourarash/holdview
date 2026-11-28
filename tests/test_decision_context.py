import json
from decimal import Decimal

from holdview.decision_context import decision_contexts
from holdview.evidence_requests import requests_view
from holdview.portfolio import portfolio
from holdview.store import markdown_record,now
from holdview.workflows import Jobs
from test_workflows import RecordingRunner,wait


def answer(contexts):
    return 'The reviewers disagree about funding; this leaves a close choice.\n```holdview-evidence\n'+json.dumps({'evidence_requests':[], 'decision_contexts':contexts})+'\n```'


def test_judgment_requires_explicit_booleans_and_a_passage_from_the_review():
    row={'ticker':'NVDA','close_call':True,'disagreement':True,'basis':'The reviewers disagree about funding; this leaves a close choice.'}
    valid,notes=decision_contexts(answer([row]),{'NVDA'})
    assert len(valid)==1 and not notes
    assert not decision_contexts(answer([{**row,'basis':'An invented passage.'}]),{'NVDA'})[0]
    assert not decision_contexts(answer([{**row,'close_call':'true'}]),{'NVDA'})[0]
    assert decision_contexts('### Disagreements\nNo material disagreement.',{'NVDA'})[0]==[]


def test_ranking_uses_the_latest_explicit_assessment_and_preserves_unknowns(demo):
    p=portfolio(demo,raw=True)
    for h in p['holdings']:
        h.update(weight_total=Decimal('10'),gain=Decimal('0'),lots=[])
    for ticker,assessed in [('NVDA',False),('MSFT',True)]:
        meta={'kind':'review','ticker':ticker,'created':now(),'decision_contexts':[{'ticker':ticker,'close_call':assessed,'disagreement':assessed,'basis':'Synthetic saved assessment.'}]}
        demo.write('reviews/review-'+ticker+'-priority.md',markdown_record(meta,'Synthetic review'))
    cards=requests_view(demo,p)['requests']
    nvda=next(r for r in cards if r['ticker']=='NVDA');msft=next(r for r in cards if r['ticker']=='MSFT')
    assert Decimal(msft['rank'])>Decimal(nvda['rank'])
    assert msft['decision_context']['disagreement'] is True
    assert next(r for r in cards if r['ticker']=='VTI')['decision_context'] is None


def test_review_persists_its_assessment_with_the_synthesis(demo):
    class ContextRunner(RecordingRunner):
        def run(self,agent,prompt,**kwargs):
            result=super().run(agent,prompt,**kwargs)
            if 'Synthesize these independent reviews' in prompt:
                result['text']='## Decision summary\n\n'+answer([{'ticker':'NVDA','close_call':True,'disagreement':True,'basis':'The reviewers disagree about funding; this leaves a close choice.'}])
            return result
    jobs=Jobs(demo,ContextRunner())
    result=wait(jobs,jobs.submit('review',{'ticker':'NVDA','agent':'codex'})['id'])
    assert result['status']=='completed',result
    saved=next(r for r in demo.records('reviews') if r['path']==result['path'])
    assert saved['decision_contexts'][0]['close_call'] is True
    jobs.close()
