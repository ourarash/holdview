import pytest

from holdview.brief_changes import change_detail,changes_view,resolve_change,save_brief,MARKER
from holdview.store import digest
from holdview.workflows import Jobs
from test_workflows import RecordingRunner,wait


def test_brief_undo_restores_exact_original_and_preserves_the_update(store):
    original='\n# NVDA\n\nOriginal thesis.  \n\n'
    store.write('briefs/NVDA.md',original)
    save_brief(store,'NVDA','synthetic-update',digest(original),'# NVDA\n\nRevised thesis.\n','codex',[])
    change=change_detail(store,'synthetic-update')
    assert '-Original thesis.' in change['diff'] and '+Revised thesis.' in change['diff']
    assert change['can_undo']
    resolve_change(store,{'id':change['id'],'hash':change['current_hash'],'action':'undo'})
    assert store.path('briefs/NVDA.md').read_text()==original
    assert not changes_view(store)
    assert any('Revised thesis.' in p.read_text() for p in store.path('reviews/_').parent.glob('brief-history-*-undo-*.md'))


def test_brief_undo_and_accept_protect_later_edits_and_stale_pages(store):
    store.write('briefs/NVDA.md','# Original')
    save_brief(store,'NVDA','synthetic-update',digest('# Original'),'# Updated','codex',[])
    change=change_detail(store,'synthetic-update')
    store.write('briefs/NVDA.md','# My later edit')
    with pytest.raises(ValueError,match='changed after'):
        resolve_change(store,{'id':change['id'],'hash':change['current_hash'],'action':'undo'})
    change=change_detail(store,'synthetic-update')
    assert not change['can_undo']
    with pytest.raises(ValueError,match='later edits'):
        resolve_change(store,{'id':change['id'],'hash':change['current_hash'],'action':'undo'})
    resolve_change(store,{'id':change['id'],'hash':change['current_hash'],'action':'accept'})
    assert store.path('briefs/NVDA.md').read_text()=='# My later edit'
    assert not changes_view(store)


def test_concurrent_brief_edit_saves_a_separate_proposal(demo):
    class EditingRunner(RecordingRunner):
        def run(self,agent,prompt,**kwargs):
            demo.write('briefs/NVDA.md','# My edit while research ran')
            return super().run(agent,prompt,**kwargs)
    jobs=Jobs(demo,EditingRunner())
    result=wait(jobs,jobs.submit('brief',{'ticker':'NVDA','agent':'codex'})['id'])
    assert result['status']=='completed',result
    assert result['path'].startswith('reviews/proposed-brief-NVDA-')
    assert demo.path('briefs/NVDA.md').read_text()=='# My edit while research ran'
    assert 'current brief was preserved' in demo.path(result['path']).read_text()
    assert not changes_view(demo)
    jobs.close()
