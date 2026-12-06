"""End-to-end Playwright coverage for workflow modal UX and direct .mhtml/.html uploads."""
from email.message import EmailMessage
import re

import pytest
from playwright.sync_api import expect

from holdview.demo import sample_pdf
from holdview.research import upload_pdf

pytestmark = pytest.mark.e2e_browser


def test_brief_filters_other_tickers_and_uploads_mhtml_directly(browser_page, app, tmp_path):
    store = app["store"]
    upload_pdf(store, "ORCL - Investor Day CFO presentation.pdf", sample_pdf() + b"\n% ORCL\n", tickers="ORCL")
    upload_pdf(store, "Generic report.pdf", sample_pdf() + b"\n% Generic\n")

    page = browser_page
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

    page.goto(app["url"] + "/#view=ticker&ticker=MSFT&tab=brief")
    page.reload()
    page.locator("#tickerContent").get_by_role("button", name="Choose sources & create brief", exact=True).click()

    modal = page.locator("#modal")
    expect(modal).not_to_contain_text("desktop assistant")
    expect(page.locator("#wfPdfSection .wf-source-head-text")).to_contain_text("Sources for MSFT")
    expect(page.locator("#wfPdfSection .wf-source-head-text")).to_contain_text("No saved PDFs tagged MSFT yet")

    # Unrelated ORCL & generic PDFs must be collapsed, not dumped at top of MSFT sources
    other_details = page.locator("#wfPdfSection .wf-other-sources")
    expect(other_details).to_be_visible()
    assert other_details.get_attribute("open") is None
    expect(other_details).to_contain_text("ORCL")

    # Upload an .mhtml Stock Story archive directly inside the modal
    msg = EmailMessage()
    msg["Snapshot-Content-Location"] = "https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/MSFT/0"
    msg.set_content("<html><title>MSFT Stock Story</title><body><h1>MSFT Stock Story</h1><p>Azure demand steady.</p></body></html>", subtype="html")
    mhtml_file = tmp_path / "msft-story.mhtml"
    mhtml_file.write_bytes(msg.as_bytes())

    page.locator(".web-capture-file-input").set_input_files(mhtml_file)
    web_checkbox = page.locator(".source-preparation input[type=checkbox]")
    expect(web_checkbox).to_have_count(1, timeout=10000)
    expect(web_checkbox).to_be_checked()
    expect(page.locator(".source-preparation")).to_contain_text("MSFT · Merrill Stock Story")

    # Mobile viewport check (no horizontal overflow)
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert not errors


def test_review_quick_mode_presets_and_agent_buttons(browser_page, app):
    page = browser_page
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)

    page.goto(app["url"] + "/#view=ticker&ticker=NVDA&tab=review")
    page.reload()
    page.get_by_role("button", name=re.compile(r"Run .*review"), exact=False).first.click()

    # Default review panel shows Bull, Bear, Risk role rows + Synthesis
    expect(page.locator(".wf-panel-roles")).to_be_visible()

    # Click 1-click Quick mode preset -> collapses Bull/Bear/Risk rows
    page.locator(".wf-preset-btn", has_text="Quick 1-agent check").click()
    expect(page.locator(".wf-panel-roles")).not_to_be_visible()

    # Click a 1-click agent button and verify it updates summary
    first_agent_pill = page.locator(".wf-role-table > .wf-role-row .wf-agent-pill").first
    first_agent_pill.click()
    expect(first_agent_pill).to_have_attribute("aria-pressed", "true")

    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/api/jobs")) as submitted:
        page.get_by_role("button", name="Start review", exact=True).click()
    payload = submitted.value.post_data_json
    assert payload["depth"] == "single"
    assert "roles" not in payload
    expect(page.locator(".research-run-state")).to_have_attribute("title","Research ready", timeout=15000)
    assert not errors


