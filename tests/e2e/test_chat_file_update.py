"""A named local report can be used and saved from the chat request itself."""
import pytest
from playwright.sync_api import expect

from holdview.demo import sample_pdf
from holdview.store import digest, markdown_record, now, read_record

pytestmark=pytest.mark.e2e_browser


def test_named_pdf_updates_the_brief_in_chat_and_offers_undo(browser_page,app,tmp_path):
    page=browser_page
    old=markdown_record({'kind':'brief','ticker':'NVDA'},'# NVDA\n\nMy original investment thesis.')
    app['store'].write('briefs/NVDA.md',old)
    report=tmp_path/'new morning report.pdf';raw=sample_pdf();report.write_bytes(raw)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    page.get_by_role('button',name='Continue in chat →',exact=True).click()
    page.locator('#chatInput').fill(f'try again can you update the brief based on this one as well: {report}')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Updated your NVDA brief',timeout=20000)
    expect(page.locator('#chatLog')).to_contain_text('new morning report.pdf')
    expect(page.get_by_role('button',name='Open updated brief',exact=True)).to_be_visible()
    expect(page.get_by_text('Save to research',exact=True)).to_have_count(0)
    assert report.read_bytes()==raw
    assert app['store'].path('briefs/NVDA.md').read_text()!=old
    conversations=app['api']('/api/conversations?kind=chat')['conversations']
    assert conversations[0]['updated_brief']=='briefs/NVDA.md'
    page.reload()
    if not page.locator('#chatInput').is_visible():page.get_by_role('button',name='Toggle agents',exact=True).click()
    expect(page.get_by_role('button',name='Open updated brief',exact=True)).to_be_visible()
    page.get_by_role('button',name='Undo brief update',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Update undone.')
    expect(page.locator('#tickerContent')).to_contain_text('My original investment thesis.')
    assert app['store'].path('briefs/NVDA.md').read_text()==old


def test_missing_pdf_is_explained_in_chat_without_starting_an_agent(browser_page,app,tmp_path):
    page=browser_page
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill(f'Can you update the NVDA brief from {tmp_path}/missing.pdf')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Could not open missing.pdf on the Holdview computer')
    expect(page.locator('#chatLog')).to_contain_text('Check the path or upload that PDF here.')
    assert not app['api']('/api/state')['jobs']


def test_apply_answer_prepares_visual_summary_before_saving(browser_page,app):
    import json
    page=browser_page;store=app['store']
    body='''The saved file remains unchanged because this session is read-only.

# NVDA

## Assessment

Earnings beat expectations in the latest quarter.

Weak pricing and heavy ship spending remain concerns.

Stronger bookings need to become cash after spending.

## What to watch

A sustained surplus after spending would help.
'''
    store.write('reviews/test-inputs.md',markdown_record({},'```json\n'+json.dumps(dict(policy_status={'policy_known':True},signals=[],attachments=[]))+'\n```'))
    store.write('chats/test-visuals.md',markdown_record(dict(kind='chat',chat_schema=1,agent='codex',ticker='NVDA',created=now(),
        title='Saved answer for visual test',question='Explain the research.',conversation_id='visual-chat',evidence='reviews/test-inputs.md',
        brief_hash=digest(store.path('briefs/NVDA.md').read_bytes())),body))
    page.reload()
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('[data-agent-action="history"]').click()
    page.locator('[data-history-index]').filter(has_text='Saved answer for visual test').click()
    menu = page.get_by_text('Save to research', exact=True)
    apply = page.get_by_role('button', name='Apply answer to brief', exact=True)
    expect(menu).to_be_visible()
    expect(apply).to_be_hidden()
    menu.press('Enter')
    expect(page.get_by_role('button', name='Save updated review', exact=True)).to_be_visible()
    expect(apply).to_be_in_viewport()
    apply.focus()
    apply.press('Escape')
    expect(apply).to_be_hidden()
    expect(menu).to_be_focused()
    menu.click()
    page.locator('#chatInputEditor').click()
    expect(apply).to_be_hidden()
    menu.click()
    apply.click()
    expect(page.locator('.brief-overview')).to_be_visible(timeout=20000)
    expect(page.locator('.brief-overview')).to_contain_text('Cash still needs to improve')
    expect(page.locator('#tickerContent')).not_to_contain_text('this session is read-only')
    expect(page.get_by_role('button',name='Open updated brief',exact=True)).to_be_visible()
    meta,body=read_record(store.path('briefs/NVDA.md'))
    assert meta['brief_overview'] and 'Earnings beat expectations' in body
