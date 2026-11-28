"""One cached, dated quote for portfolio values, decisions and headers."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def latest_quote(store, ticker, fallback=None):
    candidates = []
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
    return best


def watchlist_view(store, queue):
    by_ticker = {q["ticker"]: q for q in queue}
    return [{**row, "quote": latest_quote(store, row["ticker"]),
             "trigger_hit": "Journal/watchlist trigger hit" in by_ticker.get(row["ticker"], {}).get("triggers", [])}
            for row in store.rows("watchlist.csv")]
