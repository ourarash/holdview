import re

import pytest
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def test_source_pdf_clip_preview_brief_link_and_zoom(browser_page, app):
    from urllib.parse import quote
    page = browser_page
    doc = app['api']('/api/state')['research'][0]
    original = app['store'].path(doc['path']).read_bytes()
    page.goto(app['url'] + '/#view=pdf&path=' + quote(doc['path'], safe='') + '&page=2')
    expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    page.get_by_role('button', name='Clip figure to brief', exact=True).click()
    crop = page.locator('.pdf-crop-layer')
    expect(crop).to_be_focused()
    box = crop.bounding_box()
    page.mouse.move(box['x'] + box['width'] * .1, box['y'] + box['height'] * .1)
    page.mouse.down(); page.mouse.move(box['x'] + box['width'] * .85, box['y'] + box['height'] * .4, steps=6); page.mouse.up()
    page.get_by_role('button', name='Preview selection', exact=True).click()
    expect(page.locator('.pdf-clip-preview')).to_be_visible()
    expect(page.locator('#modalBody')).to_contain_text('page 2')
    page.locator('#pdfClipForm [name=caption]').fill('Source figure for my brief')
    page.locator('#pdfClipForm [name=ticker]').fill('TEST')
    page.get_by_role('button', name='Add to brief', exact=True).click()
    figure = page.locator('img.pdf-source-figure')
    expect(figure).to_be_visible()
    figure.scroll_into_view_if_needed()
    page.wait_for_function('document.querySelector("img.pdf-source-figure")?.complete && document.querySelector("img.pdf-source-figure")?.naturalWidth > 0')
    path = app['store'].path('briefs/TEST.md')
    text = path.read_text()
    assert doc['path'].replace(' ', '%20') in text
    source = page.get_by_role('link', name=re.compile('Source:.*p. 2'))
    source.click()
    expect(page.locator('.pdf-region-mark')).to_be_visible()
    expect(page.locator('#pdfCitationNotice')).to_contain_text('Source figure highlighted')
    before = page.locator('.pdf-region-mark').bounding_box()['width']
    page.get_by_label('PDF zoom', exact=True).select_option('75')
    page.wait_for_function('(w) => Math.abs((document.querySelector(".pdf-region-mark")?.getBoundingClientRect().width ?? w) - w) > 1', arg=before)
    page.reload()
    expect(page.locator('.pdf-region-mark')).to_be_visible()
    assert app['store'].path(doc['path']).read_bytes() == original
    # Insertion survives reload; Undo is guarded against later edits.
    page.goto(app['url'] + '/#view=file&path=briefs%2FTEST.md')
    page.reload()
    expect(figure).to_be_visible()
    page.get_by_role('link', name=re.compile('Source:.*p. 2')).click()
    expect(page.locator('.pdf-region-mark')).to_be_visible()


def test_clip_cancels_when_page_changes_and_images_cannot_load_remote_urls(browser_page, app):
    from urllib.parse import quote
    page = browser_page
    doc = app['api']('/api/state')['research'][0]
    page.goto(app['url'] + '/#view=pdf&path=' + quote(doc['path'], safe=''))
    expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    page.get_by_role('button', name='Clip figure to brief', exact=True).click()
    page.get_by_role('button', name='Next ›', exact=True).click()
    expect(page.locator('.pdf-crop-layer')).to_have_count(0)
    app['store'].write('briefs/TEST.md', '# TEST\n\n![blocked](https://example.com/tracker.png)\n\n<img src="/api/file?path=settings.md" srcset="https://example.com/a.png 1x">')
    requests = []
    page.on('request', lambda r: requests.append(r.url))
    page.goto(app['url'] + '/#view=file&path=briefs%2FTEST.md')
    page.reload()
    expect(page.locator('#mainContent .markdown')).to_be_visible()
    expect(page.locator('#mainContent .markdown img')).to_have_count(0)
    assert not any('example.com' in url for url in requests)


