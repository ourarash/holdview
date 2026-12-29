import json
import re
from datetime import datetime, timedelta, timezone

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_home_macro_strip_what_changed_and_ticker_market_tab(browser_page, app):
    page = browser_page
    store = app["store"]
    today = store.today()

    # Seed macro news, treasury yields, NVDA news, SEC fundamentals, and Confirmed/Estimated earnings
    store.write(
        "research/news/MACRO.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T08:00:00+00:00",
                "provider": "finnhub+rss",
                "error": None,
                "items": [
                    {
                        "title": "FOMC minutes signal steady policy rate path",
                        "published": today.isoformat(),
                        "topic": "rates",
                        "source": "Federal Reserve RSS",
                        "url": "https://www.federalreserve.gov/newsevents/pressreleases.htm",
                    },
                    {
                        "title": "Shipping insurers reprice transit risk",
                        "published": today.isoformat(),
                        "topic": "geopolitics",
                        "source": "Reuters",
                        "url": "https://example.com/shipping",
                    },
                ],
            }
        ),
    )
    store.write(
        "research/macro.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T08:05:00+00:00",
                "source": "fmp",
                "treasury_rates": {"date": today.isoformat(), "year2": 4.10, "year10": 4.32},
            }
        ),
    )
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T08:10:00+00:00",
                "provider": "finnhub",
                "error": None,
                "items": [
                    {
                        "title": "NVDA unveils rack-scale AI platform update",
                        "published": today.isoformat(),
                        "published_at": f"{today.isoformat()}T12:00:00+00:00",
                        "source": "Finnhub",
                        "url": "https://example.com/nvda-rack",
                        "image": "https://cdn.example.com/nvda.jpg",
                        "summary": "Next-generation interconnect improves cluster throughput. " + ("Rack throughput architecture details. " * 10),
                    },
                    {
                        "title": "Microsoft and NVDA expand enterprise cloud partnership",
                        "published": today.isoformat(),
                        "published_at": f"{today.isoformat()}T10:00:00+00:00",
                        "source": "Yahoo",
                        "url": "https://finnhub.io/api/news?id=sharednvdamst01",
                        "image": "https://s.yimg.com/rz/stage/p/yahoo_finance_en-US_h_p_finance_2.png",
                        "summary": "Multi-year cloud deployment commitment.",
                    },
                ],
            }
        ),
    )
    store.write(
        "research/news/MSFT.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T08:10:00+00:00",
                "provider": "finnhub",
                "error": None,
                "items": [
                    {
                        "title": "Microsoft and NVDA expand enterprise cloud partnership",
                        "published": today.isoformat(),
                        "source": "Yahoo",
                        "url": "https://finnhub.io/api/news?id=sharednvdamst01",
                    }
                ],
            }
        ),
    )
    store.write(
        "research/fundamentals/NVDA.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T08:15:00+00:00",
                "sec_latest_accession": "0001045810-26-000199",
                "sources": {
                    "sec_xbrl": {"status": "ok", "fetched_at": f"{today.isoformat()}T08:15:00+00:00"},
                    "finnhub": {"status": "ok", "fetched_at": f"{today.isoformat()}T08:16:00+00:00"},
                },
                "metrics": {
                    "revenue_latest": {
                        "value": 35100000000.0,
                        "currency": "USD",
                        "unit": "USD",
                        "period_start": "2026-07-28",
                        "period_end": "2026-10-26",
                        "filed": "2026-11-20",
                        "form": "10-Q",
                        "accession": "0001045810-26-000199",
                        "xbrl_tag": "Revenues",
                        "source": "sec_xbrl",
                    },
                    "revenue_yoy_pct": {
                        "value": 94.0,
                        "currency": None,
                        "unit": "%",
                        "source": "sec_xbrl",
                    },
                    "pe_ttm": {
                        "value": 41.2,
                        "currency": None,
                        "unit": "x",
                        "period_end": today.isoformat(),
                        "source": "finnhub",
                    },
                },
            }
        ),
    )
    conf_day = (today + timedelta(days=5)).isoformat()
    est_day = (today + timedelta(days=10)).isoformat()
    store.put_rows(
        "calendar.csv",
        [
            {"ticker": "NVDA", "date": conf_day, "status": "confirmed", "source": "https://investor.nvidia.com", "confirmed_at": f"{today.isoformat()}T07:00:00Z", "fetched_at": ""},
            {"ticker": "MSFT", "date": est_day, "status": "estimated", "source": "https://finnhub.io/stock/MSFT", "confirmed_at": "", "fetched_at": f"{today.isoformat()}T08:00:00Z"},
        ],
        ["ticker", "date", "status", "source", "confirmed_at", "fetched_at"],
    )

    page.route(
        "https://cdn.example.com/**",
        lambda r: r.fulfill(status=200, content_type="image/svg+xml", body=b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'),
    )
    page.reload()
    # Earnings dates sit on Today; filings, news and macro context on the News tab (sections open there).
    expect(page.locator(".home-upcoming")).to_contain_text("Confirmed")
    expect(page.locator(".home-upcoming")).to_contain_text("Estimated")
    page.locator('.home-tabs [data-mode="news"]').click()
    expect(page.locator(".home-macro-strip")).to_have_attribute("open", "")
    expect(page.locator(".home-macro-strip")).to_contain_text("Macro & geopolitical context")
    expect(page.locator(".home-macro-strip")).to_contain_text("10Y UST 4.32%")
    expect(page.locator(".home-macro-preview")).to_contain_text("FOMC minutes signal steady policy rate path")
    expect(page.locator(".home-catalysts")).to_contain_text("Filings & news for your holdings")

    # Ask agent on a macro item opens the dock with a pre-filled prompt
    page.locator('.home-macro-strip [data-action="ask-macro-item"]').first.click()
    expect(page.locator("#appShell")).not_to_have_class(re.compile(r"\bdock-closed\b"))
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"FOMC minutes signal steady policy rate path"))

    # Dedicated News page reachable from top nav with search, topic filter, thumbnails/monograms & cross-ticker dedupe
    page.locator('#activityBar button[data-view="news"]').click()
    expect(page.locator(".news-page-header")).to_contain_text("Market & portfolio news")
    # News opens on Focus (direct, last 24h, holdings >=2%); macro stories live under Show all.
    expect(page.locator(".news-result-count")).to_contain_text("Focus: direct stories")
    page.locator("#newsShowAll").click()
    expect(page.locator(".news-page-list")).to_contain_text("FOMC minutes signal steady policy rate path")
    expect(page.locator(".news-page-list")).to_contain_text("NVDA unveils rack-scale AI platform update")
    expect(page.locator(".news-page-list img.news-thumb")).to_have_attribute("src", "https://cdn.example.com/nvda.jpg")
    # Placeholder Yahoo image replaced with visible "YF" monogram and cross-ticker duplicate shows 1 card with both badges
    assert page.locator(".news-page-list .news-feed-item", has_text="Microsoft and NVDA expand enterprise cloud partnership").count() == 1
    expect(page.locator(".news-page-list .news-monogram", has_text="YF").first).to_be_visible()
    expect(page.locator(".news-page-list .news-feed-item", has_text="Microsoft and NVDA expand enterprise cloud partnership")).to_contain_text("MSFT")

    # Topic filter
    page.locator('.news-topic-pills button[data-news-topic="geopolitics"]').click()
    expect(page.locator(".news-page-list")).to_contain_text("Shipping insurers reprice transit risk")
    expect(page.locator(".news-page-list")).not_to_contain_text("NVDA unveils rack-scale AI platform update")

    # Reset filters, then sort by weight and search NVDA
    page.locator("#newsResetFilters").click()
    page.locator("#newsShowAll").click()
    page.locator("#newsSortSelect").select_option("weight")
    page.locator("#newsSearchInput").fill("rack-scale")
    expect(page.locator(".news-page-list")).to_contain_text("NVDA unveils rack-scale AI platform update")
    expect(page.locator(".news-result-count")).to_contain_text("Showing 1 of 4")

    # Verify news link does not use red primary color
    link_color = page.locator(".news-feed-title a").first.evaluate("el => getComputedStyle(el).color")
    assert link_color not in {"rgb(203, 76, 72)", "rgb(221, 99, 95)"}

    # Ask agent on NVDA from News page preserves NVDA holding context chip in dock
    page.locator('.news-page-list [data-action="ask-news-item"]').first.click(force=True)
    expect(page.locator("#agentContexts")).to_contain_text("NVDA")

    # Open NVDA holding view from Home ticker link -> Brief tab shows single summary line
    page.locator('#activityBar button[data-view="home"]').click()
    page.locator('.home-tabs [data-mode="news"]').click()
    page.locator('.home-catalysts button.ticker-link', has_text="NVDA").first.click()
    expect(page.locator("#briefMarketStrip .brief-market-summary")).to_contain_text("2 headlines")
    expect(page.locator("#briefMarketStrip .brief-market-summary")).to_contain_text("Revenue $35.1B (+94% YoY)")
    expect(page.locator("#briefMarketStrip .brief-market-summary")).to_contain_text("P/E 41.2×")

    # Click Market subtab -> Key numbers grouped cleanly + separate freshness badges
    page.locator('.ws-subtabs button[data-tab="market"]').click()
    expect(page.locator("#tickerContent .market-news-card")).to_contain_text("Latest news")
    expect(page.locator("#tickerContent .market-news-card")).to_contain_text("NVDA unveils rack-scale AI platform update")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("Key numbers")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("SEC filings")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("Ratios (Finnhub)")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("$35.1B")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("+94% vs same quarter last year")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("41.2×")
    expect(page.locator("#tickerContent .market-fund-card")).to_contain_text("From the 10-Q for the period ended")
    ask_btn = page.locator('#tickerContent [data-action="ask-news-item"]').first
    expect(ask_btn).to_have_attribute("aria-label", re.compile(r"NVDA unveils rack-scale AI platform update"))
    ask_btn.click(force=True)
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"NVDA unveils rack-scale AI platform update"))


