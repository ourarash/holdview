"""Deterministic dated ticker & macro news fetcher cached in research/news/."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import inspect
import json
import os
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

from .portfolio import portfolio
from .store import now

YAHOO_RSS = "https://feeds.finance.yahoo.com/rss2.0/headline?s={ticker}&region=US&lang=en-US"
CNBC_MACRO_RSS = "https://www.cnbc.com/id/100727362/device/rss/rss.html"
FED_PRESS_RSS = "https://www.federalreserve.gov/feeds/press_all.xml"
FINNHUB_BASE = "https://finnhub.io/api/v1"
FINNHUB_COMPANY_NEWS = f"{FINNHUB_BASE}/company-news"
FINNHUB_GENERAL_NEWS = f"{FINNHUB_BASE}/news"
FMP_STOCK_NEWS = "https://financialmodelingprep.com/stable/news/stock"

HTTP_TIMEOUT = 15
FINNHUB_MIN_INTERVAL = 1.0
SECRET_QUERY_KEYS = {"token", "apikey", "api_key", "key", "secret"}
SECRET_ENV_KEYS = ("FINNHUB_API_KEY", "FMP_API_KEY", "TIINGO_API_KEY")

_finnhub_lock = threading.Lock()
_finnhub_last = 0.0


class RateLimitError(ValueError):
    """Raised when a news provider returns HTTP 429."""


def sanitize_url(url):
    """Allow only http(s) URLs and strip credential query parameters before saving or returning."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parts = urlsplit(raw)
        if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
            return ""
        if not parts.query:
            return raw
        filtered = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in SECRET_QUERY_KEYS]
        return urlunsplit((parts.scheme.lower(), parts.netloc, parts.path, urlencode(filtered), parts.fragment))
    except ValueError:
        return ""


def sanitize_image_url(url):
    """Allow only https image URLs with valid host and stripped token query parameters."""
    cleaned = sanitize_url(url)
    if not cleaned:
        return ""
    return cleaned if urlsplit(cleaned).scheme.lower() == "https" else ""


def sanitize_error(message):
    """Scrub secret tokens and credential query strings from error text."""
    text = str(message or "")
    for env_key in SECRET_ENV_KEYS:
        secret = os.environ.get(env_key, "")
        if secret:
            text = text.replace(secret, "***")
    text = re.sub(r"(?i)\b(token|apikey|api_key|key|secret)=([^&\s]+)", r"\1=***", text)
    return text


def _finnhub_key():
    return str(os.environ.get("FINNHUB_API_KEY", "")).strip()


def _fmp_key():
    return str(os.environ.get("FMP_API_KEY", "")).strip()


def is_news_stale(fetched_at, *, max_age_seconds=86400):
    if not fetched_at:
        return True
    try:
        dt = datetime.fromisoformat(str(fetched_at).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds() > max_age_seconds
    except ValueError:
        return True


def _pace_finnhub():
    global _finnhub_last
    with _finnhub_lock:
        wait = FINNHUB_MIN_INTERVAL - (time.monotonic() - _finnhub_last)
        if wait > 0:
            time.sleep(wait)
        _finnhub_last = time.monotonic()


def _fetch_bytes(url, headers=None):
    req = Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json, application/rss+xml, application/xml, text/xml",
            **(headers or {}),
        },
    )
    try:
        with urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return resp.read()
    except HTTPError as exc:
        if exc.code == 429:
            raise RateLimitError("News provider is temporarily rate-limiting requests (HTTP 429)") from None
        raise ValueError(f"News feed returned HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        raise ValueError("News feed could not be reached") from None


def _call_fetcher(fetcher, url, *, headers=None):
    if fetcher is None:
        if headers and "X-Finnhub-Token" in headers:
            _pace_finnhub()
        return _fetch_bytes(url, headers=headers)
    try:
        params = [p for p in inspect.signature(fetcher).parameters.values()
                  if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)]
        has_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD or p.name == "headers"
                     for p in inspect.signature(fetcher).parameters.values())
    except (TypeError, ValueError):
        params, has_kw = [], False
    if has_kw and headers is not None:
        return fetcher(url, headers=headers)
    if len(params) >= 2:
        return fetcher(url, headers)
    return fetcher(url)


