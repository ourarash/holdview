import json
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_finding_detail_has_only_the_finding_and_can_classify_affected_holdings(browser_page, app):
    page = browser_page
    app['store'].put_rows('asset-types.csv', [{'ticker':t,'asset_type':'unclassified','source':'Synthetic','as_of':''} for t in ['NVDA','MSFT']])
    page.reload()
    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    page.locator('[data-finding-open="classify:portfolio"]').click()
    expect(page.locator('#findingClassifications tbody tr')).to_have_count(2)
    expect(page.locator('#findingsFilters')).to_have_count(0)
    expect(page.get_by_role('region', name='Accounts shown', exact=True)).to_have_count(0)
    expect(page.locator('.finding-detail')).to_contain_text('P2')
    expect(page.locator('.finding-detail')).not_to_contain_text('P0')
    page.screenshot(path='/tmp/holdview-classification-finding.png', full_page=True)
    page.get_by_label('Category for NVDA', exact=True).select_option('stock')
    page.get_by_role('button', name='Save classifications', exact=True).click()
    expect(page.get_by_label('Category for NVDA', exact=True)).to_have_count(0)
    expect(page.get_by_label('Category for MSFT', exact=True)).to_be_visible()
    page.get_by_label('Category for MSFT', exact=True).select_option('stock')
    page.get_by_role('button', name='Save classifications', exact=True).click()
    expect(page.get_by_role('heading', name='Holdings classified', exact=True)).to_be_visible()
    expect(page.locator('#findingClassifications')).to_have_count(0)
    page.reload()
    expect(page.get_by_role('heading', name='Holdings classified', exact=True)).to_be_visible()
    expect(page.locator('#findingsFilters')).to_have_count(0)
    page.get_by_role('button', name='← Back to findings', exact=True).click()
    expect(page.locator('#findingsFilters')).to_be_visible()
    expect(page.locator('[data-finding-open="classify:portfolio"]')).to_have_count(0)
    assert {r['ticker']:r['asset_type'] for r in app['store'].rows('asset-types.csv')} == {'NVDA':'stock','MSFT':'stock'}


