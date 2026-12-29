"""News reopening reuses expensive work while first-page results stay current."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

import pytest

from holdview import news_feed as feed
from holdview.store import Store

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


@pytest.fixture
def cached_news(store, monkeypatch):
    position = {"holdings": [{"ticker": "NVDA", "asset_type": "stock", "weight_total": 10}]}
    rows = [
        {"article_id": "synthetic:wire", "title": "NVDA opens a new datacenter campus for cloud customers",
         "source": "Reuters", "summary": "Synthetic report describing the new datacenter campus, delivery schedule and customer capacity commitments.",
         "first_seen_at": "2026-12-29T09:00:00+00:00"},
        {"article_id": "synthetic:pickup", "title": "NVDA opens a new datacenter campus for cloud customers today",
         "source": "Benzinga", "first_seen_at": "2026-12-29T11:00:00+00:00"},
        {"article_id": "synthetic:solo", "title": "Quantum processor achieves separate research milestone",
         "source": "Synthetic News", "first_seen_at": "2026-12-29T09:00:00+00:00"},
    ]
    for i, row in enumerate(rows):
        row.update(url=f"https://finnhub.io/api/news?id=synthetic{i}", provider="synthetic", relevance="direct",
                   published="2026-12-29", published_at=f"2026-12-29T11:{30-i:02d}:00+00:00")
    store.write("research/news/NVDA.json", json.dumps({"fetched_at": NOW.isoformat(), "items": rows}))
    monkeypatch.setattr(feed, "portfolio", lambda store, **kwargs: position)
    counts = {"merge": 0, "cluster": 0}
    merge, cluster = feed.all_news_view, feed.cluster_news_cards

    def counted_merge(*args, **kwargs):
        counts["merge"] += 1
        return merge(*args, **kwargs)

    def counted_cluster(*args, **kwargs):
        counts["cluster"] += 1
        return cluster(*args, **kwargs)

    monkeypatch.setattr(feed, "all_news_view", counted_merge)
    monkeypatch.setattr(feed, "cluster_news_cards", counted_cluster)

    def query(**kwargs):
        return feed.query_news_feed(store, now_dt=NOW, **kwargs)

    yield store, position, rows, counts, query
    feed.clear_snapshot_cache(store)


def test_reopening_and_filtering_reuse_merging_and_clusters_with_current_flags(cached_news):
    store, _, _, counts, query = cached_news
    initial = query()
    assert initial["total"] == 2
    query(q="datacenter")
    feed.mark_news_visit(store, visit_at="2026-12-29T10:00:00+00:00")
    feed.mark_news_seen(store, ["synthetic:wire"])
    feed.save_news_citation(store, "synthetic:pickup")
    reopened = query()
    wire = next(c for c in reopened["items"] if c["article_id"] == "synthetic:wire")
    assert wire["is_new"] and wire["is_saved"] and not wire["is_unread"]
    assert len(query(unread_only=True)["items"]) == 1
    assert len(query(new_only=True)["items"]) == 1
    assert query(since="")["items"][0]["is_new"] is False
    feed.unsave_news_citation(store, "synthetic:pickup")
    assert not any(c["is_saved"] for c in query()["items"])
    assert counts == {"merge": 1, "cluster": 1}


def test_cached_cards_do_not_leak_response_mutations_or_freeze_time_filters(cached_news):
    store, _, _, counts, query = cached_news
    result = query()
    result["items"][0]["tickers"][0]["ticker"] = "MUTATED"
    result["items"][0]["cluster_others"][0]["title"] = "MUTATED"
    fresh = query()
    assert fresh["items"][0]["tickers"][0]["ticker"] == "NVDA"
    assert fresh["items"][0]["cluster_others"][0]["title"] != "MUTATED"
    later = feed.query_news_feed(store, days="1", now_dt=NOW + timedelta(days=2))
    assert later["items"] == []
    assert counts == {"merge": 1, "cluster": 1}


def test_refreshed_or_deleted_archives_invalidate_the_cached_feed(cached_news):
    store, _, rows, counts, query = cached_news
    query()
    rows.append({**rows[-1], "article_id": "synthetic:breaking", "title": "Factory completes independent supply expansion",
                 "url": "https://example.com/breaking"})
    store.write("research/news/NVDA.json", json.dumps({"items": rows}))
    assert query()["total"] == 3
    store.path("research/news/NVDA.json").unlink()
    assert query()["total"] == 0
    assert counts == {"merge": 3, "cluster": 3}


def test_changed_weights_and_asset_types_update_focus_results(cached_news):
    _, position, _, counts, query = cached_news
    assert query(scope="focus")["total_matching"] == 2
    position["holdings"][0]["weight_total"] = 1
    assert query(scope="focus")["items"] == []
    position["holdings"][0]["weight_total"] = 10
    position["holdings"][0]["asset_type"] = "cash"
    assert query(scope="holdings")["items"] == []
    assert counts["merge"] == 3


@pytest.mark.parametrize("metadata", ["alias", "company", "description"])
def test_changed_company_metadata_updates_story_relevance(cached_news, metadata):
    store, position, rows, _, query = cached_news
    row = {**rows[-1], "title": "Photon Systems announces a new processor", "relevance": None}
    store.write("research/news/NVDA.json", json.dumps({"items": [row]}))
    assert query(direct_only=True)["items"] == []
    if metadata == "alias":
        store.write("research/news/_aliases.json", json.dumps({"NVDA": ["Photon Systems"]}))
    elif metadata == "company":
        store.put_rows("filings/tickers.csv", [{"ticker": "NVDA", "title": "Photon Systems Inc"}])
    else:
        position["holdings"][0]["description"] = "Photon Systems Inc"
    assert len(query(direct_only=True)["items"]) == 1


@pytest.mark.parametrize("metadata", ["gated", "resolved_url"])
def test_new_paywall_information_updates_subscriber_filters(cached_news, metadata):
    store, _, rows, _, query = cached_news
    assert len(query(q="Quantum", hide_subscriber=True)["items"]) == 1
    if metadata == "gated":
        store.write(feed.GATED_INDEX_PATH, json.dumps({"ids": {"synthetic:solo": {"reason": "paywall"}}}))
    else:
        store.write("research/news/_url_cache.json", json.dumps({"entries": {rows[-1]["url"]: {"domain": "wsj.com"}}}))
    assert query(q="Quantum", hide_subscriber=True)["items"] == []


def test_filings_and_updated_fundamentals_refresh_filing_cards(cached_news):
    store, _, _, _, query = cached_news
    assert query(scope="sec")["items"] == []
    accession = "synthetic-filing"
    store.put_rows("filings/events.csv", [{"ticker": "NVDA", "accession": accession, "date": "2026-12-29",
                                         "report_date": "2026-09-30", "form": "10-Q"}])
    assert len(query(scope="sec")["items"]) == 1
    store.write("research/fundamentals/NVDA.json", json.dumps({"metrics": {
        "revenue_latest": {"value": 200_000_000, "period_end": "2026-09-30", "accession": accession}}}))
    assert "Revenue $200.0M" in query(scope="sec")["items"][0]["summary"]


def test_cache_is_scoped_to_workspace_and_can_be_cleared(cached_news, tmp_path):
    store, position, _, counts, query = cached_news
    query()
    other = Store(tmp_path / "other-workspace")
    assert feed.query_news_feed(other, position_state=position, now_dt=NOW)["items"] == []
    query()
    assert counts["merge"] == 2
    feed.clear_snapshot_cache(other)
    query()
    assert counts["merge"] == 2
    feed.clear_snapshot_cache(store)
    query()
    assert counts["merge"] == 3


def test_simultaneous_open_requests_share_the_cold_build(cached_news):
    _, _, _, counts, query = cached_news
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: query(), range(4)))
    assert all(r["total"] == 2 for r in results)
    assert counts == {"merge": 1, "cluster": 1}
