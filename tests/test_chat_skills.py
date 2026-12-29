import json
import time
from pathlib import Path

import pytest

from holdview.agents import Runner
from holdview.chat_skills import resolve_skills
from holdview.workflows import Jobs


SKILL = {'name': 'explain', 'path': '/installed/explain/SKILL.md'}


class CatalogRunner:
    def __init__(self, skills=None):
        self.catalog = skills if skills is not None else [SKILL]
        self.calls = []
        self.lookups = []

    def skills(self, agent, cwd):
        self.lookups.append((agent, cwd))
        return {'skills': self.catalog}

    def run(self, agent, prompt, **kwargs):
        self.calls.append((agent, kwargs))
        return {'agent': agent, 'model': 'synthetic', 'text': 'A concise answer.'}


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy', 'group'])
@pytest.mark.parametrize('question', ['$explain this', 'Use $explain.', 'Use ($explain), then discuss.', '$explain $explain'])
def test_exact_mentions_resolve_once(question, tmp_path, agent):
    assert resolve_skills(CatalogRunner(), tmp_path, agent, question) == [SKILL]


@pytest.mark.parametrize('question', ['Cost $100', r'Escaped \$explain', 'embedded$explain', '$NVDA', 'Explain it'])
def test_currency_tickers_and_escaped_mentions_do_not_activate_skills(question, tmp_path):
    assert resolve_skills(CatalogRunner(), tmp_path, 'codex', question) == []


def test_no_catalog_lookup_without_a_mention(tmp_path):
    runner = CatalogRunner()
    assert resolve_skills(runner, tmp_path, 'codex', 'Cost $100') == []
    assert not runner.lookups


def test_duplicate_names_require_explicit_selection_and_paths_are_validated(tmp_path):
    other = {**SKILL, 'path': '/other/explain/SKILL.md'}
    runner = CatalogRunner([SKILL, other])
    with pytest.raises(ValueError, match='specify which'):
        resolve_skills(runner, tmp_path, 'codex', '$explain this')
    assert resolve_skills(runner, tmp_path, 'codex', '$explain this', [other]) == [other]
    with pytest.raises(ValueError, match='no longer available'):
        resolve_skills(runner, tmp_path, 'codex', '$explain', [{**SKILL, 'path': '/private/secret'}])
    assert resolve_skills(runner, tmp_path, 'codex', 'Removed mention', [other]) == []


@pytest.mark.parametrize('selected', ['explain', [{}], [{'name': 'explain', 'path': 123}], [SKILL] * 21])
def test_invalid_selections_are_rejected(tmp_path, selected):
    with pytest.raises(ValueError, match='picker'):
        resolve_skills(CatalogRunner(), tmp_path, 'codex', '$explain', selected)


def test_runner_delivers_native_skill_input_without_changing_permissions():
    calls = []
    class Client:
        def __init__(self, receive): self.receive = receive
        def start(self): pass
        def close(self): pass
        def request(self, method, params, **kwargs):
            calls.append((method, params))
            if method == 'thread/start': return {'thread': {'id': 'thread'}}
            if method == 'turn/start':
                self.receive({'method': 'item/completed', 'params': {'item': {'type': 'agentMessage', 'text': 'Answer'}}})
                self.receive({'method': 'turn/completed', 'params': {'turn': {'status': 'completed'}}})
                return {'turn': {'id': 'turn'}}
            return {}
    Runner(lambda agent, cwd, receive: Client(receive)).run('codex', '$explain this', skills=[SKILL])
    thread = next(p for m, p in calls if m == 'thread/start')
    turn = next(p for m, p in calls if m == 'turn/start')
    assert thread['sandbox'] == 'read-only'
    assert 'approvalPolicy' not in thread and 'approvalPolicy' not in turn
    assert turn['sandboxPolicy']['networkAccess'] is False
    assert turn['input'] == [{'type': 'text', 'text': '$explain this'}, {'type': 'skill', **SKILL}]
    for agent, tool_less in [('claude', True), ('codex', True)]:
        with pytest.raises(ValueError, match='Skills need'):
            Runner().run(agent, 'Explain', tool_less=tool_less, skills=[SKILL])


def finish(jobs, job):
    for _ in range(300):
        result = jobs.get(job['id'])
        if result['status'] not in {'queued', 'running'}:
            assert result['status'] == 'completed', result.get('error')
            return result
        time.sleep(.01)
    raise AssertionError('Job did not finish')


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_chat_records_skills_and_followup_does_not_reactivate_them(demo, agent):
    runner = CatalogRunner(); jobs = Jobs(demo, runner)
    try:
        first = finish(jobs, jobs.submit('chat', {'agent': agent, 'question': '$explain my holdings'}))
        assert runner.calls[0][1]['skills'] == [SKILL]
        context = json.loads(demo.path(first['context_paths']['answer']).read_text())
        assert context['skills'] == [SKILL]
        saved = next(r for r in demo.records('chats') if r['path'] == first['path'])
        assert saved['skills'] == [SKILL]
        finish(jobs, jobs.submit('chat', {'agent': agent, 'question': 'What changed?',
            'history': [{'role': 'user', 'text': '$explain my holdings'}]}))
        assert 'skills' not in runner.calls[1][1]
    finally:
        jobs.close()