def test_news_page_pagination_save_more_toggle_and_visit_badge(browser_page, app):
    page = browser_page
    store = app["store"]
    today = store.today().isoformat()

    recent_ts = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    # Seed 30 NVDA stories to test Release 2 pagination (25 -> Show more -> 30), More summary toggle & Save citation.
    items = [
        {
            "article_id": f"finnhub:pg{i:03d}",
            "title": f"NVDA capacity story #{i}",
            "published": today,
            # Every other story is older than story 0, whatever time of day the test runs.
            "published_at": recent_ts if i == 0 else (datetime.now(timezone.utc) - timedelta(hours=1, minutes=i)).isoformat(),
            "first_seen_at": f"{today}T15:00:00+00:00",
            "source": "Benzinga" if i == 0 else "Reuters",
            "url": f"https://finnhub.io/api/news?id=pg{i:03d}",
            "summary": ("Long detailed foundry capacity update sentence. " * 12) if i == 0 else f"Short summary {i}",
            "relevance": "direct",
        }
        for i in range(30)
    ]
    store.write(
        "research/news/NVDA.json",
        json.dumps({"fetched_at": f"{today}T15:00:00+00:00", "provider": "finnhub", "error": None, "items": items}),
    )

    page.locator('#activityBar button[data-view="news"]').click()
    expect(page.locator(".news-page-header")).to_contain_text("Refresh news")
    expect(page.locator(".news-page-list .news-feed-item").first).to_contain_text("2 min ago")
    expect(page.locator(".news-result-count")).to_contain_text("Showing 25 of 30")
    assert page.locator(".news-page-list .news-feed-item").count() == 25

    # Inline "More" summary toggle on story #0
    more_btn = page.locator(".news-summary-toggle").first
    expect(more_btn).to_have_text("More")
    more_btn.click()
    expect(more_btn).to_have_text("Less")

    # Save citation -> "Saved ✓" and persisted to research/news/saved.json
    save_btn = page.locator(".news-save-btn").first
    save_btn.click(force=True)
    expect(save_btn).to_have_text("Saved ✓")
    saved_res = app["api"]("/api/news/saved")
    assert len(saved_res["items"]) == 1
    assert saved_res["items"][0]["evidence_kind"] == "headline_excerpt"

    # Load remaining 5 stories via Show more button (must not expire/reset back to page 1 when since is sent)
    page.locator("#newsLoadMoreBtn").click()
    expect(page.locator(".news-result-count")).to_contain_text("Showing 30 of 30")
    assert page.locator(".news-page-list .news-feed-item").count() == 30
    expect(page.locator(".news-page-list")).to_contain_text("NVDA capacity story #29")

    # Source filter + Direct only toggle
    page.locator("#newsSourceSelect").select_option("Benzinga")
    expect(page.locator(".news-result-count")).to_contain_text("Showing 1 of 30")
    page.locator("#newsDirectToggle").click()
    expect(page.locator(".news-page-list")).to_contain_text("NVDA capacity story #0")

    # Home reflects visit watermark once News page has been visited
    page.locator('#activityBar button[data-view="home"]').click()
    page.locator('.home-tabs [data-mode="news"]').click()
    expect(page.locator(".home-catalysts")).to_contain_text("Since your last visit")


