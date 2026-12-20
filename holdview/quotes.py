"""One cached, dated quote for portfolio values, decisions and headers."""
from datetime import datetime, timedelta, timezone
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
               'regular_start': str(regular.get('start') or ''), 'regular_end': str(regular.get('end') or ''),
               # The session's range so far, fresher than the saved daily bar between history refreshes.
               'day_high': _number(meta.get('regularMarketDayHigh')), 'day_low': _number(meta.get('regularMarketDayLow')),
               'day_volume': _number(meta.get('regularMarketVolume'))}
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
    daily_rows = []
    for interval in ("1m", "5m", "15m", "1h"):
        bases.append(f"prices/cache/yahoo/{interval}/{ticker}")
    for base in bases:
        rows = store.rows(base + ".csv")
        if base == bases[0]:
            daily_rows = rows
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
    best.update(_previous_close(store, ticker, best["as_of"], history=daily_rows))
    ranges = quote_ranges(store, ticker, best, saved, history=daily_rows)
    if ranges:
        best["ranges"] = ranges
    return best


def _number(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ''
    return str(number) if number.is_finite() and number > 0 else ''


def quote_ranges(store, ticker, quote, saved=None, *, history=None):
    """Today's open/high/low/volume and the 52-week high and low (with dates), from daily bars plus the live quote."""
    from .price_cache import active_base
    rows = []
    for row in store.rows(active_base(store, ticker) + ".csv") if history is None else history:
        try:
            high, low = Decimal(str(row["high"])), Decimal(str(row["low"]))
        except (KeyError, InvalidOperation, TypeError):
            continue
        if high.is_finite() and low.is_finite() and high > 0 and low > 0:
            rows.append((row["date"][:10], high, low, row))
    try:
        price = Decimal(str(quote.get("price")))
    except (InvalidOperation, TypeError):
        return {}
    day_key = quote.get("as_of", "")[:10]
    out = {}
    bar = next((r for r in reversed(rows) if r[0] == day_key), None)
    saved = saved or {}
    live_day = bool(saved.get("quote_timestamp")) and \
        datetime.fromtimestamp(int(saved["quote_timestamp"]), timezone.utc).date().isoformat() == day_key
    highs = [v for v in ((bar[1] if bar else None), _decimal(saved.get("day_high")) if live_day else None, price) if v]
    lows = [v for v in ((bar[2] if bar else None), _decimal(saved.get("day_low")) if live_day else None, price) if v]
    if bar or live_day:
        day = {"date": day_key, "high": str(max(highs)), "low": str(min(lows))}
        if bar and _decimal(bar[3].get("open")):
            day["open"] = str(_decimal(bar[3]["open"]))
        volume = (_decimal(saved.get("day_volume")) if live_day else None) or (_decimal(bar[3].get("volume")) if bar else None)
        if volume:
            day["volume"] = str(int(volume))
        out["day"] = day
    # Average daily volume over the 50 full sessions before today, to say whether today is busy.
    volumes = [_decimal(r[3].get("volume")) for r in rows if r[0] < day_key][-50:]
    volumes = [v for v in volumes if v]
    if len(volumes) >= 10:
        out["avg_volume"] = str(int(sum(volumes) / len(volumes)))
    try:
        start = (datetime.fromisoformat(day_key) - timedelta(days=365)).date().isoformat()
    except ValueError:
        start = ""
    year = [r for r in rows if start < r[0] <= day_key] if start else []
    if year:
        top = max(year, key=lambda r: r[1])
        bottom = min(year, key=lambda r: r[2])
        high, high_date = (price, day_key) if price > top[1] else (top[1], top[0])
        low, low_date = (price, day_key) if price < bottom[2] else (bottom[2], bottom[0])
        out["year"] = {"high": str(high), "high_date": high_date, "low": str(low), "low_date": low_date,
                       "from": year[0][0], "partial": len(year) < 200}
    return out


def _decimal(value):
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return number if number.is_finite() and number > 0 else None


def _previous_close(store, ticker, as_of, *, history=None):
    """The last daily close before the quote's day, so the header can show the day's move."""
    from .price_cache import active_base
    if not as_of:
        return {}
    for row in reversed(store.rows(active_base(store, ticker) + ".csv") if history is None else history):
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