def test_pdf_figure_phone_preview_and_undo(browser_page, app):
    from urllib.parse import quote
    page = browser_page; page.set_viewport_size({'width': 390, 'height': 844})
    doc = app['api']('/api/state')['research'][0]
    page.goto(app['url'] + '/#view=pdf&path=' + quote(doc['path'], safe=''))
    expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    page.get_by_role('button', name='Clip figure to brief', exact=True).click()
    page.get_by_role('button', name='Whole page', exact=True).click()
    page.get_by_role('button', name='Preview selection', exact=True).click()
    expect(page.locator('.pdf-clip-preview')).to_be_visible()
    assert page.locator('#modal').evaluate('(el) => el.scrollWidth <= el.clientWidth + 1')
    page.screenshot(path='/tmp/holdview-pdf-clip-phone.png')
    page.locator('#pdfClipForm [name=ticker]').fill('TEST')
    page.get_by_role('button', name='Add to brief', exact=True).click()
    expect(page.locator('img.pdf-source-figure')).to_be_visible()
    page.locator('#toast').get_by_role('button', name='Undo', exact=True).click()
    expect(page.locator('img.pdf-source-figure')).to_have_count(0)
    assert app['store'].path('briefs/TEST.md').read_text() == ''


def test_cached_candles_do_not_wait_for_indicators_or_workspace_refresh(browser_page):
    page=browser_page;held=[];requests=[]
    page.route('**/api/signals/read',lambda route:held.append(route))
    page.on('request',lambda r:requests.append(r.url))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    assert not any(url.endswith('/api/state') for url in requests)
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','false')
    page.wait_for_function('document.querySelector("#chartMount canvas") !== null')
    for route in held:route.continue_()
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','true')
    before=len(requests)
    page.get_by_role('button',name='Explain Trend',exact=True).click()
    page.locator('#modalBody [data-signal-plot=trend]').click()
    expect(page.locator('#sma50')).to_be_checked()
    expect(page.locator('#sma200')).to_be_checked()
    assert len(requests)==before


def test_loading_message_is_selectable_and_panel_width_survives_reload(browser_page):
    page=browser_page;held=[]
    page.route('**/api/state',lambda route:held.append(route))
    page.reload(wait_until='domcontentloaded')
    message=page.get_by_role('status').filter(has_text='Opening your workspace')
    expect(message).to_be_visible()
    assert not message.evaluate('(el)=>!!el.closest("[inert]")')
    rect=message.bounding_box()
    page.mouse.move(rect['x']+20,rect['y']+rect['height']/2)
    page.mouse.down();page.mouse.move(rect['x']+260,rect['y']+rect['height']/2,steps=12);page.mouse.up()
    assert 'Opening' in page.evaluate('getSelection().toString()')
    for route in held:route.continue_()
    page.unroute('**/api/state')
    page.locator('#appShell:not([inert])').wait_for()
    handle=page.get_by_role('separator',name='Resize Files panel',exact=True)
    before=page.locator('.repo-sidebar').bounding_box()['width']
    handle.focus();handle.press('ArrowRight')
    expect(handle).to_have_attribute('aria-valuenow',str(round(before+20)))
    page.reload();page.locator('#appShell:not([inert])').wait_for()
    assert round(page.locator('.repo-sidebar').bounding_box()['width'])==round(before+20)



@pytest.mark.parametrize('width',[1440,1000])
def test_loading_skeleton_stays_between_the_open_side_panels(browser_page,width):
    page=browser_page;held=[]
    page.set_viewport_size({'width':width,'height':800})
    page.evaluate('localStorage.setItem("holdview-dock-open","1")')
    page.route('**/api/state',lambda route:held.append(route))
    page.reload(wait_until='domcontentloaded')
    expect(page.get_by_role('status').filter(has_text='Opening your workspace')).to_be_visible()
    page.wait_for_timeout(400)  # Let the agents panel finish sliding open.
    opening=page.locator('#workspaceOpening').bounding_box()
    dock=page.locator('#discussPanel').bounding_box()
    sidebar=page.locator('.repo-sidebar')
    assert opening['x']+opening['width']<=dock['x']+1
    if sidebar.is_visible():
        box=sidebar.bounding_box()
        assert opening['x']>=box['x']+box['width']-1
    for route in held:route.continue_()
    page.unroute('**/api/state')
    page.locator('#appShell:not([inert])').wait_for()
    expect(page.locator('#workspaceOpening')).to_have_count(0)

