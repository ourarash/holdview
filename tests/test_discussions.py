import json

import pytest

from holdview.discussions import discussion_context, save_answer
from holdview.store import digest, markdown_record, read_record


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
    store.write('chats/answer.md',markdown_record({'kind':'chat','ticker':'TEST','created':'2026-10-01','agent':'codex','brief_hash':digest('Earlier brief'),'agents':[{'agent':'codex','model':'synthetic'}]},'Updated assessment'))
    data={'path':'chats/answer.md','hash':digest(store.path('chats/answer.md').read_bytes()),'kind':'review'}
    result=save_answer(store,data)
    meta,body=read_record(store.path(result['path']))
    assert meta['created']>'2026-10-01' and meta['from_discussion']=='chats/answer.md'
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
