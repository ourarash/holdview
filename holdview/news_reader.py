"""On-demand sanitized HTML Reader extraction (Release 4) reusing SSRF-safe safe_fetch."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from html.parser import HTMLParser
import json
import os
import re

from .news import _clean_text, _news_write_lock, _parse_iso_dt, iter_ticker_news_paths, load_news_record, sanitize_url
from .news_net import DEFAULT_USER_AGENT, MAX_READER_BYTES, PayloadTooLargeError, SSRFBlockedError, SafeFetchError, extract_domain, safe_fetch
from .store import digest, markdown_record
from .web_capture import _decode_bytes

READER_POSITIVE_TTL_SECONDS = 7 * 86400
READER_NEGATIVE_TTL_SECONDS = 20 * 60
MIN_READABLE_PROSE_CHARS = 250
PAYWALL_PROSE_THRESHOLD = 600
MAX_READER_TEXT_CHARS = 20_000

GATED_NOTICE = "Subscriber-only or protected article — open in your browser ↗"

_ANTIBOT_RE = re.compile(
    r"(?:cf-turnstile|cf-chl-|g-recaptcha|h-captcha|hcaptcha|px-captcha|datadome|verify you are human|checking your browser)",
    re.IGNORECASE,
)
_PAYWALL_TEXT_RE = re.compile(
    r"(?:subscribe to continue reading|subscribe to read the full|already a subscriber\??\s*sign in|"
    r"create a free account to continue|unlock this article|for full access,?\s*subscribe|"
    r"this article is exclusive to subscribers|sign in to read the full article|members[- ]only story)",
    re.IGNORECASE,
)
_NOISE_ATTR_RE = re.compile(
    r"(?:^|[\s_-])(?:cookie|consent|gdpr|promo|newsletter|ad[-_ ]?slot|advertisement|sidebar|related[-_ ]?(?:links|stories)|paywall|subscribe[-_ ]?wall|modal|popup)(?:$|[\s_-])",
    re.IGNORECASE,
)
_PAYWALL_ATTR_RE = re.compile(
    r"(?:^|[\s_-])(?:paywall|subscribe[-_ ]?wall|reg[-_ ]?wall|metered[-_ ]?wall)(?:$|[\s_-])",
    re.IGNORECASE,
)


# Paragraphs that are ads, sponsor notices, share widgets, bylines or credits rather than reporting.
_BOILERPLATE_RE = re.compile(
    r"(?:subscribe|sign up|newsletter|\d+% off|cyber monday|black friday|promo code|special offer|"
    r"sponsor|affiliate|may contain links|preferred source|download (?:the|our) app|follow us|"
    r"all rights reserved|click here|advertisement|read more\b|related:|recommended stories|"
    r"discover the stocks|stocks we'?re buying|beating the s&p 500 by|motley fool has positions|"
    r"has no position in any|see the \d+ stocks|our ai stock|exclusive for .* readers|"
    r"image source|getty images|shutterstock|reuters/|photo:|^©|^\(c\) |"
    r"join (?:thousands|millions) of|^disclaimer\b|\b\d+\s?(?:mo|min|h|d|w|y)\s+ago\b|"
    r"start your free trial|try it free|create a free account|log in to|already a subscriber)",
    re.IGNORECASE,
)
_BYLINE_RE = re.compile(
    r"^(?:by\s|published\b|updated\b|\w{3}, \w+ \d{1,2}, \d{4})|\bmin(?:ute)? read\b|reviewed by|last updated|"
    r"fact[- ]checked by|\bvia (?:canva|getty|unsplash|pixabay)\b|\bpixabay\b|\bunsplash\b|©|\bphoto by\b|\bimage by\b",
    re.IGNORECASE,
)
LEAD_MAX_CHARS = 420


def _is_boilerplate(text: str, title: str = "") -> bool:
    t = " ".join(str(text or "").split())
    if not t:
        return True
    if title and t.lower().rstrip(".") == " ".join(str(title).split()).lower().rstrip("."):
        return True
    if _BOILERPLATE_RE.search(t):
        return True
    if len(t) < 200 and _BYLINE_RE.search(t):
        return True
    # A header block that repeats the headline alongside a byline or photo credit.
    head = " ".join(str(title or "").split()).lower()
    if head and head in t.lower() and _BYLINE_RE.search(t) and len(t) < len(head) + 300:
        return True
    # Lone words and icon rows ("Investing", "𝕏 f") are navigation, not prose.
    return len(t) < 25 and not t.endswith((".", "?", "!", ":"))


_BLOCK_RE = re.compile(r"<(p|li|blockquote|h[1-6])\b[^>]*>(.*?)</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")


_STRUCTURE_TAG_RE = re.compile(r"</?(?:ul|ol|div|section|article|figure|table|thead|tbody|tr|td|th)\b[^>]*>", re.IGNORECASE)
_ANCHOR_OPEN_RE = re.compile(r"<a\b", re.IGNORECASE)
_ANCHOR_CLOSE_RE = re.compile(r"</a\s*>", re.IGNORECASE)


def _clean_reader_html(html_in: str, title: str = "") -> str:
    """Keep reporting paragraphs; drop bylines, ads, loose link rows and 'related story' cards."""
    out, pos, open_links = [], 0, 0
    for match in _BLOCK_RE.finditer(html_in):
        gap = html_in[pos:match.start()]
        pos = match.end()
        gap_text = _clean_text(_TAG_RE.sub(" ", gap), 4000)
        if len(gap_text) >= 200 and not _is_boilerplate(gap_text, title):
            out.append(f"<p>{_TAG_RE.sub('', gap).strip()}</p>")  # Real prose that the page forgot to wrap.
        out.extend(_STRUCTURE_TAG_RE.findall(gap))
        open_links += len(_ANCHOR_OPEN_RE.findall(gap)) - len(_ANCHOR_CLOSE_RE.findall(gap))
        open_links = max(open_links, 0)
        if open_links:
            continue  # A paragraph inside a link is a teaser for another story.
        inner = _clean_text(_TAG_RE.sub(" ", match.group(2)), 2000)
        if not _is_boilerplate(inner, title):
            out.append(match.group(0))
    out.extend(_STRUCTURE_TAG_RE.findall(html_in[pos:]))
    # Pages often end with a list of other headlines; trim short lines that aren't sentences off the end.
    end = len(out)
    while end:
        piece = out[end - 1]
        text = _clean_text(_TAG_RE.sub(" ", piece), 400)
        if _STRUCTURE_TAG_RE.fullmatch(piece) or (text and len(text) < 160 and not re.search(r"[.!?:][\"'”’)]?$", text)):
            end -= 1
            continue
        break
    kept = out[:end] + [t for t in out[end:] if _STRUCTURE_TAG_RE.fullmatch(t)]
    return "".join(kept)


def tidy_article(entry: dict) -> dict:
    """Drop ad/sponsor/byline paragraphs from an extracted article and add a short lead."""
    if not entry.get("ok"):
        return entry
    title = entry.get("title") or entry.get("page_title") or ""
    paragraphs = [p for p in str(entry.get("text") or "").split("\n\n") if not _is_boilerplate(p, title)]

    html_out = _clean_reader_html(str(entry.get("html") or ""), title)
    return {**entry, "text": "\n\n".join(paragraphs), "html": html_out, "lead": article_lead(paragraphs)}


def article_lead(paragraphs) -> str:
    """The opening two or three sentences of reporting, for an at-a-glance summary."""
    prose = [" ".join(p.split()) for p in paragraphs if len(p) >= 80 and re.search(r"[.!?][\"')\]]?$", p.strip())]
    out = ""
    for para in prose[:3]:
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", para):
            if out and len(out) + len(sentence) + 1 > LEAD_MAX_CHARS:
                return out
            out = (out + " " + sentence).strip()
            if out.count(". ") >= 2 and len(out) >= 200:
                return out
    return out[:LEAD_MAX_CHARS]


def _article_slug(article_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", str(article_id or "").strip())[:96] or "unknown"


def _article_cache_path(article_id: str) -> str:
    return f"research/news/articles/{_article_slug(article_id)}.json"


def article_markdown_path(article_id: str) -> str:
    """Workspace-relative Markdown path for attaching a cached article to an agent chat."""
    return f"research/news/articles/{_article_slug(article_id)}.md"


def _ensure_article_markdown(store, entry: dict) -> dict:
    """Persist a clean Markdown copy of a readable article and return its path and hash."""
    canon_id = str(entry.get("article_id") or "").strip()
    rel = article_markdown_path(canon_id)
    title = str(entry.get("title") or entry.get("page_title") or "").strip()
    meta = {
        "kind": "news_article",
        "article_id": canon_id,
        "ticker": str(entry.get("ticker") or ""),
        "title": title,
        "source": str(entry.get("source") or ""),
        "published_at": str(entry.get("published_at") or ""),
        "source_url": str(entry.get("final_url") or entry.get("url") or ""),
        "captured": str(entry.get("fetched_at") or ""),
    }
    text_body = str(entry.get("text") or "").strip()
    body = f"# {title}\n\n{text_body}" if title and text_body else (text_body or title)
    rendered = markdown_record(meta, body)
    target = store.path(rel)
    if not target.is_file() or target.read_text(encoding="utf-8") != rendered:
        store.write(rel, rendered)
    return {**entry, "path": rel, "hash": digest(target.read_bytes())}


class _ReaderSectionExtractor(HTMLParser):
    """Extract sanitized HTML and clean plain-text blocks, preferring <article>/<main> if rich."""

    DROP_TAGS = {
        "script", "style", "noscript", "iframe", "object", "embed", "svg",
        "template", "nav", "aside", "form", "button", "footer", "dialog",
    }
    CODE_OR_TEMPLATE_TAGS = {"script", "style", "noscript", "template"}
    VOID_TAGS = {"br", "hr", "wbr"}
    BLOCK_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "blockquote", "pre", "section", "article", "main", "div"}
    ALLOW_TAGS = {
        "h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "blockquote",
        "pre", "code", "strong", "b", "em", "i", "small", "a", "br", "hr",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip_stack: list[tuple[str, bool]] = []
        self.code_depth = 0
        self.in_title = False
        self.title_parts: list[str] = []
        self.main_depth = 0
        self.body_html: list[str] = []
        self.body_lines: list[str] = []
        self.main_html: list[str] = []
        self.main_lines: list[str] = []
        self._buf_body: list[str] = []
        self._buf_main: list[str] = []
        self.overlay_parts: list[str] = []
        self.paywall_container_parts: list[str] = []

    def _flush(self):
        b_txt = " ".join("".join(self._buf_body).split())
        self._buf_body.clear()
        if b_txt:
            self.body_lines.append(b_txt)
        m_txt = " ".join("".join(self._buf_main).split())
        self._buf_main.clear()
        if m_txt:
            self.main_lines.append(m_txt)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr_map = {str(k).lower(): ("" if v is None else str(v)) for k, v in attrs}
        if tag in self.CODE_OR_TEMPLATE_TAGS:
            self.code_depth += 1
        if tag == "title" and not self.skip_stack:
            self.in_title = True
            return

        if self.skip_stack:
            return

        cls_id = f"{attr_map.get('class', '')} {attr_map.get('id', '')}"
        is_paywall_attr = bool(_PAYWALL_ATTR_RE.search(cls_id))
        is_noise_block = tag in {"div", "section", "aside", "header"} and bool(_NOISE_ATTR_RE.search(cls_id))
        if tag in self.DROP_TAGS or is_noise_block or is_paywall_attr:
            self.skip_stack.append((tag, is_paywall_attr))
            return

        if tag in {"article", "main"}:
            self._flush()
            self.main_depth += 1

        if tag in self.BLOCK_TAGS:
            self._flush()

        if tag not in self.ALLOW_TAGS:
            return

        safe_attrs: list[tuple[str, str]] = []
        if tag == "a" and attr_map.get("href"):
            href = sanitize_url(attr_map["href"])
            if href:
                safe_attrs.append(("href", href))
                safe_attrs.append(("target", "_blank"))
                safe_attrs.append(("rel", "noopener noreferrer"))
        attr_str = "".join(f' {k}="{escape(v, quote=True)}"' for k, v in safe_attrs)
        rendered = f"<{tag}{attr_str}>"
        self.body_html.append(rendered)
        if self.main_depth > 0:
            self.main_html.append(rendered)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.CODE_OR_TEMPLATE_TAGS and self.code_depth > 0:
            self.code_depth -= 1
        if tag == "title":
            self.in_title = False
            return
        if self.skip_stack:
            if tag == self.skip_stack[-1][0]:
                self.skip_stack.pop()
            return
        if tag in self.BLOCK_TAGS:
            self._flush()
        if tag in {"article", "main"} and self.main_depth > 0:
            self.main_depth -= 1
        if tag in self.ALLOW_TAGS and tag not in self.VOID_TAGS:
            end_tag = f"</{tag}>"
            self.body_html.append(end_tag)
            if self.main_depth > 0:
                self.main_html.append(end_tag)

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.skip_stack:
            if self.code_depth == 0:
                self.overlay_parts.append(data)
                if any(is_pw for _, is_pw in self.skip_stack):
                    self.paywall_container_parts.append(data)
            return
        self._buf_body.append(data)
        self.body_html.append(escape(data, quote=False))
        if self.main_depth > 0:
            self._buf_main.append(data)
            self.main_html.append(escape(data, quote=False))

    def finish(self) -> tuple[str, list[str], str]:
        self._flush()
        title = " ".join("".join(self.title_parts).split())
        main_text = "\n\n".join(self.main_lines)
        if len(main_text) >= MIN_READABLE_PROSE_CHARS:
            lines = self.main_lines
            raw_html = "".join(self.main_html)
        else:
            lines = self.body_lines
            raw_html = "".join(self.body_html)

        # Deduplicate immediate repeated boilerplate lines and rebuild clean <p> blocks cleanly if tags unbalanced.
        clean_lines: list[str] = []
        for ln in lines:
            if not clean_lines or clean_lines[-1] != ln:
                clean_lines.append(ln)
        if not raw_html.strip():
            raw_html = "".join(f"<p>{escape(ln, quote=False)}</p>" for ln in clean_lines)
        return title, clean_lines, raw_html


def _sanitize_reader_paragraphs(lines: list[str]) -> str:
    return "".join(f"<p>{escape(line, quote=False)}</p>" for line in lines if line.strip())


def extract_readable_article(raw_html_bytes: bytes, *, content_type: str = "") -> dict:
    """Extract sanitized HTML/text from open HTML pages, enforcing strict anti-bot and teaser stop rules."""
    charset = None
    m = re.search(r"charset=([^\s;]+)", str(content_type or ""), re.IGNORECASE)
    if m:
        charset = m.group(1).strip("\"'")
    html_text = _decode_bytes(bytes(raw_html_bytes or b""), charset=charset)

    if _ANTIBOT_RE.search(html_text):
        return {"ok": False, "gated": True, "reason": "antibot", "message": GATED_NOTICE}

    parser = _ReaderSectionExtractor()
    parser.feed(html_text)
    parser.close()
    page_title, lines, raw_html = parser.finish()
    text = "\n\n".join(lines)[:MAX_READER_TEXT_CHARS]
    char_count = len(text.strip())
    overlay_text = " ".join("".join(parser.overlay_parts).split())
    paywall_attr_text = " ".join("".join(parser.paywall_container_parts).split())

    if _PAYWALL_TEXT_RE.search(text) or _PAYWALL_TEXT_RE.search(overlay_text) or len(paywall_attr_text) >= 15:
        return {"ok": False, "gated": True, "reason": "paywall_marker", "message": GATED_NOTICE, "char_count": char_count}
    if char_count < MIN_READABLE_PROSE_CHARS:
        return {"ok": False, "gated": True, "reason": "short_teaser", "message": GATED_NOTICE, "char_count": char_count}

    # Emit balanced sanitized HTML paragraphs if raw tag fragment had unclosed tags, preserving inline links when valid.
    safe_html = raw_html if ("<p" in raw_html or "<h" in raw_html) else _sanitize_reader_paragraphs(lines)
    return {
        "ok": True,
        "gated": False,
        "page_title": _clean_text(page_title, 220),
        "text": text,
        "html": safe_html,
        "char_count": char_count,
    }


def _find_cached_article(store, article_id: str) -> dict | None:
    req = str(article_id or "").strip()
    if not req:
        return None
    url_cache_entries = {}
    uc_path = store.path("research/news/_url_cache.json")
    if uc_path.is_file():
        try:
            uc_raw = json.loads(uc_path.read_text(encoding="utf-8"))
            if isinstance(uc_raw, dict) and isinstance(uc_raw.get("entries"), dict):
                url_cache_entries = uc_raw["entries"]
        except (OSError, ValueError):
            pass

    for path in iter_ticker_news_paths(store):
        rec = load_news_record(store, path.stem.upper())
        for row in rec.get("items") or []:
            ids = {str(row.get("article_id") or ""), *(str(a) for a in (row.get("aliases") or []))}
            if req in ids:
                out = dict(row)
                raw_u = str(out.get("url") or "").strip()
                cached_u = url_cache_entries.get(raw_u) if raw_u else None
                if not out.get("final_url") and isinstance(cached_u, dict) and cached_u.get("final_url"):
                    out["final_url"] = cached_u["final_url"]
                    out["domain"] = cached_u.get("domain") or extract_domain(cached_u["final_url"])
                out.setdefault("ticker", path.stem.upper())
                return out
    return None


def read_cached_article(store, article_id: str) -> dict | None:
    """Load already-cached sanitized reader extraction for article_id if present on disk."""
    req = str(article_id or "").strip()
    if not req:
        return None
    path = store.path(_article_cache_path(req))
    if not path.is_file():
        item = _find_cached_article(store, req)
        if item and item.get("article_id") and item["article_id"] != req:
            path = store.path(_article_cache_path(item["article_id"]))
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else None
    except (OSError, ValueError):
        return None


def read_article_content(
    store,
    article_id: str,
    *,
    force: bool = False,
    fetcher=None,
    resolver=None,
    connection_factory=None,
    now_dt: datetime | None = None,
) -> dict:
    """On-demand sanitized Reader extraction keyed strictly by cached article_id."""
    item = _find_cached_article(store, article_id)
    if item is None:
        raise ValueError("Unknown article ID")

    canon_id = str(item.get("article_id") or article_id)
    target_url = sanitize_url(item.get("final_url") or item.get("url"))
    if not target_url:
        return {
            "ok": False,
            "gated": True,
            "article_id": canon_id,
            "title": item.get("title") or "",
            "source": item.get("source") or "",
            "published_at": item.get("published_at") or item.get("published") or "",
            "url": "",
            "message": GATED_NOTICE,
            "cached": False,
        }

    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_dt.isoformat()
    cache_rel = _article_cache_path(canon_id)

    if not force:
        with _news_write_lock(store):
            cached = read_cached_article(store, canon_id)
            if isinstance(cached, dict):
                exp = _parse_iso_dt(cached.get("expires_at") or cached.get("next_retry_at"))
                # Google-link failures from before decoding existed should not block a fresh try.
                stale_wrapper = not cached.get("ok") and cached.get("domain") == "news.google.com"
                if exp is not None and cur_dt < exp and not stale_wrapper:
                    tidied = tidy_article(cached)
                    if tidied.get("ok"):
                        tidied = _ensure_article_markdown(store, tidied)
                    return {**tidied, "cached": True}

    if (
        fetcher is None
        and resolver is None
        and connection_factory is None
        and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1")
    ):
        return {
            "ok": False,
            "gated": True,
            "article_id": canon_id,
            "title": item.get("title") or "",
            "source": item.get("source") or "",
            "published_at": item.get("published_at") or item.get("published") or "",
            "url": target_url,
            "message": GATED_NOTICE,
            "cached": False,
        }

    if fetcher is None and extract_domain(target_url) == "news.google.com":
        from .news_net import resolve_url
        resolved = resolve_url(store, str(item.get("url") or target_url), force=True)
        decoded = sanitize_url(resolved.get("final_url") or "")
        if decoded and extract_domain(decoded) != "news.google.com":
            target_url = decoded

    try:
        if fetcher is not None:
            res = fetcher(target_url)
            if isinstance(res, (bytes, bytearray)):
                res = {"status": 200, "final_url": target_url, "domain": extract_domain(target_url), "headers": {}, "body": bytes(res)}
        else:
            res = safe_fetch(
                target_url,
                method="GET",
                headers={
                    "User-Agent": DEFAULT_USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.5",
                },
                max_bytes=MAX_READER_BYTES,
                read_body=True,
                resolver=resolver,
                connection_factory=connection_factory,
            )
    except (SSRFBlockedError, PayloadTooLargeError):
        raise
    except SafeFetchError as exc:
        entry = {
            "ok": False,
            "gated": True,
            "article_id": canon_id,
            "ticker": item.get("ticker") or "",
            "title": item.get("title") or "",
            "source": item.get("source") or "",
            "published_at": item.get("published_at") or item.get("published") or "",
            "url": target_url,
            "domain": extract_domain(target_url),
            "status": 0,
            "error": str(exc),
            "message": GATED_NOTICE,
            "fetched_at": now_iso,
            "next_retry_at": (cur_dt + timedelta(seconds=READER_NEGATIVE_TTL_SECONDS)).isoformat(),
        }
        with _news_write_lock(store):
            store.write(cache_rel, json.dumps(entry, indent=2, ensure_ascii=False))
        return {**entry, "cached": False}

    status = int(res.get("status") or 200)
    final_url = sanitize_url(res.get("final_url") or target_url) or target_url
    domain = str(res.get("domain") or extract_domain(final_url))
    headers = {str(k).lower(): str(v) for k, v in (res.get("headers") or {}).items()}

    if status in {401, 402, 403, 429} or status >= 400:
        entry = {
            "ok": False,
            "gated": True,
            "article_id": canon_id,
            "ticker": item.get("ticker") or "",
            "title": item.get("title") or "",
            "source": item.get("source") or "",
            "published_at": item.get("published_at") or item.get("published") or "",
            "url": final_url,
            "final_url": final_url,
            "domain": domain,
            "status": status,
            "reason": f"http_{status}",
            "message": GATED_NOTICE,
            "fetched_at": now_iso,
            "next_retry_at": (cur_dt + timedelta(seconds=READER_NEGATIVE_TTL_SECONDS)).isoformat(),
        }
        with _news_write_lock(store):
            store.write(cache_rel, json.dumps(entry, indent=2, ensure_ascii=False))
        _record_gated(store, entry)
        return {**entry, "cached": False}

    extracted = extract_readable_article(res.get("body") or b"", content_type=headers.get("content-type", ""))
    if not extracted.get("ok"):
        entry = {
            "ok": False,
            "gated": True,
            "article_id": canon_id,
            "ticker": item.get("ticker") or "",
            "title": item.get("title") or "",
            "source": item.get("source") or "",
            "published_at": item.get("published_at") or item.get("published") or "",
            "url": final_url,
            "final_url": final_url,
            "domain": domain,
            "status": status,
            "reason": extracted.get("reason") or "gated",
            "message": GATED_NOTICE,
            "fetched_at": now_iso,
            "next_retry_at": (cur_dt + timedelta(seconds=READER_NEGATIVE_TTL_SECONDS)).isoformat(),
        }
        with _news_write_lock(store):
            store.write(cache_rel, json.dumps(entry, indent=2, ensure_ascii=False))
        _record_gated(store, entry)
        return {**entry, "cached": False}

    entry = {
        "ok": True,
        "gated": False,
        "article_id": canon_id,
        "ticker": item.get("ticker") or "",
        "title": item.get("title") or extracted.get("page_title") or "",
        "page_title": extracted.get("page_title") or "",
        "source": item.get("source") or domain or "News",
        "published_at": item.get("published_at") or item.get("published") or "",
        "url": final_url,
        "final_url": final_url,
        "domain": domain,
        "status": status,
        "html": extracted["html"],
        "text": extracted["text"],
        "char_count": extracted["char_count"],
        "fetched_at": now_iso,
        "expires_at": (cur_dt + timedelta(seconds=READER_POSITIVE_TTL_SECONDS)).isoformat(),
    }
    entry = tidy_article(entry)
    with _news_write_lock(store):
        store.write(cache_rel, json.dumps(entry, indent=2, ensure_ascii=False))
        entry = _ensure_article_markdown(store, entry)
    return {**entry, "cached": False}


def _is_unreadable_wrapper(item: dict) -> bool:
    """Links with no fetchable address. Google News links are decoded to the publisher on demand."""
    return not str(item.get("final_url") or item.get("url") or "").startswith(("http://", "https://"))


def attach_leads(store, items: list[dict]) -> list[dict]:
    """Add the cached "In brief" lead, readability, and preview image to feed cards (small cache reads per card)."""
    from .news_images import attach_preview_images

    out = []
    for item in items or []:
        card = dict(item)
        ids = [str(card.get("article_id") or ""), *(str(a) for a in (card.get("aliases") or []))]
        read_ok = False
        for ident in [i for i in ids if i]:
            path = store.path(_article_cache_path(ident))
            if not path.is_file():
                continue
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(cached, dict) and cached.get("ok"):
                read_ok = True
                lead = cached.get("lead") or tidy_article(cached).get("lead")
                if lead:
                    card["lead"] = lead
                break
        # Subscriber stories open on the publisher's site, where the reader's own login works; the in-app
        # reader would only hit the paywall. A subscriber story already read cleanly stays readable here.
        paywalled = card.get("access") == "known_subscriber" and not read_ok
        card["readable"] = not _is_unreadable_wrapper(card) and not paywalled
        out.append(card)
    return attach_preview_images(store, out)


PREFETCH_MAX_ITEMS = 20


def prefetch_leads(store, *, max_items: int = PREFETCH_MAX_ITEMS, workers: int = 4) -> dict:
    """Read today's Focus stories ahead of time so cards show an "In brief" without a click."""
    from concurrent.futures import ThreadPoolExecutor
    from .news_feed import query_news_feed
    if store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1":
        return {"attempted": 0, "readable": 0, "skipped": "demo_or_e2e"}
    feed = query_news_feed(store, scope="focus", direct_only=True, days="1", limit=max_items)
    todo = [i for i in feed.get("items") or []
            if i.get("article_id") and not _is_unreadable_wrapper(i) and read_cached_article(store, i["article_id"]) is None]

    def read(item):
        try:
            return bool(read_article_content(store, item["article_id"]).get("ok"))
        except (ValueError, OSError):
            return False

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(read, todo))
    return {"attempted": len(todo), "readable": sum(results)}


GATED_REASONS = {"paywall_marker", "http_401", "http_402"}


def _record_gated(store, entry: dict) -> None:
    """Remember a story (and count its site) when the clean read finds a paywall or login wall."""
    if entry.get("reason") not in GATED_REASONS:
        return
    from .news_feed import GATED_INDEX_PATH, bump_news_generation, load_gated_index
    with _news_write_lock(store):
        idx = load_gated_index(store)
        aid = str(entry.get("article_id") or "")
        if not aid or aid in idx["ids"]:
            return
        domain = str(entry.get("domain") or "")
        idx["ids"][aid] = domain
        if domain and domain != "news.google.com":
            idx["domains"][domain] = int(idx["domains"].get(domain) or 0) + 1
        store.write(GATED_INDEX_PATH, json.dumps(idx, indent=2))
    bump_news_generation(store)
