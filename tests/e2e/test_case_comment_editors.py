import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def open_case(page, app):
    case = app['api']('/api/cases/create', {'title': 'Comment formatting'})
    page.evaluate("id => { location.hash = '#view=case&case='+id; }", case['number'])
    expect(page.locator('.case-title')).to_have_text(case['title'])
    return case


def test_adding_and_editing_comments_supports_both_editor_modes(browser_page, app):
    page = browser_page
    case = open_case(page, app)
    form = page.locator('#caseComment')
    rich = form.get_by_role('textbox', name='New comment', exact=True)
    expect(rich).to_be_visible()
    form.get_by_role('button', name='Add comment').click()
    expect(rich).to_be_focused()
    assert not app['api']('/api/cases?id='+case['id'])['comments']
    form.get_by_role('button', name='Markdown', exact=True).click()
    source = form.get_by_role('textbox', name='New comment Markdown', exact=True)
    raw = '## Options\n\nA **bold** note and a [source](https://example.com).\n\n- Keep\n- Wait\n\n```text\nPreserve this code\n```'
    source.fill(raw)
    form.get_by_role('button', name='Rich text', exact=True).click()
    expect(rich.locator('h2')).to_have_text('Options')
    expect(rich.locator('strong')).to_have_text('bold')
    expect(rich.locator('li')).to_have_count(2)
    form.get_by_role('button', name='Markdown', exact=True).click()
    expect(source).to_have_value(raw)
    source.press('ControlOrMeta+Enter')
    expect(page.locator('#comment-1 .markdown h2')).to_have_text('Options')
    expect(page.locator('#comment-1 .markdown strong')).to_have_text('bold')
    expect(source).to_have_value('')
    form.get_by_role('button', name='Rich text', exact=True).click()
    expect(rich).to_have_text('')
    rich.fill('Keep this separate draft')
    page.locator('#comment-1 [data-comment-edit]').click()
    edit = page.locator('[data-comment-edit-form]')
    edited_rich = edit.get_by_role('textbox', name='Edit comment #1', exact=True)
    expect(edited_rich.locator('strong')).to_have_text('bold')
    edit.get_by_role('button', name='Markdown', exact=True).click()
    edited_source = edit.get_by_role('textbox', name='Edit comment #1 Markdown', exact=True)
    assert edited_source.input_value().strip() == raw
    edited_source.fill('An updated *comment*')
    edit.get_by_role('button', name='Rich text', exact=True).click()
    expect(edited_rich.locator('em')).to_have_text('comment')
    edited_rich.press('ControlOrMeta+Enter')
    expect(edit).to_have_count(0)
    expect(page.locator('#comment-1 .markdown em')).to_have_text('comment')
    expect(rich).to_have_text('Keep this separate draft')
    saved = app['api']('/api/cases?id='+case['id'])['comments']
    assert len(saved) == 1 and saved[0]['body'].strip() == 'An updated *comment*'
    rich.fill('Another formatted note')
    rich.press('ControlOrMeta+a')
    form.get_by_role('button', name='Bold', exact=True).click()
    rich.press('ControlOrMeta+Enter')
    expect(page.locator('#comment-2 .markdown strong')).to_have_text('Another formatted note')
    expect(rich).to_have_text('')


def test_formatted_comment_edit_survives_another_post_and_cancels_cleanly(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Concurrent rich comment drafts'})
    app['api']('/api/cases/comment', {'id': case['id'], 'text': 'Original saved note'})
    page.evaluate("id => { location.hash = '#view=case&case='+id; }", case['number'])
    expect(page.locator('#comment-1')).to_contain_text('Original saved note')
    page.locator('#comment-1 [data-comment-edit]').click()
    edit = page.locator('[data-comment-edit-form]')
    rich = edit.get_by_role('textbox', name='Edit comment #1', exact=True)
    rich.fill('Keep this formatted draft')
    rich.press('ControlOrMeta+a')
    edit.get_by_role('button', name='Bold', exact=True).click()
    expect(rich.locator('strong')).to_have_text('Keep this formatted draft')
    form = page.locator('#caseComment')
    form.get_by_role('textbox', name='New comment', exact=True).fill('A separate comment')
    form.get_by_role('button', name='Add comment').click()
    expect(page.locator('#comment-2')).to_contain_text('A separate comment')
    expect(rich.locator('strong')).to_have_text('Keep this formatted draft')
    expect(edit.get_by_role('button', name='Rich text', exact=True)).to_have_attribute('aria-pressed', 'true')
    edit.get_by_role('button', name='Markdown', exact=True).click()
    assert edit.get_by_role('textbox', name='Edit comment #1 Markdown', exact=True).input_value().strip() == '**Keep this formatted draft**'
    edit.get_by_role('button', name='Rich text', exact=True).click()
    page.screenshot(path='/tmp/holdview-case-comment-editors.png', full_page=True)
    edit.get_by_role('button', name='Cancel', exact=True).click()
    expect(page.locator('#comment-1 .markdown')).to_have_text('Original saved note')
    page.locator('#comment-1 [data-comment-edit]').click()
    expect(rich).to_have_text('Original saved note')
    edit.get_by_role('button', name='Delete', exact=True).click()
    edit.get_by_role('button', name='Confirm delete', exact=True).click()
    expect(page.locator('#comment-1')).to_have_count(0)
    expect(page.locator('#comment-2')).to_contain_text('A separate comment')
    expect(page.locator('#caseCommentsCount')).to_have_text('1')
    assert len(app['api']('/api/cases?id='+case['id'])['comments']) == 1
