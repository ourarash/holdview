"""Release 3 tests: safe_fetch SSRF guards, resolve_url TTL/coalescing/late-merge, Google News RSS, FMP parallel merge, subscriber filter & fuzzy clustering."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import socket
import threading

import pytest

from holdview.imports import SCHEMAS, import_csv
from holdview.news import (
    RateLimitError,
    classify_ticker_relevance,
    load_news_record,
    parse_rss,
    refresh_news,
    select_for_context,
)
from holdview.news_feed import (
    classify_access,
    cluster_news_cards,
    mark_news_seen,
    query_news_feed,
    save_news_citation,
    unsave_news_citation,
)
from holdview.news_net import (
    PayloadTooLargeError,
    SSRFBlockedError,
    resolve_recent_feed_urls,
    resolve_url,
    safe_fetch,
)
from holdview.store import csv_text


def _seed_nvda(store):
    rows = [dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", "NVDA", "stock", "10", "150", "100"]))]
    import_csv(store, {"kind": "positions", "content": csv_text(rows, SCHEMAS["positions"])})


class _FakeResp:
    def __init__(self, status=200, headers=None, chunks=None):
        self.status = status
        self._headers = headers or {}
        self._chunks = list(chunks or [b"ok"])

    def getheaders(self):
        return list(self._headers.items())

    def read(self, n=-1):
        if not self._chunks:
            return b""
        return self._chunks.pop(0)


class _FakeConn:
    def __init__(self, handler, scheme, host, port, pinned_ip, timeout):
        self._handler = handler
        self.scheme = scheme
        self.host = host
        self.port = port
        self.pinned_ip = pinned_ip
        self.timeout = timeout
        self.requests = []

    def request(self, method, path, headers=None):
        self.requests.append((method, path, dict(headers or {})))

    def getresponse(self):
        method, path, headers = self.requests[-1]
        return self._handler(self.scheme, self.host, self.port, self.pinned_ip, method, path, headers)

    def close(self):
        pass


def test_safe_fetch_ssrf_blocks_schemes_private_ips_redirects_rebinding_and_oversize():
    # Schemes, local hosts, embedded creds, literal private/loopback/link-local/multicast IPs
    for bad in (
        "file:///etc/passwd",
        "ftp://example.com/a",
        "javascript:alert(1)",
        "http://user:pass@example.com/",
        "http://localhost/admin",
        "http://printer.local/a",
        "http://127.0.0.1/status",
        "http://10.0.0.4/internal",
        "http://169.254.169.254/latest/meta-data",
        "http://224.0.0.1/multicast",
    ):
        with pytest.raises(SSRFBlockedError):
            safe_fetch(bad)

    # DNS resolving to private IP after an allowed redirect must be blocked & sensitive headers stripped cross-origin.
    def resolver(host, port, *_):
        if host == "public.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
        if host == "rebind.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
        if host == "cdn.other.example":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.99", port))]
        raise OSError("unknown")

    captured = []

    def handler(scheme, host, port, pinned_ip, method, path, headers):
        captured.append((host, pinned_ip, dict(headers)))
        if host == "public.example" and path == "/redir-evil":
            return _FakeResp(302, {"Location": "http://rebind.example/secret"})
        if host == "public.example" and path == "/redir-ok":
            return _FakeResp(302, {"Location": "https://cdn.other.example/article"})
        if host == "cdn.other.example" and path == "/huge":
            return _FakeResp(200, {}, [b"x" * 100, b"y" * 100])
        return _FakeResp(200, {}, [b"hello article"])

    factory = lambda scheme, host, port, pinned_ip, timeout: _FakeConn(handler, scheme, host, port, pinned_ip, timeout)

    with pytest.raises(SSRFBlockedError):
        safe_fetch("https://public.example/redir-evil", resolver=resolver, connection_factory=factory)

    res = safe_fetch(
        "https://public.example/redir-ok",
        headers={"Authorization": "Bearer secret", "X-Finnhub-Token": "fh123"},
        resolver=resolver,
        connection_factory=factory,
    )
    assert res["final_url"] == "https://cdn.other.example/article"
    assert res["domain"] == "cdn.other.example"
    assert res["body"] == b"hello article"
    # Second hop pinned to validated IP and sensitive headers scrubbed cross-origin
    assert captured[-1][0] == "cdn.other.example"
    assert captured[-1][1] == "93.184.216.99"
    assert "Authorization" not in captured[-1][2]
    assert "X-Finnhub-Token" not in captured[-1][2]

    with pytest.raises(PayloadTooLargeError):
        safe_fetch("https://cdn.other.example/huge", max_bytes=120, resolver=resolver, connection_factory=factory)


def test_resolve_url_ttl_retries_coalescing_google_wrapper_and_late_duplicate_merge(store):
    _seed_nvda(store)
    t0 = datetime(2026, 12, 6, 10, 0, tzinfo=timezone.utc)

    # 1. Transient failure uses short negative TTL (20m) and heals on retry afterwards.
    calls = []

    def flaky_probe(url):
        calls.append(url)
        if len(calls) == 1:
            return {"final_url": url, "status": 503}
        return {"final_url": "https://www.reuters.com/nvda-story", "status": 200}

    r_fail = resolve_url(store, "https://finnhub.io/api/news?id=flaky01", fetcher=flaky_probe, now_dt=t0)
    assert r_fail["ok"] is False
    # Within 5 min (< 20m TTL): cached failure returned without network hit.
    r_cached_fail = resolve_url(store, "https://finnhub.io/api/news?id=flaky01", fetcher=flaky_probe, now_dt=t0 + timedelta(minutes=5))
    assert r_cached_fail["ok"] is False and len(calls) == 1
    # After 25 min (> 20m TTL): retried and resolved cleanly.
    r_healed = resolve_url(store, "https://finnhub.io/api/news?id=flaky01", fetcher=flaky_probe, now_dt=t0 + timedelta(minutes=25))
    assert r_healed["ok"] is True and r_healed["domain"] == "reuters.com" and len(calls) == 2

    # 2. Google News JS-wrapper stays on news.google.com -> recorded as wrapper_page without bogus domain.
    g_res = resolve_url(
        store,
        "https://news.google.com/rss/articles/CBMi123",
        fetcher=lambda u: {"final_url": u, "status": 200},
        now_dt=t0,
    )
    assert g_res["ok"] is False and g_res["error"] == "wrapper_page"

    # 3. Concurrent lookups coalesce into one fetch.
    coal_calls = []
    gate = threading.Event()

    def slow_probe(url):
        coal_calls.append(url)
        gate.wait(2)
        return {"final_url": "https://www.cnbc.com/nvda-fast", "status": 200}

    results = []
    threads = [
        threading.Thread(target=lambda: results.append(resolve_url(store, "https://finnhub.io/api/news?id=coal99", fetcher=slow_probe, now_dt=t0)))
        for _ in range(4)
    ]
    for th in threads:
        th.start()
    threading.Timer(0.05, gate.set).start()
    for th in threads:
        th.join()
    assert len(coal_calls) == 1
    assert all(r["final_url"] == "https://www.cnbc.com/nvda-fast" for r in results)

    # 4. Late duplicate merge via aliases[] preserves read state and saved citations.
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T09:00:00+00:00",
                "provider": "finnhub+rss",
                "items": [
                    {
                        "article_id": "rss:guidabc01",
                        "title": "NVDA expands cloud foundry",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "first_seen_at": "2026-12-06T09:05:00+00:00",
                        "url": "https://www.benzinga.com/nvda-cloud",
                        "final_url": "https://www.benzinga.com/nvda-cloud",
                        "domain": "benzinga.com",
                        "source": "Benzinga",
                        "provider": "rss",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:redir123",
                        "title": "NVDA expands cloud foundry",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "first_seen_at": "2026-12-06T09:15:00+00:00",
                        "url": "https://finnhub.io/api/news?id=redir123",
                        "source": "Benzinga",
                        "provider": "finnhub",
                        "summary": "Detailed summary from Finnhub side.",
                        "relevance": "direct",
                    },
                ],
            }
        ),
    )
    mark_news_seen(store, ["finnhub:redir123"])
    save_news_citation(store, {"article_id": "finnhub:redir123"})

    bound = resolve_recent_feed_urls(
        store,
        max_items=5,
        fetcher=lambda u: {"final_url": "https://www.benzinga.com/nvda-cloud", "status": 200},
        now_dt=t0,
    )
    assert bound["resolved"] == 1
    assert bound["merged_duplicates"] == 1
    after = load_news_record(store, "NVDA")["items"]
    assert len(after) == 1
    assert after[0]["article_id"] == "rss:guidabc01"
    assert "finnhub:redir123" in (after[0].get("aliases") or [])

    feed = query_news_feed(store, limit=10, now_dt=t0)
    card = feed["items"][0]
    assert card["is_unread"] is False
    assert card["is_saved"] is True
    assert unsave_news_citation(store, "finnhub:redir123")["removed"] == 1


def test_google_news_rss_and_parallel_fmp_merge_with_independent_429_pause(store, monkeypatch):
    _seed_nvda(store)
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_key")
    monkeypatch.setenv("FMP_API_KEY", "fmp_key")
    t0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)

    google_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Nvidia plans robotics computer launch - Wall Street Journal</title>
        <link>https://news.google.com/rss/articles/CBMiWSJ01</link>
        <guid>gnews-wsj-01</guid>
        <pubDate>Sun, 06 Dec 2026 11:30:00 +0000</pubDate>
        <source url="https://www.wsj.com">Wall Street Journal</source>
      </item>
    </channel></rss>"""

    parsed_g = parse_rss(google_xml, source="Google News", source_url="https://news.google.com/rss/search?q=NVDA", provider="google_rss")
    assert parsed_g[0]["title"] == "Nvidia plans robotics computer launch"
    assert parsed_g[0]["source"] == "Wall Street Journal"
    assert parsed_g[0]["domain"] == "wsj.com"

    # Also test summary listicle downgrade
    assert (
        classify_ticker_relevance(
            "NVDA",
            "NVIDIA (NVDA): Record Revenue, Leadership Turmoil, and a Falling Entry Price",
            'We recently published the list, Forget Diversification: Just These 10 "Compounding Machines", and NVIDIA Corporation ranked 7th.',
            company_name="NVIDIA CORP",
            aliases=["nvidia"],
        )
        == "roundup"
    )

    store.put_rows("watchlist.csv", [{"ticker": "AMD"}])
    google_calls = []

    def multi_fetcher(url, headers=None):
        if "finnhub.io" in url:
            return json.dumps([{"id": 101, "headline": "Finnhub story", "datetime": int(t0.timestamp()), "url": "https://finnhub.io/api/news?id=fh101", "source": "Reuters"}]).encode()
        if "financialmodelingprep.com" in url:
            return json.dumps([{"id": "fmp1", "title": "FMP parallel story", "publishedDate": "2026-12-06 11:00:00", "url": "https://example.com/fmp1", "site": "FMP", "text": "FMP details"}]).encode()
        if "news.google.com" in url:
            google_calls.append(url)
            if "NVDA" in url or "NVIDIA" in url.upper():
                return google_xml
            raise RateLimitError("Google RSS HTTP 429")
        raise AssertionError(f"Unexpected URL {url}")

    # Pass 1: NVDA merges finnhub+fmp+google_rss; AMD hits Google 429 but STILL succeeds with Finnhub+FMP!
    res = refresh_news(store, ["NVDA", "AMD"], fetcher=multi_fetcher, include_google_rss=True, now_dt=t0)
    assert res["updated"] == 2
    nvda_rec = load_news_record(store, "NVDA")
    assert {it["provider"] for it in nvda_rec["items"]} == {"finnhub", "fmp", "google_rss"}
    amd_rec = load_news_record(store, "AMD")
    assert {it["provider"] for it in amd_rec["items"]} == {"finnhub", "fmp"}

    # Pass 2 within backoff window: google_rss stays paused (0 calls) while Finnhub+FMP keep working!
    res2 = refresh_news(store, ["AMD"], fetcher=multi_fetcher, include_google_rss=True, now_dt=t0 + timedelta(minutes=10))
    assert res2["updated"] == 1
    assert len(google_calls) == 2  # Not incremented on Pass 2!