def test_news_subscriber_filter_and_cluster_expand_ui(browser_page, app):
    page = browser_page
    store = app["store"]
    today = store.today().isoformat()

    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": f"{today}T14:00:00+00:00",
                "provider": "finnhub+google_rss",
                "error": None,
                "items": [
                    {
                        "article_id": "google_rss:wsj01",
                        "title": "WSJ report on US semiconductor tariff review",
                        "published": today,
                        "published_at": f"{today}T13:30:00+00:00",
                        "source": "Wall Street Journal",
                        "domain": "wsj.com",
                        "url": "https://news.google.com/rss/articles/wsj01",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:rep01",
                        "title": "Nvidia announces next-generation Rubin interconnect platform",
                        "published": today,
                        "published_at": f"{today}T12:30:00+00:00",
                        "source": "Reuters",
                        "url": "https://www.reuters.com/rubin",
                        "summary": "Reuters wire summary covering Nvidia Rubin interconnect bandwidth and enterprise shipment plans.",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:sib01",
                        "title": "Nvidia announces next-generation Rubin interconnect platform today",
                        "published": today,
                        "published_at": f"{today}T12:15:00+00:00",
                        "source": "Benzinga",
                        "url": "https://www.benzinga.com/rubin",
                        "summary": "Short blurb.",
                        "relevance": "direct",
                    },
                ],
            }
        ),
    )

    page.locator('#activityBar button[data-view="news"]').click()
    # Wire cluster collapsed to 1 representative card (Reuters) with +1 more source (Benzinga)
    expect(page.locator(".news-subscriber-badge").first).to_have_text("Subscriber")
    cluster_toggle = page.locator(".news-cluster-toggle").first
    expect(cluster_toggle).to_contain_text("+1 more source (Benzinga)")
    cluster_toggle.click()
    expect(page.locator(".news-cluster-list").first).to_be_visible()
    expect(page.locator(".news-cluster-list").first).to_contain_text("Benzinga")

    # Toggle Hide known subscriber sources -> removes WSJ card while keeping Reuters cluster card
    page.locator("#newsHideSubscriberToggle").click()
    expect(page.locator(".news-page-list")).not_to_contain_text("WSJ report on US semiconductor tariff review")
    expect(page.locator(".news-page-list")).to_contain_text("Nvidia announces next-generation Rubin interconnect platform")


