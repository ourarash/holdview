"""Readable role tabs and brief presentation, using invented research figures."""
from datetime import datetime, timedelta, timezone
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


def test_automatic_pdf_excerpt_step_shows_checks_instead_of_agent_json(browser_page, app):
    page = browser_page
    stamp = datetime.now(timezone.utc).isoformat()
    job = {'id': 'auto-figures', 'kind': 'brief', 'ticker': 'NVDA', 'agent': 'codex', 'status': 'running',
        'created': stamp, 'roles': ['answer', 'figures'], 'progress': [], 'activities': [{'role': 'figures', 'kind': 'message', 'text': '{"approved":["c1"]}'}], 'text': '', 'path': '',
        'models': [{'role': 'answer', 'agent': 'codex', 'model': 'vision-test'}, {'role': 'figures', 'agent': 'codex', 'model': 'vision-test'}],
        'agent_calls': {'answer': {'status': 'completed'}, 'figures': {'agent': 'codex', 'status': 'working',
            'task': 'Check the crops against originals', 'previous_calls': [{'task': 'Choose useful excerpts'}]}},
        'drafts': {'answer': '# NVDA\n\n## Cash flow\n\nA clear saved takeaway.', 'figures': '{"approved":["c1"]}'},
        'source_figures': {'status': 'working', 'message': 'Checking 1 crop against its original PDF page.', 'figures': [], 'notes': []}}
    page.route('**/api/job?id=auto-figures', lambda route: route.fulfill(json=job))
    page.goto(app['url'] + '/#view=job&id=auto-figures')
    expect(page.locator('#jobSummary')).to_contain_text('1 of 2 research steps finished')
    expect(page.get_by_role('progressbar', name='Completed research steps')).to_have_attribute('value', '1')
    page.get_by_role('tab', name=re.compile('Source figures')).click()
    panel = page.locator('#job-panel-figures')
    expect(panel).to_contain_text('Checking 1 crop against its original PDF page.')
    expect(panel).not_to_contain_text('"approved"')
    expect(page.locator('.job-activity-list')).not_to_contain_text('"approved"')
    expect(panel.locator('[data-role-status]')).to_have_text('Working')
    job['source_figures'] = {'status': 'skipped', 'message': 'No new PDF excerpt passed the relevance and crop checks.',
        'figures': [], 'notes': ['The crop cut off the footnote.']}
    job['status'] = 'completed'
    expect(panel).to_contain_text('No new PDF excerpt passed')
    expect(panel.locator('[data-role-status]')).to_have_text('Skipped')
    panel.get_by_text('Selection and crop checks', exact=True).click()
    expect(panel).to_contain_text('The crop cut off the footnote.')
    expect(page.get_by_role('progressbar', name='Completed research steps')).to_have_attribute('value', '2')
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_open_and_collapse_choices_survive_new_brief_evidence(browser_page, app):
    page=browser_page
    body='# NVDA\n\n## Takeaway\n\nKeep waiting for evidence.\n\n## Business\n\nA saved business explanation.\n\n## Risks\n\nA saved risk explanation.'
    job=dict(id='report-reading',kind='brief',ticker='NVDA',agent='codex',status='running',created=datetime.now(timezone.utc).isoformat(),
        roles=['answer','figures'],models=[dict(role='answer',agent='codex',model='test-author')],
        agent_calls={'answer':{'status':'completed'},'figures':{'status':'working'}},
        drafts={'answer':body},source_figures={'status':'working','message':'Checking source crops.','figures':[]},progress=[],activities=[],path='',text='')
    page.route('**/api/job?id=report-reading',lambda route:route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id=report-reading')
    page.get_by_role('tab',name=re.compile('Final brief')).click()
    panel=page.locator('#job-panel-answer')
    panel.get_by_text('Read response',exact=True).click()
    panel.get_by_role('button',name='Open all',exact=True).click()
    job['drafts']['answer']+='\n\n## Added evidence\n\nA newly attached source.'
    expect(panel.locator('.brief-section')).to_have_count(3)
    expect(panel.locator('.brief-section[open]')).to_have_count(3)
    panel.get_by_role('button',name='Collapse all',exact=True).click()
    job['drafts']['answer']+='\n\n## Another source\n\nAnother source passage.'
    expect(panel.locator('.brief-section')).to_have_count(4)
    expect(panel.locator('.brief-section[open]')).to_have_count(0)
    expect(panel.get_by_role('button',name='Collapse all',exact=True)).to_be_disabled()


def test_brief_role_tabs_show_identity_tasks_activity_and_keep_reading_state(browser_page, app):
    page = browser_page
    stamp = datetime.now(timezone.utc)
    calls = {
        role: {'agent': 'claude' if role in {'bull','risk'} else 'codex', 'requested_model': 'test-reasoner',
               'status': 'completed' if role=='bull' else 'working' if role=='bear' else 'connecting' if role=='risk' else 'waiting',
               'task': f'Exact {role} task: compare the saved sources.', 'web': True,
               'started_at': (stamp-timedelta(seconds=65)).isoformat(), 'last_event_at': stamp.isoformat()}
        for role in ['bull','bear','risk','answer']
    }
    job = {'id':'synthetic-progress','kind':'brief','ticker':'NVDA','agent':'codex','status':'running',
           'depth':'panel','roles':['bull','bear','risk','answer'],'created':(stamp-timedelta(seconds=70)).isoformat(),
           'last_event_at':stamp.isoformat(),'models':[{'role':'bull','agent':'claude','model':'reported-model'}],
           'agent_calls':calls,'agent_instructions':'Shared source-handling and writing instructions.',
           'provenance':{'evidence':'reviews/synthetic-evidence.md'},'progress':[], 'text':'', 'path':'',
           'drafts':{'bull':'[Fact] Reported demand is improving.','bear':'[Inference] Debt remains a risk.'},
           'activities':[{'key':'bear:search-1','id':'search-1','role':'bear','kind':'webSearch','status':'completed','at':stamp.isoformat(),
               'queries':['NVDA quarterly cash flow','NVDA debt maturity'],
               'results':[{'title':'Company results','url':'https://example.com/results','snippet':'Reported quarterly cash flow.'},
                          {'title':'Unsafe source','url':'javascript:alert(1)'}], 'output':'Provider returned the dated company release.'},
               {'key':'risk:start','role':'risk','kind':'stage','text':'Connecting to the agent','at':stamp.isoformat()}]}
    endpoint = '**/api/job?id=synthetic-progress'
    page.route(endpoint, lambda route: route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id=synthetic-progress')
    expect(page.get_by_role('tab',name='Overview',exact=True)).to_have_attribute('aria-selected','true')
    expect(page.locator('#jobSummary')).to_contain_text('1 of 4 responses finished')
    expect(page.get_by_role('progressbar',name='Completed agent responses')).to_have_attribute('value','1')
    expect(page.locator('#jobTiming')).to_contain_text('Elapsed 1m')
    expect(page.locator('.job-activity-list')).to_contain_text('NVDA quarterly cash flow')
    expect(page.locator('.job-activity-list').get_by_role('link',name='Unsafe source')).to_have_count(0)
    page.get_by_role('tab',name=re.compile('Bear · Thesis risks')).click()
    panel = page.locator('#job-panel-bear')
    expect(panel).to_contain_text('Risks to the thesis')
    expect(panel).to_contain_text('codex · test-reasoner (requested)')
    panel.get_by_text('Agent details',exact=True).click()
    panel.get_by_role('button',name='Inspect run details',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Exact bear task: compare the saved sources.')
    expect(page.locator('#modalBody')).to_contain_text('Shared source-handling and writing instructions.')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    panel.get_by_text('Live response · may change',exact=True).click()
    expect(panel.get_by_role('button',name='Explain Inference',exact=True)).to_be_visible()
    page.get_by_text('Read provider output',exact=True).click()
    expect(page.locator('.job-activity-list')).to_contain_text('Provider returned the dated company release.')
    job['drafts']['bear'] += '\n\nA new public update.'
    expect(panel).to_contain_text('A new public update.')
    expect(page.get_by_role('tab',name=re.compile('Bear · Thesis risks'))).to_have_attribute('aria-selected','true')
    expect(panel.locator('.reviewer-draft')).to_have_attribute('open','')
    expect(page.locator('.job-activity-list details')).to_have_attribute('open','')
    page.set_viewport_size({'width':390,'height':844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.get_by_role('tab',name=re.compile('Bear · Thesis risks')).focus()
    page.keyboard.press('ArrowRight')
    expect(page.locator('#job-panel-risk')).to_be_visible()
    expect(page.locator('.job-activity-list')).not_to_contain_text('NVDA quarterly cash flow')


def test_legacy_brief_does_not_invent_missing_search_queries(browser_page, app):
    page = browser_page
    job = {'id':'legacy-progress','kind':'brief','ticker':'NVDA','agent':'codex','status':'completed',
           'created':'2026-11-28T15:00:00+00:00','drafts':{'bear':'[Inference] Saved risk assessment.'},
           'models':[{'role':'bear','agent':'codex','model':'test-reasoner'}], 'progress':['bear: webSearch'],
           'text':'Saved brief.', 'path':''}
    page.route('**/api/job?id=legacy-progress',lambda route:route.fulfill(json=job))
    page.goto(app['url']+'/#view=job&id=legacy-progress')
    expect(page.locator('.job-activity-card')).to_contain_text('Its search terms and results were not saved')
    expect(page.locator('.job-activity-list')).not_to_contain_text('bear: webSearch')
    page.get_by_role('tab',name=re.compile('Bear · Thesis risks')).click()
    expect(page.locator('#job-panel-bear')).to_contain_text('codex · test-reasoner')
    expect(page.locator('#job-panel-bear')).to_contain_text('Risks to the thesis')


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