def test_case_and_global_threads_share_the_right_sidebar_without_losing_drafts(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    page.locator('#chatInput').fill('Keep this global draft')
    case = app['api']('/api/cases/create', {'finding':'concentration:NVDA'})
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    page.locator('#mainContent [data-case-open="'+case['id']+'"]').click()
    expect(page.locator('#discussPanel #chatInput')).to_be_visible()
    expect(page.locator('#discussPanel [role="tab"][data-agent="codex"]')).to_be_visible()
    expect(page.locator('#discussPanel [role="tab"][data-agent="claude"]')).to_be_visible()
    expect(page.locator('#discussPanel [role="tab"][data-agent="agy"]')).to_be_visible()
    expect(page.locator('#discussModelChip')).to_be_visible()
    expect(page.locator('#mainContent').get_by_role('heading', name=case['title'], exact=True)).to_have_count(1)
    scope = page.get_by_role('group', name='Conversation scope', exact=True)
    scope.get_by_role('button', name='Global', exact=True).click()
    expect(page.locator('#chatInput')).to_be_visible()
    expect(page.locator('#chatInput')).to_have_value('Keep this global draft')
    scope.get_by_role('button', name='Case', exact=True).click()
    page.locator('#chatInput').fill('Compare the options for this case')
    page.locator('#discussPanel [role="tab"][data-agent="claude"]').click()
    expect(page.locator('#chatInput')).to_have_value('')
    page.locator('#chatInput').fill('Claude draft for case')
    page.locator('#discussPanel [role="tab"][data-agent="codex"]').click()
    expect(page.locator('#chatInput')).to_have_value('Compare the options for this case')
    scope.get_by_role('button', name='Global', exact=True).click()
    expect(page.locator('#chatInput')).to_have_value('Keep this global draft')
    scope.get_by_role('button', name='Case', exact=True).click()
    expect(page.locator('#chatInput')).to_have_value('Compare the options for this case')
    page.locator('#sendChat').click()
    expect(page.locator('#chatLog [data-copy-chat]')).to_be_visible(timeout=20000)
    page.screenshot(path='/tmp/holdview-case-sidebar.png', full_page=True)
    scope.get_by_role('button', name='Global', exact=True).click()
    expect(page.locator('#chatInput')).to_have_value('Keep this global draft')
    assert app['api']('/api/conversations?kind=chat')['conversations'] == []
    assert len(app['api']('/api/conversations?kind=chat&case='+case['id'])['conversations']) == 1
    page.get_by_role('navigation', name='Main views').get_by_role('button', name='Portfolio', exact=True).click()
    expect(scope).to_be_hidden()
    expect(page.locator('#chatInput')).to_be_visible()
    page.reload()
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    page.locator('#mainContent [data-case-open="'+case['id']+'"]').click()
    expect(page.locator('#chatLog [data-copy-chat]')).to_be_visible()
    scope.get_by_role('button', name='Global', exact=True).click()
    expect(page.locator('#chatLog')).not_to_contain_text('Compare the options for this case')


def test_case_chat_is_nonmodal_at_phone_width(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title':'Synthetic case'})
    page.set_viewport_size({'width':390,'height':844})
    page.goto(app['url']+'/?phone-case=1#view=case&case='+case['id'])
    expect(page.locator('#discussPanel #chatInput')).to_be_visible()
    expect(page.locator('.agents-backdrop')).not_to_be_visible()
    main = page.locator('.main-area').bounding_box()
    chat = page.locator('#discussPanel').bounding_box()
    assert main['y']+main['height'] <= chat['y']+1
    trigger = page.get_by_role('button', name='Preview prompt context', exact=True)
    trigger.click()
    preview = page.get_by_role('dialog', name='Context for your next message', exact=True)
    expect(preview).to_contain_text(case['title'])
    expect(preview).to_contain_text(app['store'].snapshot()['accounts'][0]['as_of'])
    expect(preview.get_by_role('button', name='Open full inspector')).to_be_in_viewport()
    page.get_by_role('tab', name='Group', exact=True).click()
    expect(preview).to_be_hidden()
    trigger.click()
    expect(preview).to_contain_text(case['title'])
    expect(preview.get_by_role('button', name='Open full inspector')).to_be_in_viewport()


def test_findings_default_to_attention_and_clear_checks_have_no_priority_badge(browser_page, app):
    page = browser_page
    data = app['api']('/api/findings')
    base = next(i for i in data['findings'] if i['id'] == 'concentration:NVDA')
    data['findings'] = [base, {**base, 'id': 'cleared', 'title': 'Previously concentrated', 'state': 'clear', 'visible': False},
                        {**base, 'id': 'accepted', 'title': 'Accepted position', 'decision': 'accepted', 'visible': False}]
    page.route('**/api/findings', lambda route: route.fulfill(json=data))
    page.reload()
    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    expect(page.locator('#mainContent [data-finding-id]')).to_have_count(1)
    page.get_by_role('button', name='All findings', exact=False).filter(has=page.locator('small')).click()
    expect(page.locator('#mainContent [data-finding-id]')).to_have_count(3)
    expect(page.locator('[data-finding-id="cleared"]')).not_to_contain_text('P0')
    page.locator('[data-findings-filter="state"][data-value="clear"]').click()
    page.reload()
    expect(page.locator('#mainContent [data-finding-id]')).to_have_count(1)
    expect(page.locator('#mainContent [data-finding-id]')).to_contain_text('Previously concentrated')


def test_findings_show_calm_skeleton_and_sidebar_today_and_queue_tooltip(browser_page, app):
    page = browser_page
    held = []
    page.route('**/api/findings', lambda route: held.append(route))
    page.goto(app['url']+'/#view=findings')
    page.reload()
    expect(page.locator('#mainContent .skeleton-card').first).to_be_visible()
    expect(page.locator('#mainContent [aria-busy="true"]').first).to_be_visible()
    page.unroute('**/api/findings')
    for route in held:
        route.continue_()
    page.reload()
    expect(page.locator('#mainContent [data-finding-id="concentration:NVDA"]')).to_be_visible()
    expect(page.locator('#mainContent .skeleton-card')).to_have_count(0)
    page.get_by_role('navigation', name='Main views').get_by_role('button', name=re.compile('^Home')).click()
    expect(page).to_have_title('Today — Holdview')
    badge = page.locator('#queueCount')
    expect(badge).to_have_attribute('data-badge-title', 'Daily review queue')
    expect(badge).to_have_attribute('data-badge-body', re.compile('Daily Review'))


def test_findings_load_failure_offers_retry(browser_page, app):
    page = browser_page
    page.route('**/api/findings', lambda route: route.fulfill(status=503, json={'error': 'Temporary findings failure'}))
    page.goto(app['url']+'/#view=findings')
    page.reload()
    expect(page.get_by_role('alert').filter(has_text='Couldn’t load findings')).to_contain_text('Temporary findings failure')
    expect(page.get_by_text('Loading findings…', exact=True)).to_have_count(0)
    page.unroute('**/api/findings')
    page.get_by_role('button', name='Retry findings', exact=True).click()
    expect(page.locator('#mainContent [data-finding-id="concentration:NVDA"]')).to_be_visible()


def test_large_findings_list_pages_and_searches_the_complete_list(browser_page, app):
    page = browser_page
    data = app['api']('/api/findings')
    base = next(i for i in data['findings'] if i['id'] == 'concentration:NVDA')
    data['findings'] = [{**base, 'id': f'synthetic:{i}', 'title': f'Synthetic finding {i:03d}',
                         'priority': 'P2', 'trade_candidates': []} for i in range(120)]
    data['counts'] = {'P0': 0, 'P1': 0, 'P2': 120}
    page.route('**/api/findings', lambda route: route.fulfill(json=data))
    page.reload()
    expect(page.locator('[data-home-findings] [data-finding-id]')).to_have_count(5)
    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    expect(page.locator('#mainContent [data-finding-id]')).to_have_count(50)
    page.get_by_role('button', name='Next page', exact=True).click()
    expect(page.get_by_role('navigation', name='Findings pages')).to_contain_text('51–100 of 120 findings')
    page.reload()
    expect(page.get_by_role('navigation', name='Findings pages')).to_contain_text('51–100 of 120 findings')
    search = page.get_by_role('searchbox', name='Search findings')
    search.fill('Synthetic finding 119');search.press('Enter')
    expect(page.locator('#mainContent [data-finding-id]')).to_have_count(1)
    expect(page.locator('#mainContent [data-finding-id]')).to_contain_text('Synthetic finding 119')


def test_finding_case_chat_and_conclusion_survive_reload(browser_page, app):
    page = browser_page
    home = page.locator('[data-home-findings]')
    finding = home.locator('[data-finding-id="concentration:NVDA"]')
    expect(finding).to_be_visible()
    finding.get_by_role('button', name='Convert to case', exact=True).click()
    expect(page.locator('#caseNotes')).to_be_attached()
    assert '#view=case' in page.url
    comment = page.locator('#caseComment')
    comment.get_by_role('button', name='Markdown', exact=True).click()
    comment.locator('textarea').fill('Review notes\n\n| Option | Choice |\n| --- | --- |\n| Timing | Wait |\n\n```mermaid\ngraph LR\n A[Review] --> B[Wait]\n```')
    comment.get_by_role('button', name='Add comment').click()
    expect(page.get_by_role('cell', name='Timing', exact=True)).to_be_visible()
    expect(page.locator('#mainContent svg').first).to_be_visible()
    page.locator('.case-comments [data-comment-edit]').first.click()
    edit_form = page.locator('.case-comments [data-comment-edit-form]')
    edit_form.get_by_role('button', name='Markdown', exact=True).click()
    edit_form.locator('textarea').fill('Updated review notes\n\n| Option | Choice |\n| --- | --- |\n| Timing | Wait |\n\n```mermaid\ngraph LR\n A[Review] --> B[Wait]\n```')
    edit_form.get_by_role('button', name='Save comment', exact=True).click()
    expect(page.locator('.case-comments').get_by_text('Updated review notes', exact=True)).to_be_visible()
    first_comment = page.locator('#comment-1')
    expect(first_comment.locator('.comment-num-link')).to_have_text('#1')
    expect(first_comment.locator('.comment-author-link')).to_have_attribute('href', re.compile(r'&comment=1$'))
    first_comment.locator('.comment-copy-menu > summary').click()
    copy_menu = first_comment.locator('.comment-copy-menu .workspace-options-menu')
    expect(copy_menu.get_by_role('button', name='Copy relative path', exact=True)).to_be_visible()
    expect(copy_menu.get_by_role('button', name='Copy full path', exact=True)).to_be_visible()
    expect(copy_menu.get_by_role('button', name='Copy URL', exact=True)).to_be_visible()
    page.keyboard.press('Escape')
    expect(copy_menu).to_be_hidden()
    first_comment.locator('[data-comment-edit]').click()
    first_comment.get_by_role('button', name='Delete', exact=True).click()
    expect(first_comment.get_by_role('button', name='Confirm delete', exact=True)).to_be_visible()
    first_comment.get_by_role('button', name='Cancel', exact=True).click()
    expect(first_comment).to_be_visible()
    expect(page.locator('[data-finding-trade]')).to_have_count(0)
    page.locator('#chatInput').fill('Explain the basic options and help me reach a conclusion. No action is required.')
    page.locator('#sendChat').click()
    copy = page.locator('#chatLog').get_by_role('button', name='Copy as comment', exact=True)
    expect(copy).to_be_visible(timeout=20000)
    copy.click()
    expect(page.locator('#mainContent').get_by_text('From chat', exact=False)).to_be_visible()
    notes = page.locator('#caseNotes')
    page.get_by_role('button', name='Edit case description', exact=True).click()
    notes.get_by_role('textbox', name='Description', exact=True).fill('Wait for more information. I may do nothing.')
    notes.get_by_role('button', name='Save description', exact=True).click()
    expect(page.locator('.case-description-text').get_by_text('Wait for more information. I may do nothing.', exact=True)).to_be_visible()
    page.get_by_label('Case status', exact=True).select_option('closed')
    expect(page.get_by_label('Case status', exact=True)).to_have_value('closed')
    expect(page.locator('#caseMetadataStatus')).to_have_text('Saved')
    cases = app['api']('/api/cases')['cases']
    case = cases[0]
    assert case['status'] == 'closed'
    current = app['api']('/api/findings')
    row = next(i for i in current['findings'] if i['id'] == 'concentration:NVDA')
    assert row['state'] == 'active' and not row['visible']
    assert app['api']('/api/conversations?kind=chat')['conversations'] == []
    threads = app['api']('/api/conversations?kind=chat&case='+case['id'])['conversations']
    assert len(threads) == 1
    saved = app['store'].path(threads[0]['path']).read_text()
    assert 'case:' in saved
    evidence = app['store'].records('reviews')
    assert any('case_context' in r['body'] and 'portfolio_facts' in r['body'] for r in evidence if r.get('kind') == 'evidence')
    page.reload()
    expect(page.get_by_label('Case status', exact=True)).to_have_value('closed')
    expect(page.locator('.case-description-text').get_by_text('Wait for more information. I may do nothing.', exact=True)).to_be_visible()
    page.locator('.case-evidence > summary').click()
    expect(page.locator('#mainContent [data-finding-open="concentration:NVDA"]')).to_be_visible()
    page.screenshot(path='/tmp/holdview-phase1-case.png', full_page=True)


def test_finding_actions_filters_and_pretrade(browser_page, app):
    page = browser_page
    row = page.locator('[data-home-findings] [data-finding-id="concentration:NVDA"]')
    expect(row).to_be_visible()
    row.get_by_role('button', name='Accept for now', exact=True).click()
    expect(page.locator('[data-home-findings] [data-finding-id="concentration:NVDA"]')).to_have_count(0)
    app['api']('/api/findings/action', {'id': 'concentration:NVDA', 'action': 'reset'})
    from holdview.store import markdown_record, read_record
    policy = app['store'].path('AGENTS.md')
    meta, body = read_record(policy)
    policy.write_text(markdown_record({**meta, 'position_cap_pct': 14}, body))
    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    expect(page.get_by_role('heading', name='Findings', exact=True, level=1)).to_be_visible()
    expect(page.locator('#mainContent [data-finding-id="concentration:NVDA"]')).to_contain_text('14% cap')
    search = page.get_by_role('searchbox', name='Search findings')
    search.fill('NVDA')
    search.press('Enter')
    page.get_by_role('button', name='P0', exact=False).filter(has=page.locator('small')).first.click()
    page.reload()
    expect(page.get_by_role('searchbox', name='Search findings')).to_have_value('NVDA')
    mainrow = page.locator('#mainContent [data-finding-id="concentration:NVDA"]')
    expect(mainrow).to_be_visible()
    expect(mainrow.locator('[data-finding-trade]')).to_have_count(0)
    mainrow.locator('.badge-kind-concentration').hover()
    tip = page.locator('.badge-hover-card')
    expect(tip).to_be_visible()
    expect(tip).to_contain_text('Concentration check')
    mainrow.get_by_role('button', name='Accept for now', exact=True).hover()
    expect(tip).to_contain_text('Resurfaces automatically')
    mainrow.locator('[data-source-dates=Holdings]').hover()
    expect(tip).to_contain_text('Holdings export date')
    page.keyboard.press('Escape')
    expect(tip).to_have_count(0)
    snooze_menu = mainrow.locator('.ticket-snooze-menu')
    expect(snooze_menu).to_be_visible()
    snooze_summary = snooze_menu.locator('summary')
    snooze_summary.click()
    expect(snooze_menu).to_have_attribute('open', '')
    page.keyboard.press('Escape')
    expect(snooze_menu).not_to_have_attribute('open', '')
    expect(snooze_summary).to_be_focused()
    snooze_summary.click()
    expect(snooze_menu).to_have_attribute('open', '')
    page.get_by_role('heading', name='Findings', exact=True, level=1).click()
    expect(snooze_menu).not_to_have_attribute('open', '')
    expect(mainrow.get_by_role('button', name='Dismiss', exact=True)).to_be_visible()
    page.screenshot(path='/tmp/holdview-phase1-findings.png', full_page=True)


def test_sidebar_is_two_links_and_cases_filter_in_the_main_pane(browser_page, app):
    page = browser_page
    opened = app['api']('/api/cases/create', {'title': 'Review allocation'})
    closed = app['api']('/api/cases/create', {'title': 'Cash plan'})
    app['api']('/api/cases/save', {'id': closed['id'], 'hash': closed['hash'], 'status': 'closed', 'resolution': 'Keep a cushion'})
    page.reload()
    navigation = page.get_by_role('group', name='Findings and cases', exact=True)
    expect(navigation.locator('button')).to_have_count(2)
    expect(navigation.locator('details')).to_have_count(0)
    navigation.get_by_role('button', name='Cases', exact=True).click()
    expect(page.get_by_role('heading', name='Cases', level=1)).to_be_visible()
    expect(page.locator('#mainContent').get_by_role('button', name='Review allocation', exact=True)).to_be_visible()
    page.locator('#caseFilters [data-case-filter="status"][data-value="closed"]').click()
    expect(page.locator('#mainContent').get_by_role('button', name='Cash plan', exact=True)).to_be_visible()
    expect(page.locator('#mainContent').get_by_role('button', name='Review allocation', exact=True)).to_have_count(0)
    page.get_by_role('searchbox', name='Search cases').fill('cushion')
    page.get_by_role('searchbox', name='Search cases').press('Enter')
    page.reload()
    expect(page.get_by_role('searchbox', name='Search cases')).to_have_value('cushion')
    expect(page.locator('#caseFilters [data-value="closed"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#mainContent').get_by_role('button', name='Cash plan', exact=True)).to_be_visible()
    page.screenshot(path='/tmp/holdview-phase1-cases-list.png', full_page=True)


def test_global_reply_can_be_kept_in_a_new_case(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    page.locator('[data-chat-prompt="portfolio_review"]').click()
    page.locator('#chatInput').fill('Explain the basic portfolio issues in plain English.')
    page.locator('#sendChat').click()
    reply = page.locator('#chatLog .chat-message-card:not(.user)').last
    copy = reply.locator('.message-copy-picker > summary')
    keep = reply.locator('.keep-finding-picker > summary')
    expect(copy).to_be_visible(timeout=20000)
    assert abs(copy.bounding_box()['y'] - keep.bounding_box()['y']) < 1
    expect(page.locator('#chatLog .chat-save-actions')).to_have_count(0)
    paragraph = reply.locator('.markdown p').first
    paragraph.evaluate('(el) => getSelection().selectAllChildren(el)')
    keep.click()
    expect(reply.get_by_role('textbox', name='Selected passage')).to_have_value(paragraph.inner_text())
    keep.press('Escape')
    expect(reply.locator('[data-keep-form]')).to_be_hidden()
    expect(keep).to_be_focused()
    expect(page.locator('#discussPanel')).to_be_visible()
    copy.click()
    reply.get_by_role('button', name='Copy as comment', exact=True).click()
    expect(page.locator('.case-ticket')).to_be_visible()
    expect(page.locator('#discussPanel #chatInput')).to_be_visible()
    case = app['api']('/api/cases')['cases'][0]
    saved = app['api']('/api/cases?id='+case['id'])
    comment = next(c for c in saved['comments'] if c['author'] == 'agent')
    assert comment['source'].startswith('chats/')
    assert comment['snapshot'] and comment['as_of']
    assert 'Review concentration' in comment['body']


def test_refresh_keeps_the_current_case_visible_while_reloading(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Synthetic refresh case', 'description': 'Keep these notes visible.'})
    data = app['api']('/api/state')
    data['deferred'] = []
    data.pop('startup_cache', None)
    page.route('**/api/state', lambda route: route.fulfill(json=data))
    with page.expect_response('**/api/findings') as loaded:
        page.goto(app['url']+'/#view=case&case='+case['number'])
    loaded.value.finished()
    description = page.locator('.case-description-text')
    expect(description).to_contain_text('Keep these notes visible.')
    pending = []
    page.route('**/api/cases?id=*', lambda route: pending.append(route))
    with page.expect_response('**/api/cases?id=*') as response:
        try:
            with page.expect_request('**/api/cases?id=*'):
                page.get_by_role('button', name='Refresh all stocks', exact=True).click()
            expect(description).to_be_visible()
            expect(page.locator('#mainContent')).not_to_contain_text('Loading case…')
            assert pending
        finally:
            page.unroute('**/api/cases?id=*')
            for route in pending:
                route.continue_()
    response.value.finished()
    expect(description).to_contain_text('Keep these notes visible.')


def test_case_ticket_metadata_is_editable_and_evidence_is_separate_from_comments(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'finding': 'concentration:NVDA'})
    page.goto(app['url']+'/#view=case&case='+case['id'])
    main = page.locator('#mainContent')
    expect(main.locator('h1')).to_have_count(1)
    expect(main.locator('.case-ticket > .case-metadata')).to_have_count(1)
    expect(main.locator('.case-content > .case-description')).to_have_count(1)
    expect(main.get_by_role('heading', name='Description', exact=True)).to_be_visible()
    expect(main.get_by_text('Current finding', exact=True)).to_have_count(0)
    expect(main.locator('.case-comments')).not_to_contain_text('Portfolio facts')
    expect(main.locator('.case-evidence')).to_contain_text('Portfolio facts')
    expect(main.locator('.case-evidence')).not_to_have_attribute('open', '')
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('Keep this unsent comment')
    page.get_by_role('button', name='Edit case description', exact=True).click()
    page.locator('#caseNotes').get_by_role('textbox', name='Description', exact=True).fill('My unfinished case notes')
    page.get_by_label('Case priority', exact=True).select_option('P2')
    expect(page.locator('#caseMetadataStatus')).to_have_text('Saved')
    page.get_by_label('Case status', exact=True).select_option('closed')
    expect(page.get_by_label('Case status', exact=True)).to_have_value('closed')
    expect(page.locator('#caseMetadataStatus')).to_have_text('Saved')
    expect(page.locator('#caseComment textarea')).to_have_value('Keep this unsent comment')
    expect(page.locator('#caseNotes textarea')).to_have_value('My unfinished case notes')
    saved = app['api']('/api/cases?id='+case['id'])
    assert saved['priority'] == 'P2' and saved['status'] == 'closed'
    assert saved['body'] == case['body']
    page.reload()
    expect(page.get_by_label('Case status', exact=True)).to_have_value('closed')
    expect(page.get_by_label('Case priority', exact=True)).to_have_value('P2')
    sizes = main.evaluate("""root => ({body: parseFloat(getComputedStyle(root.querySelector('.case-description p')).fontSize),
        metadata: parseFloat(getComputedStyle(root.querySelector('#caseMetadata select')).fontSize),
        label: parseFloat(getComputedStyle(root.querySelector('#caseMetadata label')).fontSize),
        height: root.querySelector('.case-metadata').getBoundingClientRect().height})""")
    assert sizes['body'] >= 16 and sizes['metadata'] >= 16 and sizes['label'] >= 14
    assert sizes['height'] < 200
    page.screenshot(path='/tmp/holdview-ticket-case.png', full_page=True)
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('Keep this comment after a failed save')
    page.route('**/api/cases/save', lambda route: route.fulfill(status=409, json={'error':'This case changed. Reload before saving your notes.'}))
    page.get_by_label('Case priority', exact=True).select_option('P1')
    expect(page.locator('#caseMetadataStatus')).to_contain_text('This case changed')
    expect(page.get_by_label('Case priority', exact=True)).to_have_value('P2')
    expect(page.locator('#caseComment textarea')).to_have_value('Keep this comment after a failed save')
    assert app['api']('/api/cases?id='+case['id'])['priority'] == 'P2'



def test_data_finding_names_problems_and_contextual_import_fixes_the_account(browser_page, app):
    from datetime import timedelta
    page = browser_page
    day = app['store'].today()
    old = (day-timedelta(days=22)).isoformat()
    account = 'Synthetic refresh account'
    content = f'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nSchwab,{account},IRA,{old},SYNTH,stock,10,20,\n'
    app['api']('/api/import', {'content': content, 'filename': 'synthetic-old.csv'})
    identity = 'data:Schwab:Synthetic%20refresh%20account'
    from urllib.parse import quote
    page.goto(app['url']+'/#view=findings&finding='+quote(identity, safe=''))
    panel = page.locator('.finding-detail')
    expect(panel.locator('.finding-description')).to_contain_text('22 days old')
    expect(panel.locator('.finding-description')).to_contain_text('SYNTH')
    expect(panel.locator('.finding-description')).to_contain_text('current Schwab holdings export')
    expect(panel.locator('[data-readiness-update]')).to_have_count(1)
    expect(panel.locator('.readiness-status')).to_have_count(0)
    expect(panel.get_by_role('button', name='Accept for now', exact=True)).not_to_be_visible()
    expect(panel.locator('.finding-evidence')).not_to_have_attribute('open', '')
    panel.locator('.finding-evidence > summary').click()
    expect(panel.locator('.finding-evidence')).to_contain_text(old)
    expect(panel.locator('.finding-evidence')).to_contain_text('Tax lots · optional')
    expect(page.locator('#findingsFilters')).to_have_count(0)
    panel.get_by_role('button', name='Update account data', exact=True).click()
    dialog = page.get_by_role('dialog')
    expect(dialog).to_contain_text('Update Schwab · '+account)
    expect(dialog.locator('.import-context')).to_contain_text('Accounts → Positions')
    dialog.get_by_role('button', name='Other CSV / manual mapping', exact=True).click()
    form = page.locator('#importForm')
    expect(form.locator('[name=broker]')).to_have_value('Schwab')
    expect(form.locator('[name=account]')).to_have_value(account)
    expect(form.locator('[name=kind]')).to_have_value('positions')
    expect(form.locator('[name=account_type]')).to_have_value('IRA')
    updated = content.replace(old, day.isoformat()).encode()
    page.locator('#csvFile').set_input_files({'name': 'synthetic-current.csv', 'mimeType': 'text/csv', 'buffer': updated})
    expect(page.get_by_role('heading', name='Explicit column mapping')).to_be_visible()
    form.get_by_role('button', name='Validate & import', exact=True).click()
    expect(dialog).not_to_be_visible()
    current = app['api']('/api/findings')
    finding = next(i for i in current['findings'] if i['id'] == identity)
    assert finding['state'] == 'clear'
    assert finding['as_of'] == day.isoformat()
    assert next(c for c in finding['data_checks'] if c['kind'] == 'positions')['status'] == 'current'


def test_data_case_is_a_description_with_account_link_not_an_import_screen(browser_page, app):
    from datetime import timedelta
    page = browser_page
    old = (app['store'].today()-timedelta(days=22)).isoformat()
    account = 'Synthetic prices'
    content = f'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nSchwab,{account},taxable,{old},SYNTH,stock,10,20,\n'
    app['api']('/api/import', {'content': content, 'filename': 'synthetic.csv'})
    case = app['api']('/api/cases/create', {'finding': 'data:Schwab:Synthetic%20prices'})
    page.goto(app['url']+'/?data-case=1#view=case&case='+case['id'])
    description = page.locator('.case-description')
    expect(description.locator('.case-description-text')).to_contain_text('22 days old')
    expect(description.locator('.case-description-text')).to_contain_text('SYNTH')
    expect(description.locator('[data-readiness-finding]')).to_have_count(0)
    expect(description.locator('.readiness-status')).to_have_count(0)
    expect(description.get_by_text('No plan or conclusion yet.', exact=True)).to_have_count(0)
    expect(description.get_by_role('button', name='Import', exact=False)).to_have_count(0)
    page.screenshot(path='/tmp/holdview-refresh-case.png', full_page=True)
    page.locator('[data-case-account]').click()
    expect(page.get_by_role('region', name='Accounts shown', exact=True)).to_be_visible()
    expect(page.locator('[data-selected-account]')).to_have_count(1)
    expect(page.locator('[data-selected-account]')).to_contain_text(account)
    expect(page.get_by_role('dialog')).not_to_be_visible()
    assert '#view=portfolio' in page.url


def test_new_case_asks_for_title_and_description_before_creating(browser_page, app):
    page = browser_page
    original = len(app['api']('/api/cases')['cases'])
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    header = page.locator('.cases-page-header')
    button = header.get_by_role('button', name='New case', exact=True)
    expect(button).to_be_visible()
    assert 'primary-pill' in button.get_attribute('class')
    title_box = header.locator('h1').bounding_box()
    button_box = button.bounding_box()
    assert abs(title_box['y']-button_box['y']) < 20
    button.click()
    form = page.locator('#caseCreate')
    expect(form).to_be_visible()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    form.get_by_label('Title', exact=True).fill('Review employer stock')
    form.locator('[name=description]').fill('Compare keeping this position with reducing it over time.')
    assert len(app['api']('/api/cases')['cases']) == original
    page.screenshot(path='/tmp/holdview-new-case.png', full_page=True)
    form.get_by_role('button', name='Cancel', exact=True).click()
    expect(header.get_by_role('button', name='New case', exact=True)).to_be_visible()
    assert len(app['api']('/api/cases')['cases']) == original
    header.get_by_role('button', name='New case', exact=True).click()
    form.get_by_label('Title', exact=True).fill('Review employer stock')
    form.locator('[name=description]').fill('Compare keeping this position with reducing it over time.')
    form.get_by_role('button', name='Create case', exact=True).click()
    expect(page.locator('#mainContent h1')).to_have_text('Review employer stock')
    expect(page.locator('.case-description')).to_contain_text('Compare keeping this position with reducing it over time.')
    cases = app['api']('/api/cases')['cases']
    assert len(cases) == original+1
    saved = next(c for c in cases if c['title'] == 'Review employer stock')
    assert 'Compare keeping this position with reducing it over time.' in saved['body']
    assert saved['status'] == 'open' and saved['number'].startswith('CS-')
    expect(page.locator('.case-ticket .case-number')).to_have_text(saved['number'])
    expect(page).to_have_url(re.compile(r'#view=case&case='+saved['number']+r'$'))
    page.reload()
    expect(page.locator('.case-description')).to_contain_text('Compare keeping this position with reducing it over time.')
    expect(page.locator('.case-ticket .case-number')).to_have_text(saved['number'])
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    search = page.get_by_role('searchbox', name='Search cases', exact=True)
    search.fill(saved['number']); search.press('Enter')
    expect(page.locator('#mainContent .finding-row')).to_have_count(1)
    expect(page.locator('#mainContent .finding-row .case-number')).to_have_text(saved['number'])


def test_numbered_case_urls_preserve_edits_and_legacy_links(browser_page, app):
    page = browser_page
    case = app['api']('/api/cases/create', {'title': 'Short case URL'})
    short_hash = '#view=case&case='+case['number']
    page.goto(app['url']+'/?case-url=short'+short_hash)
    expect(page.locator('.case-ticket .case-number')).to_have_text(case['number'])
    expect(page).to_have_url(re.compile(re.escape(short_hash)+r'$'))
    expect(page).to_have_title(re.compile('Short case URL'))
    with page.expect_response('**/api/cases/save') as saved:
        page.get_by_label('Case priority', exact=True).select_option('P2')
    assert saved.value.ok, saved.value.text()
    expect(page.get_by_label('Case priority', exact=True)).to_have_value('P2')
    page.locator('#caseComment').get_by_role('textbox', name='New comment', exact=True).fill('Notes saved through the short URL.')
    page.locator('#caseComment').get_by_role('button', name='Add comment', exact=True).click()
    expect(page.locator('#caseComments')).to_contain_text('Notes saved through the short URL.')
    assert app['api']('/api/cases?id='+case['number'])['priority'] == 'P2'
    assert app['store'].path('cases/'+case['number']+'/case.md').is_file()
    page.reload()
    expect(page.locator('#caseComments')).to_contain_text('Notes saved through the short URL.')
    page.get_by_role('navigation', name='Main views').get_by_role('button', name='Portfolio', exact=True).click()
    page.go_back()
    expect(page).to_have_url(re.compile(re.escape(short_hash)+r'$'))
    expect(page.locator('.case-ticket .case-number')).to_have_text(case['number'])
    page.goto(app['url']+'/?case-url=legacy#view=case&case='+case['id'])
    expect(page.locator('#caseComments')).to_contain_text('Notes saved through the short URL.')
    expect(page).to_have_url(re.compile(re.escape(short_hash)+r'$'))
    page.locator('#activityBar').get_by_role('button', name='Cases', exact=True).click()
    page.locator('#mainContent').get_by_role('button', name=case['title'], exact=True).click()
    expect(page).to_have_url(re.compile(re.escape(short_hash)+r'$'))


def test_review_portfolio_keep_as_finding_resolve_and_case(browser_page, app):
    from holdview.store import markdown_record
    page = browser_page
    chat_path = 'chats/chat-phase11.md'
    app['store'].write(chat_path, markdown_record({
        'kind': 'chat',
        'conversation_id': 'conv-phase11',
        'agent': 'codex',
        'model': 'gpt-5',
        'created': '2026-12-20T09:00:00+00:00',
        'question': 'Review my portfolio',
        'history': [],
    }, 'Observation 1: Check overlap between your core holdings before adding more.'), immutable=True)

    page.goto(app['url'] + '/#view=home')
    page.reload()
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    page.get_by_role('tab', name='Claude', exact=True).click()
    card = page.locator('[data-chat-prompt="portfolio_review"]')
    expect(card).to_be_visible()
    expect(card).to_contain_text('Review my portfolio')
    card.click()
    expect(page.locator('#chatInput')).to_have_value(re.compile('at most 5'))
    page.get_by_role('tab', name='Codex', exact=True).click()

    # Keep a suggestion from the restored chat reply as an Agent suggestion finding.
    msg = page.locator('.chat-message-card').filter(has_text='Check overlap between your core holdings')
    expect(msg).to_be_visible()
    msg.locator('.keep-finding-picker > summary').click()
    form = msg.locator('[data-keep-form]')
    form.locator('input[name="title"]').fill('Review core holding overlap')
    form.locator('select[name="priority"]').select_option('P1')
    form.locator('textarea[name="quote"]').fill('Check overlap between your core holdings before adding more.')
    form.get_by_role('button', name='Save as finding', exact=True).click()

    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    row = page.locator('#mainContent .finding-row').filter(has_text='Review core holding overlap')
    expect(row).to_be_visible()
    expect(row).to_contain_text('Agent suggestion')
    page.reload()
    row = page.locator('#mainContent .finding-row').filter(has_text='Review core holding overlap')
    expect(row).to_be_visible()
    row.get_by_role('button', name='Review core holding overlap', exact=True).click()
    expect(page.locator('.finding-detail')).to_contain_text('Check overlap between your core holdings before adding more.')
    expect(page.locator('.finding-detail').get_by_role('button', name='Open source chat →', exact=True)).to_be_visible()
    page.locator('.finding-detail').get_by_role('button', name='Resolved', exact=True).click()
    page.locator('#activityBar').get_by_role('button', name='Findings', exact=True).click()
    expect(page.locator('#mainContent .finding-row').filter(has_text='Review core holding overlap')).to_have_count(0)

    # Work through in a case from a chat reply creates a linked case.
    msg = page.locator('.chat-message-card').filter(has_text='Check overlap between your core holdings')
    msg.locator('.keep-finding-picker > summary').click()
    form = msg.locator('[data-keep-form]')
    form.locator('input[name="title"]').fill('Core overlap deep dive')
    form.locator('textarea[name="quote"]').fill('Check overlap between your core holdings.')
    form.get_by_role('button', name='Work through in a case', exact=True).click()
    expect(page.locator('.case-ticket-header h1')).to_have_text('Core overlap deep dive')
    expect(page.locator('.case-ticket')).to_contain_text(chat_path)
    # Archive (delete) the global chat directly from the inline history dropdown.
    page.get_by_role('button', name='Global', exact=True).click()
    page.get_by_role('button', name='Conversation history', exact=True).click()
    menu = page.locator('#discussHistoryMenu')
    expect(menu).to_be_visible()
    menu.locator('[data-history-delete]').first.click()
    expect(menu.get_by_role('button', name='Delete', exact=True)).to_be_visible()
    menu.get_by_role('button', name='Cancel', exact=True).click()
    expect(menu.locator('.agent-history-item')).to_have_count(1)
    menu.locator('[data-history-delete]').first.click()
    menu.get_by_role('button', name='Delete', exact=True).click()
    expect(menu.locator('.agent-history-item')).to_have_count(0)
    assert (app['store'].root / 'archive/chats/chat-phase11.md').is_file()


@pytest.mark.parametrize('view', ['findings', 'cases'])
def test_ticket_account_filters_keep_each_selection_visible(browser_page, app, view):
    page = browser_page
    page.goto(app['url'] + '/#view=' + view)
    bar = page.get_by_role('region', name='Accounts shown', exact=True)
    chips = bar.locator('[data-selected-account]')
    account_count = len(app['store'].rows('accounts.csv'))
    expect(chips).to_have_count(account_count)
    for chip in chips.all():
        expect(chip).to_be_visible()
    key = chips.first.get_attribute('data-selected-account')
    chips.first.click()
    expect(bar.locator('[data-selected-account]')).to_have_count(account_count - 1)
    bar.get_by_role('button', name='Include accounts', exact=True).click()
    menu = page.get_by_role('group', name='Include accounts', exact=True)
    expect(menu).to_be_visible()
    menu.locator('[data-hv-account="' + key + '"]').check()
    expect(bar.locator('[data-selected-account]')).to_have_count(account_count)
    page.keyboard.press('Escape')
    expect(menu).to_be_hidden()
    for chip in bar.locator('[data-selected-account]').all():
        expect(chip).to_be_visible()
