from datetime import date,timedelta
import re

import pytest


def test_void_decision_is_append_only_and_hidden_by_default(browser_page, app):
    page = browser_page
    app['api']('/api/journal', {'ticker': 'NVDA', 'action': 'hold', 'reason': 'Disposable QA decision',
                              'recheck': '2027-12-01'})
    before = app['store'].path('journal/decisions.csv').read_bytes()
    page.reload()
    page.get_by_role('button', name='Journal', exact=True).first.click()
    page.get_by_role('button', name='Void', exact=True).click()
    page.get_by_label('Why are you voiding it?').fill('Development entry')
    page.get_by_role('button', name='Void decision', exact=True).click()
    expect(page.locator('#mainContent')).not_to_contain_text('Disposable QA decision')
    page.get_by_role('button', name='Show voided (1)', exact=True).click()
    expect(page.locator('#mainContent')).to_contain_text('Voided: Development entry')
    expect(page.locator('#mainContent')).to_contain_text('1 of 1 decisions (including voided)')
    expect(page.locator('[name=journalTicker] option[value=NVDA]')).to_have_count(1)
    page.locator('[name=journalTicker]').select_option('NVDA')
    expect(page.locator('#mainContent')).to_contain_text('Voided: Development entry')
    assert app['store'].path('journal/decisions.csv').read_bytes() == before
    assert app['api']('/api/state')['journal'] == []
from playwright.sync_api import expect

pytestmark=pytest.mark.e2e_browser


def test_review_formats_old_markdown_and_reports_observed_reviewer_web_use(browser_page, app):
    from holdview.store import markdown_record, now
    page = browser_page
    body = '## Decision summary\n\n[Fact] The **saved price**equals the imported reference [^snapshot].\n\n### Disagreements\n\n- Factual discrepancy: [Fact] The dates differ.\n\n## Independent agent passes\n\n### Bull\n\n[Inference] Demand supports the business.\n\nFurther supporting detail.\n\n### Bear\n\n[Inference] Funding remains uncertain.\n\n### Risk\n\n[Inference] Review account placement.'
    app['store'].write('reviews/facts.md', '# Saved facts')
    app['store'].write('reviews/review-NVDA-format.md', markdown_record({'kind':'review','ticker':'NVDA','created':now(),'evidence':'reviews/facts.md','web_research':{'allowed':True,'used':True,'observed_roles':['bull']}}, body))
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review'); page.reload()
    view = page.locator('.review-view')
    expect(view).not_to_contain_text('**')
    expect(view).not_to_contain_text('[^snapshot]')
    expect(view.get_by_role('link', name='Saved facts', exact=True)).to_be_visible()
    bull = page.locator('.review-perspective').filter(has=page.get_by_role('heading', name='Bull', exact=True))
    bull.get_by_text('Agent details', exact=True).click()
    expect(bull).to_contain_text('Used by this reviewer')
    bull.get_by_text('Read full bull analysis', exact=True).click()
    expect(bull.get_by_text('Demand supports the business.', exact=False)).to_have_count(1)


def test_workflow_defaults_are_compact_and_scorecard_is_a_journal_tab(browser_page):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='NVDA', exact=True).click()
    page.get_by_role('button', name='Past reviews', exact=True).click()
    page.get_by_role('button', name='Run review', exact=True).click()
    expect(page.locator('#workflowForm [name=question]')).not_to_be_visible()
    expect(page.locator('#workflowForm [name=web]')).to_be_visible()
    page.get_by_text('Customize', exact=True).click()
    expect(page.locator('#workflowForm [name=question]')).to_be_visible()
    page.get_by_role('button', name='Close dialog', exact=True).click()
    page.get_by_role('button', name='Journal', exact=True).first.click()
    page.get_by_role('button', name='Scorecard', exact=True).click()
    expect(page.locator('#scorecardPanel')).to_contain_text('No eligible decisions')
    expect(page.locator('#modal')).not_to_be_visible()
    page.get_by_role('button', name='Entries', exact=True).click()
    expect(page.get_by_role('button', name='+ Log decision', exact=True)).to_be_visible()


def test_weekly_batch_reviews_show_individual_results_and_refresh_status(browser_page, app):
    page = browser_page
    page.route('**/api/refresh/start', lambda route: route.fulfill(json={'id':'weekly-refresh-test','status':'complete','finished_at':'2026-11-30T17:05:00+00:00','summary':{'prices_updated':1,'filings_updated':0,'sec_contact_needed':True},'tickers':{'NVDA':{'prices':'updated','filings':'skipped: set SEC contact'}}}))
    page.get_by_role('button', name='Refresh all stocks', exact=True).click()
    expect(page.locator('#dataRefreshStrip')).to_contain_text('SEC filings skipped (optional)')
    expect(page.locator('#modal')).to_be_visible()
    expect(page.locator('#modalBody')).to_contain_text('Optional filing checks were skipped')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    page.get_by_role('button', name='Review all', exact=True).click()
    panel = page.get_by_role('region', name='Weekly session', exact=True)
    expect(panel).to_contain_text('Weekly reviews · Complete', timeout=20000)
    expect(panel.get_by_role('button', name='Read review', exact=True).first).to_be_visible()
    panel.get_by_role('button', name='Read review', exact=True).first.click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready')


def test_review_decision_loop_prefills_criteria_and_stays_in_session(browser_page, app):
    from holdview.store import markdown_record, now
    page = browser_page
    app['store'].write('reviews/review-NVDA-loop.md', markdown_record({'kind':'review','ticker':'NVDA','created':now()}, '## Decision summary\n\n[Inference] Keep watching delivery.\n\n### Disagreements\n\nThe filing and analyst report describe different funding dates.\n\n### What would change this view\n\nPersistent delivery delays would weaken the thesis.'))
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=review'); page.reload()
    expect(page.locator('.review-disagreement')).to_have_attribute('open','')
    page.get_by_role('button', name='Debate in Group', exact=True).click()
    expect(page.locator('#groupInput')).to_contain_text('')
    expect(page.locator('#groupInput')).to_have_value(re.compile('funding dates'))
    assert app['api']('/api/conversations?kind=group')['conversations'] == []
    page.get_by_role('button', name='Close agents', exact=True).click()
    page.get_by_role('button', name='Log decision from this review', exact=True).click()
    expect(page.locator('[name=invalidation]')).to_have_value(re.compile('delivery delays'))
    page.get_by_role('radio', name='Hold', exact=True).check()
    page.get_by_label('Why this decision?', exact=True).fill('Synthetic owner decision')
    page.get_by_role('button', name='Save decision', exact=True).click()
    expect(page).to_have_url(re.compile('view=ticker&ticker=NVDA'))
    expect(page.get_by_role('button', name='Next in session →', exact=True)).to_be_visible()
    page.get_by_role('button', name='Next in session →', exact=True).click()
    assert 'ticker=NVDA' not in page.url


