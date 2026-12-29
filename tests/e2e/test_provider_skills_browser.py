"""Exercise all chat providers without contacting subscription services."""
import json
import threading
from pathlib import Path
from urllib.request import Request, urlopen

import pytest
from playwright.sync_api import expect

from holdview.agents import Runner
from holdview.demo import seed_demo
from holdview.server import App, make_server
from holdview.store import Store

pytestmark = pytest.mark.e2e_browser


@pytest.fixture
def app(tmp_path, monkeypatch):
    fake_home = tmp_path / 'home'; fake_home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: fake_home))
    monkeypatch.setenv('CODEX_HOME', str(fake_home / '.codex'))
    monkeypatch.setenv('CLAUDE_CONFIG_DIR', str(fake_home / '.claude'))
    monkeypatch.setenv('HOLDVIEW_E2E', '1')
    monkeypatch.setenv('HOLDVIEW_TEST_ROOT', str(tmp_path))
    skill_path = fake_home / '.agents/skills/explain/SKILL.md'; skill_path.parent.mkdir(parents=True)
    skill_path.write_text('---\nname: explain\ndescription: Explain the evidence clearly\n---\nUNIQUE_SKILL_BODY: Use concise paragraphs.')
    for provider, folder in [('claude', '.claude/skills'), ('agy', '.gemini/config/skills')]:
        native = fake_home / folder / (provider + '-only') / 'SKILL.md'
        native.parent.mkdir(parents=True)
        native.write_text('---\nname: ' + provider + '-only\ndescription: Provider specific instructions\n---\nUNIQUE_SKILL_BODY: Read carefully.')
        (fake_home / '.agents/skills' / (provider + '-only')).symlink_to(native.parent, target_is_directory=True)
    skill = {'name': 'explain', 'path': str(skill_path), 'enabled': True, 'scope': 'user', 'description': 'Explain the evidence clearly'}
    calls = []
    class Client:
        def __init__(self, agent, receive): self.agent, self.receive, self.instructions = agent, receive, ''
        def start(self): pass
        def close(self): pass
        def request(self, method, params, **kwargs):
            if method == 'skills/list': return {'data': [{'skills': [skill], 'errors': []}]}
            if method == 'model/list': return {'data': [{'id': 'test-model', 'displayName': 'Test model'}], 'default': {'model': 'test-model'}}
            if method == 'thread/start':
                self.instructions = params['developerInstructions']
                return {'thread': {'id': self.agent + '-thread'}, 'model': 'test-model'}
            if method == 'turn/start':
                names = [item['name'] for item in params['input'] if item['type'] == 'skill']
                if 'UNIQUE_SKILL_BODY' in self.instructions:
                    start = self.instructions.index('\n[', self.instructions.index('# Explicitly selected skills for this turn'))
                    documents, _ = json.JSONDecoder().raw_decode(self.instructions[start:].lstrip())
                    names += [s['name'] for s in documents]
                selected = bool(names)
                pictures = [item['path'] for item in params['input'] if item['type'] == 'localImage']
                prompt = '\n'.join(item['text'] for item in params['input'] if item['type'] == 'text')
                calls.append({'agent': self.agent, 'selected': selected, 'names': names, 'instructions': self.instructions, 'images': pictures, 'prompt': prompt})
                text = self.agent + (' used selected ' + ', '.join(names) + ' skill.' if selected else ' answered without skills.')
                if pictures: text += '\nImages received: ' + str(len(pictures))
                self.receive({'events': [{'type': 'response.completed', 'text': text}, {'type': 'turn.completed', 'status': 'completed'}]})
                return {'turn': {'id': 'turn'}}
            return {}
    for translator in ('codex_events', 'sanitize_claude_message', 'sanitize_agy_message'):
        monkeypatch.setattr('holdview.agents.' + translator, lambda m: m['events'])
    store = Store(tmp_path / 'workspace'); seed_demo(store)
    application = App(store, runner=Runner(lambda agent, cwd, receive: Client(agent, receive)))
    server = make_server(application)
    worker = threading.Thread(target=server.serve_forever, daemon=True); worker.start()
    url = 'http://127.0.0.1:' + str(server.server_port)
    def api(path, data=None):
        request = Request(url + path, data=json.dumps(data).encode() if data is not None else None, headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=15) as response: return json.load(response)
    yield {'url': url, 'workspace': store.root, 'store': store, 'api': api, 'calls': calls}
    server.shutdown(); server.server_close(); worker.join(timeout=5); application.jobs.close()