def _clean_text(text, max_len):
    return " ".join(str(text or "").split())[:max_len]


_RATES_RE = re.compile(
    r"\b(?:fed(?!-up)|federal reserve|fomc|cpi|inflation|interest rates?|treasury|yields?|beige book)\b"
)
_POLICY_RE = re.compile(
    r"\b(?:tariffs?|sanctions?|export rules?|export controls?|white house|congress|regulation|antitrust|trade war)\b"
)
_GEOPOLITICS_RE = re.compile(
    r"\b(?:war|wars|conflict|missiles?|military|red sea|strait|middle east|ukraine|nato|oil|opec|geopolitic\w*|israel|iran|hezbollah|gaza|lebanon|russia|taiwan|ceasefire)\b"
)


def _classify_topic(title, summary=""):
    text = f"{title} {summary}".lower()
    if _RATES_RE.search(text):
        return "rates"
    if _POLICY_RE.search(text):
        return "policy"
    if _GEOPOLITICS_RE.search(text):
        return "geopolitics"
    return "macro"


def _resolve_topic(topic, title, summary=""):
    if topic == "auto":
        return _classify_topic(title, summary)
    return topic


def _extract_rss_image(node):
    """Extract an https thumbnail URL from media:thumbnail, media:content, or enclosure."""
    mrss = "{http://search.yahoo.com/mrss/}"
    for tag in (f"{mrss}thumbnail", f"{mrss}content"):
        el = node.find(tag)
        if el is not None:
            cand = sanitize_image_url(el.attrib.get("url"))
            if cand:
                return cand
    enc = node.find("enclosure")
    if enc is not None and str(enc.attrib.get("type") or "image/").lower().startswith("image/"):
        cand = sanitize_image_url(enc.attrib.get("url"))
        if cand:
            return cand
    return ""