def test_reader_modal_open_html_paywall_fallback_and_full_text_save(browser_page, app):
    from holdview.imports import SCHEMAS, import_csv
    from holdview.store import csv_text

    page = browser_page
    store = app["store"]
    today = store.today()

    # Create unusual >2x move on NVDA tail so Home displays "News around this move".
    bars = []
    d = today - timedelta(days=32)
    px = 100.0
    while d < today:
        if d.weekday() < 5:
            px = round(px * (1.004 if len(bars) % 2 == 0 else 0.996), 2)
            bars.append({"date": d.isoformat(), "open": str(px), "high": str(px), "low": str(px), "close": str(px), "volume": "1000000", "adjusted_close": str(px)})
        d += timedelta(days=1)
    jump = round(px * 0.945, 2)
    bars.append({"date": today.isoformat(), "open": str(px), "high": str(px), "low": str(jump), "close": str(jump), "volume": "3000000", "adjusted_close": str(jump)})
    import_csv(store, {"kind": "prices", "ticker": "NVDA", "content": csv_text(bars, SCHEMAS["prices"])})

    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": f"{today.isoformat()}T14:00:00+00:00",
                "provider": "finnhub",
                "items": [
                    {
                        "article_id": "finnhub:open01",
                        "title": "Nvidia outlines rack delivery schedule",
                        "published": today.isoformat(),
                        "published_at": f"{today.isoformat()}T13:30:00+00:00",
                        "source": "Reuters",
                        "url": "https://www.reuters.com/nvda-open01",
                        "relevance": "direct",
                    },
                    {
                        "article_id": "finnhub:wall01",
                        "title": "WSJ subscriber analysis of GPU pricing",
                        "published": today.isoformat(),
                        "published_at": f"{today.isoformat()}T12:30:00+00:00",
                        "source": "WSJ",
                        "domain": "wsj.com",
                        "url": "https://www.wsj.com/nvda-wall01",
                        "relevance": "direct",
                    },
                ],
            }
        ),
    )

    page.route(
        "https://cdn.example.com/**",
        lambda r: r.fulfill(status=200, content_type="image/svg+xml", body=b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'),
    )
    page.reload()
    page.locator('.home-tabs [data-mode="news"]').click()
    expect(page.locator(".move-context-card")).to_contain_text("News around this move:")
    expect(page.locator(".move-context-card")).to_contain_text("Nvidia outlines rack delivery schedule")

    # Mock GET /api/news/reader cleanly in browser test for deterministic open HTML vs gated 403 UI checks.
    def mock_reader(route):
        url = route.request.url
        if "finnhub%3Aopen01" in url or "finnhub:open01" in url:
            route.fulfill(
                json={
                    "ok": True,
                    "gated": False,
                    "article_id": "finnhub:open01",
                    "title": "Nvidia outlines rack delivery schedule",
                    "source": "Reuters",
                    "domain": "reuters.com",
                    "published_at": f"{today.isoformat()}T13:30:00+00:00",
                    "url": "https://www.reuters.com/nvda-open01",
                    "final_url": "https://www.reuters.com/nvda-open01",
                    "html": "<p>Clean sanitized article body prose for in-app reading.</p>",
                    "text": "Clean sanitized article body prose for in-app reading.",
                    "char_count": 320,
                }
            )
            return
        route.fulfill(
            json={
                "ok": False,
                "gated": True,
                "article_id": "finnhub:wall01",
                "title": "WSJ subscriber analysis of GPU pricing",
                "source": "WSJ",
                "domain": "wsj.com",
                "url": "https://www.wsj.com/nvda-wall01",
                "message": "Subscriber-only or protected article — open in your browser ↗",
            }
        )

    # Cache extracted open article on disk so saving full_text persists full_text from articles/<id>.json.
    store.write(
        "research/news/articles/finnhub_open01.json",
        json.dumps(
            {
                "ok": True,
                "gated": False,
                "article_id": "finnhub:open01",
                "text": "Clean sanitized article body prose for in-app reading across clusters.",
                "expires_at": "2027-01-01T00:00:00+00:00",
            }
        ),
    )

    page.route("**/api/news/reader?**", mock_reader)
    page.locator('#activityBar button[data-view="news"]').click()

    page.locator('.news-read-btn[data-news-reader="finnhub:open01"]').click(force=True)
    expect(page.locator("#modalBody")).to_contain_text("Clean sanitized article body prose for in-app reading.")
    page.locator("#newsReaderSaveFull").click()
    expect(page.locator("#newsReaderSaveFull")).to_have_text("Saved full text ✓")
    saved_res = app["api"]("/api/news/saved")
    assert saved_res["items"][0]["evidence_kind"] == "full_text"
    page.locator('#modal button[data-action="close-modal"], #modal button.close-modal, #modal button[aria-label="Close"]').first.click()

    # Subscriber stories have no in-app reader: the headline opens the publisher's site, where the user's login works.
    wall_card = page.locator('.news-card[data-article-id="finnhub:wall01"]')
    expect(wall_card.locator(".news-read-btn")).to_have_count(0)
    expect(wall_card.locator(".news-summarize-btn")).to_have_count(0)
    title_link = wall_card.locator("a.news-title-link")
    expect(title_link).to_have_attribute("href", "https://www.wsj.com/nvda-wall01")
    expect(title_link).to_have_attribute("target", "_blank")
    wall_card.locator('[data-action="ask-news-item"]').click()
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"WSJ subscriber analysis of GPU pricing"))
    wsj_prompt = page.locator("#chatInput").input_value()
    assert "\n\nhttps://www.wsj.com/nvda-wall01" in wsj_prompt
    assert "what—if anything—does this nvda headline mean" in wsj_prompt.lower()


