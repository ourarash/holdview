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
    page.locator.return_value.evaluate_all.return_value = anchors + [dict(anchors[0], url=loader('other'))]
    with pytest.raises(ValueError, match='multiple BofA'):
        report_links(page, 'ORCL')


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


@pytest.mark.e2e_browser
def test_real_chrome_collects_authenticated_documents_and_reuses_originals(store, monkeypatch):
    """Exercise Chrome DOM, session cookies, browser fetch and MHTML end to end."""
    from contextlib import contextmanager
    from playwright.sync_api import sync_playwright
    import holdview.merrill_research as pilot
    monkeypatch.setattr(store, 'today', lambda: date(2026, 12, 4))
    pdfs = {
        'Morningstar': pdf_with_text('Morningstar Equity Analyst Report | Report as of 29 Oct 2026\nOracle Corp ORCL QQQQ'),
        'CFRA': pdf_with_text('Stock Report | November 21, 2026 | NYSE : ORCL\nCFRA.'),
        'BofA': pdf_with_text('BofA GLOBAL RESEARCH\n24 November 2026\nBofA Ticker / Exchange ORCL / NYS'),
    }
    links = [{'label': label, 'url': loader(str(i)), 'provider': provider} for i, (label, provider) in enumerate(REPORT_LABELS.items())]
    import json
    cards = ''.join(f'<a href="{row["url"]}">' + row['label'].replace(' ', '<br>') + '</a>' for row in links)
    html = ('<title>ORCL Stock Story</title><h1>ORCL Stock Story</h1>'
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
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel='chrome', headless=True)
        context = browser.new_context()
        context.add_cookies([{'name': 'merrill_test_session', 'value': 'synthetic', 'url': ORIGIN, 'httpOnly': True, 'secure': True}])
        def route(request_route):
            request = request_route.request
            if request.url == ORIGIN + pilot.STORY_PATH:
                served.append('story')
                return request_route.fulfill(content_type='text/html', body=html)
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
        monkeypatch.setattr(pilot, 'research_browser', connected)
        try:
            result = pilot.collect_reports(store, 'ORCL', capture_story=True)
            assert result['status'] == 'completed'
            assert {r['status'] for r in result['reports']} == {'imported'}
            assert store.path(result['story']['archive']).is_file()
            assert 'ORCL Stock Story' in store.path(result['story']['context']).read_text()
            for saved in result['reports']:
                assert store.path(saved['path']).read_bytes() == pdfs[saved['provider']]
            again = pilot.collect_reports(store, 'ORCL')
            assert again['status'] == 'completed'
            assert {r['status'] for r in again['reports']} == {'unchanged'}
            assert len(store.rows('research/index.csv')) == 3
            assert served.count('story') == 2, 'Each collection must refresh the research page'
            redirect_document.add(next(r['url'] for r in links if r['provider'] == 'CFRA'))
            partial = pilot.collect_reports(store, 'ORCL')
            assert partial['status'] == 'partial'
            assert next(r for r in partial['reports'] if r['provider'] == 'CFRA')['status'] == 'error'
            assert not any('example.com' in url for url in served), 'Document redirects must never be followed'
            assert len(store.rows('research/index.csv')) == 3
        finally:
            browser.close()
