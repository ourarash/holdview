"""A House member's profile built from public filings: trades by year, return since each report was
filed, sector mix, and holdings estimated from the annual disclosure plus trades reported since.

Everything is read from the House Clerk's PDFs (cached, since filed reports don't change), with prices
from Yahoo and sectors from SEC company data. Work is done a slice at a time: each call does what fits in
a few seconds and reports progress, so the page can ask again until the profile is complete.
"""
import json
import time
from datetime import date, timedelta

from . import house

PARSER_VERSION = 3
PRICE_YEARS = 5  # Yahoo daily history; older trades get no return


def _cached(store, name):
    path = store.path(f'following/house-profile/{name}.json')
    return json.loads(path.read_text()) if path.exists() else None


def _keep(store, name, value):
    store.write(f'following/house-profile/{name}.json', json.dumps(value, default=str))


def mid(low, high):
    """A single estimate for a disclosed range: its midpoint, or the floor of an open-ended "Over $X"."""
    if low is None:
        return 0
    return (low + high) / 2 if high else low


def _report_trades(store, row, fetch):
    """Trades in one trade report, read once and kept. Scanned paper reports read as unreadable."""
    name = f"ptr-{row['year']}-{row['doc_id']}"
    saved = _cached(store, name)
    if saved and saved.get('v') == PARSER_VERSION:
        return saved
    data = house.report_pdf(store, row['year'], row['doc_id'], fetch=fetch)
    trades = house.read_trades(data)
    saved = {'v': PARSER_VERSION, 'readable': bool(trades), 'trades': trades}
    _keep(store, name, saved)
    return saved


def _annual_assets(store, row, fetch):
    name = f"annual-{row['year']}-{row['doc_id']}"
    saved = _cached(store, name)
    if saved and saved.get('v') == PARSER_VERSION:
        return saved
    path = store.path(f"following/house-reports/annual-{row['year']}-{row['doc_id']}.pdf")
    if path.exists():
        data = path.read_bytes()
    else:
        data = fetch(row['url'])
        if not data.startswith(b'%PDF-'):
            raise ValueError('The House Clerk did not return a PDF for this annual report')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    assets = house.read_assets(data)
    saved = {'v': PARSER_VERSION, 'readable': bool(assets), 'assets': assets}
    _keep(store, name, saved)
    return saved


def _sector(store, ticker, sec):
    """Broad sector from the company's SEC industry code, using Holdview's own sector list first."""
    from ..market import SIC_SECTORS
    known = next((r['sector'] for r in store.rows('sectors.csv')
                  if r.get('ticker') == ticker and r.get('sector') and r['sector'].lower() != 'unclassified'), None)
    if known:
        return known
    try:
        company = sec.company(ticker)
        sic = int(sec.submissions(company['cik']).get('sic') or 0)
    except ValueError:
        return 'Unclassified'
    matches = [(hi - lo, name) for lo, hi, name in SIC_SECTORS if lo <= sic <= hi]
    return min(matches)[1] if matches else 'Unclassified'


def _closes(store, ticker, today):
    """Daily adjusted closes for the last five years, refreshed at most once a day."""
    from ..market import yahoo_prices
    saved = _cached(store, f'prices-{ticker}')
    if saved and saved.get('fetched') == today.isoformat():
        return saved['closes']
    try:
        rows, _ = yahoo_prices(ticker, '1d')
        closes = {r['date']: float(r['adjusted_close'] or r['close']) for r in rows if (r.get('adjusted_close') or r.get('close'))}
    except ValueError:
        closes = (saved or {}).get('closes', {})
    _keep(store, f'prices-{ticker}', {'fetched': today.isoformat(), 'closes': closes})
    return closes


def _close_on_or_after(closes, day):
    """The first close on or after a day, if it is within a week (otherwise prices don't reach back that far)."""
    limit = (date.fromisoformat(day) + timedelta(days=7)).isoformat()
    dates = sorted(d for d in closes if day <= d <= limit)
    return (dates[0], closes[dates[0]]) if dates else (None, None)


def _latest(closes):
    if not closes:
        return None, None
    day = max(closes)
    return day, closes[day]


