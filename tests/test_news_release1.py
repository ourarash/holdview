"""Release 1 tests: legacy migration, diversity, relevance, retention eviction, exact cross-ticker dedupe, scheduling & AI selection."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import threading

from holdview.imports import SCHEMAS, import_csv
from holdview.news import (
    _merge_news_items,
    all_news_view,
    classify_ticker_relevance,
    load_news,
    load_news_aliases,
    load_news_record,
    news_context_slice,
    refresh_news,
    sanitize_image_url,
    select_for_context,
)
from holdview.store import csv_text


def _seed_positions(store, entries):
    rows = [
        dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", sym, "stock", "10", str(price), "100"]))
        for sym, price in entries
    ]
    import_csv(store, {"kind": "positions", "content": csv_text(rows, SCHEMAS["positions"])})


def test_legacy_finnhub_cache_migrates_without_duplication_and_preserves_rich_fields(store, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_test_key")
    fh_url = "https://finnhub.io/api/news?id=8a6cab0978f2595d14742ea782b4c6f6e1b4b42391b683e77abfee75b05439f5"
    # Pre-Release-1 cache record: no article_id, no numeric id, rich summary & valid image.
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-05T10:00:00+00:00",
                "provider": "finnhub",
                "error": None,
                "items": [
                    {
                        "title": "Nvidia introduces next-gen interconnect",
                        "published": "2026-12-05",
                        "published_at": "2026-12-05T09:30:00+00:00",
                        "fetched_at": "2026-12-05T10:00:00+00:00",
                        "url": fh_url,
                        "source": "Yahoo",
                        "provider": "finnhub",
                        "summary": "Previously stored rich multi-sentence summary that sparse refreshes must keep.",
                        "image": "https://cdn.example.com/nvda-hero.jpg",
                    }
                ],
            }
        ),
    )

    def incoming_fetcher(url, headers=None):
        return json.dumps(
            [
                {
                    "id": 99887766,  # Numeric provider ID must NOT split identity vs cached ?id=8a6cab09...
                    "headline": "Nvidia introduces next-gen interconnect",
                    "summary": "",
                    "datetime": 1796463000,
                    "url": fh_url,
                    "source": "Yahoo",
                    "image": "https://s.yimg.com/rz/stage/p/yahoo_finance_en-US_h_p_finance_2.png",
                }
            ]
        ).encode("utf-8")

    refresh_news(store, ["NVDA"], fetcher=incoming_fetcher, now_dt=datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc))
    rec = load_news_record(store, "NVDA")
    assert len(rec["items"]) == 1
    item = rec["items"][0]
    assert item["article_id"] == "finnhub:8a6cab0978f2595d14742ea7"
    assert item["first_seen_at"] == "2026-12-05T10:00:00+00:00"
    assert "Previously stored rich multi-sentence summary" in item["summary"]
    assert item["image"] == "https://cdn.example.com/nvda-hero.jpg"


def test_full_finnhub_scan_interleaves_publishers_filters_placeholders_and_keeps_long_summaries(store, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_test_key")
    base_ts = int(datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc).timestamp())
    yahoo_placeholder = "https://s.yimg.com/rz/stage/p/yahoo_finance_en-US_h_p_finance_2.png"
    assert sanitize_image_url(yahoo_placeholder) == ""
    assert sanitize_image_url("https://cdn.benzinga.com/photo.jpg") == "https://cdn.benzinga.com/photo.jpg"

    long_summary = "Detailed datacenter Blackwell Ultra rollout notes. " * 22  # ~1,100 chars (< 1,500)
    rows = []
    # First 35 rows in payload are newer Yahoo rows carrying generic placeholder logos.
    for i in range(35):
        rows.append(
            {
                "id": 1000 + i,
                "headline": f"NVDA Yahoo syndicate headline {i}",
                "summary": "Short yahoo blurb",
                "datetime": base_ts - i * 60,
                "url": f"https://finnhub.io/api/news?id=y{i:015x}",
                "source": "Yahoo",
                "image": yahoo_placeholder,
            }
        )
    # Next 18 rows are Benzinga + SeekingAlpha + ChartMill with real photos & long summaries.
    for i in range(12):
        rows.append(
            {
                "id": 2000 + i,
                "headline": f"Nvidia (NVDA) expands foundry capacity #{i}",
                "summary": long_summary,
                "datetime": base_ts - (40 + i) * 60,
                "url": f"https://finnhub.io/api/news?id=b{i:015x}",
                "source": "Benzinga",
                "image": f"https://cdn.benzinga.com/nvda-{i}.jpg",
            }
        )
    for i in range(4):
        rows.append(
            {
                "id": 3000 + i,
                "headline": f"Nvidia Q4 margin analysis #{i}",
                "summary": "Deep dive analysis",
                "datetime": base_ts - (60 + i) * 60,
                "url": f"https://finnhub.io/api/news?id=s{i:015x}",
                "source": "SeekingAlpha",
                "image": f"https://static.seekingalpha.com/img-{i}.jpg",
            }
        )
    for i in range(4):
        rows.append(
            {
                "id": 4000 + i,
                "headline": f"NVDA technical breakout #{i}",
                "summary": "Chart overview",
                "datetime": base_ts - (70 + i) * 60,
                "url": f"https://finnhub.io/api/news?id=c{i:015x}",
                "source": "ChartMill",
            }
        )

    res = refresh_news(store, ["NVDA"], fetcher=lambda u, headers=None: json.dumps(rows).encode("utf-8"))
    assert res["updated"] == 1
    items = load_news_record(store, "NVDA")["items"]
    assert len(items) == 50
    sources = {it["source"] for it in items}
    assert {"Yahoo", "Benzinga", "SeekingAlpha", "ChartMill"} <= sources
    assert sum(1 for it in items if it["source"] == "Yahoo") < 35
    benzinga_item = next(it for it in items if it["source"] == "Benzinga")
    assert benzinga_item["image"].startswith("https://cdn.benzinga.com/")
    assert len(benzinga_item["summary"]) > 800
    assert all("image" not in it for it in items if it["source"] == "Yahoo")


def test_relevance_classifier_name_only_multi_stock_roundup_aliases_and_etf(store):
    known = {"NVDA", "AMD", "AVGO", "INTC", "ARM", "ON", "F", "ALL", "IT", "GAP"}
    # Name-only without ticker -> direct
    assert classify_ticker_relevance("NVDA", "Nvidia introduces new GPU architecture", company_name="NVIDIA CORP", aliases=["nvidia"], known_tickers=known) == "direct"
    # Multi-stock listicle with both name and ticker -> roundup
    assert classify_ticker_relevance("NVDA", "Why NVDA (Nvidia), AMD, AVGO, and 4 Other Chip Stocks Moved", company_name="NVIDIA CORP", aliases=["nvidia"], known_tickers=known) == "roundup"
    # Comma-separated 3+ ticker wrap -> roundup even without "other stocks" text
    assert classify_ticker_relevance("NVDA", "NVDA, AMD, and AVGO lead semiconductor gains", company_name="NVIDIA CORP", aliases=["nvidia"], known_tickers=known) == "roundup"
    # Ambiguous 1-3 letter words must not false-positive
    assert classify_ticker_relevance("ARM", "Why retailers arm staff with handheld scanners", company_name="ARM HOLDINGS PLC", aliases=["arm holdings"], known_tickers=known) == "roundup"
    assert classify_ticker_relevance("ARM", "Arm Holdings unveils next-gen data center core", company_name="ARM HOLDINGS PLC", aliases=["arm holdings"], known_tickers=known) == "direct"
    assert classify_ticker_relevance("IT", "Tech teams say it cuts costs on all projects", company_name="GARTNER INC", aliases=["gartner"], known_tickers=known) == "roundup"
    assert classify_ticker_relevance("ON", "Market focus on consumer trends", company_name="ON SEMICONDUCTOR CORP", aliases=["onsemi"], known_tickers=known) == "roundup"
    assert classify_ticker_relevance("ON", "$ON beats quarterly wafer margin guidance", company_name="ON SEMICONDUCTOR CORP", aliases=["onsemi"], known_tickers=known) == "direct"
    # ETF skips direct/roundup classification
    assert classify_ticker_relevance("VTI", "VTI tracks total US market", asset_type="etf", known_tickers=known) is None

    # Editable per-ticker _aliases.json override
    store.write("research/news/_aliases.json", json.dumps({"XYZ": ["Project Helios"]}))
    aliases = load_news_aliases(store)
    assert classify_ticker_relevance("XYZ", "Project Helios expands European manufacturing", aliases=aliases.get("XYZ", ()), known_tickers=known) == "direct"


def test_retention_30d_500_cap_evicts_roundup_before_direct_and_protects_saved():
    ref_dt = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    now_iso = ref_dt.isoformat()
    saved_ids = {"finnhub:savedold"}
    items = [
        # Older than 30 days but saved -> must survive
        {
            "article_id": "finnhub:savedold",
            "title": "Saved thesis cornerstone catalyst",
            "published": "2026-10-15",
            "published_at": "2026-10-15T12:00:00+00:00",
            "url": "https://finnhub.io/api/news?id=savedold",
            "source": "Benzinga",
            "provider": "finnhub",
            "relevance": "roundup",
        },
        # Older than 30 days and unsaved -> must age out
        {
            "article_id": "finnhub:expired01",
            "title": "Stale 40-day old headline",
            "published": "2026-10-25",
            "published_at": "2026-10-25T12:00:00+00:00",
            "url": "https://finnhub.io/api/news?id=expired01",
            "source": "Yahoo",
            "provider": "finnhub",
            "relevance": "direct",
        },
    ]
    # Add 30 direct + 490 roundup within 30 days = 521 total candidates (> 500 ceiling)
    for i in range(30):
        dt = (ref_dt - timedelta(days=20, minutes=i)).isoformat()
        items.append(
            {
                "article_id": f"finnhub:direct{i:03d}",
                "title": f"Direct catalyst {i}",
                "published": dt[:10],
                "published_at": dt,
                "url": f"https://finnhub.io/api/news?id=direct{i:03d}",
                "source": "Reuters",
                "provider": "finnhub",
                "relevance": "direct",
            }
        )
    for i in range(490):
        dt = (ref_dt - timedelta(days=1, minutes=i)).isoformat()
        items.append(
            {
                "article_id": f"finnhub:roundup{i:03d}",
                "title": f"Roundup blurb {i}",
                "published": dt[:10],
                "published_at": dt,
                "url": f"https://finnhub.io/api/news?id=roundup{i:03d}",
                "source": "Yahoo",
                "provider": "finnhub",
                "relevance": "roundup",
            }
        )

    retained = _merge_news_items([], items, now_iso=now_iso, reference_dt=ref_dt, max_items=500, saved_ids=saved_ids)
    kept_ids = {r["article_id"] for r in retained}
    assert len(retained) == 500
    assert "finnhub:savedold" in kept_ids
    assert "finnhub:expired01" not in kept_ids
    assert all(f"finnhub:direct{i:03d}" in kept_ids for i in range(30))
    # Oldest roundups (highest minute offset = oldest timestamp) were evicted to fit 500.
    assert "finnhub:roundup489" not in kept_ids


def test_exact_cross_ticker_dedupe_and_state_file_exclusion(store):
    _seed_positions(store, [("NVDA", 150), ("AMD", 100)])
    shared_url = "https://finnhub.io/api/news?id=shareddeadbeef01"
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T10:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "title": "Nvidia leads datacenter AI share while AMD competes",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "url": shared_url,
                        "source": "Benzinga",
                        "provider": "finnhub",
                        "relevance": "direct",
                    }
                ],
            }
        ),
    )
    store.write(
        "research/news/AMD.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T10:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "title": "Nvidia leads datacenter AI share while AMD competes",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "url": shared_url,
                        "source": "Benzinga",
                        "provider": "finnhub",
                        "relevance": "roundup",
                    }
                ],
            }
        ),
    )
    # Internal state/reference files that must NEVER appear as fake tickers in all_news_view.
    store.write("research/news/_aliases.json", json.dumps({"NVDA": ["nvidia"]}))
    store.write("research/news/_provider_state.json", json.dumps({"providers": {}, "tickers": {}}))
    store.write("research/news/_seen.json", json.dumps({"seen": ["finnhub:shareddeadbeef01"]}))
    store.write("research/news/saved.json", json.dumps({"items": [{"title": "Saved item", "article_id": "finnhub:shareddeadbeef01"}]}))
    store.write("research/news/articles/abc.json", json.dumps({"title": "Extracted body"}))

    view = all_news_view(store)
    assert len(view["items"]) == 1
    card = view["items"][0]
    assert card["ticker"] == "NVDA"
    assert [t["ticker"] for t in card["tickers"]] == ["NVDA", "AMD"]
    assert card["tickers"][0]["relevance"] == "direct"
    assert card["tickers"][1]["relevance"] == "roundup"
    ticker_names = {t["ticker"] for t in view["tickers"]}
    assert ticker_names == {"NVDA", "AMD"}


def test_overdue_first_scheduler_40_plus_holdings_and_provider_backoff(store, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_key")
    tickers = [f"STK{i:02d}" for i in range(42)]
    _seed_positions(store, [(sym, 1000 - idx * 10) for idx, sym in enumerate(tickers)])

    t0 = datetime(2026, 12, 6, 8, 0, tzinfo=timezone.utc)
    seen_finnhub_calls = []
    seen_rss_calls = []

    def cycle1_fetcher(url, headers=None):
        if "finnhub.io" in url:
            seen_finnhub_calls.append(url)
            if len(seen_finnhub_calls) == 21:
                from holdview.news import RateLimitError
                raise RateLimitError("HTTP 429")
            return json.dumps([{"id": len(seen_finnhub_calls), "headline": "Headline", "datetime": int(t0.timestamp()), "url": f"https://finnhub.io/api/news?id=a{len(seen_finnhub_calls):010d}", "source": "Benzinga"}]).encode("utf-8")
        if "feeds.finance.yahoo.com" in url:
            seen_rss_calls.append(url)
            sym = url.split("s=")[1].split("&")[0]
            return (
                b'<?xml version="1.0"?><rss version="2.0"><channel>'
                b"<item><title>RSS fallback update</title><link>https://example.com/" + sym.encode() + b"</link>"
                b"<pubDate>Sun, 06 Dec 2026 08:00:00 +0000</pubDate></item></channel></rss>"
            )
        raise AssertionError(f"Unexpected URL {url}")

    # Cycle 1: Finnhub hits HTTP 429 on #21; Finnhub stops while RSS immediately continues for #21..#42!
    r1 = refresh_news(store, fetcher=cycle1_fetcher, now_dt=t0)
    assert r1["coverage"]["total"] == 42
    assert len(seen_finnhub_calls) == 21
    assert len(seen_rss_calls) == 22
    assert r1["coverage"]["succeeded"] == 42
    assert r1["coverage"]["deferred"] == 0

    # Cycle 2 (5 min later, while Finnhub is still in 15-min next_retry_at backoff):
    # Finnhub must receive 0 calls; RSS handles stale/overdue tickers directly!
    t1 = t0 + timedelta(minutes=5)
    cycle2_tickers = []

    def cycle2_fetcher(url, headers=None):
        assert "finnhub.io" not in url, "Finnhub must stay paused during backoff"
        sym = url.split("s=")[1].split("&")[0]
        cycle2_tickers.append(sym)
        return (
            b'<?xml version="1.0"?><rss version="2.0"><channel>'
            b"<item><title>RSS update</title><link>https://example.com/" + sym.encode() + b"</link>"
            b"<pubDate>Sun, 06 Dec 2026 08:04:00 +0000</pubDate></item></channel></rss>"
        )

    r2 = refresh_news(store, fetcher=cycle2_fetcher, max_age_seconds=3600, now_dt=t1)
    assert r2["coverage"]["succeeded"] == 42
    assert r2["coverage"]["failed"] == 0
    assert r2["coverage"]["deferred"] == 0
    assert len(cycle2_tickers) == 0  # All 42 succeeded in Cycle 1 and remain fresh (<3600s).

    # Also verify that if ALL configured providers hit 429, remaining tickers are deferred cleanly.
    store2_tickers = [f"DEF{i:02d}" for i in range(5)]
    _seed_positions(store, [(sym, 1000 - idx * 10) for idx, sym in enumerate(store2_tickers)])

    def all_429_fetcher(url, headers=None):
        from holdview.news import RateLimitError
        raise RateLimitError("HTTP 429")

    r3 = refresh_news(store, store2_tickers, fetcher=all_429_fetcher, now_dt=t0 + timedelta(minutes=25))
    assert r3["coverage"]["failed"] == 1
    assert r3["coverage"]["deferred"] == 4


def test_select_for_context_prioritizes_direct_within_4kb_and_reload_merge_lock(store):
    base_ts = "2026-12-06T"
    items = [
        {
            "article_id": "hash:r1",
            "title": "Broad market roundup newer than direct",
            "published": "2026-12-06",
            "published_at": f"{base_ts}12:00:00+00:00",
            "url": "https://example.com/r1",
            "source": "Yahoo",
            "relevance": "roundup",
        },
        {
            "article_id": "hash:d1",
            "title": "NVDA announces supply expansion",
            "published": "2026-12-06",
            "published_at": f"{base_ts}10:00:00+00:00",
            "url": "https://example.com/d1",
            "source": "Reuters",
            "relevance": "direct",
            "summary": "Detailed supply note " * 40,
        },
    ]
    selected = select_for_context(items, 2)
    assert selected[0]["article_id"] == "hash:d1"
    slice_out = news_context_slice(selected, max_bytes=4000)
    assert len(json.dumps(slice_out).encode("utf-8")) <= 4000

    # Concurrent refreshes under lock preserve updates cleanly.
    store.put_rows("watchlist.csv", [{"ticker": "NVDA"}])
    errors = []

    def worker(tag):
        try:
            refresh_news(
                store,
                ["NVDA"],
                fetcher=lambda u, h=None: (
                    f'<?xml version="1.0"?><rss version="2.0"><channel>'
                    f"<item><title>Thread {tag} headline</title><link>https://example.com/{tag}</link>"
                    f"<pubDate>Sun, 06 Dec 2026 09:00:00 +0000</pubDate></item></channel></rss>"
                ).encode("utf-8"),
            )
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=("A",)), threading.Thread(target=worker, args=("B",))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    titles = {it["title"] for it in load_news(store, "NVDA", limit=10)}
    assert {"Thread A headline", "Thread B headline"} <= titles