def test_saved_stock_story_is_readable_and_selected_before_the_review(browser_page, app):
    from test_web_sources import save_source
    page = browser_page
    current = save_source(app['store'])
    save_source(app['store'], stamp='2026-10-15')
    save_source(app['store'], ticker='MSFT')
    page.reload()
    page.get_by_role('button', name='Research', exact=True).click()
    expect(page.get_by_role('heading', name='Saved web research')).to_be_visible()
    with page.expect_popup() as popup:
        page.get_by_role('link', name='Read source summary', exact=True).first.click()
    expect(popup.value.get_by_role('heading', name='Readable source')).to_be_visible()
    popup.value.close()
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='NVDA', exact=True).click()
    page.get_by_role('button', name='Past reviews', exact=True).click()
    page.get_by_role('button', name='Run review', exact=True).click()
    selected = page.locator('.source-preparation input[type=checkbox]')
    expect(selected).to_have_count(1)
    expect(selected).to_be_checked()
    expect(selected).to_have_value(current['context'])
    page.locator('#workflowForm [name=ticker]').fill('AAPL')
    page.locator('#workflowForm [name=ticker]').press('Tab')
    expect(selected).to_have_count(0)
    page.locator('#workflowForm [name=ticker]').fill('NVDA')
    page.locator('#workflowForm [name=ticker]').press('Tab')
    expect(selected).to_be_checked()
    page.get_by_role('button', name='Start review', exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready', timeout=15000)
    page.get_by_role('button', name='Open review', exact=True).click()
    page.locator('.review-basis summary').click()
    expect(page.locator('.review-basis')).to_contain_text('Captured 2026-11-28')
    page.locator('.review-basis').get_by_role('link', name='NVDA · Merrill Stock Story').click()
    expect(page.locator('#mainContent')).to_contain_text('Synthetic dated facts')
    saved = next(r for r in app['store'].records('reviews') if r['kind'] == 'review')
    assert saved['attachments'][0]['archive_hash'] == current['hash']


def test_review_diagrams_distinguish_additional_research_and_keep_frozen_figures(browser_page, app):
    import json
    from test_web_sources import save_source
    from test_research_figures import add_figures
    from holdview.store import markdown_record
    page = browser_page
    source = save_source(app['store'])
    figures = add_figures(app['store'], source)
    app['store'].write('reviews/review-NVDA-earlier.md', markdown_record({'kind':'review','ticker':'NVDA','created':'2026-11-27T12:00:00Z'}, '## Decision summary\n\nSynthetic earlier review.'))
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    visual = page.get_by_role('region', name='Research diagrams', exact=True)
    source_row=page.locator('#fileTree [data-file="'+source['context']+'"]')
    expect(source_row.locator('.tree-file-name')).to_have_text('Merrill Stock Story · Extracted text · Nov 28, 4:00 AM')
    expect(source_row.locator('xpath=ancestor::div[contains(@class,"tree-company-group")]').get_by_role('button',name='Open NVDA workspace',exact=True)).to_be_visible()
    expect(visual.get_by_role('button', name='Post-review source')).to_be_visible()
    visual.get_by_role('button', name='Post-review source').click()
    expect(page.locator('#modal')).to_contain_text('not used by this review’s agents')
    page.locator('#modal').evaluate('(dialog) => dialog.close()')
    expect(visual).to_contain_text('Synthetic uncertainty definition.')
    expect(visual.get_by_role('heading', name='Risk in the sources')).to_be_visible()
    expect(visual.get_by_role('heading', name='Where revenue comes from')).not_to_be_visible()
    page.get_by_text('Stock Story charts', exact=True).click()
    expect(visual.get_by_role('heading', name='Where revenue comes from')).to_be_visible()
    assert visual.locator('.review-figure').first.bounding_box()['y'] < visual.locator('.review-stock-story').bounding_box()['y']
    page.get_by_role('button', name='Run new review', exact=True).click()
    page.get_by_role('button', name='Start review', exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready', timeout=15000)
    page.get_by_role('button', name='Open review', exact=True).click()
    expect(visual).to_contain_text('Saved with review')
    expect(visual).not_to_contain_text('Additional saved research')
    figures['beta']['value'] = '1.75'
    path = app['store'].path(source['context'].replace('-context.md', '-metadata.json'))
    path.write_text(json.dumps({**source, 'figures': figures}))
    page.reload()
    expect(visual).to_contain_text('1.20 beta')
    expect(visual).not_to_contain_text('1.75 beta')
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button', name='Close agents', exact=True).click()
    expect(visual.get_by_role('heading', name='Where revenue comes from')).not_to_be_visible()
    page.get_by_text('Stock Story charts', exact=True).click()
    expect(visual.get_by_role('heading', name='Where revenue comes from')).to_be_visible()
    assert page.locator('body').evaluate('el => el.scrollWidth <= innerWidth')


@pytest.mark.parametrize('app',[False],indirect=True)
def test_native_merrill_pack_preview_and_confirm_without_mapping(browser_page,app):
    from pathlib import Path
    page=browser_page
    source=Path(__file__).parents[1]/'fixtures'/'merrill'
    page.get_by_role('button',name='Import positions or PDFs',exact=True).click()
    page.locator('#csvFile').set_input_files([source/name for name in ('holdings.csv','lots.csv','activity.csv','activity-overlap.csv','realized.csv')])
    expect(page.locator('#importPreview')).to_contain_text('6 positions · 7 lots · 16 activity rows · 3 realized lots')
    expect(page.locator('#importPreview')).to_contain_text('both occurrences are retained')
    expect(page.locator('[name^=map_]')).to_have_count(0)
    page.get_by_role('button',name='Confirm & import',exact=True).click()
    expect(page.get_by_role('heading',name='Portfolio snapshot',exact=True)).to_be_visible()
    assert len(app['api']('/api/state')['realized'])==3
    assert len(app['store'].rows('transactions.csv'))==16
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='TEST-A',exact=True).click()
    page.get_by_role('button',name='Lots & tax',exact=True).click()
    expect(page.locator('#tickerContent')).to_contain_text('CMA-Edge')
    expect(page.locator('#tickerContent')).to_contain_text('$8.00')
    expect(page.locator('#tickerContent')).to_contain_text('$4.34')
    before=len(app['store'].rows('snapshots/index.csv'))
    page.get_by_role('button',name='Home',exact=False).first.click()
    page.locator('.snapshot-card [data-action=import]').click()
    page.locator('#csvFile').set_input_files([source/name for name in ('holdings.csv','lots.csv','activity.csv','activity-overlap.csv','realized.csv')])
    expect(page.get_by_role('heading',name='Already imported',exact=True)).to_be_visible()
    expect(page.locator('#importPreview')).to_contain_text('Nothing will be added or counted twice')
    expect(page.get_by_role('button',name='Confirm & import',exact=True)).to_have_count(0)
    assert len(app['store'].rows('snapshots/index.csv'))==before



@pytest.mark.parametrize('app',[False],indirect=True)
def test_empty_workspace_and_explicit_csv_import(browser_page,app,tmp_path):
    page=browser_page
    expect(page.get_by_role('heading',name='Your investment workspace')).to_be_visible()
    page.get_by_role('button',name='Import positions or PDFs').click()
    file=tmp_path/'positions.csv'
    file.write_text('broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nSchwab,Test account,taxable,2026-11-27,NFLX,stock,10,100,800\n')
    page.locator('#csvFile').set_input_files(file)
    expect(page.get_by_role('heading',name='Explicit column mapping')).to_be_visible()
    page.get_by_role('button',name='Validate & import').click()
    expect(page.get_by_role('heading',name='Portfolio snapshot')).to_be_visible()
    expect(page.locator('#mainContent')).to_contain_text('$1,000')
    assert app['api']('/api/state')['portfolio']['holdings'][0]['ticker']=='NFLX'


def test_portfolio_lots_pretrade_and_confirmed_decision_survive_reload(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='NVDA',exact=True).click()
    page.get_by_role('button',name='Lots & tax',exact=True).click()
    expect(page.locator('#tickerContent')).to_contain_text('Personal taxable')
    expect(page.locator('#tickerContent')).to_contain_text('reconciled',ignore_case=True)
    expect(page.locator('#tickerContent span[title=N1]')).to_have_text('Lot 1')
    if page.locator('.ticker-more').count() and page.locator('.ticker-more').get_attribute('open') is None: page.locator('.ticker-more > summary').click()
    page.get_by_role('button',name='Pre-trade check',exact=True).click()
    page.locator('[name=account_key]').select_option(label='Merrill · Rollover IRA (IRA)')
    page.locator('[name=shares]').fill('60')
    page.get_by_role('button',name='Calculate before / after').click()
    expect(page.locator('#pretradeResult')).to_contain_text('19.4%')
    page.get_by_role('button',name='Close dialog').click()
    page.get_by_role('button',name='Log decision',exact=True).click()
    expect(page.locator('#journalForm input[name=action]:checked')).to_have_count(0)
    page.get_by_role('radio',name='Hold',exact=True).check()
    page.locator('[name=reason]').fill('Reviewed policy and long-term thesis')
    page.locator('[name=invalidation]').fill('Persistent margin deterioration')
    page.get_by_role('button',name='Save decision').click()
    expect(page.locator('#mainContent')).to_contain_text('Reviewed policy and long-term thesis')
    page.reload()
    page.get_by_role('button',name='Journal',exact=True).first.click()
    expect(page.locator('#mainContent')).to_contain_text('Persistent margin deterioration')
    assert app['api']('/api/state')['journal'][0]['action']=='hold'


def test_original_pdf_search_page_quote_and_context_identity(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Research',exact=True).click()
    page.locator('.file-card').filter(has_text='demo-research.pdf').click()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    expect(page.locator('#pdfTextLayer')).to_contain_text('Demo research report')
    page.get_by_role('textbox',name='Find in whole PDF').fill('margin decline')
    expect(page.locator('#pdfSearchResults')).to_contain_text('1 matching pages')
    page.locator('#pdfSearchResults button').click()
    expect(page.locator('#pdfTextLayer')).to_contain_text('Risks and invalidation')
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    expect(page.locator('#pdfTextLayer')).to_contain_text('A sustained margin decline')
    page.locator('#pdfTextLayer').evaluate('''el=>{const span=[...el.querySelectorAll('span')].find(s=>s.textContent.includes('A sustained margin decline'));const r=document.createRange();r.selectNodeContents(span);const sel=window.getSelection();sel.removeAllRanges();sel.addRange(r);el.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}));}''')
    expect(page.locator('#pdfSelection')).to_contain_text('Selected from p.2')
    page.get_by_role('button',name='Ask agent about passage').click()
    expect(page.locator('#agentContexts')).to_contain_text('p.2 · quote')
    expect(page.locator('#chatInput')).to_have_value(re.compile('page 2'))
    page.get_by_role('button',name='Preview prompt context',exact=True).click()
    preview = page.get_by_role('dialog',name='Context for your next message',exact=True)
    expect(preview).to_contain_text('demo-research.pdf')
    expect(preview).to_contain_text('p. 2 · passage')
    page.get_by_role('button',name='Close agents').click()
    page.get_by_role('button',name='‹ Prev',exact=True).click()
    expect(page.locator('#pdfSelection')).to_be_hidden()
    # Attached quote keeps its original provenance after the viewer navigates.
    expect(page.locator('#agentContexts')).to_contain_text('p.2 · quote')
    page.get_by_role('button',name='Toggle agents').click()
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)


def test_simple_decision_requires_a_choice_and_keeps_selected_review_and_optional_reminder(browser_page, app):
    from urllib.parse import quote
    from holdview.store import markdown_record
    page = browser_page
    selected = 'reviews/review-NVDA-a.md'
    for name in (selected, 'reviews/review-NVDA-z.md'):
        app['store'].write(name, markdown_record({'kind': 'review', 'ticker': 'NVDA', 'created': '2026-11-28T12:00:00Z'}, '## Decision summary\n\nSynthetic review.'))
    page.set_viewport_size({'width': 390, 'height': 844})
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=review&review=' + quote(selected, safe=''))
    page.get_by_role('button', name='Log decision', exact=True).click()
    expect(page.get_by_role('heading', name='Log your NVDA decision')).to_be_visible()
    expect(page.locator('#journalForm input[name=ticker]')).to_be_hidden()
    expect(page.locator('#decisionTrigger')).to_be_hidden()
    expect(page.locator('#decisionBaselines')).to_be_hidden()
    page.get_by_label('Why this decision?', exact=True).fill('Synthetic reason from the owner')
    page.get_by_role('button', name='Save decision', exact=True).click()
    assert not app['api']('/api/state')['journal']
    page.get_by_role('radio', name='Hold', exact=True).check()
    page.get_by_text('Add a price or weight reminder', exact=True).click()
    page.get_by_label('Remind me when', exact=True).select_option('price_above')
    expect(page.get_by_label('Price ($)', exact=True)).to_be_visible()
    page.get_by_label('Price ($)', exact=True).fill('155.25')
    page.get_by_role('button', name='Save decision', exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
    saved = app['api']('/api/state')['journal'][0]
    assert saved['review'] == selected
    assert saved['action'] == 'hold'
    assert saved['invalidation'] == ''
    assert saved['trigger_value'] == '155.25'
    assert saved['recheck'] == (app['store'].today() + timedelta(days=app['store'].settings()['max_review_days'])).isoformat()


def test_pdf_citation_highlights_exact_text_and_survives_zoom_and_reload(browser_page, app):
    from urllib.parse import quote
    from holdview.store import markdown_record
    page = browser_page
    doc = app['api']('/api/state')['research'][0]
    original = app['store'].path(doc['path']).read_bytes()
    passage = 'sustained margin decline would challenge the demonstration thesis.'
    source = quote(doc['path'], safe='/')
    selected = 'reviews/review-NVDA-anchored.md'
    body = f'## Decision summary\n\n[Fact] Synthetic risk statement. [Quoted passage]({source}#page=2&quote={quote(passage, safe="")}) · [Page only]({source}#page=2) · [Unmatched quote]({source}#page=2&quote=This%20sentence%20does%20not%20exist).'
    app['store'].write(selected, markdown_record({'kind': 'review', 'ticker': 'NVDA', 'created': '2026-11-28T12:00:00Z'}, body))
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=review&review=' + quote(selected, safe=''))
    page.reload()
    page.get_by_role('link', name='Quoted passage', exact=True).click()
    notice = page.locator('#pdfCitationNotice')
    marks = page.locator('.pdf-quote-mark')
    expect(notice).to_contain_text('Highlighted the exact quoted passage')
    expect(marks).to_have_count(1)
    before = marks.first.bounding_box()
    page.get_by_label('PDF zoom', exact=True).select_option('75')
    expect(marks).to_have_count(1)
    page.wait_for_function('(width) => { const rect = document.querySelector(".pdf-quote-mark")?.getBoundingClientRect(); return rect && Math.abs(rect.width - width) > 1; }', arg=before['width'])
    page.get_by_role('button', name='← Back', exact=True).click()
    expect(page).to_have_url(re.compile('review=reviews%2Freview-NVDA-anchored.md'))
    page.get_by_role('link', name='Quoted passage', exact=True).click()
    page.reload()
    expect(notice).to_contain_text('Highlighted the exact quoted passage')
    expect(marks).to_have_count(1)
    page.get_by_role('button', name='Clear highlight', exact=True).click()
    expect(marks).to_have_count(0)
    expect(notice).to_be_hidden()
    assert 'quote=' not in page.url
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=review&review=' + quote(selected, safe=''))
    page.get_by_role('link', name='Page only', exact=True).click()
    expect(notice).to_contain_text('without an exact quote')
    expect(notice).to_contain_text('From the review:')
    expect(marks).to_have_count(0)
    page.get_by_role('button', name='← Back', exact=True).click()
    page.get_by_role('link', name='Unmatched quote', exact=True).click()
    expect(notice).to_contain_text('could not be matched')
    expect(marks).to_have_count(0)
    page.get_by_role('button', name='‹ Prev', exact=True).click()
    expect(notice).to_be_hidden()
    assert app['store'].path(doc['path']).read_bytes() == original


def test_pdf_quoted_passage_spanning_lines_reports_multiple_exact_matches(browser_page, app):
    import io
    from urllib.parse import quote
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import DecodedStreamObject, NameObject
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf
    page = browser_page
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(sample_pdf())))
    stream = DecodedStreamObject()
    stream.set_data(b'BT /F1 12 Tf 60 710 Td (A sustained margin) Tj 0 -20 Td (decline would challenge the demonstration thesis.) Tj 0 -40 Td (A sustained margin) Tj 0 -20 Td (decline would challenge the demonstration thesis.) Tj ET')
    writer.pages[1][NameObject('/Contents')] = writer._add_object(stream)
    out = io.BytesIO(); writer.write(out)
    doc = upload_pdf(app['store'], 'synthetic-wrapped-citation.pdf', out.getvalue())
    passage = 'A sustained margin decline would challenge the demonstration thesis.'
    page.goto(app['url'] + '/#view=pdf&page=2&path=' + quote(doc['path'], safe='') + '&quote=' + quote(passage, safe=''))
    page.reload()
    expect(page.locator('#pdfCitationNotice')).to_contain_text('Highlighted 2 exact matches')
    assert page.locator('.pdf-quote-mark').count() >= 4