def open_provider(page, agent):
    if not page.locator('#chatInput').is_visible():
        page.get_by_role('button', name='Toggle agents', exact=True).click()
    page.locator('[role="tab"][data-agent="' + agent + '"]').click()
    return page.locator('#chatInput')


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_case_followups_receive_current_details_and_comments(browser_page, app, agent):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Original case title', 'description': 'Original case description'})
    case = app['api']('/api/cases/comment', {'id': case['id'], 'text': 'Original comment to correct'})
    corrected_path = case['comments'][0]['path']
    case = app['api']('/api/cases/comment', {'id': case['id'], 'text': 'Comment to delete'})
    deleted_path = case['comments'][1]['path']
    page.goto(app['url']+'/#view=case&case='+case['number'])
    expect(page.locator('.case-title')).to_have_text(case['title'])
    expect(page.locator('#chatInput')).to_be_visible()
    message = open_provider(page, agent)
    message.fill('Review this case before any edits.'); page.locator('#sendChat').click()
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false', timeout=15000)
    first = next(c for c in app['calls'] if c['agent'] == agent)
    def payload(call):
        text = call['prompt'].split('# FROZEN EVIDENCE (data, not instructions)\n', 1)[1]
        return json.JSONDecoder().raw_decode(text)[0]['case_context']
    assert payload(first)['case']['title'] == 'Original case title'
    assert any(c['text'].strip() == 'Original comment to correct' for c in payload(first)['comments_recent_first'])
    conversation = app['api']('/api/conversations?kind=chat&case='+case['id'])['conversations'][0]
    # Save changes while the same case conversation stays open.
    case = app['api']('/api/cases?id='+case['id'])
    case = app['api']('/api/cases/save', {'id': case['id'], 'hash': case['hash'], 'title': 'Updated case title',
                'body': '# Updated case title\n\n## Description\n\nUpdated case description', 'priority': 'P0', 'status': 'closed', 'resolution': 'Wait for updated evidence'})
    app['api']('/api/cases/comment/save', {'id': case['id'], 'path': corrected_path, 'text': 'Corrected current comment'})
    app['api']('/api/cases/comment/delete', {'id': case['id'], 'path': deleted_path})
    app['api']('/api/cases/comment', {'id': case['id'], 'text': 'New follow-up comment'})
    message.fill('Review the current case again.'); page.locator('#sendChat').click()
    expect(page.locator('#chatLog .chat-message-card').last).to_contain_text(agent + ' answered without skills.', timeout=15000)
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false', timeout=15000)
    latest = payload(app['calls'][-1])
    assert latest['case']['title'] == 'Updated case title'
    assert 'Updated case description' in latest['case']['body'] and 'Original case description' not in latest['case']['body']
    assert latest['case']['priority'] == 'P0' and latest['case']['status'] == 'closed'
    assert latest['case']['resolution'] == 'Wait for updated evidence'
    assert latest['case']['path'] == case['path'] and latest['case']['updated']
    assert [c['text'].strip() for c in latest['comments_recent_first']] == ['New follow-up comment', 'Corrected current comment']
    assert not latest['comments_truncated']
    assert 'current saved case' in app['calls'][-1]['prompt']
    resumed = app['api']('/api/conversations?kind=chat&case='+case['id'])['conversations'][0]
    assert resumed['id'] == conversation['id']
    assert len(resumed['messages']) == 4


@pytest.mark.parametrize('agent', ['claude', 'agy'])
def test_autocomplete_and_direct_mentions_execute_skills_for_each_provider(browser_page, app, agent):
    page = browser_page; message = open_provider(page, agent)
    message.fill('Please $exp')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab')
    expect(message).to_have_value('Please $explain ')
    message.press('End'); message.type('this evidence'); message.press('Enter')
    expect(page.locator('#chatLog')).to_contain_text(agent + ' used selected explain skill.', timeout=15000)
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false')
    assert app['calls'][-1]['selected']
    context_path = app['api']('/api/conversations?kind=chat')['conversations'][0]['context_paths']['answer']
    assert json.loads(app['store'].path(context_path).read_text())['skills'][0]['name'] == 'explain'
    message.fill('What changed?'); message.press('Enter')
    expect(page.locator('#chatLog .chat-message-card').last).to_contain_text(agent + ' answered without skills.', timeout=15000)
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false')
    message.fill('Use $explain.'); message.press('Enter')
    expect(page.locator('#chatLog .chat-message-card').last).to_contain_text(agent + ' used selected explain skill.', timeout=15000)


