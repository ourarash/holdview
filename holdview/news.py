"""Deterministic dated ticker & macro news fetcher cached in research/news/."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None
from hashlib import sha1
import inspect
import json
import os
import html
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
GOOGLE_NEWS_RSS = "https://news.google.com/rss/search?q={query}&hl=en-US&gl=US&ceid=US:en"
CNBC_MACRO_RSS = "https://www.cnbc.com/id/100727362/device/rss/rss.html"
FED_PRESS_RSS = "https://www.federalreserve.gov/feeds/press_all.xml"
# Free publisher headline feeds: titles and teasers only. The links open the publisher's own site,
# where a subscriber's browser login unlocks the full story; Holdview never signs in for them.
PUBLISHER_MACRO_RSS = (
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss"),
    ("Bloomberg", "https://feeds.bloomberg.com/economics/news.rss"),
    ("Bloomberg", "https://feeds.bloomberg.com/technology/news.rss"),
    ("Bloomberg", "https://feeds.bloomberg.com/business/news.rss"),
    ("Bloomberg", "https://feeds.bloomberg.com/politics/news.rss"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/RSSWSJD"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/socialeconomyfeed"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/RSSWorldNews"),
)
FINNHUB_BASE = "https://finnhub.io/api/v1"
FINNHUB_COMPANY_NEWS = f"{FINNHUB_BASE}/company-news"
FINNHUB_GENERAL_NEWS = f"{FINNHUB_BASE}/news"
FMP_STOCK_NEWS = "https://financialmodelingprep.com/stable/news/stock"

HTTP_TIMEOUT = 15
FINNHUB_MIN_INTERVAL = 1.0
GOOGLE_RSS_MIN_INTERVAL = 1.5
GOOGLE_RSS_CADENCE_SECONDS = 6 * 3600
PROVIDER_BACKOFF_SECONDS = 15 * 60
GOOGLE_RSS_BACKOFF_SECONDS = 60 * 60
RETENTION_DAYS = 30
TICKER_RETENTION_MAX_ITEMS = 500
MACRO_RETENTION_MAX_ITEMS = 1200
SUMMARY_MAX_CHARS = 1500
DEFAULT_FETCH_LIMIT = 50
DEFAULT_MACRO_LIMIT = 100

SECRET_QUERY_KEYS = {"token", "apikey", "api_key", "key", "secret"}
SECRET_ENV_KEYS = ("FINNHUB_API_KEY", "FMP_API_KEY", "TIINGO_API_KEY")

_BLOCKED_IMAGE_SNIPPETS = (
    "s.yimg.com/rz/stage/p/yahoo_finance_",
    "/1x1.",
    "pixel.gif",
    "spacer.gif",
    "transparent-1x1",
)
_BLOCKED_IMAGE_PARAM_RE = re.compile(r"(?:^|&)(?:width|w)=1(?:&|$)", re.IGNORECASE)

_PROVIDER_PRIORITY = {"sec": 0, "finnhub": 1, "fmp": 2, "rss": 3, "google_rss": 4, "hash": 5}

_CORP_SUFFIX_RE = re.compile(
    r"\b(?:inc|incorporated|corp|corporation|co|company|holdings?|ltd|limited|plc|nv|sa|ag|lp|llc|group|the|"
    r"class\s+[abc]|cl\s+[abc]|common\s+stock|ordinary\s+shares?)\b",
    re.IGNORECASE,
)

# Short or dictionary-like words that must never auto-match on stripped single tokens.
_AMBIGUOUS_COMPANY_WORDS = {
    "a", "all", "air", "arm", "best", "big", "box", "car", "cash", "cat", "cook", "dash", "dog",
    "f", "fast", "fit", "gap", "gm", "go", "hd", "it", "key", "ma", "meta", "now", "on", "open",
    "play", "plug", "run", "save", "see", "spot", "sun", "t", "true", "v", "way", "zoom",
}

DEFAULT_COMPANY_ALIASES: dict[str, list[str]] = {
    "NVDA": ["nvidia"],
    "AAPL": ["apple"],
    "MSFT": ["microsoft"],
    "AMZN": ["amazon"],
    "GOOGL": ["alphabet", "google"],
    "GOOG": ["alphabet", "google"],
    "META": ["meta platforms", "facebook"],
    "TSLA": ["tesla"],
    "AVGO": ["broadcom"],
    "AMD": ["advanced micro devices"],
    "NFLX": ["netflix"],
    "TSM": ["tsmc", "taiwan semiconductor"],
    "NCLH": ["norwegian cruise", "norwegian cruise line"],
    "JPM": ["jpmorgan", "jp morgan"],
    "BRK.B": ["berkshire hathaway"],
    "BRK-B": ["berkshire hathaway"],
    "ORCL": ["oracle"],
    "F": ["ford motor"],
    "ON": ["onsemi", "on semiconductor"],
    "ALL": ["allstate"],
    "IT": ["gartner"],
    "HD": ["home depot"],
    "GAP": ["gap inc"],
    "ARM": ["arm holdings"],
    "V": ["visa inc"],
    "MA": ["mastercard"],
    "T": ["at&t"],
    "GM": ["general motors"],
}

_NON_TICKER_ACRO = {
    "AI", "AM", "API", "AT", "BY", "CEO", "CFO", "COO", "CPI", "CTO", "DOJ", "EPS", "ESG",
    "ETF", "ETFS", "EU", "FAQ", "FED", "FOMC", "FTC", "GAAP", "GDP", "GOP", "GPU", "CPUS",
    "GPUS", "HTML", "IMF", "IN", "IPO", "IPOS", "IRS", "IT", "MA", "MM", "NO", "NYSE", "ON",
    "OPEX", "PE", "PM", "PPI", "Q1", "Q2", "Q3", "Q4", "SEC", "SO", "SP", "THE", "TO", "TTM",
    "UK", "UN", "US", "USA", "USD", "VS", "YOY", "YTD",
}

_LISTICLE_RE = re.compile(
    r"\b(?:(?:top|best|worst|\d+)\s+(?:[\w-]+\s+){0,2}stocks?|stocks?\s+to\s+(?:watch|buy|sell|avoid|own)|"
    r"\d+\s+other\s+(?:[\w-]+\s+){0,2}stocks?)\b",
    re.IGNORECASE,
)
_SUMMARY_LISTICLE_RE = re.compile(
    r"\b(?:recently published the list|ranked \d+(?:st|nd|rd|th)|top \d+ stocks|list of \d+ stocks)\b",
    re.IGNORECASE,
)

_MULTI_TICKER_LIST_RE = re.compile(
    r"\b([A-Z]{2,5})\s*,\s*([A-Z]{2,5})\s*(?:,\s*(?:and\s+)?|\s+and\s+)([A-Z]{2,5})\b"
)
_CASHTAG_OR_PAREN_RE = re.compile(r"(?:\$([A-Z]{1,5})\b|\(([A-Z]{1,5}(?:\.[A-Z])?)\)|(?:NASDAQ|NYSE|AMEX)\s*:\s*([A-Z]{1,5}(?:\.[A-Z])?))")
_UPPER_TOKEN_RE = re.compile(r"\b([A-Z]{2,5}(?:\.[A-Z])?)\b")

_TICKER_STEM_RE = re.compile(r"^[A-Z0-9.-]{1,15}$")
_RESERVED_NEWS_FILES = {"SAVED", "ARTICLES", "PROVIDER_STATE", "ALIASES", "SEEN", "URL_CACHE"}

_finnhub_lock = threading.Lock()
_finnhub_last = 0.0
_google_rss_lock = threading.Lock()
_google_rss_last = 0.0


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
    """Allow only https image URLs, filtering credential tokens and known generic placeholder logos."""
    cleaned = sanitize_url(url)
    if not cleaned:
        return ""
    parts = urlsplit(cleaned)
    if parts.scheme.lower() != "https":
        return ""
    lowered = cleaned.lower()
    if any(snippet in lowered for snippet in _BLOCKED_IMAGE_SNIPPETS):
        return ""
    if parts.query and _BLOCKED_IMAGE_PARAM_RE.search(parts.query):
        return ""
    return cleaned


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


def _parse_iso_dt(stamp):
    if not stamp:
        return None
    raw = str(stamp).strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        if len(raw) >= 10 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw[:10]):
            try:
                return datetime.fromisoformat(raw[:10] + "T12:00:00+00:00")
            except ValueError:
                return None
        return None


def is_news_stale(fetched_at, *, max_age_seconds=86400, now_dt=None):
    dt = _parse_iso_dt(fetched_at)
    if dt is None:
        return True
    ref_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return (ref_dt - dt).total_seconds() > max_age_seconds


def _pace_finnhub():
    global _finnhub_last
    with _finnhub_lock:
        wait = FINNHUB_MIN_INTERVAL - (time.monotonic() - _finnhub_last)
        if wait > 0:
            time.sleep(wait)
        _finnhub_last = time.monotonic()


def _pace_google_rss():
    global _google_rss_last
    with _google_rss_lock:
        wait = GOOGLE_RSS_MIN_INTERVAL - (time.monotonic() - _google_rss_last)
        if wait > 0:
            time.sleep(wait)
        _google_rss_last = time.monotonic()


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
        params = [
            p
            for p in inspect.signature(fetcher).parameters.values()
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        ]
        has_kw = any(
            p.kind == inspect.Parameter.VAR_KEYWORD or p.name == "headers"
            for p in inspect.signature(fetcher).parameters.values()
        )
    except (TypeError, ValueError):
        params, has_kw = [], False
    if has_kw and headers is not None:
        return fetcher(url, headers=headers)
    if len(params) >= 2:
        return fetcher(url, headers)
    return fetcher(url)


def _clean_text(text, max_len):
    raw = str(text or "")
    if "&" in raw:
        # RSS descriptions arrive entity-encoded (e.g. "&nbsp;&nbsp;"); display needs plain text.
        raw = html.unescape(raw)
    return " ".join(raw.split())[:max_len]


# Yahoo quote, chart and options-contract pages that search feeds return as "news".
_QUOTE_PAGE_RE = re.compile(
    r"\((?:[A-Z.]{1,6})\d{6}[CP]\d{8}\)"  # option contract symbol, e.g. (ZS261211C00330000)
    r"|stock (?:price, news, quote (?:&|and) history|historical prices (?:&|and) data)"
    r"|interactive stock chart|\boption chain\b",
    re.IGNORECASE,
)


def is_quote_page(title):
    """True for price-quote and options-chain pages that carry no news."""
    return bool(_QUOTE_PAGE_RE.search(str(title or "")))


def useful_summary(summary, title, source=""):
    """Plain-text summary, or "" when it only repeats the headline (and source)."""
    text = _clean_text(summary, SUMMARY_MAX_CHARS)
    # Some feeds glue a section label onto the first sentence ("Key TakeawaysMeta stock rose…").
    text = re.sub(r"^(?:key takeaways|key points|highlights|summary)\s*:?\s*", "", text, flags=re.IGNORECASE)
    head = _clean_text(title, 260)
    if not text or not head:
        return text
    rest = text
    if rest.lower().startswith(head.lower()):
        rest = rest[len(head):]
    src = _clean_text(source, 80)
    rest = rest.strip(" -–—|·:")
    if src and rest.lower().rstrip(". ") in {src.lower().rstrip(". "), ""}:
        return ""
    if not rest.strip(" -–—|·:."):
        return ""
    return _whole_sentences(text)


def _whole_sentences(text):
    """Drop a trailing fragment that a fixed-length feed summary cut mid-sentence."""
    if re.search(r"[.!?][\"'”’)]?$", text) and not re.search(r"\b[A-Z][a-z]{1,3}\.$", text):
        return text
    sentences = re.findall(r".+?[.!?][\"'”’)]?(?=\s+[A-Z“\"']|$)", text)
    kept = [x.strip() for x in sentences if not re.search(r"\b[A-Z][a-z]{1,3}\.$", x.strip())]
    whole = " ".join(kept)
    # Keep the cut text when no complete sentence survives; a partial summary beats none.
    return whole if len(whole) >= 60 else text


@contextmanager
def _news_write_lock(store):
    """Acquire intra-process Store.lock and cross-process advisory flock around cache reload/merge/write."""
    lock_path = store.path("research/news/.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with store.lock:
        if fcntl is None:
            yield
            return
        with lock_path.open("a+", encoding="utf-8") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def is_ticker_news_file(path) -> bool:
    """Return True only for ticker/MACRO news JSON files, excluding internal state and reference files."""
    if not path.is_file() or path.suffix.lower() != ".json":
        return False
    stem = path.stem
    if not stem or stem.startswith("_") or stem.startswith("."):
        return False
    upper = stem.upper()
    if upper in _RESERVED_NEWS_FILES:
        return False
    return bool(_TICKER_STEM_RE.fullmatch(upper))


def iter_ticker_news_paths(store):
    """Yield sorted Paths for ticker and MACRO news archives inside research/news/."""
    news_dir = store.root / "research" / "news"
    if not news_dir.is_dir():
        return []
    return [p for p in sorted(news_dir.glob("*.json")) if is_ticker_news_file(p)]


def _extract_finnhub_url_id(url: str) -> str:
    cleaned = sanitize_url(url)
    if not cleaned:
        return ""
    try:
        parts = urlsplit(cleaned)
    except ValueError:
        return ""
    if "finnhub.io" not in (parts.hostname or "").lower():
        return ""
    for k, v in parse_qsl(parts.query, keep_blank_values=False):
        if k.lower() == "id" and v:
            token = re.sub(r"[^A-Za-z0-9_-]", "", str(v))
            if token:
                return token[:24]
    return ""


def compute_article_id(
    provider: str,
    *,
    native_id="",
    url="",
    title="",
    published="",
    source="",
) -> str:
    """Compute immutable namespaced article_id preserving Finnhub URL id= parity with legacy cached items."""
    prov = str(provider or "").strip().lower()
    cleaned_url = sanitize_url(url)
    fh_url_id = _extract_finnhub_url_id(cleaned_url)
    if fh_url_id:
        return f"finnhub:{fh_url_id}"

    native = str(native_id or "").strip()
    if prov == "finnhub" and native:
        return f"finnhub:{re.sub(r'[^A-Za-z0-9_-]', '', native)[:24]}"
    if prov == "sec" and native:
        return f"sec:{re.sub(r'[^A-Za-z0-9_.-]', '', native)[:32]}"
    if prov == "fmp" and native:
        return f"fmp:{re.sub(r'[^A-Za-z0-9_.-]', '', native)[:24]}"
    if prov in {"rss", "google_rss"} and native:
        prefix = "google_rss" if prov == "google_rss" else "rss"
        return f"{prefix}:{sha1(native.encode('utf-8')).hexdigest()[:16]}"

    norm_title = _clean_text(title, 220).lower()
    pub_day = str(published or "")[:10]
    norm_src = _clean_text(source, 60).lower()
    basis = cleaned_url.lower() if cleaned_url else f"{norm_title}|{pub_day}|{norm_src}"
    return f"hash:{sha1(basis.encode('utf-8')).hexdigest()[:16]}"


def _ensure_item_identity(item: dict) -> dict:
    """Backfill deterministic article_id and aliases on legacy cached items without mutating existing IDs."""
    if not isinstance(item, dict):
        return item
    out = dict(item)
    existing_id = str(out.get("article_id") or out.get("id") or "").strip()
    if existing_id:
        out["article_id"] = existing_id
    else:
        out["article_id"] = compute_article_id(
            str(out.get("provider") or ""),
            native_id=out.get("provider_id") or "",
            url=out.get("url") or "",
            title=out.get("title") or "",
            published=out.get("published") or out.get("published_at") or "",
            source=out.get("source") or "",
        )
    aliases = out.get("aliases")
    if isinstance(aliases, list):
        clean_aliases = sorted({str(a).strip() for a in aliases if str(a).strip() and str(a).strip() != out["article_id"]})
        if clean_aliases:
            out["aliases"] = clean_aliases
        else:
            out.pop("aliases", None)
    else:
        out.pop("aliases", None)
    return out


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


def load_news_aliases(store) -> dict[str, list[str]]:
    """Load default unambiguous company aliases merged with optional workspace overrides in _aliases.json."""
    merged: dict[str, list[str]] = {k: list(v) for k, v in DEFAULT_COMPANY_ALIASES.items()}
    if store is None:
        return merged
    path = store.path("research/news/_aliases.json")
    if not path.is_file():
        return merged
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return merged
    if not isinstance(raw, dict):
        return merged
    for key, val in raw.items():
        sym = str(key or "").strip().upper()
        if not sym or not isinstance(val, list):
            continue
        cleaned = [_clean_text(x, 80).lower() for x in val if _clean_text(x, 80)]
        if cleaned:
            merged[sym] = cleaned
    return merged


def _strip_company_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9&\s.-]", " ", str(name or ""))
    cleaned = _CORP_SUFFIX_RE.sub(" ", cleaned)
    return " ".join(cleaned.split()).lower()


def _portfolio_company_meta(store, position_state=None) -> tuple[dict[str, dict], set[str]]:
    """Build per-ticker company names, asset_types, and known ticker universe for relevance classification."""
    p = position_state if position_state is not None else portfolio(store, raw=True)
    meta: dict[str, dict] = {}
    known_tickers: set[str] = set()

    for r in store.rows("filings/tickers.csv"):
        sym = str(r.get("ticker") or "").strip().upper()
        if sym:
            known_tickers.add(sym)
            meta.setdefault(sym, {"asset_type": "stock", "name": ""})
            if r.get("title") and not meta[sym]["name"]:
                meta[sym]["name"] = str(r["title"])

    for h in p.get("holdings") or []:
        sym = str(h.get("ticker") or "").strip().upper()
        if not sym:
            continue
        atype = str(h.get("asset_type") or "").lower()
        if atype in {"cash", "money_market"}:
            continue
        known_tickers.add(sym)
        entry = meta.setdefault(sym, {"asset_type": atype or "stock", "name": ""})
        if atype:
            entry["asset_type"] = atype
        if h.get("description") and not entry["name"]:
            entry["name"] = str(h["description"])

    for r in store.rows("watchlist.csv"):
        sym = str(r.get("ticker") or "").strip().upper()
        if sym:
            known_tickers.add(sym)
            meta.setdefault(sym, {"asset_type": "stock", "name": ""})

    return meta, known_tickers


def classify_ticker_relevance(
    ticker: str,
    title: str,
    summary: str = "",
    *,
    asset_type: str = "stock",
    company_name: str = "",
    aliases: list[str] | tuple[str, ...] = (),
    known_tickers: set[str] | frozenset[str] = frozenset(),
) -> str | None:
    """Classify a ticker story as 'direct', 'roundup', or None (skipped for ETFs/funds)."""
    sym = str(ticker or "").strip().upper()
    if not sym or sym == "MACRO":
        return None
    if str(asset_type or "").lower() in {"etf", "bond_fund", "cash", "money_market"}:
        return None

    head = _clean_text(title, 260)
    lead = _clean_text(summary, 320)
    combined = f"{head} {lead}".strip()
    if not combined:
        return "roundup"

    # Reject multi-stock listicles / multi-ticker roundups even if company name & ticker appear.
    if _LISTICLE_RE.search(head) or _MULTI_TICKER_LIST_RE.search(head) or _SUMMARY_LISTICLE_RE.search(lead):
        return "roundup"

    mentioned: set[str] = set()
    for g1, g2, g3 in _CASHTAG_OR_PAREN_RE.findall(head):
        tok = (g1 or g2 or g3).upper()
        if tok and tok not in _NON_TICKER_ACRO:
            mentioned.add(tok)
    for tok in _UPPER_TOKEN_RE.findall(head):
        if tok in _NON_TICKER_ACRO:
            continue
        if tok in known_tickers or tok == sym:
            mentioned.add(tok)
    if len(mentioned) >= 3:
        return "roundup"

    # Build unambiguous name/alias terms for this ticker (explicitly configured aliases apply verbatim).
    terms: list[str] = []
    for raw_alias in aliases:
        norm = " ".join(str(raw_alias or "").split()).lower()
        if norm and norm not in terms:
            terms.append(norm)
    stripped_name = _strip_company_name(company_name)
    if stripped_name and (len(stripped_name.split()) >= 2 or (len(stripped_name) >= 4 and stripped_name not in _AMBIGUOUS_COMPANY_WORDS)):
        if stripped_name not in terms:
            terms.append(stripped_name)
    elif stripped_name in _AMBIGUOUS_COMPANY_WORDS and company_name:
        # Preserve multi-word corporate phrase like "Arm Holdings" or "Gap Inc" when original description has suffix.
        orig_phrase = " ".join(re.sub(r"[^A-Za-z0-9&\s.-]", " ", str(company_name)).split()).lower()
        if len(orig_phrase.split()) >= 2 and orig_phrase not in terms:
            terms.append(orig_phrase)

    lowered = combined.lower()
    for term in terms:
        if re.search(rf"\b{re.escape(term)}\b", lowered):
            return "direct"

    esc_sym = re.escape(sym)
    explicit_symbol_re = re.compile(rf"(?:\${esc_sym}\b|\({esc_sym}\)|(?:NASDAQ|NYSE|AMEX)\s*:\s*{esc_sym}\b)")
    if explicit_symbol_re.search(combined):
        return "direct"

    base_sym = sym.split(".", 1)[0].split("-", 1)[0]
    if len(base_sym) >= 4 and sym not in _NON_TICKER_ACRO:
        if re.search(rf"(?<![A-Za-z0-9]){esc_sym}(?![A-Za-z0-9])", combined):
            return "direct"

    return "roundup"


def _interleave_sources(items: list[dict], *, limit: int, max_share: float = 0.40) -> list[dict]:
    """Select up to limit items while capping dominant sources softly when alternative sources exist."""
    if not items or limit <= 0:
        return []
    ordered = sorted(
        items,
        key=lambda r: (
            r.get("published_at") or r.get("published") or "",
            1 if r.get("relevance") == "direct" else 0,
        ),
        reverse=True,
    )
    cap = max(1, int(limit * max_share))
    chosen: list[dict] = []
    deferred: list[dict] = []
    counts: dict[str, int] = {}
    for row in ordered:
        src = str(row.get("source") or "News").lower()
        if counts.get(src, 0) < cap:
            chosen.append(row)
            counts[src] = counts.get(src, 0) + 1
            if len(chosen) >= limit:
                break
        else:
            deferred.append(row)
    if len(chosen) < limit and deferred:
        chosen.extend(deferred[: limit - len(chosen)])
    chosen.sort(key=lambda r: (r.get("published_at") or r.get("published") or ""), reverse=True)
    return chosen[:limit]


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


def parse_rss(
    xml_bytes,
    *,
    limit=DEFAULT_FETCH_LIMIT,
    source="Yahoo Finance RSS",
    source_url="",
    topic="",
    fetched_at="",
    provider="rss",
):
    """Parse RSS/Atom XML into dated, linkable headline records supporting <source url='...'> publisher metadata."""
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
        item_source = source
        pub_domain = ""
        if is_atom:
            title = _clean_text(node.findtext("{http://www.w3.org/2005/Atom}title"), 220)
            link_el = node.find("{http://www.w3.org/2005/Atom}link")
            url = sanitize_url(link_el.attrib.get("href", "") if link_el is not None else "")
            guid = (node.findtext("{http://www.w3.org/2005/Atom}id") or "").strip()
            pub_raw = (node.findtext("{http://www.w3.org/2005/Atom}updated") or node.findtext("{http://www.w3.org/2005/Atom}published") or "").strip()
            summary = _clean_text(re.sub(r"<[^>]+>", " ", node.findtext("{http://www.w3.org/2005/Atom}summary") or ""), SUMMARY_MAX_CHARS)
        else:
            src_el = node.find("source")
            if src_el is not None:
                src_txt = _clean_text(src_el.text, 80)
                if src_txt:
                    item_source = src_txt
                src_href = sanitize_url(src_el.attrib.get("url"))
                if src_href:
                    host = (urlsplit(src_href).hostname or "").lower()
                    pub_domain = host[4:] if host.startswith("www.") else host
            raw_title = _clean_text(node.findtext("title"), 220)
            suffix = f" - {item_source}"
            if src_el is not None and raw_title.endswith(suffix) and len(raw_title) > len(suffix) + 8:
                raw_title = raw_title[: -len(suffix)].strip()
            title = raw_title
            url = sanitize_url(node.findtext("link"))
            guid = (node.findtext("guid") or "").strip()
            pub_raw = (node.findtext("pubDate") or "").strip()
            summary = _clean_text(re.sub(r"<[^>]+>", " ", node.findtext("description") or ""), SUMMARY_MAX_CHARS)
        if not title or title in seen or is_quote_page(title):
            continue
        seen.add(title)
        summary = useful_summary(summary, title, item_source)
        if not pub_domain and url:
            host = (urlsplit(url).hostname or "").lower()
            if host and host not in {"news.google.com", "finnhub.io"}:
                pub_domain = host[4:] if host.startswith("www.") else host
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
        article_id = compute_article_id(provider, native_id=guid, url=url, title=title, published=pub_date, source=item_source)
        record = {
            "article_id": article_id,
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": item_source,
            "provider": provider,
            **({"domain": pub_domain} if pub_domain else {}),
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
            **({"source_url": clean_source_url} if clean_source_url else {}),
            **({"topic": resolved_topic} if resolved_topic else {}),
        }
        items.append(record)
        if len(items) >= limit:
            break
    return _dedupe_and_sort(items, limit=limit)


def _parse_finnhub_items(raw_bytes, *, limit=DEFAULT_FETCH_LIMIT, source_url="", topic="", fetched_at=""):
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
    candidates = []
    seen_ids = set()
    seen_titles = set()
    for row in payload:
        if not isinstance(row, dict):
            continue
        title = _clean_text(row.get("headline"), 220)
        url = sanitize_url(row.get("url"))
        source = _clean_text(row.get("source") or "Finnhub", 80)
        if not title:
            continue
        stamp = row.get("datetime")
        pub_iso = ""
        pub_date = ""
        if isinstance(stamp, (int, float)) and stamp > 0:
            dt = datetime.fromtimestamp(int(stamp), timezone.utc)
            pub_iso = dt.isoformat()
            pub_date = dt.date().isoformat()
        article_id = compute_article_id(
            "finnhub",
            native_id=row.get("id") or "",
            url=url,
            title=title,
            published=pub_date,
            source=source,
        )
        title_key = title.lower()
        if article_id in seen_ids or title_key in seen_titles:
            continue
        seen_ids.add(article_id)
        seen_titles.add(title_key)
        summary = _clean_text(row.get("summary"), SUMMARY_MAX_CHARS)
        resolved_topic = _resolve_topic(topic, title, summary)
        image = sanitize_image_url(row.get("image"))
        record = {
            "article_id": article_id,
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": source,
            "provider": "finnhub",
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
            **({"source_url": clean_source_url} if clean_source_url else {}),
            **({"topic": resolved_topic} if resolved_topic else {}),
        }
        candidates.append(record)
    return _interleave_sources(candidates, limit=limit)


def _dedupe_and_sort(items, *, limit):
    seen_ids = set()
    seen_titles = set()
    seen_urls = set()
    result = []
    ordered = sorted(items, key=lambda r: (r.get("published_at") or r.get("published") or ""), reverse=True)
    for item in ordered:
        item = _ensure_item_identity(item)
        aid = item.get("article_id") or ""
        title_key = _clean_text(item.get("title"), 220).lower()
        url_key = sanitize_url(item.get("url")).lower()
        if not title_key or (aid and aid in seen_ids) or title_key in seen_titles or (url_key and url_key in seen_urls):
            continue
        if aid:
            seen_ids.add(aid)
        seen_titles.add(title_key)
        if url_key:
            seen_urls.add(url_key)
        result.append(item)
        if len(result) >= limit:
            break
    return result


def _parse_fmp_news_items(raw_payload, *, limit=DEFAULT_FETCH_LIMIT, fetched_at=""):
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
        title = _clean_text(row.get("title"), 220)
        url = sanitize_url(row.get("url"))
        if not title or title in seen:
            continue
        seen.add(title)
        raw_dt = str(row.get("publishedDate") or "").strip()
        pub_date = raw_dt[:10]
        pub_iso = raw_dt.replace(" ", "T") + "Z" if raw_dt and "T" not in raw_dt else raw_dt
        summary = _clean_text(row.get("text") or row.get("summary") or "", SUMMARY_MAX_CHARS)
        image = sanitize_image_url(row.get("image"))
        source = _clean_text(row.get("site") or row.get("publisher") or "FMP", 60)
        article_id = compute_article_id("fmp", native_id=row.get("id") or "", url=url, title=title, published=pub_date, source=source)
        record = {
            "article_id": article_id,
            "title": title,
            "published": pub_date,
            "published_at": pub_iso,
            "fetched_at": fetched,
            "url": url,
            "source": source,
            "provider": "fmp",
            **({"summary": summary} if summary else {}),
            **({"image": image} if image else {}),
        }
        items.append(record)
        if len(items) >= limit:
            break
    return _dedupe_and_sort(items, limit=limit)


def _saved_article_ids(store) -> set[str]:
    """Return article_ids (plus any aliases) saved under research/news/saved.json so retention never evicts them."""
    if store is None:
        return set()
    path = store.path("research/news/saved.json")
    if not path.is_file():
        return set()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    rows = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        return set()
    ids: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("article_id") or row.get("id") or "").strip()
        if aid:
            ids.add(aid)
        for alias in row.get("aliases") or []:
            if alias:
                ids.add(str(alias).strip())
    return ids


def _merge_two_items(existing: dict, incoming: dict, *, now_iso: str) -> dict:
    """Merge an incoming headline into an existing record preserving identity, aliases, and non-empty fields."""
    ex = _ensure_item_identity(existing)
    inc = _ensure_item_identity(incoming)

    ex_first = str(ex.get("first_seen_at") or ex.get("fetched_at") or now_iso)
    inc_first = str(inc.get("first_seen_at") or inc.get("fetched_at") or now_iso)

    ex_id = ex["article_id"]
    inc_id = inc["article_id"]
    if ex_id == inc_id:
        winner_id = ex_id
        absorbed: list[str] = []
    elif ex_first != inc_first:
        winner_id, loser_id = (ex_id, inc_id) if ex_first < inc_first else (inc_id, ex_id)
        absorbed = [loser_id]
    else:
        ex_rank = _PROVIDER_PRIORITY.get(str(ex.get("provider") or "").lower(), 99)
        inc_rank = _PROVIDER_PRIORITY.get(str(inc.get("provider") or "").lower(), 99)
        winner_id, loser_id = (ex_id, inc_id) if ex_rank <= inc_rank else (inc_id, ex_id)
        absorbed = [loser_id]

    all_aliases = {
        *(str(a).strip() for a in (ex.get("aliases") or []) if str(a).strip()),
        *(str(a).strip() for a in (inc.get("aliases") or []) if str(a).strip()),
        *absorbed,
    }
    all_aliases.discard(winner_id)

    merged = dict(ex)
    for k, v in inc.items():
        if k in {"article_id", "aliases", "first_seen_at", "summary", "image", "final_url", "domain", "relevance"}:
            continue
        if v not in ("", None):
            merged[k] = v

    merged["article_id"] = winner_id
    if all_aliases:
        merged["aliases"] = sorted(all_aliases)
    else:
        merged.pop("aliases", None)
    merged["first_seen_at"] = min(ex_first, inc_first)

    # Preserve non-empty cached text/media/resolution fields when incoming payload is sparser.
    ex_summary = _clean_text(ex.get("summary"), SUMMARY_MAX_CHARS)
    inc_summary = _clean_text(inc.get("summary"), SUMMARY_MAX_CHARS)
    best_summary = inc_summary if len(inc_summary) > len(ex_summary) else (ex_summary or inc_summary)
    if best_summary:
        merged["summary"] = best_summary

    best_image = sanitize_image_url(inc.get("image")) or sanitize_image_url(ex.get("image"))
    if best_image:
        merged["image"] = best_image
    else:
        merged.pop("image", None)

    best_final = sanitize_url(inc.get("final_url")) or sanitize_url(ex.get("final_url"))
    if best_final:
        merged["final_url"] = best_final
    best_domain = str(inc.get("domain") or ex.get("domain") or "").strip()
    if best_domain:
        merged["domain"] = best_domain

    # Keep strongest ticker relevance if either pass tagged direct.
    ex_rel = ex.get("relevance")
    inc_rel = inc.get("relevance")
    if ex_rel == "direct" or inc_rel == "direct":
        merged["relevance"] = "direct"
    elif inc_rel or ex_rel:
        merged["relevance"] = inc_rel or ex_rel

    return merged


def _merge_news_items(
    existing_items: list[dict],
    incoming_items: list[dict],
    *,
    now_iso: str,
    reference_dt: datetime | None = None,
    retention_days: int = RETENTION_DAYS,
    max_items: int = TICKER_RETENTION_MAX_ITEMS,
    saved_ids: set[str] | frozenset[str] = frozenset(),
) -> list[dict]:
    """Merge incoming items into existing history with alias-preserving identity, 30-day retention, and roundup-first eviction."""
    records: list[dict] = []
    by_key: dict[str, int] = {}

    def _keys_for(row: dict) -> list[str]:
        keys = [row["article_id"]]
        for alias in row.get("aliases") or []:
            keys.append(str(alias))
        url_k = sanitize_url(row.get("final_url") or row.get("url")).lower()
        if url_k:
            keys.append(f"url:{url_k}")
        title_k = _clean_text(row.get("title"), 220).lower()
        pub_k = str(row.get("published") or "")[:10]
        if title_k:
            keys.append(f"tp:{title_k}|{pub_k}")
        return keys

    for raw_row in [*(existing_items or []), *(incoming_items or [])]:
        if not isinstance(raw_row, dict) or not raw_row.get("title"):
            continue
        row = _ensure_item_identity(raw_row)
        row.setdefault("first_seen_at", str(row.get("fetched_at") or now_iso))
        keys = _keys_for(row)
        match_idx = next((by_key[k] for k in keys if k in by_key), None)
        if match_idx is None:
            idx = len(records)
            records.append(row)
            for k in keys:
                by_key[k] = idx
        else:
            merged = _merge_two_items(records[match_idx], row, now_iso=now_iso)
            records[match_idx] = merged
            for k in _keys_for(merged):
                by_key[k] = match_idx

    ref_dt = (reference_dt or _parse_iso_dt(now_iso) or datetime.now(timezone.utc)).astimezone(timezone.utc)
    cutoff = ref_dt - timedelta(days=retention_days)

    retained: list[dict] = []
    for row in records:
        row_ids = {row["article_id"], *(str(a) for a in (row.get("aliases") or []))}
        is_saved = bool(row_ids & saved_ids)
        stamp_dt = _parse_iso_dt(row.get("published_at") or row.get("published") or row.get("first_seen_at") or row.get("fetched_at"))
        if is_saved or stamp_dt is None or stamp_dt >= cutoff:
            retained.append(row)

    if len(retained) > max_items:
        # Never evict saved items; evict oldest non-direct (roundup/untagged) items before direct stories.
        excess = len(retained) - max_items
        indexed = list(enumerate(retained))

        def _evict_key(pair):
            _, r = pair
            row_ids = {r["article_id"], *(str(a) for a in (r.get("aliases") or []))}
            protected = 2 if (row_ids & saved_ids) else (1 if r.get("relevance") == "direct" else 0)
            ts = str(r.get("published_at") or r.get("published") or r.get("first_seen_at") or "")
            return (protected, ts)

        drop_indices = {idx for idx, _ in sorted(indexed, key=_evict_key)[:excess]}
        retained = [r for idx, r in enumerate(retained) if idx not in drop_indices]

    retained.sort(key=lambda r: (r.get("published_at") or r.get("published") or ""), reverse=True)
    return retained


def _load_provider_state_unlocked(store) -> dict:
    path = store.path("research/news/_provider_state.json")
    if not path.is_file():
        return {"providers": {}, "tickers": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"providers": {}, "tickers": {}}
    if not isinstance(raw, dict):
        return {"providers": {}, "tickers": {}}
    return {
        "providers": dict(raw.get("providers") or {}) if isinstance(raw.get("providers"), dict) else {},
        "tickers": dict(raw.get("tickers") or {}) if isinstance(raw.get("tickers"), dict) else {},
    }


def _save_provider_state_unlocked(store, state: dict) -> None:
    store.write("research/news/_provider_state.json", json.dumps(state, indent=2, ensure_ascii=False))


def _provider_in_backoff(provider_entry: dict | None, *, current_dt: datetime) -> bool:
    if not isinstance(provider_entry, dict):
        return False
    retry_at = _parse_iso_dt(str(provider_entry.get("next_retry_at") or ""))
    return retry_at is not None and current_dt < retry_at


def _ticker_last_success(store, sym: str, state: dict) -> str:
    """Return latest successful refresh timestamp for scheduling overdue holdings cleanly."""
    t_state = state.get("tickers", {}).get(sym)
    if isinstance(t_state, dict):
        stamps = [
            str(v.get("last_success_at") or "")
            for v in t_state.values()
            if isinstance(v, dict) and v.get("last_success_at")
        ]
        if stamps:
            return max(stamps)
    rec = load_news_record(store, sym)
    # Historical records without error count via fetched_at; errored caches with no prior success stay empty.
    if rec.get("fetched_at") and not rec.get("error"):
        return str(rec["fetched_at"])
    return str(rec.get("fetched_at") or "")


def _record_provider_outcome_unlocked(
    state: dict,
    *,
    ticker: str,
    provider: str,
    ok: bool,
    attempt_iso: str,
    error: str | None = None,
    retry_at_iso: str | None = None,
) -> None:
    providers = state.setdefault("providers", {})
    p_entry = dict(providers.get(provider) or {})
    p_entry["last_attempt_at"] = attempt_iso
    if ok:
        p_entry["last_success_at"] = attempt_iso
        p_entry["error"] = None
        p_entry.pop("next_retry_at", None)
    else:
        p_entry["error"] = error
        if retry_at_iso:
            p_entry["next_retry_at"] = retry_at_iso
    providers[provider] = p_entry

    tickers = state.setdefault("tickers", {})
    t_map = dict(tickers.get(ticker) or {})
    t_entry = dict(t_map.get(provider) or {})
    t_entry["last_attempt_at"] = attempt_iso
    if ok:
        t_entry["last_success_at"] = attempt_iso
        t_entry["error"] = None
        t_entry.pop("next_retry_at", None)
    else:
        t_entry["error"] = error
        if retry_at_iso:
            t_entry["next_retry_at"] = retry_at_iso
    t_map[provider] = t_entry
    tickers[ticker] = t_map


def fetch_google_ticker_news(ticker, *, company_name="", limit=25, fetcher=None):
    """Fetch headlines from Google News RSS carrying <source url='...'> publisher metadata."""
    symbol = str(ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,15}", symbol):
        raise ValueError("Invalid ticker for Google News collection")
    clean_name = _strip_company_name(company_name)
    if clean_name and clean_name not in _AMBIGUOUS_COMPANY_WORDS:
        q_str = f'"{clean_name}" OR {symbol} stock'
    else:
        q_str = f"{symbol} stock"
    url = GOOGLE_NEWS_RSS.format(query=quote(q_str))
    if fetcher is None:
        _pace_google_rss()
    raw = _call_fetcher(fetcher, url)
    return parse_rss(raw, limit=limit, source="Google News", source_url=url, provider="google_rss")


def _fetch_ticker_news_with_meta(
    ticker,
    *,
    limit=DEFAULT_FETCH_LIMIT,
    fetcher=None,
    today=None,
    skip_providers=frozenset(),
    include_google_rss=False,
    company_name="",
    now_dt=None,
):
    symbol = str(ticker or "").strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,15}", symbol):
        raise ValueError("Invalid ticker for news collection")

    collected: list[dict] = []
    providers_used: list[str] = []
    meta_notes: dict[str, str] = {}

    rate_limited_providers: dict[str, str] = {}

    finnhub_key = _finnhub_key()
    if finnhub_key and "finnhub" not in skip_providers:
        end_day = today or (now_dt.date() if now_dt else datetime.now(timezone.utc).date())
        start_day = end_day - timedelta(days=14)
        url = f"{FINNHUB_COMPANY_NEWS}?" + urlencode({"symbol": symbol, "from": start_day.isoformat(), "to": end_day.isoformat()})
        try:
            raw = _call_fetcher(fetcher, url, headers={"X-Finnhub-Token": finnhub_key})
            parsed = _parse_finnhub_items(raw, limit=limit, source_url=url)
            if parsed:
                collected.extend(parsed)
                providers_used.append("finnhub")
        except RateLimitError as exc:
            rate_limited_providers["finnhub"] = sanitize_error(exc)
        except Exception:
            pass

    fmp_key = _fmp_key()
    if fmp_key and "fmp" not in skip_providers:
        url = f"{FMP_STOCK_NEWS}?" + urlencode({"symbols": symbol, "limit": str(limit)})
        try:
            raw = _call_fetcher(fetcher, url, headers={"apikey": fmp_key})
            parsed = _parse_fmp_news_items(raw, limit=limit)
            if parsed:
                collected.extend(parsed)
                providers_used.append("fmp")
        except RateLimitError as exc:
            rate_limited_providers["fmp"] = sanitize_error(exc)
            meta_notes["fmp_rate_limited"] = "HTTP 429"
        except Exception:
            pass

    if include_google_rss and "google_rss" not in skip_providers:
        try:
            g_items = fetch_google_ticker_news(symbol, company_name=company_name, limit=min(25, limit), fetcher=fetcher)
            if g_items:
                collected.extend(g_items)
                providers_used.append("google_rss")
        except RateLimitError as exc:
            rate_limited_providers["google_rss"] = sanitize_error(exc)
            meta_notes["google_rss_rate_limited"] = "HTTP 429"
        except Exception:
            pass

    if rate_limited_providers:
        meta_notes["rate_limited_providers"] = rate_limited_providers

    if collected:
        return _interleave_sources(collected, limit=limit), "+".join(providers_used), meta_notes

    if "rss" not in skip_providers:
        url = YAHOO_RSS.format(ticker=quote(symbol, safe=""))
        try:
            raw = _call_fetcher(fetcher, url)
            return parse_rss(raw, limit=limit, source="Yahoo Finance RSS", source_url=url), "rss", meta_notes
        except RateLimitError as exc:
            rate_limited_providers["rss"] = sanitize_error(exc)
            meta_notes["rate_limited_providers"] = rate_limited_providers

    if rate_limited_providers:
        msg = next(iter(rate_limited_providers.values()))
        err = RateLimitError(msg)
        err.rate_limited_providers = dict(rate_limited_providers)
        raise err

    err = RateLimitError("All configured news providers are temporarily deferred")
    err.rate_limited_providers = {}
    raise err


def fetch_ticker_news(ticker, *, limit=DEFAULT_FETCH_LIMIT, fetcher=None, today=None, include_google_rss=False):
    items, _provider, _notes = _fetch_ticker_news_with_meta(
        ticker,
        limit=limit,
        fetcher=fetcher,
        today=today,
        include_google_rss=include_google_rss,
    )
    return items


def _readable_items(rows):
    """Saved items minus quote pages, with summaries that add something beyond the headline."""
    items = []
    for row in rows:
        if not isinstance(row, dict) or is_quote_page(row.get("title")):
            continue
        row = _ensure_item_identity(row)
        if row.get("summary"):
            summary = useful_summary(row["summary"], row.get("title"), row.get("source"))
            row = {**row, "summary": summary} if summary else {k: v for k, v in row.items() if k != "summary"}
        items.append(row)
    return items


def load_news_record(store, key):
    """Load news envelope for a ticker or MACRO, supporting legacy list-only files."""
    symbol = str(key or "").strip().upper()
    empty = {"fetched_at": "", "provider": "", "error": None, "attempted_at": "", "stale": True, "items": []}
    if not symbol or not _TICKER_STEM_RE.fullmatch(symbol) or symbol in _RESERVED_NEWS_FILES:
        return empty
    path = store.path(f"research/news/{symbol}.json")
    if not path.is_file():
        return empty
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if isinstance(raw, list):
        items = _readable_items(raw)
        return {**empty, "provider": items[0].get("provider", "") if items else "", "stale": False if items else True, "items": items}
    if isinstance(raw, dict):
        raw_items = raw.get("items")
        items = _readable_items(raw_items) if isinstance(raw_items, list) else []
        fetched_at = str(raw.get("fetched_at") or "")
        return {
            "fetched_at": fetched_at,
            "provider": str(raw.get("provider") or ""),
            "error": raw.get("error"),
            "attempted_at": str(raw.get("attempted_at") or ""),
            "stale": is_news_stale(fetched_at),
            "items": items,
        }
    return empty


def select_for_context(items, n, *, ticker=None):
    """Select up to n high-signal items (direct first, deduplicated, newest first) for bounded AI prompts."""
    if not items or n <= 0:
        return []
    ordered = sorted(
        [_ensure_item_identity(row) for row in items if isinstance(row, dict) and row.get("title")],
        key=lambda r: (
            1 if r.get("relevance") == "direct" else 0,
            1 if int(r.get("cluster_size") or 1) > 1 else 0,
            str(r.get("published_at") or r.get("published") or ""),
        ),
        reverse=True,
    )
    selected = []
    seen_ids = set()
    seen_titles = set()
    seen_clusters = set()
    for row in ordered:
        aid = row.get("article_id") or ""
        cid = str(row.get("cluster_id") or "")
        tkey = _clean_text(row.get("title"), 220).lower()
        if (aid and aid in seen_ids) or (cid and cid in seen_clusters) or tkey in seen_titles:
            continue
        if aid:
            seen_ids.add(aid)
        if cid:
            seen_clusters.add(cid)
        for alias in row.get("aliases") or []:
            seen_ids.add(str(alias))
        for sib in row.get("cluster_others") or []:
            if isinstance(sib, dict) and sib.get("article_id"):
                seen_ids.add(str(sib["article_id"]))
        seen_titles.add(tkey)
        selected.append(row)
        if len(selected) >= n:
            break
    return selected


def load_news(store, ticker, *, limit=5):
    return select_for_context(load_news_record(store, ticker)["items"], limit, ticker=ticker)


def load_macro_news(store, *, limit=8):
    return select_for_context(load_news_record(store, "MACRO")["items"], limit, ticker="MACRO")


def _alias_lookup_map(items_list: list[dict]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for row in items_list:
        aid = str(row.get("article_id") or "")
        if not aid:
            continue
        lookup[aid] = aid
        for alias in row.get("aliases") or []:
            if alias:
                lookup[str(alias)] = aid
    return lookup


def _attach_ticker(card: dict, entry: dict) -> None:
    """Add a ticker to a News card, keeping the primary ticker on the highest-priority holding."""
    if not any(t["ticker"] == entry["ticker"] for t in card["tickers"]):
        card["tickers"].append(entry)
    # Direct holding > macro/roundup, then higher weight.
    card["tickers"].sort(
        key=lambda t: (
            1 if t["ticker"] != "MACRO" else 0,
            1 if t.get("relevance") == "direct" else 0,
            float(t.get("weight_total") or 0),
        ),
        reverse=True,
    )
    primary = card["tickers"][0]
    card["ticker"] = primary["ticker"]
    card["scope"] = primary["scope"]
    card["weight_total"] = primary["weight_total"]
    if primary.get("relevance"):
        card["relevance"] = primary["relevance"]
    elif card.get("relevance") is not None and primary["ticker"] == "MACRO":
        card.pop("relevance", None)


def all_news_view(store, position_state=None):
    """Aggregate cached macro and holding headlines with exact cross-ticker dedupe for the News page."""
    p = position_state if position_state is not None else portfolio(store, raw=True)
    weights: dict[str, float] = {}
    for h in p.get("holdings") or []:
        sym = str(h.get("ticker") or "").upper()
        if sym and h.get("asset_type") not in {"cash", "money_market"}:
            weights[sym] = round(float(h.get("weight_total") or 0), 2)

    meta, known_tickers = _portfolio_company_meta(store, p)
    aliases_map = load_news_aliases(store)

    cards: list[dict] = []
    index_by_key: dict[str, int] = {}
    macro_rec = load_news_record(store, "MACRO")

    def _named_holdings(title: str, summary: str) -> list[str]:
        return [
            h_sym
            for h_sym in weights
            if classify_ticker_relevance(
                h_sym,
                title,
                summary,
                asset_type=meta.get(h_sym, {}).get("asset_type", "stock"),
                company_name=meta.get(h_sym, {}).get("name", ""),
                aliases=aliases_map.get(h_sym, ()),
                known_tickers=known_tickers,
            ) == "direct"
        ]

    for path in iter_ticker_news_paths(store):
        sym = path.stem.upper()
        rec = macro_rec if sym == "MACRO" else load_news_record(store, sym)
        is_macro = sym == "MACRO"
        weight = 0.0 if is_macro else weights.get(sym, 0.0)
        scope = "macro" if is_macro else ("holding" if sym in weights else "other")
        sym_meta = meta.get(sym, {})
        sym_asset_type = sym_meta.get("asset_type", "stock")
        sym_company = sym_meta.get("name", "")
        sym_aliases = aliases_map.get(sym, ())

        for raw_row in rec.get("items") or []:
            if not isinstance(raw_row, dict) or not raw_row.get("title"):
                continue
            row = _ensure_item_identity(raw_row)
            title = _clean_text(row.get("title"), 220)
            url = sanitize_url(row.get("final_url") or row.get("url"))
            summary = _clean_text(row.get("summary") or "", SUMMARY_MAX_CHARS)
            relevance = row.get("relevance")
            if not is_macro and relevance is None:
                relevance = classify_ticker_relevance(
                    sym,
                    title,
                    summary,
                    asset_type=sym_asset_type,
                    company_name=sym_company,
                    aliases=sym_aliases,
                    known_tickers=known_tickers,
                )

            topic = str(row.get("topic") or ("company" if not is_macro else _classify_topic(title, summary)))
            image = sanitize_image_url(row.get("image"))
            aid = row["article_id"]
            row_aliases = [str(a) for a in (row.get("aliases") or []) if str(a)]

            ticker_entry = {
                "ticker": sym,
                "scope": scope,
                "weight_total": weight,
                **({"relevance": relevance} if relevance else {}),
            }

            dedupe_keys = [aid, *row_aliases]
            if url:
                dedupe_keys.append(f"url:{url.lower()}")
            if is_macro:
                dedupe_keys.append(f"macro:{title.lower()}")

            match_idx = next((index_by_key[k] for k in dedupe_keys if k in index_by_key), None)
            if match_idx is None:
                card = {
                    "article_id": aid,
                    **({"aliases": row_aliases} if row_aliases else {}),
                    "ticker": sym,
                    "scope": scope,
                    "weight_total": weight,
                    **({"relevance": relevance} if relevance else {}),
                    "tickers": [ticker_entry],
                    "title": title,
                    "summary": summary,
                    "published": str(row.get("published") or "")[:10],
                    "published_at": str(row.get("published_at") or row.get("published") or ""),
                    "fetched_at": str(row.get("fetched_at") or rec.get("fetched_at") or ""),
                    **({"first_seen_at": str(row.get("first_seen_at"))} if row.get("first_seen_at") else {}),
                    "source": _clean_text(row.get("source") or "", 60),
                    "provider": str(row.get("provider") or rec.get("provider") or ""),
                    "topic": topic,
                    "url": url,
                    **({"final_url": sanitize_url(row.get("final_url"))} if row.get("final_url") else {}),
                    **({"domain": str(row.get("domain"))} if row.get("domain") else {}),
                    **({"image": image} if image else {}),
                }
                idx = len(cards)
                cards.append(card)
                for k in dedupe_keys:
                    index_by_key[k] = idx
            else:
                card = cards[match_idx]
                _attach_ticker(card, ticker_entry)
                if len(summary) > len(card.get("summary") or ""):
                    card["summary"] = summary
                if image and not card.get("image"):
                    card["image"] = image
                merged_aliases = sorted({*(card.get("aliases") or []), aid, *row_aliases} - {card["article_id"]})
                if merged_aliases:
                    card["aliases"] = merged_aliases
                for k in dedupe_keys:
                    index_by_key[k] = match_idx

            if is_macro:
                # A market-wide headline (Bloomberg, WSJ, CNBC…) that names a holding also belongs to that holding.
                for h_sym in _named_holdings(title, summary):
                    _attach_ticker(card, {"ticker": h_sym, "scope": "holding", "weight_total": weights[h_sym], "relevance": "direct"})

    cards.sort(key=lambda r: (r["published_at"] or r["published"], r["weight_total"]), reverse=True)
    counts: dict[str, int] = {}
    for item in cards:
        seen_t = set()
        for t in item.get("tickers") or [{"ticker": item["ticker"]}]:
            sym = t["ticker"]
            if sym not in seen_t:
                seen_t.add(sym)
                counts[sym] = counts.get(sym, 0) + 1
    ticker_options = [
        {"ticker": sym, "count": counts[sym], "weight_total": weights.get(sym, 0.0)}
        for sym in sorted(counts.keys(), key=lambda s: (0 if s == "MACRO" else 1, -weights.get(s, 0.0), s))
    ]
    return {
        "items": cards,
        "total": len(cards),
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
                entry.pop("summary", None)
                if len(json.dumps([entry], ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= max_bytes:
                    selected.append(entry)
            break
        selected = candidate
    return selected


def default_tickers(store, max_count=None, *, stocks_only=False):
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
    tickers = [h["ticker"] for h in holdings]
    return tickers[:max_count] if max_count is not None else tickers


def _write_news_record(store, key, record):
    clean = {k: v for k, v in record.items() if k != "stale"}
    store.write(f"research/news/{key}.json", json.dumps(clean, indent=2, ensure_ascii=False))


def _configured_provider_order() -> list[str]:
    order: list[str] = []
    if _finnhub_key():
        order.append("finnhub")
    if _fmp_key():
        order.append("fmp")
    order.append("rss")
    return order


def _ticker_provider_due(state: dict, ticker: str, provider: str, *, min_interval: int, current_dt: datetime) -> bool:
    t_map = state.get("tickers", {}).get(ticker)
    if not isinstance(t_map, dict):
        return True
    entry = t_map.get(provider)
    if not isinstance(entry, dict) or not entry.get("last_success_at"):
        return True
    return is_news_stale(entry["last_success_at"], max_age_seconds=min_interval, now_dt=current_dt)


def refresh_news(
    store,
    tickers=None,
    *,
    limit=DEFAULT_FETCH_LIMIT,
    fetcher=None,
    progress=None,
    max_age_seconds=0,
    prioritize_overdue=None,
    include_google_rss=None,
    google_max_per_run=20,
    now_dt=None,
):
    """Fetch, merge, and cache dated news headlines scheduled overdue-first with per-provider backoff."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {
            "as_of": now(),
            "updated": 0,
            "items": 0,
            "tickers": [],
            "errors": [],
            "skipped": "demo_or_e2e",
            "coverage": {"total": 0, "succeeded": 0, "failed": 0, "deferred": 0, "deferred_tickers": []},
        }

    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    attempt_iso = cur_dt.isoformat() if now_dt is not None else now()
    p_state = portfolio(store, raw=True)
    weights = {
        str(h.get("ticker") or "").upper(): float(h.get("weight_total") or 0)
        for h in p_state.get("holdings") or []
        if h.get("ticker")
    }
    use_default = not tickers
    raw_list = tickers if tickers else default_tickers(store, max_count=None)
    chosen = []
    seen = set()
    for t in raw_list:
        sym = str(t or "").strip().upper()
        if sym and sym != "MACRO" and sym not in seen:
            seen.add(sym)
            chosen.append(sym)

    with _news_write_lock(store):
        prov_state = _load_provider_state_unlocked(store)
        saved_ids = _saved_article_ids(store)

    should_sort_overdue = use_default if prioritize_overdue is None else bool(prioritize_overdue)
    if should_sort_overdue and chosen:
        chosen.sort(
            key=lambda sym: (
                0 if not _ticker_last_success(store, sym, prov_state) else 1,
                _ticker_last_success(store, sym, prov_state),
                -weights.get(sym, 0.0),
                sym,
            )
        )

    meta, known_tickers = _portfolio_company_meta(store, p_state)
    aliases_map = load_news_aliases(store)
    provider_order = _configured_provider_order()
    backed_off_providers = {
        prov
        for prov in (*provider_order, "google_rss")
        if _provider_in_backoff(prov_state.get("providers", {}).get(prov), current_dt=cur_dt)
    }
    google_enabled = (fetcher is None) if include_google_rss is None else bool(include_google_rss)
    google_attempts = 0
    google_stopped = "google_rss" in backed_off_providers

    updated, cached_ok, failed_count, deferred_count, total_items = 0, 0, 0, 0, 0
    errors = []
    deferred_tickers: list[str] = []
    rate_limited_reason = ""
    rate_limited_provider = ""
    total = len(chosen)
    ref_dt = datetime.combine(store.today(), datetime.max.time(), tzinfo=timezone.utc) if now_dt is None else cur_dt

    for idx, sym in enumerate(chosen, 1):
        prior = load_news_record(store, sym)
        if progress is not None:
            progress(idx, total, sym)
        if (
            max_age_seconds > 0
            and prior.get("fetched_at")
            and not prior.get("error")
            and not is_news_stale(prior["fetched_at"], max_age_seconds=max_age_seconds, now_dt=cur_dt)
        ):
            total_items += len(prior.get("items") or [])
            cached_ok += 1
            continue

        run_google_for_sym = (
            google_enabled
            and not google_stopped
            and google_attempts < google_max_per_run
            and _ticker_provider_due(prov_state, sym, "google_rss", min_interval=GOOGLE_RSS_CADENCE_SECONDS, current_dt=cur_dt)
        )
        has_available_provider = any(p not in backed_off_providers for p in provider_order) or run_google_for_sym
        if rate_limited_reason and not has_available_provider:
            with _news_write_lock(store):
                latest_prior = load_news_record(store, sym)
                state_now = _load_provider_state_unlocked(store)
                _record_provider_outcome_unlocked(
                    state_now,
                    ticker=sym,
                    provider=rate_limited_provider or "finnhub",
                    ok=False,
                    attempt_iso=attempt_iso,
                    error=rate_limited_reason,
                    retry_at_iso=(cur_dt + timedelta(seconds=PROVIDER_BACKOFF_SECONDS)).isoformat(),
                )
                _save_provider_state_unlocked(store, state_now)
                _write_news_record(store, sym, {**latest_prior, "error": rate_limited_reason, "attempted_at": attempt_iso})
            errors.append({"ticker": sym, "error": rate_limited_reason, "deferred": True})
            deferred_count += 1
            deferred_tickers.append(sym)
            continue

        sym_meta = meta.get(sym, {})
        if run_google_for_sym:
            google_attempts += 1

        # Network fetch runs strictly OUTSIDE _news_write_lock.
        try:
            incoming, used_provider, fetch_notes = _fetch_ticker_news_with_meta(
                sym,
                limit=limit,
                fetcher=fetcher,
                today=store.today() if now_dt is None else cur_dt.date(),
                skip_providers=backed_off_providers,
                include_google_rss=run_google_for_sym,
                company_name=sym_meta.get("name", ""),
                now_dt=cur_dt,
            )
            rl_providers = dict(fetch_notes.get("rate_limited_providers") or {})
            if fetch_notes.get("google_rss_rate_limited"):
                rl_providers.setdefault("google_rss", "Google News RSS HTTP 429")
            if rl_providers:
                with _news_write_lock(store):
                    state_now = _load_provider_state_unlocked(store)
                    for rl_prov, rl_err in rl_providers.items():
                        backed_off_providers.add(rl_prov)
                        if rl_prov == "google_rss":
                            google_stopped = True
                        backoff_secs = GOOGLE_RSS_BACKOFF_SECONDS if rl_prov == "google_rss" else PROVIDER_BACKOFF_SECONDS
                        _record_provider_outcome_unlocked(
                            state_now,
                            ticker=sym,
                            provider=rl_prov,
                            ok=False,
                            attempt_iso=attempt_iso,
                            error=rl_err,
                            retry_at_iso=(cur_dt + timedelta(seconds=backoff_secs)).isoformat(),
                        )
                    _save_provider_state_unlocked(store, state_now)

            for item in incoming:
                rel = classify_ticker_relevance(
                    sym,
                    item.get("title") or "",
                    item.get("summary") or "",
                    asset_type=sym_meta.get("asset_type", "stock"),
                    company_name=sym_meta.get("name", ""),
                    aliases=aliases_map.get(sym, ()),
                    known_tickers=known_tickers,
                )
                if rel is not None:
                    item["relevance"] = rel

            # Reload + merge + write atomically INSIDE _news_write_lock.
            with _news_write_lock(store):
                latest_prior = load_news_record(store, sym)
                merged_items = _merge_news_items(
                    latest_prior.get("items") or [],
                    incoming,
                    now_iso=attempt_iso,
                    reference_dt=ref_dt,
                    saved_ids=saved_ids,
                )
                provider_label = used_provider or (merged_items[0]["provider"] if merged_items else ("finnhub" if _finnhub_key() else "rss"))
                _write_news_record(
                    store,
                    sym,
                    {
                        "fetched_at": attempt_iso,
                        "provider": provider_label,
                        "error": None,
                        "attempted_at": attempt_iso,
                        "items": merged_items,
                    },
                )
                state_now = _load_provider_state_unlocked(store)
                for prov_part in [p for p in provider_label.split("+") if p]:
                    _record_provider_outcome_unlocked(state_now, ticker=sym, provider=prov_part, ok=True, attempt_iso=attempt_iso)
                _save_provider_state_unlocked(store, state_now)

            updated += 1
            total_items += len(merged_items)
        except Exception as exc:
            clean_err = sanitize_error(exc)
            rl_providers = dict(getattr(exc, "rate_limited_providers", None) or {})
            if isinstance(exc, RateLimitError) and not rl_providers:
                active_prov = next((cand for cand in provider_order if cand not in backed_off_providers), provider_order[0] if provider_order else "rss")
                rl_providers = {active_prov: clean_err}
            with _news_write_lock(store):
                latest_prior = load_news_record(store, sym)
                _write_news_record(store, sym, {**latest_prior, "error": clean_err, "attempted_at": attempt_iso})
                state_now = _load_provider_state_unlocked(store)
                if rl_providers:
                    for rl_prov, rl_err in rl_providers.items():
                        backed_off_providers.add(rl_prov)
                        if rl_prov == "google_rss":
                            google_stopped = True
                        rate_limited_reason = rl_err or clean_err
                        rate_limited_provider = rl_prov
                        backoff_secs = GOOGLE_RSS_BACKOFF_SECONDS if rl_prov == "google_rss" else PROVIDER_BACKOFF_SECONDS
                        _record_provider_outcome_unlocked(
                            state_now,
                            ticker=sym,
                            provider=rl_prov,
                            ok=False,
                            attempt_iso=attempt_iso,
                            error=rl_err or clean_err,
                            retry_at_iso=(cur_dt + timedelta(seconds=backoff_secs)).isoformat(),
                        )
                else:
                    active_prov = next((cand for cand in provider_order if cand not in backed_off_providers), provider_order[0] if provider_order else "rss")
                    _record_provider_outcome_unlocked(
                        state_now,
                        ticker=sym,
                        provider=active_prov,
                        ok=False,
                        attempt_iso=attempt_iso,
                        error=clean_err,
                        retry_at_iso=None,
                    )
                _save_provider_state_unlocked(store, state_now)
            errors.append({"ticker": sym, "error": clean_err})
            failed_count += 1

    if updated > 0:
        from .news_feed import bump_news_generation, prune_seen_ids
        prune_seen_ids(store)
        bump_news_generation(store)

    return {
        "as_of": attempt_iso,
        "updated": updated,
        "items": total_items,
        "tickers": chosen,
        "errors": errors,
        "coverage": {
            "total": len(chosen),
            "succeeded": updated + cached_ok,
            "failed": failed_count,
            "deferred": deferred_count,
            "deferred_tickers": deferred_tickers,
        },
    }


