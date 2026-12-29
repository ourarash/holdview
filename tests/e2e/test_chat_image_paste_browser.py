import base64
from io import BytesIO

import pytest
from PIL import Image
from playwright.sync_api import expect

from test_provider_skills_browser import app, open_provider

pytestmark = pytest.mark.e2e_browser


def paste_image(editor):
    stream = BytesIO(); Image.new('RGB', (32, 24), 'red').save(stream, format='PNG')
    encoded = base64.b64encode(stream.getvalue()).decode()
    editor.evaluate('''(element, encoded) => {
      const bytes = Uint8Array.from(atob(encoded), char => char.charCodeAt(0));
      const data = new DataTransfer();
      data.items.add(new File([bytes], 'Screenshot.png', {type:'image/png'}));
      element.dispatchEvent(new ClipboardEvent('paste', {clipboardData:data, bubbles:true, cancelable:true}));
    }''', encoded)


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_pasted_image_preview_and_image_only_send_reaches_provider(browser_page, app, agent):
    page = browser_page; open_provider(page, agent)
    editor = page.locator('#chatInputEditor'); paste_image(editor)
    expect(page.locator('#chatForm .chat-image-preview img')).to_have_count(1)
    expect(page.locator('#sendChat')).to_be_enabled(timeout=10000)
    with page.expect_request(lambda request: request.url.endswith('/api/jobs') and request.method == 'POST') as sent:
        page.get_by_role('button', name='Send', exact=True).click()
    assert len(sent.value.post_data_json['images']) == 1
    expect(page.locator('#chatLog')).to_contain_text('Images received: 1', timeout=15000)
    assert len(app['calls'][-1]['images']) == 1
    expect(page.locator('#chatForm .chat-image-preview')).to_have_count(0)
    expect(page.locator('#chatLog .chat-sent-image img')).to_have_count(1)


def test_image_drafts_are_separate_and_removable(browser_page):
    page = browser_page; open_provider(page, 'codex')
    paste_image(page.locator('#chatInputEditor'))
    expect(page.locator('#sendChat')).to_be_enabled(timeout=10000)
    open_provider(page, 'claude')
    expect(page.locator('#chatForm .chat-image-preview')).to_have_count(0)
    open_provider(page, 'codex')
    expect(page.locator('#chatForm .chat-image-preview')).to_have_count(1)
    page.get_by_role('button', name='Remove image 1', exact=True).click()
    expect(page.locator('#chatForm .chat-image-preview')).to_have_count(0)
    expect(page.locator('#sendChat')).to_be_disabled()


def test_group_image_reaches_both_participants_and_recap(browser_page, app):
    page = browser_page; open_provider(page, 'claude')
    page.get_by_role('tab', name='Group', exact=True).click()
    page.get_by_label('Participant 1 agent', exact=True).select_option('claude')
    page.get_by_label('Participant 2 agent', exact=True).select_option('agy')
    paste_image(page.locator('#groupInputEditor'))
    expect(page.locator('#groupSendBtn')).to_be_enabled(timeout=10000)
    page.locator('#groupSendBtn').click()
    expect(page.locator('#groupBody .markdown').filter(has_text='Images received: 1')).to_have_count(3, timeout=15000)
    assert all(len(call['images']) == 1 for call in app['calls'])


@pytest.mark.parametrize('agent', ['codex', 'claude', 'agy'])
def test_research_followup_accepts_pasted_images(browser_page, app, agent):
    from test_job_reading import saved_run
    page = browser_page; job = saved_run(app)
    page.goto(app['url'] + '/#view=job&id=' + job['id']); page.reload()
    page.locator('[role="tab"][data-agent="' + agent + '"]').click()
    pane = page.locator('#researchThreads'); editor = pane.locator('#researchReplyInputEditor')
    expect(editor).to_have_attribute('aria-disabled', 'false')
    paste_image(editor)
    expect(pane.locator('.chat-image-preview')).to_have_count(1)
    send = pane.get_by_role('button', name='Send', exact=True)
    expect(send).to_be_enabled(timeout=10000); send.click()
    expect(pane.locator('.research-thread-log')).to_contain_text('Images received: 1', timeout=15000)
    assert app['calls'][-1]['agent'] == agent and len(app['calls'][-1]['images']) == 1
