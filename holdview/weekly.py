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
    notify = progress or (lambda phase, message, *counts: None)
    notify('prices', 'Checking latest available market prices…')
    from .claims.store import claims
    positions = store.snapshot()['positions']
    active = {r['ticker'] for r in positions if r.get('active_ticker') != 'false'}
    inactive = {r['ticker']:r for r in positions if r.get('active_ticker') == 'false' and r['ticker'] not in active and r['asset_type'] not in {'cash','money_market'}}
    claim_tickers = {r['ticker'] for r in claims(store) if r['ticker']} | {r['benchmark'] for r in claims(store) if r['ticker']}
    existing = {h['ticker'] for h in portfolio(store)['holdings'] if h.get('asset_type') not in {'cash','money_market'} and h.get('active_ticker') != 'false'} | {r['ticker'] for r in store.rows('watchlist.csv')} | {'SPY'} if claim_tickers else set()
    prices = refresh_many(store, sorted((existing | claim_tickers)-inactive.keys())) if claim_tickers else refresh_many(store)
    statuses = {}
    contact_ready = sec_contact_ready(store)
    tickers = sorted(set(prices['results']) | set(prices['errors']))
    for index, ticker in enumerate(tickers, 1):
        notify('filings', f'Checking SEC filings · {ticker} · {index} of {len(tickers)}' if contact_ready else 'Prices checked. Optional SEC filing checks skipped—not set up.', index - 1, len(tickers))
        result = prices['results'].get(ticker, {})
        statuses[ticker] = {'prices': 'error' if ticker in prices['errors'] else 'cached' if result.get('cached') else 'updated',
                            'price_error': prices['errors'].get(ticker, '')}
        if ticker == 'SPY':
            statuses[ticker]['filings'] = 'skipped: benchmark ETF'
        elif not contact_ready:
            statuses[ticker]['filings'] = 'skipped: set SEC contact to fetch filings and sectors'
        else:
            try:
                fetched = refresh_filings(store, ticker)
                statuses[ticker].update(filings='updated', filing_count=fetched['filings'], sector=fetched['sector'])
            except ValueError as exc:
                statuses[ticker].update(filings='error', filing_error=str(exc))
        if contact_ready and ticker != 'SPY':
            time.sleep(.12)  # Pace actual SEC requests, not skipped checks.
    for ticker,row in inactive.items():
        statuses[ticker] = {'prices':'skipped','price_skip_reason':'no_active_ticker',
                           'name':row.get('description') or ticker,'identifier':row.get('cusip') or ticker,
                           'price_note':'No active ticker was supplied in the import. The imported holding and value are preserved.',
                           'filings':'skipped: no active ticker in import'}
    from .signals import reading
    notify('signals', 'Updating trend calculations from saved prices…')
    p = portfolio(store, raw=True)
    signals = {}
    for entry in p['queue']:
        ticker = entry['ticker']
        try:
            result = reading(store, ticker, interval='1d', source='', portfolio=p, log_source='batch')
            signals[ticker] = {'bar': result['bar'], 'label': result['label']}
        except ValueError as exc:
            signals[ticker] = {'error': str(exc)}
    from .following.service import refresh as refresh_following
    from .claims.scoring import score_all
    if claim_tickers:
        score_all(store,persist=True)
    notify('following', 'Checking enabled disclosure sources…')
    return {'tickers': statuses, 'signals': signals, 'following': refresh_following(store, p=p), **prices}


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
        run['status'] = 'cancelled' if stop.is_set() else 'completed'
        self._save(run)

    def list(self):
        with self.lock:
            saved = {r['id']: r for r in self.store.records('reviews') if r.get('kind') == 'weekly_batch'}
            for ident, run in saved.items():
                if ident not in self.runs and run['status'] in {'queued', 'running'}:
                    run['status'] = 'interrupted'
            return json.loads(json.dumps(sorted(saved.values(), key=lambda r: r['created'], reverse=True)[:5]))

    def stop(self, ident):
        if ident not in self.stops:
            raise ValueError('This batch is no longer running')
        self.stops[ident].set()
        return {'message': 'Stopping the batch'}