def test_group_applies_selected_skills_to_every_participant(demo):
    runner = CatalogRunner(); jobs = Jobs(demo, runner)
    try:
        finish(jobs, jobs.submit('group', {'agent': 'claude', 'question': '$explain the evidence',
            'participants': ['claude', 'codex']}))
        assert len(runner.calls) == 3
        assert all(kwargs['skills'] == [SKILL] for agent, kwargs in runner.calls)
    finally:
        jobs.close()


@pytest.mark.parametrize('role', ['bull', 'bear', 'risk'])
def test_research_followups_activate_only_current_turn_skills(demo, role):
    from test_research_chat import saved_run, Runner as ResearchRunner
    parent = saved_run(demo)
    class SkillRunner(ResearchRunner):
        def skills(self, agent, cwd): return {'skills': [SKILL]}
    runner = SkillRunner(); jobs = Jobs(demo, runner)
    call = next(t['id'] for t in parent['threads'] if t['role'] == role)
    try:
        first = finish(jobs, jobs.reply({'id': parent['id'], 'call': call, 'question': '$explain this'}))
        assert runner.calls[0]['skills'] == [SKILL] and first['skills'] == [SKILL]
        finish(jobs, jobs.reply({'id': parent['id'], 'call': call, 'question': 'What changed?'}))
        assert 'skills' not in runner.calls[1]
    finally:
        jobs.close()


def write_skill(path, name='explain', description='Explain clearly', body='Write a concise assessment.', **meta):
    import yaml
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('---\n' + yaml.safe_dump(dict(name=name, description=description, **meta)) + '---\n' + body)
    return {'name': name, 'path': str(path.resolve())}


@pytest.fixture
def skill_home(tmp_path, monkeypatch):
    from pathlib import Path
    folder = tmp_path / 'home'; folder.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: folder))
    monkeypatch.setenv('CODEX_HOME', str(folder / '.codex'))
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(folder / '.claude'))
    return folder


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_non_codex_runner_delivers_complete_selected_instructions_without_native_skill_input(tmp_path, monkeypatch, agent):
    skill = write_skill(tmp_path / 'explain/SKILL.md', body='UNIQUE_SELECTED_INSTRUCTIONS\n' + 'Keep detail.\n' * 80)
    if agent == 'codex':
        skill['codex_native'] = False
    calls = []
    class Client:
        def __init__(self, receive): self.receive = receive
        def start(self): pass
        def close(self): pass
        def request(self, method, params, **kwargs):
            calls.append((method, params))
            if method == 'thread/start': return {'thread': {'id': 'thread'}}
            if method == 'turn/start':
                self.receive({'events': [{'type': 'response.completed', 'text': 'Complete answer'}, {'type': 'turn.completed', 'status': 'completed'}]})
                return {'turn': {'id': 'turn'}}
            return {}
    translator = {'codex': 'codex_events', 'claude': 'sanitize_claude_message', 'agy': 'sanitize_agy_message'}[agent]
    monkeypatch.setattr('holdview.agents.' + translator, lambda m: m['events'])
    runner = Runner(lambda provider, cwd, receive: Client(receive))
    runner.run(agent, '$explain this', skills=[skill], instructions='App instructions.')
    params = next(p for m, p in calls if m == 'thread/start')
    assert params['developerInstructions'].startswith('App instructions.')
    supplied = json.loads(params['developerInstructions'].rsplit('\n', 1)[1])
    assert supplied[0]['instructions'] == (tmp_path / 'explain/SKILL.md').read_text()
    assert supplied[0]['base_directory'] == str(tmp_path / 'explain')
    turn = next(p for m, p in calls if m == 'turn/start')
    assert not any(item['type'] == 'skill' for item in turn['input'])
    assert turn.get('approvalPolicy') == (None if agent == 'codex' else 'never')
    assert turn['mayWrite'] is False
    calls.clear()
    runner.run(agent, 'What changed?', instructions='App instructions.')
    assert next(p for m, p in calls if m == 'thread/start')['developerInstructions'] == 'App instructions.'


def test_standard_shared_directory_and_symlinks_are_identical_for_all_agents(skill_home, tmp_path):
    shared = write_skill(skill_home / '.agents/skills/explain/SKILL.md')
    workspace = tmp_path / 'workspace'; workspace.mkdir(); (workspace / '.git').mkdir()
    source = write_skill(tmp_path / 'installed/other/SKILL.md', name='other')
    link = workspace / '.agents/skills/other'
    link.parent.mkdir(parents=True); link.symlink_to(Path(source['path']).parent, target_is_directory=True)
    alias = workspace / '.agents/skills/alias'; alias.symlink_to(Path(shared['path']).parent, target_is_directory=True)
    write_skill(workspace / '.agents/skills/disabled/SKILL.md', name='disabled', enabled=False)
    broken = workspace / '.agents/skills/broken/SKILL.md'; broken.parent.mkdir(); broken.write_text('---\nname: [broken\n---')
    catalogs = [Runner().skills(agent, workspace) for agent in ('codex', 'claude', 'agy', 'group')]
    assert all(c['skills'] == catalogs[0]['skills'] for c in catalogs)
    assert [s['name'] for s in catalogs[0]['skills']] == ['explain', 'other']
    assert len(catalogs[0]['errors']) == 1
    for agent in ('codex', 'claude', 'agy'):
        assert resolve_skills(Runner(), workspace, agent, '$other') == [{**source, 'codex_native': False}]
