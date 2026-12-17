"""Bounded weekly refresh and review runs; each holding keeps its own result."""
import json
import threading
import time

from .market import refresh_many, refresh_filings
from .onboarding import sec_contact_ready
from .portfolio import portfolio
from .store import markdown_record, now, uid
from .web_sources import saved_web_sources
from .evidence_matches import confirmed_sources


PREFERENCE_KEYS = {'agent', 'model', 'effort', 'depth', 'roles', 'role_models', 'role_efforts', 'web'}


def workflow_defaults(store, kind='review'):
    if kind not in {'review', 'brief'}:
        raise ValueError('this needs review or brief defaults')
    path = store.path(('reviews' if kind == 'review' else 'briefs') + '/defaults.json')
    fallback = {'agent':'codex', 'depth':'panel', 'roles':{r:'codex' for r in ('bull','bear','risk')}, 'web':False} if kind == 'review' else {'depth':'single', 'web':True}
    return json.loads(path.read_text()) if path.exists() else fallback


def review_defaults(store):
    return workflow_defaults(store, 'review')


def save_defaults(store, data, kind='review'):
    if kind not in {'review', 'brief'}:
        raise ValueError('this needs review or brief defaults')
    keys = PREFERENCE_KEYS if kind == 'review' else {'agent','model','effort','depth','web'}
    values = {k:v for k,v in data.items() if k in keys}
    store.write(('reviews' if kind == 'review' else 'briefs') + '/defaults.json', json.dumps(values))


