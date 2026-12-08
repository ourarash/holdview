"""One cached, dated quote for portfolio values, decisions and headers."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import threading

_refresh_locks = {}
_refresh_guard = threading.Lock()


def refresh_quote(store, ticker):
    """Refresh one displayed quote without replacing chart history or closed-bar signals."""
    from .market import fetch_json, price_cache_base
    from .store import now
    from urllib.parse import quote
    ticker = str(ticker).strip().upper()
    price_cache_base(ticker)
    key = (str(store.root), ticker)
    with _refresh_guard:
        lock = _refresh_locks.setdefault(key, threading.Lock())
    with lock:
        path = f'prices/quotes/{ticker}.csv'
        saved = next(iter(store.rows(path)), {})
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(saved['fetched'])).total_seconds()
            if 0 <= age < 60:
                return {'quote': latest_quote(store, ticker), 'cached': True}
        except (KeyError, ValueError, TypeError):
            pass
        payload = fetch_json(f'https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe="")}?range=1d&interval=1m', {'User-Agent': 'Mozilla/5.0'})
        try:
            meta = payload['chart']['result'][0]['meta']
            price = Decimal(str(meta['regularMarketPrice']))
            stamp = int(meta['regularMarketTime'])
            if not price.is_finite() or price <= 0 or stamp <= 0:
                raise ValueError()
            datetime.fromtimestamp(stamp, timezone.utc)
        except (KeyError, IndexError, TypeError, ValueError, InvalidOperation, OverflowError, OSError):
            raise ValueError('The provider did not return a valid latest price; the saved price was kept') from None
        regular = (meta.get('currentTradingPeriod') or {}).get('regular') or {}
        row = {'source': 'yahoo', 'quote_price': str(price), 'quote_timestamp': str(stamp),
               'fetched': now(), 'currency': meta.get('currency') or 'USD',
               'company_name': meta.get('longName') or meta.get('shortName') or '',
               'regular_start': str(regular.get('start') or ''), 'regular_end': str(regular.get('end') or '')}
        with store.lock:
            store.put_rows(path, [row])
        return {'quote': latest_quote(store, ticker), 'cached': False}


def latest_quote(store, ticker, fallback=None):
    candidates = []
    saved = next(iter(store.rows(f'prices/quotes/{ticker}.csv')), {})
    if saved.get('quote_price') and saved.get('quote_timestamp'):
        stamp = datetime.fromtimestamp(int(saved['quote_timestamp']), timezone.utc)
        candidates.append({'price': saved['quote_price'], 'as_of': stamp.date().isoformat(),
                           'timestamp': stamp.isoformat(), 'source': saved.get('source', 'yahoo'),
                           'fetched': saved.get('fetched', ''), 'currency': saved.get('currency', 'USD'),
                           'company_name': saved.get('company_name', ''), 'kind': 'Last trade', 'metadata': saved})
    from .price_cache import active_base
    bases = [active_base(store, ticker)]
    for interval in ("1m", "5m", "15m", "1h"):
        bases.append(f"prices/cache/yahoo/{interval}/{ticker}")
    for base in bases:
        rows = store.rows(base + ".csv")
        meta = next(iter(store.rows(base + "-source.csv")), {})
        if not rows:
            continue
        row = rows[-1]
        candidates.append({"price": row.get("close"), "as_of": row["date"][:10],
                           "timestamp": datetime.fromtimestamp(int(row["timestamp"]), timezone.utc).isoformat() if row.get("timestamp") else "",
                           "source": meta.get("source", "Imported history"), "fetched": meta.get("fetched", ""),
                           "currency": meta.get("currency", "USD"), "company_name": meta.get("company_name", ""),
                           "kind": "Candle close" if row.get("timestamp") else "Daily close", "metadata": meta})
        if meta.get("quote_price") and meta.get("quote_timestamp"):
            stamp = datetime.fromtimestamp(int(meta["quote_timestamp"]), timezone.utc)
            candidates.append({**candidates[-1], "price": meta["quote_price"], "as_of": stamp.astimezone(timezone.utc).date().isoformat(),
                               "timestamp": stamp.isoformat(), "kind": "Last trade"})
    valid = []
    for quote in candidates:
        try:
            price = Decimal(str(quote["price"]))
            if price.is_finite() and price > 0:
                # A completed daily close wins over candles from that same day.
                valid.append(quote)
        except (InvalidOperation, TypeError):
            continue
    def order(q):
        stamp = q["timestamp"]
        if not stamp and q["metadata"].get("quote_timestamp"):
            moment = datetime.fromtimestamp(int(q["metadata"]["quote_timestamp"]), timezone.utc)
            if moment.date().isoformat() == q["as_of"]:
                stamp = moment.isoformat()
        return q["as_of"], stamp or q["as_of"] + "T23:59:59", q["kind"] == "Last trade"
    best = max(valid, key=order, default=None)
    if fallback and fallback.get("price") not in (None, "") and (not best or fallback.get("as_of", "") > best["as_of"]):
        best = {"price": str(fallback["price"]), "as_of": fallback.get("as_of", ""), "timestamp": "",
                "source": "Broker import", "kind": "Imported price", "currency": "USD", "fetched": "", "company_name": "", "metadata": {}}
    if not best:
        return {"price": None, "as_of": "", "timestamp": "", "source": "Unavailable", "kind": "No quote", "market_status": "Unknown"}
    meta = best.pop("metadata", {})
    start, end = meta.get("regular_start"), meta.get("regular_end")
    current = datetime.now(timezone.utc).timestamp()
    best["market_status"] = ("Open" if int(start) <= current < int(end) else "Closed") if start and end else "Unknown"
    best.update(_previous_close(store, ticker, best["as_of"]))
    return best


def _previous_close(store, ticker, as_of):
    """The last daily close before the quote's day, so the header can show the day's move."""
    from .price_cache import active_base
    if not as_of:
        return {}
    for row in reversed(store.rows(active_base(store, ticker) + ".csv")):
        if row.get("date", "")[:10] < as_of[:10]:
            try:
                close = Decimal(str(row.get("close")))
            except (InvalidOperation, TypeError):
                return {}
            return {"previous_close": str(close), "previous_date": row["date"][:10]} if close.is_finite() and close > 0 else {}
    return {}


def watchlist_view(store, queue):
    by_ticker = {q["ticker"]: q for q in queue}
    return [{**row, "quote": latest_quote(store, row["ticker"]),
             "trigger_hit": "Journal/watchlist trigger hit" in by_ticker.get(row["ticker"], {}).get("triggers", [])}
            for row in store.rows("watchlist.csv")]
