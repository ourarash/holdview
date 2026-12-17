"""Preview images for news cards whose feed sent none, read from the article page's og:image / twitter:image.

Feeds such as Finnhub's Yahoo stories, CNBC, and Google News carry no picture, but the publisher page
names one in its <head>. Cards get one only when someone is looking at them: the feed marks cards that
still need an image, the browser asks for those, and results are cached so each story is read once.
"""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import html
import json
import os
import re
import threading
from urllib.parse import urljoin, urlsplit

from .news import _news_write_lock, sanitize_image_url, sanitize_url

IMAGE_CACHE_PATH = "research/news/_image_cache.json"
POSITIVE_TTL = timedelta(days=30)
NEGATIVE_TTL = timedelta(hours=24)
MAX_PER_REQUEST = 40
FETCH_WORKERS = 8
FETCH_TIMEOUT = 8
HEAD_BYTES = 600_000
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# Sites that refuse automated page reads outright; asking would only add a failed request per story.
_NO_PREVIEW_DOMAINS = ("bloomberg.com",)

_META_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR_RE = re.compile(r"""([\w:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_IMAGE_KEYS = ("og:image:secure_url", "og:image", "twitter:image", "twitter:image:src")

# Only URLs this server put on a card it served may be fetched: article_id -> url, per workspace.
_pending_lock = threading.Lock()
_PENDING: OrderedDict[tuple[str, str], str] = OrderedDict()
_PENDING_MAX = 5000


def _offline(store) -> bool:
    return store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"


def _parse_iso(stamp) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(stamp or ""))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _load_cache(store) -> dict:
    path = store.path(IMAGE_CACHE_PATH)
    try:
        raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        raw = {}
    return raw if isinstance(raw, dict) else {}


def _entry_state(entry, now_dt: datetime) -> str:
    """'hit' (has an image), 'miss' (recently found none), or 'stale' (never checked or due a retry)."""
    if not isinstance(entry, dict):
        return "stale"
    checked = _parse_iso(entry.get("checked_at"))
    if checked is None:
        return "stale"
    if entry.get("image"):
        return "hit" if now_dt - checked < POSITIVE_TTL else "stale"
    return "miss" if now_dt - checked < NEGATIVE_TTL else "stale"


def _previewable(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme not in {"http", "https"} or not host:
        return False
    return not any(host == d or host.endswith("." + d) for d in _NO_PREVIEW_DOMAINS)


def attach_preview_images(store, items: list[dict], *, now_dt: datetime | None = None) -> list[dict]:
    """Fill cards from the image cache; mark the rest `image_pending` so the page can ask for them."""
    cur = now_dt or datetime.now(timezone.utc)
    cache = None
    offline = _offline(store)
    ws = str(store.root)
    for card in items or []:
        if card.get("image"):
            continue
        url = sanitize_url(card.get("url") or "")
        aid = str(card.get("article_id") or "")
        if not url or not aid or card.get("is_sec") or card.get("topic") == "filing":
            continue
        if cache is None:
            cache = _load_cache(store)
        entry = cache.get(url)
        state = _entry_state(entry, cur)
        if state == "hit":
            card["image"] = entry["image"]
        elif state == "stale" and not offline and _previewable(url):
            card["image_pending"] = True
            with _pending_lock:
                _PENDING[(ws, aid)] = url
                _PENDING.move_to_end((ws, aid))
                while len(_PENDING) > _PENDING_MAX:
                    _PENDING.popitem(last=False)
    return items


def extract_preview_image(page_html: str, page_url: str) -> str:
    """Return the page's declared share image (og:image, then twitter:image), or ""."""
    found: dict[str, str] = {}
    for tag in _META_RE.findall(page_html):
        attrs = {m.group(1).lower(): (m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR_RE.finditer(tag)}
        key = (attrs.get("property") or attrs.get("name") or "").strip().lower()
        if key in _IMAGE_KEYS and attrs.get("content") and key not in found:
            found[key] = attrs["content"]
    for key in _IMAGE_KEYS:
        if key in found:
            image = sanitize_image_url(urljoin(page_url, html.unescape(found[key]).strip()))
            if image:
                return image
    return ""


def _fetch_one(store, url: str, *, fetch_page=None) -> str:
    from .news_net import needs_url_resolution, resolve_url, safe_fetch

    target = url
    if "news.google.com" in (urlsplit(url).hostname or "") and needs_url_resolution(url):
        # Google's wrapper page shows Google's own logo; read the publisher's page instead.
        target = resolve_url(store, url).get("final_url") or ""
        if not target or not _previewable(target):
            return ""
    if fetch_page is not None:
        res = fetch_page(target)
    else:
        res = safe_fetch(
            target,
            headers={"User-Agent": BROWSER_UA, "Accept": "text/html,application/xhtml+xml"},
            timeout=FETCH_TIMEOUT,
            max_bytes=HEAD_BYTES,
            truncate=True,
        )
    if int(res.get("status") or 0) >= 400:
        return ""
    body = res.get("body") or b""
    text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
    head_end = text.lower().find("</head>")
    return extract_preview_image(text[: head_end if head_end > 0 else len(text)], res.get("final_url") or target)


def fetch_preview_images(store, article_ids, *, fetch_page=None, now_dt: datetime | None = None) -> dict:
    """Read preview images for cards this server marked pending; returns {article_id: image_url}."""
    ws = str(store.root)
    with _pending_lock:
        todo = {}
        for aid in list(article_ids or [])[:MAX_PER_REQUEST]:
            url = _PENDING.get((ws, str(aid)))
            if url:
                todo[str(aid)] = url
    if not todo:
        return {"images": {}}

    def work(url):
        try:
            return _fetch_one(store, url, fetch_page=fetch_page)
        except Exception:
            return ""

    urls = sorted(set(todo.values()))
    with ThreadPoolExecutor(max_workers=min(FETCH_WORKERS, len(urls))) as pool:
        found = dict(zip(urls, pool.map(work, urls)))

    stamp = (now_dt or datetime.now(timezone.utc)).isoformat()
    with _news_write_lock(store):
        cache = _load_cache(store)
        for url, image in found.items():
            cache[url] = {"image": image, "checked_at": stamp}
        cutoff = (now_dt or datetime.now(timezone.utc)) - POSITIVE_TTL
        cache = {u: e for u, e in cache.items() if (_parse_iso(e.get("checked_at")) or cutoff) > cutoff}
        store.write(IMAGE_CACHE_PATH, json.dumps(cache, indent=1, ensure_ascii=False))
    with _pending_lock:
        for aid in todo:
            _PENDING.pop((ws, aid), None)
    return {"images": {aid: found[url] for aid, url in todo.items() if found.get(url)}}
