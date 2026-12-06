"""Deterministic dated financial news fetcher cached per ticker in research/news/."""
from __future__ import annotations

from datetime import timezone
from email.utils import parsedate_to_datetime
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .portfolio import portfolio
from .store import now

YAHOO_RSS = "https://feeds.finance.yahoo.com/rss2.0/headline?s={ticker}&region=US&lang=en-US"


def _fetch_bytes(url):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/rss+xml, application/xml, text/xml"})
    try:
        with urlopen(req, timeout=15) as resp:
            return resp.read()
    except HTTPError as exc:
        raise ValueError(f"News feed returned HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        raise ValueError("News feed could not be reached") from None


def parse_rss(xml_bytes, *, limit=10):
    """Parse Yahoo RSS XML into dated, linkable headline records."""
    root = ET.fromstring(xml_bytes)
    items = []
    seen = set()
    for node in root.findall("./channel/item"):
        title = " ".join((node.findtext("title") or "").split())[:200]
        url = (node.findtext("link") or "").strip()
        pub_raw = (node.findtext("pubDate") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        pub_iso = ""
        pub_date = ""
        if pub_raw:
            try:
                dt = parsedate_to_datetime(pub_raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                pub_iso = dt.astimezone(timezone.utc).isoformat()
                pub_date = dt.astimezone(timezone.utc).date().isoformat()
            except (TypeError, ValueError):
                pub_date = pub_raw[:10]
        items.append({
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "url": url,
            "source": "Yahoo Finance RSS",
        })
        if len(items) >= limit:
            break
    return items


def fetch_ticker_news(ticker, *, limit=10, fetcher=None):
    symbol = str(ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,15}", symbol):
        raise ValueError("Invalid ticker for news collection")
    raw = (fetcher or _fetch_bytes)(YAHOO_RSS.format(ticker=quote(symbol, safe="")))
    return parse_rss(raw, limit=limit)


def load_news(store, ticker, *, limit=5):
    symbol = str(ticker or "").strip().upper()
    if not symbol:
        return []
    path = store.path(f"research/news/{symbol}.json")
    if not path.is_file():
        return []
    try:
        rows = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    return rows[:limit] if isinstance(rows, list) else []


def default_tickers(store, max_count=15):
    p = portfolio(store, raw=True)
    holdings = sorted(
        [h for h in p.get("holdings") or [] if h.get("asset_type") not in {"cash", "money_market"} and h.get("ticker")],
        key=lambda h: float(h.get("value") or 0),
        reverse=True,
    )
    return [h["ticker"] for h in holdings[:max_count]]


def refresh_news(store, tickers=None, *, limit=10, fetcher=None):
    """Fetch and cache dated news headlines for the requested or top holdings."""
    chosen = []
    seen = set()
    for t in (tickers if tickers else default_tickers(store)):
        sym = str(t or "").strip().upper()
        if sym and sym not in seen:
            seen.add(sym)
            chosen.append(sym)
    updated, total_items, errors = 0, 0, []
    for sym in chosen[:20]:
        try:
            items = fetch_ticker_news(sym, limit=limit, fetcher=fetcher)
            store.write(f"research/news/{sym}.json", json.dumps(items, indent=2))
            updated += 1
            total_items += len(items)
        except Exception as exc:
            errors.append({"ticker": sym, "error": str(exc)})
    return {"as_of": now(), "updated": updated, "items": total_items, "tickers": chosen[:20], "errors": errors}
