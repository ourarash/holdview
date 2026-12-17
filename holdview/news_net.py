"""Bounded, SSRF-safe stdlib HTTP fetching and cached redirect resolution for Holdview news (Release 3+)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import threading
from urllib.parse import urlencode, urljoin, urlsplit

from .news import (
    _merge_news_items,
    _news_write_lock,
    _saved_article_ids,
    _write_news_record,
    iter_ticker_news_paths,
    load_news_record,
    sanitize_url,
)

HTTP_TIMEOUT = 12
MAX_REDIRECTS = 5
MAX_READER_BYTES = 2 * 1024 * 1024

URL_CACHE_PATH = "research/news/_url_cache.json"
POSITIVE_TTL_SECONDS = 14 * 86400
NEGATIVE_TTL_SECONDS = 20 * 60
DEFAULT_RESOLVE_BUDGET = 25

DEFAULT_USER_AGENT = "Holdview/1.0 (+local-research)"

_SENSITIVE_HEADERS = {"authorization", "x-finnhub-token", "apikey", "cookie"}
_GOOGLE_NEWS_HOST = "news.google.com"
_FINNHUB_HOST = "finnhub.io"

_inflight_lock = threading.Lock()
_inflight_resolutions: dict[tuple[str, str], dict] = {}


class SafeFetchError(ValueError):
    """Base error raised when safe_fetch refuses or fails to fetch an external URL."""


class SSRFBlockedError(SafeFetchError):
    """Raised when a target scheme, host, or resolved IP violates SSRF policy."""


class PayloadTooLargeError(SafeFetchError):
    """Raised when a remote response exceeds the configured byte limit."""


def _is_disallowed_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(str(ip_str).split("%", 1)[0])
    except ValueError:
        return True
    if getattr(addr, "ipv4_mapped", None) is not None:
        addr = addr.ipv4_mapped
    return bool(
        not addr.is_global
        or addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    )


def _validate_and_resolve_ips(host: str, port: int, *, resolver=None) -> list[str]:
    clean_host = str(host or "").strip().rstrip(".")
    if not clean_host:
        raise SSRFBlockedError("Blocked empty host")
    if clean_host.lower() in {"localhost", "localhost.localdomain"} or clean_host.lower().endswith(".local"):
        raise SSRFBlockedError(f"Blocked local hostname: {clean_host}")
    try:
        literal = ipaddress.ip_address(clean_host.strip("[]"))
    except ValueError:
        literal = None
    if literal is not None:
        if _is_disallowed_ip(str(literal)):
            raise SSRFBlockedError(f"Blocked disallowed IP address: {clean_host}")
        return [str(literal)]

    resolve_fn = resolver or socket.getaddrinfo
    try:
        infos = resolve_fn(clean_host, port, 0, socket.SOCK_STREAM)
    except (OSError, socket.gaierror) as exc:
        raise SafeFetchError(f"Could not resolve host {clean_host}: {exc}") from None
    if not infos:
        raise SafeFetchError(f"No DNS records returned for {clean_host}")

    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        candidate_ip = str(sockaddr[0]).split("%", 1)[0]
        if _is_disallowed_ip(candidate_ip):
            raise SSRFBlockedError(f"Blocked disallowed resolved IP for {clean_host}")
        if candidate_ip not in ips:
            ips.append(candidate_ip)
    if not ips:
        raise SafeFetchError(f"No usable IP addresses for {clean_host}")
    return ips


def extract_domain(url: str) -> str:
    """Return normalized lowercase domain without leading www. from an http(s) URL."""
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def needs_url_resolution(url: str) -> bool:
    """Return True for aggregator redirect links whose final publisher domain is obscured."""
    try:
        parts = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    if parts.scheme.lower() not in {"http", "https"}:
        return False
    host = (parts.hostname or "").lower()
    if host == _FINNHUB_HOST or host.endswith(f".{_FINNHUB_HOST}"):
        return "/api/news" in (parts.path or "")
    if host == _GOOGLE_NEWS_HOST:
        return "/rss/articles/" in (parts.path or "") or "/articles/" in (parts.path or "")
    return False


class _PinnedHTTPConnection(http.client.HTTPConnection):
    """HTTPConnection connecting directly to a pre-validated IP to prevent DNS rebinding."""

    def __init__(self, host, port=None, timeout=HTTP_TIMEOUT, *, pinned_ip: str):
        super().__init__(host, port=port, timeout=timeout)
        self._pinned_ip = pinned_ip

    def connect(self):
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self._tunnel()


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection dialing a pre-validated IP while preserving hostname for TLS SNI/SAN checks."""

    def __init__(self, host, port=None, timeout=HTTP_TIMEOUT, context=None, *, pinned_ip: str):
        super().__init__(host, port=port, timeout=timeout, context=context or ssl.create_default_context())
        self._pinned_ip = pinned_ip

    def connect(self):
        sock = socket.create_connection((self._pinned_ip, self.port), self.timeout, self.source_address)
        if self._tunnel_host:
            self.sock = sock
            self._tunnel()
            server_name = self._tunnel_host
        else:
            server_name = self.host
        self.sock = self._context.wrap_socket(sock, server_hostname=server_name)