def test_ask_agent_attaches_cached_news_article_from_card_and_reader(browser_page, app):
    from holdview.imports import SCHEMAS, import_csv
    from holdview.store import csv_text

    page = browser_page
    store = app["store"]
    today = store.today().isoformat()

    import_csv(
        store,
        {
            "kind": "positions",
            "content": csv_text(
                [dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", today, "ORCL", "stock", "10", "150", "1500"]))],
                SCHEMAS["positions"],
            ),
        },
    )
    store.write(
        "research/news/ORCL.json",
        json.dumps(
            {
                "fetched_at": f"{today}T12:00:00+00:00",
                "provider": "google_rss",
                "items": [
                    {
                        "article_id": "trefis:orcl634884",
                        "title": "Why Oracle Stock Could Take Years To Recover",
                        "published": today,
                        "published_at": f"{today}T11:30:00+00:00",
                        "source": "Trefis",
                        "url": "https://www.trefis.com/stock/orcl/articles/634884",
                        "relevance": "direct",
                    }
                ],
            }
        ),
    )
    store.write(
        "research/news/articles/trefis_orcl634884.json",
        json.dumps(
            {
                "ok": True,
                "gated": False,
                "article_id": "trefis:orcl634884",
                "ticker": "ORCL",
                "title": "Why Oracle Stock Could Take Years To Recover",
                "source": "Trefis",
                "published_at": f"{today}T11:30:00+00:00",
                "url": "https://www.trefis.com/stock/orcl/articles/634884",
                "final_url": "https://www.trefis.com/stock/orcl/articles/634884",
                "html": "<p>Oracle capex expansion weighs on near-term free cash flow.</p>",
                "text": "Oracle capex expansion weighs on near-term free cash flow.\n\nCloud backlog growth remains a key offset to monitor.",
                "char_count": 115,
                "fetched_at": f"{today}T11:40:00+00:00",
                "expires_at": "2027-01-01T00:00:00+00:00",
            }
        ),
    )

    page.reload()
    page.locator('#activityBar button[data-view="news"]').click()
    page.locator('#newsShowAll').click()
    card = page.locator(".news-page-list .news-feed-item", has_text="Why Oracle Stock Could Take Years To Recover")
    card.locator('[data-action="ask-news-item"]').click(force=True)
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"`research/news/articles/trefis_orcl634884\.md`"))
    ask_prompt = page.locator("#chatInput").input_value()
    assert "Why Oracle Stock Could Take Years To Recover" in ask_prompt
    assert "https://www.trefis.com" not in ask_prompt
    chip = page.locator('#agentContexts [data-remove-context]')
    expect(chip).to_contain_text("Why Oracle Stock Could Take Years To Recover")
    expect(chip).to_have_attribute("title", "research/news/articles/trefis_orcl634884.md")
    assert store.path("research/news/articles/trefis_orcl634884.md").is_file()

    # Clicking Summarize on the card drafts a local-copy summary prompt and keeps the chip attached.
    card.locator('[data-action="summarize-news-item"]').click(force=True)
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"^Summarize the local copy of this ORCL article at "))
    sum_prompt = page.locator("#chatInput").input_value()
    assert "`research/news/articles/trefis_orcl634884.md`" in sum_prompt
    expect(chip).to_contain_text("Why Oracle Stock Could Take Years To Recover")

    # Removing the chip and triggering Summarize and Ask agent from inside the Reader modal attaches it again without extra network calls.
    chip.click()
    expect(page.locator('#agentContexts [data-remove-context]')).to_have_count(0)
    card.locator('.news-read-btn[data-news-reader="trefis:orcl634884"]').click(force=True)
    expect(page.locator("#modalBody")).to_contain_text("Oracle capex expansion weighs on near-term free cash flow.")
    page.locator('#modalBody [data-action="summarize-news-item"]').click()
    expect(page.locator("#modal")).not_to_have_attribute("open", "")
    expect(page.locator('#agentContexts [data-remove-context]')).to_contain_text("Why Oracle Stock Could Take Years To Recover")
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"^Summarize the local copy of this ORCL article at "))
    modal_sum_prompt = page.locator("#chatInput").input_value()
    assert "`research/news/articles/trefis_orcl634884.md`" in modal_sum_prompt

    page.locator('#agentContexts [data-remove-context]').click()
    expect(page.locator('#agentContexts [data-remove-context]')).to_have_count(0)
    card.locator('.news-read-btn[data-news-reader="trefis:orcl634884"]').click(force=True)
    expect(page.locator("#modalBody")).to_contain_text("Oracle capex expansion weighs on near-term free cash flow.")
    page.locator('#modalBody [data-action="ask-news-item"]').click()
    expect(page.locator("#modal")).not_to_have_attribute("open", "")
    expect(page.locator('#agentContexts [data-remove-context]')).to_contain_text("Why Oracle Stock Could Take Years To Recover")
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"^Using the local copy at "))
    modal_ask_prompt = page.locator("#chatInput").input_value()
    assert "`research/news/articles/trefis_orcl634884.md`" in modal_ask_prompt
    assert "Why Oracle Stock Could Take Years To Recover" in modal_ask_prompt
    assert "https://www.trefis.com" not in modal_ask_prompt


