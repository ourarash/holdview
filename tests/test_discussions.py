import json

import pytest

from holdview.discussions import discussion_context, save_answer
from holdview.store import digest, markdown_record, read_record


def test_starting_from_a_saved_followup_keeps_its_added_sources(store):
    original={'path':'research/original.pdf','hash':'original','text':'Original frozen source'}
    added={'path':'notes/added.md','hash':'added','text':'Source added before saving this review'}
    payload={'as_of':'2026-10-01','attachments':[original],'added_for_discussion':[added]}
    store.write('reviews/evidence-followup.md',markdown_record({},'```json\n'+json.dumps(payload)+'\n```'))
    path='reviews/review-TEST-followup.md'
    store.write(path,markdown_record({'kind':'review','evidence':'reviews/evidence-followup.md'},'Updated view'))
    context,_=discussion_context(store,{'discussion_origin':{'path':path,'hash':digest(store.path(path).read_bytes())}})
    facts=json.loads(context)
    assert facts['attachments']==[original,added]
    assert facts['added_for_discussion']==[]


def test_discussion_reuses_original_fact_pack_and_dates_added_sources(store):
    original={'as_of':'2026-10-01','portfolio':{'total':'123.45'},'policy_status':{'policy_known':True},'signals':[]}
    store.write('reviews/evidence-old.md',markdown_record({},'# Frozen fact pack\n\n```json\n'+json.dumps(original)+'\n```'))
    store.write('reviews/review-TEST-old.md',markdown_record({'kind':'review','created':'2026-10-01','evidence':'reviews/evidence-old.md'},'Original assessment'))
    store.write('notes/new.md','A separately dated new source.')
    path='reviews/review-TEST-old.md'
    data={'discussion_origin':{'path':path,'hash':digest(store.path(path).read_bytes())},'attachments':[{'path':'notes/new.md'}]}
    text,provenance=discussion_context(store,data)
    facts=json.loads(text)
    assert facts['as_of']=='2026-10-01' and facts['portfolio']['total']=='123.45'
    assert facts['discussion_document']['body'].strip()=='Original assessment'
    assert facts['added_for_discussion'][0]['text']=='A separately dated new source.'
    assert provenance['original_evidence']=='reviews/evidence-old.md'
    store.write(path,'A different document')
    with pytest.raises(ValueError,match='unchanged'): discussion_context(store,data)


def test_chat_promotions_append_review_and_allow_guarded_brief_undo(store):
    from holdview.brief_changes import changes_view, resolve_change
    old=markdown_record({'kind':'review'},'Earlier assessment')
    store.write('reviews/review-TEST-old.md',old)
    store.write('briefs/TEST.md','Earlier brief')
    store.write('chats/answer.md',markdown_record({'kind':'chat','ticker':'TEST','created':'2026-10-01','agent':'codex','brief_hash':digest('Earlier brief'),'web_research':{'allowed':True,'used':True},'agents':[{'agent':'codex','model':'synthetic'}]},'Updated assessment'))
    data={'path':'chats/answer.md','hash':digest(store.path('chats/answer.md').read_bytes()),'kind':'review'}
    result=save_answer(store,data)
    meta,body=read_record(store.path(result['path']))
    assert meta['created']>'2026-10-01' and meta['from_discussion']=='chats/answer.md'
    assert meta['web_research']=={'allowed':True,'used':True}
    assert body.strip()=='Updated assessment' and store.path('reviews/review-TEST-old.md').read_text()==old
    save_answer(store,{**data,'kind':'brief','expected_hash':digest('Earlier brief')})
    change=changes_view(store)[0]
    resolve_change(store,{'id':change['id'],'hash':change['current_hash'],'action':'undo'})
    assert store.path('briefs/TEST.md').read_text()=='Earlier brief'
    with pytest.raises(ValueError,match='saved conversation'):save_answer(store,{**data,'path':'AGENTS.md'})


def test_applying_chat_cannot_overwrite_a_brief_changed_since_its_context(store):
    old='# Earlier brief'
    store.write('briefs/TEST.md',old)
    store.write('chats/answer.md',markdown_record({'kind':'chat','ticker':'TEST','created':'2026-10-01','agent':'codex','brief_hash':digest(old)},'# Proposed new brief'))
    store.write('briefs/TEST.md','# Newer owner edit')
    result=save_answer(store,{'path':'chats/answer.md','hash':digest(store.path('chats/answer.md').read_bytes()),'kind':'brief','expected_hash':digest('# Newer owner edit')})
    assert result['path'].startswith('reviews/proposed-brief-')
    assert store.path('briefs/TEST.md').read_text()=='# Newer owner edit'


def test_turn_context_keeps_the_prompt_and_facts_that_were_sent(store):
    from holdview.chat_context import record_turn, saved_turn
    pack={'as_of':'2026-10-01','policy':'Original preferences','portfolio':{'total':'123.45'},'attachments':[]}
    evidence='reviews/evidence-turn.md'
    store.write(evidence,markdown_record({},'# Frozen facts\n\n```json\n'+json.dumps(pack)+'\n```'))
    original='reviews/review-TEST-original.md'
    store.write(original,markdown_record({'kind':'review','created':'2026-10-01'},'Earlier reasoning'))
    job={'id':'synthetic-turn','provenance':{'evidence':evidence}}
    prompt='Actual frozen context, previous conversation and user question'
    path=record_turn(store,job,{'question':'Why?', 'web':True,'discussion_origin':{'path':original}},prompt,'answer','codex','synthetic-model','high','Actual shared writing instructions')
    store.write(original,markdown_record({'created':'2026-11-01'},'Later version'))
    result=saved_turn(store,path)
    assert result['saved'] and result['prompt']==prompt
    assert result['instructions']=='Actual shared writing instructions'
    assert result['portfolio']['total']=='123.45' and result['as_of']=='2026-10-01'
    assert result['origin']['created']=='2026-10-01'
    assert result['model']=='synthetic-model' and result['web'] is True
    with pytest.raises(ValueError,match='saved conversation'):saved_turn(store,'../../private.json')


def test_followup_keeps_original_brief_context_after_the_brief_changes(store):
    path='briefs/TEST.md';origin={'path':path,'hash':digest('Earlier brief')}
    facts={'as_of':'2026-10-01','portfolio':{'total':'123.45'},'policy_status':{'policy_known':True},'signals':[],
           'discussion_document':{'path':path,'body':'Earlier brief','created':'2026-10-01','hash':origin['hash']}}
    evidence='reviews/evidence-first-chat.md'
    store.write(evidence,markdown_record({},'# Frozen fact pack\n\n```json\n'+json.dumps(facts)+'\n```'))
    previous='chats/chat-first.md'
    store.write(previous,markdown_record({'kind':'chat','discussion_origin':origin,'evidence':evidence,'brief_hash':origin['hash']},'First answer'))
    store.write(path,'Newer edited brief')
    text,provenance=discussion_context(store,{'discussion_origin':origin,'discussion_previous':previous})
    assert json.loads(text)['discussion_document']['body']=='Earlier brief'
    assert provenance['brief_hash']==origin['hash']
    assert store.path(path).read_text()=='Newer edited brief'
    with pytest.raises(ValueError,match='same research conversation'):
        discussion_context(store,{'discussion_origin':{'path':'briefs/OTHER.md'},'discussion_previous':previous})
