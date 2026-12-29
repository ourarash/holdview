"""Case authoring and agent chat journeys, including in-flight saves."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def open_case(page, app, case):
    page.evaluate("hash => { location.hash = hash; }", '#view=case&case='+case['number'])
    expect(page.locator('.case-ticket h1')).to_have_text(case['title'])


def test_cases_load_failure_has_a_working_retry(page, app):
    page.route('**/api/findings', lambda route: route.fulfill(status=503, json={'error': 'Cases are temporarily unavailable'}))
    page.goto(app['url']+'/#view=cases')
    expect(page.get_by_role('button', name='Try again', exact=True)).to_be_visible()
    expect(page.locator('#mainContent')).to_contain_text('Cases are temporarily unavailable')
    page.unroute('**/api/findings')
    page.get_by_role('button', name='Try again', exact=True).click()
    expect(page.get_by_role('button', name='New case', exact=True)).to_be_visible()


def test_create_case_keyboard_and_pending_comment_preserve_followup(browser_page, app):
    page = browser_page
    network = []
    page.on('request', lambda req: network.append(('request', req.url)) if '/api/findings' in req.url else None)
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    page.get_by_role('button', name='New case', exact=True).click()
    assert len(network) <= 3, 'Opening Cases should reuse the in-flight findings request'
    form = page.locator('#caseCreate')
    form.get_by_label('Title', exact=True).fill('Keyboard case')
    form.locator('textarea').fill('Compare the available options.')
    form.locator('textarea').press('Control+Enter')
    expect(page.locator('.case-ticket h1')).to_have_text('Keyboard case')
    held = []
    page.route('**/api/cases/comment', lambda route: held.append(route))
    comment = page.locator('#caseComment')
    comment.get_by_role('textbox', name='New comment', exact=True).fill('First comment')
    comment.get_by_role('textbox', name='New comment', exact=True).press('Control+Enter')
    expect(comment.get_by_role('button', name='Add comment')).to_be_disabled()
    comment.get_by_role('textbox', name='New comment', exact=True).fill('Next comment, still a draft')
    comment.get_by_role('textbox', name='New comment', exact=True).press('ControlOrMeta+a')
    comment.get_by_role('button', name='Bold', exact=True).click()
    comment.evaluate('(form) => form.requestSubmit()')
    assert len(held) == 1
    result = app['api']('/api/cases/comment', held[0].request.post_data_json)
    held[0].fulfill(json=result)
    expect(page.locator('#caseComments')).to_contain_text('First comment')
    expect(comment.get_by_role('textbox', name='New comment', exact=True).locator('strong')).to_have_text('Next comment, still a draft')
    expect(comment.get_by_role('button', name='Add comment')).to_be_enabled()
    assert len(app['api']('/api/cases?id='+result['id'])['comments']) == 1


def test_copying_case_chat_reply_keeps_unfinished_notes_and_comment(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Review the options', 'description': 'Compare keeping and reducing the position.'})
    open_case(page, app, case)
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('Check the updated acquisition date before comparing options.')
    page.locator('#caseComment').get_by_role('button', name='Add comment').click()
    expect(page.locator('#comment-1')).to_contain_text('updated acquisition date')
    page.locator('#chatInput').fill('Help me compare the options for this case.')
    page.locator('#sendChat').click()
    copy = page.locator('#chatLog').get_by_role('button', name='Copy as comment', exact=True)
    expect(copy).to_be_visible(timeout=20000)
    evidence = [r for r in app['store'].records('reviews') if r.get('kind') == 'evidence']
    assert any('Check the updated acquisition date' in r['body'] for r in evidence)
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('My unfinished follow-up')
    page.get_by_role('button', name='Edit case description', exact=True).click()
    expect(page.locator('#caseNotes textarea')).to_have_value('Compare keeping and reducing the position.')
    expect(page.locator('#caseNotes input[name=title]')).to_have_count(0)
    page.locator('#caseNotes').get_by_role('textbox', name='Description', exact=True).fill('My unfinished description')
    page.get_by_role('button', name='Edit case title', exact=True).click()
    page.get_by_role('textbox', name='Case title', exact=True).fill('Compare the options')
    page.get_by_role('button', name='Save title', exact=True).click()
    expect(page.locator('.case-title')).to_have_text('Compare the options')
    assert 'Compare keeping and reducing the position.' in app['api']('/api/cases?id='+case['id'])['body']
    copy.click()
    expect(page.locator('#caseComments')).to_contain_text('Decision summary')
    expect(page.locator('#caseComment textarea')).to_have_value('My unfinished follow-up')
    expect(page.locator('#caseNotes')).to_be_visible()
    expect(page.locator('#caseNotes textarea')).to_have_value('My unfinished description')
    page.locator('#caseNotes').get_by_role('button', name='Save description', exact=True).click()
    expect(page.locator('.case-description-text')).to_contain_text('My unfinished description')
    expect(page.locator('#caseComment textarea')).to_have_value('My unfinished follow-up')
    expect(page.locator('.case-title')).to_have_text('Compare the options')
    expect(page.locator('.case-chat-banner')).to_contain_text('Compare the options')
    saved = app['api']('/api/cases?id='+case['id'])
    assert saved['body'].startswith('# Compare the options\n\n## Description\n')
    page.screenshot(path='/tmp/holdview-case-journey-desktop.png', full_page=True)
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(page.locator('#chatInputEditor')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path='/tmp/holdview-case-journey-phone.png', full_page=True)


def test_delayed_comment_cannot_replace_another_cases_comments(browser_page, app):
    page = browser_page
    first = app['api']('/api/cases/create', {'title': 'First case'})
    second = app['api']('/api/cases/create', {'title': 'Second case'})
    app['api']('/api/cases/comment', {'id': second['id'], 'text': 'Second case note'})
    open_case(page, app, first)
    held = []
    page.route('**/api/cases/comment', lambda route: held.append(route))
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('First case note')
    page.locator('#caseComment').get_by_role('button', name='Add comment').click()
    expect(page.locator('#caseComment')).to_have_attribute('aria-busy', 'true')
    open_case(page, app, second)
    result = app['api']('/api/cases/comment', held[0].request.post_data_json)
    held[0].fulfill(json=result)
    expect(page.locator('.case-ticket h1')).to_have_text('Second case')
    expect(page.locator('#caseComments')).to_contain_text('Second case note')
    expect(page.locator('#caseComments')).not_to_contain_text('First case note')
    page.reload()
    expect(page.locator('#caseComments')).to_contain_text('Second case note')


def test_posting_comment_keeps_another_comment_edit_and_failed_saves(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Keep the working draft'})
    app['api']('/api/cases/comment', {'id': case['id'], 'text': 'Original comment'})
    open_case(page, app, case)
    page.locator('#comment-1 [data-comment-edit]').click()
    edit = page.locator('[data-comment-edit-form]')
    edit.get_by_role('textbox', name='Edit comment #1', exact=True).fill('Unfinished edit')
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('A separate new comment')
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).press('Control+Enter')
    expect(page.locator('#comment-2')).to_contain_text('A separate new comment')
    expect(edit.get_by_role('textbox', name='Edit comment #1', exact=True)).to_have_text('Unfinished edit')
    page.route('**/api/cases/comment/save', lambda route: route.fulfill(status=500, json={'error': 'Try again'}))
    edit.get_by_role('textbox', name='Edit comment #1', exact=True).press('Control+Enter')
    expect(page.get_by_role('alert').filter(has_text='Try again')).to_be_visible()
    expect(edit.get_by_role('textbox', name='Edit comment #1', exact=True)).to_have_text('Unfinished edit')
    expect(edit.get_by_role('button', name='Save comment')).to_be_enabled()
    page.unroute('**/api/cases/comment/save')
    edit.get_by_role('textbox', name='Edit comment #1', exact=True).press('Control+Enter')
    expect(page.locator('#comment-1 .markdown')).to_contain_text('Unfinished edit')


def test_out_of_order_saves_keep_the_newest_comments(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Concurrent case forms'})
    app['api']('/api/cases/comment', {'id': case['id'], 'text': 'Original note'})
    open_case(page, app, case)
    edits, posts = [], []
    page.route('**/api/cases/comment/save', lambda route: edits.append(route))
    page.route('**/api/cases/comment', lambda route: posts.append(route))
    page.locator('#comment-1 [data-comment-edit]').click()
    edit = page.locator('[data-comment-edit-form]')
    edit.get_by_role('textbox', name='Edit comment #1', exact=True).fill('Edited note')
    with page.expect_request('**/api/cases/comment/save'):
        edit.get_by_role('button', name='Save comment').click()
    edited = app['api']('/api/cases/comment/save', edits[0].request.post_data_json)
    with page.expect_request('**/api/cases/comment'):
        page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('Newer comment')
        page.locator('#caseComment').get_by_role('button', name='Add comment').click()
    posted = app['api']('/api/cases/comment', posts[0].request.post_data_json)
    posts[0].fulfill(json=posted)
    expect(page.locator('#comment-2')).to_contain_text('Newer comment')
    edits[0].fulfill(json=edited)
    expect(page.locator('[data-comment-edit-form]')).to_have_count(0)
    expect(page.locator('#comment-1')).to_contain_text('Edited note')
    expect(page.locator('#comment-2')).to_contain_text('Newer comment')
    expect(page.locator('#caseCommentsCount')).to_have_text('2')


def test_title_and_description_edit_independently_with_rich_and_markdown_modes(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Keep the title stable', 'description': 'Original description'})
    open_case(page, app, case)
    page.get_by_role('button', name='Edit case description', exact=True).click()
    notes = page.locator('#caseNotes')
    expect(notes.locator('input[name=title]')).to_have_count(0)
    notes.get_by_role('button', name='Markdown', exact=True).click()
    source = notes.get_by_role('textbox', name='Description Markdown', exact=True)
    raw = '## Review\n\nA **bold** note with a [source](https://example.com).\n\n- First\n- Second\n\n```mermaid\ngraph LR\n A-->B\n```\n\n| Date | Status |\n| --- | --- |\n| Today | Confirmed |'
    source.fill(raw)
    notes.get_by_role('button', name='Rich text', exact=True).click()
    rich = notes.get_by_role('textbox', name='Description', exact=True)
    expect(rich.locator('h2')).to_have_text('Review')
    expect(rich.locator('strong')).to_have_text('bold')
    expect(rich.locator('ul li')).to_have_count(2)
    expect(rich.locator('pre')).to_contain_text('graph LR')
    notes.get_by_role('button', name='Markdown', exact=True).click()
    expect(source).to_have_value(raw)
    notes.get_by_role('button', name='Rich text', exact=True).click()
    rich.fill('Confirm dates first.')
    rich.press('ControlOrMeta+a')
    notes.get_by_role('button', name='Bold', exact=True).click()
    expect(rich.locator('strong')).to_have_text('Confirm dates first.')
    rich.press('ControlOrMeta+Enter')
    expect(notes).to_be_hidden()
    expect(page.locator('.case-title')).to_have_text('Keep the title stable')
    expect(page.locator('.case-description-text strong')).to_have_text('Confirm dates first.')
    saved = app['api']('/api/cases?id='+case['id'])
    assert saved['title'] == case['title'] and '**Confirm dates first.**' in saved['body']
    page.get_by_role('button', name='Edit case title', exact=True).click()
    page.get_by_role('textbox', name='Case title', exact=True).fill('Discard this title')
    page.locator('#caseTitle').get_by_role('button', name='Cancel', exact=True).click()
    expect(page.locator('.case-title')).to_have_text('Keep the title stable')
    page.get_by_role('button', name='Edit case title', exact=True).click()
    page.get_by_role('textbox', name='Case title', exact=True).fill('A separate title edit')
    page.get_by_role('textbox', name='Case title', exact=True).press('ControlOrMeta+Enter')
    expect(page.locator('.case-title')).to_have_text('A separate title edit')
    expect(page.locator('.case-description-text strong')).to_have_text('Confirm dates first.')
    saved = app['api']('/api/cases?id='+case['id'])
    assert saved['body'].startswith('# A separate title edit\n')
    assert '**Confirm dates first.**' in saved['body']
    page.get_by_role('button', name='Edit case description', exact=True).click()
    page.screenshot(path='/tmp/holdview-case-description-rich.png', full_page=True)
