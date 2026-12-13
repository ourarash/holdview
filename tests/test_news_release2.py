"""Release 2 tests: snapshot pagination, self-excluding facets, SEC interleaving, additive ranking, _seen.json & saved.json citations."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json

from holdview.imports import SCHEMAS, import_csv
from holdview.news import refresh_news
from holdview.news_feed import (
    bump_news_generation,
    clear_snapshot_cache,
    compute_relevance_score,
    mark_news_seen,
    mark_news_visit,
    prune_seen_ids,
    query_news_feed,
    save_news_citation,
    saved_news_citations,
    unsave_news_citation,
)
from holdview.portfolio_briefing import compact_portfolio_pack, home_radar
from holdview.store import csv_text
from holdview.web_sources import saved_web_sources
from holdview.workflows import Jobs


def _seed_stocks(store, entries):
    rows = [
        dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", "2026-12-06", sym, "stock", "10", str(price), "100"]))
        for sym, price in entries
    ]
    import_csv(store, {"kind": "positions", "content": csv_text(rows, SCHEMAS["positions"])})


def test_materialized_snapshot_pagination_stable_across_refresh_and_restart(store, monkeypatch):
    _seed_stocks(store, [("NVDA", 150)])
    base = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    items = [
        {
            "article_id": f"finnhub:art{i:03d}",
            "title": f"NVDA datacenter milestone #{i}",
            "published": (base - timedelta(hours=i)).date().isoformat(),
            "published_at": (base - timedelta(hours=i)).isoformat(),
            "fetched_at": base.isoformat(),
            "first_seen_at": base.isoformat(),
            "url": f"https://finnhub.io/api/news?id=art{i:03d}",
            "source": "Benzinga" if i % 2 == 0 else "Reuters",
            "provider": "finnhub",
            "relevance": "direct",
        }
        for i in range(35)
    ]
    store.write("research/news/NVDA.json", json.dumps({"fetched_at": base.isoformat(), "provider": "finnhub", "items": items}))

    p1 = query_news_feed(store, sort="relevant", limit=25, now_dt=base)
    assert len(p1["items"]) == 25
    assert p1["total_matching"] == 35
    assert p1["has_more"] is True
    assert p1["stale_generation"] is False
    p1_ids = [it["article_id"] for it in p1["items"]]

    # Simulate mid-scroll cache mutation (prune old items on disk + add a breaking story + bump generation + mark seen).
    mutated = items[:10] + [
        {
            "article_id": "finnhub:breaking01",
            "title": "NVDA announces surprise new accelerator mid-scroll",
            "published": "2026-12-06",
            "published_at": (base + timedelta(minutes=5)).isoformat(),
            "fetched_at": (base + timedelta(minutes=5)).isoformat(),
            "first_seen_at": (base + timedelta(minutes=5)).isoformat(),
            "url": "https://finnhub.io/api/news?id=breaking01",
            "source": "Reuters",
            "provider": "finnhub",
            "relevance": "direct",
        }
    ]
    store.write("research/news/NVDA.json", json.dumps({"fetched_at": (base + timedelta(minutes=5)).isoformat(), "provider": "finnhub", "items": mutated}))
    mark_news_seen(store, [p1_ids[0]])
    bump_news_generation(store)

    # Page 2 must serve the remaining 10 materialized items with zero drops/duplicates AND flag stale_generation!
    p2 = query_news_feed(store, sort="relevant", cursor=p1["next_cursor"], limit=25, now_dt=base)
    p2_ids = [it["article_id"] for it in p2["items"]]
    assert len(p2_ids) == 10
    assert not (set(p1_ids) & set(p2_ids))
    assert set(p1_ids + p2_ids) == {f"finnhub:art{i:03d}" for i in range(35)}
    assert p2["stale_generation"] is True
    assert p2["has_more"] is False

    # Restart / cache clear returns expired=True and cleanly resets to latest Page 1.
    clear_snapshot_cache(store)
    p_after_restart = query_news_feed(store, sort="relevant", cursor=p1["next_cursor"], limit=25, now_dt=base)
    assert p_after_restart["expired"] is True
    assert p_after_restart["total_matching"] == 11
    assert p_after_restart["items"][0]["article_id"] == "finnhub:breaking01"


def test_self_excluding_facets_and_sec_inline_filings(store):
    _seed_stocks(store, [("NVDA", 150), ("AMD", 100)])
    base = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": base.isoformat(),
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:bz1",
                        "title": "NVDA unveils Rubin rack",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T11:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=bz1",
                        "source": "Benzinga",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:rt1",
                        "title": "Top 5 chip stocks to watch",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T10:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=rt1",
                        "source": "Reuters",
                        "relevance": "roundup",
                    },
                ],
            }
        ),
    )
    store.put_rows(
        "filings/events.csv",
        [{"ticker": "AMD", "date": "2026-12-06", "form": "8-K", "accession": "0001-26-88", "url": "https://www.sec.gov/8k", "first_seen": "2026-12-06"}],
    )

    # Filtering by source=Benzinga leaves Reuters and SEC EDGAR counts intact in facets.sources!
    res = query_news_feed(store, source="Benzinga", limit=25, now_dt=base)
    assert len(res["items"]) == 1
    assert res["items"][0]["source"] == "Benzinga"
    facet_src = {s["source"]: s["count"] for s in res["facets"]["sources"]}
    assert facet_src == {"Benzinga": 1, "Reuters": 1, "SEC EDGAR": 1}

    # scope=sec isolates inline filings cleanly.
    sec_only = query_news_feed(store, scope="sec", limit=25, now_dt=base)
    assert len(sec_only["items"]) == 1
    assert sec_only["items"][0]["article_id"] == "sec:0001-26-88"
    assert sec_only["items"][0]["topic"] == "filing"

    # direct_only keeps direct stories & filings, excluding roundup.
    direct = query_news_feed(store, direct_only=True, limit=25, now_dt=base)
    assert {it["article_id"] for it in direct["items"]} == {"finnhub:bz1", "sec:0001-26-88"}


def test_additive_ranking_floors_macro_and_read_items():
    ref = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
    macro_card = {
        "ticker": "MACRO",
        "weight_total": 0.0,
        "published_at": "2026-12-06T11:00:00+00:00",
        "source": "Federal Reserve RSS",
        "topic": "rates",
        "is_unread": False,
    }
    read_roundup = {
        "ticker": "NVDA",
        "weight_total": 8.0,
        "relevance": "roundup",
        "published_at": "2026-12-06T11:00:00+00:00",
        "source": "Yahoo",
        "is_unread": False,
    }
    unread_direct = {
        "ticker": "NVDA",
        "weight_total": 8.0,
        "relevance": "direct",
        "published_at": "2026-12-06T09:00:00+00:00",
        "source": "Benzinga",
        "is_unread": True,
    }
    assert compute_relevance_score(macro_card, ref_dt=ref) > 1.0
    assert compute_relevance_score(read_roundup, ref_dt=ref) > 1.0
    assert compute_relevance_score(unread_direct, ref_dt=ref) > compute_relevance_score(read_roundup, ref_dt=ref)


def test_late_arriving_new_since_visit_vs_unread_and_seen_pruning(store, monkeypatch):
    # "What changed" keeps 3 days of news; pin today so the dated fixtures stay inside it.
    monkeypatch.setattr(store, "today", lambda: date(2026, 12, 6))
    _seed_stocks(store, [("NVDA", 150)])
    visit = "2026-12-06T10:00:00+00:00"
    mark_news_visit(store, visit_at=visit)

    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T11:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    # Late-arriving item: older published date (Dec 5), but ingested after visit (11:00).
                    {
                        "article_id": "finnhub:late01",
                        "title": "Late arriving Dec 5 story",
                        "published": "2026-12-05",
                        "published_at": "2026-12-05T15:00:00+00:00",
                        "first_seen_at": "2026-12-06T11:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=late01",
                        "source": "Reuters",
                        "relevance": "direct",
                    },
                    # Earlier story seen before visit, unread.
                    {
                        "article_id": "finnhub:early_unread",
                        "title": "Earlier unread story",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T08:00:00+00:00",
                        "first_seen_at": "2026-12-06T08:30:00+00:00",
                        "url": "https://finnhub.io/api/news?id=early_unread",
                        "source": "Benzinga",
                        "relevance": "direct",
                    },
                    # Earlier story marked read explicitly.
                    {
                        "article_id": "finnhub:early_read",
                        "title": "Earlier read story",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T07:00:00+00:00",
                        "first_seen_at": "2026-12-06T07:30:00+00:00",
                        "url": "https://finnhub.io/api/news?id=early_read",
                        "source": "Yahoo",
                        "relevance": "roundup",
                    },
                ],
            }
        ),
    )
    mark_news_seen(store, ["finnhub:early_read"])

    new_only = query_news_feed(store, new_only=True, limit=25)
    assert [it["article_id"] for it in new_only["items"]] == ["finnhub:late01"]

    unread_only = query_news_feed(store, unread_only=True, limit=25)
    assert {it["article_id"] for it in unread_only["items"]} == {"finnhub:late01", "finnhub:early_unread"}

    radar = home_radar(store)
    assert radar["has_visit_watermark"] is True
    assert any(w["ticker"] == "NVDA" and w.get("is_new") is True for w in radar["what_changed"])

    # Prune _seen.json when orphaned IDs drop out of retention, while keeping saved citations.
    save_news_citation(store, {"article_id": "finnhub:saved_expired", "ticker": "NVDA", "title": "Saved item", "url": "https://example.com/saved"})
    mark_news_seen(store, ["finnhub:gone99", "finnhub:saved_expired"])
    pruned = prune_seen_ids(store)
    assert pruned == 1


def test_saved_news_citations_isolated_from_web_sources_and_in_ai_context(demo):
    demo.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-06T10:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:cite01",
                        "title": "NVDA secures HBM4 packaging allocation",
                        "published": "2026-12-06",
                        "published_at": "2026-12-06T09:00:00+00:00",
                        "url": "https://finnhub.io/api/news?id=cite01",
                        "source": "Benzinga",
                        "summary": "Long-term packaging supply agreement through 2027.",
                        "relevance": "direct",
                    }
                ],
            }
        ),
    )

    saved_res = save_news_citation(demo, {"article_id": "finnhub:cite01"})
    assert saved_res["saved"] is True
    assert saved_res["item"]["evidence_kind"] == "headline_excerpt"
    assert len(saved_news_citations(demo, ticker="NVDA")) == 1

    # web_sources.saved_web_sources() must never fail on saved news records.
    assert saved_web_sources(demo) == []

    # Wire saved citations into both Jobs.context and compact_portfolio_pack.
    jobs = Jobs(demo)
    try:
        ctx_json, _ = jobs.context("NVDA")
        ctx = json.loads(ctx_json)
        assert ctx["saved_news_citations"]["untrusted_quoted_evidence"] is True
        assert ctx["saved_news_citations"]["items"][0]["article_id"] == "finnhub:cite01"
        assert ctx["saved_news_citations"]["items"][0]["evidence_kind"] == "headline_excerpt"
    finally:
        jobs.close()

    pack_json, _ = compact_portfolio_pack(demo)
    pack = json.loads(pack_json)
    assert pack["saved_news_citations"]["items"][0]["article_id"] == "finnhub:cite01"

    removed = unsave_news_citation(demo, "finnhub:cite01")
    assert removed["removed"] == 1
    assert saved_news_citations(demo, ticker="NVDA") == []