def profile(store, member_id, *, held=(), budget=6.0, fetch=house._fetch, sec=None, today=None):
    started = time.monotonic()
    today = today or store.today()
    over = lambda: time.monotonic() - started > budget
    rows, errors = house.index(store, range(house.FIRST_YEAR, today.year + 1), fetch=fetch)
    mine = [r for r in rows if house.member_key(r) == member_id]
    if not mine:
        raise ValueError('This needs a House member from the trade report index')
    latest = max(mine, key=lambda r: r['filed'])
    member = {'id': member_id, 'name': ' '.join(p for p in (latest['first'], latest['last']) if p), 'district': latest['district']}
    reports = sorted((r for r in mine if r.get('kind', 'P') == 'P'), key=lambda r: r['filed'])
    annuals = sorted((r for r in mine if r.get('kind') == 'O'), key=lambda r: r['filed'])

    # 1. Trade reports, oldest first, as many as fit in this call.
    trades, unreadable, pending, read = [], [], 0, 0
    for row in reports:
        saved = _cached(store, f"ptr-{row['year']}-{row['doc_id']}")
        if not (saved and saved.get('v') == PARSER_VERSION):
            if over():
                pending += 1
                continue
            try:
                saved = _report_trades(store, row, fetch)
            except (OSError, ValueError) as exc:
                errors.append(f"{row['filed']} report: {exc}")
                pending += 1
                continue
        read += 1
        if not saved['readable']:
            unreadable.append({'filed': row['filed'], 'url': row['url']})
        for t in saved['trades']:
            low, high = house.amount_bounds(t['amount'])
            trades.append({**t, 'filed': row['filed'], 'url': row['url'], 'low': low, 'high': high, 'estimate': mid(low, high)})

    # 2. The latest annual disclosure: what they owned at the end of that year.
    holdings = None
    if annuals:
        row = annuals[-1]
        saved = _cached(store, f"annual-{row['year']}-{row['doc_id']}")
        if not (saved and saved.get('v') == PARSER_VERSION) and not over():
            try:
                saved = _annual_assets(store, row, fetch)
            except (OSError, ValueError) as exc:
                errors.append(f"annual report: {exc}")
        if saved and saved.get('v') == PARSER_VERSION:
            holdings = _holdings(saved, row, trades, set(held))
        else:
            pending += 1

    # 3. Sectors and prices for traded stocks, newest first, while time allows.
    tickers = sorted({t['ticker'] for t in trades if t['ticker']} | {a['ticker'] for a in (holdings or {}).get('assets', []) if a['ticker']})
    sectors = _cached(store, 'sectors') or {}
    # Lowercase 'unclassified' came from an older reading of Holdview's sector list: look those up once more.
    missing = [t for t in tickers if t not in sectors or sectors[t] == 'unclassified']
    if missing and not over():
        try:
            sec = sec or __import__('holdview.following.sec', fromlist=['SEC']).SEC(store)
            for ticker in missing:
                if over():
                    break
                sectors[ticker] = _sector(store, ticker, sec)
            _keep(store, 'sectors', sectors)
        except ValueError as exc:  # no SEC contact set: sectors stay unclassified
            errors.append(f'sectors: {exc}')
            missing = []
    pending += len([t for t in tickers if t not in sectors]) if missing else 0

    cutoff = (today - timedelta(days=365 * PRICE_YEARS)).isoformat()
    priced = sorted({t['ticker'] for t in trades if t['ticker'] and t['filed'] >= cutoff and t['type'] in {'buy', 'sell', 'partial sale'}})
    prices = {}
    for ticker in ['SPY'] + priced:
        saved = _cached(store, f'prices-{ticker}')
        if saved and saved.get('fetched') == today.isoformat():
            prices[ticker] = saved['closes']
        elif not over():
            prices[ticker] = _closes(store, ticker, today)
        else:
            pending += 1

    return {
        'member': member,
        'done': pending == 0,
        'progress': {'reports': len(reports), 'read': read, 'unreadable': len(unreadable), 'pending': pending},
        'unreadable': unreadable,
        'years': _years(trades, reports, unreadable),
        'totals': _totals(trades),
        'sectors': _sectors(trades, sectors),
        'returns': _returns(trades, prices, cutoff),
        'holdings': holdings,
        'trades': sorted(trades, key=lambda t: (t['traded'], t['filed']), reverse=True)[:400],
        'errors': errors[:5],
        'source': 'https://disclosures-clerk.house.gov/FinancialDisclosure',
    }


def _years(trades, reports, unreadable):
    years = {}
    for r in reports:
        years.setdefault(int(r['filed'][:4]), {'year': int(r['filed'][:4]), 'buy': 0, 'sell': 0, 'buys': 0, 'sells': 0, 'reports': 0, 'unreadable': 0})
        years[int(r['filed'][:4])]['reports'] += 1
    for u in unreadable:
        years[int(u['filed'][:4])]['unreadable'] += 1
    for t in trades:
        y = years.setdefault(int(t['traded'][:4]), {'year': int(t['traded'][:4]), 'buy': 0, 'sell': 0, 'buys': 0, 'sells': 0, 'reports': 0, 'unreadable': 0})
        if t['type'] == 'buy':
            y['buy'] += t['estimate']
            y['buys'] += 1
        elif t['type'] in {'sell', 'partial sale'}:
            y['sell'] += t['estimate']
            y['sells'] += 1
    return [years[k] for k in sorted(years)]


def _totals(trades):
    buys = [t for t in trades if t['type'] == 'buy']
    sells = [t for t in trades if t['type'] in {'sell', 'partial sale'}]
    return {'trades': len(trades), 'buy': sum(t['estimate'] for t in buys), 'sell': sum(t['estimate'] for t in sells),
            'first': min((t['traded'] for t in trades), default=''), 'last': max((t['traded'] for t in trades), default='')}


