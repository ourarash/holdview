from copy import deepcopy
from datetime import datetime, timezone
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


@pytest.fixture
def collection_routes(browser_page, app):
    page = browser_page
    batch = {'status': 'idle', 'id': '', 'results': [], 'events': []}
    calls = []
    def payload():
        return {**app['api']('/api/collect/merrill/status'), **deepcopy(batch)}
    def start(route):
        data = route.request.post_data_json
        calls.append(data)
        phase = f"Scrolling through {data['tickers'][0]} and waiting for all chapters and report links to load"
        batch.update(id='synthetic-collection', status='running', tickers=data['tickers'],
            capture_story=data['capture_story'], completed=0, total=len(data['tickers']),
            current_ticker=data['tickers'][0], phase=phase,
            events=[{'id':'request', 'role':'user', 'kind':'message', 'text':data['prompt']},
                    {'id':'scroll', 'role':'assistant', 'kind':'activity', 'text':phase}])
        route.fulfill(json=payload())
    def stop(route):
        batch.update(status='stopping', phase='Stopping the active browser step')
        route.fulfill(json=payload())
        batch.update(status='stopped', phase='', finished='synthetic-stop')
    def resume(route):
        batch.update(status='running', phase='Retrying unfinished stock', finished='')
        route.fulfill(json=payload())
    def state(route):
        response = route.fetch()
        data = response.json()
        data['merrill_batch'].update(deepcopy(batch))
        route.fulfill(response=response, json=data)
    page.route('**/api/collect/merrill', start)
    page.route('**/api/collect/merrill/status', lambda route: route.fulfill(json=payload()))
    page.route('**/api/collect/merrill/stop', stop)
    page.route('**/api/collect/merrill/resume', resume)
    page.route('**/api/state', state)
    yield batch, calls


def draft_nvda(page):
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('combobox', name='Research area').select_option('sources')
    page.get_by_role('button', name='Collect Merrill research…', exact=True).click()
    dialog = page.get_by_role('dialog', name='Collect Merrill research', exact=True)
    expect(dialog.locator('input[name=merrillTicker]:checked')).not_to_have_count(0)
    dialog.get_by_role('button', name='Clear', exact=True).click()
    expect(dialog.get_by_role('button', name='Draft in chat →')).to_be_disabled()
    dialog.locator('input[name=merrillTicker][value=NVDA]').check()
    dialog.get_by_role('button', name='Draft in chat →').click()
    return page.get_by_role('region', name='Merrill collection chat')