def refresh_all(store, *, progress=None):
    import inspect
    from concurrent.futures import ThreadPoolExecutor, as_completed
    notify = progress or (lambda phase, message, *counts: None)
    notify('prices', 'Checking latest available market prices…')
    from .claims.store import claims
    positions = store.snapshot()['positions']
    active = {r['ticker'] for r in positions if r.get('active_ticker') != 'false'}
    inactive = {r['ticker']:r for r in positions if r.get('active_ticker') == 'false' and r['ticker'] not in active and r['asset_type'] not in {'cash','money_market'}}
    claim_tickers = {r['ticker'] for r in claims(store) if r['ticker']} | {r['benchmark'] for r in claims(store) if r['ticker']}
    existing = {h['ticker'] for h in portfolio(store)['holdings'] if h.get('asset_type') not in {'cash','money_market'} and h.get('active_ticker') != 'false'} | {r['ticker'] for r in store.rows('watchlist.csv')} | {'SPY'} if claim_tickers else set()
    target_tickers = sorted((existing | claim_tickers) - inactive.keys()) if claim_tickers else None
    rm_params = inspect.signature(refresh_many).parameters
    rm_kwargs = {}
    if 'progress' in rm_params:
        rm_kwargs['progress'] = lambda done, tot, sym: notify('prices', f'Checking market prices · {sym} · {done} of {tot}', done, tot)
    if target_tickers is not None:
        prices = refresh_many(store, target_tickers, **rm_kwargs)
    else:
        prices = refresh_many(store, **rm_kwargs)
    statuses = {}
    contact_ready = sec_contact_ready(store)
    tickers = sorted(set(prices['results']) | set(prices['errors']))
    sec_lock = threading.Lock()
    sec_last = [0.0]

    # Broker exports often leave funds 'unclassified'; asset-types.csv holds the confirmed type.
    asset_types = {r['ticker']: r['asset_type'] for r in store.rows('asset-types.csv')}
    etf_tickers = {
        str(r.get('ticker') or '').upper()
        for r in positions
        if asset_types.get(r.get('ticker'), r.get('asset_type')) in {'etf', 'fund', 'bond_fund'} and r.get('ticker')
    }

    def _check_one_filing(ticker):
        result = prices['results'].get(ticker, {})
        row_status = {
            'prices': 'error' if ticker in prices['errors'] else 'cached' if result.get('cached') else 'updated',
            'price_error': prices['errors'].get(ticker, ''),
        }
        if ticker == 'SPY' or ticker in etf_tickers:
            row_status['filings'] = 'skipped: ETF/fund' if ticker in etf_tickers else 'skipped: benchmark ETF'
            return ticker, row_status
        if not contact_ready:
            row_status['filings'] = 'skipped: set SEC contact to fetch filings and sectors'
            return ticker, row_status
        with sec_lock:
            wait = 0.13 - (time.monotonic() - sec_last[0])
            if wait > 0:
                time.sleep(wait)
            sec_last[0] = time.monotonic()
        try:
            fetched = refresh_filings(store, ticker, max_age_seconds=21600)
            row_status.update(filings='updated', filing_count=fetched['filings'], sector=fetched['sector'])
        except ValueError as exc:
            row_status.update(filings='error', filing_error=str(exc))
        return ticker, row_status

    if not tickers:
        pass
    elif not contact_ready:
        notify('filings', 'Prices checked. Optional SEC filing checks skipped—not set up.', 0, len(tickers))
        for ticker in tickers:
            _, statuses[ticker] = _check_one_filing(ticker)
    else:
        total_filings = len(tickers)
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(_check_one_filing, t): t for t in tickers}
            done = 0
            for future in as_completed(futures):
                ticker, row_status = future.result()
                statuses[ticker] = row_status
                done += 1
                notify('filings', f'Checking SEC filings · {ticker} · {done} of {total_filings}', done, total_filings)
    for ticker,row in inactive.items():
        statuses[ticker] = {'prices':'skipped','price_skip_reason':'no_active_ticker',
                           'name':row.get('description') or ticker,'identifier':row.get('cusip') or ticker,
                           'price_note':'No active ticker was supplied in the import. The imported holding and value are preserved.',
                           'filings':'skipped: no active ticker in import'}
    from .signals import reading
    p = portfolio(store, raw=True)
    queue_len = len(p['queue'])
    notify('signals', f'Updating trend calculations ({queue_len} holdings)…', 0, queue_len or 1)
    signals = {}
    for idx, entry in enumerate(p['queue'], 1):
        ticker = entry['ticker']
        try:
            result = reading(store, ticker, interval='1d', source='', portfolio=p, log_source='batch')
            signals[ticker] = {'bar': result['bar'], 'label': result['label']}
        except ValueError as exc:
            signals[ticker] = {'error': str(exc)}
        if idx == queue_len or idx % 5 == 0:
            notify('signals', f'Updating trend calculations · {idx} of {queue_len}', idx, queue_len)
    from .news import default_tickers, refresh_macro_news, refresh_news
    fallback_tickers = [t for t in tickers if t != 'SPY']
    top_news = default_tickers(store, max_count=None) or fallback_tickers
    top_stocks = default_tickers(store, max_count=12, stocks_only=True) or fallback_tickers
    notify('news', f'Checking latest news ({len(top_news)} holdings)…', 0, max(1, len(top_news)))
    news_result = refresh_news(
        store,
        top_news,
        max_age_seconds=3600,
        prioritize_overdue=True,
        progress=lambda done, tot, sym: notify('news', f'Checking news · {sym} · {done} of {tot}', done, tot),
    ) if top_news else {'updated': 0, 'items': 0, 'tickers': [], 'errors': [], 'coverage': {'total': 0, 'succeeded': 0, 'failed': 0, 'deferred': 0, 'deferred_tickers': []}}
    macro_result = refresh_macro_news(store, max_age_seconds=3600)
    from .news_net import resolve_recent_feed_urls
    url_resolve_result = resolve_recent_feed_urls(store, max_items=25)
    from .news_reader import prefetch_leads
    notify('news', 'Preparing clean reads of today\'s top stories…')
    try:
        reader_result = prefetch_leads(store)
    except (ValueError, OSError) as exc:
        reader_result = {'attempted': 0, 'readable': 0, 'error': str(exc)}
    from .fundamentals import refresh_fundamentals, refresh_macro_fundamentals, sync_earnings_calendar
    notify('fundamentals', f'Updating SEC XBRL & fundamentals ({len(top_stocks)} stocks)…', 0, max(1, len(top_stocks)))
    fund_result = refresh_fundamentals(
        store,
        top_stocks,
        progress=lambda done, tot, sym: notify('fundamentals', f'Updating fundamentals · {sym} · {done} of {tot}', done, tot),
    ) if top_stocks else {'updated': 0, 'tickers': [], 'errors': []}
    notify('calendar', f'Syncing earnings calendar ({len(top_stocks)} stocks)…', 0, max(1, len(top_stocks)))
    cal_result = sync_earnings_calendar(
        store,
        top_stocks,
        max_age_seconds=21600,
        progress=lambda done, tot, sym: notify('calendar', f'Syncing earnings calendar · {sym} · {done} of {tot}', done, tot),
    ) if top_stocks else {'updated': 0, 'errors': []}
    macro_fund_result = refresh_macro_fundamentals(store)
    from .following.service import refresh as refresh_following
    from .claims.scoring import score_all
    if claim_tickers:
        score_all(store,persist=True)
    notify('following', 'Checking enabled disclosure sources…')
    return {'tickers': statuses, 'signals': signals, 'news': news_result, 'macro_news': macro_result, 'reader': reader_result,
            'fundamentals': fund_result, 'calendar': cal_result, 'macro_fundamentals': macro_fund_result,
            'following': refresh_following(store, p=p), **prices}


