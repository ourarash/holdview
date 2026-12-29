"""Readable role tabs and brief presentation, using invented research figures."""
from datetime import datetime, timezone
import re

import pytest
from playwright.sync_api import expect

from holdview.store import markdown_record

pytestmark = pytest.mark.e2e_browser


def test_compact_brief_overview_renders_exact_chart_and_opens_highlighted_evidence(browser_page, app):
    from holdview.brief_overview import validate
    body='''# NVDA

## What's new

[Inference] **Wait before adding shares.** The recovery still needs evidence of cash generation.

[Fact] Earnings beat expectations in the latest quarter.

[Inference] Heavy spending and weak pricing remain concerns.

[Inference] Better bookings must produce cash after spending.

## Cash generation

Analyst forecasts, October 29, 2026, in USD millions. [Original report](https://example.com/research.pdf#page=2).

| Forecast | 2026E | 2027E | 2028E |
|---|---:|---:|---:|
| Free cash flow | −800 | −250 | +125 |

## What to watch

- Stronger bookings without heavier discounts would help.
- A sustained cash surplus would strengthen the case.
- More difficult financing would weaken the case.
'''
    def point(text):return dict(text=text,quote=text)
    value=dict(title='Progress is encouraging. Cash is still the test.',summary='The latest results help, but cash generation still needs to improve.',
        view='Wait before adding',support=point('Earnings beat expectations in the latest quarter.'),
        concern=point('Heavy spending and weak pricing remain concerns.'),test=point('Better bookings must produce cash after spending.'),
        watch=[dict(label=label,**point(text)) for label,text in [('Bookings','Stronger bookings without heavier discounts would help.'),
            ('Cash generation','A sustained cash surplus would strengthen the case.'),('Financing','More difficult financing would weaken the case.')]],
        chart=dict(section='Cash generation',row='Free cash flow',label='Cash after spending',unit='USD millions',basis='forecast',
            date_label='October 29, 2026',source='https://example.com/research.pdf#page=2'))
    meta=dict(kind='brief',ticker='NVDA',created='2026-12-01T12:00:00+00:00',brief_overview=validate(value,body))
    app['store'].write('briefs/NVDA.md',markdown_record(meta,body));before=app['store'].path('briefs/NVDA.md').read_bytes()
    page=browser_page;page.set_viewport_size({'width':1440,'height':1000})
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    card=page.get_by_role('region',name='Brief at a glance',exact=True)
    expect(card).to_be_visible()
    expect(card.get_by_role('heading',name='How the evidence connects',exact=True)).to_be_visible()
    expect(card.get_by_role('heading',name='Cash after spending',exact=True)).to_be_visible()
    expect(card.get_by_role('heading',name='What to watch next',exact=True)).to_be_visible()
    expect(card.locator('.brief-chart-value')).to_have_text(['−800','−250','+125'])
    expect(card.locator('.brief-chart-kind')).to_have_text(['forecast','forecast','forecast'])
    assert card.locator('.brief-mini-chart').bounding_box()['height']<=131
    assert card.bounding_box()['height']<650
    assert page.locator('.brief-takeaway').count()==0,'Do not repeat the old oversized takeaway above the overview'
    card.get_by_role('button',name='Based on what? ↗',exact=True).click()
    expect(page.get_by_role('dialog',name='Overview sources')).to_contain_text('original dates and conditions')
    page.get_by_role('dialog',name='Overview sources').get_by_role('button',name='Show the source table',exact=True).click()
    source=page.locator('.brief-source-highlight')
    expect(source).to_have_count(1)
    expect(source).to_contain_text('Free cash flow')
    expect(source.locator('xpath=ancestor::details')).to_have_attribute('open','')
    card.get_by_role('button',name='Show supporting evidence',exact=True).click()
    expect(page.locator('.brief-source-highlight')).to_contain_text('Earnings beat expectations')
    expect(page.locator('.brief-source-highlight')).to_have_count(1)
    expect(page.locator('.brief-sections')).to_contain_text('Wait before adding shares.')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert card.locator('.brief-mini-chart').bounding_box()['height']<=131
    assert app['store'].path('briefs/NVDA.md').read_bytes()==before