def parse_rss(xml_bytes, *, limit=10, source="Yahoo Finance RSS", source_url="", topic="", fetched_at=""):
    """Parse RSS/Atom XML into dated, linkable headline records."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed RSS feed: {exc}") from None
    items = []
    seen = set()
    fetched = fetched_at or now()
    clean_source_url = sanitize_url(source_url)
    nodes = root.findall("./channel/item")
    is_atom = False
    if not nodes:
        nodes = root.findall("{http://www.w3.org/2005/Atom}entry")
        is_atom = bool(nodes)
    for node in nodes:
        if is_atom:
            title = _clean_text(node.findtext("{http://www.w3.org/2005/Atom}title"), 200)
            link_el = node.find("{http://www.w3.org/2005/Atom}link")
            url = sanitize_url(link_el.attrib.get("href", "") if link_el is not None else "")
            pub_raw = (node.findtext("{http://www.w3.org/2005/Atom}updated") or node.findtext("{http://www.w3.org/2005/Atom}published") or "").strip()
            summary = _clean_text(node.findtext("{http://www.w3.org/2005/Atom}summary"), 400)
        else:
            title = _clean_text(node.findtext("title"), 200)
            url = sanitize_url(node.findtext("link"))
            pub_raw = (node.findtext("pubDate") or "").strip()
            summary = _clean_text(re.sub(r"<[^>]+>", " ", node.findtext("description") or ""), 400)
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
                try:
                    dt = datetime.fromisoformat(pub_raw.replace("Z", "+00:00"))
                    pub_iso = dt.astimezone(timezone.utc).isoformat()
                    pub_date = dt.astimezone(timezone.utc).date().isoformat()
                except ValueError:
                    pub_date = pub_raw[:10]
        resolved_topic = _resolve_topic(topic, title, summary)
        image = _extract_rss_image(node)
        record = {
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": source,
            "provider": "rss",
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
            **({"source_url": clean_source_url} if clean_source_url else {}),
            **({"topic": resolved_topic} if resolved_topic else {}),
        }
        items.append(record)
        if len(items) >= limit:
            break
    return items


def _parse_finnhub_items(raw_bytes, *, limit=10, source_url="", topic="", fetched_at=""):
    try:
        payload = json.loads(raw_bytes)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Malformed JSON response from Finnhub: {exc}") from None
    if isinstance(payload, dict) and payload.get("error"):
        raise ValueError(sanitize_error(payload["error"]))
    if not isinstance(payload, list):
        raise ValueError("Finnhub news response must be a JSON list")
    fetched = fetched_at or now()
    clean_source_url = sanitize_url(source_url)
    items = []
    seen = set()
    for row in payload:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get("headline"), 200)
        url = sanitize_url(row.get("url"))
        if not title or title in seen:
            continue
        seen.add(title)
        summary = _clean_text(row.get("summary"), 400)
        stamp = row.get("datetime")
        pub_iso = ""
        pub_date = ""
        if isinstance(stamp, (int, float)) and stamp > 0:
            dt = datetime.fromtimestamp(int(stamp), timezone.utc)
            pub_iso = dt.isoformat()
            pub_date = dt.date().isoformat()
        resolved_topic = _resolve_topic(topic, title, summary)
        image = sanitize_image_url(row.get("image"))
        record = {
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": _clean_text(row.get("source") or "Finnhub", 80),
            "provider": "finnhub",
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
            **({"source_url": clean_source_url} if clean_source_url else {}),
            **({"topic": resolved_topic} if resolved_topic else {}),
        }
        items.append(record)
        if len(items) >= limit:
            break
    items.sort(key=lambda r: (r.get("published_at") or r.get("published") or ""), reverse=True)
    return items[:limit]


def _dedupe_and_sort(items, *, limit):
    seen_titles = set()
    seen_urls = set()
    result = []
    ordered = sorted(items, key=lambda r: (r.get("published_at") or r.get("published") or ""), reverse=True)
    for item in ordered:
        title_key = _clean_text(item.get("title"), 200).lower()
        url_key = sanitize_url(item.get("url")).lower()
        if not title_key or title_key in seen_titles or (url_key and url_key in seen_urls):
            continue
        seen_titles.add(title_key)
        if url_key:
            seen_urls.add(url_key)
        result.append(item)
        if len(result) >= limit:
            break
    return result


def _parse_fmp_news_items(raw_payload, *, limit=10, fetched_at=""):
    if isinstance(raw_payload, (bytes, bytearray)):
        try:
            payload = json.loads(raw_payload.decode("utf-8"))
        except ValueError as exc:
            raise ValueError(f"Malformed FMP JSON payload: {exc}") from None
    elif isinstance(raw_payload, str):
        try:
            payload = json.loads(raw_payload)
        except ValueError as exc:
            raise ValueError(f"Malformed FMP JSON payload: {exc}") from None
    else:
        payload = raw_payload
    if not isinstance(payload, list):
        return []
    fetched = fetched_at or now()
    items = []
    seen = set()
    for row in payload:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get("title"), 200)
        url = sanitize_url(row.get("url"))
        if not title or title in seen:
            continue
        seen.add(title)
        raw_dt = str(row.get("publishedDate") or "").strip()
        pub_date = raw_dt[:10]
        pub_iso = raw_dt.replace(" ", "T") + "Z" if raw_dt and "T" not in raw_dt else raw_dt
        summary = _clean_text(row.get("text") or row.get("summary") or "", 400)
        image = sanitize_image_url(row.get("image"))
        record = {
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": _clean_text(row.get("site") or row.get("publisher") or "FMP", 60),
            "provider": "fmp",
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
        }
        items.append(record)
        if len(items) >= limit:
            break
    return _dedupe_and_sort(items, limit=limit)


def fetch_ticker_news(ticker, *, limit=10, fetcher=None, today=None):
    symbol = str(ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,15}", symbol):
        raise ValueError("Invalid ticker for news collection")
    finnhub_key = _finnhub_key()
    if finnhub_key:
        end_day = today or datetime.now(timezone.utc).date()
        start_day = end_day - timedelta(days=14)
        url = f"{FINNHUB_COMPANY_NEWS}?" + urlencode({"symbol": symbol, "from": start_day.isoformat(), "to": end_day.isoformat()})
        try:
            raw = _call_fetcher(fetcher, url, headers={"X-Finnhub-Token": finnhub_key})
            parsed = _parse_finnhub_items(raw, limit=limit, source_url=url)
            if parsed:
                return parsed
        except RateLimitError:
            raise
        except Exception:
            pass
    fmp_key = _fmp_key()
    if fmp_key:
        url = f"{FMP_STOCK_NEWS}?" + urlencode({"symbols": symbol, "limit": str(limit)})
        try:
            raw = _call_fetcher(fetcher, url, headers={"apikey": fmp_key})
            parsed = _parse_fmp_news_items(raw, limit=limit)
            if parsed:
                return parsed
        except RateLimitError:
            raise
        except ValueError:
            pass
    url = YAHOO_RSS.format(ticker=quote(symbol, safe=""))
    raw = _call_fetcher(fetcher, url)
    return parse_rss(raw, limit=limit, source="Yahoo Finance RSS", source_url=url)


def load_news_record(store, key):
    """Load news envelope for a ticker or MACRO, supporting legacy list-only files."""
    symbol = str(key or "").strip().upper()
    empty = {"fetched_at": "", "provider": "", "error": None, "attempted_at": "", "stale": True, "items": []}
    if not symbol:
        return empty
    path = store.path(f"research/news/{symbol}.json")
    if not path.is_file():
        return empty
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if isinstance(raw, list):
        items = [r for r in raw if isinstance(r, dict)]
        return {**empty, "provider": items[0].get("provider", "") if items else "", "stale": False if items else True, "items": items}
    if isinstance(raw, dict):
        items = raw.get("items")
        fetched_at = str(raw.get("fetched_at") or "")
        return {
            "fetched_at": fetched_at,
            "provider": str(raw.get("provider") or ""),
            "error": raw.get("error"),
            "attempted_at": str(raw.get("attempted_at") or ""),
            "stale": is_news_stale(fetched_at),
            "items": [r for r in items if isinstance(r, dict)] if isinstance(items, list) else [],
        }
    return empty


def load_news(store, ticker, *, limit=5):
    return load_news_record(store, ticker)["items"][:limit]


def load_macro_news(store, *, limit=8):
    return load_news_record(store, "MACRO")["items"][:limit]


def all_news_view(store, position_state=None):
    """Aggregate cached macro and holding headlines with portfolio weights for the News page."""
    p = position_state if position_state is not None else portfolio(store, raw=True)
    weights = {}
    for h in p.get("holdings") or []:
        sym = str(h.get("ticker") or "").upper()
        if sym and h.get("asset_type") not in {"cash", "money_market"}:
            weights[sym] = round(float(h.get("weight_total") or 0), 2)

    items = []
    seen = set()
    news_dir = store.root / "research" / "news"
    macro_rec = load_news_record(store, "MACRO")
    if news_dir.is_dir():
        for path in sorted(news_dir.glob("*.json")):
            sym = path.stem.upper()
            rec = macro_rec if sym == "MACRO" else load_news_record(store, sym)
            is_macro = sym == "MACRO"
            weight = 0.0 if is_macro else weights.get(sym, 0.0)
            scope = "macro" if is_macro else ("holding" if sym in weights else "other")
            for row in rec.get("items") or []:
                if not isinstance(row, dict) or not row.get("title"):
                    continue
                title = _clean_text(row.get("title"), 220)
                url = sanitize_url(row.get("url"))
                dedupe_key = (sym, title.lower(), url.lower())
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                topic = str(row.get("topic") or ("company" if not is_macro else _classify_topic(title, row.get("summary") or "")))
                image = sanitize_image_url(row.get("image"))
                items.append(
                    {
                        "ticker": sym,
                        "scope": scope,
                        "weight_total": weight,
                        "title": title,
                        "summary": _clean_text(row.get("summary") or "", 320),
                        "published": str(row.get("published") or "")[:10],
                        "published_at": str(row.get("published_at") or row.get("published") or ""),
                        "fetched_at": str(row.get("fetched_at") or rec.get("fetched_at") or ""),
                        "source": _clean_text(row.get("source") or "", 60),
                        "provider": str(row.get("provider") or rec.get("provider") or ""),
                        "topic": topic,
                        "url": url,
                        **({"image": image} if image else {}),
                    }
                )
    items.sort(key=lambda r: (r["published_at"] or r["published"], r["weight_total"]), reverse=True)
    counts = {}
    for item in items:
        counts[item["ticker"]] = counts.get(item["ticker"], 0) + 1
    ticker_options = [
        {"ticker": sym, "count": counts[sym], "weight_total": weights.get(sym, 0.0)}
        for sym in sorted(counts.keys(), key=lambda s: (0 if s == "MACRO" else 1, -weights.get(s, 0.0), s))
    ]
    return {
        "items": items,
        "total": len(items),
        "macro_meta": {
            "fetched_at": macro_rec.get("fetched_at") or "",
            "provider": macro_rec.get("provider") or "",
            "stale": macro_rec.get("stale", True),
            "error": macro_rec.get("error"),
        },
        "tickers": ticker_options,
    }


def news_context_slice(items, *, max_bytes=4000, include_topic=False):
    """Build a bounded list of sanitized news items fitting within max_bytes."""
    selected = []
    for item in items or []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        entry = {
            "title": _clean_text(item.get("title"), 180),
            "published": str(item.get("published") or "")[:10],
            "source": _clean_text(item.get("source"), 60),
            "url": sanitize_url(item.get("url")),
            **({"summary": _clean_text(item.get("summary"), 260)} if item.get("summary") else {}),
            **({"topic": str(item.get("topic"))} if include_topic and item.get("topic") else {}),
        }
        candidate = selected + [entry]
        encoded = json.dumps(candidate, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if len(encoded) > max_bytes:
            if not selected and entry.get("summary"):
                # Trim summary if the very first item is slightly oversized.
                entry.pop("summary", None)
                if len(json.dumps([entry], ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= max_bytes:
                    selected.append(entry)
            break
        selected = candidate
    return selected


def default_tickers(store, max_count=12, *, stocks_only=False):
    p = portfolio(store, raw=True)
    excluded = {"cash", "money_market"}
    if stocks_only:
        excluded |= {"etf", "bond_fund"}
    holdings = sorted(
        [
            h
            for h in p.get("holdings") or []
            if h.get("asset_type") not in excluded
            and h.get("active_ticker") != "false"
            and h.get("ticker")
        ],
        key=lambda h: float(h.get("value") or 0),
        reverse=True,
    )
    return [h["ticker"] for h in holdings[:max_count]]


def _write_news_record(store, key, record):
    clean = {k: v for k, v in record.items() if k != "stale"}
    store.write(f"research/news/{key}.json", json.dumps(clean, indent=2, ensure_ascii=False))


def refresh_news(store, tickers=None, *, limit=10, fetcher=None, progress=None, max_age_seconds=0):
    """Fetch and cache dated news headlines for the requested or top holdings."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "updated": 0, "items": 0, "tickers": [], "errors": [], "skipped": "demo_or_e2e"}
    chosen = []
    seen = set()
    for t in (tickers if tickers else default_tickers(store)):
        sym = str(t or "").strip().upper()
        if sym and sym != "MACRO" and sym not in seen:
            seen.add(sym)
            chosen.append(sym)
    chosen = chosen[:20]
    updated, total_items, errors = 0, 0, []
    today = store.today()
    rate_limited_reason = ""
    total = len(chosen)
    for idx, sym in enumerate(chosen, 1):
        prior = load_news_record(store, sym)
        if progress is not None:
            progress(idx, total, sym)
        if max_age_seconds > 0 and prior.get("fetched_at") and not prior.get("error") and not is_news_stale(prior["fetched_at"], max_age_seconds=max_age_seconds):
            total_items += len(prior.get("items") or [])
            continue
        attempt = now()
        if rate_limited_reason:
            _write_news_record(store, sym, {**prior, "error": rate_limited_reason, "attempted_at": attempt})
            errors.append({"ticker": sym, "error": rate_limited_reason})
            continue
        try:
            items = fetch_ticker_news(sym, limit=limit, fetcher=fetcher, today=today)
            provider = items[0]["provider"] if items else ("finnhub" if _finnhub_key() else "rss")
            _write_news_record(
                store,
                sym,
                {"fetched_at": attempt, "provider": provider, "error": None, "attempted_at": attempt, "items": items},
            )
            updated += 1
            total_items += len(items)
        except Exception as exc:
            clean_err = sanitize_error(exc)
            if isinstance(exc, RateLimitError):
                rate_limited_reason = clean_err
            _write_news_record(store, sym, {**prior, "error": clean_err, "attempted_at": attempt})
            errors.append({"ticker": sym, "error": clean_err})
    return {"as_of": now(), "updated": updated, "items": total_items, "tickers": chosen, "errors": errors}