@pytest.mark.parametrize('kind', ['brief', 'review'])
def test_workflow_batches_pdfs_preserves_choices_and_continues_after_failure(browser_page, app, tmp_path, kind):
    store = app['store']
    kept_bytes = sample_pdf() + b'\n% existing selected source\n'
    kept = upload_pdf(store, 'Kept report.pdf', kept_bytes, tickers='MSFT')
    unchecked = upload_pdf(store, 'Unchecked report.pdf', sample_pdf() + b'\n% unchecked source\n', tickers='MSFT')
    files = []
    for name, raw in [('First.pdf', sample_pdf() + b'\n% first new\n'), ('Broken.pdf', b'not a PDF'),
                      ('Last.pdf', sample_pdf() + b'\n% last new\n'), ('Existing copy.pdf', kept_bytes)]:
        path = tmp_path / name
        path.write_bytes(raw)
        files.append(path)

    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=MSFT&tab=' + kind)
    page.reload()
    if kind == 'brief':
        page.locator('#tickerContent').get_by_role('button', name='Choose sources & create brief', exact=True).click()
    else:
        page.get_by_role('button', name=re.compile(r'Run .*review')).first.click()
    page.locator(f'#wfPdfSection input[value="{kept["path"]}"]').check()
    page.locator(f'#wfPdfSection input[value="{unchecked["path"]}"]').uncheck()
    pending = []
    def pause_first_upload(route):
        if not pending:
            pending.append(route)
        else:
            route.continue_()
    page.route('**/api/research/upload', pause_first_upload)
    with page.expect_file_chooser() as chooser:
        page.get_by_text('+ Upload PDFs', exact=True).click()
    assert chooser.value.is_multiple()
    with page.expect_request(lambda r: r.url.endswith('/api/research/upload')):
        chooser.value.set_files(files)
    expect(page.locator('.wf-pdf-upload-status')).to_contain_text('Uploading 1 of 4: First.pdf')
    expect(page.get_by_role('button', name='Start ' + kind, exact=True)).to_be_disabled()
    pending[0].continue_()
    expect(page.locator('.wf-pdf-upload-status')).to_contain_text('2 PDFs uploaded · 1 already in the library', timeout=15000)
    expect(page.locator('.wf-pdf-upload-errors')).to_contain_text('Broken.pdf:')
    expect(page.locator('#wfPdfSection input[name=pdf]:checked')).to_have_count(3)
    expect(page.locator(f'#wfPdfSection input[value="{kept["path"]}"]')).to_be_checked()
    expect(page.locator(f'#wfPdfSection input[value="{unchecked["path"]}"]')).not_to_be_checked()
    expect(page.get_by_role('button', name='Start ' + kind, exact=True)).to_be_enabled()
    assert len([r for r in store.rows('research/index.csv') if r['hash'] == kept['hash']]) == 1

    # A corrected file with the same name can be retried without losing the batch.
    files[1].write_bytes(sample_pdf() + b'\n% repaired new source\n')
    page.locator('.wf-pdf-upload-input').set_input_files(files[1])
    expect(page.locator('.wf-pdf-upload-status')).to_contain_text('1 PDF uploaded')
    expect(page.locator('.wf-pdf-upload-errors')).to_be_empty()
    expect(page.locator('#wfPdfSection input[name=pdf]:checked')).to_have_count(4)
    selected = page.locator('#wfPdfSection input[name=pdf]:checked').evaluate_all('(boxes) => boxes.map(box => box.value)')
    with page.expect_request(lambda r: r.method == 'POST' and r.url.endswith('/api/jobs')) as submitted:
        page.get_by_role('button', name='Start ' + kind, exact=True).click()
    assert submitted.value.post_data_json['ticker'] == 'MSFT'
    assert {a['path'] for a in submitted.value.post_data_json['attachments']} == set(selected)
    expect(page.locator('.research-run-state')).to_have_attribute('title','Research ready', timeout=15000)


def test_workflow_uploads_multiple_web_pages_without_collapsing_distinct_pages(browser_page, app, tmp_path):
    from holdview.web_capture import upload_web_capture
    old = upload_web_capture(app['store'], 'old.html', b'<title>Earlier note</title><p>Saved older source.</p>', ticker='MSFT')
    files = []
    for name, url, title in [
        ('fundamentals.mhtml', 'https://olui2.fs.ml.com/RIStocksUI/RIStocksFundamentals.aspx', 'Merrill Edge - MSFT - Fundamentals'),
        ('news.html', 'https://olui2.fs.ml.com/RIStocksUI/RIStocksNews.aspx', 'Merrill Edge - MSFT - News'),
        ('results.html', 'https://example.com/results', 'Company results'),
    ]:
        html = f'<link rel="canonical" href="{url}"><title>{title}</title><p>Stock Story</p><p>Saved results from this page.</p>'
        path = tmp_path / name
        if name.endswith('.mhtml'):
            message = EmailMessage()
            message['Snapshot-Content-Location'] = url
            message.set_content(html, subtype='html')
            path.write_bytes(message.as_bytes())
        else:
            path.write_text(html)
        files.append(path)
    broken = tmp_path / 'broken.html'
    broken.write_text('<script>no readable page</script>')
    files.insert(1, broken)
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=MSFT&tab=brief')
    page.reload()
    page.locator('#tickerContent').get_by_role('button', name='Choose sources & create brief', exact=True).click()
    page.locator(f'.source-preparation input[value="{old["context"]}"]').uncheck()
    pending = []
    def pause_first_upload(route):
        if not pending:
            pending.append(route)
        else:
            route.continue_()
    page.route('**/api/research/web/upload', pause_first_upload)
    with page.expect_file_chooser() as chooser:
        page.get_by_text('+ Upload .mhtml / .html', exact=True).click()
    assert chooser.value.is_multiple()
    with page.expect_request(lambda r: r.url.endswith('/api/research/web/upload')):
        chooser.value.set_files(files)
    expect(page.locator('.web-capture-status')).to_contain_text('Importing 1 of 4')
    expect(page.get_by_role('button', name='Start brief', exact=True)).to_be_disabled()
    pending[0].continue_()
    expect(page.locator('.web-capture-status')).to_contain_text('3 pages imported', timeout=15000)
    expect(page.locator('.web-capture-errors')).to_contain_text('broken.html:')
    sources = page.locator('.source-preparation')
    expect(sources).to_contain_text('MSFT · Merrill Fundamentals')
    expect(sources).to_contain_text('MSFT · Merrill Edge - MSFT - News')
    expect(sources).to_contain_text('MSFT · Company results')
    expect(sources.locator('input[name=pdf]')).to_have_count(4)
    expect(sources.locator('input[name=pdf]:checked')).to_have_count(3)
    expect(sources.locator(f'input[value="{old["context"]}"]')).not_to_be_checked()
    expect(page.get_by_role('button', name='Start brief', exact=True)).to_be_enabled()
    page.locator('.web-capture-file-input').set_input_files(files[0])
    expect(page.locator('.web-capture-status')).to_contain_text('1 already saved')
    expect(page.locator('.web-capture-errors')).to_be_empty()
    expect(sources.locator('input[name=pdf]')).to_have_count(4)
    expect(sources.locator('input[name=pdf]:checked')).to_have_count(3)