def saved_run(app, *, status='completed', same_provider=False):
    from urllib.parse import quote
    from holdview.job_activity import save_run
    from holdview.research_threads import start_thread, record_event
    store = app['store']
    source = store.rows('research/index.csv')[0]
    stamp = datetime.now(timezone.utc).isoformat()
    roles = {'bull':'claude', 'bear':'codex', 'risk':'codex' if same_provider else 'agy', 'answer':'codex'}
    job = dict(id='side-thread-run',kind='brief',ticker='NVDA',depth='panel',status=status,created=stamp,
        roles=list(roles),models=[],agent_calls={},drafts={},activities=[],progress=[],text='',path='briefs/NVDA.md' if status=='completed' else '',
        agent_instructions='Saved shared instructions.',provenance={'attachments':[source], 'evidence':'reviews/frozen-synthetic.md'})
    store.write('reviews/frozen-synthetic.md', '# Frozen evidence\n\nSynthetic saved facts.')
    for role,agent in roles.items():
        request = f'Review NVDA from the {role} perspective. Use the saved original source.'
        thread = start_thread(store,job,role,agent,'# FROZEN EVIDENCE\nSynthetic facts\n\n# TASK\n'+request)
        job['agent_calls'][role] = dict(agent=agent,status='completed',reported_model='model-'+role,task=request,call_id=thread['id'])
        job['models'].append(dict(role=role,agent=agent,model='model-'+role))
        record_event(store,thread,dict(type='provider.status',phase='working',model='model-'+role,thread_id='native-'+role,turn_id='turn-'+role))
        record_event(store,thread,dict(type='response.delta',item_id='intro',text='I will check the original.'))
        record_event(store,thread,dict(type='response.completed',item_id='intro',phase='commentary',text='I will check the original.'))
        record_event(store,thread,dict(type='activity.updated',activity=dict(id='search',kind='webSearch',status='completed',query='Synthetic original results',output='Complete reported output.')))
        text = f'[Inference] The {role} response. [Original PDF]({quote(source["path"])}#page=1).\n\n' + '\n\n'.join('Saved source paragraph '+str(i)+'.' for i in range(28))
        record_event(store,thread,dict(type='response.completed',item_id='final',phase='final_answer',text=text))
        record_event(store,thread,dict(type='call.completed',text=text))
        job['drafts'][role] = text
    job['text'] = job['drafts']['answer']
    save_run(store,job)
    store.write('briefs/NVDA.md',markdown_record({'kind':'brief','ticker':'NVDA','created':stamp,'job_id':job['id']},'# NVDA\n\n## Takeaway\n\nThe saved center brief.\n\n## Business\n\nOriginal business evidence.'))
    return job