def refresh_macro_news(store, *, limit=20, fetcher=None, max_age_seconds=0):
    """Fetch and cache macro, rate, policy, and geopolitical headlines in research/news/MACRO.json."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "status": "skipped", "items": len(load_macro_news(store, limit=limit)), "errors": []}
    prior = load_news_record(store, "MACRO")
    if max_age_seconds > 0 and prior.get("fetched_at") and not prior.get("error") and not is_news_stale(prior["fetched_at"], max_age_seconds=max_age_seconds):
        return {"as_of": prior["fetched_at"], "status": "cached", "items": len(prior["items"]), "errors": []}
    attempt = now()
    collected = []
    providers = []
    errors = []

    finnhub_key = _finnhub_key()
    if finnhub_key:
        url = f"{FINNHUB_GENERAL_NEWS}?category=general"
        try:
            raw = _call_fetcher(fetcher, url, headers={"X-Finnhub-Token": finnhub_key})
            collected.extend(_parse_finnhub_items(raw, limit=limit, source_url=url, topic="auto", fetched_at=attempt))
            providers.append("finnhub")
        except Exception as exc:
            errors.append(f"finnhub: {sanitize_error(exc)}")

    rss_sources = [
        ("Federal Reserve RSS", FED_PRESS_RSS, "rates"),
        ("CNBC World RSS", CNBC_MACRO_RSS, "auto"),
    ]
    for source_name, rss_url, topic_mode in rss_sources:
        try:
            raw = _call_fetcher(fetcher, rss_url)
            collected.extend(parse_rss(raw, limit=limit, source=source_name, source_url=rss_url, topic=topic_mode, fetched_at=attempt))
            if "rss" not in providers:
                providers.append("rss")
        except Exception as exc:
            errors.append(f"{source_name}: {sanitize_error(exc)}")

    if collected:
        merged = _dedupe_and_sort(collected, limit=limit)
        err_note = "; ".join(errors) if errors else None
        _write_news_record(
            store,
            "MACRO",
            {"fetched_at": attempt, "provider": "+".join(providers) or "rss", "error": err_note, "attempted_at": attempt, "items": merged},
        )
        return {"as_of": attempt, "status": "partial" if errors else "updated", "items": len(merged), "errors": errors}

    clean_err = "; ".join(errors) or "Macro news unavailable"
    _write_news_record(store, "MACRO", {**prior, "error": clean_err, "attempted_at": attempt})
    return {"as_of": attempt, "status": "error", "items": len(prior["items"]), "errors": errors, "error": clean_err}