def test_subscriber_access_tagging_hide_filter_fuzzy_clustering_and_snapshot_stability(store):
    _seed_nvda(store)
    t0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    # Test domain + source-name fallback classification
    assert classify_access({"url": "https://news.google.com/rss/articles/1", "domain": "wsj.com", "source": "News"})[0] == "known_subscriber"
    assert classify_access({"url": "https://finnhub.io/api/news?id=1", "source": "Barron's"})[0] == "known_subscriber"
    assert classify_access({"url": "https://www.reuters.com/tech/1", "source": "Reuters"})[0] == "unknown"

    # Fuzzy clustering: quality + completeness must beat random blog WITH thumbnail!
    cards = [
        {
            "article_id": "hash:blogthumb",
            "title": "Nvidia unveils Vera Rubin rack architecture for datacenter customers",
            "summary": "Short blurb.",
            "image": "https://cdn.blog.example/pic.jpg",
            "source": "RandomBlog",
            "access": "unknown",
            "relevance": "direct",
            "published": "2026-12-06",
            "published_at": "2026-12-06T11:30:00+00:00",
            "weight_total": 10.0,
            "tickers": [{"ticker": "NVDA", "scope": "holding", "weight_total": 10.0, "relevance": "direct"}],
        },
        {
            "article_id": "hash:reutersfull",
            "title": "Nvidia unveils Vera Rubin rack architecture for datacenter cloud customers",
            "summary": "Reuters detailed coverage of Nvidia's Vera Rubin rack rollout, expected shipment timelines, and power envelope improvements across enterprise partners.",
            "source": "Reuters",
            "access": "unknown",
            "relevance": "direct",
            "published": "2026-12-06",
            "published_at": "2026-12-06T11:00:00+00:00",
            "weight_total": 10.0,
            "tickers": [{"ticker": "NVDA", "scope": "holding", "weight_total": 10.0, "relevance": "direct"}],
        },
        {
            "article_id": "hash:unrelated",
            "title": "Federal Reserve officials weigh steady interest rates before winter meeting",
            "summary": "FOMC minutes release.",
            "source": "WSJ",
            "access": "known_subscriber",
            "relevance": "roundup",
            "published": "2026-12-06",
            "published_at": "2026-12-06T11:10:00+00:00",
            "weight_total": 10.0,
            "tickers": [{"ticker": "NVDA", "scope": "holding", "weight_total": 10.0, "relevance": "roundup"}],
        },
    ]
    clustered = cluster_news_cards(cards)
    assert len(clustered) == 2
    rubin = next(c for c in clustered if "Rubin" in c["title"])
    assert rubin["article_id"] == "hash:reutersfull"  # Reuters + complete summary beat BlogWithThumb!
    assert rubin["cluster_size"] == 2
    assert len(rubin["cluster_others"]) == 1 and rubin["cluster_others"][0]["source"] == "RandomBlog"
    # select_for_context deduplicates by cluster_id cleanly
    assert len(select_for_context(clustered + [cards[0]], 5)) == 2

    # Feed integration: hide_subscriber removes WSJ, keeps Reuters cluster, and mid-scroll growth stays frozen!
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": t0.isoformat(),
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:wsj01",
                        "title": "WSJ deep dive on chip export licensing rules",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T11:50:00+00:00",
                        "source": "WSJ",
                        "domain": "wsj.com",
                        "url": "https://finnhub.io/api/news?id=wsj01",
                        "relevance": "direct",
                    },
                    *[
                        {
                            "article_id": f"finnhub:open{i:02d}",
                            "title": f"NVDA open story #{i} unique topic keyword{i}",
                            "published": "2026-12-06",
                            "published_at": (t0 - timedelta(minutes=20 + i)).isoformat(),
                            "source": "Reuters",
                            "url": f"https://finnhub.io/api/news?id=open{i:02d}",
                            "relevance": "direct",
                        }
                        for i in range(6)
                    ],
                ],
            }
        ),
    )

    hidden = query_news_feed(store, hide_subscriber=True, limit=25, now_dt=t0)
    assert all(it["access"] != "known_subscriber" for it in hidden["items"])
    assert hidden["total_matching"] == 6

    p1 = query_news_feed(store, limit=3, now_dt=t0)
    assert len(p1["items"]) == 3
    # Add a 2nd pickup to open00 cluster mid-scroll -> Page 2 never duplicates or drops open01..open05!
    rec = load_news_record(store, "NVDA")
    rec["items"].append(
        {
            "article_id": "finnhub:pickup00",
            "title": "NVDA open story #0 unique topic keyword0 update",
            "published": "2026-12-06",
            "published_at": (t0 - timedelta(minutes=19)).isoformat(),
            "source": "CNBC",
            "url": "https://finnhub.io/api/news?id=pickup00",
            "relevance": "direct",
        }
    )
    store.write("research/news/NVDA.json", json.dumps(rec))
    p2 = query_news_feed(store, cursor=p1["next_cursor"], limit=5, now_dt=t0)
    p1_ids = {c["article_id"] for c in p1["items"]}
    p2_ids = {c["article_id"] for c in p2["items"]}
    assert not (p1_ids & p2_ids)
    assert p2["stale_generation"] is True
    assert len(p1_ids | p2_ids) == 7  # 1 WSJ + 6 open stories frozen at T0
