"""Release 4 tests: News around this move correlation, sanitized Reader extraction, paywall/SSRF stops & full_text citations."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import socket

import pytest

from holdview.imports import SCHEMAS, import_csv
from holdview.news_feed import compute_move_catalysts, save_news_citation, saved_news_citations, saved_news_context_slice
from holdview.news_net import SSRFBlockedError
from holdview.news_reader import GATED_NOTICE, extract_readable_article, read_article_content
from holdview.portfolio_briefing import home_radar
from holdview.store import csv_text


def _seed_nvda_bars(store, *, last_pct_move=-5.4):
    import_csv(
        store,
        {
            "kind": "positions",
            "content": csv_text(
                [dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", "NVDA", "stock", "100", str(round(100 * (1 + last_pct_move / 100.0), 2)), "8000"]))],
                SCHEMAS["positions"],
            ),
        },
    )
    start = datetime(2026, 11, 2, tzinfo=timezone.utc).date()
    bars = []
    price = 100.0
    d = start
    while len(bars) < 24:
        if d.weekday() < 5:
            # Gentle alternating ~0.5% moves to keep baseline volatility ~1.0%.
            price = round(price * (1.004 if len(bars) % 2 == 0 else 0.996), 2)
            bars.append({"date": d.isoformat(), "open": str(price), "high": str(round(price * 1.006, 2)), "low": str(round(price * 0.994, 2)), "close": str(price), "volume": "1000000", "adjusted_close": str(price)})
        d += timedelta(days=1)
    jump_close = round(price * (1.0 + last_pct_move / 100.0), 2)
    bars.append({"date": "2026-12-06", "open": str(price), "high": str(price), "low": str(jump_close), "close": str(jump_close), "volume": "3000000", "adjusted_close": str(jump_close)})
    import_csv(store, {"kind": "prices", "ticker": "NVDA", "content": csv_text(bars, SCHEMAS["prices"])})


def test_compute_move_catalysts_pairs_unusual_move_with_direct_session_news(store):
    _seed_nvda_bars(store, last_pct_move=-5.4)
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T12:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:dir_today",
                        "title": "Nvidia delays rack shipment timeline by two weeks",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T10:30:00+00:00",
                        "url": "https://finnhub.io/api/news?id=dir_today",
                        "source": "Reuters",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:roundup_today",
                        "title": "Top 5 chip stocks to watch this week",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T11:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=roundup_today",
                        "source": "Yahoo",
                        "relevance": "roundup",
                    },
                    {
                        "article_id": "finnhub:old_dir",
                        "title": "Nvidia Q3 earnings beat estimates",
                        "published": "2026-11-28",
                        "published_at": "2026-11-28T21:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=old_dir",
                        "source": "Benzinga",
                        "relevance": "direct",
                    },
                ],
            }
        ),
    )

    catalysts = compute_move_catalysts(store)
    assert len(catalysts) == 1
    mc = catalysts[0]
    assert mc["ticker"] == "NVDA"
    assert mc["move_pct"] == pytest.approx(-5.4, abs=0.2)
    assert "\u22125.4% today \u2014 News around this move:" in mc["label"]
    assert [it["article_id"] for it in mc["items"]] == ["finnhub:dir_today"]

    radar = home_radar(store)
    assert len(radar["move_context"]) == 1
    assert radar["move_context"][0]["ticker"] == "NVDA"


def test_reader_extracts_sanitized_article_caches_and_saves_full_text(store):
    import_csv(
        store,
        {
            "kind": "positions",
            "content": csv_text([dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", "NVDA", "stock", "10", "150", "1000"]))], SCHEMAS["positions"]),
        },
    )
    aid = "finnhub:openart01"
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T10:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": aid,
                        "title": "Nvidia announces next-gen networking fabric",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "url": "https://example.com/articles/nvda-fabric",
                        "source": "Reuters",
                        "relevance": "direct",
                    }
                ],
            }
        ),
    )

    sample_html = (
        b"<html><head><title>Ignored Nav - Reuters</title><script>evil()</script></head>"
        b"<body><nav>Sign in Subscribe Home Markets</nav>"
        b'<div class="cookie-consent">Accept all cookies now</div>'
        b"<aside>Sponsored ads banner</aside>"
        b"<article><h1>Nvidia announces next-gen networking fabric</h1>"
        b"<p>Nvidia outlined a 1.6 terabit per second interconnect designed for ultra-dense AI training clusters arriving in early fiscal cycles. "
        b"Customers across cloud providers validated multi-rack latency reductions during preliminary deployment trials.</p>"
        b"<p>Management noted gross margins remain well supported by custom silicon integration and full-stack software demand across inference workloads.</p>"
        b"</article><footer>Copyright footer navigation</footer></body></html>"
    )

    calls = []

    def ok_fetcher(url):
        calls.append(url)
        return {"status": 200, "final_url": url, "domain": "example.com", "headers": {"content-type": "text/html; charset=utf-8"}, "body": sample_html}

    res1 = read_article_content(store, aid, fetcher=ok_fetcher)
    assert res1["ok"] is True
    assert res1["gated"] is False
    assert "1.6 terabit" in res1["text"]
    assert "<script" not in res1["html"] and "Accept all cookies" not in res1["text"] and "Sign in Subscribe" not in res1["text"]
    assert res1["cached"] is False
    assert res1["path"] == "research/news/articles/finnhub_openart01.md"
    assert res1["hash"]
    assert store.path(res1["path"]).is_file()
    assert len(calls) == 1

    # Cached articles expose attachable Markdown without cluttering the workspace file library.
    assert all(not f["path"].startswith("research/news/articles/") for f in store.files())
    from holdview.research import attach_context
    attached, = attach_context(store, [{"path": res1["path"], "hash": res1["hash"]}])
    assert "1.6 terabit" in attached["text"]
    assert attached["name"] == "Nvidia announces next-gen networking fabric"
    assert attached["ticker"] == "NVDA"
    assert attached["kind"] == "news_article"
    assert attached["source"] == "Reuters"
    assert attached["source_url"] == "https://example.com/articles/nvda-fabric"
    assert attached["untrusted_quoted_evidence"] is True

    # Removing only the .md copy simulates a pre-existing .json cache; reading from cache regenerates .md.
    store.path(res1["path"]).unlink()

    # Second call uses disk cache inside research/news/articles/ without re-fetching.
    res2 = read_article_content(store, aid, fetcher=ok_fetcher)
    assert res2["cached"] is True and len(calls) == 1
    assert res2["path"] == res1["path"] and res2["hash"] == res1["hash"]
    assert store.path(res2["path"]).is_file()

    saved = save_news_citation(store, {"article_id": aid, "evidence_kind": "full_text"})
    assert saved["item"]["evidence_kind"] == "full_text"
    assert "1.6 terabit" in saved["item"]["full_text"]
    ctx_slice = saved_news_context_slice(store, ticker="NVDA")
    assert ctx_slice[0]["evidence_kind"] == "full_text"
    assert "1.6 terabit" in ctx_slice[0]["full_text"]


def test_reader_enforces_paywall_antibot_short_teaser_and_ssrf_guards(store):
    # Reject unknown article IDs cleanly.
    with pytest.raises(ValueError):
        read_article_content(store, "finnhub:does_not_exist")

    # Seed blocked internal target & multiple gated cases.
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T10:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {"article_id": "finnhub:ssrf01", "title": "SSRF attempt", "published": "2026-12-06", "url": "https://private.internal.example/secret", "source": "Test"},
                    {"article_id": "finnhub:http403", "title": "Gated WSJ", "published": "2026-12-06", "url": "https://www.wsj.com/story", "source": "WSJ"},
                    {"article_id": "finnhub:http429", "title": "Throttled", "published": "2026-12-06", "url": "https://example.com/429", "source": "News"},
                    {"article_id": "finnhub:captcha", "title": "Captcha page", "published": "2026-12-06", "url": "https://example.com/cap", "source": "News"},
                    {"article_id": "finnhub:teaser", "title": "Short teaser", "published": "2026-12-06", "url": "https://example.com/tea", "source": "News"},
                ],
            }
        ),
    )

    with pytest.raises(SSRFBlockedError):
        read_article_content(
            store,
            "finnhub:ssrf01",
            resolver=lambda host, port, *_: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))],
        )

    r403 = read_article_content(store, "finnhub:http403", fetcher=lambda u: {"status": 403, "final_url": u, "body": b"Forbidden"})
    assert r403["ok"] is False and r403["gated"] is True and r403["message"] == GATED_NOTICE

    r429 = read_article_content(store, "finnhub:http429", fetcher=lambda u: {"status": 429, "final_url": u, "body": b"Too Many Requests"})
    assert r429["ok"] is False and r429["gated"] is True

    rcap = extract_readable_article(b'<html><body><div class="cf-turnstile">Verify you are human</div><p>' + b"word " * 100 + b"</p></body></html>")
    assert rcap["ok"] is False and rcap["gated"] is True

    rtease = extract_readable_article(b"<html><body><article><p>Subscribe to continue reading this exclusive article.</p></article></body></html>")
    assert rtease["ok"] is False and rtease["gated"] is True

    # Paywall detection applies regardless of prose length (>600 chars with paywall marker is still gated).
    long_paywall = ("Detailed semiconductor preview paragraph. " * 25) + "Subscribe to continue reading this exclusive story."
    rlong_wall = extract_readable_article(f"<html><body><article><p>{long_paywall}</p></article></body></html>".encode("utf-8"))
    assert len(long_paywall) > 600
    assert rlong_wall["ok"] is False and rlong_wall["gated"] is True

    # Paywall overlays must be detected BEFORE noise-stripping removes <div class="paywall"> containers.
    teaser_body = "Semiconductor supply chain update on foundry packaging capacity expanding across key hyperscale partners this year. " * 3
    overlay_html = (
        f"<html><body><article><p>{teaser_body}</p>"
        f'<div class="paywall-container"><h2>Subscribe to continue reading</h2><p>Already a subscriber? Sign in</p></div>'
        f"</article></body></html>"
    ).encode("utf-8")
    r_overlay = extract_readable_article(overlay_html)
    assert r_overlay["ok"] is False and r_overlay["gated"] is True

    # Script/template literals mentioning paywall phrases and empty #paywall mounts do NOT false-trigger.
    open_with_script = (
        f'<html><body><script>window.__MSG__ = "Subscribe to continue reading";</script>'
        f'<article><p>{teaser_body}</p></article><div id="paywall"></div></body></html>'
    ).encode("utf-8")
    assert extract_readable_article(open_with_script)["ok"] is True


def test_review_fixes_cgnat_rate_limit_fallback_source_cluster_direct_scope_and_since(store, monkeypatch):
    from holdview.news import RateLimitError, load_news_record, refresh_news
    from holdview.news_feed import mark_news_visit, query_news_feed
    from holdview.news_net import safe_fetch

    # P1: Non-global CGNAT (100.64.0.0/10), benchmarking (198.18.0.0/15), and IPv4-mapped non-global targets are blocked.
    for bad_url in (
        "http://100.64.0.1/status",
        "http://198.18.0.5/metrics",
        "http://[::ffff:100.64.0.1]/admin",
    ):
        with pytest.raises(SSRFBlockedError):
            safe_fetch(bad_url)

    # P1: Rate limit on Finnhub continues to FMP and RSS for the same ticker and remaining tickers.
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_key")
    monkeypatch.setenv("FMP_API_KEY", "fmp_key")
    import_csv(
        store,
        {
            "kind": "positions",
            "content": csv_text(
                [
                    dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", "NVDA", "stock", "10", "150", "1000"])),
                    dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", "AMD", "stock", "10", "120", "800"])),
                ],
                SCHEMAS["positions"],
            ),
        },
    )
    t0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    fh_calls = []

    def finnhub_429_fetcher(url, headers=None):
        if "finnhub.io" in url:
            fh_calls.append(url)
            raise RateLimitError("Finnhub 429")
        if "financialmodelingprep.com" in url:
            sym = "NVDA" if "NVDA" in url else "AMD"
            return json.dumps([{"id": f"fmp_{sym}", "title": f"{sym} FMP backup headline", "publishedDate": "2026-12-06 11:45:00", "url": f"https://example.com/{sym}", "site": "FMP"}]).encode()
        raise AssertionError(f"Unexpected fallback call {url}")

    r = refresh_news(store, ["NVDA", "AMD"], fetcher=finnhub_429_fetcher, include_google_rss=False, now_dt=t0)
    assert len(fh_calls) == 1  # Finnhub attempted once on NVDA, skipped on AMD!
    assert r["updated"] == 2
    assert r["coverage"]["succeeded"] == 2 and r["coverage"]["deferred"] == 0
    assert load_news_record(store, "AMD")["items"][0]["provider"] == "fmp"

    # P2: Preserve source filtering through clustering + selected-ticker direct_only + visit cutoff (since).
    visit_prev = "2026-12-06T10:00:00+00:00"
    mark_news_visit(store, visit_at=visit_prev)
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T11:30:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:rep01",
                        "title": "Nvidia unveils Vera Rubin datacenter chip platform today",
                        "summary": "Reuters detailed summary spanning custom interconnect and datacenter delivery timelines for cloud partners.",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T11:00:00+00:00",
                        "first_seen_at": "2026-12-06T11:05:00+00:00",
                        "source": "Reuters",
                        "url": "https://www.reuters.com/nvda-rubin",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:pickup01",
                        "title": "Nvidia unveils Vera Rubin datacenter chip platform update",
                        "summary": "Short pickup",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T11:10:00+00:00",
                        "first_seen_at": "2026-12-06T11:15:00+00:00",
                        "source": "RandomBlog",
                        "url": "https://blog.example.com/nvda-rubin",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:shared01",
                        "title": "NVDA extends datacenter GPU lead over rivals",
                        "summary": "Nvidia builds software lead while AMD competes.",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "first_seen_at": "2026-12-06T09:05:00+00:00",
                        "source": "Benzinga",
                        "url": "https://finnhub.io/api/news?id=shared01",
                        "relevance": "direct",
                    },
                ],
            }
        ),
    )
    store.write(
        "research/news/AMD.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T11:30:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:shared01",
                        "title": "NVDA extends datacenter GPU lead over rivals",
                        "summary": "Nvidia builds software lead while AMD competes.",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "first_seen_at": "2026-12-06T09:05:00+00:00",
                        "source": "Benzinga",
                        "url": "https://finnhub.io/api/news?id=shared01",
                        "relevance": "roundup",
                    }
                ],
            }
        ),
    )

    unfiltered = query_news_feed(store, now_dt=t0)
    src_facet = {s["source"]: s["count"] for s in unfiltered["facets"]["sources"]}
    assert src_facet.get("RandomBlog") == 1
    assert src_facet.get("Reuters") == 1

    blog_only = query_news_feed(store, source="RandomBlog", now_dt=t0)
    assert blog_only["total_matching"] == 1
    assert blog_only["items"][0]["source"] == "RandomBlog"

    amd_direct = query_news_feed(store, scope="AMD", direct_only=True, now_dt=t0)
    assert amd_direct["total_matching"] == 0
    nvda_direct = query_news_feed(store, scope="NVDA", direct_only=True, now_dt=t0)
    assert nvda_direct["total_matching"] == 2
    direct_tickers = {t["ticker"]: t["count"] for t in query_news_feed(store, direct_only=True, now_dt=t0)["facets"]["tickers"]}
    assert "AMD" not in direct_tickers

    # Save citation lookup by article ID must succeed even when the article is a non-winner member of a cluster.
    saved_sib = save_news_citation(store, "finnhub:pickup01")
    assert saved_sib["item"]["article_id"] == "finnhub:pickup01"
    assert saved_sib["item"]["source"] == "RandomBlog"

    # Page 1 without explicit `since` and Page 2 with `since=page1.last_visit_at` share one snapshot fingerprint.
    p1 = query_news_feed(store, limit=1, now_dt=t0)
    assert p1["has_more"] is True
    assert p1["last_visit_at"] == visit_prev

    # Advance visit watermark on disk, then confirm since preserves the pre-visit cutoff AND snapshot continuity.
    mark_news_visit(store, visit_at="2026-12-06T12:00:00+00:00")
    p2 = query_news_feed(store, cursor=p1["next_cursor"], since=p1["last_visit_at"], limit=2, now_dt=t0)
    assert p2["expired"] is False
    assert p2["filter_fingerprint"] == p1["filter_fingerprint"]
    assert p2["items"][0]["article_id"] != p1["items"][0]["article_id"]

    after_visit_default = query_news_feed(store, new_only=True, now_dt=t0)
    assert after_visit_default["total_matching"] == 0
    preserved = query_news_feed(store, new_only=True, since=visit_prev, now_dt=t0)
    assert preserved["total_matching"] == 1
    assert preserved["items"][0]["is_new"] is True