def _sectors(trades, sectors):
    out = {}
    for t in trades:
        if not t['ticker'] or t['type'] not in {'buy', 'sell', 'partial sale'}:
            continue
        name = sectors.get(t['ticker']) or 'Unclassified'
        name = 'Unclassified' if name.lower() == 'unclassified' else name
        row = out.setdefault(name, {'sector': name, 'trades': 0, 'estimate': 0})
        row['trades'] += 1
        row['estimate'] += t['estimate']
    return sorted(out.values(), key=lambda r: -r['estimate'])


def _returns(trades, prices, cutoff):
    """How each stock did from the day its report was filed (when anyone could have followed) to now,
    against the S&P 500 (SPY) over the same days. One point per stock per report and direction."""
    spy = prices.get('SPY') or {}
    _, spy_now = _latest(spy)
    points, seen = [], set()
    for t in trades:
        key = (t['ticker'], t['filed'], 'buy' if t['type'] == 'buy' else 'sell')
        if not t['ticker'] or t['filed'] < cutoff or t['type'] not in {'buy', 'sell', 'partial sale'} or key in seen:
            continue
        closes = prices.get(t['ticker']) or {}
        start_day, start = _close_on_or_after(closes, t['filed'])
        _, now_price = _latest(closes)
        _, spy_start = _close_on_or_after(spy, t['filed'])
        if not start or not now_price or not spy_start or not spy_now:
            continue
        seen.add(key)
        stock = now_price / start - 1
        market = spy_now / spy_start - 1
        # For a buy, following it pays if the stock beat the market. For a sale, it was a good call if the stock lagged.
        edge = stock - market if key[2] == 'buy' else market - stock
        points.append({'ticker': t['ticker'], 'asset': t['asset'], 'type': key[2], 'filed': t['filed'], 'traded': t['traded'],
                       'from': start_day, 'stock': round(stock, 4), 'market': round(market, 4), 'edge': round(edge, 4)})
    summary = {}
    for side in ('buy', 'sell'):
        rows = [p for p in points if p['type'] == side]
        edges = sorted(p['edge'] for p in rows)
        # The median, not the mean: one stock that went up tenfold after a sale would swamp an average.
        median = (edges[len(edges) // 2] if len(edges) % 2 else (edges[len(edges) // 2 - 1] + edges[len(edges) // 2]) / 2) if edges else None
        summary[side] = {'count': len(rows), 'beat': sum(e > 0 for e in edges), 'median_edge': round(median, 4) if median is not None else None}
    return {'points': sorted(points, key=lambda p: p['filed'], reverse=True), 'summary': summary,
            'as_of': _latest(spy)[0], 'from': cutoff}


def _holdings(saved, row, trades, held):
    """The annual report's assets as of December 31 of its year, updated with trades reported since."""
    as_of = f"{row['year']}-12-31"
    since = sorted((t for t in trades if t['traded'] > as_of and t['ticker']), key=lambda t: t['traded'])
    by_ticker = {}
    for t in since:
        by_ticker.setdefault(t['ticker'], []).append(t)
    assets = []
    for a in saved['assets']:
        moves = by_ticker.get(a['ticker'], []) if a['ticker'] else []
        assets.append({**a, 'estimate': mid(a['low'], a['high']), 'status': _status(moves, reported=True),
                       'since': [{k: m[k] for k in ('type', 'traded', 'amount', 'filed')} for m in moves], 'yours': a['ticker'] in held})
    reported = {a['ticker'] for a in saved['assets'] if a['ticker']}
    for ticker, moves in by_ticker.items():
        if ticker in reported:
            continue
        status = _status(moves, reported=False)
        if status == 'sold since':
            continue  # bought and fully sold after the annual report: not held now
        first = moves[0]
        bought = sum(m['estimate'] for m in moves if m['type'] == 'buy')
        assets.append({'asset': first['asset'], 'ticker': ticker, 'asset_code': first['asset_code'], 'owner': first['owner'],
                       'value': 'Bought since', 'low': None, 'high': None, 'estimate': bought, 'status': status,
                       'since': [{k: m[k] for k in ('type', 'traded', 'amount', 'filed')} for m in moves], 'yours': ticker in held})
    assets.sort(key=lambda a: -(a['estimate'] or 0))
    return {'year': row['year'], 'filed': row['filed'], 'url': row['url'], 'as_of': as_of, 'readable': saved['readable'],
            'assets': assets, 'overlap': sorted({a['ticker'] for a in assets if a['yours'] and a['status'] != 'sold since'})}


def _status(moves, reported):
    """What happened to a holding after the annual report, from the trades reported since."""
    if not moves:
        return 'as reported'
    last_full_sale = max((m['traded'] for m in moves if m['type'] == 'sell'), default='')
    last_buy = max((m['traded'] for m in moves if m['type'] == 'buy'), default='')
    if last_full_sale and last_full_sale >= last_buy:
        return 'sold since'
    if any(m['type'] == 'partial sale' and m['traded'] >= last_buy for m in moves):
        return 'trimmed since'
    if last_buy:
        return 'added since' if reported else 'bought since'
    return 'as reported'