def _validate_url_shape(url: str):
    raw = str(url or "").strip()
    if not raw:
        raise SSRFBlockedError("Empty URL")
    try:
        parts = urlsplit(raw)
    except ValueError:
        raise SSRFBlockedError("Malformed URL") from None
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise SSRFBlockedError(f"Unsupported URL scheme: {scheme or 'none'}")
    if not parts.netloc or not parts.hostname:
        raise SSRFBlockedError("URL is missing a hostname")
    if parts.username is not None or parts.password is not None:
        raise SSRFBlockedError("Embedded URL credentials are not allowed")
    port = parts.port or (443 if scheme == "https" else 80)
    return raw, parts, scheme, parts.hostname, port


def safe_fetch(
    url: str,
    *,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    timeout: float = HTTP_TIMEOUT,
    max_redirects: int = MAX_REDIRECTS,
    max_bytes: int = MAX_READER_BYTES,
    read_body: bool = True,
    resolver=None,
    connection_factory=None,
    body: bytes | None = None,
    truncate: bool = False,
) -> dict:
    """Fetch an external http(s) URL with DNS-rebinding defense, hop-by-hop redirect validation, and size caps."""
    cur_url = str(url or "").strip()
    cur_method = method.upper()
    req_headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept-Encoding": "identity", **(headers or {})}
    start_host = ""
    visited: set[str] = set()

    for hop in range(max_redirects + 1):
        cur_url, parts, scheme, host, port = _validate_url_shape(cur_url)
        if cur_url in visited:
            raise SafeFetchError("Redirect loop detected")
        visited.add(cur_url)
        if hop == 0:
            start_host = host.lower()
        elif host.lower() != start_host:
            req_headers = {k: v for k, v in req_headers.items() if k.lower() not in _SENSITIVE_HEADERS}

        ips = _validate_and_resolve_ips(host, port, resolver=resolver)
        chosen_ip = ips[0]
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

        conn = None
        try:
            if connection_factory is not None:
                conn = connection_factory(scheme, host, port, chosen_ip, timeout)
            elif scheme == "https":
                conn = _PinnedHTTPSConnection(host, port=port, timeout=timeout, pinned_ip=chosen_ip)
            else:
                conn = _PinnedHTTPConnection(host, port=port, timeout=timeout, pinned_ip=chosen_ip)

            if cur_method == "POST" and body is not None:
                conn.request(cur_method, path, body=body, headers=req_headers)
            else:
                conn.request(cur_method, path, headers=req_headers)
            resp = conn.getresponse()
            status = int(resp.status)
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}

            if status in {301, 302, 303, 307, 308}:
                location = str(resp_headers.get("location") or "").strip()
                if not location:
                    raise SafeFetchError(f"Redirect response HTTP {status} missing Location header")
                if hop >= max_redirects:
                    raise SafeFetchError(f"Exceeded maximum redirects ({max_redirects})")
                cur_url = urljoin(cur_url, location)
                if status == 303 or (status in {301, 302} and cur_method == "POST"):
                    cur_method = "GET"
                continue

            body = b""
            if read_body and cur_method != "HEAD":
                chunks: list[bytes] = []
                total = 0
                while True:
                    chunk = resp.read(16_384)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_bytes:
                        if truncate:
                            # Callers that only need the start of a page (e.g. its <head>) keep what fits.
                            chunks.append(chunk[: max_bytes - (total - len(chunk))])
                            break
                        raise PayloadTooLargeError(f"Response exceeded {max_bytes} byte limit")
                    chunks.append(chunk)
                body = b"".join(chunks)

            return {
                "final_url": cur_url,
                "domain": extract_domain(cur_url),
                "status": status,
                "headers": resp_headers,
                "body": body,
            }
        except SafeFetchError:
            raise
        except (OSError, TimeoutError, http.client.HTTPException, ssl.SSLError) as exc:
            raise SafeFetchError(f"External fetch failed: {exc}") from None
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

    raise SafeFetchError(f"Exceeded maximum redirects ({max_redirects})")