def test_news_visit_cutoff_holding_ask_scope_and_expired_snapshot_reset(browser_page, app):
    from holdview.imports import SCHEMAS, import_csv
    from holdview.news_feed import mark_news_visit
    from holdview.store import csv_text

    page = browser_page
    store = app["store"]
    today = store.today().isoformat()

    import_csv(
        store,
        {
            "kind": "positions",
            "content": csv_text(
                [
                    dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", today, "NVDA", "stock", "20", "150", "2500"])),
                    dict(zip(SCHEMAS["positions"], ["Schwab", "Taxable", "taxable", today, "AMD", "stock", "10", "120", "1000"])),
                ],
                SCHEMAS["positions"],
            ),
        },
    )
    mark_news_visit(store, visit_at=f"{today}T08:00:00+00:00")

    amd_items = [
        {
            "article_id": "finnhub:shared_scope",
            "title": "NVDA datacenter roadmap milestone beats estimates",
            "published": today,
            "published_at": f"{today}T14:00:00+00:00",
            "first_seen_at": f"{today}T14:05:00+00:00",
            "source": "Reuters",
            "url": "https://finnhub.io/api/news?id=shared_scope",
            "relevance": "roundup",
        },
        *[
            {
                "article_id": f"finnhub:amd{i:02d}",
                "title": f"AMD server release note #{i}",
                "published": today,
                "published_at": f"{today}T12:{50 - i:02d}:00+00:00",
                "first_seen_at": f"{today}T07:00:00+00:00",
                "source": "Benzinga",
                "url": f"https://finnhub.io/api/news?id=amd{i:02d}",
                "relevance": "direct",
            }
            for i in range(12)
        ],
    ]
    store.write(
        "research/news/NVDA.json",
        json.dumps(
            {
                "fetched_at": f"{today}T14:05:00+00:00",
                "provider": "finnhub",
                "items": [{**amd_items[0], "relevance": "direct"}],
            }
        ),
    )
    store.write(
        "research/news/AMD.json",
        json.dumps({"fetched_at": f"{today}T14:05:00+00:00", "provider": "finnhub", "items": amd_items}),
    )

    page.route(
        "https://cdn.example.com/**",
        lambda r: r.fulfill(status=200, content_type="image/svg+xml", body=b'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'),
    )
    page.reload()
    page.locator('#activityBar button[data-view="news"]').click()
    expect(page.locator(".news-page-list")).to_contain_text("NVDA datacenter roadmap milestone beats estimates")

    # Toggling "New since last visit" preserves the pre-visit cutoff during the current browsing session.
    page.locator("#newsNewToggle").click()
    expect(page.locator(".news-page-list")).to_contain_text("NVDA datacenter roadmap milestone beats estimates")
    expect(page.locator(".news-page-list")).not_to_contain_text("AMD server release note #0")

    # Opening AMD Market tab keeps Ask agent scoped to AMD on a multi-ticker card led by NVDA.
    page.locator('#activityBar button[data-view="portfolio"]').click()
    page.locator('.holdings-table .ticker-link', has_text="AMD").first.click()
    page.locator('.ws-subtabs button[data-tab="market"]').click()
    shared_ask = page.locator('#tickerMarketNewsList .news-feed-item', has_text="NVDA datacenter roadmap milestone").locator('[data-action="ask-news-item"]')
    expect(shared_ask).to_have_attribute("data-symbol", "AMD")
    shared_ask.click(force=True)
    expect(page.locator("#agentContexts")).to_contain_text("AMD")

    # Expired cursor on Ticker Market "Show more" replaces existing rows instead of appending duplicate cards.
    def fulfill_expired(route):
        route.fulfill(
            json={
                "items": [amd_items[0], amd_items[1]],
                "total": 13,
                "total_matching": 13,
                "has_more": False,
                "next_cursor": "",
                "expired": True,
            }
        )

    page.route("**/api/news?ticker=AMD**cursor=*", fulfill_expired)
    page.locator("#tickerNewsLoadMore").click()
    expect(page.locator("#tickerMarketNewsList .news-feed-item")).to_have_count(2)