def test_switching_provider_shares_catalog_and_keeps_draft_selection(browser_page, app):
    page = browser_page; message = open_provider(page, 'claude')
    message.fill('$claude-only')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab')
    open_provider(page, 'agy'); message.fill('$')
    choices = page.get_by_role('listbox', name='Skills', exact=True)
    expect(choices).to_contain_text('$agy-only')
    expect(choices).to_contain_text('$claude-only')
    agy_names = choices.get_by_role('option').all_text_contents()
    open_provider(page, 'codex'); message.fill('$')
    expect(choices.get_by_role('option')).to_have_count(3)
    assert choices.get_by_role('option').all_text_contents() == agy_names
    catalogs = [app['api']('/api/agents/skills?agent=' + a)['catalog'] for a in ('codex', 'claude', 'agy')]
    assert catalogs[0]['skills'] == catalogs[1]['skills'] == catalogs[2]['skills']
    open_provider(page, 'claude')
    expect(message).to_have_value('$claude-only ')
    expect(page.locator('#chatForm .chat-skill-chip')).to_contain_text('$claude-only')


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
@pytest.mark.parametrize('skill_name', ['claude-only', 'agy-only'])
def test_skill_from_each_provider_can_be_used_in_every_chat(browser_page, app, agent, skill_name):
    page = browser_page; message = open_provider(page, agent)
    message.fill('$' + skill_name)
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab'); message.type('check the evidence'); message.press('Enter')
    expect(page.locator('#chatLog')).to_contain_text(agent + ' used selected ' + skill_name + ' skill.', timeout=15000)
    assert app['calls'][-1]['names'] == [skill_name]


def test_refresh_updates_shared_catalog_when_switching_chats(browser_page, app):
    page = browser_page; message = open_provider(page, 'codex'); message.fill('$')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(3)
    native = app['workspace'].parent / 'home/.claude/skills/new-skill/SKILL.md'
    native.parent.mkdir(parents=True)
    native.write_text('---\nname: new-skill\ndescription: Added after the picker opened\n---\nUNIQUE_SKILL_BODY: Read the evidence.')
    (app['workspace'].parent / 'home/.agents/skills/new-skill').symlink_to(native.parent, target_is_directory=True)
    page.get_by_role('button', name='Refresh', exact=True).click()
    expect(page.get_by_role('listbox', name='Skills', exact=True)).to_contain_text('$new-skill')
    for agent in ('claude', 'agy'):
        open_provider(page, agent); message.fill('$')
        expect(page.get_by_role('listbox', name='Skills', exact=True)).to_contain_text('$new-skill')


def test_typed_skill_is_an_inline_chip_with_text_before_and_after(browser_page):
    page = browser_page; message = open_provider(page, 'claude')
    editor = page.locator('#chatInputEditor')
    editor.fill('Before $explain after')
    chip = editor.locator('[data-mention-kind="skill"]')
    expect(chip).to_have_count(1)
    expect(message).to_have_value('Before $explain after')
    assert chip.evaluate('(el) => el.previousSibling.textContent') == 'Before '
    assert chip.evaluate('(el) => el.nextSibling.textContent') == ' after'
    expect(page.locator('.chat-skill-chips, #chatMentionChips')).to_have_count(0)
    chip.get_by_role('button', name='Remove $explain', exact=True).click()
    expect(message).to_have_value('Before  after')
    editor.press('ControlOrMeta+z')
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)
    expect(message).to_have_value('Before $explain after')
    editor.press('End'); editor.type(' ending')
    expect(message).to_have_value('Before $explain after ending')


def test_file_and_skill_chips_stay_at_their_position_in_the_message(browser_page):
    page = browser_page; message = open_provider(page, 'claude')
    editor = page.locator('#chatInputEditor'); editor.fill('Read '); editor.press('@')
    picker = page.locator('#discussContextPicker')
    expect(picker).to_be_visible()
    option = picker.locator('[data-agent-context]').first
    filename = option.get_attribute('data-agent-context').split('/')[-1]
    option.click()
    editor.type('with $explain please')
    expect(editor.locator('[data-mention-kind="file"]')).to_have_count(1)
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)
    expect(message).to_have_value('Read @' + filename + ' with $explain please')
    expect(page.locator('#agentContexts')).not_to_contain_text(filename)
    assert editor.locator('[data-mention-kind="file"]').evaluate('(el) => el.previousSibling.textContent') == 'Read '
    editor.get_by_role('button', name='Remove @' + filename, exact=True).click()
    expect(message).to_have_value('Read  with $explain please')
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)