def test_picker_drafts_without_starting_then_chat_can_stop_continue_and_answer(browser_page, collection_routes):
    page = browser_page
    batch, calls = collection_routes
    chat = draft_nvda(page)
    expect(chat).to_be_visible()
    request = chat.locator('.merrill-request')
    expect(request).to_contain_text('NVDA')
    expect(request).to_contain_text('Stock Story')
    expect(chat.get_by_role('textbox', name='Message collection')).to_be_disabled()
    assert calls == [], 'Preparing a draft must not start a broker collection'
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('log')).to_contain_text('Scrolling through NVDA')
    assert calls[0]['tickers'] == ['NVDA'] and calls[0]['capture_story'] is True
    expect(chat.get_by_role('button', name='New collection', exact=True)).to_have_count(0)
    page.get_by_role('button', name='Stop collection', exact=True).click()
    expect(chat.get_by_role('button', name='Continue collection')).to_be_visible(timeout=10000)
    chat.get_by_role('button', name='Continue collection').click()
    expect(chat.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    chat.get_by_role('textbox', name='Message collection').fill('What has been saved so far?')
    chat.get_by_role('button', name='Queue', exact=True).click()
    expect(chat.locator('.merrill-queued')).to_contain_text('What has been saved so far?')
    chat.locator('.merrill-queued').get_by_role('button', name='Send now').click()
    expect(chat.get_by_role('log')).to_contain_text('Review concentration against your policy', timeout=15000)
    expect(chat.locator('.merrill-queued')).to_have_count(0)
    assert batch['status'] == 'stopped'
    # Thread remains inspectable after changing tabs and reloading the app.
    page.get_by_role('tab', name='Claude', exact=True).click()
    expect(chat).to_be_hidden()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    expect(chat.get_by_role('log')).to_contain_text('What has been saved so far?')
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    expect(chat.get_by_role('log')).to_contain_text('What has been saved so far?')


def test_picker_supports_custom_tickers_pdf_only_and_mobile_layout(browser_page, collection_routes, tmp_path):
    page = browser_page
    _, calls = collection_routes
    page.set_viewport_size({'width': 390, 'height': 844})
    page.get_by_role('button', name='Toggle files', exact=True).click()
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('combobox', name='Research area').select_option('sources')
    page.get_by_role('button', name='Collect Merrill research…', exact=True).click()
    dialog = page.get_by_role('dialog', name='Collect Merrill research', exact=True)
    dialog.get_by_role('button', name='Clear', exact=True).click()
    dialog.get_by_role('textbox').fill('nclh, orcl')
    dialog.get_by_role('textbox').press('Enter')
    expect(dialog.locator('[data-selected-count]')).to_have_text('2')
    expect(dialog.get_by_role('button', name='Remove NCLH', exact=True)).to_be_visible()
    dialog.get_by_role('button', name='Remove ORCL', exact=True).click()
    expect(dialog.locator('[data-selected-count]')).to_have_text('1')
    dialog.get_by_role('textbox').fill('ORCL')
    dialog.get_by_role('button', name='Add ticker', exact=True).click()
    expect(dialog.locator('[data-selected-count]')).to_have_text('2')
    assert calls == []
    dialog.locator('input[name=captureStory]').uncheck()
    action_box = dialog.get_by_role('button', name='Draft in chat →').bounding_box()
    dialog_box = dialog.bounding_box()
    assert action_box['y'] + action_box['height'] <= dialog_box['y'] + dialog_box['height']
    page.screenshot(path=str(tmp_path / 'merrill-picker.png'))
    assert dialog.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    dialog.get_by_role('button', name='Draft in chat →').click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    expect(chat.locator('.merrill-request')).to_contain_text('NCLH, ORCL')
    expect(chat.locator('.merrill-request')).not_to_contain_text('Stock Story')
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    assert calls[0]['tickers'] == ['NCLH', 'ORCL']
    assert calls[0]['capture_story'] is False
    assert chat.evaluate('(el) => el.scrollWidth <= el.clientWidth')


def test_reload_reconnects_to_active_collection_and_stop_preserves_queued_drafts(browser_page, collection_routes):
    page = browser_page
    batch, calls = collection_routes
    chat = draft_nvda(page)
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    batch['events'].append({'id':'late-progress', 'role':'assistant', 'kind':'activity', 'text':'Downloading NVDA · Morningstar PDF'})
    expect(chat.get_by_role('log')).to_contain_text('Downloading NVDA · Morningstar PDF')
    chat.get_by_role('textbox').fill('Explain the collection results')
    chat.get_by_role('button', name='Queue', exact=True).click()
    chat.get_by_role('button', name='Stop', exact=True).click()
    expect(chat.get_by_role('button', name='Continue collection')).to_be_visible()
    expect(chat.locator('.merrill-queued')).to_contain_text('Paused draft')
    assert len(calls) == 1
    page.get_by_role('button', name='Collect Merrill research…', exact=True).click()
    page.get_by_role('dialog', name='Collect Merrill research', exact=True).get_by_role('button', name='Draft in chat →').click()
    expect(chat.locator('.merrill-queued')).to_have_count(0)
    chat.get_by_role('button', name='Back to chat', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    expect(chat.locator('.merrill-queued')).to_contain_text('Explain the collection results')
    expect(chat.locator('.merrill-queued')).to_contain_text('Paused draft')


@pytest.mark.parametrize('ticker,width', [('NVDA', 1440), ('ORCL', 390)])
def test_ticker_shortcut_overrides_previous_selection_and_keeps_stock_open(browser_page, app, collection_routes, ticker, width):
    page = browser_page
    _, calls = collection_routes
    # Leave a multi-stock draft open before entering a stock page. The shortcut
    # must replace this selection, rather than accidentally including it.
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('combobox', name='Research area').select_option('sources')
    page.get_by_role('button', name='Collect Merrill research…', exact=True).click()
    dialog = page.get_by_role('dialog', name='Collect Merrill research', exact=True)
    expect(dialog).to_be_visible()
    assert dialog.locator('input[name=merrillTicker]:checked').count() > 1
    dialog.get_by_role('button', name='Draft in chat →').click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    chat.get_by_role('button', name='Back to chat', exact=True).click()
    page.get_by_role('button', name='Close agents', exact=True).click()

    page.set_viewport_size({'width': width, 'height': 900})
    page.goto(app['url'] + f'/#view=ticker&ticker={ticker}&tab=brief')
    expect(page.locator('.ticker-title-line h1')).to_have_text(ticker)
    page.get_by_label('More ticker actions', exact=True).click()
    shortcut = page.locator('.ticker-actions').get_by_role('button', name='Get Merrill reports', exact=True)
    expect(shortcut).to_be_visible()
    assert page.locator('body').evaluate('(el) => el.scrollWidth <= innerWidth + 1')
    shortcut.click()
    expect(page.locator('.ticker-more')).not_to_have_attribute('open', '')
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_count(1)
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_value(ticker)
    expect(dialog.locator('.merrill-picker-summary')).to_contain_text(f'Opened from {ticker}')
    assert calls == []
    dialog.get_by_role('button', name='Draft in chat →').click()
    expect(chat.locator('.merrill-request')).to_contain_text(ticker)
    expect(page.locator('.ticker-title-line h1')).to_have_text(ticker)
    assert calls == []
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('log')).to_contain_text(f'Scrolling through {ticker}')
    assert calls[0]['tickers'] == [ticker]
    expect(page).to_have_url(re.compile(rf'view=ticker&ticker={ticker}&tab=brief'))


def test_ticker_and_picker_show_historical_success_separately_from_newer_failure(browser_page, app, collection_routes):
    from test_merrill_history import receipt
    page = browser_page
    page.clock.install(time=datetime(2026, 12, 11, 18, tzinfo=timezone.utc))
    path = receipt(app['store'], finished='2026-12-11T16:00:00+00:00')
    receipt(app['store'], finished='2026-12-11T17:00:00+00:00', status='partial')
    assert app['api']('/api/collect/merrill/status')['history']['NVDA']['last_success']['run'] == path
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    page.reload()
    freshness = page.locator('[data-merrill-freshness]')
    expect(freshness).to_contain_text('Last success: 2 hours ago')
    expect(freshness).to_contain_text('PDFs + Stock Story')
    expect(freshness).to_contain_text('Latest attempt incomplete')
    expect(freshness.locator('time')).to_have_attribute('datetime', '2026-12-11T16:00:00.000000+00:00')
    page.get_by_label('More ticker actions', exact=True).click()
    page.get_by_role('button', name='Get Merrill reports', exact=True).click()
    history = page.get_by_label('Selected stock collection history', exact=True)
    expect(history).to_contain_text('Last success:')
    expect(history).to_contain_text('8:00 AM')
    expect(history).to_contain_text('PST')
    expect(history).to_contain_text('Latest attempt incomplete')
    # A CLI collection finishes after this page was loaded. Reopening the
    # picker must fetch it instead of reusing the page's older history.
    receipt(app['store'], finished='2026-12-11T18:00:00+00:00')
    page.get_by_role('button', name='Close dialog', exact=True).click()
    page.get_by_label('More ticker actions', exact=True).click()
    page.get_by_role('button', name='Get Merrill reports', exact=True).click()
    expect(history).to_contain_text('10:00 AM')
    expect(freshness).to_contain_text('just now')
    expect(history).not_to_contain_text('Latest attempt incomplete')


def test_skip_collected_today_respects_stock_story_scope_and_portfolio_timezone(browser_page, app, collection_routes, tmp_path):
    from test_merrill_history import receipt
    page = browser_page
    # Same UTC date, different portfolio-local dates on either side of midnight.
    page.clock.install(time=datetime(2026, 12, 11, 9, 30, tzinfo=timezone.utc))
    receipt(app['store'], ticker='NVDA', finished='2026-12-11T07:45:00+00:00')
    receipt(app['store'], ticker='MSFT', finished='2026-12-11T09:15:00+00:00', include_story=False)
    receipt(app['store'], ticker='ORCL', finished='2026-12-11T08:30:00+00:00')
    page.reload()
    page.set_viewport_size({'width':390, 'height':844})
    page.get_by_role('button', name='Toggle files', exact=True).click()
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('combobox', name='Research area').select_option('sources')
    page.get_by_role('button', name='Collect Merrill research…', exact=True).click()
    dialog = page.get_by_role('dialog', name='Collect Merrill research', exact=True)
    dialog.get_by_role('textbox').fill('ORCL')
    dialog.get_by_role('button', name='Add ticker', exact=True).click()
    expect(dialog.locator('[data-skip-collected]')).to_have_text('Skip collected today (1)')
    dialog.locator('[data-skip-collected]').click()
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_count(2)
    expect(dialog.locator('input[name=merrillTicker][value=ORCL]')).not_to_be_checked()
    expect(dialog.locator('[data-skip-collected]')).to_be_disabled()
    dialog.locator('input[name=captureStory]').uncheck()
    expect(dialog.locator('[data-skip-collected]')).to_have_text('Skip collected today (1)')
    dialog.locator('[data-skip-collected]').click()
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_count(1)
    expect(dialog.locator('input[name=merrillTicker][value=NVDA]')).to_be_checked()
    action = dialog.get_by_role('button', name='Draft in chat →').bounding_box()
    box = dialog.bounding_box()
    assert action['y'] + action['height'] <= box['y'] + box['height']
    assert dialog.evaluate('(el) => el.scrollWidth <= el.clientWidth')
    page.screenshot(path=str(tmp_path / 'merrill-freshness-picker.png'))


def test_success_freshness_updates_live_without_replacing_the_stock_document(browser_page, app, collection_routes):
    from test_merrill_history import receipt
    page = browser_page
    batch, _ = collection_routes
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    expect(page.locator('[data-merrill-freshness]')).to_contain_text('No successful collection recorded')
    page.get_by_label('More ticker actions', exact=True).click()
    page.get_by_role('button', name='Get Merrill reports', exact=True).click()
    page.get_by_role('button', name='Draft in chat →').click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    page.locator('#tickerContent').evaluate('(el) => {el.dataset.retained = "yes";}')
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    receipt(app['store'])
    expect(page.locator('[data-merrill-freshness]')).to_contain_text('Last success:', timeout=10000)
    expect(page.locator('#tickerContent')).to_have_attribute('data-retained', 'yes')
    assert batch['status'] == 'running'


def test_ticker_files_tab_runs_merrill_for_that_ticker_and_supports_mhtml(browser_page, app, collection_routes, tmp_path):
    from email.message import EmailMessage
    page = browser_page
    _, calls = collection_routes
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=files')
    expect(page.get_by_role('heading', name='Files for NVDA', exact=True)).to_be_visible()

    # Run Merrill workflow directly on NVDA only from the Files tab.
    page.locator('#tickerContent').get_by_role('button', name='Collect Merrill research…', exact=True).click()
    dialog = page.get_by_role('dialog', name='Collect Merrill research', exact=True)
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_count(1)
    expect(dialog.locator('input[name=merrillTicker]:checked')).to_have_value('NVDA')
    dialog.get_by_role('button', name='Draft in chat →').click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('log')).to_contain_text('Scrolling through NVDA')
    assert calls[0]['tickers'] == ['NVDA']
    expect(page).to_have_url(re.compile(r'view=ticker&ticker=NVDA&tab=files'))

    # Upload an .mhtml capture directly from NVDA -> Files and verify .mhtml row actions.
    mhtml_file = tmp_path / 'nvda-story.mhtml'
    msg = EmailMessage()
    msg['Snapshot-Content-Location'] = 'https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/NVDA/0'
    msg.set_content('<html><title>NVDA - Merrill Stock Story</title><body><h1>NVDA</h1><p>Synthetic story text.</p></body></html>', subtype='html')
    mhtml_file.write_bytes(msg.as_bytes())

    expect(page.locator('#tickerContent').get_by_role('button', name='Upload files', exact=True)).to_be_visible()
    page.locator('input[name="ticker-add-files"]').set_input_files(mhtml_file)
    expect(page.locator('#tickerContent')).to_contain_text('MHTML')
    expect(page.locator('#tickerContent .file-original').first).to_have_attribute('aria-label', 'Open in tab')
    page.locator('#tickerContent .file-open').filter(has_text='Merrill Stock Story').first.click()
    expect(page.locator('#modalBody')).to_contain_text('Synthetic story text.')
    page.keyboard.press('Escape')
    expect(page.locator('#modalBody')).not_to_be_visible()
    expect(page).to_have_url(re.compile(r'view=ticker&ticker=NVDA&tab=files'))

    # General Research library link remains available when needed.
    page.locator('#tickerContent').get_by_role('button', name='Manage all research', exact=True).click()
    expect(page.get_by_role('combobox', name='Research area', exact=True)).to_have_value('sources')