def test_market_tab_price_chart_shows_change_by_range_drag_measure_and_sp500(browser_page, app):
    page = browser_page
    start = datetime(2025, 12, 1)
    # NVDA rises steadily from $100 to ~$200 over the year; SPY rises 10%.
    days = [(start + timedelta(days=i)).date().isoformat() for i in range(0, 371)]
    rows = lambda first, last: [{"date": d, "open": "", "high": "", "low": "", "volume": "",
                                 "close": f"{first + (last - first) * i / (len(days) - 1):.4f}", "adjusted_close": ""} for i, d in enumerate(days)]
    def prices(route):
        ticker = re.search(r"ticker=([A-Z]+)", route.request.url).group(1)
        body = {"rows": rows(100, 200) if ticker == "NVDA" else rows(500, 550), "quote": None, "source": [], "interval": "1d", "adjusted": True, "chart_note": ""}
        route.fulfill(status=200, content_type="application/json", body=json.dumps(body))
    page.route("**/api/prices?*", prices)
    page.evaluate("localStorage.setItem('holdview.pricePerfRange', '1Y')")
    page.locator('#activityBar button[data-view="portfolio"]').click()
    page.locator('.holdings-table .ticker-link', has_text="NVDA").first.click()
    page.locator('.ws-subtabs button[data-tab="market"]').click()
    card = page.locator(".price-perf")
    # Sits above Key numbers and leads with price and how much it moved.
    expect(card.locator(".pp-price-value")).to_have_text("$200.00")
    expect(card.locator(".pp-change")).to_contain_text("past year")
    expect(card.locator(".pp-change")).to_contain_text("+")
    assert page.locator(".price-perf + .market-grid").count() == 1
    expect(card.locator(".pp-stat", has_text="High")).to_contain_text("$200.00")
    # Range buttons: 5Y has no history yet; 1M shows a smaller move.
    expect(card.get_by_role("tab", name="5Y")).to_be_disabled()
    card.get_by_role("tab", name="1M").click()
    expect(card.locator(".pp-change")).to_contain_text("past month")
    expect(card.get_by_role("tab", name="1M")).to_have_attribute("aria-selected", "true")
    # Keyboard: arrows move a day at a time and the headline names the day.
    card.locator(".pp-chart").focus()
    page.keyboard.press("Home")
    expect(card.locator(".pp-price-label")).to_contain_text("Close")
    page.keyboard.press("Escape")
    # Drag across the chart to measure a stretch.
    card.locator(".pp-chart").scroll_into_view_if_needed()
    expect(card.locator(".pp-hit")).to_be_visible()
    box = card.locator(".pp-hit").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.2, box["y"] + 60)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.8, box["y"] + 60, steps=5)
    expect(card.locator(".pp-band")).to_have_count(1)
    expect(card.locator(".pp-when")).to_contain_text("–")
    page.mouse.up()
    # S&P 500 comparison switches to % change with a legend and a beat/lag line.
    card.get_by_text("Compare with S&P 500").click()
    expect(card.locator(".pp-line-spy")).to_have_count(1)
    expect(card.locator(".pp-vs")).to_contain_text("beat it by")
    expect(card.locator(".pp-legend")).to_contain_text("S&P 500 (SPY)")
    expect(card.locator("details.pp-table table tr")).not_to_have_count(0)
