import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_home_evidence_ticker_is_inline_and_single_holding_has_no_stepper(browser_page):
    page=browser_page
    page.locator('.home-tabs [data-mode="todo"]').click()
    row=page.locator('.is-compact .evidence-request .card-header').first
    expect(row).to_be_visible()
    badge=row.locator('.ticker-pill').bounding_box();title=row.locator('strong').bounding_box()
    assert badge['x']<title['x'] and abs(badge['y']-title['y'])<8,(badge,title)
    base=page.url.split('/#')[0]
    page.evaluate('localStorage.setItem("holdview-holding-sequence",JSON.stringify({label:"Session",tickers:["NVDA"]}))')
    page.goto('about:blank')
    page.goto(base+'/#view=ticker&ticker=NVDA&tab=brief')
    expect(page.get_by_role('heading',name='NVDA',exact=True)).to_be_visible()
    expect(page.get_by_label('Holding navigation',exact=True)).to_have_count(0)


def test_review_labels_citation_spacing_and_library_routes(browser_page, app):
    from holdview.store import markdown_record, now
    store=app['store'];page=browser_page
    store.write('reviews/facts-synthetic.md','# Saved facts')
    store.write('reviews/review-NVDA-polish.md',markdown_record({'kind':'review','ticker':'NVDA','created':now(),'evidence':'reviews/facts-synthetic.md','agents':[{'role':role,'agent':'codex','model':'synthetic-model'} for role in ['bull','bear','risk']]},'## Decision summary\n\nA saved quote.[^snapshot]\n\n## Independent agent passes\n\n### Bull\n\nA position.'))
    page.goto(app['url']+'/#view=research&tab=reviews');page.reload()
    rows=page.locator('#mainContent')
    expect(rows).to_contain_text('codex · synthetic-model')
    expect(rows).not_to_contain_text('Agent not recorded')
    page.get_by_role('combobox',name='Research area',exact=True).select_option('briefs')
    expect(page).to_have_url(re.compile('view=research&tab=briefs'))
    page.reload()
    expect(page.get_by_role('combobox',name='Research area',exact=True)).to_have_value('briefs')
    page.go_back()
    expect(page.get_by_role('heading',name='Saved reviews',exact=True)).to_be_visible()
    page.locator('[data-review-path="reviews/review-NVDA-polish.md"]').click()
    expect(page.locator('.review-view')).to_contain_text('A saved quote. Saved facts')
    page.get_by_role('navigation',name='Main views').get_by_role('button',name='Journal',exact=True).click()
    page.get_by_role('button',name='Scorecard',exact=True).click()
    expect(page).to_have_url(re.compile('view=journal&tab=scorecard'))
    page.reload()
    expect(page.locator('#scorecardPanel')).to_contain_text('No eligible decisions')
    expect(page.locator('.scorecard-methodology')).not_to_have_attribute('open','')
    page.get_by_text('Methodology ⓘ',exact=True).click()
    expect(page.locator('.scorecard-methodology')).to_have_attribute('open','')
    page.get_by_role('button',name='Entries',exact=True).click()
    page.go_back()
    expect(page.get_by_role('button',name='Scorecard',exact=True)).to_have_class('active')
    page.goto(app['url']+'/#view=research&tab=sources')
    row=page.locator('.research-pdf-row').first
    expect(row.get_by_role('checkbox')).to_be_visible()
    assert row.get_by_role('checkbox').evaluate('(el)=>el.closest(".file-card") !== null')