def test_collection_activity_shows_each_stock_as_a_checklist(browser_page, collection_routes):
    page = browser_page
    batch, _ = collection_routes
    chat = draft_nvda(page)
    chat.get_by_role('button', name='Start collection', exact=True).click()
    expect(chat.get_by_role('button', name='Stop', exact=True)).to_be_visible()
    lines = ['Starting NCLH', 'Opening NCLH Stock Story in Chrome', 'Downloading NCLH · BofA PDF',
             'NCLH · BofA: already saved', 'Downloading NCLH · CFRA PDF', 'NCLH · CFRA: imported',
             'NCLH: completed · 1 imported · 1 cached', 'Starting NVDA', 'Downloading NVDA · Morningstar PDF']
    batch['events'] += [{'id':f'step-{i}', 'at':f'2099-01-01T00:00:{i:02d}Z', 'role':'assistant', 'kind':'activity', 'text':text}
                        for i, text in enumerate(lines)]
    batch['current_ticker'] = 'NVDA'
    done = chat.locator('.merrill-run[data-run-ticker="NCLH"]')
    expect(done.locator('.merrill-run-badge')).to_have_text('Done')
    expect(done.locator('header small')).to_have_text('1 new · 1 already saved')
    expect(done.locator('.merrill-step.is-saved')).to_contain_text('BofA report')
    expect(done.locator('.merrill-step.is-new')).to_contain_text('New report imported')
    live = chat.locator('.merrill-run[data-run-ticker="NVDA"]')
    expect(live.locator('.merrill-run-badge')).to_have_text('Working')
    expect(live.locator('[aria-current="step"]')).to_contain_text('Morningstar report')
    expect(live.locator('[aria-current="step"]')).to_contain_text('Downloading PDF…')
    expect(chat.locator('[aria-current="step"]')).to_have_count(1)


