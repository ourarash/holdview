"""One-ticker Merrill research collection through a dedicated local Chrome profile.

The user handles authentication in Chrome. Collection only reads the Stock Story
page and its three named report links; it never exposes generic browser actions
or authentication state to a research agent.
"""
from __future__ import annotations

from contextlib import contextmanager
import base64
from datetime import datetime
import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from pypdf import PdfReader

from .store import digest, now, uid


ORIGIN = 'https://olui2.fs.ml.com'
STORY_PATH = '/RIStocksUI/RIStocksStory.aspx'
LOADER_PATH = '/MDWSODUtility/PdfLoader.aspx'
DOCUMENT_PATH = '/edge-stories-net-api/api/1.0/document/'
REPORT_LABELS = {
    'Read Full BofA Global Research Report PDF': 'BofA',
    'Read Full Morningstar Report PDF': 'Morningstar',
    'Read Full CFRA Report PDF': 'CFRA',
}
MAX_PDF_BYTES = 30 * 1024 * 1024
# Providers whose Merrill link stays the same when the report is updated: CFRA's document id is
# its publisher code and the company's CUSIP (72-G6672110-1 served both NCLH's Dec 5 and Dec 12
# reports). The link cannot tell whether we already have the current report, so these are
# always downloaded and compared by content.
UPDATED_IN_PLACE = {'CFRA'}


class CollectionStopped(Exception):
    """Cooperative cancellation; already imported evidence remains saved."""


class ReportUnconfirmed(ValueError):
    """A real PDF whose first page does not show it belongs to this stock and publisher."""


# PDFs that failed those checks are kept here, outside the research library, until the user decides.
REVIEW_INDEX = 'research/review/index.csv'
REVIEW_FIELDS = ['id', 'ticker', 'provider', 'source_url', 'document_path', 'path', 'hash', 'reason',
                 'captured', 'status', 'decided', 'library_path']


class ResearchBrowserClosed(ValueError):
    """The dedicated research Chrome window is not running, so there is nothing to connect to."""


# Shown in the Holdview panel, which has its own Open Chrome and Continue buttons.
BROWSER_CLOSED_MESSAGE = ('The Merrill Chrome window is not open. Click Open Chrome, sign in to Merrill '
                          'there, then click Continue collection.')


def browser_closed_command(ticker):
    """The terminal equivalent of BROWSER_CLOSED_MESSAGE."""
    return f'Open the research browser and sign in first: holdview merrill-research --ticker {ticker} --open'


def _check_stop(should_stop):
    if should_stop and should_stop():
        raise CollectionStopped()


def _stop_loading(page):
    session = page.context.new_cdp_session(page)
    try:
        session.send('Page.stopLoading')
    finally:
        session.detach()


def ticker_symbol(value):
    symbol = str(value or '').strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}', symbol):
        raise ValueError('This needs one stock ticker, such as ORCL')
    return symbol


def story_url(ticker):
    return f'{ORIGIN}{STORY_PATH}#/stock-story/{ticker_symbol(ticker)}/0'


def is_story_page(url, ticker):
    parsed = urlparse(url)
    return (parsed.scheme == 'https' and parsed.hostname == 'olui2.fs.ml.com'
            and parsed.path == STORY_PATH and parsed.port in {None, 443}
            and not parsed.username and not parsed.password
            and bool(re.fullmatch(r'/stock-story/' + re.escape(ticker_symbol(ticker)) + r'/\d{1,2}', parsed.fragment)))


def chrome_profile(store):
    # Authentication state is application state, outside the research workspace
    # so evidence walks, backups and attached documents never traverse it.
    root = Path(os.environ.get('HOLDVIEW_BROWSER_HOME', Path.home() / '.local/share/holdview/browser-profiles')).expanduser().resolve()
    if root.is_relative_to(store.root):
        raise ValueError('Keep HOLDVIEW_BROWSER_HOME outside the research workspace')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    folder = root / digest(str(store.root))[:20] / 'merrill-chrome'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.parent.chmod(0o700)
    folder.chmod(0o700)
    return folder