def _parse_iso(stamp: str) -> datetime | None:
    if not stamp:
        return None
    try:
        dt = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _load_url_cache_unlocked(store) -> dict:
    path = store.path(URL_CACHE_PATH)
    if not path.is_file():
        return {"entries": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"entries": {}}
    if isinstance(raw, dict) and isinstance(raw.get("entries"), dict):
        return {"entries": dict(raw["entries"])}
    return {"entries": {}}


def _save_url_cache_unlocked(store, cache: dict) -> None:
    store.write(URL_CACHE_PATH, json.dumps(cache, indent=2, ensure_ascii=False))


def _cache_entry_valid(entry: dict | None, *, current_dt: datetime) -> bool:
    if not isinstance(entry, dict):
        return False
    if entry.get("ok"):
        exp = _parse_iso(str(entry.get("expires_at") or ""))
        return exp is not None and current_dt < exp
    retry_at = _parse_iso(str(entry.get("next_retry_at") or ""))
    return retry_at is not None and current_dt < retry_at


_GN_BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
_GN_DECODE_ENDPOINT = "https://news.google.com/_/DotsSplashUi/data/batchexecute"


def decode_google_news_url(url: str, *, fetch=None) -> str:
    """Ask Google News for the publisher link behind a news.google.com article link.

    Google forwards readers with in-page script, so a plain redirect probe never sees the publisher.
    Only the Google article id is sent. Returns "" when Google does not give a usable link.
    """
    fetch = fetch or safe_fetch
    parts = urlsplit(str(url or "").strip())
    if (parts.hostname or "").lower() != _GOOGLE_NEWS_HOST or "/articles/" not in (parts.path or ""):
        return ""
    article_id = parts.path.rstrip("/").split("/")[-1]
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", article_id):
        return ""
    headers = {"User-Agent": _GN_BROWSER_UA}
    page = fetch(f"https://news.google.com/articles/{article_id}", headers=headers, max_bytes=2_000_000)
    text = bytes(page.get("body") or b"").decode("utf-8", "replace")
    sig = re.search(r'data-n-a-sg="([^"]+)"', text)
    stamp = re.search(r'data-n-a-ts="(\d+)"', text)
    if not sig or not stamp:
        return ""
    inner = json.dumps(
        ["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None, None, None, None, 0, 1],
                        "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
         article_id, int(stamp.group(1)), sig.group(1)],
        separators=(",", ":"),
    )
    form = urlencode({"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])}).encode()
    res = fetch(
        _GN_DECODE_ENDPOINT,
        method="POST",
        body=form,
        headers={**headers, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        max_bytes=200_000,
    )
    raw = bytes(res.get("body") or b"").decode("utf-8", "replace")
    try:
        payload = json.loads(raw.split("\n\n", 1)[1])
        decoded = json.loads(payload[0][2])[1]
    except (IndexError, ValueError, TypeError):
        return ""
    decoded = sanitize_url(decoded) if isinstance(decoded, str) else ""
    if not decoded or extract_domain(decoded) in {"", _GOOGLE_NEWS_HOST}:
        return ""
    return decoded


def _probe_redirect(url: str, *, fetcher=None, resolver=None, connection_factory=None) -> dict:
    if fetcher is not None:
        return fetcher(url)
    res = safe_fetch(
        url,
        method="HEAD",
        timeout=HTTP_TIMEOUT,
        read_body=False,
        resolver=resolver,
        connection_factory=connection_factory,
    )
    if res["status"] in {405, 501}:
        res = safe_fetch(
            url,
            method="GET",
            timeout=HTTP_TIMEOUT,
            read_body=False,
            resolver=resolver,
            connection_factory=connection_factory,
        )
    return res


def resolve_url(
    store,
    raw_url: str,
    *,
    force: bool = False,
    fetcher=None,
    resolver=None,
    connection_factory=None,
    now_dt: datetime | None = None,
    google_decoder=None,
) -> dict:
    """Resolve a redirect URL with SSRF safety, long positive/short negative TTL caching, and coalescing."""
    cleaned_raw = str(raw_url or "").strip()
    if not cleaned_raw:
        return {"raw_url": "", "final_url": "", "domain": "", "ok": False, "error": "Empty URL"}
    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_dt.isoformat()

    with _news_write_lock(store):
        cache = _load_url_cache_unlocked(store)
        existing = cache["entries"].get(cleaned_raw)
        if not force and _cache_entry_valid(existing, current_dt=cur_dt):
            return dict(existing)

    key = (str(store.root), cleaned_raw)
    leader = False
    with _inflight_lock:
        slot = _inflight_resolutions.get(key)
        if slot is None:
            slot = {"event": threading.Event(), "result": None}
            _inflight_resolutions[key] = slot
            leader = True

    if not leader:
        slot["event"].wait(timeout=HTTP_TIMEOUT + 5)
        if slot.get("result") is not None:
            return dict(slot["result"])

    try:
        try:
            res = _probe_redirect(cleaned_raw, fetcher=fetcher, resolver=resolver, connection_factory=connection_factory)
            final_url = sanitize_url(res.get("final_url") or cleaned_raw) or cleaned_raw
            domain = extract_domain(final_url)
            status = int(res.get("status") or 200)
            if domain == _GOOGLE_NEWS_HOST and extract_domain(cleaned_raw) == _GOOGLE_NEWS_HOST:
                decoder = google_decoder or (decode_google_news_url if fetcher is None and connection_factory is None else None)
                try:
                    decoded = decoder(cleaned_raw) if decoder else ""
                except Exception:
                    decoded = ""
                if decoded:
                    final_url, domain = decoded, extract_domain(decoded)
            if domain == _GOOGLE_NEWS_HOST and extract_domain(cleaned_raw) == _GOOGLE_NEWS_HOST:
                entry = {
                    "raw_url": cleaned_raw,
                    "final_url": "",
                    "domain": "",
                    "status": status,
                    "ok": False,
                    "error": "wrapper_page",
                    "resolved_at": now_iso,
                    "next_retry_at": (cur_dt + timedelta(seconds=NEGATIVE_TTL_SECONDS)).isoformat(),
                }
            elif status >= 400:
                entry = {
                    "raw_url": cleaned_raw,
                    "final_url": "",
                    "domain": "",
                    "status": status,
                    "ok": False,
                    "error": f"HTTP {status}",
                    "resolved_at": now_iso,
                    "next_retry_at": (cur_dt + timedelta(seconds=NEGATIVE_TTL_SECONDS)).isoformat(),
                }
            else:
                entry = {
                    "raw_url": cleaned_raw,
                    "final_url": final_url,
                    "domain": domain,
                    "status": status,
                    "ok": True,
                    "error": None,
                    "resolved_at": now_iso,
                    "expires_at": (cur_dt + timedelta(seconds=POSITIVE_TTL_SECONDS)).isoformat(),
                }
        except SSRFBlockedError as exc:
            entry = {
                "raw_url": cleaned_raw,
                "final_url": "",
                "domain": "",
                "status": 0,
                "ok": False,
                "blocked": True,
                "error": str(exc),
                "resolved_at": now_iso,
                "next_retry_at": (cur_dt + timedelta(seconds=POSITIVE_TTL_SECONDS)).isoformat(),
            }
        except Exception as exc:
            entry = {
                "raw_url": cleaned_raw,
                "final_url": "",
                "domain": "",
                "status": 0,
                "ok": False,
                "error": str(exc),
                "resolved_at": now_iso,
                "next_retry_at": (cur_dt + timedelta(seconds=NEGATIVE_TTL_SECONDS)).isoformat(),
            }

        with _news_write_lock(store):
            latest = _load_url_cache_unlocked(store)
            prev = latest["entries"].get(cleaned_raw)
            if not entry.get("ok") and isinstance(prev, dict) and prev.get("final_url"):
                entry["final_url"] = prev["final_url"]
                entry["domain"] = prev.get("domain") or extract_domain(prev["final_url"])
            latest["entries"][cleaned_raw] = entry
            _save_url_cache_unlocked(store, latest)

        slot["result"] = entry
        return dict(entry)
    finally:
        if leader:
            slot["event"].set()
            with _inflight_lock:
                _inflight_resolutions.pop(key, None)


def apply_resolved_urls(store, resolved_map: dict[str, dict], *, now_dt: datetime | None = None) -> dict:
    """Apply resolved final_url/domain onto matching ticker files and perform late duplicate merges via aliases."""
    if not resolved_map:
        return {"files_updated": 0, "merged_duplicates": 0}
    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = cur_dt.isoformat()
    files_updated = 0
    merged_duplicates = 0

    for path in iter_ticker_news_paths(store):
        sym = path.stem.upper()
        with _news_write_lock(store):
            rec = load_news_record(store, sym)
            items = rec.get("items") or []
            if not items:
                continue
            changed = False
            enriched: list[dict] = []
            for row in items:
                item = dict(row)
                raw_u = str(item.get("url") or "").strip()
                res = resolved_map.get(raw_u)
                if res and res.get("final_url"):
                    new_final = str(res["final_url"])
                    new_domain = str(res.get("domain") or extract_domain(new_final))
                    if item.get("final_url") != new_final or (new_domain and item.get("domain") != new_domain):
                        item["final_url"] = new_final
                        if new_domain:
                            item["domain"] = new_domain
                        changed = True
                enriched.append(item)

            if not changed:
                continue
            saved_ids = _saved_article_ids(store)
            before_count = len(enriched)
            remerged = _merge_news_items(
                [],
                enriched,
                now_iso=now_iso,
                reference_dt=cur_dt,
                saved_ids=saved_ids,
            )
            merged_duplicates += max(0, before_count - len(remerged))
            _write_news_record(
                store,
                sym,
                {
                    "fetched_at": rec.get("fetched_at") or now_iso,
                    "provider": rec.get("provider") or "",
                    "error": rec.get("error"),
                    "attempted_at": rec.get("attempted_at") or "",
                    "items": remerged,
                },
            )
            files_updated += 1

    if files_updated:
        from .news_feed import bump_news_generation
        bump_news_generation(store)
    return {"files_updated": files_updated, "merged_duplicates": merged_duplicates}


def resolve_recent_feed_urls(
    store,
    *,
    max_items: int = DEFAULT_RESOLVE_BUDGET,
    fetcher=None,
    resolver=None,
    connection_factory=None,
    now_dt: datetime | None = None,
) -> dict:
    """Bounded URL resolution step for daily_refresh resolving only top-N recent unresolved feed URLs."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"queued": 0, "resolved": 0, "files_updated": 0, "merged_duplicates": 0, "skipped": "demo_or_e2e"}

    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    candidates: list[tuple[str, str]] = []
    for path in iter_ticker_news_paths(store):
        rec = load_news_record(store, path.stem.upper())
        for row in (rec.get("items") or [])[:10]:
            raw_u = str(row.get("url") or "").strip()
            if raw_u and not row.get("final_url") and needs_url_resolution(raw_u):
                candidates.append((str(row.get("published_at") or row.get("published") or ""), raw_u))

    candidates.sort(key=lambda pair: pair[0], reverse=True)
    with _news_write_lock(store):
        cache = _load_url_cache_unlocked(store)
        entries = cache["entries"]
        queue: list[str] = []
        seen_urls: set[str] = set()
        for _, u in candidates:
            if u in seen_urls:
                continue
            seen_urls.add(u)
            if not _cache_entry_valid(entries.get(u), current_dt=cur_dt):
                queue.append(u)
                if len(queue) >= max_items:
                    break

    resolved_map: dict[str, dict] = {}
    for u in queue:
        res = resolve_url(store, u, fetcher=fetcher, resolver=resolver, connection_factory=connection_factory, now_dt=cur_dt)
        if res.get("ok") and res.get("final_url"):
            resolved_map[u] = res

    applied = apply_resolved_urls(store, resolved_map, now_dt=cur_dt)
    return {
        "queued": len(queue),
        "resolved": len(resolved_map),
        "files_updated": applied["files_updated"],
        "merged_duplicates": applied["merged_duplicates"],
    }