def test_home_actions_stay_visible_and_stepper_keeps_portfolio_filter(browser_page, app):
    page=browser_page
    page.set_viewport_size({'width':1440,'height':900})
    expect(page.get_by_role('region',name='Weekly session')).to_be_visible()
    refresh=page.get_by_role('button',name='Refresh all stocks',exact=True)
    expect(page.get_by_role('heading',name='Portfolio snapshot',exact=True)).to_be_in_viewport()
    snapshot=page.get_by_role('heading',name='Portfolio snapshot',exact=True)
    expect(refresh).to_be_in_viewport()
    assert refresh.bounding_box()['y']<snapshot.bounding_box()['y']
    expect(page.get_by_role('button',name='Refresh all',exact=True)).to_have_count(0)
    expect(page.locator('.wf-strip')).to_have_count(0)
    page.get_by_role('button',name='Portfolio',exact=True).click()
    expect(page.get_by_role('button',name='Refresh all stocks',exact=True)).to_have_count(1)
    expect(page.get_by_role('button',name='Refresh all',exact=True)).to_have_count(0)
    page.get_by_role('button',name='Single stocks',exact=True).click()
    rows=page.locator('.holdings-table .ticker-link')
    symbols=rows.all_text_contents()
    assert len(symbols)>1
    rows.first.click()
    expect(page.get_by_role('button',name='Previous holding',exact=True)).to_be_disabled()
    page.get_by_role('button',name='Brief',exact=True).click()
    page.get_by_role('button',name='Next holding',exact=True).click()
    expect(page.get_by_role('heading',name=symbols[1],exact=True)).to_be_visible()
    expect(page).to_have_url(re.compile('tab=brief'))
    page.reload()
    page.get_by_role('button',name='Previous holding',exact=True).click()
    expect(page.get_by_role('heading',name=symbols[0],exact=True)).to_be_visible()
    before=page.locator('#appShell').get_attribute('class')
    page.locator('body').press('f')
    expect(page.locator('#appShell')).to_have_class(re.compile('sidebar-closed'))
    expect(page.locator('#appShell')).to_have_class(re.compile('dock-closed'))
    page.locator('body').press('f')
    assert page.locator('#appShell').get_attribute('class')==before
    page.goto(app['url']+'/#view=file&path=AGENTS.md')
    page.locator('body').press('e')
    expect(page.locator('#modal .ProseMirror')).to_be_visible()
    page.locator('#modal .ProseMirror').press('f')
    assert page.locator('#appShell').get_attribute('class')==before
    page.locator('#modal .ProseMirror').press('ControlOrMeta+s')
    expect(page.locator('#modal')).not_to_be_visible()
    page.locator('body').press('f')
    expect(page.get_by_role('button',name='Exit focus',exact=True)).to_be_visible()
    page.get_by_role('button',name='Holdview Home',exact=True).click()
    page.locator('body').press('f')
    assert page.locator('#appShell').get_attribute('class')==before


def test_caught_up_is_session_scoped_and_does_not_hide_pending_evidence(browser_page, app):
    page=browser_page
    payload=app['api']('/api/state')
    for row in payload['portfolio']['queue']:
        row.update(status='decided',needs_attention=True)
    payload['portfolio']['session']['selected']=[r['ticker'] for r in payload['portfolio']['queue']][:1]
    page.route('**/api/state',lambda route:route.fulfill(json=payload))
    page.reload()
    expect(page.get_by_role('heading',name='Caught up for this session',exact=True)).to_be_visible()
    page.locator('.home-tabs [data-mode="todo"]').click()
    expect(page.get_by_role('region',name='Evidence requests',exact=True)).to_be_visible()
    page.locator('.home-tabs [data-mode="today"]').click()
    # A trigger outside the finished selection must remain visible and reopen the queue.
    other=next(r for r in payload['portfolio']['queue'] if r['ticker'] not in payload['portfolio']['session']['selected'])
    other.update(status='needs_review',triggers=['New filing'])
    page.reload()
    expect(page.get_by_role('heading',name='Caught up for this session',exact=True)).to_have_count(0)
    expect(page.locator('.session-queue')).to_contain_text('New filing')


