"""Replacing a brief starts from its sources and preserves recoverable history."""
import json

import pytest

from holdview.brief_changes import MARKER, change_detail, changes_view, resolve_change
from holdview.store import digest, read_record
from holdview.workflows import Jobs
from test_workflows import RecordingRunner, wait


def fresh_request(store, **options):
    return {'ticker': 'NVDA', 'agent': 'codex', 'attachments': [], 'fresh_brief': True,
            'expected_brief_hash': digest(store.path('briefs/NVDA.md').read_text()), **options}


def test_fresh_panel_excludes_old_brief_keeps_sources_and_supports_exact_undo(demo):
    original = '# NVDA\n\nOLD_THESIS_MUST_NOT_REACH_NEW_AGENTS.  \n\n'
    demo.write('briefs/NVDA.md', original)
    demo.write('research/selected-source.txt', 'SELECTED_SOURCE_MUST_REACH_ALL_AGENTS')
    source = {'path': 'research/selected-source.txt'}
    source_bytes = demo.path(source['path']).read_bytes()
    pdfs = {r['path']: demo.path(r['path']).read_bytes() for r in demo.rows('research/index.csv')}
    runner = RecordingRunner()
    jobs = Jobs(demo, runner)
    try:
        result = wait(jobs, jobs.submit('brief', fresh_request(demo, attachments=[source], depth='panel',
            roles={'bull': 'codex', 'bear': 'claude', 'risk': 'agy'}))['id'])
        assert result['status'] == 'completed', result
        assert result['path'] == 'briefs/NVDA.md'
        assert result['fresh_brief'] is True
        assert len(runner.prompts) == 4
        assert all('OLD_THESIS_MUST_NOT_REACH_NEW_AGENTS' not in prompt for prompt in runner.prompts)
        assert all('SELECTED_SOURCE_MUST_REACH_ALL_AGENTS' in prompt for prompt in runner.prompts)
        assert 'build the analysis from scratch' in runner.prompts[-1]
        assert 'Preserve useful existing material' not in runner.prompts[-1]
        _, evidence = read_record(demo.path(result['provenance']['evidence']))
        payload = json.loads(evidence.split('```json\n', 1)[1].split('\n```', 1)[0])
        assert payload['brief'] == ''
        assert payload['attachments'][0]['text'] == source_bytes.decode()
        assert result['provenance']['brief_hash'] == digest(original)
        metadata, _ = read_record(demo.path(result['path']))
        assert metadata['fresh_brief'] is True
        detail = change_detail(demo, result['id'])
        assert demo.path(detail['history']).read_text().split(MARKER, 1)[1] == original
        resolve_change(demo, {'id': result['id'], 'hash': detail['current_hash'], 'action': 'undo'})
        assert demo.path('briefs/NVDA.md').read_text() == original
        assert demo.path(source['path']).read_bytes() == source_bytes
        assert all(demo.path(path).read_bytes() == content for path, content in pdfs.items())
    finally:
        jobs.close()


@pytest.mark.parametrize(('error', 'status'), [(ValueError, 'failed'), (InterruptedError, 'cancelled')])
def test_fresh_brief_failure_or_cancellation_preserves_current_brief(demo, error, status):
    original = demo.path('briefs/NVDA.md').read_bytes()

    class FailingRunner(RecordingRunner):
        def run(self, agent, prompt, **kwargs):
            assert demo.path('briefs/NVDA.md').read_bytes() == original
            raise error('Stopped before a complete new brief')

    jobs = Jobs(demo, FailingRunner())
    try:
        result = wait(jobs, jobs.submit('brief', fresh_request(demo))['id'])
        assert result['status'] == status, result
        assert demo.path('briefs/NVDA.md').read_bytes() == original
        assert not changes_view(demo)
    finally:
        jobs.close()


def test_fresh_brief_checks_version_before_starting_and_preserves_edits_during_run(demo):
    request = fresh_request(demo)
    demo.write('briefs/NVDA.md', '# Edited while choosing sources')

    class EditingRunner(RecordingRunner):
        def run(self, agent, prompt, **kwargs):
            demo.write('briefs/NVDA.md', '# Edited during the fresh run')
            return super().run(agent, prompt, **kwargs)

    runner = EditingRunner()
    jobs = Jobs(demo, runner)
    try:
        with pytest.raises(ValueError, match='changed while this dialog was open'):
            jobs.submit('brief', request)
        assert not runner.prompts
        assert not jobs.jobs
        result = wait(jobs, jobs.submit('brief', fresh_request(demo))['id'])
        assert result['status'] == 'completed', result
        assert result['path'].startswith('reviews/proposed-brief-NVDA-')
        assert demo.path('briefs/NVDA.md').read_text() == '# Edited during the fresh run'
        assert not changes_view(demo)
    finally:
        jobs.close()


def test_fresh_brief_rejects_ambiguous_mode_and_missing_target(demo):
    jobs = Jobs(demo, RecordingRunner())
    try:
        with pytest.raises(ValueError, match='explicit yes or no'):
            jobs.submit('brief', fresh_request(demo, fresh_brief='false'))
        with pytest.raises(ValueError, match='Only a new brief run'):
            jobs.submit('review', fresh_request(demo))
        demo.path('briefs/NVDA.md').unlink()
        with pytest.raises(ValueError, match='no longer available'):
            jobs.submit('brief', {'ticker': 'NVDA', 'fresh_brief': True, 'expected_brief_hash': digest('')})
        assert not jobs.jobs
    finally:
        jobs.close()