def _drop_query_param(url: str, name: str) -> str:
    parts = urlsplit(url)
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != name]
    return urlunsplit(parts._replace(query=urlencode(kept)))


def refresh_macro_news(store, *, limit=DEFAULT_MACRO_LIMIT, fetcher=None, max_age_seconds=0, now_dt=None):
    """Fetch, merge, and cache macro, rate, policy, and geopolitical headlines in research/news/MACRO.json."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "status": "skipped", "items": len(load_macro_news(store, limit=limit)), "errors": []}
    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    prior = load_news_record(store, "MACRO")
    if max_age_seconds > 0 and prior.get("fetched_at") and not prior.get("error") and not is_news_stale(prior["fetched_at"], max_age_seconds=max_age_seconds, now_dt=cur_dt):
        return {"as_of": prior["fetched_at"], "status": "cached", "items": len(prior["items"]), "errors": []}
    attempt = cur_dt.isoformat() if now_dt is not None else now()
    collected = []
    providers = []
    errors = []

    with _news_write_lock(store):
        prov_state = _load_provider_state_unlocked(store)
        saved_ids = _saved_article_ids(store)

    finnhub_key = _finnhub_key()
    if finnhub_key and not _provider_in_backoff(prov_state.get("providers", {}).get("finnhub"), current_dt=cur_dt):
        url = f"{FINNHUB_GENERAL_NEWS}?category=general"
        try:
            raw = _call_fetcher(fetcher, url, headers={"X-Finnhub-Token": finnhub_key})
            collected.extend(_parse_finnhub_items(raw, limit=limit, source_url=url, topic="auto", fetched_at=attempt))
            providers.append("finnhub")
        except RateLimitError as exc:
            clean_err = sanitize_error(exc)
            errors.append(f"finnhub: {clean_err}")
            with _news_write_lock(store):
                state_now = _load_provider_state_unlocked(store)
                _record_provider_outcome_unlocked(
                    state_now,
                    ticker="MACRO",
                    provider="finnhub",
                    ok=False,
                    attempt_iso=attempt,
                    error=clean_err,
                    retry_at_iso=(cur_dt + timedelta(seconds=PROVIDER_BACKOFF_SECONDS)).isoformat(),
                )
                _save_provider_state_unlocked(store, state_now)
        except Exception as exc:
            errors.append(f"finnhub: {sanitize_error(exc)}")

    rss_sources = [
        ("Federal Reserve RSS", FED_PRESS_RSS, "rates"),
        ("CNBC World RSS", CNBC_MACRO_RSS, "auto"),
        *((name, url, "auto") for name, url in PUBLISHER_MACRO_RSS),
    ]
    for source_name, rss_url, topic_mode in rss_sources:
        try:
            raw = _call_fetcher(fetcher, rss_url)
            parsed = parse_rss(raw, limit=limit, source=source_name, source_url=rss_url, topic=topic_mode, fetched_at=attempt)
            for item in parsed:
                # WSJ tags each feed's links with ?mod=…; drop it so one story from two feeds keeps one URL.
                if item.get("url") and "wsj.com/" in item["url"]:
                    item["url"] = _drop_query_param(item["url"], "mod")
            collected.extend(parsed)
            if "rss" not in providers:
                providers.append("rss")
        except Exception as exc:
            errors.append(f"{source_name}: {sanitize_error(exc)}")

    ref_dt = datetime.combine(store.today(), datetime.max.time(), tzinfo=timezone.utc) if now_dt is None else cur_dt
    if collected:
        err_note = "; ".join(errors) if errors else None
        with _news_write_lock(store):
            latest_prior = load_news_record(store, "MACRO")
            merged = _merge_news_items(
                latest_prior.get("items") or [],
                collected,
                now_iso=attempt,
                reference_dt=ref_dt,
                max_items=MACRO_RETENTION_MAX_ITEMS,
                saved_ids=saved_ids,
            )
            _write_news_record(
                store,
                "MACRO",
                {"fetched_at": attempt, "provider": "+".join(providers) or "rss", "error": err_note, "attempted_at": attempt, "items": merged},
            )
            state_now = _load_provider_state_unlocked(store)
            for prov in providers:
                _record_provider_outcome_unlocked(state_now, ticker="MACRO", provider=prov, ok=True, attempt_iso=attempt)
            _save_provider_state_unlocked(store, state_now)
        from .news_feed import bump_news_generation
        bump_news_generation(store)
        return {"as_of": attempt, "status": "partial" if errors else "updated", "items": len(merged), "errors": errors}

    clean_err = "; ".join(errors) or "Macro news unavailable"
    with _news_write_lock(store):
        latest_prior = load_news_record(store, "MACRO")
        _write_news_record(store, "MACRO", {**latest_prior, "error": clean_err, "attempted_at": attempt})
    return {"as_of": attempt, "status": "error", "items": len(prior["items"]), "errors": errors, "error": clean_err}