class WeeklyReviews:
    def __init__(self, store, jobs):
        self.store, self.jobs = store, jobs
        self.runs, self.stops = {}, {}
        self.lock = threading.RLock()

    def start(self, data):
        with self.lock:
            if any(run['status'] in {'queued', 'running'} for run in self.runs.values()):
                raise ValueError('A weekly review is already running. Open it from Home.')
            queue = portfolio(self.store)['queue']
            eligible = {row['ticker'] for row in queue if row['needs_attention']}
            tickers = data.get('tickers') or [row['ticker'] for row in queue if row['needs_attention'] and row['status'] == 'needs_review'][:5]
            if not tickers or len(tickers) > 5 or len(set(tickers)) != len(tickers) or any(t not in eligible for t in tickers):
                raise ValueError('this needs one to five holdings from Needs a look')
            ident = uid()
            run = {'id': ident, 'kind': 'weekly_batch', 'created': now(), 'status': 'queued',
                   'items': [{'ticker': ticker, 'status': 'queued'} for ticker in tickers]}
            self.runs[ident], self.stops[ident] = run, threading.Event()
            self._save(run)
            threading.Thread(target=self._work, args=(ident,), daemon=True).start()
            return json.loads(json.dumps(run))

    def _save(self, run):
        self.store.write('reviews/batch-' + run['id'] + '.md', markdown_record(run, '# Weekly holding reviews\n\nEach holding has a separate saved review.'))

    def _work(self, ident):
        run, stop = self.runs[ident], self.stops[ident]
        run['status'] = 'running'
        for item in run['items']:
            if stop.is_set():
                item['status'] = 'cancelled'; continue
            try:
                sources = [s for s in saved_web_sources(self.store) if s['ticker'] == item['ticker'] and s['available']]
                source = next(iter(sources), None)
                job = self.jobs.submit('review', {**review_defaults(self.store), 'ticker': item['ticker'],
                                      'attachments': ([{'path': source['context']}] if source else []) + [{k:s[k] for k in ('path','hash')} for s in confirmed_sources(self.store,item['ticker'])]})
                item.update(status='running', job=job['id'])
                self._save(run)
                while job['status'] in {'queued', 'running'}:
                    if stop.wait(.2):
                        self.jobs.stop(job['id'])
                    job = self.jobs.get(job['id'])
                item.update(status=job['status'], path=job.get('path', ''), error=job.get('error', ''))
            except Exception as exc:
                item.update(status='failed', error=str(exc))
            self._save(run)
        # Completed only when every holding has its review; failures must not read as success.
        run['status'] = ('cancelled' if stop.is_set() else
                         'completed' if all(item['status'] == 'completed' for item in run['items']) else 'partial')
        self._save(run)

    def list(self):
        with self.lock:
            saved = {r['id']: r for r in self.store.records('reviews') if r.get('kind') == 'weekly_batch'}
            for ident, run in saved.items():
                if ident not in self.runs and run['status'] in {'queued', 'running'}:
                    run['status'] = 'interrupted'
                    for item in run.get('items', []):
                        if item.get('status') in {'queued', 'running'}:
                            item['status'] = 'interrupted'
            return json.loads(json.dumps(sorted(saved.values(), key=lambda r: r['created'], reverse=True)[:5]))

    def stop(self, ident):
        if ident not in self.stops:
            raise ValueError('This batch is no longer running')
        self.stops[ident].set()
        return {'message': 'Stopping the batch'}