def test_actual_threads_keep_pdf_in_center_preserve_scroll_and_restore_personal_chat(browser_page, app):
    page = browser_page
    job = saved_run(app)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    page.locator('.agents-launcher').click()
    page.get_by_role('tab',name='Codex',exact=True).click()
    page.locator('#chatInput').fill('My unsent personal question')
    page.get_by_role('button',name='View agent threads',exact=True).click()
    pane = page.locator('#researchThreads')
    expect(pane).to_be_visible()
    expect(page.get_by_role('tab',name='Group',exact=True)).to_have_attribute('aria-selected','true')
    expect(page.locator('#mainContent')).to_contain_text('The saved center brief.')
    page.evaluate('window.centerBeforeThreads=document.querySelector(".brief-reader")')
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(pane).to_contain_text('The bear response.')
    expect(pane.locator('.research-thread-identity')).to_have_attribute('title',re.compile('model-bear'))
    assert page.evaluate('window.centerBeforeThreads===document.querySelector(".brief-reader")')
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    page.locator('#modalBody').get_by_role('button',name='Inspect exact input',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('native-bear')
    expect(page.locator('#modalBody')).to_contain_text('Synthetic facts')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    page.locator('#modalBody .research-tool summary').click()
    expect(page.locator('#modalBody')).to_contain_text('Complete reported output.')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    pane.get_by_role('link',name='Original PDF',exact=True).click()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    expect(page.locator('#pdfPageInput')).to_have_value('1')
    expect(page.get_by_role('tab',name='Codex',exact=True)).to_have_attribute('aria-selected','true')
    log = pane.locator('.research-thread-log')
    log.evaluate('(el)=>{el.scrollTop=220;}')
    before = log.evaluate('(el)=>el.scrollTop')
    assert before > 100
    page.get_by_role('tab',name='Claude',exact=True).click()
    expect(pane).to_contain_text('The bull response.')
    page.get_by_role('tab',name='Agy',exact=True).click()
    expect(pane).to_contain_text('The risk response.')
    page.get_by_role('tab',name='Codex',exact=True).click()
    assert abs(log.evaluate('(el)=>el.scrollTop')-before)<5
    expect(page.locator('#pdfCanvas')).to_be_visible()
    page.get_by_role('button',name='Personal chats',exact=True).click()
    expect(page.locator('#chatInput')).to_have_value('My unsent personal question')
    expect(pane).not_to_be_visible()
    page.get_by_role('button',name='Conversation history',exact=True).click()
    page.get_by_role('button',name='Research runs',exact=True).click()
    page.locator('[data-run-id="'+job['id']+'"]').click()
    expect(pane).to_be_visible()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    # A refresh reopens this saved conversation alongside the same PDF.
    page.get_by_role('tab',name='Codex',exact=True).click()
    page.reload()
    expect(pane).to_contain_text('The bear response.')
    expect(page.locator('#pdfCanvas')).to_be_visible()
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    pane.get_by_role('link',name='Original PDF',exact=True).click()
    expect(page.locator('#appShell')).to_have_class(re.compile('dock-closed'))
    expect(page.locator('#pdfCanvas')).to_be_visible()
    page.locator('.agents-launcher').click()
    expect(pane).to_be_visible()
    expect(page.get_by_role('tab',name='Codex',exact=True)).to_have_attribute('aria-selected','true')


def test_same_provider_keeps_separate_role_conversations(browser_page, app):
    page = browser_page
    job = saved_run(app,same_provider=True)
    page.goto(app['url']+'/#view=job&id='+job['id']);page.reload()
    page.get_by_role('tab',name='Codex',exact=True).click()
    pane = page.locator('#researchThreads')
    chooser = pane.get_by_role('combobox',name='Run conversation',exact=True)
    expect(chooser.locator('option')).to_have_text(['Bear','Risk'])
    chooser.select_option(label='Risk')
    expect(pane).to_contain_text('The risk response.')
    expect(pane).not_to_contain_text('The bear response.')
    page.get_by_role('tab',name='Group',exact=True).click()
    expect(pane).to_contain_text('The answer response.')
    expect(pane).not_to_contain_text('The risk response.')
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(chooser).to_have_value(next(t['id'] for t in job['threads'] if t['role']=='risk'))


def test_live_updates_do_not_steal_tab_document_or_reading_position(browser_page, app):
    from holdview.job_activity import save_run
    from holdview.research_threads import record_event
    page = browser_page
    job = saved_run(app,status='running')
    page.route('**/api/job?id='+job['id'],lambda route:route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id='+job['id']);page.reload()
    pane = page.locator('#researchThreads')
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(pane).to_contain_text('The bear response.')
    log = pane.locator('.research-thread-log')
    log.evaluate('(el)=>{el.scrollTop=90;}')
    before = log.evaluate('(el)=>el.scrollTop')
    page.evaluate('window.savedCenter=document.querySelector("#mainContent").firstElementChild')
    bear = next(t for t in job['threads'] if t['role']=='bear')
    record_event(app['store'],bear,dict(type='response.completed',item_id='late',phase='commentary',text='New public update from bear.'))
    author = next(t for t in job['threads'] if t['role']=='answer')
    record_event(app['store'],author,dict(type='response.completed',item_id='late',phase='commentary',text='The final summary is ready.'))
    save_run(app['store'],job)
    expect(pane).to_contain_text('New public update from bear.')
    expect(page.get_by_role('tab',name='Codex',exact=True)).to_have_attribute('aria-selected','true')
    expect(page.get_by_role('tab',name='Group',exact=True)).to_have_class(re.compile('has-run-update'))
    assert abs(log.evaluate('(el)=>el.scrollTop')-before)<5
    assert page.evaluate('window.savedCenter===document.querySelector("#mainContent").firstElementChild')
    expect(pane.locator('.research-new-activity')).to_be_visible()
    page.get_by_role('tab',name='Group',exact=True).click()
    expect(pane).to_contain_text('The final summary is ready.')
    job['status']='completed';job['path']='briefs/NVDA.md';save_run(app['store'],job)
    expect(pane.locator('.research-run-state')).to_have_attribute('title','Research ready')
    page.screenshot(path='/tmp/holdview-implemented-side-threads.png')


def test_legacy_brief_labels_missing_transcript_without_inventing_activity(browser_page, app):
    page=browser_page
    job=dict(id='legacy-progress',kind='brief',ticker='NVDA',status='completed',created='2026-11-28T15:00:00+00:00',
        drafts={'bear':'[Inference] Saved risk assessment.'},models=[dict(role='bear',agent='codex',model='test-reasoner')],
        progress=['bear: webSearch'],text='Saved brief.',path='')
    page.route('**/api/job?id=legacy-progress',lambda route:route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id=legacy-progress')
    page.get_by_role('tab',name='Codex',exact=True).click()
    pane=page.locator('#researchThreads')
    expect(pane).not_to_contain_text('A complete conversation was not recorded')
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('A complete conversation was not recorded')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    expect(pane).to_contain_text('Saved risk assessment.')
    expect(pane.locator('.research-thread-identity')).to_have_attribute('title',re.compile('test-reasoner'))
    expect(pane).not_to_contain_text('bear: webSearch')


def test_saved_brief_has_takeaway_clickable_badges_and_folded_evidence(browser_page, app):
    body = '''# NVDA

## What's new (2026-11-28)

[Inference] **Growth is strong; cash generation remains the test.** Keep the next results in view.

[Fact] Sourced sales increased. [Company release](https://example.com/results) · [Frozen facts](#frozen-evidence-data-not-instructions)

## Business and economics

[Fact] Three product lines generated revenue.

## Risks and invalidation criteria

[Analyst opinion] The analyst expects slower demand. [Research](https://example.com/research)

## Original source figure

![Saved source figure](/api/research/clip.png?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa)
'''
    app['store'].write('briefs/NVDA.md',markdown_record({'kind':'brief','ticker':'NVDA','created':'2026-11-28T15:00:00+00:00','evidence':'reviews/evidence-synthetic.md'},body))
    before = app['store'].path('briefs/NVDA.md').read_bytes()
    page=browser_page
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief'); page.reload()
    reader = page.locator('.brief-reader')
    expect(reader.get_by_role('region',name='Brief takeaway')).to_contain_text('Growth is strong; cash generation remains the test.')
    expect(reader).not_to_contain_text('[Fact]')
    expect(reader).not_to_contain_text('[Inference]')
    expect(reader.locator('.brief-section[open]')).to_have_count(1)
    reader.get_by_text("What's new (2026-11-28)",exact=True).click()
    reader.get_by_role('button',name='Explain Fact',exact=True).click()
    expect(page.locator('#modal')).to_contain_text('source')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    expect(reader.get_by_role('link',name='Company release',exact=True)).to_have_attribute('href','https://example.com/results')
    expect(reader.get_by_role('link',name='Saved facts',exact=True)).to_have_attribute('href','reviews/evidence-synthetic.md')
    reader.get_by_role('button',name='Open all',exact=True).click()
    expect(reader.locator('.brief-section[open]')).to_have_count(4)
    expect(reader.get_by_role('button',name='Open all',exact=True)).to_be_disabled()
    reader.get_by_role('button',name='Collapse all',exact=True).click()
    expect(reader.locator('.brief-section[open]')).to_have_count(0)
    expect(reader.get_by_role('button',name='Collapse all',exact=True)).to_be_disabled()
    reader.get_by_text('Risks and invalidation criteria',exact=True).click()
    expect(reader.get_by_role('button',name='Collapse all',exact=True)).to_be_enabled()
    reader.get_by_role('button',name='Open all',exact=True).click()
    expect(reader.get_by_role('button',name='Explain Analyst opinion',exact=True)).to_be_visible()
    expect(reader.locator('img')).to_have_attribute('src','/api/research/clip.png?id=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert app['store'].path('briefs/NVDA.md').read_bytes() == before


@pytest.mark.parametrize('legacy',[False,True])
def test_reviewer_follow_up_keeps_context_draft_and_saved_history(browser_page,app,legacy):
    from holdview.job_activity import save_run
    page=browser_page
    job=saved_run(app,same_provider=True)
    for call in job['agent_calls'].values():call['agent']='codex'
    for model in job['models']:model['agent']='codex'
    for thread in job['threads']:thread['agent']='codex'
    if legacy:
        job['threads']=[]
        for call in job['agent_calls'].values():call.pop('call_id',None)
    save_run(app['store'],job)
    before=app['store'].path('briefs/NVDA.md').read_bytes()
    page.goto(app['url']+'/#view=job&id='+job['id']);page.reload()
    pane=page.locator('#researchThreads')
    page.get_by_role('tab',name='Codex',exact=True).click()
    pane.get_by_role('combobox',name='Run conversation',exact=True).select_option(label='Bear')
    box=pane.get_by_role('textbox',name='Research follow-up message')
    expect(box).to_be_enabled()
    header_height=pane.locator('.research-run-header').bounding_box()['height']
    assert header_height<=36
    first_message=pane.locator('.research-thread-log .chat-message-card').first.bounding_box()
    assert first_message['y']-pane.bounding_box()['y']<=48
    assert pane.locator('.research-thread-log .research-request,.research-thread-log .research-tool').count()==0
    box.fill('Explain the financing risk')
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/job/thread/reply')) as sent:
        box.press('Enter')
    assert sent.value.post_data_json['targets']==['bear']
    expect(pane.locator('.chat-message-card.user')).to_contain_text('Explain the financing risk')
    expect(pane).to_contain_text('Review concentration against your policy.',timeout=15000)
    expect(pane.locator('.research-reply-status')).to_have_text('')
    box.fill('My next unsent question')
    page.get_by_role('tab',name='Group',exact=True).click()
    expect(pane.locator('.chat-message-card.user')).to_have_count(0)
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(box).to_have_text('My next unsent question')
    page.reload()
    expect(pane.locator('.chat-message-card.user')).to_contain_text('Explain the financing risk')
    assert app['store'].path('briefs/NVDA.md').read_bytes()==before


def test_research_group_tags_summary_one_agent_and_everyone_in_one_saved_room(browser_page,app):
    from holdview.job_activity import save_run
    page=browser_page
    job=saved_run(app,same_provider=True)
    for call in job['agent_calls'].values():call['agent']='codex'
    for model in job['models']:model['agent']='codex'
    for thread in job['threads']:thread['agent']='codex'
    save_run(app['store'],job)
    page.goto(app['url']+'/#view=job&id='+job['id']);page.reload()
    pane=page.locator('#researchThreads')
    box=pane.get_by_role('textbox',name='Research follow-up message')
    expect(box).to_be_enabled()
    box.fill('@Su')
    box.press('Escape')
    expect(pane.locator('.research-mention-menu')).not_to_be_visible()
    expect(page.locator('#appShell')).not_to_have_class(re.compile('dock-closed'))
    box.press('ControlOrMeta+a')
    box.type('@Su')
    pane.locator('[data-research-mention="Summary"]').click()
    box.fill(pane.locator('#researchReplyInput').input_value()+'Explain your conclusion')
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/job/thread/reply')) as sent:
        box.press('Enter')
    assert sent.value.post_data_json['targets']==['answer']
    expect(pane).to_contain_text('Review concentration against your policy.',timeout=15000)
    expect(pane.locator('.research-reply-status')).to_have_text('')
    box.fill('@all Where do you agree and disagree?')
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/job/thread/reply')) as sent:
        box.press('Enter')
    assert set(sent.value.post_data_json['targets'])=={'bull','bear','risk','answer'}
    expect(pane.locator('.chat-message-card.user')).to_have_count(2)
    expect(pane.locator('.research-reply-status')).to_have_text('',timeout=15000)
    room=app['api']('/api/job/thread?id='+job['id']+'&call=group')
    assert [[t['role'] for t in r['turns']] for r in room['replies']]==[['answer'],['bull','bear','risk','answer']]
    assert all(t['status']=='completed' for r in room['replies'] for t in r['turns'])
    page.reload()
    expect(pane.locator('.chat-message-card.user')).to_have_count(2)
    expect(pane.locator('.chat-message-header strong')).to_contain_text(['Codex','Codex','Me','Codex · Summary','Me','Codex · Bull','Codex · Bear','Codex · Risk','Codex · Summary'])


def test_batched_input_is_not_done_until_the_final_review_and_retains_delivery_details(browser_page,app):
    from holdview.job_activity import save_run
    from holdview.research_threads import record_event
    page=browser_page;job=saved_run(app)
    risk=next(t for t in job['threads'] if t['role']=='risk')
    job.update(status='running',path='')
    job['agent_calls']['risk'].update(status='working',input_coverage={'status':'reading','completed':1,'total':3})
    save_run(app['store'],job)
    page.route('**/api/job?id='+job['id'],lambda route:route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id='+job['id']);page.reload()
    page.get_by_role('tab',name='Agy',exact=True).click()
    pane=page.locator('#researchThreads')
    expect(pane).to_contain_text('Reading your sources in parts · 1 of 3 done')
    expect(pane.locator('.research-thread-identity')).to_have_attribute('title',re.compile('Working'))
    job['agent_calls']['risk']['status']='failed';job['status']='failed'
    expect(pane).to_contain_text('Review incomplete · 1/3 batches verified')
    expect(pane.locator('.research-thread-identity')).to_have_attribute('title',re.compile('Failed'))
    job['agent_calls']['risk']['status']='working';job['status']='running'
    # Receiving all documents is distinct from completing the substantive review.
    job['agent_calls']['risk']['input_coverage'].update(status='synthesizing',completed=3)
    page.route('**/api/job/rerun-role',lambda route:route.fulfill(json=job))
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/job/rerun-role')) as retry:
        page.locator('#modalBody').get_by_role('button',name='Retry this reviewer',exact=True).click()
    assert retry.value.post_data_json=={'id':job['id'],'role':'risk'}
    expect(pane).to_contain_text('Preparing the review')
    expect(pane.locator('.research-thread-identity')).to_have_attribute('title',re.compile('Working'))
    text='## Position\n\nThe final batched risk review is ready, with cited dated evidence.'
    record_event(app['store'],risk,{'type':'response.completed','item_id':'batch-notes','phase':'commentary','text':'Notes from every source batch.'})
    record_event(app['store'],risk,{'type':'call.completed','text':text})
    coverage={'status':'completed','completed':3,'total':3,'source_count':2,'batches':[]}
    job['agent_calls']['risk'].update(status='completed',input_coverage=coverage)
    job['drafts']['risk']=text;job.update(status='completed',path='briefs/NVDA.md',summary_stale_roles=['risk'])
    save_run(app['store'],job)
    expect(pane).to_contain_text('The final batched risk review is ready')
    expect(pane.locator('.research-thread-log')).not_to_contain_text('Notes from every source batch.')
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('3/3 batches verified · 2 sources')
    page.locator('#modalBody').get_by_text('Source batch notes',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Notes from every source batch.')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('tab',name='Group',exact=True).click()
    expect(pane.locator('.research-summary-date')).to_have_text('Earlier summary')
