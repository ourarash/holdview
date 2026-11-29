import json
from decimal import Decimal as D

from holdview.actions import action_for
from holdview.file_catalog import input_signature
from holdview.portfolio import portfolio
from holdview.review_actions import assess, agreement, pending_events
from holdview.store import digest, markdown_record, now
from holdview.workflows import Jobs
from test_workflows import wait


def answer(source='sources/event.md', verdict='Hold'):
    prose='[Inference] Keep the shares while checking the next report.\n[Fact] Guidance changed in the saved report.'
    data={'ticker':'NVDA','verdict':verdict,'reason':'Keep the shares while checking the next report.',
          'events':[{'date':'2026-01-01','kind':'fact','reason':'Guidance changed in the saved report.','source':source}]}
    return prose+'\n```holdview-action\n'+json.dumps(data)+'\n```'


def test_explicit_action_schema_requires_exact_passages_and_frozen_sources(demo):
    pack={'attachments':[{'path':'sources/event.md','hash':'abc'}]}
    valid, events, notes=assess(answer(),'NVDA',pack,demo.today())
    assert valid['verdict']=='Hold' and events[0]['source_hash']=='abc' and not notes
    valid, events, notes=assess(answer('https://invented.example'),'NVDA',pack,demo.today())
    assert valid and not events and 'frozen fact pack' in notes[0]
    valid, events, notes=assess(answer().replace('"verdict": "Hold"','"verdict": "Buy now"'),'NVDA',pack,demo.today())
    assert valid is None and notes
    assert assess('Hold looks reasonable.','NVDA',pack,demo.today())[0] is None
    assert agreement({'bull':{'verdict':'Hold'},'bear':None,'risk':{'verdict':'Hold'}}).startswith('Unavailable')
    assert agreement({r:{'verdict':'Hold'} for r in ['bull','bear','risk']})=='All three pass verdicts agree'


def saved_review(demo, *, events=True):
    demo.write('sources/event.md','# Saved source\nGuidance changed.')
    pack={'attachments':[{'path':'sources/event.md','hash':digest(demo.path('sources/event.md').read_bytes())}]}
    view, candidates, _=assess(answer(),'NVDA',pack,demo.today())
    meta={'kind':'review','ticker':'NVDA','created':now(),'snapshot':demo.snapshot()['id'],
          'inputs_signature':input_signature(demo,'NVDA'),'brief_hash':digest(demo.path('briefs/NVDA.md').read_text() if demo.path('briefs/NVDA.md').exists() else ''), 'attachments':pack['attachments'],
          'action_assessment':{**view,'agreement':'Pass verdicts differ'},'action_events':candidates if events else []}
    demo.write('reviews/review-NVDA-explicit.md',markdown_record(meta,'# Review\nKeep the shares while checking the next report.'))
    return {**meta,'path':'reviews/review-NVDA-explicit.md'}


def test_event_and_review_layers_cannot_override_rules_and_stale_verdicts_are_not_used(demo):
    saved=saved_review(demo)
    p=portfolio(demo,raw=True)
    assert action_for(demo,'NVDA',p)['label']=='Consider trim'
    for holding in p['holdings']:holding['weight_total']=D(1)
    for sector in p['sectors']:sector['weight_stocks']=D(1)
    for row in p['queue']:row['triggers']=[]
    result=action_for(demo,'NVDA',p)
    assert result['label']=='Review now' and result['layer']=='events'
    assert result['chips'][0]['source']=='sources/event.md'
    assert pending_events(demo,saved,{'created':'9999-01-01'})==[]
    # A changed source cannot keep driving an old event or a fresh verdict.
    demo.write('sources/event.md','Different source bytes')
    result=action_for(demo,'NVDA',p)
    assert result['review']['stale'] is True and result['label']=='Hold'
    assert not pending_events(demo,saved,None)
    saved_review(demo,events=False)
    result=action_for(demo,'NVDA',p)
    assert result['review']['stale'] is False and result['layer']=='review'
    demo.write('AGENTS.md',demo.path('AGENTS.md').read_text()+'\nChanged preference.\n')
    assert action_for(demo,'NVDA',p)['review']['stale'] is True


def test_workflow_persists_verified_action_metadata_and_computes_agreement(demo):
    class Agent:
        def run(self,agent,prompt,**kwargs):
            assert 'holdview-action' in prompt
            return {'text':answer(),'agent':agent,'model':'synthetic'}
    demo.write('sources/event.md','# Saved source\nGuidance changed.')
    jobs=Jobs(demo,Agent())
    record=wait(jobs,jobs.submit('review',{'ticker':'NVDA','attachments':[{'path':'sources/event.md'}]} )['id'])
    assert record['status']=='completed',record
    review=next(r for r in demo.records('reviews') if r.get('kind')=='review')
    assert review['action_assessment']['agreement']=='All three pass verdicts agree'
    assert review['action_events'][0]['source']=='sources/event.md'
    p=portfolio(demo,raw=True)
    assert any(t.startswith('Sourced event:') for q in p['queue'] if q['ticker']=='NVDA' for t in q['triggers'])


def test_latest_review_uses_created_time_and_distinguishes_legacy_analysis_from_missing_review(demo):
    older = saved_review(demo, events=False)
    demo.write('reviews/aaa-newer-legacy.md', markdown_record(
        {'kind':'review','ticker':'NVDA','created':'2090-01-02T15:00:00+00:00'},
        '# Saved review\nThis older format has no structured verdict.'))
    result = action_for(demo, 'NVDA', portfolio(demo, raw=True))
    assert result['review']['path'] == 'reviews/aaa-newer-legacy.md'
    assert result['review']['verdict'] is None
    assert 'Saved 2090-01-02 · verdict not recorded' in result['conflict']
    assert 'no structured action verdict' in result['review']['freshness_reason']
    assert 'Review: No saved review' in action_for(demo, 'UNKNOWN', portfolio(demo, raw=True))['conflict']
