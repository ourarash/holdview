import pytest

from holdview.brief_changes import change_detail,changes_view,resolve_change,save_brief,MARKER,delete_brief,restore_deleted_brief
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


def test_brief_diff_pairs_changed_words_and_excludes_saved_metadata(store):
    from holdview.store import markdown_record

    old = markdown_record({'note': 'old metadata'}, '# NVDA\n\nMargin fell to 32%.')
    new = markdown_record({'note': 'updated metadata'}, '# NVDA\n\nMargin fell to 35%.')
    store.write('briefs/NVDA.md', old)
    save_brief(store, 'NVDA', 'margin-update', digest(old), new, 'codex', [])

    change = change_detail(store, 'margin-update')
    assert change['inline_diff'] == [[
        {'context': '# NVDA'},
        {'change': [[('same', 'Margin fell to '), ('removed', '32%'), ('added', '35%'), ('same', '.')]]},
    ]]

    metadata_update = markdown_record({'note': 'metadata only'}, '# NVDA\n\nMargin fell to 35%.')
    save_brief(store, 'NVDA', 'meta-update', digest(new), metadata_update, 'codex', [])
    change = change_detail(store, 'meta-update')
    assert change['inline_diff'] == []
    assert change['can_undo']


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


def test_delete_brief_preserves_exact_history_and_undo_only_restores_the_brief(store):
    original = b'# NVDA\r\n\r\nOriginal thesis.  \r\n'
    store.path('briefs/NVDA.md').write_bytes(original)
    store.write('briefs/MSFT.md', '# Another brief')
    store.write('research/source.txt', 'Source evidence')
    store.write('chats/saved.md', 'Saved conversation')
    kept = {path: store.path(path).read_bytes() for path in ('briefs/MSFT.md', 'research/source.txt', 'chats/saved.md')}
    deleted = delete_brief(store, {'ticker': 'nvda', 'hash': digest(original)})
    assert not store.path('briefs/NVDA.md').exists()
    assert store.path(deleted['history']).read_bytes().split(MARKER.encode(), 1)[1] == original
    assert not changes_view(store)
    assert all(store.path(path).read_bytes() == content for path, content in kept.items())
    assert restore_deleted_brief(store, {'id': deleted['id']})['status'] == 'restored'
    assert store.path('briefs/NVDA.md').read_bytes() == original
    with pytest.raises(ValueError, match='already been restored'):
        restore_deleted_brief(store, {'id': deleted['id']})


def test_delete_brief_rejects_stale_dialog_and_invalid_ticker(store):
    store.write('briefs/NVDA.md', '# Original')
    checksum = digest('# Original')
    store.write('briefs/NVDA.md', '# Later edit')
    with pytest.raises(ValueError, match='changed after'):
        delete_brief(store, {'ticker': 'NVDA', 'hash': checksum})
    with pytest.raises(ValueError, match='valid ticker'):
        delete_brief(store, {'ticker': '../AGENTS', 'hash': checksum})
    assert store.path('briefs/NVDA.md').read_text() == '# Later edit'
    assert not list(store.path('reviews').glob('brief-history-*'))
    delete_brief(store, {'ticker': 'NVDA', 'hash': digest('# Later edit')})
    with pytest.raises(ValueError, match='already been removed'):
        delete_brief(store, {'ticker': 'NVDA', 'hash': digest('# Later edit')})


def test_restore_deleted_brief_protects_new_briefs_and_verifies_history(store):
    store.write('briefs/NVDA.md', '# Original')
    first = delete_brief(store, {'ticker': 'NVDA', 'hash': digest('# Original')})
    store.write('briefs/NVDA.md', '# Newly created brief')
    with pytest.raises(ValueError, match='later brief'):
        restore_deleted_brief(store, {'id': first['id']})
    second = delete_brief(store, {'ticker': 'NVDA', 'hash': digest('# Newly created brief')})
    with pytest.raises(ValueError, match='later brief'):
        restore_deleted_brief(store, {'id': first['id']})
    store.write(second['history'], 'Changed history')
    with pytest.raises(ValueError, match='history changed'):
        restore_deleted_brief(store, {'id': second['id']})
    assert not store.path('briefs/NVDA.md').exists()


def test_creating_after_delete_does_not_resurrect_an_old_pending_diff(demo):
    original = demo.path('briefs/NVDA.md').read_text()
    save_brief(demo, 'NVDA', 'old-update', digest(original), '# Old pending update', 'codex', [])
    assert changes_view(demo)
    delete_brief(demo, {'ticker': 'NVDA', 'hash': digest('# Old pending update')})
    runner = RecordingRunner()
    jobs = Jobs(demo, runner)
    try:
        result = wait(jobs, jobs.submit('brief', {'ticker': 'NVDA', 'attachments': []})['id'])
        assert result['status'] == 'completed', result
        assert result['path'] == 'briefs/NVDA.md'
        assert all('Old pending update' not in prompt for prompt in runner.prompts)
        assert not changes_view(demo)
    finally:
        jobs.close()


def test_delete_during_a_brief_run_saves_output_as_a_proposal(demo):
    class DeletingRunner(RecordingRunner):
        def run(self, agent, prompt, **kwargs):
            delete_brief(demo, {'ticker': 'NVDA', 'hash': digest(demo.path('briefs/NVDA.md').read_bytes())})
            return super().run(agent, prompt, **kwargs)

    jobs = Jobs(demo, DeletingRunner())
    try:
        result = wait(jobs, jobs.submit('brief', {'ticker': 'NVDA', 'attachments': []})['id'])
        assert result['status'] == 'completed', result
        assert result['path'].startswith('reviews/proposed-brief-NVDA-')
        assert not demo.path('briefs/NVDA.md').exists()
    finally:
        jobs.close()