def test_review_from_fake_cli_group_chat_and_policy_edit(browser_page,app):
    page=browser_page
    page.get_by_role('button',name=re.compile('^NVDA ')).first.click()
    page.get_by_role('button',name='Past reviews',exact=True).click()
    page.get_by_role('button',name='Run review',exact=True).click()
    page.get_by_role('button',name='Start review',exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    page.get_by_role('button',name='Open review').click()
    expect(page.locator('.review-perspective')).to_have_count(3)
    page.get_by_role('button',name='Investment policy',exact=True).click()
    page.get_by_role('button',name='Edit',exact=True).click()
    page.get_by_role('tab',name='Source',exact=True).click()
    editor=page.get_by_role('textbox',name='File content')
    editor.fill(editor.input_value()+'\nCash need: maintain one year of expenses.\n')
    page.get_by_role('button',name='Save changes').click()
    expect(page.locator('#mainContent')).to_contain_text('maintain one year of expenses')


def test_review_progress_can_be_opened_reloaded_and_reopened_from_home(browser_page,app):
    page=browser_page
    job=app['api']('/api/jobs',{'kind':'review','ticker':'NVDA','agent':'codex'})
    url=app['url']+'/#view=job&id='+job['id']
    endpoint='**/api/job?id='+job['id']
    running={**job,'status':'running','models':[{'role':'bull','agent':'codex','model':'test-reasoner'}],
             'progress':['risk: webSearch'],
             'agent_calls':{'bull':{'agent':'codex','requested_model':'test-reasoner','effort':'high','web':True,'task':'Synthetic bull instructions: compare demand and spending.'}},
             'agent_instructions':'Synthetic shared writing and safety guide.'}
    page.route(endpoint,lambda route:route.fulfill(json=running))
    page.goto(url)
    page.reload()
    pane=page.locator('#researchThreads')
    expect(pane.locator('.research-run-state')).to_have_attribute('title','1/4 ready')
    expect(page.get_by_role('tab',name='Group',exact=True)).to_have_attribute('aria-selected','true')
    page.get_by_role('tab',name='Codex',exact=True).click()
    pane.get_by_role('button',name='Conversation details',exact=True).click()
    page.locator('#modalBody').get_by_role('button',name='Inspect exact input',exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Synthetic bull instructions: compare demand and spending.')
    # Repeated progress polls leave the inspected input open.
    page.wait_for_timeout(900)
    expect(page.locator('#modalBody')).to_contain_text('Synthetic bull instructions: compare demand and spending.')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    # A live run must not keep route restoration locked while its poll is active.
    page.locator('[data-view=home]').first.click()
    expect(page).to_have_url(re.compile('#view=home'))
    page.locator('.home-tabs [data-mode="todo"]').click()
    page.locator('.recent-runs > summary').click()
    activity=page.get_by_role('region',name='Research activity')
    expect(activity).to_contain_text('NVDA · review')
    page.unroute(endpoint)
    activity.get_by_role('button',name=re.compile('View (run|progress)')).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    expect(page.locator('#researchThreads .research-review-card small')).to_have_text(['Done ↗','Done ↗','Done ↗'])
    expect(page.get_by_role('button',name='Stop',exact=True)).to_have_count(0)
    # Opening this run must select its saved review even if another review is newer.
    from holdview.store import markdown_record,now
    app['store'].write('reviews/review-NVDA-zzzz.md',markdown_record({'kind':'review','ticker':'NVDA','created':now()},'## Decision summary\n\nA different review.'))
    page.reload()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready')
    page.get_by_role('button',name='Open review').click()
    expect(page.locator('.review-perspective')).to_have_count(3)
    expect(page).to_have_url(re.compile('review=reviews%2Freview-NVDA-'+job['id']))
    bull=page.locator('.review-perspective').filter(has=page.get_by_role('heading',name='Bull',exact=True))
    bull.get_by_text('Agent details',exact=True).click()
    bull.get_by_role('button',name='Inspect run details',exact=True).click()
    expect(page.locator('#modalBody pre').first).to_contain_text('bull perspective')


def test_phone_navigation_and_privacy(browser_page,app):
    page=browser_page
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='Toggle files',exact=True).click()
    page.get_by_role('button',name='Portfolio',exact=True).click()
    expect(page.get_by_role('heading',name='Portfolio',exact=True)).to_be_visible()
    page.locator('.workspace-options > summary').click()
    page.get_by_role('button',name='Privacy screen',exact=True).click()
    expect(page.locator('#privacyOverlay')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#privacyOverlay')).to_be_hidden()


def test_chart_indicators_data_table_and_bounded_group(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='NVDA',exact=True).click()
    page.get_by_role('button',name='Chart & indicators').click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    if page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.locator('[name=indicator]').select_option('macd')
    page.locator('.indicator-settings > summary').click()
    page.locator('#bb').check()
    page.get_by_role('button',name='Close studies',exact=True).click()
    page.get_by_text('View chart data (300 rows)',exact=True).click()
    expect(page.locator('#tickerContent')).to_contain_text('Synthetic demo only')
    page.get_by_role('button',name='+ Start',exact=True).click()
    page.get_by_role('button',name='Group discussion',exact=True).click()
    expect(page.get_by_role('tab',name='Group',exact=True)).to_have_attribute('aria-selected','true')
    page.get_by_label('Participant 2 agent',exact=True).select_option('codex')
    page.locator('#groupInput').fill('Does concentration justify a trim while the thesis is intact?')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#groupBody .markdown').filter(has_text='No trade was placed')).to_have_count(3,timeout=15000)
    expect(page.locator('#groupBody')).to_contain_text('Recap')


def test_pdf_upload_duplicate_and_agent_failure_visible(browser_page,app,tmp_path):
    from holdview.demo import sample_pdf
    page=browser_page
    page.get_by_role('button',name='Research',exact=True).click()
    page.get_by_role('button',name='Upload PDFs',exact=True).click()
    report=tmp_path/'renamed-report.pdf';report.write_bytes(sample_pdf())
    page.locator('[name=files]').set_input_files(report)
    page.get_by_role('button',name='Add PDFs',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    assert len(app['api']('/api/state')['research'])==1
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill('FAIL_REQUEST')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Intentional test failure',timeout=15000)


def test_agent_tabs_keep_their_conversations_separate(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill('Review my supplied portfolio facts')
    page.get_by_role('button',name='Send',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    page.get_by_role('tab',name='Claude',exact=True).click()
    expect(page.locator('#chatLog')).not_to_contain_text('Review my supplied portfolio facts')
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Review my supplied portfolio facts')


def test_proseview_model_picker_keyboard_send_and_history(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    expect(page.locator('#agentModel,#agentWeb')).to_have_count(0)
    page.get_by_role('button',name='Choose a model',exact=True).click()
    picker=page.get_by_role('dialog',name='Choose a model',exact=True)
    picker.get_by_role('radio',name=re.compile('^Test reasoner')).click()
    picker.get_by_role('button',name='low',exact=True).click()
    page.keyboard.press('Escape')
    page.get_by_role('tab',name='Claude',exact=True).click()
    expect(page.locator('#discussModelName')).to_have_text('Default')
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(page.locator('#discussModelName')).to_have_text('Test reasoner')
    expect(page.locator('#discussModelEffort')).to_have_text('low')
    composer = page.locator('#chatInputEditor')
    composer.fill('Check my investment thesis')
    composer.press('Shift+Enter')
    composer.press('x')
    expect(composer).to_have_text('Check my investment thesisx')
    expect(composer.locator('br')).to_have_count(1)
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/jobs')) as submitted:
        page.locator('#chatInput').press('Enter')
    assert submitted.value.post_data_json['model']=='test-reasoner'
    assert submitted.value.post_data_json['effort']=='low'
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false')
    page.reload()
    expect(page.locator('#chatLog')).to_contain_text('Check my investment thesis')
    expect(page.locator('#discussModelEffort')).to_have_text('low')
    # The agents panel was open before the reload, so it reopens on its own.
    expect(page.locator('#appShell')).not_to_have_class(re.compile(r'\bdock-closed\b'))
    page.get_by_role('button',name='New conversation',exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('What would you like to explore?')
    page.get_by_role('button',name='Conversation history',exact=True).click()
    page.locator('.agent-history-row').filter(has_text='Check my investment thesis').click()
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed')


def test_send_to_group_profiles_targeted_followup_and_reopen(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill('Review concentration using the supplied policy')
    page.locator('#chatInput').press('Enter')
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    expect(page.locator('#chatLog')).to_have_attribute('aria-busy', 'false')
    page.get_by_role('button',name='More send options',exact=True).click()
    page.get_by_role('menuitem',name=re.compile('Send to Group')).click()
    expect(page.get_by_role('tab',name='Group',exact=True)).to_have_attribute('aria-selected','true')
    expect(page.locator('#groupBody')).to_contain_text('From Codex · 2 messages')
    assert app['api']('/api/conversations?kind=group')['conversations']==[]
    page.get_by_role('button',name=re.compile('Participants')).click()
    page.get_by_role('dialog',name='Group participants',exact=True).get_by_label('Participant 2 agent',exact=True).select_option('codex')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('button',name='Model for Second opinion',exact=True).click()
    picker=page.get_by_role('dialog',name='Choose Second opinion model',exact=True)
    picker.get_by_role('radio',name='Test quick',exact=True).click()
    expect(picker.get_by_role('button',name='high',exact=True)).to_be_disabled()
    picker.get_by_role('button',name='low',exact=True).click()
    page.keyboard.press('Escape')
    page.get_by_role('button',name='Add files to Group',exact=True).click()
    page.get_by_role('dialog').get_by_role('button',name=re.compile('demo-research.pdf')).click()
    expect(page.locator('#groupSourceContext')).to_contain_text('demo-research.pdf')
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/jobs')) as submitted:
        page.locator('#groupInput').press('Enter')
    payload=submitted.value.post_data_json
    assert len(payload['history'])==2
    assert payload['participants'][1]['model']=='test-quick'
    assert payload['participants'][1]['effort']=='low'
    assert len(payload['attachments'])==1
    expect(page.locator('#groupBody .markdown').filter(has_text='No trade was placed')).to_have_count(4,timeout=15000)
    expect(page.locator('#groupBody')).to_have_attribute('aria-busy', 'false')
    page.get_by_label('Group message recipient',exact=True).select_option('2')
    page.locator('#groupInput').fill('What evidence would change your answer?')
    page.locator('#groupInput').press('Enter')
    expect(page.locator('#groupBody .markdown').filter(has_text='No trade was placed')).to_have_count(5,timeout=15000)
    expect(page.locator('#groupBody')).to_have_attribute('aria-busy', 'false')
    saved=app['api']('/api/conversations?kind=group')['conversations']
    assert len(saved)==1
    assert len(saved[0]['messages'])==8
    page.get_by_role('button',name='New conversation',exact=True).click()
    page.get_by_role('button',name='Conversation history',exact=True).click()
    page.locator('.agent-history-row').first.click()
    expect(page.locator('#groupBody')).to_contain_text('What evidence would change your answer?')
    expect(page.locator('#groupBody .chat-message-card')).to_have_count(8)
    page.get_by_role('tab',name='Codex',exact=True).click()
    expect(page.locator('#chatLog .chat-message-card')).to_have_count(2)


@pytest.mark.parametrize('app',[False],indirect=True)
def test_search_keyless_chart_provider_failure_and_cached_fallback(browser_page,app):
    from holdview.imports import import_csv,SCHEMAS
    from holdview.store import csv_text
    page=browser_page;requests=[];offline=False
    rows=[]
    for i in range(300):
        day=(date(2024,1,1)+timedelta(days=i)).isoformat()
        rows.append(dict(date=day,open='100',high='102',low='99',close='101',volume='1000',adjusted_close='101'))
    def provider(route):
        data=route.request.post_data_json;requests.append(data)
        if data['ticker']=='BAD' or offline:
            route.fulfill(status=400,json={'error':'Yahoo Finance is unavailable for this test symbol'});return
        import_csv(app['store'],{'kind':'prices','ticker':data['ticker'],'source':'yahoo','content':csv_text(rows,SCHEMAS['prices']),'source_details':{'currency':'USD'}})
        route.fulfill(json={'cached':False})
    page.route('**/api/prices/refresh',provider)
    def search(ticker):
        page.get_by_role('button',name='Search',exact=True).click()
        page.get_by_role('textbox',name='Search',exact=True).fill(ticker)
        page.get_by_role('textbox',name='Search',exact=True).press('Enter')
    search('nvda')
    expect(page.get_by_role('heading',name='NVDA',exact=True)).to_be_visible()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(page.locator('#technicalFacts')).to_contain_text('Technical facts')
    expect(page.locator('#chartReadout')).to_contain_text('Vol')
    assert requests[0]=={'ticker':'NVDA','source':'yahoo','interval':'1d','use_cache':True}
    assert len(page.locator('#chartMount canvas').all())>=4 # Separate price and volume panes.
    page.get_by_role('button',name='3M',exact=True).click()
    expect(page.get_by_role('button',name='3M',exact=True)).to_have_class(re.compile('active'))
    search('BAD')
    expect(page.locator('#tickerContent')).to_contain_text('Yahoo Finance is unavailable')
    expect(page.locator('#chartMount canvas')).to_have_count(0)
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
    expect(page.locator('#tickerContent')).to_contain_text('Yahoo Finance is unavailable')
    assert len([request for request in requests if request['ticker'] == 'BAD']) == 1
    offline=True;search('NVDA')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(page.locator('#tickerContent')).to_contain_text('Showing saved prices')


@pytest.mark.parametrize('app',[False],indirect=True)
def test_candle_intervals_keep_intraday_timestamps_daily_baselines_and_overlays(browser_page,app):
    from datetime import datetime,timezone
    from holdview.imports import import_csv,SCHEMAS
    from holdview.store import csv_text,now
    page=browser_page;requested=[]
    daily=[dict(date=(date(2024,1,1)+timedelta(days=i)).isoformat(),open='100',high='102',low='99',close='101',volume='1000',adjusted_close='101') for i in range(300)]
    def provider(route):
        data=route.request.post_data_json;interval=data.get('interval','1d');requested.append(interval)
        if interval in {'1m','5m','15m','1h'}:
            step={'1m':60,'5m':300,'15m':900,'1h':3600}[interval]
            start=int(datetime(2024,1,2,14,30,tzinfo=timezone.utc).timestamp())
            bars=[{**daily[0],'date':datetime.fromtimestamp(start+i*step,timezone.utc).isoformat(),'timestamp':str(start+i*step),'adjusted_close':''} for i in range(4)]
            base=f'prices/cache/yahoo/{interval}/NVDA'
            app['store'].put_rows(base+'.csv',bars,SCHEMAS['prices']+['timestamp'])
            app['store'].put_rows(base+'-source.csv',[dict(source='yahoo',interval=interval,timezone='America/New_York',currency='USD',fetched=now())])
        else:import_csv(app['store'],dict(kind='prices',ticker='NVDA',source='yahoo',content=csv_text(daily,SCHEMAS['prices'])))
        route.fulfill(json={'cached':False})
    page.route('**/api/prices/refresh',provider)
    page.get_by_role('button',name='Search',exact=True).click()
    page.get_by_role('textbox',name='Search',exact=True).fill('NVDA')
    page.get_by_role('textbox',name='Search',exact=True).press('Enter')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    baseline=app['store'].path('prices/NVDA.csv').read_bytes()
    app['api']('/api/journal',dict(ticker='NVDA',action='hold',reason='Chart marker fixture',recheck='2027-12-01'))
    entries=app['store'].rows('journal/decisions.csv');entries[0]['date']='2024-01-02';app['store'].put_rows('journal/decisions.csv',entries)
    app['store'].put_rows('filings/events.csv',[dict(ticker='NVDA',date='2024-01-02',form='8-K',url='https://example.com/filing')])
    page.evaluate('''() => {
        const library = window.LightweightCharts;
        window.LightweightCharts = {...library, createChart(...args) {
            const chart = library.createChart(...args);
            window.chartUnderTest = chart;
            return chart;
        }};
    }''')
    page.locator('.indicator-settings > summary').click()
    page.locator('#sma200').check()
    page.locator('#journal').check()
    page.locator('#filings').check()
    page.get_by_role('button',name='Close studies',exact=True).click()
    page.get_by_label('Candle interval',exact=True).select_option('1h')
    expect(page.locator('#tickerContent')).to_contain_text('Hourly')
    expect(page.locator('#chartReadout')).to_contain_text('EST')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(page.locator('#sma200')).to_be_checked()
    expect(page.locator('#chartMount')).to_have_attribute('data-marker-count','2')
    assert len(app['api']('/api/prices?ticker=NVDA&source=yahoo&interval=1h')['rows'])==4
    assert app['store'].path('prices/NVDA.csv').read_bytes()==baseline
    expect(page.locator('#chartMount')).to_have_attribute('data-calculations-ready','true')
    # Exercise a chosen viewport, after Lightweight Charts has applied it.
    # Its initial fit-to-data range is committed on the next animation frame.
    page.evaluate('chartUnderTest.timeScale().setVisibleLogicalRange({from:-2,to:5})')
    page.wait_for_function('''() => {
        const range=chartUnderTest.timeScale().getVisibleLogicalRange();
        return range && Math.abs(range.from+2)<0.001 && Math.abs(range.to-5)<0.001;
    }''')
    before=page.evaluate('chartUnderTest.timeScale().getVisibleLogicalRange()')
    page.set_viewport_size({'width':960,'height':1000})
    page.wait_for_function('chartUnderTest.options().width === document.querySelector("#chartMount").clientWidth')
    assert page.evaluate('chartUnderTest.timeScale().getVisibleLogicalRange()')==pytest.approx(before)
    page.set_viewport_size({'width':1440,'height':1000})
    page.get_by_label('Candle interval',exact=True).select_option('1m')
    expect(page.locator('#tickerContent')).to_contain_text('1-minute')
    expect(page.get_by_role('button',name='1D',exact=True)).to_have_attribute('aria-pressed','true')
    page.get_by_label('Candle interval',exact=True).select_option('1wk')
    expect(page.locator('#tickerContent')).to_contain_text('Weekly')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(page.locator('#chartMount')).to_have_attribute('data-marker-count','2')
    page.get_by_label('Candle interval',exact=True).select_option('1mo')
    expect(page.locator('#tickerContent')).to_contain_text('Monthly')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(page.locator('#chartMount')).to_have_attribute('data-marker-count','2')
    assert app['store'].path('prices/NVDA.csv').read_bytes()==baseline
    assert requested==['1d','1h','1m','1wk','1mo']


def test_pretrade_proposal_survives_decision_and_prefills_actual_fill(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='NVDA',exact=True).click()
    if page.locator('.ticker-more').count() and page.locator('.ticker-more').get_attribute('open') is None: page.locator('.ticker-more > summary').click()
    page.get_by_role('button',name='Pre-trade check',exact=True).click()
    page.locator('[name=account_key]').select_option(label='Schwab · Personal taxable (taxable)')
    page.locator('[name=shares]').fill('10')
    page.locator('[data-lot=N1]').fill('10')
    page.get_by_role('button',name='Calculate before / after').click()
    page.get_by_role('button',name='Record your decision',exact=True).click()
    expect(page.locator('#decisionProposal')).to_contain_text('N1: 10')
    expect(page.get_by_role('radio',name='Trim',exact=True)).to_be_checked()
    page.get_by_text('Checked trade details',exact=True).click()
    page.get_by_text('Prices recorded with this decision',exact=True).click()
    expect(page.locator('#decisionBaselines')).to_contain_text('SPY: $598')
    page.locator('[name=reason]').fill('Reduce concentration using this checked lot')
    page.get_by_role('button',name='Save decision',exact=True).click()
    expect(page.locator('.proposal-summary')).to_contain_text('N1: 10')
    saved=app['api']('/api/state')['journal'][0]
    assert saved['proposal']['shares']=='10'
    assert saved['proposal']['calculation']['realized_gain']==680
    page.reload()
    expect(page.locator('.proposal-summary')).to_be_visible()
    page.get_by_role('button',name='Record actual fill',exact=True).click()
    expect(page.locator('#fillForm [name=shares]')).to_have_value('10')
    expect(page.locator('#fillForm [name=price]')).to_have_value('148')
    expect(page.locator('#fillForm [name=account]')).to_have_value('Schwab / Personal taxable')


def test_watchlist_management_quotes_sort_and_bulk_refresh(browser_page,app):
    page=browser_page
    day=app['store'].today().isoformat()
    app['store'].put_rows('prices/NFLX.csv',[dict(date=day,close='140')])
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Refresh watchlist',exact=True).click()
    row=page.locator('.watchlist-table tr').filter(has_text='NFLX')
    expect(row).to_contain_text('$140.00')
    row.get_by_role('button',name='Edit',exact=True).click()
    page.locator('#watchForm [name=trigger_kind]').select_option('price_above')
    page.locator('#watchForm [name=trigger_value]').fill('130')
    page.get_by_role('button',name='Save ticker',exact=True).click()
    expect(row).to_contain_text('Trigger hit')
    row.get_by_role('button',name='Remove',exact=True).click()
    expect(page.locator('.watchlist-table')).not_to_contain_text('NFLX')
    page.get_by_role('button',name='+ Add ticker',exact=True).click()
    page.locator('#watchForm [name=ticker]').fill('MSFT')
    page.get_by_role('button',name='Save ticker',exact=True).click()
    expect(page.locator('.watchlist-table')).to_contain_text('MSFT')
    page.get_by_label('Sort holdings',exact=True).select_option('ticker')
    page.get_by_label('Holdings sort direction',exact=True).select_option('asc')
    expect(page.locator('.holdings-table tbody tr').first).to_contain_text('CASH')


def test_fulltext_search_pdf_routes_and_browser_back(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='Search',exact=True).click()
    page.get_by_role('textbox',name='Search',exact=True).fill('sustained margin decline')
    page.locator('.search-hit').filter(has_text='demo-research.pdf').click()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    page.reload()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    page.go_back()
    expect(page.locator('.holdings-table')).to_be_visible()
    page.route('**/api/symbols?*',lambda route:route.fulfill(json={'results':[{'ticker':'NVDA','name':'NVIDIA Corporation','exchange':'NMS'}]}))
    page.get_by_role('button',name='Search',exact=True).click()
    page.get_by_role('tab',name='Symbols & companies',exact=True).click()
    page.get_by_role('textbox',name='Search',exact=True).fill('Nvidia')
    expect(page.locator('.search-hit')).to_contain_text('NVIDIA Corporation')


@pytest.mark.parametrize('kind,width', [('brief', 1440), ('review', 430)])
def test_workspace_search_reveals_matching_research_paragraph(browser_page, app, kind, width):
    from holdview.store import markdown_record

    page = browser_page
    page.set_viewport_size({'width': width, 'height': 900})
    path = 'briefs/NVDA.md' if kind == 'brief' else 'reviews/review-NVDA-liquidity.md'
    first = 'Look for liquidity improvement in the next quarter.'
    repeated = 'The stress case assumes liquidity improvement. Check for liquidity improvement.'
    body = '\n\n'.join([
        '## Decision summary', 'Watch results before changing the position.',
        '## Liquidity check' if kind == 'brief' else '### Liquidity check',
        *['Demand explains last quarter’s results. Sales and costs need a separate review.' for _ in range(14)],
        'Look for **liquidity** improvement in the next quarter.',
        '## Stress case' if kind == 'brief' else '### Stress case',
        repeated,
        '## Sizing check' if kind == 'brief' else '### Sizing check',
        repeated,
    ])
    app['store'].write(path, markdown_record({'kind': kind, 'ticker': 'NVDA'}, body))

    if kind == 'brief':
        page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
        page.reload()
        page.get_by_role('button', name='Collapse all', exact=True).wait_for()
        expect(page.locator('.brief-section').filter(has_text='Sizing check')).not_to_have_attribute('open', '')

    page.get_by_role('button', name='Search', exact=True).click()
    search = page.get_by_role('textbox', name='Search', exact=True)
    search.fill('liquidity improvement')
    hits = page.locator('.search-hit').filter(has_text=path.split('/')[-1])
    expect(hits).to_have_count(3)
    expect(hits.nth(0)).to_contain_text(first)
    expect(hits.nth(1)).to_contain_text(repeated)
    expect(hits.nth(2)).to_contain_text('Sizing check')
    expect(hits.nth(2)).to_contain_text('Match 3 of 3')
    if kind == 'brief':
        hits.nth(2).click()
    else:
        search.press('ArrowUp')
        search.press('Enter')

    mark = page.locator('.search-passage-highlight')
    expect(mark).to_have_count(1)
    expect(mark).to_have_text(repeated)
    expect(mark).to_be_focused()
    expect(mark).to_be_in_viewport()
    section = mark.locator('xpath=ancestor::details[1]')
    expect(section.locator('summary')).to_contain_text('Sizing check')
    expect(section).to_have_attribute('open', '')
    expect(page.locator('#modal')).not_to_be_visible()

    controls = page.get_by_role('group', name='Search matches')
    previous = controls.get_by_role('button', name='Previous match')
    next_match = controls.get_by_role('button', name='Next match')
    count = controls.locator('output')
    expect(controls).to_be_in_viewport()
    expect(count).to_have_text('Match 3 of 3')
    expect(next_match).to_be_disabled()

    previous.click()
    expect(count).to_have_text('Match 2 of 3')
    expect(section.locator('summary')).to_contain_text('Stress case')
    expect(mark).to_be_in_viewport()
    previous.press('Enter')
    expect(count).to_have_text('Match 1 of 3')
    expect(mark).to_have_text(first)
    expect(mark).to_be_in_viewport()
    expect(previous).to_be_disabled()
    expect(next_match).to_be_focused()

    next_match.press('Enter')
    expect(count).to_have_text('Match 2 of 3')
    expect(section.locator('summary')).to_contain_text('Stress case')
    next_match.click()
    expect(count).to_have_text('Match 3 of 3')
    expect(section.locator('summary')).to_contain_text('Sizing check')
    expect(section).to_have_attribute('open', '')
    expect(mark).to_have_count(1)
    expect(mark).to_be_in_viewport()
    expect(page.locator('#modal')).not_to_be_visible()

    page.get_by_role('button', name='Search', exact=True).click()
    search.fill('next quarter')
    hits.filter(has_text=first).click()
    expect(controls).to_have_count(0)
    expect(mark).to_have_count(1)
    expect(mark).to_have_text(first)
    expect(mark).to_be_focused()
    expect(mark).to_be_in_viewport()
    assert page.locator('.main-area').evaluate('(area) => area.scrollTop') > 0


def test_chart_comparison_settings_csv_and_actual_agent_evidence(browser_page,app):
    import csv
    page=browser_page
    calculations = []
    page.route('**/api/signals/read', lambda route: calculations.append(route))
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='NVDA',exact=True).click()
    page.get_by_role('button',name='Chart & indicators',exact=True).click()
    expect(page.locator('#agentContexts')).to_contain_text('Chart · 1d')
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_label('Comparison ticker',exact=True).fill('SPY')
    assert calculations, 'The initial chart calculation should be pending'
    with page.expect_response('**/api/signals/read') as calculated:
        for route in calculations:
            route.continue_()
    calculated.value.finished()
    page.unroute('**/api/signals/read')
    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    expect(page.get_by_label('Comparison ticker',exact=True)).to_be_focused()
    expect(page.get_by_label('Comparison ticker',exact=True)).to_have_value('SPY')
    page.locator('#chartCompareForm').get_by_role('button',name='Apply',exact=True).click()
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    expect(page.get_by_label('Chart display',exact=True)).to_have_value('percent')
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    expect(page.get_by_label('Price scale',exact=True)).to_be_disabled()
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_label('Chart type',exact=True).select_option('line')
    page.locator('.indicator-settings > summary').click()
    page.locator('[data-tune=sma] > summary').click()
    page.get_by_label('sma50 period',exact=True).fill('20')
    page.get_by_role('button',name='Apply indicators',exact=True).click()
    expect(page.locator('#technicalFacts')).to_contain_text('SMA 20')
    expect(page.locator('#exportChartData')).to_be_enabled()
    page.locator('summary').filter(has_text='View chart data').click()
    with page.expect_download() as downloaded:
        page.get_by_role('button',name='Download chart CSV',exact=True).click()
    with open(downloaded.value.path()) as source:
        rows=list(csv.DictReader(source))
    assert rows[-1]['sma50'] and rows[-1]['rsi'] and rows[-1]['macd']
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    page.locator('#chatInput').fill('Explain this chart and comparison')
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/jobs')) as submitted:
        page.get_by_role('button',name='Send',exact=True).click()
    payload=submitted.value.post_data_json
    assert payload['chart']['periods']['sma50']==20
    assert payload['chart']['display']['comparison']=='SPY'
    expect(page.locator('#chatLog')).to_contain_text('No trade was placed',timeout=15000)
    evidence=app['store'].records('reviews')
    frozen=next(r['body'] for r in evidence if r.get('kind')=='evidence')
    import json
    pack=json.loads(frozen.split('```json\n',1)[1].split('```',1)[0])
    assert pack['chart']['comparison']['ticker']=='SPY' and pack['chart']['periods']['sma50']==20
    page.reload()
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    expect(page.get_by_label('Chart type',exact=True)).to_have_value('line')
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    expect(page.get_by_label('Comparison ticker',exact=True)).to_have_value('SPY')


@pytest.mark.parametrize('app',[False],indirect=True)
def test_chart_auto_refresh_stops_on_navigation_and_mobile_settings_fit(browser_page,app):
    from holdview.imports import import_csv,SCHEMAS
    from holdview.store import csv_text
    page=browser_page;requests=[]
    rows=[dict(date=(date(2024,1,1)+timedelta(days=i)).isoformat(),open='100',high='102',low='99',close='101',volume='1000',adjusted_close='101') for i in range(240)]
    def provider(route):
        data=route.request.post_data_json;requests.append(data)
        import_csv(app['store'],dict(kind='prices',ticker=data['ticker'],source='yahoo',content=csv_text(rows,SCHEMAS['prices'])))
        route.fulfill(json={'cached':False})
    page.route('**/api/prices/refresh',provider)
    page.clock.install()
    page.get_by_role('button',name='Search',exact=True).click()
    page.get_by_role('textbox',name='Search',exact=True).fill('NVDA')
    page.get_by_role('textbox',name='Search',exact=True).press('Enter')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.wait_for_function('document.querySelector("#chartMount")?.dataset.calculationsReady === "true"')
    if page.locator('.chart-settings').count() and page.locator('.chart-settings > summary').is_visible() and page.locator('.chart-settings').get_attribute('open') is None: page.locator('.chart-settings > summary').click()
    page.get_by_label('Auto refresh chart',exact=True).check()
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/prices/refresh')) as refreshed:
        page.clock.fast_forward(300001)
    assert refreshed.value.post_data_json['interval']=='1d'
    expect(page.locator('#chartAutoStatus')).to_contain_text('every 5 min')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.set_viewport_size({'width':390,'height':844})
    page.locator('.indicator-settings > summary').click()
    expect(page.locator('#indicatorSettings')).to_be_visible()
    panel=page.locator('#indicatorSettings').bounding_box()
    assert panel['x'] >= 0 and panel['x']+panel['width'] <= 390
    page.locator('[data-tune=sma] > summary').click()
    page.get_by_label('sma50 period',exact=True).fill('20')
    page.get_by_role('button',name='Apply indicators',exact=True).click()
    expect(page.locator('#technicalFacts')).to_contain_text('SMA 20')
    page.get_by_role('button',name='Toggle files',exact=True).click()
    page.get_by_role('button',name='Portfolio',exact=True).click()
    count=len(requests);page.clock.fast_forward(300001)
    assert len(requests)==count


def test_event_discovery_confirmation_and_per_role_model_picker(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='+ Start',exact=True).click()
    page.get_by_role('button',name='Event study',exact=True).click()
    page.locator('#eventDiscovery [name=ticker]').fill('NVDA')
    page.locator('#eventDiscovery [name=question]').fill('Guidance reductions')
    page.get_by_role('button',name='Find past events',exact=True).click()
    expect(page.locator('#eventCandidates tr')).to_have_count(1,timeout=15000)
    expect(page.locator('#eventCandidates [name=source]')).to_have_value('https://example.com/original-event')
    page.get_by_role('button',name='Confirm dates & calculate',exact=True).click()
    expect(page.locator('#eventResults')).to_contain_text('non-overlapping episodes')
    expect(page.locator('#eventResults table')).to_contain_text('NVDA')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='NVDA',exact=True).click()
    page.get_by_role('button',name='Past reviews',exact=True).click()
    page.get_by_role('button',name='Run review',exact=True).click()
    page.get_by_text('Customize',exact=True).click()
    page.get_by_role('button',name='Choose bull model',exact=True).click()
    panel=page.locator('#workflowModel-bull')
    panel.get_by_role('radio').filter(has_text='Test quick').click()
    panel.get_by_role('button',name='low',exact=True).click()
    page.get_by_role('button',name='Choose bull model',exact=True).click()
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/jobs')) as submitted:
        page.get_by_role('button',name='Start review',exact=True).click()
    assert submitted.value.post_data_json['role_models']['bull']=='test-quick'
    assert submitted.value.post_data_json['role_efforts']['bull']=='low'
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)


def test_file_menus_rename_pdf_title_and_rich_editor_preserves_markdown(browser_page,app):
    page=browser_page
    report=app['store'].rows('research/index.csv')[0]
    row=page.locator('#fileTree [data-file]').filter(has_text='demo-research.pdf')
    expect(row).to_be_visible()
    assert not row.inner_text().startswith(report['hash'][:12])
    expect(page.locator('#fileTree')).not_to_contain_text('index.csv')
    row.click(button='right')
    page.get_by_role('menuitem',name='Rename report…',exact=True).click()
    page.get_by_role('textbox',name='New filename',exact=True).fill('Readable report title.pdf')
    page.get_by_role('button',name='Rename',exact=True).click()
    expect(page.locator('#fileTree')).to_contain_text('Readable report title.pdf')
    assert app['store'].rows('research/index.csv')[0]['path']==report['path']
    page.get_by_role('button',name='New note',exact=True).click()
    page.get_by_role('textbox',name='Note filename',exact=True).fill('thesis.md')
    page.get_by_role('button',name='Create note',exact=True).click()
    expect(page.locator('#modal .ProseMirror')).to_be_visible()
    save_box=page.get_by_role('button',name='Save changes',exact=True).bounding_box()
    dialog_box=page.get_by_role('dialog').bounding_box()
    assert save_box['y']+save_box['height'] <= dialog_box['y']+dialog_box['height']
    page.get_by_role('tab',name='Source',exact=True).click()
    source=page.get_by_role('textbox',name='File content',exact=True)
    source.fill('# Thesis\n\n_Keep this formatting_\n\nLast paragraph.\n')
    page.get_by_role('tab',name='Rich text',exact=True).click()
    paragraph=page.locator('#modal .ProseMirror p').last
    paragraph.click();page.keyboard.press('End');page.keyboard.type(' Extra evidence.')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    assert '_Keep this formatting_' in app['store'].path('notes/thesis.md').read_text()
    assert 'Extra evidence.' in app['store'].path('notes/thesis.md').read_text()
    page.locator('#fileTree [data-file="notes/thesis.md"]').click(button='right')
    page.get_by_role('menuitem',name='Rename…',exact=True).click()
    page.get_by_role('textbox',name='New filename',exact=True).fill('NVDA thesis.md')
    page.get_by_role('button',name='Rename',exact=True).click()
    expect(page.locator('#fileTree')).to_contain_text('NVDA thesis.md')
    assert app['store'].path('notes/NVDA thesis.md').exists()


def test_portfolio_filters_weights_freshness_and_desktop_header(browser_page,app):
    page=browser_page
    header=page.locator('.workspace-header').bounding_box()
    actions=page.locator('.workspace-header .toolbar-actions').bounding_box()
    assert header['height'] < 80
    assert header['x']+header['width']-actions['x']-actions['width'] < 25
    page.locator('.hv-account-coverage > summary').click()
    expect(page.locator('.hv-account-coverage')).to_contain_text('Schwab')
    expect(page.locator('.home-ranked')).to_contain_text('NVDA')
    expect(page.get_by_role('progressbar',name='Decisions completed')).to_have_attribute('aria-valuenow','0')
    page.get_by_role('button',name='Portfolio',exact=True).click()
    page.get_by_role('button',name='ETFs & Cash',exact=True).click()
    expect(page.locator('.holdings-table')).not_to_contain_text('NVDA')
    expect(page.locator('.holdings-table')).to_contain_text('VTI')
    page.get_by_role('button',name='Single stocks',exact=True).click()
    expect(page.locator('.holdings-table')).not_to_contain_text('VTI')
    page.get_by_role('button',name='% of single stocks',exact=True).click()
    expect(page.locator('.holdings-table th')).to_contain_text(['Ticker','Placement','Shares','Value','% of single stocks','Unrealized gain'])
    page.locator('.scope-pill[data-hv-preset=IRA]').click()
    expect(page.locator('.holdings-table')).to_contain_text('NVDA')
    expect(page.locator('.sector-bars .cap-marker')).to_have_count(1)
    page.set_viewport_size({'width':390,'height':844})
    compact = page.locator('.main-area').bounding_box()['width'] <= 600
    assert page.locator('.workspace-header').bounding_box()['height'] < (155 if compact else 115)


def test_plain_text_editor_find_replace_and_conflict_keeps_draft(browser_page,app):
    page=browser_page
    page.get_by_role('button',name='New note',exact=True).click()
    page.get_by_role('textbox',name='Note filename',exact=True).fill('plain.txt')
    page.get_by_role('button',name='Create note',exact=True).click()
    editor=page.get_by_role('textbox',name='File content',exact=True)
    editor.fill('Alpha\nBeta * literal')
    page.get_by_role('button',name='Find and replace',exact=True).click()
    page.get_by_role('textbox',name='Find text',exact=True).fill('Alpha')
    page.get_by_role('textbox',name='Replace with',exact=True).fill('Gamma')
    page.get_by_role('button',name='Next',exact=True).click()
    page.get_by_role('button',name='Replace',exact=True).click()
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    assert app['store'].path('notes/plain.txt').read_text()=='Gamma\nBeta * literal'
    page.locator('#fileTree [data-file="notes/plain.txt"]').click(button='right')
    page.get_by_role('menuitem',name='Edit',exact=True).click()
    editor=page.get_by_role('textbox',name='File content',exact=True)
    editor.fill('My unsaved draft')
    app['store'].write('notes/plain.txt','External edit')
    page.get_by_role('button',name='Save changes',exact=True).click()
    expect(page.locator('#editorError')).to_contain_text('changed since you opened')
    expect(editor).to_have_text('My unsaved draft')
    assert app['store'].path('notes/plain.txt').read_text()=='External edit'
    page.once('dialog',lambda dialog:dialog.dismiss())
    page.get_by_role('button',name='Cancel',exact=True).click()
    expect(editor).to_be_visible()
    page.once('dialog',lambda dialog:dialog.accept())
    page.get_by_role('button',name='Cancel',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()


@pytest.mark.parametrize('app',[False],indirect=True)
def test_first_session_setup_baseline_overview_and_explicit_selection(browser_page,app):
    from pathlib import Path
    page=browser_page
    fixture=Path(__file__).parents[1]/'fixtures'/'merrill'
    files=[{'name':name,'content':(fixture/name).read_text(encoding='utf-8-sig')} for name in ('holdings.csv','lots.csv','activity.csv','realized.csv')]
    app['api']('/api/import/merrill',{'files':files})
    page.reload()
    expect(page.locator('#mainContent')).not_to_contain_text('What changed')
    expect(page.locator('#mainContent')).to_contain_text('Not yet reviewed')
    page.get_by_role('button',name='Account names & owners',exact=True).click()
    dialog=page.locator('#settingsDialog')
    expect(dialog).to_be_visible()
    dialog.get_by_role('tab',name='Goals & policy',exact=True).click()
    for name,value in {'horizon':'Ten years','cash_needs':'No planned withdrawals','target_allocation':'Diversified long-term holdings','loss_tolerance':'Revisit after a 20% loss'}.items():
        dialog.locator('[name='+name+']').fill(value)
    dialog.get_by_role('tab',name='Accounts',exact=True).click()
    dialog.locator('[name=account_0]').fill('Test taxable')
    dialog.get_by_role('button',name='Save changes',exact=True).click()
    expect(dialog.locator('#settingsSaveBtn')).to_have_text('Saved')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(page.get_by_role('button',name='Run portfolio overview',exact=True)).to_be_visible()
    assert app['api']('/api/state')['setup']['ready']
    page.get_by_role('button',name='Run portfolio overview',exact=True).click()
    expect(page.locator('#overviewSelection')).to_be_visible(timeout=15000)
    expect(page.locator('#mainContent')).to_contain_text('Figures verified against frozen data')
    picks=page.locator('#overviewSelection [name=holding]')
    for i in range(picks.count()):picks.nth(i).uncheck()
    picks.first.check()
    chosen=picks.first.get_attribute('value')
    with page.expect_response(lambda r:r.url.endswith('/api/session') and r.request.method=='POST'):
        page.get_by_role('button',name='Use selected holdings this session',exact=True).click()
    expect(page.locator('#overviewSelection')).to_be_visible()
    assert app['api']('/api/state')['portfolio']['session']['selected']==[chosen]
    jobs=app['api']('/api/state')['jobs']
    assert len(jobs)==1 and jobs[0]['kind']=='overview'
    assert len(jobs[0]['models'])==1
    page.reload()
    page.get_by_text('Portfolio overview & session selection', exact=True).click()
    expect(page.locator('#overviewSelection')).to_be_visible()
    assert app['api']('/api/state')['portfolio']['session']['selected']==[chosen]


@pytest.mark.parametrize('app',[False],indirect=True)
def test_simple_setup_can_skip_goals_and_add_them_later(browser_page,app):
    page=browser_page
    app['api']('/api/import',{'kind':'positions','content':'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nMerrill,Test taxable,taxable,2026-11-27,NVDA,stock,10,100,800\n'})
    page.reload()
    page.get_by_role('button',name='Account names & owners',exact=True).click()
    dialog=page.locator('#settingsDialog')
    expect(dialog).to_be_visible()
    expect(dialog).to_contain_text('Test taxable')
    expect(dialog.locator('[name=confirm_accounts]')).to_have_count(0)
    expect(dialog.get_by_role('tab',name='Accounts',exact=True)).to_have_attribute('aria-selected','true')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(page.get_by_role('button',name='Run portfolio overview',exact=True)).to_be_visible()
    state=app['api']('/api/state')['setup']
    assert state['ready'] and not state['policy_known'] and not state['sec_ready'] and not state['caps_confirmed']
    expect(page.locator('.policy-unknown')).to_contain_text('Goals unset')
    page.get_by_role('button',name='Run portfolio overview',exact=True).click()
    expect(page.locator('#overviewSelection')).to_be_visible(timeout=15000)
    overview=next(r for r in app['store'].records('reviews') if r.get('kind')=='overview')
    assert 'Investment policy is unknown or incomplete' in overview['body']
    assert all('policy_fit' not in row['reason_tags'] for row in overview['ranked'])
    # Optional settings can be revisited, and uncertainty is saved explicitly.
    page.get_by_role('button',name='Review settings',exact=True).click()
    expect(dialog).to_be_visible()
    dialog.get_by_role('tab',name='Goals & policy',exact=True).click()
    dialog.locator('[name=horizon]').fill('Ten years')
    dialog.locator('[data-unsure=horizon]').click()
    expect(dialog.locator('#settings-unknown-horizon')).to_contain_text('Kept as unknown')
    dialog.locator('[name=cash_needs]').fill('No planned withdrawals')
    dialog.get_by_role('tab',name='General',exact=True).click()
    dialog.locator('[name=first_review_per_session]').fill('3')
    dialog.get_by_role('button',name='Save changes',exact=True).click()
    expect(dialog.locator('#settingsSaveBtn')).to_have_text('Saved')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    state=app['api']('/api/state')
    assert state['setup']['policy']['horizon']=='unknown'
    assert state['setup']['policy']['cash_needs']=='No planned withdrawals'
    assert state['portfolio']['settings']['first_review_per_session']==3
    page.reload()
    expect(page.locator('.policy-unknown')).to_be_visible()


@pytest.mark.parametrize('app',[False],indirect=True)
def test_sec_contact_is_requested_only_when_refreshing_filings(browser_page,app):
    page=browser_page
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    if page.locator('.ticker-more').count() and page.locator('.ticker-more').get_attribute('open') is None: page.locator('.ticker-more > summary').click()
    page.get_by_role('button',name='Refresh SEC filings',exact=True).click()
    form=page.locator('#secContactForm')
    expect(form).to_contain_text('You can keep using charts, reports and reviews')
    expect(form.locator('input:visible')).to_have_count(1)
    page.get_by_role('button',name='Not now',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    assert not app['api']('/api/state')['setup']['sec_ready']
    if page.locator('.ticker-more').count() and page.locator('.ticker-more').get_attribute('open') is None: page.locator('.ticker-more > summary').click()
    page.get_by_role('button',name='Refresh SEC filings',exact=True).click()
    page.get_by_label('Name and contact email',exact=True).fill('missing contact')
    page.get_by_role('button',name='Save & refresh filings',exact=True).click()
    expect(form.get_by_role('alert')).to_contain_text('this needs your name and contact email')
    page.get_by_label('Name and contact email',exact=True).fill('Test Owner test@example.com')
    # A provider error retains the contact and lets the user retry in place.
    page.route('**/api/filings/refresh',lambda route:route.fulfill(status=400,json={'error':'SEC unavailable; cached filings retained'}))
    page.get_by_role('button',name='Save & refresh filings',exact=True).click()
    expect(form.get_by_role('alert')).to_contain_text('SEC unavailable')
    assert app['api']('/api/state')['setup']['sec_ready']
    page.route('**/api/filings/refresh',lambda route:route.fulfill(json={'filings':2}))
    page.get_by_role('button',name='Save & refresh filings',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    with page.expect_request(lambda r:r.method=='POST' and r.url.endswith('/api/filings/refresh')):
        if page.locator('.ticker-more').count() and page.locator('.ticker-more').get_attribute('open') is None: page.locator('.ticker-more > summary').click()
        page.get_by_role('button',name='Refresh SEC filings',exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()


def test_account_balances_categories_and_clickable_allocations(browser_page,app):
    page=browser_page
    page.locator('[data-hv-menu]').click()
    page.get_by_role('button',name='Show only Merrill Rollover IRA',exact=True).click()
    page.keyboard.press('Escape')
    expect(page.locator('.movers-scope, .snapshot-card .card-subtitle').first).to_contain_text('Rollover IRA')
    expect(page.locator('.snapshot-card .hero-value')).to_have_text('$21,840.00')
    expect(page.locator('.home-ranked')).not_to_contain_text('VTI')
    expect(page.locator('[data-balance-category=stock]')).to_contain_text('$21,840.00')
    page.locator('.home-ranked [data-ticker=NVDA]').click()
    expect(page.locator('.ticker-title-line h1')).to_have_text('NVDA')
    page.get_by_role('button',name='Home',exact=False).first.click()
    page.locator('.home-ranked [data-ticker=MSFT]').click()
    expect(page.locator('.ticker-title-line h1')).to_have_text('MSFT')
    page.get_by_role('button',name='Home',exact=False).first.click()
    page.locator('.scope-pill[data-hv-preset=all]').click()
    page.locator('[data-balance-category=cash]').click()
    expect(page.locator('.holdings-table')).to_contain_text('CASH')
    expect(page.locator('.holdings-table')).not_to_contain_text('NVDA')
    page.get_by_role('button',name='All',exact=True).click()
    page.get_by_role('button',name='By account',exact=True).click()
    cards=page.locator('.account-balance-card')
    expect(cards).to_have_count(2)
    ira=cards.filter(has_text='Rollover IRA')
    taxable=cards.filter(has_text='Personal taxable')
    expect(ira).to_contain_text('$21,840.00')
    expect(ira.locator('tr').filter(has_text='NVDA').locator('td').nth(2)).to_have_text('60')
    expect(taxable.locator('tr').filter(has_text='NVDA').locator('td').nth(2)).to_have_text('100')
    expect(ira.locator('th')).to_contain_text(['Ticker','Placement','Shares','Value','% of account','% of total','Unrealized gain'])
    page.locator('.scope-pill[data-hv-preset=IRA]').click()
    expect(cards).to_have_count(1)
    page.get_by_role('button',name='Merged (by ticker)',exact=True).click()
    expect(page.locator('.holdings-table tr').filter(has_text='NVDA').locator('td').nth(3)).to_have_text('$8,880.00')
    page.set_viewport_size({'width':390,'height':844})
    assert page.locator('.account-scope').bounding_box()['width'] <= 390
    assert page.evaluate('document.documentElement.scrollWidth') <= 390


def test_review_is_scannable_without_losing_evidence_or_reviewer_detail(browser_page,app):
    from holdview.store import markdown_record,now
    page=browser_page
    store=app['store']
    source=store.rows('research/index.csv')[0]
    evidence='reviews/evidence-synthetic.md'
    store.write(evidence,'# Frozen fact pack\n\nSynthetic saved facts.')
    body=('> Investment policy is unknown or incomplete; portfolio fit cannot be assessed against your preferences.\n\n'
          '## Decision summary\n\n[Inference] Wait for the next results before deciding whether to add.\n\n'
          '[Fact] This position summary was saved with the review.\n\n'
          '### Shared conclusions\n\n'
          '| Observation | Source |\n| --- | --- |\n'
          '| Customer demand grew. | [Research page](<'+source['path']+'#page=2>) |\n\n'
          '### Disagreements\n\n[Analyst opinion] Demand may not turn into cash as quickly as expected.\n\n'
          '### Missing evidence\n\nThe timing of customer payments is not known.\n\n'
          '### Decisions for you\n\nDecide how much uncertainty you are willing to accept.\n\n'
          '## Independent agent passes\n\n'
          '### Bull\n\n## Position\n\n[Inference] Growing demand supports the business.\n\n'
          '## Evidence\n\nBull supporting detail must remain available.\n\n'
          '### Bear\n\n## Position\n\n[Inference] High spending could outpace cash receipts.\n\n'
          '### Risk\n\n## Position\n\n[Inference] Your time horizon is needed to judge portfolio fit.\n')
    path='reviews/review-NVDA-scannable.md'
    store.write(path,markdown_record({'kind':'review','ticker':'NVDA','created':now(),'evidence':evidence,'attachments':[source]},body))
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    review=page.locator('.review-view')
    expect(review.get_by_role('heading',name='NVDA review',exact=True)).to_be_visible()
    expect(review.get_by_role('heading',name='Decision summary',exact=True)).to_have_count(0)
    expect(review.locator('.review-policy-note')).to_contain_text('Goals unset')
    expect(review.locator('.review-takeaway')).to_contain_text('Wait for the next results')
    expect(review.locator('.review-takeaway .claim-inference')).to_have_text('Reviewer’s interpretation')
    expect(review.locator('.review-perspective')).to_have_count(3)
    expect(review.locator('.review-perspective').filter(has=page.get_by_role('heading',name='Bull',exact=True)).get_by_text('Bull supporting detail must remain available.')).to_be_hidden()
    review.get_by_text('Read full bull analysis',exact=True).click()
    expect(review.locator('.review-perspective').filter(has=page.get_by_role('heading',name='Bull',exact=True)).get_by_text('Bull supporting detail must remain available.')).to_be_visible()
    review.get_by_text('Read full bull analysis',exact=True).click()
    expect(review.get_by_role('link',name='Research page',exact=True)).to_be_hidden()
    review.get_by_text('What the reviewers agree on',exact=True).click()
    expect(review.get_by_role('table')).to_be_visible()
    review.get_by_role('link',name='Research page',exact=True).click()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    expect(page.locator('#pdfCanvas')).to_be_visible(timeout=15000)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    page.set_viewport_size({'width':390,'height':844})
    expect(review.locator('.review-takeaway')).to_be_visible()
    assert review.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    review.get_by_role('button',name='Saved facts',exact=True).click()
    expect(page.locator('#mainContent')).to_contain_text('Synthetic saved facts')
    assert next(r for r in store.records('reviews') if r['path']==path)['body']==body


def test_claim_badges_explain_their_meaning_and_examples_with_keyboard_and_touch(browser_page,app):
    from holdview.store import markdown_record,now
    page=browser_page
    body='## Decision summary\n\n[Fact] A reported result. [Analyst opinion] An estimated value. [Inference] A conclusion from the evidence.'
    app['store'].write('reviews/review-NVDA-help.md',markdown_record({'kind':'review','ticker':'NVDA','created':now()},body))
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    for label,example,explanation in [
        ('Fact','The company reported $100 million in revenue last quarter.','This label alone does not mean it was independently verified.'),
        ('Analyst opinion','A broker’s analyst estimates that the shares are worth $50.','It depends on the analyst’s assumptions.'),
        ('Inference','Spending is rising faster than cash receipts, so the company may need more financing.','the reviewer makes the connection.'),
    ]:
        badge=page.get_by_role('button',name='Explain '+label,exact=True)
        assert badge.get_attribute('title') is None
        badge.focus()
        badge.press('Enter')
        dialog=page.get_by_role('dialog')
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role('heading',name=label+': what it means',exact=True)).to_be_visible()
        expect(dialog).to_contain_text(explanation)
        expect(dialog.get_by_role('heading',name='Hypothetical example',exact=True)).to_be_visible()
        expect(dialog).to_contain_text(example)
        page.keyboard.press('Escape')
        expect(dialog).to_be_hidden()
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='Explain Inference',exact=True).click()
    expect(page.get_by_role('dialog')).to_be_visible()
    assert page.get_by_role('dialog').evaluate('(el) => el.scrollWidth <= el.clientWidth')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    expect(page.locator('.review-takeaway')).to_be_visible()


@pytest.mark.parametrize('web,status',[
    ({'allowed':True,'used':True},'Web research used'),
    ({'allowed':False,'used':False},'Web research off'),
    ({'allowed':True,'used':None},'Web allowed · use not recorded'),
    (None,'Web research not recorded'),
])
def test_review_basis_shows_documents_saved_context_and_honest_web_status(browser_page,app,web,status):
    from holdview.store import markdown_record,now
    store=app['store'];page=browser_page
    source=store.rows('research/index.csv')[0]
    evidence='reviews/evidence-basis.md'
    store.write(evidence,'# Saved portfolio facts\n\nSynthetic evidence for this review.')
    meta={'kind':'review','ticker':'NVDA','created':now(),'snapshot':store.snapshot()['id'],'evidence':evidence,
          'attachments':[{**source,'page':1},{**source,'page':2}]}
    if web is not None:meta['web_research']=web
    body='## Decision summary\n\n[Inference] Consider the evidence before deciding. [Public filing](https://example.com/filing#first) and [Another section](https://example.com/filing#second).'
    store.write('reviews/review-NVDA-basis.md',markdown_record(meta,body))
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    basis=page.get_by_role('region',name='Review basis',exact=True)
    expect(basis).to_be_visible()
    expect(basis).to_contain_text('1 attached document')
    expect(basis).to_contain_text('Saved portfolio context')
    expect(basis.locator('.review-web-status')).to_have_text(status)
    assert basis.bounding_box()['y'] < page.locator('.review-takeaway').bounding_box()['y']
    expect(basis.get_by_role('link',name='Public filing',exact=True)).to_be_hidden()
    basis.get_by_text('View sources',exact=True).click()
    expect(basis).to_contain_text('Pages 1, 2')
    expect(basis.get_by_role('heading',name='Web sources cited (1)',exact=True)).to_be_visible()
    expect(basis.get_by_role('link',name='Public filing',exact=True)).to_have_attribute('href','https://example.com/filing')
    page.set_viewport_size({'width':390,'height':844})
    assert basis.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    basis.get_by_role('button',name='Open saved portfolio context',exact=True).click()
    expect(page.locator('#mainContent')).to_contain_text('Synthetic evidence for this review')


def test_review_pdf_citation_opens_named_source_at_the_cited_page(browser_page,app):
    import io
    from pypdf import PdfWriter
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf
    from holdview.store import markdown_record,now
    writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()))
    writer.add_metadata({'/Title':'Citation with spaces'})
    output=io.BytesIO();writer.write(output)
    report=upload_pdf(app['store'],'Named research source.pdf',output.getvalue(),'2026-11-20')
    body='## Decision summary\n\n[Original source](<'+report['path']+'#page=2>)'
    app['store'].write('reviews/review-NVDA-citation.md',markdown_record({'kind':'review','ticker':'NVDA','created':now(),'snapshot':app['store'].snapshot()['id']},body))
    page=browser_page
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review')
    page.reload()
    page.get_by_role('link',name='Original source',exact=True).click()
    expect(page.locator('#pdfCanvas')).to_be_visible()
    expect(page.get_by_role('spinbutton',name='PDF page')).to_have_value('2')
    expect(page.locator('#pdfTextLayer')).to_contain_text('Risks and invalidation')


def test_compact_research_navigation_and_responsive_balances(browser_page, app):
    page = browser_page
    response = page.request.get(app['url'] + '/favicon.ico')
    assert response.status == 200 and '<svg' in response.text()
    page.goto(app['url'] + '/#view=portfolio')
    expect(page.locator('[data-holding-filter="taxable"]')).to_have_count(0)
    expect(page.locator('[data-holding-filter="IRA"]')).to_have_count(0)
    page.set_viewport_size({'width':1100,'height':1000})
    page.get_by_role('button',name='Toggle agents',exact=True).click()
    assert 'dock-closed' not in page.locator('#appShell').get_attribute('class')
    cards = page.locator('.category-card')
    expect(cards.first).to_be_visible()
    for box in cards.all():
        assert box.evaluate('(e) => e.scrollWidth <= e.clientWidth + 1')
    page.goto(app['url'] + '/#view=research')
    expect(page.get_by_role('navigation', name='Research views')).to_be_visible()
    page.get_by_role('combobox',name='Research area',exact=True).select_option('reviews')
    expect(page.get_by_role('heading', name='Saved reviews')).to_be_visible()
    expect(page.get_by_role('heading', name='Digests', exact=True)).to_have_count(0)


def test_evidence_cards_cap_visible_requests_and_explain_how_to_fetch(browser_page, app):
    import json
    from holdview.evidence_requests import ingest_requests
    rows=[{'ticker':'NVDA','source':'merrill_research','need':'Synthetic report '+str(i),'why':'Check the current business outlook.','affects':['bear']} for i in range(4)]
    ingest_requests(app['store'],'Missing evidence\n```holdview-evidence\n'+json.dumps({'evidence_requests':rows})+'\n```', requested_by='synthetic-run')
    page=browser_page
    page.reload()
    page.locator('.home-tabs [data-mode="todo"]').click()
    panel=page.get_by_role('region',name='Evidence requests',exact=True)
    expect(panel.locator('.evidence-request:visible')).to_have_count(2)
    expect(panel.get_by_role('heading')).to_contain_text('Documents to add or update')
    panel.get_by_role('button',name='Find or add document',exact=True).first.click()
    expect(page.locator('#modal')).to_contain_text('Merrill →')
    page.locator('#modal').evaluate('(d)=>d.close()')
    ident=panel.locator('.evidence-request:visible').first.get_attribute('data-request-id')
    panel.get_by_role('button',name='Not now',exact=True).first.click()
    expect(panel.locator('[data-request-id="'+ident+'"]')).to_have_count(0)
    page.reload()
    expect(panel.locator('[data-request-id="'+ident+'"]')).to_have_count(0)


@pytest.mark.parametrize('app',[False],indirect=True)
def test_downloads_inbox_previews_imports_and_requires_pdf_confirmation(browser_page,app,tmp_path):
    from test_inbox import populated
    _,folder=populated(app['store'],tmp_path)
    app['api']('/api/inbox/settings',{'folder':str(folder)})
    originals={p.name:p.read_bytes() for p in folder.iterdir()}
    page=browser_page;page.reload()
    page.get_by_role('region',name='Downloads inbox').get_by_role('button',name='Review & import').click()
    modal=page.locator('#modal')
    expect(modal).to_contain_text('6 positions · 7 lots')
    expect(modal).to_contain_text('Superseded')
    expect(modal).to_contain_text('Not recognized')
    assert not app['api']('/api/state')['research']
    page.get_by_role('button',name='Confirm & import selected files',exact=True).click()
    expect(modal).to_be_visible()
    expect(modal.locator('[name=inbox-file]:checked')).to_have_count(0)
    assert len(app['api']('/api/state')['portfolio']['holdings'])==5
    assert originals=={p.name:p.read_bytes() for p in folder.iterdir()}
    # A PDF with no stock or publisher in it is tucked under "other PDFs", not shown as research.
    modal.locator('.inbox-others summary').click()
    page.get_by_role('button',name='Add as research',exact=True).click()
    expect(modal).to_contain_text('I checked the ticker')
    expect(page.locator('#inboxPdf [name=confirmed]')).not_to_be_checked()
    page.locator('#inboxPdf [name=tickers]').fill('TEST-A')
    page.locator('#inboxPdf [name=confirmed]').check()
    page.get_by_role('button',name='Add this PDF as research',exact=True).click()
    expect(modal).to_contain_text('Get fresh data')
    reports=app['api']('/api/state')['research']
    assert len(reports)==1 and reports[0]['tickers']=='TEST-A' and reports[0]['report_date']==''
    assert originals=={p.name:p.read_bytes() for p in folder.iterdir()}


@pytest.mark.parametrize('app',[False],indirect=True)
def test_guided_checklist_updates_when_download_arrives_and_copies_scoped_instructions(browser_page,app,tmp_path):
    from test_merrill import FIXTURES
    folder=tmp_path/'guided-watch';folder.mkdir()
    app['api']('/api/inbox/settings',{'folder':str(folder)})
    page=browser_page;page.reload()
    page.clock.install()
    page.get_by_role('button',name='Get fresh data',exact=True).first.click()
    modal=page.locator('#modal')
    expect(modal.locator('[data-checklist-id="positions"]')).to_contain_text('To get')
    expect(page.get_by_role('button',name='Copy instructions for Claude · Merrill research',exact=True)).to_be_visible()
    page.get_by_role('button',name='Copy instructions for Claude · Merrill exports',exact=True).click()
    prompt=page.get_by_role('textbox',name='Download instructions')
    expect(prompt).to_contain_text('https://olui2.fs.ml.com/TFPDownloads/TFPDownloads.aspx')
    expect(prompt).to_contain_text('Never log in')
    (folder/'new-download.csv').write_bytes((FIXTURES/'holdings.csv').read_bytes())
    page.clock.fast_forward(30001)
    expect(modal.locator('[data-checklist-id="positions"]')).to_contain_text('Received ✓')
    expect(modal.locator('[data-checklist-id="lots"]')).to_contain_text('To get')
    page.get_by_role('button',name='Copy instructions for Claude · Merrill exports',exact=True).click()
    expect(prompt).not_to_contain_text('Get: positions')
    expect(prompt).to_contain_text('Get: lots')
    assert not app['api']('/api/state')['portfolio']['holdings'], 'A received file has not been imported yet'


def test_brief_explains_the_result_and_remembers_its_own_choices(browser_page,app):
    page=browser_page
    page.goto(app['url']+'/#view=ticker&ticker=MSFT&tab=brief')
    content=page.locator('#tickerContent')
    expect(content).to_contain_text('A brief is a saved explanation of the business')
    expect(content).to_contain_text('choose sources and an AI agent in the next window')
    before=len(app['api']('/api/state')['jobs'])
    content.get_by_role('button',name='Choose sources & create brief',exact=True).click()
    expect(page.locator('#modal')).to_contain_text('One AI agent')
    expect(page.locator('#modal')).to_contain_text('After you click Start brief')
    assert len(app['api']('/api/state')['jobs'])==before
    page.get_by_text('Customize',exact=True).click()
    page.get_by_role('button',name='Choose brief model',exact=True).click()
    panel=page.locator('#workflowModel')
    panel.get_by_role('radio').filter(has_text='Test quick').click()
    panel.get_by_role('button',name='low',exact=True).click()
    page.get_by_role('button',name='Choose brief model',exact=True).click()
    page.locator('#workflowForm [name=web]').uncheck()
    expect(page.locator('#workflowDefaultsSummary')).to_contain_text('test-quick · low')
    page.get_by_role('button',name='Start brief',exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    page.goto(app['url']+'/#view=ticker&ticker=MSFT&tab=brief');page.reload()
    expect(content.get_by_role('button',name='Edit brief',exact=True)).to_be_visible()
    content.get_by_role('button',name='Update with agent',exact=True).click()
    expect(page.locator('#workflowDefaultsSummary')).to_contain_text('test-quick · low')
    expect(page.locator('#workflowForm [name=web]')).not_to_be_checked()
    assert app['api']('/api/state')['review_defaults']['web'] is False


def test_overview_uses_saved_fact_columns_and_one_actionable_sector_notice(browser_page,app):
    from holdview.store import markdown_record,now
    snapshot=app['store'].snapshot()['id']
    facts={}
    ranked=[]
    for ticker in ['NVDA','MSFT']:
        row=[]
        for field,value,display in [('weight_total','1.23','1.23'),('gain','-123.45','-123.45'),('missing_data','sector','sector')]:
            fact={'ticker':ticker,'field':field,'value':value,'display':display,'label':'Raw internal label'}
            facts[ticker+':'+field]=fact;row.append(fact)
        ranked.append({'ticker':ticker,'facts':row,'reason_tags':['missing_data','unrealized_loss']})
    app['store'].write('reviews/overview-layout.md',markdown_record({'kind':'overview','created':now(),'snapshot':snapshot,'facts':facts,'ranked':ranked},'Synthetic overview'))
    page=browser_page
    source_state=app['api']('/api/state')
    source_state['setup']['sec_ready']=False
    page.route('**/api/state',lambda route:route.fulfill(json=source_state))
    page.reload()
    page.get_by_text('Portfolio overview & session selection',exact=True).click()
    table=page.locator('.overview-table')
    expect(table).to_be_visible()
    expect(table.locator('th')).to_contain_text(['Holding','% of portfolio','Unrealized gain / loss','Why review'])
    expect(table).to_contain_text('1.23%')
    expect(table).to_contain_text('−$123.45')
    expect(table).not_to_contain_text('Unavailable data: sector')
    expect(page.locator('.overview-gaps')).to_contain_text('Sector unknown · 2 holdings')
    before=app['api']('/api/state')['portfolio']['session']
    page.locator('.overview-gaps').get_by_role('button',name='Fetch SEC sectors',exact=True).click()
    expect(page.locator('#modal')).to_contain_text('contact email')
    assert app['api']('/api/state')['portfolio']['session']==before


def test_confirming_the_right_pdf_enables_only_the_requested_review_passes(browser_page,app):
    import io
    from pypdf import PdfWriter
    from holdview.demo import sample_pdf
    from holdview.research import upload_pdf
    from holdview.store import markdown_record,now
    from holdview.evidence_requests import ingest_requests
    from test_evidence_requests import emit,suggestion
    store=app['store']
    body='## Decision summary\n\nFunding is disputed, so this remains a close choice.\n\n## Independent agent passes\n\n### Bull\n\nThe original bull view.\n\n### Bear\n\nThe original bear view.\n\n### Risk\n\nThe original risk view.'
    original='reviews/review-NVDA-source-test.md'
    store.write(original,markdown_record({'kind':'review','ticker':'NVDA','created':now(),'snapshot':store.snapshot()['id'],'decision_contexts':[{'ticker':'NVDA','close_call':True,'disagreement':True,'basis':'Funding is disputed, so this remains a close choice.'}]},body))
    original_bytes=store.path(original).read_bytes()
    _,requests,_=ingest_requests(store,emit([suggestion(source='merrill_research',need='The CFRA stock report',affects=['bear'],match={'provider':'CFRA'})]),requested_by=original)
    source_rows=[]
    for provider in ['Morningstar','CFRA']:
        writer=PdfWriter(clone_from=io.BytesIO(sample_pdf()));writer.add_metadata({'/Title':provider})
        output=io.BytesIO();writer.write(output)
        report=upload_pdf(store,'NVDA '+provider+'.pdf',output.getvalue(),store.today().isoformat(),tickers='NVDA')
        source_rows.append((report,provider))
    indexed=store.rows('research/index.csv')
    for report,provider in source_rows:
        next(r for r in indexed if r['path']==report['path'])['provider']=provider
    store.put_rows('research/index.csv',indexed,list(dict.fromkeys(k for r in indexed for k in r)))
    page=browser_page
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=review');page.reload()
    expect(page.locator('#tickerContent .review-view')).to_be_visible()
    card=page.locator('[data-request-id="'+requests[0]['id']+'"]')
    expect(card).to_have_count(1)
    if not card.is_visible():
        page.locator('.review-document-coverage > summary').click()
    if not card.is_visible():
        page.get_by_role('region',name='Evidence requests',exact=True).locator('summary').filter(has_text='More').click()
    expect(card.get_by_role('button',name='Find or add document',exact=True)).to_be_visible()
    card.get_by_role('button',name=re.compile('Close call')).click()
    expect(page.locator('#modal')).to_contain_text('not a confidence score')
    page.get_by_role('button',name='Close dialog',exact=True).click()
    card.get_by_role('button',name='Use saved PDF',exact=True).click()
    form=page.locator('#matchEvidence')
    expect(form).to_contain_text('Provider: CFRA')
    form.locator('[name=path]').select_option(source_rows[0][0]['path'])
    form.locator('[name=confirmed]').check()
    form.get_by_role('button',name='Use this source',exact=True).click()
    expect(form).to_contain_text('requested research provider')
    form.locator('[name=path]').select_option(source_rows[1][0]['path'])
    expect(form.locator('[name=confirmed]')).not_to_be_checked()
    form.locator('[name=confirmed]').check()
    form.get_by_role('button',name='Use this source',exact=True).click()
    expect(page.locator('#modal')).not_to_be_visible()
    expect(card).to_contain_text('Matching source data available')
    if not card.is_visible():
        page.locator('.review-document-coverage > summary').click()
    if not card.is_visible():
        page.get_by_role('region',name='Evidence requests',exact=True).locator('summary').filter(has_text='More').click()
    card.get_by_role('button',name='Re-run affected passes',exact=True).click()
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready',timeout=15000)
    job=app['api']('/api/state')['jobs'][-1]
    assert {m['role'] for m in job['models']}=={'bear','synthesis'}
    assert set(job['retained_contexts'])=={'bull','risk'}
    assert any(a['path']==source_rows[1][0]['path'] for a in job['provenance']['attachments'])
    assert store.path(original).read_bytes()==original_bytes


@pytest.mark.parametrize('app',[False],indirect=True)
def test_inbox_pdf_confirmation_can_fulfill_a_specific_request(browser_page,app,tmp_path):
    import json
    from holdview.demo import sample_pdf
    from holdview.evidence_requests import ingest_requests
    from test_evidence_requests import emit,suggestion
    # Direct fixture writes must follow startup jobs that reconcile the request file.
    browser_page.wait_for_load_state("networkidle")
    folder=tmp_path/'reports';folder.mkdir()
    pdf=folder/'NVDA-CFRA.pdf';pdf.write_bytes(sample_pdf())
    app['api']('/api/inbox/settings',{'folder':str(folder)})
    _,rows,_=ingest_requests(app['store'],emit([suggestion(source='merrill_research',need='CFRA research for NVDA',match={'provider':'CFRA'})]))
    page=browser_page;page.reload()
    page.locator("#appShell:not([inert])").wait_for(state="attached")
    expect(page.locator("#workspaceCacheStatus")).to_be_hidden()
    page.get_by_role('region',name='Downloads inbox').get_by_role('button',name='Review & import',exact=True).click()
    # The file name places it under NVDA (the stock the request is for); its details can still be edited.
    expect(page.locator('.inbox-group').filter(has_text='NVDA')).to_contain_text('stock matched from the file name')
    page.get_by_role('button',name='Edit details for NVDA-CFRA.pdf',exact=True).click()
    form=page.locator('#inboxPdf')
    form.locator('[name=tickers]').fill('NVDA')
    expect(form.locator('#pdfRequests')).to_contain_text('Provider: CFRA')
    check=form.locator('[name=fulfills]')
    expect(check).not_to_be_checked()
    form.locator('[name=report_date]').fill(app['store'].today().isoformat())
    check.check();form.locator('[name=confirmed]').check()
    form.get_by_role('button',name='Add this PDF as research',exact=True).click()
    expect(page.locator('#modalTitle')).to_have_text('Get fresh data')
    saved=json.loads(app['store'].path('evidence/requests.json').read_text())
    assert saved[rows[0]['id']]['status']=='fetched'
    assert app['api']('/api/state')['evidence_sources'][0]['ticker']=='NVDA'
    assert pdf.read_bytes()==sample_pdf()