def test_agent_brief_update_has_diff_undo_and_accept_after_reload(browser_page, app):
    page=browser_page;store=app['store'];original=store.path('briefs/NVDA.md').read_bytes()
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief')
    page.get_by_role('button',name='Update with agent',exact=True).click()
    page.get_by_role('button',name='Start brief',exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    page.get_by_role('button',name='Open brief',exact=True).click()
    card=page.get_by_role('complementary',name='Brief update',exact=True)
    expect(card).to_contain_text('Updated by codex')
    card.get_by_text('View changes',exact=True).click()
    diff=card.get_by_role('region',name='Inline brief changes',exact=True)
    expect(diff.locator('del').first).to_be_visible()
    expect(diff.locator('ins').first).to_be_visible()
    page.reload()
    card.get_by_role('button',name='Undo update',exact=True).click()
    expect(card).to_have_count(0)
    assert store.path('briefs/NVDA.md').read_bytes()==original
    page.get_by_role('button',name='Update with agent',exact=True).click()
    page.get_by_role('button',name='Start brief',exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    page.get_by_role('button',name='Open brief',exact=True).click()
    updated=store.path('briefs/NVDA.md').read_bytes()
    card.get_by_role('button',name='Looks good',exact=True).click()
    expect(card).to_have_count(0)
    assert store.path('briefs/NVDA.md').read_bytes()==updated


def test_brief_diff_steps_through_inline_changes_and_keeps_undo_available(browser_page, app):
    from holdview.brief_changes import save_brief
    from holdview.store import digest

    page = browser_page
    store = app['store']
    context = '\n\n'.join(
        f'Item {i}. ' + 'The research team reviewed sales, capacity, financing costs and working capital during the quarter. ' * 4
        for i in range(1, 13)
    )
    original = f'# NVDA\n\nDemand stayed flat.\n\n{context}\n\nMargins rose to 32%.\n\nRecheck cash flow in August.\n'
    updated = original.replace('flat', 'steady').replace('32%', '35%').replace('August', 'September')
    store.write('briefs/NVDA.md', original)
    save_brief(store, 'NVDA', 'diff-navigation', digest(original), updated, 'codex', [])
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    page.reload()

    card = page.get_by_role('complementary', name='Brief update', exact=True)
    card.get_by_text('View changes', exact=True).click()
    diff = card.get_by_role('region', name='Inline brief changes', exact=True)
    previous = card.get_by_role('button', name='Previous change', exact=True)
    next_change = card.get_by_role('button', name='Next change', exact=True)
    current = diff.locator('[aria-current="true"]')
    expect(previous).to_be_disabled()
    expect(card.get_by_text('3 changes', exact=True)).to_be_visible()
    expect(diff.locator('del')).to_have_text(['flat', '32%', 'August'])
    expect(diff.locator('ins')).to_have_text(['steady', '35%', 'September'])
    next_change.press('Enter')
    expect(card.get_by_text('1 of 3', exact=True)).to_be_visible()
    expect(current).to_contain_text('Demand stayed')
    next_change.click()
    expect(card.get_by_text('2 of 3', exact=True)).to_be_visible()
    expect(current).to_contain_text('Margins rose')
    next_change.click()
    expect(card.get_by_text('3 of 3', exact=True)).to_be_visible()
    expect(current).to_contain_text('September')
    assert diff.evaluate('(el) => el.scrollTop') > 0
    expect(next_change).to_be_disabled()
    previous.click()
    expect(current).to_contain_text('Margins rose')
    previous.click()
    expect(current).to_contain_text('steady')
    expect(previous).to_be_disabled()
    expect(card.get_by_role('button', name='Undo update', exact=True)).to_be_enabled()
    assert diff.evaluate('(el) => el.scrollWidth <= el.clientWidth')


def test_ticker_menu_starts_fresh_brief_with_sources_history_and_undo(browser_page, app):
    from holdview.store import digest, read_record

    page = browser_page
    store = app['store']
    original = store.path('briefs/NVDA.md').read_bytes()
    source = store.rows('research/index.csv')[0]
    source_bytes = store.path(source['path']).read_bytes()
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')

    def open_fresh():
        page.get_by_label('More ticker actions', exact=True).click()
        page.get_by_role('button', name='Delete brief & start fresh…', exact=True).click()
        expect(page.get_by_role('heading', name='Start fresh NVDA brief', exact=True)).to_be_visible()

    open_fresh()
    modal = page.locator('#modal')
    expect(modal).to_contain_text('The agent will not receive the previous brief.')
    expect(modal).to_contain_text('only after it succeeds')
    expect(modal.get_by_role('textbox', name='Ticker', exact=True)).to_have_attribute('readonly', '')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    assert store.path('briefs/NVDA.md').read_bytes() == original
    assert not app['api']('/api/state')['brief_changes']

    open_fresh()
    page.locator('#wfPdfSection .wf-other-sources > summary').click()
    page.locator(f'#wfPdfSection input[value="{source["path"]}"]').check()
    with page.expect_request(lambda r: r.method == 'POST' and r.url.endswith('/api/jobs')) as submitted:
        page.get_by_role('button', name='Start fresh brief', exact=True).click()
    payload = submitted.value.post_data_json
    assert payload['fresh_brief'] is True
    assert payload['expected_brief_hash'] == digest(original)
    assert {'path': source['path']} in payload['attachments']
    expect(page.locator('.research-run-state')).to_have_attribute('title', 'Research ready', timeout=15000)
    metadata, _ = read_record(store.path('briefs/NVDA.md'))
    assert metadata['fresh_brief'] is True
    page.get_by_role('button', name='Open brief', exact=True).click()
    card = page.get_by_role('complementary', name='Brief update', exact=True)
    card.get_by_role('button', name='Undo update', exact=True).click()
    expect(card).to_have_count(0)
    assert store.path('briefs/NVDA.md').read_bytes() == original
    assert store.path(source['path']).read_bytes() == source_bytes


def test_delete_brief_only_can_cancel_delete_and_undo_without_an_agent_run(browser_page, app):
    page = browser_page
    store = app['store']
    original = store.path('briefs/NVDA.md').read_bytes()
    sources = {r['path']: store.path(r['path']).read_bytes() for r in store.rows('research/index.csv')}
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    agent_requests = []
    page.on('request', lambda r: agent_requests.append(r.url) if r.method == 'POST' and r.url.endswith('/api/jobs') else None)

    def open_delete():
        page.get_by_label('More ticker actions', exact=True).click()
        page.get_by_role('button', name='Delete brief…', exact=True).click()
        expect(page.get_by_role('heading', name='Delete NVDA brief?', exact=True)).to_be_visible()

    open_delete()
    assert page.locator('#modal').bounding_box()['width'] <= 480
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(page.get_by_role('button', name='Delete brief', exact=True)).to_be_in_viewport()
    assert page.locator('#modal').evaluate('(el) => el.scrollWidth <= el.clientWidth')
    page.get_by_role('button', name='Cancel', exact=True).click()
    page.set_viewport_size({'width': 1440, 'height': 1000})
    assert store.path('briefs/NVDA.md').read_bytes() == original
    open_delete()
    page.locator('#deleteBriefForm').get_by_role('button', name='Delete brief', exact=True).click()
    expect(page.get_by_role('button', name='Choose sources & create brief', exact=True)).to_be_visible()
    assert not store.path('briefs/NVDA.md').exists()
    page.get_by_label('More ticker actions', exact=True).click()
    # Creating a brief lives on the Brief tab itself; the header has no second brief button.
    expect(page.get_by_role('button', name='Create brief', exact=True)).to_have_count(0)
    expect(page.get_by_role('button', name='Delete brief…', exact=True)).to_have_count(0)
    expect(page.get_by_role('button', name='Delete brief & start fresh…', exact=True)).to_have_count(0)
    page.get_by_label('More ticker actions', exact=True).click()
    page.locator('#toast').get_by_role('button', name='Undo', exact=True).click()
    expect(page.get_by_role('button', name='Update with agent', exact=True)).to_be_visible()
    assert store.path('briefs/NVDA.md').read_bytes() == original
    assert all(store.path(path).read_bytes() == content for path, content in sources.items())
    assert not agent_requests
    assert not app['api']('/api/state')['jobs']


def test_role_sidebar_older_files_folders_and_explainable_freshness(browser_page,app):
    from datetime import timedelta
    from holdview.store import markdown_record,now
    store=app['store'];page=browser_page
    old=(store.today()-timedelta(days=120)).isoformat()
    store.write('reviews/review-NVDA-older.md',markdown_record({'kind':'review','ticker':'NVDA','created':old},'Original older review.'))
    store.write('reviews/review-NVDA-latest.md',markdown_record({'kind':'review','ticker':'NVDA','created':now()},'Latest saved review.'))
    store.write('briefs/TEST.md',markdown_record({'kind':'brief','ticker':'TEST','created':old},'# TEST\n\nResearch before buying.'))
    page.reload()
    tree=page.locator('#fileTree')
    expect(tree.get_by_role('region',name='Holdings',exact=True)).to_be_visible()
    expect(tree.get_by_role('region',name='Research & Notes',exact=True)).to_be_visible()
    expect(tree.get_by_role('region',name='Policy & Setup',exact=True)).to_be_visible()
    expect(tree.get_by_role('button',name='Open TEST workspace',exact=True)).to_be_visible()
    expect(tree.locator('summary button, summary a, summary input')).to_have_count(0)
    expect(page.get_by_role('button',name='Investment policy',exact=True)).to_have_count(1)
    expect(tree.locator('[data-file="reviews/review-NVDA-older.md"]')).not_to_be_visible()
    page.get_by_role('button',name=re.compile('Show older')).click()
    expect(tree.locator('[data-file="reviews/review-NVDA-older.md"]')).to_be_visible()
    expect(tree.locator('.role-file-row [data-file="reviews/review-NVDA-latest.md"] .tree-tag')).to_have_count(0)
    for row in tree.locator('.role-file-row').all():
        assert row.evaluate('(el)=>el.getBoundingClientRect().right <= document.querySelector("#fileTree").getBoundingClientRect().right + 1')
    title=tree.locator('[data-file="reviews/review-NVDA-older.md"]').get_attribute('title')
    assert title is None
    expect(tree.locator('[data-file-info="reviews/review-NVDA-older.md"]')).to_be_visible()
    page.get_by_role('button',name='Open TEST workspace',exact=True).click()
    page.get_by_role('button',name='Files',exact=True).click()
    badge=page.locator('#tickerContent').get_by_role('button',name='Explain Review due',exact=True)
    assert badge.get_attribute('title') is None
    badge.click()
    expect(page.get_by_role('dialog')).to_contain_text(old)
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.locator('#tickerContent [data-file="briefs/TEST.md"]').click()
    expect(page.get_by_role('complementary',name='Document freshness')).to_contain_text(old)
    page.get_by_role('button',name='Folders',exact=True).click()
    page.reload()
    expect(page.get_by_role('button',name='Folders',exact=True)).to_have_attribute('aria-pressed','true')
    expect(tree.locator('summary').filter(has_text='snapshots')).to_be_visible()
    page.get_by_role('button',name='By role',exact=True).click()


def test_pdf_details_assign_a_company_without_changing_original(browser_page,app):
    page=browser_page;store=app['store'];report=store.rows('research/index.csv')[0]
    original=store.path(report['path']).read_bytes()
    page.goto(app['url']+'/#view=research&tab=sources');page.reload()
    row=page.locator('.research-pdf-row').filter(has_text=report['name'])
    row.get_by_role('button',name='Details',exact=True).click()
    form=page.locator('#reportDetails')
    form.locator('[name=tickers]').fill('ORCL')
    form.locator('[name=report_date]').fill('2026-11-21')
    form.get_by_text('Publisher and report series',exact=False).click()
    form.locator('[name=provider]').fill('CFRA')
    form.locator('[name=report_type]').fill('Stock Report')
    form.locator('[name=confirmed]').check()
    form.get_by_role('button',name='Save report details',exact=True).click()
    expect(form).not_to_be_visible()
    tree=page.locator('#fileTree')
    tree.get_by_role('button',name='Open ORCL workspace',exact=True).click()
    page.get_by_role('button',name='Files',exact=True).click()
    # The Files tab names a report by its recorded publisher and series.
    expect(page.locator('#tickerContent')).to_contain_text('CFRA Stock Report')
    page.reload()
    expect(page).to_have_url(re.compile('ticker=ORCL&tab=files'))
    assert store.path(report['path']).read_bytes()==original


def test_policy_settings_entry_keeps_the_watch_folder_controls_accessible(browser_page):
    page=browser_page
    page.get_by_role('button',name='Settings',exact=True).click()
    expect(page.get_by_label('Watched folder',exact=True)).to_be_visible()
    expect(page.get_by_role('button',name='Edit workspace settings',exact=True)).to_be_visible()


def test_brief_library_shows_ticker_and_chart_decision_keeps_chart_tab(browser_page, app):
    page = browser_page
    page.goto(app['url'] + '/#view=research&tab=briefs')
    page.reload()
    expect(page.locator('#mainContent')).to_contain_text('NVDA')
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=chart')
    page.reload()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.get_by_role('button', name='Log decision', exact=True).click()
    page.get_by_role('radio', name='Hold', exact=True).check()
    page.get_by_label('Why this decision?', exact=True).fill('Chart trend confirmed')
    page.get_by_role('button', name='Save decision', exact=True).click()
    expect(page).to_have_url(re.compile('ticker=NVDA&tab=chart'))


@pytest.mark.e2e_browser
def test_agents_panel_stays_open_or_closed_across_reload(browser_page):
    page=browser_page
    shell=page.locator('#appShell')
    expect(shell).to_have_class(re.compile(r'\bdock-closed\b'))
    page.locator('#agentsLauncher').click()
    expect(shell).not_to_have_class(re.compile(r'\bdock-closed\b'))
    page.reload()
    expect(shell).not_to_have_class(re.compile(r'\bdock-closed\b'))
    expect(page.locator('#agentsLauncher')).to_have_attribute('aria-expanded','true')
    page.locator('#agentsLauncher').click()
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    expect(shell).to_have_class(re.compile(r'\bdock-closed\b'))


def test_holdview_can_be_installed_as_an_app_with_back_and_reload_buttons(browser_page, app):
    page = browser_page
    href = page.locator('link[rel=manifest]').get_attribute('href')
    response = page.request.get(app['url'] + href)
    assert response.ok and response.headers['content-type'].startswith('application/manifest+json')
    manifest = response.json()
    # minimal-ui is what gives the installed window its own back and reload buttons.
    assert manifest['display'] == 'minimal-ui' and manifest['start_url'] == '/' and manifest['scope'] == '/'
    # Chrome's tabbed app window first, falling back to minimal-ui where tabs aren't supported.
    assert manifest['display_override'][:2] == ['tabbed', 'minimal-ui'] and manifest['tab_strip']['new_tab_button']['url'] == '/'
    # Cmd/Ctrl-click on a main view opens it in a new tab and leaves this one where it was.
    with page.context.expect_page() as opened:
        page.locator('.tab-nav [data-view=portfolio]').click(modifiers=['ControlOrMeta'])
    assert opened.value.url.endswith('#view=portfolio')
    opened.value.close()
    assert 'view=portfolio' not in page.url
    # Each window or app tab is named after its page.
    page.locator('.tab-nav [data-view=portfolio]').click()
    expect(page).to_have_title('Portfolio — Holdview')
    page.goto(app['url'] + '/#view=ticker&ticker=AAPL&tab=market'); page.reload()
    expect(page).to_have_title('AAPL · Market — Holdview')
    page.goto(app['url'] + '/#view=home'); page.reload()
    expect(page).to_have_title('Today — Holdview')
    # A right-click lays a real link over the item, so Chrome's own menu offers "Open link in new tab / app window".
    page.locator('.tab-nav [data-view=news]').click(button='right')
    overlay = page.locator('a.page-link-overlay')
    expect(overlay).to_have_attribute('href', re.compile(r'#view=news$'))
    # A plain click on it still just switches view, in this tab.
    overlay.click()
    expect(overlay).to_have_count(0)
    expect(page).to_have_url(re.compile('view=news'))
    sizes = {icon['sizes'] for icon in manifest['icons']}
    assert {'192x192', '512x512'} <= sizes
    assert any(icon.get('purpose') == 'maskable' for icon in manifest['icons'])
    for icon in manifest['icons']:
        assert page.request.get(app['url'] + icon['src']).ok, icon['src']
    # The title bar follows the light/dark theme.
    meta = page.locator('meta[name=theme-color]')
    dark = meta.get_attribute('content')
    page.evaluate("document.documentElement.dataset.theme = 'graphite-light'")
    expect(meta).not_to_have_attribute('content', dark)