def test_home_leads_with_account_diagrams_and_ticker_requests_are_secondary(browser_page,app):
    page=browser_page
    expect(page.locator('.hv-layout-columns .card').first).to_have_class('card snapshot-card')
    expect(page.get_by_role('region',name='Asset mix',exact=True)).to_be_visible()
    expect(page.get_by_role('region',name='Largest holdings',exact=True)).to_be_visible()
    assert 'Before you decide' not in page.locator('#mainContent').inner_text()
    page.locator('.home-ranked [data-ticker=NVDA]').click()
    expect(page.locator('#tickerContent > .card').first).to_be_visible()
    expect(page.locator('.review-document-coverage')).not_to_have_attribute('open','')
    page.get_by_role('button',name='Chart & indicators',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
    assert page.locator('#chartMount').bounding_box()['y'] < 620
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.screenshot(path='/tmp/holdview-home-chart-desktop.png')
    page.get_by_role('button',name='Close agents',exact=True).click()
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth+1')
    page.screenshot(path='/tmp/holdview-chart-phone.png')
    page.goto(app['url']+'/#view=home')
    expect(page.get_by_role('region',name='Asset mix',exact=True)).to_be_visible()
    assert page.locator('body').evaluate('(e)=>e.scrollWidth<=innerWidth+1')
    page.screenshot(path='/tmp/holdview-home-phone.png')


def test_article_discussion_needs_no_tracked_claim_and_continues_after_reload(browser_page,app):
    from holdview.claims.store import records
    page=browser_page;submitted=[]
    page.on('request',lambda r:submitted.append(r.post_data_json) if r.method=='POST' and r.url.endswith('/api/jobs') else None)
    page.get_by_role('button',name='Research',exact=True).click()
    page.get_by_role('combobox',name='Research area',exact=True).select_option('claims')
    page.locator('[data-claim-add]').first.click()
    page.locator('#claimAdd textarea[name=text]').fill('NVDA will rise. A pasted article to evaluate in conversation.')
    page.locator('#claimAdd details > summary').click()
    expect(page.get_by_role('radio',name='Agy',exact=True)).to_be_enabled()
    page.get_by_role('button',name='Evaluate in chat',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    assert not records(app['store'],'claims')
    assert submitted[-1]['kind']=='chat' and submitted[-1]['discussion_origin']['capture_id']
    conversation=submitted[-1]['conversation_id']
    page.locator('#chatInput').fill('Which evidence matters most?')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#agentStatus')).to_have_text('Ready',timeout=15000)
    assert submitted[-1]['conversation_id']==conversation
    page.reload()
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Which evidence matters most?')
    expect(page.locator('.chat-pinned')).to_contain_text('Saved inputs keep their dates')


@pytest.mark.parametrize('kind', ['brief', 'review'])
def test_ask_about_selected_research_attaches_its_exact_passage_and_source(browser_page, app, kind):
    from urllib.parse import quote

    from holdview.store import digest, markdown_record

    store = app['store']
    path = 'briefs/NVDA.md' if kind == 'brief' else 'reviews/review-NVDA-passage.md'
    passage = 'Sustained margin deterioration is the main risk.'
    body = '\n\n'.join([
        '## Decision summary', 'Check the cost base at the next earnings update.',
        '### Main risks' if kind == 'review' else '## Main risks',
        'Watch for changes in demand. **Sustained margin deterioration** is the main risk. Cash is a separate issue.',
    ])
    store.write(path, markdown_record({'kind': kind, 'ticker': 'NVDA', 'created': '2026-11-27'}, body))

    page = browser_page
    route = f'#view=ticker&ticker=NVDA&tab={kind}' + (f'&review={quote(path, safe="")}' if kind == 'review' else '')
    page.goto(app['url'] + '/' + route)
    page.reload()
    if kind == 'brief':
        page.get_by_role('button', name='Open all', exact=True).click()
        paragraph = page.locator('.brief-sections p').filter(has_text=passage).first
    else:
        paragraph = page.locator('.review-section p').filter(has_text=passage).first
    expect(paragraph).to_be_visible()
    if kind == 'review':
        page.get_by_role('button', name='Toggle agents', exact=True).click()
        page.locator('#chatInputEditor').fill('Help me decide what to watch next.')

    submitted = []
    page.on('request', lambda request: submitted.append(request) if request.method == 'POST' and request.url.endswith('/api/jobs') else None)
    paragraph.evaluate('''(el) => {
        const range = document.createRange();
        range.setStart(el.querySelector('strong').firstChild, 0);
        range.setEnd(el.lastChild, ' is the main risk.'.length);
        getSelection().removeAllRanges();
        getSelection().addRange(range);
    }''')
    action = page.get_by_role('button', name='Ask about this passage', exact=True)
    expect(action).to_be_in_viewport()
    if kind == 'brief':
        page.keyboard.press('Tab')
        expect(action).to_be_focused()
        action.press('Enter')
    else:
        action.click()
    expect(action).to_be_hidden()
    composer = page.locator('#chatInputEditor')
    expect(composer).to_be_focused()
    expect(composer).to_contain_text('How does this passage' if kind == 'brief' else 'Help me decide what to watch next.')
    attachment = page.locator('#agentContexts [data-remove-context]').filter(has_text=passage)
    expect(attachment).to_contain_text(f'NVDA {kind}')
    assert not submitted

    with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/api/jobs')) as sent:
        page.get_by_role('button', name='Send', exact=True).click()
    assert sent.value.post_data_json['attachments'] == [{
        'path': path, 'hash': digest(store.path(path).read_bytes()), 'label': f'NVDA {kind}', 'selection': passage,
    }]
    assert sent.value.post_data_json['ticker'] == 'NVDA'
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed', timeout=15000)


def test_continue_review_keeps_frozen_context_and_saves_a_new_dated_review(browser_page,app):
    import json
    from holdview.store import markdown_record,digest
    store=app['store'];path='reviews/review-NVDA-discussion.md'
    pack={'as_of':'2026-10-01','policy_status':{'policy_known':True},'signals':[],
          'portfolio':{'total':'123.45','snapshot':{'accounts':[{'as_of':'2026-09-28'}]}}}
    store.write('reviews/evidence-discussion.md',markdown_record({},'# Frozen fact pack\n\n```json\n'+json.dumps(pack)+'\n```'))
    original=markdown_record({'kind':'review','ticker':'NVDA','created':'2026-10-01','evidence':'reviews/evidence-discussion.md','agents':[{'role':'synthesis','agent':'codex','model':'test-quick'}]},'## Decision summary\n\nAn earlier view.')
    store.write(path,original)
    page=browser_page;submitted=[]
    page.on('request',lambda r:submitted.append(r.post_data_json) if r.method=='POST' and r.url.endswith('/api/jobs') else None)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review');page.reload()
    page.get_by_role('button',name='Continue in chat →',exact=True).click()
    expect(page.get_by_role('button',name='Explain in plain English',exact=False)).to_be_visible()
    assert not submitted, 'Opening a conversation must not start a job'
    page.get_by_role('button',name='Explain in plain English',exact=False).click()
    expect(page.locator('#chatInput')).to_have_value(__import__('re').compile('Explain this in plain English'))
    assert not submitted, 'Choosing a prompt must leave it editable and unsent'
    draft=page.locator('#chatInput').input_value()
    page.get_by_role('button',name='Preview prompt context',exact=True).click()
    preview = page.get_by_role('dialog',name='Context for your next message',exact=True)
    expect(preview).to_contain_text('2026-09-28')
    expect(preview).not_to_contain_text('2026-10-01')
    page.keyboard.press('Escape')
    page.locator('.chat-pinned button').click()
    expect(page.get_by_role('dialog')).to_contain_text('2026-10-01')
    expect(page.get_by_role('dialog')).to_contain_text('123.45')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    expect(page.locator('#chatInput')).to_have_value(draft)
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    expect(page.locator('#agentStatus')).to_have_text('Ready')
    assert submitted[-1]['model']=='test-quick'
    assert submitted[-1]['discussion_origin']['hash']==digest(original)
    page.locator('#chatLog .message-context').first.click()
    expect(page.get_by_role('dialog')).to_contain_text('Actual inputs and instructions saved for this turn')
    expect(page.get_by_role('dialog')).to_contain_text('123.45')
    expect(page.get_by_role('dialog')).to_contain_text('Humanize and tighten the draft')
    expect(page.get_by_role('dialog')).to_contain_text(draft)
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_text('Save to research',exact=True).click()
    page.get_by_role('button',name='Save updated review',exact=True).click()
    page.wait_for_function('document.querySelector("#toast")?.textContent.includes("New review saved")')
    assert store.path(path).read_text()==original
    saved=next(r for r in store.records('reviews') if r.get('from_discussion'))
    frozen=store.path(saved['evidence']).read_text()
    assert '123.45' in frozen and '2026-10-01' in frozen
    assert saved['created']>'2026-10-01'


def test_late_daily_calculations_cannot_replace_a_requested_weekly_chart(browser_page):
    page=browser_page;read=[];settings=[]
    page.route('**/api/signals/read',lambda route:read.append(route))
    page.route('**/api/signals/settings?**',lambda route:settings.append(route))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Open trend chart for NVDA',exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.locator('#chartMount').evaluate('(el)=>el.dataset.originalDaily="yes"')
    page.get_by_label('Candle interval',exact=True).select_option('1wk')
    with page.expect_response(lambda response:response.url.endswith('/api/signals/read')):
        for route in read:route.continue_()
    expect(page.locator('#chartMount')).to_have_attribute('data-original-daily','yes')
    for route in settings:route.continue_()
    page.unroute('**/api/signals/read');page.unroute('**/api/signals/settings?**')
    expect(page.locator('.chart-card .card-subtitle')).to_contain_text('Weekly')
    expect(page.locator('#chartMount canvas').first).to_be_visible()


def test_command_search_and_decision_undo_are_keyboard_accessible(browser_page,app):
    page=browser_page
    page.keyboard.press('ControlOrMeta+k')
    page.get_by_role('textbox',name='Search',exact=True).fill('Journal')
    page.get_by_role('textbox',name='Search',exact=True).press('ArrowDown')
    page.get_by_role('textbox',name='Search',exact=True).press('Enter')
    expect(page.get_by_role('heading',name='Decision journal',exact=True)).to_be_visible()
    expect(page.locator('.journal-filters')).not_to_have_attribute('open','')
    page.get_by_role('button',name='+ Log decision',exact=True).click()
    page.locator('#journalForm [name=ticker]').fill('NVDA')
    page.get_by_role('radio',name='Hold',exact=True).check()
    page.get_by_label('Why this decision?',exact=True).fill('A disposable UI rehearsal')
    page.get_by_role('button',name='Save decision',exact=True).click()
    # Wait for the undo request itself; the store is checked directly afterwards.
    with page.expect_response(lambda r:r.url.endswith('/api/journal/void')):
        page.locator('#toast').get_by_role('button',name='Undo',exact=True).click()
    expect(page.locator('.journal-voided-entry')).to_have_count(0)
    assert not app['store'].journal()
    assert len(app['store'].rows('journal/decisions.csv'))==1
    assert app['store'].rows('journal/voids.csv')[0]['reason']=='Undid the save'


def test_organize_preview_moves_files_and_old_pdf_citations_still_open(browser_page,app):
    from holdview.store import markdown_record,now
    store=app['store'];report=store.rows('research/index.csv')[0];original=store.path(report['path']).read_bytes()
    rows=store.rows('research/index.csv');rows[0].update(tickers='NVDA',provider='Synthetic publisher',report_type='Research report',report_date='2026-11-20');store.put_rows('research/index.csv',rows)
    review='reviews/review-NVDA-organization.md'
    store.write(review,markdown_record({'kind':'review','ticker':'NVDA','created':now()},'## Decision summary\n\n[Original source](<'+report['path']+'#page=2>)'))
    page=browser_page;page.reload()
    page.get_by_role('button',name='Organize files…',exact=True).click()
    expect(page.get_by_role('dialog')).to_contain_text('research/NVDA/reports/')
    page.locator('#applyFileOrganization').click()
    expect(page.locator('#organizationStatus')).to_contain_text('Moved')
    assert store.path(report['path']).read_bytes()==original
    assert '/NVDA/reports/' in str(store.path(report['path']))
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.get_by_role('link',name='Original source',exact=True).click()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    expect(page.locator('#pdfTextLayer')).to_contain_text('Risks and invalidation')
    # Reviewers also cite the organized location supplied in their exact input.
    # It must resolve to the same permanent library identity.
    location=str(store.path(report['path']).relative_to(store.root))
    store.write(review,markdown_record({'kind':'review','ticker':'NVDA','created':now()},
        '## Decision summary\n\n[Organized source](<'+location+'#page=2>)'))
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    page.get_by_role('link',name='Organized source',exact=True).click()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    expect(page.locator('#pdfTextLayer')).to_contain_text('Risks and invalidation')


def test_pdf_arrival_previews_size_supported_identity_and_real_destination(browser_page,app,tmp_path):
    import io
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject,NameObject
    from holdview.demo import sample_pdf
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 16 Tf 40 760 Td (CFRA Stock Report) Tj 0 -24 Td (Ticker: NVDA) Tj 0 -24 Td (Report Date: 2026-11-20) Tj ET')
    writer.pages[0][NameObject('/Contents')]=writer._add_object(stream)
    output=io.BytesIO();writer.write(output);pdf=tmp_path/'PdfLoader_9.pdf';pdf.write_bytes(output.getvalue())
    page=browser_page;count=len(app['store'].rows('research/index.csv'))
    page.get_by_role('button',name='Research',exact=True).click()
    page.get_by_role('combobox',name='Research area',exact=True).select_option('sources')
    page.get_by_role('button',name='Upload PDFs',exact=True).click()
    page.locator('#uploadForm [name=files]').set_input_files(pdf)
    expect(page.locator('#pdfImportPreparation')).to_contain_text('KB')
    expect(page.locator('#pdfImportPreparation')).to_contain_text('research/NVDA/reports/2026-11-20 - CFRA - Stock Report.pdf')
    assert len(app['store'].rows('research/index.csv'))==count
    page.get_by_role('button',name='Add PDFs',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
    row=next(r for r in app['store'].rows('research/index.csv') if r.get('original_name')=='PdfLoader_9.pdf')
    assert row['path']=='research/NVDA/reports/2026-11-20 - CFRA - Stock Report.pdf'
    assert app['store'].path(row['path']).read_bytes()==output.getvalue()
    tree_row=page.locator('#fileTree [data-file="'+row['path']+'"]')
    expect(tree_row.locator('.tree-file-name')).to_have_text('CFRA - Stock Report')
    expect(tree_row.locator('.tree-file-detail')).to_have_text('2026-11-20')


def test_panel_budget_reclamps_on_open_and_drag_release_restores_selection(browser_page):
    page=browser_page
    page.evaluate('localStorage.setItem("holdview-left-width","160");localStorage.setItem("holdview-right-width","760")')
    page.reload();page.locator('#appShell:not([inert])').wait_for()
    left=page.get_by_role('separator',name='Resize Files panel',exact=True)
    left.focus();left.press('End')
    expect(left).to_have_attribute('aria-valuenow','520')
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    assert page.locator('.main-area').bounding_box()['width']>=359
    assert page.locator('.repo-sidebar').bounding_box()['width']<=321
    box=left.bounding_box();page.mouse.move(box['x']+5,box['y']+100);page.mouse.down()
    page.mouse.move(box['x']-20,box['y']+100,steps=4);page.mouse.up()
    assert page.locator('body').evaluate('(e)=>e.style.userSelect')!='none'
    right=page.get_by_role('separator',name='Resize Agents panel',exact=True)
    right.focus();right.press('Home')
    expect(right).to_have_attribute('aria-valuenow','300')
    page.reload();page.locator('#appShell:not([inert])').wait_for()
    assert page.evaluate('localStorage.getItem("holdview-right-width")')=='300'


def test_streaming_chat_preserves_reading_position_and_offers_new_activity(browser_page):
    page=browser_page
    text='\n\n'.join('Evidence paragraph '+str(i)+'. A long explanation that lets you read earlier material while the agent continues.' for i in range(55))
    job={'id':'scroll-test','kind':'chat','status':'running','text':text,'drafts':{'answer':text},'progress':[], 'path':'','models':[],'error':''}
    page.route('**/api/jobs',lambda route:route.fulfill(json=job))
    page.route('**/api/job?id=scroll-test',lambda route:route.fulfill(json=job))
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill('Explain the evidence')
    page.get_by_role('button',name='Send',exact=True).click()
    log=page.locator('#chatLog')
    expect(log).to_contain_text('Evidence paragraph 54')
    log.evaluate('(el)=>el.scrollTop=0')
    page.wait_for_function('document.querySelector("#chatLog")._following===false')
    job['text']+='\n\nA later finding arrived while you read.';job['drafts']['answer']=job['text']
    expect(page.locator('#chatNewActivity')).to_be_visible()
    assert log.evaluate('(el)=>el.scrollTop')<2
    page.locator('#chatNewActivity').click()
    page.wait_for_function('(()=>{const e=document.querySelector("#chatLog");return e.scrollHeight-e.scrollTop-e.clientHeight<9})()')
    expect(page.locator('#chatNewActivity')).to_be_hidden()
    job['status']='cancelled'
    expect(page.locator('#agentStatus')).to_have_text('Ready')


def test_file_reviews_use_reading_layout_cash_diagram_and_local_mermaid(browser_page,app):
    import io,json
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject,NameObject
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf
    from holdview.store import markdown_record,digest
    source='STATEMENTS OF CASH FLOWS For the Three Months Ended June 30, 2026 (in millions) Net income $ 12 Net cash provided by operating activities 1,201.25 900 Capital expenditures (1,500.5) (800)'
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()));stream=DecodedStreamObject()
    stream.set_data(('BT /F1 10 Tf 20 760 Td ('+source.replace('(','\\(').replace(')','\\)')+') Tj ET').encode());writer.pages[0][NameObject('/Contents')]=writer._add_object(stream)
    raw=io.BytesIO();writer.write(raw)
    store=app['store'];report=upload_pdf(store,'Synthetic cash statement.pdf',raw.getvalue(),tickers='TEST')
    pack={'as_of':'2026-06-30','policy_status':{'policy_known':True},'signals':[], 'attachments':[{'path':report['path'],'hash':report['hash']}], 'portfolio':{'total':'123.45'}}
    store.write('reviews/evidence-reading.md',markdown_record({},'# Frozen fact pack\n\n```json\n'+json.dumps(pack)+'\n```'))
    path='reviews/review-TEST-reading.md'
    body='## Decision summary\n\n[Inference] **Holding seems reasonable.** Watch whether cash improves.\n\n### Reasons to hold\n\n[Fact] The statement supplies operating cash and capital spending. [Statement](<'+report['path']+'#page=1>)\n\n```mermaid\nflowchart LR\n A[Contracts] --> B[Delivery]\n B --> C[Customer cash]\n```\n\n```mermaid\npie title Synthetic composition example\n "Services" : 60\n "Products" : 40\n```\n\n### Main risks\n\n```mermaid\nflowchart LR\n A[Safe] --> B[<img src=https://example.com/blocked onerror=alert(1)>]\n```\n\nFurther supporting detail stays available in the complete review.'
    store.write(path,markdown_record({'kind':'review','ticker':'TEST','created':'2026-06-30','evidence':'reviews/evidence-reading.md','from_discussion':'chats/synthetic.md','attachments':[]},body))
    original=store.path(path).read_bytes();page=browser_page;external=[]
    page.on('request',lambda r:external.append(r.url) if 'example.com/blocked' in r.url else None)
    page.goto(app['url']+'/#view=file&path='+__import__('urllib.parse',fromlist=['quote']).quote(path,safe=''));page.reload()
    expect(page.locator('.review-takeaway')).to_contain_text('Holding seems reasonable.')
    expect(page.locator('.review-basis')).to_contain_text('Original saved inputs · 0 added documents')
    page.locator('.review-basis summary').click()
    page.get_by_role('button',name='Inspect all saved inputs',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Synthetic cash statement.pdf')
    expect(page.locator('#modalBody')).to_contain_text('Original sources')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    assert 'Georgia' not in page.locator('.review-takeaway .markdown').evaluate('(el)=>getComputedStyle(el).fontFamily')
    expect(page.get_by_role('region',name='Cash-flow comparison')).to_contain_text('Three Months Ended June 30, 2026')
    expect(page.get_by_role('region',name='Cash-flow comparison')).to_contain_text('1.2B')
    expect(page.locator('.generated-diagram svg')).to_have_count(2,timeout=25000)
    expect(page.locator('.generated-diagram-error')).to_have_count(1)
    assert not external
    expect(page.locator('.review-original')).not_to_have_attribute('open','')
    page.get_by_role('button',name='Full report',exact=True).click()
    expect(page.locator('.review-original')).to_have_attribute('open','')
    assert digest(store.path(path).read_bytes())==digest(original)
    expect(page.locator('.technical-file-details summary')).to_have_text('Technical file details')
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('body').evaluate('(el)=>el.scrollWidth<=innerWidth+1')
    page.get_by_role('button',name='Log decision from this review',exact=True).click()
    expect(page.locator('#journalForm [name=ticker]')).to_have_value('TEST')
    page.get_by_role('radio',name='Watch',exact=True).check()
    page.get_by_label('Why this decision?',exact=True).fill('Disposable review reading test')
    page.get_by_role('button',name='Save decision',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
    assert store.journal()[0]['review']==path
