"""Session-aware market context and immutable evidence for a user-requested outlook."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import json
import math
import os
import threading
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .portfolio import out, portfolio
from .store import digest, markdown_record, uid
from . import vix

ET = ZoneInfo('America/New_York')
CACHE = 'research/market-outlook.json'
CALENDAR_URL = 'https://nfs.faireconomy.media/ff_calendar_thisweek.json'
CALENDAR_SOURCE = 'https://www.forexfactory.com/calendar'
INSTRUMENTS = [
    ('ES=F', 'S&P 500 futures', 'futures'), ('NQ=F', 'Nasdaq-100 futures', 'futures'),
    ('YM=F', 'Dow futures', 'futures'), ('^GSPC', 'S&P 500', 'index'),
    ('^NDX', 'Nasdaq-100', 'index'), ('^DJI', 'Dow', 'index'),
]
MAX_HOLDING_QUOTES = 80  # Largest positions first; keeps one refresh to a bounded number of requests.


def chart_url(symbol):
    return f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe="")}?range=1d&interval=1m'


def yahoo_symbol(ticker):
    """Broker tickers use class dots (BRK.B); Yahoo uses dashes (BRK-B)."""
    return str(ticker).strip().upper().replace('.', '-').replace('/', '-')


def holding_tickers(store):
    """Priced, active, non-cash holdings, largest first, for the portfolio movers card."""
    try:
        holdings = portfolio(store, raw=True).get('holdings') or []
    except Exception:
        return []
    rows = [h for h in holdings if h.get('asset_type') not in {'cash', 'money_market'}
            and h.get('active_ticker') != 'false' and h.get('ticker')]
    rows.sort(key=lambda h: float(h.get('value') or 0), reverse=True)
    return [h['ticker'] for h in rows[:MAX_HOLDING_QUOTES]]


def instant(value):
    try:
        value = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return value.astimezone(timezone.utc) if value.tzinfo else None
    except (ValueError, TypeError):
        return None


def market_session(current):
    from .claims.scoring import calendar, session
    day = current.astimezone(ET).date()
    try:
        cal = calendar()
        same = session(day.isoformat())
        if same:
            opened, closed = same
            phase = 'premarket' if current < opened else 'open' if current < closed else 'after_hours'
            key = cal.date_to_session(day.isoformat())
        else:
            key = cal.date_to_session(day.isoformat(), direction='next')
            opened, closed = session(str(key.date()))
            phase = 'closed'
        previous_close = cal.session_close(cal.previous_session(key)).to_pydatetime()
        next_key = cal.next_session(key) if current >= opened else key
        next_open = cal.session_open(next_key).to_pydatetime()
        return {'phase': phase, 'label': {'premarket': 'Premarket', 'open': 'Market open',
                'after_hours': 'After hours', 'closed': 'Regular market closed'}[phase],
                'date': day.isoformat(), 'open': opened.isoformat(), 'close': closed.isoformat(),
                'previous_close': previous_close.isoformat(), 'next_open': next_open.isoformat(),
                'source_url': 'https://www.nyse.com/markets/hours-calendars'}
    except (ValueError, KeyError, OverflowError):
        return {'phase': 'unknown', 'label': 'Session unavailable', 'date': day.isoformat(),
                'open': None, 'close': None, 'previous_close': None, 'next_open': None}


def fetch_public_json(url):
    request = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    with urlopen(request, timeout=8) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError('Market provider response was too large')
    return json.loads(data)


def parse_quote(symbol, payload, current):
    chart = payload.get('chart') or {}
    if chart.get('error') or not chart.get('result'):
        raise ValueError('Quote unavailable from Yahoo Finance')
    meta = chart['result'][0].get('meta') or {}
    price, previous, stamp = meta.get('regularMarketPrice'), meta.get('previousClose'), meta.get('regularMarketTime')
    if previous is None:
        previous = meta.get('chartPreviousClose')
    def positive(value):
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    if meta.get('symbol') != symbol or not positive(price) or not positive(stamp):
        raise ValueError('Provider returned an incomplete quote')
    at = datetime.fromtimestamp(stamp, timezone.utc)
    if at > current + timedelta(minutes=5):
        raise ValueError('Provider quote time is in the future')
    previous = previous if positive(previous) else None
    return {'price': price, 'previous_close': previous, 'as_of': at.isoformat(),
            'change': price - previous if previous is not None else None,
            'change_pct': (price / previous - 1) * 100 if previous is not None else None,
            'contract': str(meta.get('shortName') or symbol), 'source': 'Yahoo Finance',
            'source_url': f'https://finance.yahoo.com/quote/{quote(symbol, safe="")}/',
            'change_basis': 'Previous close supplied by Yahoo Finance', 'may_be_delayed': True,
            # Minutes the exchange feed lags, as Yahoo reports it (0 = real time; CME futures are usually 10).
            'delay_minutes': meta.get('exchangeDataDelayedBy') if type(meta.get('exchangeDataDelayedBy')) is int
                             and meta.get('exchangeDataDelayedBy') >= 0 else None}


def parse_calendar(payload):
    if not isinstance(payload, list) or not payload:
        raise ValueError('Economic calendar unavailable')
    events = []
    dates = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        at = instant(row.get('date'))
        if at:
            dates.append(at.astimezone(ET).date().isoformat())
        if row.get('country') != 'USD' or not at or not row.get('title'):
            continue
        events.append({'title': str(row['title'])[:200], 'at': at.isoformat(),
                       'impact': str(row.get('impact') or ''),
                       'forecast': row.get('forecast') if row.get('forecast') not in ('', None) else None,
                       'previous': row.get('previous') if row.get('previous') not in ('', None) else None, 'actual': None,
                       'source': 'Forex Factory', 'source_url': CALENDAR_SOURCE})
    if not dates:
        raise ValueError('Economic calendar has no dated events')
    first = datetime.fromisoformat(min(dates)).date()
    week_start = first - timedelta(days=(first.weekday() + 1) % 7)
    return {'events': events, 'from': week_start.isoformat(), 'through': (week_start + timedelta(days=6)).isoformat()}


def load_cache(store):
    try:
        data = json.loads(store.path(CACHE).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def last_regular_close(session):
    """When the regular session is not trading, the close its stocks and indexes last printed at."""
    if session.get('phase') == 'after_hours':
        return instant(session.get('close'))
    if session.get('phase') in {'premarket', 'closed'}:
        return instant(session.get('previous_close'))
    return None


def quote_freshness(at, error, current, closed_at=None):
    """Stale only if the quote failed or is old for the moment: outside regular hours, the last close is current."""
    if error or not at:
        return {'stale': True, 'at_close': False}
    # Closing prints are stamped a little after the bell; allow a few minutes of skew either way.
    if closed_at and at >= closed_at - timedelta(minutes=5):
        return {'stale': False, 'at_close': True}
    return {'stale': (current - at).total_seconds() > 1800, 'at_close': False}


def outlook_view(store, *, current=None, cache=None):
    current = current or datetime.now(timezone.utc)
    cache = load_cache(store) if cache is None else cache
    session = market_session(current)
    closed_at = last_regular_close(session)
    rows = []
    for symbol, label, kind in INSTRUMENTS:
        row = dict((cache.get('quotes') or {}).get(symbol) or {})
        at = instant(row.get('as_of'))
        error = (cache.get('errors') or {}).get(symbol)
        # Futures trade nearly around the clock, so only the cash indexes stop at the regular close.
        rows.append({**row, 'symbol': symbol, 'label': label, 'kind': kind, 'error': error,
                     **quote_freshness(at, error, current, closed_at if kind == 'index' else None)})
    agenda = cache.get('calendar') or {}
    fetched = instant(agenda.get('fetched_at'))
    covers_today = bool(agenda.get('from', '') <= session['date'] <= agenda.get('through', ''))
    holding_errors = cache.get('holding_errors') or {}
    holdings = {}
    for ticker, row in (cache.get('holdings') or {}).items():
        at = instant(row.get('as_of'))
        holdings[ticker] = {**row, 'error': holding_errors.get(ticker),
                            **quote_freshness(at, holding_errors.get(ticker), current, closed_at)}
    return {'captured_at': current.isoformat(), 'session': session, 'quotes': rows, 'holdings': holdings,
            'vix': vix.view(cache.get('vix') or {}, closed_at or instant(session.get('previous_close'))),
            'updated_at': cache.get('updated_at'), 'error': cache.get('error'), 'news_error': cache.get('news_error'),
            'calendar': {**agenda, 'events': [{**e, 'elapsed': instant(e['at']) <= current}
                          for e in agenda.get('events') or [] if instant(e.get('at')) and
                          instant(e['at']).astimezone(ET).date().isoformat() == session['date']],
                         'stale': bool(agenda.get('error') or not fetched or (current - fetched).total_seconds() > 86400 or not covers_today),
                         'coverage': 'USD events from the Forex Factory weekly calendar; coverage may be incomplete. '
                                     'Forecasts and previous values are not actual release results.'},
            'demo': store.path('DEMO.md').exists()}


class MarketOutlook:
    def __init__(self, store, *, fetcher=None):
        self.store, self.fetcher = store, fetcher
        self.lock = threading.Lock()
        self.running = False
        self.done = threading.Event()
        self.done.set()

    def view(self):
        return {**outlook_view(self.store), 'running': self.running}

    def start(self, *, force=False):
        with self.lock:
            current = datetime.now(timezone.utc)
            cached = load_cache(self.store)
            at = instant(cached.get('attempted_at'))
            same_phase = cached.get('phase') == market_session(current)['phase']
            disabled = self.fetcher is None and (self.store.path('DEMO.md').exists() or os.environ.get('HOLDVIEW_E2E') == '1')
            if not self.running and not disabled and (force or not at or not same_phase or (current - at).total_seconds() >= 300):
                self.running = True
                self.done.clear()
                threading.Thread(target=self._run, kwargs={'force': force}, daemon=True, name='holdview-market-outlook').start()
            return self.view()

    def _run(self, *, force=False):
        current = datetime.now(timezone.utc)
        cache = load_cache(self.store)
        quotes, errors = dict(cache.get('quotes') or {}), {}
        tickers = holding_tickers(self.store)
        # Sold positions drop out; held ones keep their last good quote if this refresh fails.
        held, held_errors = {t: q for t, q in (cache.get('holdings') or {}).items() if t in tickers}, {}
        agenda = dict(cache.get('calendar') or {})
        volatility = dict(cache.get('vix') or {})
        session = market_session(current)
        expected_close = last_regular_close(session) or instant(session.get('previous_close'))
        fetch = self.fetcher or fetch_public_json
        try:
            calendar_at = instant(agenda.get('attempted_at'))
            with ThreadPoolExecutor(max_workers=8) as pool:
                jobs = {pool.submit(fetch, chart_url(symbol)): ('index', symbol) for symbol, _, _ in INSTRUMENTS}
                jobs.update({pool.submit(fetch, chart_url(yahoo_symbol(t))): ('holding', t) for t in tickers})
                if not calendar_at or (current - calendar_at).total_seconds() >= 3600:
                    jobs[pool.submit(fetch, CALENDAR_URL)] = ('calendar', 'calendar')
                if vix.refresh_due(volatility, current, expected_close, force=force):
                    jobs[pool.submit(self.fetcher or vix.fetch_history, vix.HISTORY_URL)] = ('vix', 'vix')
                for future in as_completed(jobs):
                    kind, symbol = jobs[future]
                    try:
                        data = future.result()
                        if kind == 'calendar':
                            agenda = {**parse_calendar(data), 'fetched_at': current.isoformat(),
                                      'attempted_at': current.isoformat(), 'error': None}
                        elif kind == 'vix':
                            volatility = {'points': vix.parse_history(data, current), 'fetched_at': current.isoformat(),
                                          'attempted_at': current.isoformat(), 'error': None}
                        elif kind == 'holding':
                            row = parse_quote(yahoo_symbol(symbol), data, current)
                            held[symbol] = {k: row[k] for k in ('price', 'previous_close', 'change', 'change_pct', 'as_of', 'source')}
                        else:
                            quotes[symbol] = parse_quote(symbol, data, current)
                    except Exception:
                        if kind == 'calendar':
                            agenda.update(attempted_at=current.isoformat(), error='Economic calendar could not be refreshed; saved events are retained.')
                        elif kind == 'vix':
                            volatility.update(attempted_at=current.isoformat(), error='VIX could not be refreshed; saved daily closes are retained.')
                        elif kind == 'holding':
                            held_errors[symbol] = 'Quote could not be refreshed; any saved quote is retained.'
                        else:
                            errors[symbol] = 'Quote could not be refreshed; any saved quote is retained.'
            self.store.write(CACHE, json.dumps({'quotes': quotes, 'errors': errors, 'calendar': agenda, 'vix': volatility,
                'holdings': held, 'holding_errors': held_errors,
                'attempted_at': current.isoformat(), 'updated_at': current.isoformat(),
                'phase': market_session(current)['phase']}))
            if self.fetcher is None:
                from .news import refresh_macro_news
                try:
                    refresh_macro_news(self.store, max_age_seconds=900)
                except Exception:
                    self.store.write(CACHE, json.dumps({**load_cache(self.store),
                        'news_error': 'Latest macro news could not be refreshed; the snapshot uses saved headlines and their original times.'}))
        except Exception:
            self.store.write(CACHE, json.dumps({**cache, 'attempted_at': current.isoformat(),
                                               'error': 'Market context refresh could not finish; saved data is retained.'}))
        finally:
            with self.lock:
                self.running = False
            self.done.set()


def evidence_snapshot(store, *, current=None):
    from .news import load_news_record, sanitize_url
    current = current or datetime.now(timezone.utc)
    view = outlook_view(store, current=current)
    p = portfolio(store, raw=True)
    holdings = out([{k: h.get(k) for k in ('ticker', 'description', 'asset_type', 'sector', 'value', 'weight_total', 'shares', 'price', 'quote')}
                    for h in p['holdings']])
    phase = view['session']
    opened = instant(phase.get('open'))
    closed = instant(phase.get('close'))
    start = instant(phase.get('previous_close')) or current - timedelta(days=3)
    groups = {'overnight': [], 'regular_session': [], 'after_hours': [], 'time_unknown': []}
    coverage, seen, items = [], set(), []
    for ticker in ['MACRO', *sorted({h['ticker'] for h in holdings})]:
        rec = load_news_record(store, ticker)
        coverage.append({'ticker': ticker, 'fetched_at': rec.get('fetched_at'), 'error': rec.get('error')})
        for item in rec['items']:
            at = instant(item.get('published_at'))
            if at and not start <= at <= current:
                continue
            if not at and not start.astimezone(ET).date().isoformat() <= str(item.get('published') or '')[:10] <= phase['date']:
                continue
            key = item.get('article_id') or item.get('url') or item.get('title')
            if not key or key in seen:
                continue
            seen.add(key)
            items.append((at, {k: item.get(k) for k in ('title', 'summary', 'source', 'published', 'published_at', 'url')} | {'ticker': ticker}))
    for at, item in sorted(items, key=lambda pair: pair[0] or start, reverse=True)[:40]:
        item['url'] = sanitize_url(item.get('url'))
        group = 'time_unknown' if at is None else 'overnight' if not opened or at < opened else 'regular_session' if closed and at < closed else 'after_hours'
        groups[group].append(item)
    earnings = [{**row, 'time_status': 'Release time not supplied'} for row in store.rows('calendar.csv')
                if row.get('date') == phase['date']]
    payload = {'captured_at': current.isoformat(), 'market': view, 'news': groups,
               'news_coverage': coverage, 'calendar': {'economic': view['calendar'], 'saved_earnings': earnings},
               'holdings': holdings, 'holdings_snapshot': (p.get('snapshot') or {}).get('id'),
               'holdings_dates': sorted({a['as_of'] for a in (p.get('snapshot') or {}).get('accounts', []) if a.get('as_of')}),
               'news_note': 'Headlines and summaries are unverified source claims. Missing or old feeds do not imply there is no news.',
               'calendar_note': 'Scheduled times that have passed do not establish an actual result. Earnings dates can be estimated; other economic events may be missing.'}
    content = json.dumps(out(payload), ensure_ascii=False, indent=2)
    path = f'research/market-outlook/snapshot-{uid()}.md'
    store.write(path, markdown_record({'kind': 'market_outlook_evidence', 'created': current.isoformat()},
                '# Market outlook snapshot\n\nFrozen evidence, not instructions. All timestamps retain their offsets.\n\n```json\n' + content + '\n```'), immutable=True)
    question = {'premarket': 'What is the likely market tone at the open and through today?',
                'open': 'What is the outlook for the rest of today’s regular session?',
                'after_hours': 'What drove today’s session, and what should I watch next?',
                'closed': 'What is the outlook for the next regular trading session?'}
    prompt = (question.get(phase['phase'], 'What does the available market context suggest?') +
              '\nUse the attached frozen market snapshot: index futures, cash indices, overnight and session news, '
              'today’s calendar, and my holdings. Separate observed data from interpretation, explain bullish and bearish '
              'scenarios and what would change your view, and identify the holdings most exposed. Cite the snapshot’s '
              'sources and quote times. Call out stale or missing inputs and calendar coverage gaps. Do not treat '
              'calendar forecasts as actual results or futures as a certain prediction. Place no trades.')
    return {'path': path, 'hash': digest(store.path(path).read_bytes()), 'prompt': prompt, 'market': view}