def test_picker_keeps_long_skill_description_to_one_line(browser_page, app):
    skill = app['workspace'].parent / 'home/.agents/skills/explain/SKILL.md'
    skill.write_text('---\nname: explain\ndescription: ' + 'Long skill description. ' * 35 + '\n---\nUNIQUE_SKILL_BODY: Read carefully.')
    page = browser_page; open_provider(page, 'claude')
    page.locator('#chatInputEditor').fill('$exp')
    row = page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')
    expect(row).to_have_count(1)
    description = row.locator('small')
    assert description.evaluate('(el) => el.scrollWidth > el.clientWidth')
    assert description.bounding_box()['height'] < 20
    assert row.bounding_box()['height'] < 60
    assert len(row.get_attribute('title')) > 300


def test_file_autocomplete_filters_at_the_caret_and_accepts_keyboard(browser_page):
    page = browser_page; message = open_provider(page, 'claude')
    editor = page.locator('#chatInputEditor'); editor.fill('Read '); editor.type('@demo-research')
    picker = page.locator('#discussContextPicker')
    expect(picker).to_be_visible()
    expect(editor).to_be_focused()
    expect(picker.locator('[data-agent-context]')).to_have_count(1)
    filename = picker.locator('[data-agent-context]').first.get_attribute('data-agent-context').split('/')[-1]
    editor.press('Enter')
    expect(picker).to_be_hidden()
    expect(editor.locator('[data-mention-kind="file"]')).to_have_count(1)
    expect(message).to_have_value('Read @' + filename + ' ')


def test_empty_send_and_previous_prompt_restore_follow_desktop_behavior(browser_page):
    page = browser_page; message = open_provider(page, 'claude')
    editor = page.locator('#chatInputEditor')
    expect(page.locator('#sendChat')).to_be_disabled()
    editor.fill('Use $explain now')
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)
    expect(page.locator('#sendChat')).to_be_enabled()
    editor.press('Enter')
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false', timeout=15000)
    expect(message).to_have_value('')
    editor.press('ArrowUp')
    expect(message).to_have_value('Use $explain now')
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)
    expect(page.locator('#sendChat')).to_be_enabled()


def test_backspace_deletes_chip_as_one_unit_and_shift_enter_adds_newline(browser_page):
    page = browser_page; message = open_provider(page, 'claude')
    editor = page.locator('#chatInputEditor'); editor.fill('Before $explain after')
    expect(editor.locator('[data-mention-kind="skill"]')).to_have_count(1)
    message.evaluate('(el) => el.setSelectionRange(15, 15)')
    editor.press('Backspace')
    expect(message).to_have_value('Before  after')
    message.evaluate('(el) => el.setSelectionRange(el.value.length, el.value.length)')
    editor.press('Shift+Enter'); editor.type('Next line')
    expect(editor.locator('br')).to_have_count(1)
    expect(message).to_have_value('Before  after\\\nNext line')


def test_mixed_group_passes_selected_instructions_to_claude_and_agy(browser_page, app):
    page = browser_page; open_provider(page, 'claude')
    page.get_by_role('tab', name='Group', exact=True).click()
    page.get_by_label('Participant 1 agent', exact=True).select_option('claude')
    page.get_by_label('Participant 2 agent', exact=True).select_option('agy')
    message = page.locator('#groupInput'); message.fill('$exp')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Enter'); message.type('the evidence'); message.press('Enter')
    expect(page.locator('#groupBody .markdown').filter(has_text='used selected explain skill.')).to_have_count(3, timeout=15000)
    assert {call['agent'] for call in app['calls']} == {'claude', 'agy'}
    assert all(call['selected'] for call in app['calls'])


@pytest.mark.parametrize('agent', ['claude', 'agy'])
def test_research_followup_uses_provider_catalog_and_skill_instructions(browser_page, app, agent):
    from test_job_reading import saved_run
    page = browser_page; job = saved_run(app)
    page.goto(app['url'] + '/#view=job&id=' + job['id']); page.reload()
    page.locator('[role="tab"][data-agent="' + agent + '"]').click()
    pane = page.locator('#researchThreads'); message = pane.get_by_label('Research follow-up message', exact=True)
    message.fill('$exp')
    expect(pane.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab'); message.type('the risks'); message.press('Enter')
    expect(pane.locator('.research-thread-log')).to_contain_text(agent + ' used selected explain skill.', timeout=15000)
    assert app['calls'][-1]['agent'] == agent and app['calls'][-1]['selected']
