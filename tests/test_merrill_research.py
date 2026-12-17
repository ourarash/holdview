"""The Chrome pilot must preserve PDFs and reject unrelated authenticated data."""
from datetime import date
import io
from unittest.mock import Mock

import pytest
from pypdf import PdfWriter

from holdview.merrill_research import (
    ORIGIN, LOADER_PATH, DOCUMENT_PATH, REPORT_LABELS, chrome_profile,
    document_url, import_report, report_links, story_url, ticker_symbol,
)


def loader(document='synthetic-document-1'):
    return f'{ORIGIN}{LOADER_PATH}?src={DOCUMENT_PATH}{document}?hasBofAResearchAccess=true'


@pytest.fixture(autouse=True)
def isolated_browser_profiles(tmp_path, monkeypatch):
    monkeypatch.setenv('HOLDVIEW_BROWSER_HOME', str(tmp_path / 'browser-profiles'))


def pdf_with_text(text):
    """A real, readable PDF without depending on an external PDF generator."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'),
                             NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject('/Helvetica')})
    page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): DictionaryObject({NameObject('/F1'): font})})
    content = DecodedStreamObject()
    escaped = [line.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') for line in text.splitlines()]
    content.set_data(('BT /F1 10 Tf 40 750 Td 12 TL ' + ' T* '.join(f'({line}) Tj' for line in escaped) + ' ET').encode())
    page[NameObject('/Contents')] = writer._add_object(content)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_report_links_are_limited_to_named_documents_on_requested_stock_story():
    anchors = [{'label': label.replace(' ', ' \n'), 'url': loader(str(i))} for i, label in enumerate(REPORT_LABELS)]
    anchors += [{'label': 'Trade', 'url': ORIGIN + '/Trade/Order.aspx'},
                {'label': 'Fees PDF', 'url': ORIGIN + '/Publish/fees.pdf'}]
    page = Mock(url=story_url('ORCL'))
    page.locator.return_value.evaluate_all.return_value = anchors
    assert {r['provider'] for r in report_links(page, 'ORCL')} == {'BofA', 'Morningstar', 'CFRA'}
    page.url = story_url('ORCL').rsplit('/', 1)[0] + '/5'
    assert len(report_links(page, 'ORCL')) == 3
    page.url = story_url('AAPL')
    with pytest.raises(ValueError, match='requested Stock Story'):
        report_links(page, 'ORCL')
    page.url = story_url('ORCL')
    # Two BofA reports linked from different chapters are both collected, each checked on its own.
    page.locator.return_value.evaluate_all.return_value = anchors + [dict(anchors[0], url=loader('other'))] + anchors[:1]
    assert sorted(r['provider'] for r in report_links(page, 'ORCL')) == ['BofA', 'BofA', 'CFRA', 'Morningstar']
    page.url = story_url('ORCL').rsplit('/', 1)[0] + '/7'
    assert len(report_links(page, 'ORCL')) == 4, 'Stories longer than six chapters are still the Story'


@pytest.mark.parametrize('url', [
    'https://example.com/MDWSODUtility/PdfLoader.aspx?src=/report',
    ORIGIN + '/Trade/Order.aspx?src=/report',
    ORIGIN + LOADER_PATH + '?src=https://example.com/report.pdf',
    ORIGIN + LOADER_PATH + '?src=//example.com/report.pdf',
    ORIGIN + LOADER_PATH + '?src=/accounts-overview/',
    ORIGIN + LOADER_PATH + '?src=' + DOCUMENT_PATH + '../Trade',
    ORIGIN + LOADER_PATH + '?src=' + DOCUMENT_PATH + '%252e%252e%252fTrade',
    loader() + '&redirect=https://example.com',
    loader() + '#trade',
    loader().replace('https://', 'https://user:password@'),
])
def test_viewer_cannot_fetch_external_or_account_action_urls(url):
    with pytest.raises(ValueError):
        document_url(url)


@pytest.mark.parametrize('provider,text,expected_date', [
    ('Morningstar', 'Morningstar Equity Analyst Report | Report as of 29 Oct 2026 16:41, UTC\nOracle Corp ORCL QQQQ 28 Oct 2026', '2026-10-29'),
    ('CFRA', 'Oracle Corporation\nStock Report | November 21, 2026 | NYSE : ORCL\nCopyright 2026 CFRA.', '2026-11-21'),
    ('BofA', 'BofA GLOBAL RESEARCH\n24 November 2026\nOracle Corporation\nBloomberg / Reuters ORCL US / ORCL.N', '2026-11-24'),
    ('BofA', 'BofA Securities does and seeks to do business with issuers covered in its research reports.\n'
             + 'Analyst article text.\n' * 220
             + 'BofA Ticker / Exchange ORCL / NYS\nBloomberg / Reuters ORCL US / ORCL.N\n'
               'Timestamp: 29 October 2026 01:00AM EDT', '2026-10-29'),
])
def test_import_preserves_original_bytes_dates_source_and_deduplicates(store, monkeypatch, provider, text, expected_date):
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    data = pdf_with_text(text)
    report = {'provider': provider, 'source_url': loader()}
    row = import_report(store, 'ORCL', report, data, captured='2026-12-04T10:00:00Z')
    assert row['report_date'] == expected_date
    assert row['tickers'] == 'ORCL' and row['provider'] == provider
    assert row['source_url'] == loader()
    assert row['captured'] == '2026-12-04T10:00:00Z'
    assert store.path(row['path']).read_bytes() == data
    assert import_report(store, 'ORCL', report, data)['duplicate'] is True
    assert len(store.rows('research/index.csv')) == 1


@pytest.mark.parametrize('data,provider', [
    (b'<html>Sign in to Merrill</html>', 'CFRA'),
    (pdf_with_text('Stock Report | November 21, 2026 | NYSE : AAPL\nCFRA.\nORCL is a competitor.'), 'CFRA'),
    (pdf_with_text('Morningstar Equity Analyst Report\nTicker: ORCL'), 'CFRA'),
    (pdf_with_text('BofA Securities\nBofA Ticker / Exchange AAPL / NAS\nA competitor trades as ORCL US.'), 'BofA'),
])
def test_login_pages_wrong_ticker_and_publisher_are_never_imported(store, data, provider):
    with pytest.raises(ValueError):
        import_report(store, 'ORCL', {'provider': provider, 'source_url': loader()}, data)
    assert not store.rows('research/index.csv')


@pytest.mark.parametrize('listing', ['NasdaqGS', 'NasdaqGM', 'NasdaqCM', 'NASDAQ', 'NYSE American', 'NYSE'])
def test_cfra_reports_for_nasdaq_and_other_listings_are_imported(store, listing):
    data = pdf_with_text(f'Apple Inc.\nStock Report | December 12, 2026 | {listing} : AAPL is in the S&P 500\nCFRA.')
    row = import_report(store, 'AAPL', {'provider': 'CFRA', 'source_url': loader()}, data)
    assert row['path'] and store.path(row['path']).is_file()


def test_unknown_report_date_stays_unknown_and_future_date_is_not_used(store, monkeypatch):
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    for stamp in ('', 'Stock Report | December 20, 2026 |'):
        data = pdf_with_text(f'{stamp}\nTicker: ORCL\nCFRA.\nPrice as of December 3, 2026')
        row = import_report(store, 'ORCL', {'provider': 'CFRA', 'source_url': loader()}, data)
        assert row['report_date'] == ''


def test_browser_profile_is_private_and_ticker_input_cannot_change_navigation(store):
    profile = chrome_profile(store)
    assert not profile.is_relative_to(store.root)
    assert profile.stat().st_mode & 0o077 == 0
    assert not any(r['path'].startswith('.browser/') for r in store.files())
    assert ticker_symbol(' orcl ') == 'ORCL'
    for value in ('ORCL/../../Trade', 'ORCL?redirect=x', 'ORCL,AAPL', ''):
        with pytest.raises(ValueError):
            ticker_symbol(value)


def test_browser_state_cannot_be_saved_with_research_documents(store, monkeypatch):
    monkeypatch.setenv('HOLDVIEW_BROWSER_HOME', str(store.root / 'research/browser'))
    with pytest.raises(ValueError, match='outside the research workspace'):
        chrome_profile(store)


def test_cli_propagates_unavailable_collection_status(store, monkeypatch, capsys):
    from holdview.cli import main
    monkeypatch.setattr('holdview.merrill_research.collect_reports', lambda *_args, **_kwargs: {
        'status': 'site_unavailable', 'ticker': 'ORCL', 'error': 'Scheduled maintenance'})
    with pytest.raises(SystemExit) as result:
        main(['--data', str(store.root), 'merrill-research', '--ticker', 'ORCL'])
    assert result.value.code == 2
    assert 'site_unavailable' in capsys.readouterr().out


def test_collection_imports_available_reports_and_logs_partial_failures(store, monkeypatch):
    from contextlib import contextmanager
    import json
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    reports = [{'provider': p, 'source_url': loader(str(i)), 'document_url': document_url(loader(str(i)))}
               for i, p in enumerate(['Morningstar', 'CFRA'])]
    good = pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ')
    context = Mock()
    @contextmanager
    def browser(_):
        yield context
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, 'site_problem', lambda _: '')
    page = Mock(url=story_url('ORCL'))
    monkeypatch.setattr(pilot, '_story_page', lambda *_: page)
    monkeypatch.setattr(pilot, 'report_links', lambda *_: reports)
    monkeypatch.setattr(pilot, 'load_report_section', Mock())
    monkeypatch.setattr(pilot, 'download_pdf', Mock(side_effect=[good, ValueError('Merrill returned HTTP 302')]))
    result = pilot.collect_reports(store, 'ORCL')
    assert result['status'] == 'partial' and result['missing'] == ['BofA']
    assert [r['status'] for r in result['reports']] == ['imported', 'error']
    assert len(store.rows('research/index.csv')) == 1
    assert json.loads(store.path(result['run']).read_text()) == result


def test_maintenance_stops_before_download_and_is_recorded(store, monkeypatch):
    from contextlib import contextmanager
    import holdview.merrill_research as pilot
    page = Mock(url='https://notice.ml.bac-assets.com/olui2/sched/sitedown.htm')
    @contextmanager
    def browser(_):
        yield Mock()
    download = Mock()
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, '_story_page', lambda *_: page)
    monkeypatch.setattr(pilot, 'download_pdf', download)
    result = pilot.collect_reports(store, 'ORCL')
    assert result['status'] == 'site_unavailable'
    assert 'maintenance' in result['error']
    assert store.path(result['run']).is_file()
    download.assert_not_called()
    assert not store.rows('research/index.csv')


def test_browser_navigation_errors_do_not_include_browser_call_logs():
    from playwright.sync_api import TimeoutError
    from holdview.merrill_research import _navigate
    page = Mock(url=ORIGIN)
    page.goto.side_effect = TimeoutError('An internal browser request containing private details')
    with pytest.raises(ValueError, match='could not finish loading') as error:
        _navigate(page, ORIGIN)
    assert 'private details' not in str(error.value)
    page.url = 'https://notice.ml.bac-assets.com/olui2/sched/sitedown.htm'
    _navigate(page, ORIGIN)  # A slow maintenance page retains its specific status.


def test_unsettled_page_prevents_downloads_instead_of_collecting_visible_links(store, monkeypatch):
    from contextlib import contextmanager
    import holdview.merrill_research as pilot
    @contextmanager
    def browser(_):
        yield Mock()
    page = Mock(url=story_url('ORCL'))
    download = Mock()
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, '_story_page', lambda *_: page)
    monkeypatch.setattr(pilot, 'load_report_section', Mock(side_effect=ValueError('Page did not finish loading')))
    monkeypatch.setattr(pilot, 'download_pdf', download)
    result = pilot.collect_reports(store, 'ORCL')
    assert result['status'] == 'needs_attention'
    download.assert_not_called()


def test_stop_after_import_preserves_pdf_and_skips_remaining_reports_and_story(store, monkeypatch):
    from contextlib import contextmanager
    import threading
    import holdview.merrill_research as pilot
    stop = threading.Event()
    context = Mock()
    @contextmanager
    def browser(_):
        yield context
    page = Mock(url=story_url('ORCL'))
    reports = [{'provider': p, 'source_url': loader(str(i))} for i, p in enumerate(['CFRA', 'BofA'])]
    data = pdf_with_text('Stock Report | November 21, 2026 | NYSE : ORCL\nCFRA.')
    download = Mock(return_value=data)
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, '_story_page', lambda *_, **__: page)
    monkeypatch.setattr(pilot, 'load_report_section', Mock())
    monkeypatch.setattr(pilot, 'report_links', lambda *_: reports)
    monkeypatch.setattr(pilot, 'download_pdf', download)
    result = pilot.collect_reports(store, 'ORCL', capture_story=True, should_stop=stop.is_set,
        on_progress=lambda text: stop.set() if text.endswith(': imported') else None)
    assert result['status'] == 'stopped'
    assert len(result['reports']) == 1 and result['reports'][0]['status'] == 'imported'
    assert store.path(result['reports'][0]['path']).is_file()
    assert download.call_count == 1
    context.new_cdp_session.assert_not_called()


def test_scrolling_has_a_bound_and_can_be_cancelled():
    import holdview.merrill_research as pilot
    page = Mock()
    page.evaluate.return_value = {'bottom': False, 'signature': 'growing', 'providers': 3}
    with pytest.raises(ValueError, match='did not finish loading'):
        pilot.load_report_section(page, 'ORCL')
    assert page.wait_for_timeout.call_count * 100 == pilot.SCROLL_LIMIT_MS
    with pytest.raises(pilot.CollectionStopped):
        pilot.load_report_section(page, 'ORCL', should_stop=lambda: True)


@pytest.mark.e2e_browser
def test_real_chrome_collects_authenticated_documents_and_reuses_originals(store, monkeypatch, playwright):
    """Exercise Chrome DOM, session cookies, browser fetch and MHTML end to end."""
    from contextlib import contextmanager
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {
        'Morningstar': pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ'),
        'CFRA': pdf_with_text('Stock Report | November 21, 2026 | NYSE : ORCL\nCFRA.'),
        'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nBofA Ticker / Exchange ORCL / NYS'),
    }
    links = [{'label': label, 'url': loader(str(i)), 'provider': provider} for i, (label, provider) in enumerate(REPORT_LABELS.items())]
    import json
    def page_html():
        cards = ''.join(f'<a href="{row["url"]}">' + row['label'].replace(' ', '<br>') + '</a>' for row in links)
        return ('<title>ORCL Stock Story</title><h1>ORCL Stock Story</h1>'
                '<div style="height:1800px">Introductory chapters</div>'
                '<h2>CHAPTER 4 OF FOUR — What do analysts say about ORCL?</h2>'
                '<div id="reports" style="min-height:400px"></div>'
                '<script>new IntersectionObserver(entries => {if(entries.some(e => e.isIntersecting)) {'
                f'document.querySelector("#reports").innerHTML = {json.dumps(cards)};'
                'history.replaceState(null, "", "#/stock-story/ORCL/5");'
                '}}).observe(document.querySelector("#reports"));</script>')
    resources = {row['url']: pdfs[row['provider']] for row in links}
    served = []
    redirect_document = set()
    browser = playwright.chromium.launch(channel='chrome', headless=True)
    context = browser.new_context()
    context.add_cookies([{'name': 'merrill_test_session', 'value': 'synthetic', 'url': ORIGIN, 'httpOnly': True, 'secure': True}])
    def route(request_route):
        request = request_route.request
        if request.url == ORIGIN + pilot.STORY_PATH:
            served.append('story')
            return request_route.fulfill(content_type='text/html', body=page_html())
        if request.url in resources:
            assert 'merrill_test_session=synthetic' in request.headers.get('cookie', '')
            assert request.headers['referer'].startswith(ORIGIN + pilot.STORY_PATH)
            served.append(request.url)
            if request.url in redirect_document:
                return request_route.fulfill(status=302, headers={'location': 'https://example.com/should-not-be-followed'})
            return request_route.fulfill(content_type='application/pdf', body=resources[request.url])
        served.append(request.url)
        request_route.abort()
    context.route('**/*', route)
    @contextmanager
    def connected(_):
        yield context
    for name, value in {'SCROLL_PAUSE_MS': 100, 'SCROLL_QUIET_MS': 300, 'SCROLL_BOTTOM_MS': 1000, 'SCROLL_BOTTOM_MISSING_MS': 1000}.items():
        monkeypatch.setattr(pilot, name, value)  # The same steps, at test speed.
    monkeypatch.setattr(pilot, 'research_browser', connected)
    try:
        result = pilot.collect_reports(store, 'ORCL', capture_story=True)
        assert result['status'] == 'completed'
        assert {r['status'] for r in result['reports']} == {'imported'}
        assert store.path(result['story']['archive']).is_file()
        assert 'ORCL Stock Story' in store.path(result['story']['context']).read_text()
        for saved in result['reports']:
            assert store.path(saved['path']).read_bytes() == pdfs[saved['provider']]
        fetches_before = len([u for u in served if u != 'story'])
        again = pilot.collect_reports(store, 'ORCL', capture_story=True)
        assert again['status'] == 'completed'
        assert {r['status'] for r in again['reports']} == {'unchanged'}
        assert again['story']['duplicate'] is True
        assert again['story']['archive'] == result['story']['archive']
        # Only CFRA is fetched again: its link stays the same when it publishes an update.
        refetched = [u for u in served if u != 'story'][fetches_before:]
        cfra = next(r['source_url'] for r in result['reports'] if r['provider'] == 'CFRA')
        assert refetched == [cfra], 'Cached BofA and Morningstar reports must not be re-downloaded'
        assert len(store.rows('research/index.csv')) == 3
        assert served.count('story') == 2, 'Each collection must refresh the research page'
        cfra_new = loader('cfra-updated')
        for row in links:
            if row['provider'] == 'CFRA':
                row['url'] = cfra_new
        resources[cfra_new] = pdfs['CFRA']
        redirect_document.add(cfra_new)
        partial = pilot.collect_reports(store, 'ORCL')
        assert partial['status'] == 'partial'
        assert next(r for r in partial['reports'] if r['provider'] == 'CFRA')['status'] == 'error'
        assert not any('example.com' in url for url in served), 'Document redirects must never be followed'
        assert len(store.rows('research/index.csv')) == 3
    finally:
        browser.close()


def test_incremental_collection_skips_cached_pdfs_and_updates_when_changed_or_missing(store, monkeypatch):
    from contextlib import contextmanager
    import holdview.merrill_research as pilot
    from holdview.merrill_history import MerrillHistory
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {
        'Morningstar': pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ'),
        'CFRA': pdf_with_text('Stock Report | November 21, 2026 | NYSE : ORCL\nCFRA.'),
        'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nBofA Ticker / Exchange ORCL / NYS'),
    }
    reports = [{'provider': p, 'source_url': loader(str(i)), 'document_url': document_url(loader(str(i)))}
               for i, p in enumerate(pdfs)]
    @contextmanager
    def browser(_):
        yield Mock()
    page = Mock(url=story_url('ORCL'))
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, 'site_problem', lambda _: '')
    monkeypatch.setattr(pilot, '_story_page', lambda *_: page)
    monkeypatch.setattr(pilot, 'load_report_section', Mock())
    monkeypatch.setattr(pilot, 'report_links', lambda *_: reports)
    download = Mock(side_effect=lambda _page, url, **_: next(pdfs[r['provider']] for r in reports if r['source_url'] == url))
    monkeypatch.setattr(pilot, 'download_pdf', download)

    first = pilot.collect_reports(store, 'ORCL')
    assert first['status'] == 'completed' and download.call_count == 3
    first_finish = MerrillHistory(store).view()['ORCL']['last_success']['finished']

    # Second run with identical document URLs skips BofA and Morningstar and refreshes the receipt.
    # CFRA keeps one link across updates, so it is downloaded and compared by content.
    download.reset_mock()
    second = pilot.collect_reports(store, 'ORCL')
    assert second['status'] == 'completed'
    assert {r['status'] for r in second['reports']} == {'unchanged'}
    assert [c.args[1] for c in download.call_args_list] == [reports[1]['source_url']]
    second_finish = MerrillHistory(store).view()['ORCL']['last_success']['finished']
    assert second_finish >= first_finish

    # CFRA publishes a new report at the same link, and a cached PDF was deleted: both are fetched.
    pdfs['CFRA'] = pdf_with_text('Stock Report | November 29, 2026 | NYSE : ORCL\nCFRA.')
    store.path(first['reports'][0]['path']).unlink()
    download.reset_mock()
    third = pilot.collect_reports(store, 'ORCL')
    assert third['status'] == 'completed' and download.call_count == 2
    by_provider = {r['provider']: r['status'] for r in third['reports']}
    assert by_provider == {'Morningstar': 'imported', 'CFRA': 'imported', 'BofA': 'unchanged'}
    assert {r['report_date'] for r in store.rows('research/index.csv') if r['provider'] == 'CFRA'} == {'2026-11-21', '2026-11-29'}


@pytest.mark.e2e_browser
@pytest.mark.parametrize('nested', [False, True])
def test_full_scroll_loads_late_chapters_before_any_pdf_and_fetch_is_cancellable(store, monkeypatch, playwright, nested):
    from contextlib import contextmanager
    import threading
    import holdview.merrill_research as pilot
    links = [{'label': label, 'url': loader(str(i))} for i, label in enumerate(REPORT_LABELS)]
    # All three links are present from the start. The collector must still visit
    # later chapters and wait for content which arrives AFTER reaching the end.
    html = ('<title>ORCL Stock Story</title><h1>ORCL Stock Story</h1>' +
        ''.join(f'<a href="{row["url"]}">{row["label"]}</a>' for row in links) +
        '<div style="height:2600px">Chapters load on scroll</div><div id="last">Final chapter</div>' +
        '<script>window.tailLoaded=false; new IntersectionObserver(entries=>{if(entries.some(e=>e.isIntersecting))setTimeout(()=>{'
        'document.querySelector("#last").innerHTML="Late research detail fully loaded";window.tailLoaded=true;},700);}).observe(document.querySelector("#last"));</script>')
    if nested:
        html = '<main style="height:400px;overflow-y:auto">' + html + '</main>'
    pdfs = [pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nBofA Ticker / Exchange ORCL / NYS'),
            pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ'),
            pdf_with_text('Stock Report | November 21, 2026 | NYSE : ORCL\nCFRA.')]
    resources = {row['url']: data for row, data in zip(links, pdfs)}
    browser = playwright.chromium.launch(headless=True)
    context = browser.new_context()
    page = context.new_page()
    seen = []
    cancel_fetch = threading.Event()
    def route(request_route):
        url = request_route.request.url
        if url == ORIGIN + pilot.STORY_PATH:
            return request_route.fulfill(content_type='text/html', body=html)
        if url in resources:
            assert request_route.request.frame.page.evaluate('window.tailLoaded'), 'Download began before the last chapter loaded'
            seen.append(url)
            if cancel_fetch.is_set():
                return  # Leave this synthetic fetch pending until the collector aborts it.
            return request_route.fulfill(content_type='application/pdf', body=resources[url])
        request_route.abort()
    context.route('**/*', route)
    @contextmanager
    def connected(_):
        yield context
    for name, value in {'SCROLL_PAUSE_MS': 100, 'SCROLL_QUIET_MS': 300, 'SCROLL_BOTTOM_MS': 1000, 'SCROLL_BOTTOM_MISSING_MS': 1000}.items():
        monkeypatch.setattr(pilot, name, value)  # The same steps, at test speed.
    monkeypatch.setattr(pilot, 'research_browser', connected)
    try:
        result = pilot.collect_reports(store, 'ORCL', capture_story=True, should_stop=lambda: False)
        assert result['status'] == 'completed' and len(seen) == 3
        assert 'Late research detail fully loaded' in store.path(result['story']['context']).read_text()
        page = next(p for p in context.pages if pilot.is_story_page(p.url, 'ORCL'))
        cancel_fetch.set()
        before = len(seen)
        with pytest.raises(pilot.CollectionStopped):
            pilot.download_pdf(page, links[0]['url'], should_stop=lambda: len(seen) > before)
        assert not page.evaluate('Object.keys(window).some(k=>k.startsWith("__holdviewMerrill_"))')
        # A navigation with no server response can also be stopped, without
        # closing the signed-in browser or waiting for its 30-second timeout.
        import time
        requested = threading.Event()
        context.route(ORIGIN + '/pending', lambda _: requested.set())
        started = time.monotonic()
        with pytest.raises(pilot.CollectionStopped):
            pilot._navigate(page, ORIGIN + '/pending', should_stop=requested.is_set)
        assert time.monotonic() - started < 3
        assert not page.is_closed()
    finally:
        browser.close()


def test_manually_uploaded_cfra_pdf_reads_its_printed_report_date(store, monkeypatch):
    from holdview.pdf_identity import prepare_pdf
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 13))
    data = pdf_with_text('Norwegian Cruise Line Holdings Ltd.\nStock Report | November 28, 2026 | NYSE : NCLH\n'
                         'Copyright 2026 CFRA.')
    row = prepare_pdf(store, 'download.pdf', data)
    assert row['provider'] == 'CFRA' and row['tickers'] == 'NCLH'
    assert row['report_date'] == '2026-11-28'
    assert row['location'].endswith('2026-11-28 - CFRA - Stock Report.pdf')


def test_organize_files_names_a_mislabeled_fundamentals_capture_by_its_url(store):
    import json
    from holdview.file_organization import preview
    web = store.root / 'research/web'
    web.mkdir(parents=True, exist_ok=True)
    for suffix in ('.mhtml', '-reader.html', '-context.md'):
        (web / f'abc-NCLH-Merrill-Stock-Story{suffix}').write_text('saved')
    (web / 'abc-NCLH-Merrill-Stock-Story-metadata.json').write_text(json.dumps({
        'ticker': 'NCLH', 'kind': 'merrill_stock_story', 'captured': '2026-12-01T11:55:29+00:00', 'hash': 'abc',
        'source_url': 'https://olui2.fs.ml.com/RIStocksUI/RIStocksFundamentals.aspx',
        'archive': 'research/web/abc-NCLH-Merrill-Stock-Story.mhtml',
        'reader': 'research/web/abc-NCLH-Merrill-Stock-Story-reader.html',
        'context': 'research/web/abc-NCLH-Merrill-Stock-Story-context.md'}))
    targets = {move['new'] for move in preview(store)['moves'] if move['kind'] == 'capture'}
    assert 'research/NCLH/captures/2026-12-01 - Merrill Fundamentals/Original.mhtml' in targets


def test_organize_files_renames_the_shown_name_when_it_was_the_old_file_name(store):
    from holdview.file_organization import apply, preview
    from holdview.research import upload_pdf
    data = pdf_with_text('Norwegian Cruise Line Holdings Ltd.\nStock Report | NYSE : NCLH\nCopyright 2026 CFRA.')
    saved = upload_pdf(store, 'download.pdf', data)
    rows = store.rows('research/index.csv')
    assert rows[0]['name'].startswith('Date unknown')
    rows[0]['report_date'] = '2026-11-28'
    store.put_rows('research/index.csv', rows, list(rows[0]))
    apply(store, preview(store)['signature'])
    row = store.rows('research/index.csv')[0]
    assert row['location'].endswith('2026-11-28 - CFRA - Stock Report.pdf')
    assert row['name'] == '2026-11-28 - CFRA - Stock Report.pdf'
    assert saved['path'] == row['path']


def test_closed_research_browser_points_the_panel_at_its_buttons(store):
    # No Chrome has been opened for this isolated profile, so there is nothing to connect to.
    pytest.importorskip('playwright')
    import holdview.merrill_research as pilot
    result = pilot.collect_reports(store, 'NVDA')
    assert result['status'] == 'login_required' and result['browser_closed']
    assert 'Open Chrome' in result['error'] and 'Continue collection' in result['error']
    assert 'holdview merrill-research' not in result['error'] and 'ORCL' not in result['error']


def test_closed_research_browser_gives_the_terminal_its_command_for_the_requested_ticker():
    from holdview.merrill_research import browser_closed_command
    assert browser_closed_command('NVDA') == ('Open the research browser and sign in first: '
                                              'holdview merrill-research --ticker NVDA --open')


def _collect_with(store, monkeypatch, pdfs, ticker='ORCL'):
    """Run collect_reports against synthetic Stock Story links and PDFs; return the download mock."""
    from contextlib import contextmanager
    import holdview.merrill_research as pilot
    reports = [{'provider': p, 'source_url': loader(p.lower()), 'document_url': document_url(loader(p.lower()))} for p in pdfs]
    @contextmanager
    def browser(_):
        yield Mock()
    monkeypatch.setattr(pilot, 'research_browser', browser)
    monkeypatch.setattr(pilot, 'site_problem', lambda _: '')
    monkeypatch.setattr(pilot, '_story_page', lambda *_: Mock(url=story_url(ticker)))
    monkeypatch.setattr(pilot, 'load_report_section', Mock())
    monkeypatch.setattr(pilot, 'report_links', lambda *_: reports)
    download = Mock(side_effect=lambda _page, url, **_: next(pdfs[r['provider']] for r in reports if r['source_url'] == url))
    monkeypatch.setattr(pilot, 'download_pdf', download)
    return download


def test_unconfirmed_report_is_saved_for_review_outside_the_library_and_not_downloaded_again(store, monkeypatch):
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    # A real BofA PDF whose first page has no ORCL ticker box, such as an industry note.
    industry = pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nSoftware: quarterly sector review')
    download = _collect_with(store, monkeypatch, {'BofA': industry})
    first = pilot.collect_reports(store, 'ORCL')
    [report] = first['reports']
    assert report['status'] == 'unconfirmed' and first['status'] == 'partial'
    assert report['path'].startswith('research/review/ORCL/')
    assert store.path(report['path']).read_bytes() == industry
    assert 'ORCL' in report['error']
    assert not store.rows('research/index.csv'), 'An unconfirmed PDF must not become ORCL research'
    assert not any(f['location'].startswith('research/review/') for f in store.files())
    # The next run reports it as still waiting instead of downloading it again.
    download.reset_mock()
    second = pilot.collect_reports(store, 'ORCL')
    assert second['reports'][0]['status'] == 'unconfirmed' and download.call_count == 0


def test_keep_adds_the_flagged_report_to_research_and_discard_skips_it_for_good(store, monkeypatch):
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nSoftware: quarterly sector review'),
            'CFRA': pdf_with_text('Stock Report | November 21, 2026 | NYSE : AAPL\nCFRA.')}
    download = _collect_with(store, monkeypatch, pdfs)
    first = pilot.collect_reports(store, 'ORCL')
    flagged = {r['provider']: r for r in first['reports']}
    assert {r['status'] for r in flagged.values()} == {'unconfirmed'}

    kept = pilot.decide_review(store, flagged['BofA']['review_id'], 'keep')
    assert kept['status'] == 'kept'
    [row] = store.rows('research/index.csv')
    assert row['path'] == kept['library_path'] and row['tickers'] == 'ORCL' and row['provider'] == 'BofA'
    assert row['ticker_check'] == 'kept by you after review'
    assert store.path(row['path']).read_bytes() == pdfs['BofA']

    assert pilot.decide_review(store, flagged['CFRA']['review_id'], 'discard')['status'] == 'discarded'
    download.reset_mock()
    later = {r['provider']: r['status'] for r in pilot.collect_reports(store, 'ORCL')['reports']}
    # CFRA's link never changes, so it is fetched again and recognized by its content.
    assert later == {'BofA': 'unchanged', 'CFRA': 'discarded'} and download.call_count == 1
    assert len(store.rows('research/index.csv')) == 1
    with pytest.raises(ValueError):
        pilot.decide_review(store, flagged['CFRA']['review_id'], 'maybe')


def test_batch_shows_the_decision_in_the_run_results(store, monkeypatch):
    import holdview.merrill_research as pilot
    from holdview.merrill_batch import MerrillBatch
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    _collect_with(store, monkeypatch, {'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nSector review')})
    res = pilot.collect_reports(store, 'ORCL')
    batch = MerrillBatch(store)
    batch._state['results'] = [{'ticker': 'ORCL', 'status': res['status'], 'imported': 0, 'unchanged': 0, 'reports': res['reports']}]
    status = batch.review(res['reports'][0]['review_id'], 'keep')
    [report] = status['results'][0]['reports']
    assert report['status'] == 'imported' and report['kept_after_review'] and status['results'][0]['imported'] == 1


def test_scrolling_pauses_after_each_step_and_waits_for_new_content_to_stop_changing():
    import holdview.merrill_research as pilot
    page, log, state = Mock(), [], {'position': 0, 'loading': 0}
    def evaluate(_script, args):
        if args['mode'] == 'reset':
            state['position'] = 0
        elif args['mode'] == 'step':
            state['position'] += 1
            state['loading'] = 3  # Each step reveals content that changes three more times.
        elif state['loading']:
            state['loading'] -= 1
        log.append((args['mode'], page.wait_for_timeout.call_count))
        return {'bottom': state['position'] >= 3, 'signature': f"{state['position']}:{state['loading']}", 'providers': 3}
    page.evaluate.side_effect = evaluate
    pilot.load_report_section(page, 'ORCL')
    steps = [waits for mode, waits in log if mode == 'step']
    assert len(steps) == 3
    assert all((b - a) * 100 >= pilot.SCROLL_PAUSE_MS + pilot.SCROLL_QUIET_MS for a, b in zip(steps, steps[1:]))
    # It also waited at the bottom before finishing.
    assert (page.wait_for_timeout.call_count - steps[-1]) * 100 >= pilot.SCROLL_PAUSE_MS + pilot.SCROLL_BOTTOM_MS


@pytest.mark.e2e_browser
def test_report_links_removed_by_later_chapters_are_still_collected(monkeypatch, playwright):
    # Stock Story drops earlier chapters, report links included, as later ones load.
    import holdview.merrill_research as pilot
    for name, value in {'SCROLL_PAUSE_MS': 100, 'SCROLL_QUIET_MS': 300, 'SCROLL_BOTTOM_MS': 500, 'SCROLL_BOTTOM_MISSING_MS': 500}.items():
        monkeypatch.setattr(pilot, name, value)
    links = ''.join(f'<a href="{loader(str(i))}">{label}</a>' for i, label in enumerate(REPORT_LABELS))
    html = (f'<title>ORCL Stock Story</title><section id="reports">{links}</section><div style="height:4000px">Later chapters</div>'
            '<script>addEventListener("scroll", () => {if (scrollY > 1500) document.querySelector("#reports")?.remove();});</script>')
    browser = playwright.chromium.launch(headless=True)
    try:
        page = browser.new_page()
        page.route(ORIGIN + pilot.STORY_PATH, lambda route: route.fulfill(content_type='text/html', body=html))
        page.goto(story_url('ORCL'))
        seen = pilot.load_report_section(page, 'ORCL')
        assert page.locator('#reports').count() == 0, 'The test page should have removed its report links'
        reports = report_links(page, 'ORCL', seen)
        assert {r['provider'] for r in reports} == {'BofA', 'Morningstar', 'CFRA'}
    finally:
        browser.close()


def test_only_reports_waiting_for_a_check_make_the_run_need_review_not_a_retry(store, monkeypatch):
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nSoftware: quarterly sector review'),
            'Morningstar': pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ'),
            'CFRA': pdf_with_text('Stock Report | November 21, 2026 | NYSE Symbol: ORCL\nOracle Corporation\nCFRA.')}
    _collect_with(store, monkeypatch, pdfs)
    result = pilot.collect_reports(store, 'ORCL')
    assert {r['provider']: r['status'] for r in result['reports']} == {'BofA': 'unconfirmed', 'Morningstar': 'imported', 'CFRA': 'imported'}
    assert result['status'] == 'needs_review'


def test_a_story_tab_left_on_a_later_chapter_is_reopened_from_the_first():
    """Merrill moves the address to the chapter being read; reloading there skips the report links."""
    from holdview.merrill_research import _story_page
    page = Mock(url=story_url('NVDA').replace('/0', '/5'))
    page.goto.side_effect = lambda url, **_: setattr(page, 'url', url)
    _story_page(Mock(pages=[page]), 'NVDA')
    page.goto.assert_called_once()
    assert page.goto.call_args.args[0] == story_url('NVDA')
    page.reload.assert_called_once()
    assert page.goto.call_args_list and page.method_calls.index(next(c for c in page.method_calls if c[0] == 'goto')) < \
        page.method_calls.index(next(c for c in page.method_calls if c[0] == 'reload'))


def test_a_discarded_cfra_report_does_not_hide_the_next_one_at_the_same_link(store, monkeypatch):
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {'CFRA': pdf_with_text('Stock Report | November 21, 2026\nCFRA. Semiconductor industry survey')}
    download = _collect_with(store, monkeypatch, pdfs)
    first = pilot.collect_reports(store, 'ORCL')
    pilot.decide_review(store, first['reports'][0]['review_id'], 'discard')
    # The same bytes again stay discarded, without a new card.
    again = pilot.collect_reports(store, 'ORCL')
    assert again['reports'][0]['status'] == 'discarded' and download.call_count == 2
    # Next week CFRA publishes the company report at the same link: it is imported.
    pdfs['CFRA'] = pdf_with_text('Stock Report | November 28, 2026 | NYSE Symbol: ORCL\nCFRA.')
    later = pilot.collect_reports(store, 'ORCL')
    assert later['reports'][0]['status'] == 'imported'