def test_login_needed_offers_one_step_at_a_time_and_does_not_repeat_the_error_in_results(browser_page, collection_routes):
    page = browser_page
    batch, _ = collection_routes
    message = 'The Merrill Chrome window is not open. Click Open Chrome, sign in to Merrill there, then click Continue collection.'
    batch.update(id='synthetic-collection', status='login_required', tickers=['NVDA', 'ORCL'], error=message,
                 completed=1, total=2, current_ticker='NVDA', phase='', finished='synthetic-finish',
                 events=[{'id':'request', 'role':'user', 'kind':'message', 'text':'Collect Merrill research for NVDA.'},
                         {'id':'login', 'role':'assistant', 'kind':'message', 'text':message}],
                 results=[{'ticker':'NVDA', 'status':'login_required', 'imported':0, 'unchanged':0, 'error':message,
                           'reports':[], 'missing':[]},
                          {'ticker':'ORCL', 'status':'partial', 'imported':1, 'unchanged':0, 'error':'',
                           'reports':[], 'missing':['CFRA']}])
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    # The request reads as a request to the collector, not a chat message.
    expect(chat.locator('.merrill-request')).to_contain_text('NVDA')
    # The step waits in one amber card, one button at a time; the footer holds no copy of it.
    action = chat.get_by_role('group', name='Action needed')
    expect(action).to_contain_text('sign in to Merrill')
    expect(action.get_by_role('button')).to_have_text('Open Chrome')
    expect(chat.locator('.merrill-task-controls').get_by_role('button')).to_have_count(0)
    page.route('**/api/collect/merrill/browser', lambda route: route.fulfill(json={'status': 'opened'}))
    action.get_by_role('button', name='Open Chrome').click()
    expect(action.get_by_role('button')).to_have_text('Continue collection')
    results = chat.locator('.merrill-results')
    # The stopping error appears once, in the action card, not again under the stock.
    expect(results).not_to_contain_text('Click Open Chrome')
    expect(results.locator('.merrill-result-row')).to_contain_text('NVDA')
    orcl = results.locator('details')
    expect(orcl).to_have_count(1)
    orcl.locator('summary').click()
    expect(orcl).to_contain_text('Missing: CFRA')
    orcl.locator('summary').click()
    expect(orcl).not_to_have_attribute('open', '')


