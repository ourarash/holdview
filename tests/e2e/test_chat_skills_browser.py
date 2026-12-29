import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


@pytest.fixture(autouse=True)
def fixed_picker_catalog(page, app):
    # Keep these keyboard tests independent of skills installed on the test host.
    # The provider browser tests exercise real catalog merging separately.
    root = app['workspace'].parent / 'codex-home/skills'
    catalog = {'agent': 'group', 'supported': True, 'errors': [], 'skills': [
        {'name': 'explain', 'path': str(root / 'explain/SKILL.md'), 'description': 'Explain the evidence clearly', 'scope': 'user'},
        {'name': 'summarize', 'path': str(root / 'summarize/SKILL.md'), 'description': 'Summarize the supplied research', 'scope': 'user'}]}
    page.route('**/api/agents/skills?*', lambda route: route.fulfill(json={'catalog': catalog}))


def open_chat(page):
    if not page.locator('#chatInput').is_visible():
        page.get_by_role('button', name='Toggle agents', exact=True).click()
    return page.locator('#chatInput')


def test_skill_picker_keyboard_selection_reaches_native_codex_and_is_saved(browser_page, app):
    page = browser_page; message = open_chat(page)
    message.fill('Use $')
    choices = page.get_by_role('listbox', name='Skills', exact=True)
    expect(choices.get_by_role('option')).to_have_count(2)
    expect(choices).not_to_contain_text('disabled-skill')
    message.press('ArrowDown'); message.press('Enter')
    expect(message).to_have_value('Use $summarize ')
    assert not app['api']('/api/state')['jobs'], 'Selecting a skill must not submit the message'
    expect(page.locator('#chatForm .chat-skill-chip')).to_contain_text('$summarize')
    message.press('End'); message.press('Enter')
    expect(page.locator('#chatLog')).to_contain_text('Selected skills: summarize', timeout=20000)
    expect(page.locator('#chatForm .chat-skill-chip')).to_have_count(0)
    conversation = app['api']('/api/conversations?kind=chat')['conversations'][0]
    context = app['store'].path(conversation['context_paths']['answer']).read_text()
    assert '"skills": [{"name": "summarize"' in context
    message.fill('Explain the next step.'); message.press('Enter')
    expect(page.locator('#chatLog .chat-message-card').last).to_contain_text('Missing evidence', timeout=20000)
    expect(page.locator('#chatLog .chat-message-card').last).not_to_contain_text('Selected skills:')


def test_filter_tab_removal_currency_and_direct_mentions(browser_page, app):
    page = browser_page; message = open_chat(page)
    message.fill('Please $exp')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab')
    expect(message).to_have_value('Please $explain ')
    page.locator('#chatForm [data-remove-skill]').click()
    expect(message).to_have_value('Please  ')
    message.fill('What does $100 mean?')
    expect(page.locator('#chatForm .chat-skill-menu')).to_be_hidden()
    message.fill('$explain this.'); message.press('Enter')
    expect(page.locator('#chatLog')).to_contain_text('Selected skills: explain', timeout=20000)


def test_picker_button_escape_tabs_and_retry(browser_page, app):
    page = browser_page; message = open_chat(page)
    attempts = []
    def unavailable_once(route):
        attempts.append(True)
        route.fulfill(status=500, json={'error': 'Temporary catalog failure'})
    page.route('**/api/agents/skills?agent=group', unavailable_once, times=1)
    page.locator('#chatForm').get_by_role('button', name='Choose a skill').click()
    expect(page.locator('#chatForm .chat-skill-menu')).to_contain_text('Temporary catalog failure')
    page.get_by_role('button', name='Try again', exact=True).click()
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(2)
    page.locator('#chatInputEditor').press('Escape')
    expect(page.locator('#chatInputEditor')).to_be_visible()
    expect(page.locator('#chatForm .chat-skill-menu')).to_be_hidden()
    message.fill('$exp')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab')
    expect(page.locator('#chatForm .chat-skill-chip')).to_have_count(1)
    page.locator('[role="tab"][data-agent="claude"]').click()
    expect(page.locator('#chatForm .chat-skill-controls')).to_be_visible()
    expect(page.locator('#chatForm .chat-skill-chip')).to_have_count(0)
    page.locator('[role="tab"][data-agent="codex"]').click()
    expect(message).to_have_value('$explain ')
    expect(page.locator('#chatForm .chat-skill-chip')).to_have_count(1)
    assert len(attempts) == 1


def test_research_followup_picker_preserves_selection_through_draft_updates(browser_page, app):
    from test_job_reading import saved_run
    page = browser_page; job = saved_run(app)
    page.goto(app['url'] + '/#view=job&id=' + job['id']); page.reload()
    page.get_by_role('tab', name='Codex', exact=True).click()
    pane = page.locator('#researchThreads')
    message = pane.get_by_label('Research follow-up message', exact=True)
    message.fill('Please $exp')
    expect(pane.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(1)
    message.press('Tab')
    message.press('End'); message.type('the financing risk')
    expect(pane.locator('.chat-skill-chip')).to_contain_text('$explain')
    message.press('Enter')
    expect(pane.locator('.research-thread-log')).to_contain_text('Selected skills: explain', timeout=20000)
    expect(pane.locator('.chat-skill-chip')).to_have_count(0)


def test_picker_fits_phone_width_and_dark_theme(browser_page):
    page = browser_page; message = open_chat(page)
    page.set_viewport_size({'width': 390, 'height': 844})
    page.evaluate('document.documentElement.dataset.theme = "graphite-dark"')
    message.fill('$')
    expect(page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option')).to_have_count(2)
    menu = page.locator('#chatForm .chat-skill-menu')
    box = menu.bounding_box()
    assert box['x'] >= 0 and box['x'] + box['width'] <= 390
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_group_skill_selection_reaches_codex_participants(browser_page):
    page = browser_page
    open_chat(page)
    page.get_by_role('tab', name='Group', exact=True).click()
    page.get_by_label('Participant 2 agent', exact=True).select_option('codex')
    message = page.locator('#groupInput')
    message.fill('$exp')
    page.get_by_role('listbox', name='Skills', exact=True).get_by_role('option').filter(has=page.get_by_text('$explain', exact=True)).click()
    message.type('the evidence'); message.press('Enter')
    expect(page.locator('#groupBody .markdown').filter(has_text='Selected skills: explain')).to_have_count(3, timeout=20000)