def test_brief_start_preparation_and_rejection_stay_visible_beside_start_button(browser_page, app):
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=MSFT&tab=brief')
    page.reload()
    page.locator('#tickerContent').get_by_role('button', name='Choose sources & create brief', exact=True).click()
    page.set_viewport_size({'width': 390, 'height': 844})
    pending = []
    page.route('**/api/jobs', lambda route: pending.append(route))
    with page.expect_request(lambda r: r.url.endswith('/api/jobs')):
        page.get_by_role('button', name='Start brief', exact=True).click()
    expect(page.locator('.wf-submit-status')).to_contain_text('Preparing your selected sources')
    expect(page.get_by_role('button', name='Preparing brief…', exact=True)).to_be_disabled()
    assert pending[0].request.post_data_json['ticker'] == 'MSFT'
    pending[0].fulfill(status=400, json={'error': 'Context exceeds 240,000 characters. Attach selected pages or passages instead.'})
    feedback = page.locator('.workflow-footer [role=alert]')
    expect(feedback).to_contain_text('Brief didn’t start')
    expect(feedback).to_contain_text('Uncheck one or more sources, then try again')
    expect(page.get_by_role('button', name='Start brief', exact=True)).to_be_enabled()
    expect(page.locator('#modal')).to_be_visible()
    expect(page.locator('#workflowForm input[name=ticker]')).to_have_value('MSFT')
    box = feedback.bounding_box()
    assert box['y'] >= 0 and box['y'] + box['height'] <= 844
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_quick_pick_ticker_updates_sources_footer_preview_href_and_flush_sticky_footer(browser_page, app):
    store = app['store']
    upload_pdf(store, 'NVDA - Quarterly report.pdf', sample_pdf() + b'\n% NVDA\n', tickers='NVDA')
    page = browser_page
    page.goto(app['url'] + '/#view=home')
    page.locator('#appShell:not([inert])').wait_for()
    page.get_by_role('button', name='+ Start', exact=True).click()
    page.get_by_role('button', name='Holding review', exact=True).click()

    expect(page.locator('#wfFooterSummary')).to_contain_text('Pick ticker')
    page.locator('#workflowForm [data-pick-ticker="NVDA"]').click()
    expect(page.locator('#wfPdfSection .wf-source-head-text')).to_contain_text('Sources for NVDA')
    expect(page.locator('#wfFooterSummary')).to_contain_text('NVDA')
    expect(page.locator('.source-preparation')).to_contain_text('Saved web sources for NVDA')

    preview = page.locator('#wfPdfSection a', has_text='Preview').first
    expect(preview).to_have_attribute('href', re.compile(r'^/api/file\?path='))

    page.locator('.wf-preset-btn', has_text='Adversarial check').click()
    expect(page.locator('#wfFooterSummary')).to_contain_text('Panel (')

    # Sticky workflow footer must sit flush at the bottom of the scrolling modal body.
    page.locator('.modal-body').evaluate('(el) => { el.scrollTop = 60; }')
    gap = page.evaluate('''() => {
      const body = document.querySelector('#modalBody').getBoundingClientRect();
      const foot = document.querySelector('.workflow-footer').getBoundingClientRect();
      return Math.abs(body.bottom - foot.bottom);
    }''')
    assert gap <= 2