def _endpoint(profile):
    try:
        port, browser_path, *_ = (profile / 'DevToolsActivePort').read_text().splitlines()
        if not 1 <= int(port) <= 65535 or not re.fullmatch(r'/devtools/browser/[a-zA-Z0-9-]+', browser_path):
            raise ValueError()
    except (OSError, ValueError):
        raise ResearchBrowserClosed(BROWSER_CLOSED_MESSAGE) from None
    return f'ws://127.0.0.1:{port}{browser_path}'


def _chrome_executable():
    mac = Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    executable = str(mac) if mac.is_file() else shutil.which('google-chrome') or shutil.which('google-chrome-stable')
    if not executable:
        raise ValueError('This pilot needs Google Chrome installed')
    return executable


@contextmanager
def research_browser(store, *, launch=False):
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError:
        raise ValueError('Install browser support with: uv sync --extra browser') from None
    profile = chrome_profile(store)
    with sync_playwright() as driver:
        browser = None
        try:
            browser = driver.chromium.connect_over_cdp(_endpoint(profile), timeout=3000)
        except (ValueError, Error):
            if not launch:
                raise ResearchBrowserClosed(BROWSER_CLOSED_MESSAGE) from None
            subprocess.Popen([
                _chrome_executable(), f'--user-data-dir={profile}',
                '--remote-debugging-address=127.0.0.1', '--remote-debugging-port=0',
                '--no-first-run', '--no-default-browser-check', 'about:blank',
            ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                try:
                    browser = driver.chromium.connect_over_cdp(_endpoint(profile), timeout=1000)
                    break
                except (ValueError, Error):
                    time.sleep(.2)
            if browser is None:
                raise ValueError('Chrome did not become ready. Close the dedicated research window and retry --open')
        # Disconnecting Playwright leaves the separately launched Chrome open,
        # including when a run needs the user to renew their login.
        yield browser.contexts[0]


def _navigate(page, url, *, refresh=False, should_stop=None):
    from playwright.sync_api import Error, TimeoutError
    loaded = []
    def ready():
        loaded.append(True)
    if should_stop:
        page.on('domcontentloaded', ready)
    try:
        _check_stop(should_stop)
        deadline = time.monotonic() + 30
        try:
            options = {'wait_until': 'domcontentloaded', 'timeout': 250 if should_stop else 30_000}
            if refresh:
                page.reload(**options)
            else:
                page.goto(url, **options)
        except TimeoutError:
            if not should_stop:
                raise
            # Navigation continues after the short Playwright wait times out.
            # Pump events on this worker thread so Stop can interrupt it.
            while not loaded and time.monotonic() < deadline:
                _check_stop(should_stop)
                page.wait_for_timeout(100)
            _check_stop(should_stop)
            if not loaded:
                _stop_loading(page)
                raise
        _check_stop(should_stop)
    except CollectionStopped:
        _stop_loading(page)
        raise
    except Error:
        if not site_problem(page):
            raise ValueError('Chrome could not finish loading Merrill. Its window is still open; check the connection or login and retry.') from None
    finally:
        if should_stop:
            page.remove_listener('domcontentloaded', ready)


def _story_page(context, ticker, *, should_stop=None):
    target = story_url(ticker)
    page = next((p for p in context.pages if is_story_page(p.url, ticker)), None)
    if page is None:
        page = context.new_page()
        _navigate(page, target, should_stop=should_stop)
    else:
        # Stock Story moves its address to the chapter being read (…/NVDA/5), and a reload
        # there starts at that chapter, without the earlier ones that hold the report links.
        # Go back to the first chapter, then load it fresh.
        if page.url != target:
            _navigate(page, target, should_stop=should_stop)
        _navigate(page, target, refresh=True, should_stop=should_stop)
    return page


def site_problem(page):
    parsed = urlparse(page.url)
    if parsed.hostname == 'notice.ml.bac-assets.com' and parsed.path == '/olui2/sched/sitedown.htm':
        return 'Merrill is temporarily unavailable for scheduled maintenance. Check the Chrome window and retry when service returns.'
    return ''


def open_research_browser(store, ticker):
    ticker = ticker_symbol(ticker)
    with research_browser(store, launch=True) as context:
        page = next((p for p in context.pages if is_story_page(p.url, ticker)), None)
        if page is None:
            # Opening the normal sign-in page works even when an unauthenticated
            # deep link is rejected. The collector opens Stock Story after login.
            page = next((p for p in context.pages if p.url == 'about:blank'), None) or context.new_page()
            _navigate(page, ORIGIN + '/')
        page.bring_to_front()
        problem = site_problem(page)
    return {'status': 'site_unavailable' if problem else 'browser_open', 'ticker': ticker,
            **({'error': problem} if problem else {}),
            'message': ('Retry --open when Merrill is available, then sign in yourself.' if problem else
                        'Sign in to Merrill in the separate Chrome window and complete any 2FA. Then run this command again without --open.')}


def _merrill_url(value):
    parsed = urlparse(value)
    if (parsed.scheme != 'https' or parsed.hostname != 'olui2.fs.ml.com'
            or parsed.port not in {None, 443} or parsed.username or parsed.password or parsed.fragment):
        raise ValueError('This needs a Merrill research document URL')
    return parsed


def document_url(loader_url):
    """Accept only the report viewer's observed same-origin document endpoint."""
    parsed = _merrill_url(loader_url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    if parsed.path != LOADER_PATH or set(query) != {'src'} or len(query['src']) != 1:
        raise ValueError('This needs a Merrill Stock Story report link')
    resource = urljoin(ORIGIN, query['src'][0])
    target = _merrill_url(resource)
    options = parse_qs(target.query, keep_blank_values=True)
    if (not re.fullmatch(re.escape(DOCUMENT_PATH) + r'[A-Za-z0-9-]+', unquote(target.path))
            or set(options) - {'hasBofAResearchAccess'}
            or any(values not in (['true'], ['false']) for values in options.values())):
        raise ValueError('This needs a Merrill research PDF document, not another account page')
    return resource


def report_links(page, ticker, seen=()):
    """The three named report links. `seen` holds links found while scrolling: Stock Story
    removes earlier chapters as later ones load, so by the end they may be gone from the page."""
    if not is_story_page(page.url, ticker):
        raise ValueError('Merrill needs login or the requested Stock Story page. Complete login in Chrome, then retry.')
    anchors = list(seen) + page.locator('a').evaluate_all(
        '(nodes) => nodes.map(a => ({label: a.innerText, url: a.href}))')
    # One entry per document. A Story can link two reports from one publisher in different
    # chapters; each is checked on its own, like any other report.
    reports = {}
    for anchor in anchors:
        provider = REPORT_LABELS.get(' '.join(anchor['label'].split()))
        if provider:
            resource = document_url(anchor['url'])
            reports.setdefault(resource, {'provider': provider, 'source_url': anchor['url'], 'document_url': resource})
    if not reports:
        raise ValueError('The Stock Story report links are unavailable. Complete login in Chrome or check whether Merrill changed the page.')
    return list(reports.values())


# Scrolling pace, in milliseconds of page time. Stock Story loads chapters and report cards
# lazily as they come into view, so the collector moves like a careful reader: a short
# step, a pause, and a wait for whatever just appeared to stop changing.
SCROLL_STEP = 0.4             # fraction of the visible height per step
SCROLL_PAUSE_MS = 1200        # after every step
SCROLL_LOADING_MS = 5000      # at most, extra, while content that just appeared keeps changing
SCROLL_QUIET_MS = 1000        # content counts as loaded after this long without change
SCROLL_BOTTOM_MS = 4000       # at the end, with all three report links found
SCROLL_BOTTOM_MISSING_MS = 10000  # at the end, while a report link is still missing
SCROLL_LIMIT_MS = 300_000     # the whole Story; bounded even if the page never stops growing


def load_report_section(page, ticker, *, should_stop=None):
    """Visit the whole Story in small steps, then wait for lazy content to settle.

    Stock Story can scroll inside an app container instead of the document.
    Include visible scroll containers and re-discover them as chapters load.
    Finding three report links alone does not mean the Story is fully loaded.
    """
    scroll = '''({mode, step, labels}) => {
        const root = document.scrollingElement;
        const nodes = [...new Set([root, ...document.querySelectorAll('body *')])].filter(el => {
            if (!el) return false;
            const box = el.getBoundingClientRect();
            return el === root || (box.width > 200 && box.height > 150 &&
                box.bottom > 0 && box.top < innerHeight &&
                /auto|scroll/.test(getComputedStyle(el).overflowY) && el.scrollHeight > el.clientHeight + 4);
        });
        if (mode !== 'look') for (const el of nodes) el.scrollTo({top: mode === 'reset' ? 0 :
            Math.min(el.scrollTop + Math.max(120, el.clientHeight * step), el.scrollHeight), behavior: 'instant'});
        const links = [...document.querySelectorAll('a')].filter(a =>
            labels.includes(a.innerText.replace(/\\s+/g, ' ').trim()));
        return {
            links: links.map(a => ({label: a.innerText, url: a.href})),
            bottom: nodes.every(el => el.scrollTop + el.clientHeight >= el.scrollHeight - 4),
            signature: JSON.stringify([nodes.map(el => [el.scrollHeight, el.clientHeight, Math.round(el.scrollTop)]),
                document.body.innerText.length, links.map(a => a.href)]),
            providers: new Set(links.map(a => a.innerText.replace(/\\s+/g, ' ').trim())).size
        };
    }'''
    waited = 0

    def pause(ms):
        nonlocal waited
        for _ in range(max(1, ms // 100)):
            _check_stop(should_stop)
            if waited >= SCROLL_LIMIT_MS:
                raise ValueError('The Merrill Stock Story page did not finish loading after scrolling. Check Chrome and retry; no PDFs were downloaded.')
            page.wait_for_timeout(100)
            waited += 100

    seen = {}  # (label, url) -> link, for every named report link that has been on the page

    def look(mode='look'):
        _check_stop(should_stop)
        result = page.evaluate(scroll, {'mode': mode, 'step': SCROLL_STEP, 'labels': list(REPORT_LABELS)})
        for link in result.get('links') or []:
            seen.setdefault((' '.join(link['label'].split()), link['url']), link)
        return result

    def settle(limit):
        """Wait until the page stops changing for SCROLL_QUIET_MS, or `limit` ms pass."""
        last, quiet, spent = look(), 0, 0
        while spent < limit and quiet < SCROLL_QUIET_MS:
            pause(250)
            spent += 250
            now = look()
            quiet = quiet + 250 if now['signature'] == last['signature'] else 0
            last = now
        return last

    look('reset')
    pause(SCROLL_PAUSE_MS)
    while True:
        look('step')
        pause(SCROLL_PAUSE_MS)
        snapshot = settle(SCROLL_LOADING_MS)
        if not snapshot['bottom']:
            continue
        # At the end: give late chapters and report cards time to arrive. Absent providers may
        # be legitimate, so wait longer for them, then record them missing and keep it partial.
        found = len({label for label, _ in seen})
        pause(SCROLL_BOTTOM_MS if found >= len(REPORT_LABELS) else SCROLL_BOTTOM_MISSING_MS)
        final = settle(SCROLL_LOADING_MS)
        if final['bottom'] and final['signature'] == snapshot['signature']:
            return list(seen.values())


def download_pdf(page, url, *, should_stop=None):
    """Read the linked PDF through Chrome itself, preserving its network session."""
    # The viewer URL returns the original application/pdf response. Its server
    # supplies access the underlying document endpoint does not grant directly.
    # Revalidate the complete viewer link at the network boundary.
    document_url(url)
    fetch_pdf = '''async ({url, maxBytes}, controller) => {
        const timeout = setTimeout(() => controller.abort(), 30000);
        try {
            const response = await fetch(url, {
                credentials: "same-origin", redirect: "error", cache: "no-store", signal: controller.signal
            });
            if (response.status !== 200) return {error: "http", status: response.status};
            if (Number(response.headers.get("content-length")) > maxBytes) return {error: "size"};
            const reader = response.body.getReader();
            const chunks = [];
            let size = 0;
            while (true) {
                const {done, value} = await reader.read();
                if (done) break;
                size += value.byteLength;
                if (size > maxBytes) { await reader.cancel(); return {error: "size"}; }
                chunks.push(value);
            }
            let binary = "";
            for (const chunk of chunks) {
                for (let i = 0; i < chunk.length; i += 8192)
                    binary += String.fromCharCode(...chunk.subarray(i, i + 8192));
            }
            return {data: btoa(binary)};
        } catch (_) {
            return {error: "network"};
        } finally {
            clearTimeout(timeout);
        }
    }'''
    args = {'url': url, 'maxBytes': MAX_PDF_BYTES}
    _check_stop(should_stop)
    if not should_stop:
        result = page.evaluate(f'args => ({fetch_pdf})(args, new AbortController())', args)
    else:
        key = '__holdviewMerrill_' + uid()
        page.evaluate('''({key, args}) => {
            const task = {controller: new AbortController(), result: null};
            window[key] = task;
            (''' + fetch_pdf + ''')(args, task.controller).then(
                result => {task.result = result;}, () => {task.result = {error: "network"};});
        }''', {'key': key, 'args': args})
        try:
            deadline = time.monotonic() + 32
            result = None
            while result is None and time.monotonic() < deadline:
                _check_stop(should_stop)
                result = page.evaluate('key => window[key]?.result || null', key)
                if result is None:
                    page.wait_for_timeout(150)
            _check_stop(should_stop)
            result = result or {'error': 'network'}
        finally:
            try:
                page.evaluate('key => {window[key]?.controller.abort(); delete window[key];}', key)
            except Exception:
                pass  # A closed/navigated tab must not mask cancellation.
    if result.get('error') == 'http':
        raise ValueError(f"Merrill returned HTTP {result['status']}; login or report access may need attention")
    if result.get('error') == 'size':
        raise ValueError('PDF exceeds the 30 MB local upload limit')
    if result.get('error'):
        raise ValueError('Chrome could not read the research PDF; the request timed out, redirected, or needs renewed login')
    return base64.b64decode(result['data'], validate=True)


def _report_date(text, provider, today):
    patterns = {
        'Morningstar': r'Report as of\s+(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})',
        'CFRA': r'Stock Report\s*\|\s*([A-Za-z]+\s+\d{1,2},\s*\d{4})',
        'BofA': r'(?:^|\n)\s*(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\s*(?:\n|$)',
    }
    if provider == 'BofA':
        # BofA's right-hand Stock Data/date column is extracted after the main
        # article. Its printed Timestamp is an explicit publication label.
        header = text[:30_000]
        found = re.findall(r'\bTimestamp:\s*(\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})', header, re.I)
        if not found:
            found = re.findall(patterns[provider], header, re.I)
    else:
        found = re.findall(patterns[provider], text[:3000], re.I)
    dates = set()
    for value in found:
        for form in ('%d %b %Y', '%d %B %Y', '%B %d, %Y', '%b %d, %Y'):
            try:
                day = datetime.strptime(' '.join(value.split()), form).date()
            except ValueError:
                continue
            if day <= today:
                dates.add(day.isoformat())
            break
    return next(iter(dates)) if len(dates) == 1 else ''


def import_report(store, ticker, report, data, *, captured=None):
    """Keep original bytes; reject login HTML, unrelated reports and ambiguity."""
    ticker = ticker_symbol(ticker)
    document_url(report['source_url'])
    if not isinstance(data, bytes) or not data.startswith(b'%PDF-') or len(data) > MAX_PDF_BYTES:
        raise ValueError('Merrill did not return an original PDF within the 30 MB limit; login may need renewal')
    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted and not reader.decrypt(''):
        raise ValueError('This needs an unlocked Merrill research PDF')
    if not reader.pages:
        raise ValueError('Merrill returned a PDF without pages')
    text = reader.pages[0].extract_text() or ''
    provider = report['provider']
    signatures = {'Morningstar': r'Morningstar\s+Equity\s+Analyst\s+Report',
                  'CFRA': r'\bCFRA\b', 'BofA': r'(?:BofA\s+(?:(?:GLOBAL\s+)?RESEARCH|Securities)|Bank of America)'}
    if provider not in signatures or not re.search(signatures[provider], text[:6000], re.I):
        raise ReportUnconfirmed(f'The first page does not name {provider} as the publisher, so this may not be the linked report')
    symbol = re.escape(ticker) + r'(?![A-Za-z0-9.-])'
    ticker_labels = [r'(?:Trading Symbol|Ticker|Symbol)\s*:\s*' + symbol]
    if provider == 'CFRA':
        from .inbox_identity import EXCHANGE  # "NasdaqGS : AAPL", "NYSE American : X"
        ticker_labels.append(EXCHANGE + r'\s*:\s*' + symbol)
    elif provider == 'Morningstar':
        ticker_labels.append(r'(?m)^.{2,120}\s+' + symbol + r'\s+[Q★☆]{1,5}\b')
    else:
        ticker_labels.extend([
            r'BofA Ticker\s*/\s*Exchange\s+' + symbol + r'\s*/',
            r'Bloomberg\s*/\s*Reuters\s+' + symbol + r'\s+US\s*/',
        ])
    header = text[:30_000] if provider == 'BofA' else text[:2000]
    if not any(re.search(pattern, header) for pattern in ticker_labels):
        raise ReportUnconfirmed(f'The first page does not show {ticker} as its ticker, so it may cover another company or a whole industry')
    return _save_report(store, ticker, report, data, text, captured=captured)


def _save_report(store, ticker, report, data, text, *, captured=None):
    from .research import upload_pdf
    provider = report['provider']
    captured = captured or now()
    details = {'tickers': ticker, 'provider': provider,
               'report_type': 'Equity Analyst Report' if provider == 'Morningstar' else 'Stock Report' if provider == 'CFRA' else 'Global Research Report',
               'report_date': _report_date(text, provider, store.today())}
    return upload_pdf(store, f'{ticker} - {provider} research.pdf', data,
                      source_url=report['source_url'], captured=captured, details=details)


def _document_path(url):
    return urlparse(document_url(url)).path


def _review_rows(store):
    return store.rows(REVIEW_INDEX) if store.path(REVIEW_INDEX).exists() else []


def _reviewed_report(store, ticker, report):
    """The open or discarded review for this Merrill document, so a run does not download it again."""
    if report['provider'] in UPDATED_IN_PLACE:
        return None  # Same link, possibly a new report: download it and compare its content.
    try:
        target = _document_path(report['source_url'])
    except ValueError:
        return None
    return next((row for row in reversed(_review_rows(store)) if row['ticker'] == ticker
                 and row['provider'] == report['provider'] and row['document_path'] == target
                 and row['status'] in {'pending', 'discarded'}), None)


def hold_for_review(store, ticker, report, data, reason):
    """Keep an unconfirmed PDF's original bytes for the user to check, outside the research library."""
    checksum = digest(data)
    with store.lock:
        rows = _review_rows(store)
        # The same bytes seen again keep their earlier review, including a discard.
        row = next((r for r in rows if r['hash'] == checksum and r['ticker'] == ticker
                    and r['status'] in {'pending', 'discarded'}), None)
        if row:
            return row
        rel = f"research/review/{ticker}/{store.today().isoformat()} - {report['provider']} - {checksum[:10]}.pdf"
        path = store.path(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_bytes(data)
        row = {'id': uid(), 'ticker': ticker, 'provider': report['provider'], 'source_url': report['source_url'],
               'document_path': _document_path(report['source_url']), 'path': rel, 'hash': checksum,
               'reason': reason, 'captured': now(), 'status': 'pending', 'decided': '', 'library_path': ''}
        store.put_rows(REVIEW_INDEX, rows + [row], REVIEW_FIELDS)
        return row


def decide_review(store, review_id, decision):
    """Keep adds the PDF to the stock's research as the user's call; discard leaves it out for good."""
    if decision not in {'keep', 'discard'}:
        raise ValueError('Choose keep or discard')
    with store.lock:
        rows = _review_rows(store)
        row = next((r for r in rows if r['id'] == review_id), None)
        if not row:
            raise ValueError('That flagged report is no longer waiting for a decision')
        if row['status'] != 'pending':
            return row
        if decision == 'keep':
            data = store.path(row['path']).read_bytes()
            if digest(data) != row['hash']:
                raise ValueError('The flagged PDF changed on disk; it was not added')
            saved = _save_report(store, row['ticker'], {'provider': row['provider'], 'source_url': row['source_url']}, data,
                                 PdfReader(io.BytesIO(data)).pages[0].extract_text() or '', captured=row['captured'])
            index = store.rows('research/index.csv')
            for item in index:
                if item['path'] == saved['path']:
                    item['ticker_check'] = 'kept by you after review'
            store.put_rows('research/index.csv', index, list(dict.fromkeys(k for item in index for k in item)))
            row.update(status='kept', library_path=saved['path'])
        else:
            row['status'] = 'discarded'
        row['decided'] = now()
        store.put_rows(REVIEW_INDEX, rows, REVIEW_FIELDS)
        return row


def _cached_report(store, ticker, report):
    """Return an intact, already-imported report matching this Merrill document URL."""
    if report['provider'] in UPDATED_IN_PLACE:
        return None
    try:
        target_doc = _document_path(report['source_url'])
    except ValueError:
        return None
    for row in reversed(store.rows('research/index.csv')):
        tickers = {t.strip().upper() for t in (row.get('tickers') or '').split(',') if t.strip()}
        if ticker not in tickers or row.get('provider') != report['provider']:
            continue
        source = row.get('source_url') or ''
        try:
            same_doc = bool(source) and _document_path(source) == target_doc
        except ValueError:
            same_doc = source == report['source_url']
        if not same_doc or not row.get('path'):
            continue
        file_path = store.path(row['path'])
        if file_path.is_file() and (not row.get('hash') or digest(file_path.read_bytes()) == row['hash']):
            return row
    return None


def _finish_collection(store, result):
    import json
    result['finished'] = now()
    result['run'] = f"research/collections/{result['ticker']}-{uid()}.json"
    store.write(result['run'], json.dumps(result, indent=2), immutable=True)
    return result


def collect_reports(store, ticker, *, capture_story=False, incremental=True, should_stop=None, on_progress=None):
    ticker = ticker_symbol(ticker)
    result = {'ticker': ticker, 'started': now(), 'status': 'running', 'reports': [], 'missing': [],
              'capture_story': bool(capture_story)}
    cancel = {'should_stop': should_stop} if should_stop else {}
    def progress(text):
        _check_stop(should_stop)
        if on_progress:
            on_progress(text)
    try:
        progress(f'Opening {ticker} Stock Story in Chrome')
        with research_browser(store) as context:
            try:
                page = _story_page(context, ticker, **cancel)
            except ValueError as exc:
                result.update(status='needs_attention', error=str(exc))
                return _finish_collection(store, result)
            _check_stop(should_stop)
            problem = site_problem(page)
            if problem:
                result.update(status='site_unavailable', error=problem)
                return _finish_collection(store, result)
            if not is_story_page(page.url, ticker):
                result.update(status='login_required', error='Complete Merrill login in the separate Chrome window, then Continue in chat.')
                page.bring_to_front()
                return _finish_collection(store, result)
            progress(f'Scrolling through {ticker} and waiting for all chapters and report links to load')
            # Failure to finish the scroll is a real incomplete collection, not
            # a reason to download whatever happens to be visible already.
            try:
                seen = load_report_section(page, ticker, **cancel)
            except CollectionStopped:
                raise
            except Exception as exc:
                message = str(exc) if isinstance(exc, ValueError) else 'Chrome could not finish loading the Stock Story page; check Chrome and retry'
                result.update(status='needs_attention', error=message)
                return _finish_collection(store, result)
            _check_stop(should_stop)
            reports = report_links(page, ticker, seen or ())
            result['missing'] = sorted(set(REPORT_LABELS.values()) - {r['provider'] for r in reports})
            for report in reports:
                reviewed = _reviewed_report(store, ticker, report)
                if reviewed:
                    result['reports'].append({'provider': report['provider'], 'source_url': report['source_url'],
                                              'status': 'unconfirmed' if reviewed['status'] == 'pending' else 'discarded',
                                              'review_id': reviewed['id'], 'path': reviewed['path'], 'error': reviewed['reason']})
                    progress(f"{ticker} · {report['provider']}: " + ('saved for review' if reviewed['status'] == 'pending' else 'discarded earlier'))
                    continue
                cached = _cached_report(store, ticker, report) if incremental else None
                if cached:
                    result['reports'].append({
                        'provider': report['provider'], 'source_url': report['source_url'],
                        'status': 'unchanged', 'path': cached['path'],
                        'hash': cached.get('hash', ''), 'report_date': cached.get('report_date', ''),
                    })
                    progress(f"{ticker} · {report['provider']}: cached (no update)")
                    continue
                progress(f"Downloading {ticker} · {report['provider']} PDF")
                try:
                    data = download_pdf(page, report['source_url'], **cancel)
                    _check_stop(should_stop)
                    saved = import_report(store, ticker, report, data)
                    result['reports'].append({'provider': report['provider'], 'source_url': report['source_url'],
                                              'status': 'unchanged' if saved['duplicate'] else 'imported',
                                              **{k: saved[k] for k in ('path', 'hash', 'report_date')}})
                    progress(f"{ticker} · {report['provider']}: {'already saved' if saved['duplicate'] else 'imported'}")
                except CollectionStopped:
                    raise
                except ReportUnconfirmed as exc:
                    held = hold_for_review(store, ticker, report, data, str(exc))
                    pending = held['status'] == 'pending'
                    result['reports'].append({'provider': report['provider'], 'source_url': report['source_url'],
                                              'status': 'unconfirmed' if pending else 'discarded', 'review_id': held['id'],
                                              'path': held['path'], 'error': held['reason']})
                    progress(f"{ticker} · {report['provider']}: " + ('saved for review' if pending else 'discarded earlier'))
                except Exception as exc:
                    # Browser error strings can contain request headers or URL tokens.
                    message = str(exc) if isinstance(exc, ValueError) else 'The report could not be downloaded or parsed; check Chrome and retry'
                    result['reports'].append({'provider': report['provider'], 'source_url': report['source_url'],
                                              'status': 'error', 'error': message})
                    progress(f"{ticker} · {report['provider']}: {message}")
            if capture_story:
                progress(f'Checking {ticker} Stock Story (.mhtml)')
                try:
                    from .web_capture import upload_web_capture
                    session = context.new_cdp_session(page)
                    try:
                        data = session.send('Page.captureSnapshot', {'format': 'mhtml'})['data'].encode()
                    finally:
                        session.detach()
                    _check_stop(should_stop)
                    saved = upload_web_capture(store, f'{ticker} Stock Story.mhtml', data, ticker=ticker,
                                               source_url=story_url(ticker), captured=now(), dedupe_text=incremental)
                    result['story'] = {k: saved[k] for k in ('archive', 'context', 'hash', 'duplicate')}
                    progress(f"{ticker} · Stock Story: {'cached (no update)' if saved['duplicate'] else 'saved'}")
                except CollectionStopped:
                    raise
                except Exception:
                    result['story'] = {'error': 'Chrome could not archive the Stock Story page; downloaded PDF results are preserved'}
        _check_stop(should_stop)
    except CollectionStopped:
        result.update(status='stopped')
        return _finish_collection(store, result)
    except ResearchBrowserClosed as exc:
        result.update(status='login_required', error=str(exc), browser_closed=True)
        return _finish_collection(store, result)
    except ValueError as exc:
        result.update(status='needs_attention', error=str(exc))
        return _finish_collection(store, result)
    failed = (result['missing'] or any(r['status'] == 'error' for r in result['reports'])
              or result.get('story', {}).get('error'))
    # A report saved for the user to check is finished work waiting on their decision, not a
    # failure: retrying would only find the same report again.
    waiting = any(r['status'] == 'unconfirmed' for r in result['reports'])
    result['status'] = 'partial' if failed else 'needs_review' if waiting else 'completed'
    return _finish_collection(store, result)