def test_saved_results_stay_hidden_until_something_is_saved(browser_page, collection_routes):
    page = browser_page
    batch, _ = collection_routes
    batch.update(id='synthetic-collection', status='login_required', tickers=['NVDA'], error='Sign in first.',
                 completed=1, total=1, current_ticker='NVDA', phase='', finished='synthetic-finish',
                 events=[{'id':'login', 'role':'assistant', 'kind':'message', 'action':'login', 'text':'Sign in first.'}],
                 results=[{'ticker':'NVDA', 'status':'login_required', 'imported':0, 'unchanged':0,
                           'error':'Sign in first.', 'reports':[], 'missing':[]}])
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    expect(chat.get_by_role('group', name='Action needed')).to_be_visible()
    expect(chat.locator('.merrill-results')).to_have_count(0)


def test_flagged_report_waits_in_a_review_card_until_kept(browser_page, collection_routes):
    page = browser_page
    batch, _ = collection_routes
    reason = 'The first page does not show NVDA as its ticker, so it may cover another company or a whole industry'
    flagged = {'provider':'BofA', 'status':'unconfirmed', 'review_id':'review-1', 'source_url':'https://example.com/r',
               'path':'research/review/NVDA/2026-12-16 - BofA - abc.pdf', 'error':reason}
    batch.update(id='synthetic-collection', status='needs_review', tickers=['NVDA'], completed=1, total=1, phase='',
                 finished='synthetic-finish', current_ticker='',
                 events=[{'id':'start', 'role':'assistant', 'kind':'activity', 'text':'Starting NVDA'},
                         {'id':'bofa', 'role':'assistant', 'kind':'activity', 'text':'NVDA · BofA: saved for review'}],
                 results=[{'ticker':'NVDA', 'status':'needs_review', 'imported':0, 'unchanged':2, 'error':'',
                           'reports':[flagged], 'missing':[]}])
    decisions = []
    def review(route):
        decisions.append(route.request.post_data_json)
        flagged.update(status='imported', kept_after_review=True, error='')
        batch.update(status='completed')
        batch['results'][0]['status'] = 'completed'
        route.fulfill(json={**batch})
    page.route('**/api/collect/merrill/review', review)
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    page.get_by_role('button', name='Research', exact=True).click()
    page.get_by_role('button', name='Open collection chat', exact=True).click()
    chat = page.get_by_role('region', name='Merrill collection chat')
    expect(chat.locator('.merrill-step.is-review')).to_contain_text('Saved for you to check')
    card = chat.get_by_role('group', name='Check NVDA · BofA report')
    expect(card).to_contain_text(reason)
    # The run finished; the decision is the only thing left, so there is nothing to retry.
    controls = chat.locator('.merrill-task-controls')
    expect(controls).to_have_text('Done · waiting for your check above')
    expect(chat.get_by_role('button', name='Continue collection')).to_have_count(0)
    expect(card.get_by_role('link', name='Open PDF')).to_have_attribute('href', re.compile(r'/api/file\?path=research%2Freview%2F'))
    # Keep also refreshes the library; wait for that so teardown does not cut it off.
    with page.expect_response('**/api/state'):
        card.get_by_role('button', name='Keep in NVDA research').click()
    expect(chat.locator('.merrill-action.is-settled')).to_contain_text('NVDA · BofA report kept')
    expect(controls).to_have_text('Complete')
    assert decisions == [{'review_id':'review-1', 'decision':'keep'}]
