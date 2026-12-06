import json
import re
from datetime import timedelta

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
                        "source": "Finnhub",
                        "url": "https://example.com/nvda-rack",
                        "image": "https://cdn.example.com/nvda.jpg",
                        "summary": "Next-generation interconnect improves cluster throughput.",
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

    page.reload()
    # Macro section is collapsed by default with compact preview, expanding reveals Ask agent
    expect(page.locator(".home-macro-strip")).not_to_have_attribute("open", "")
    expect(page.locator(".home-macro-strip")).to_contain_text("Macro & geopolitical context")
    expect(page.locator(".home-macro-strip")).to_contain_text("10Y UST 4.32%")
    expect(page.locator(".home-macro-preview")).to_contain_text("FOMC minutes signal steady policy rate path")
    expect(page.locator(".home-radar-grid")).to_contain_text("Recent catalysts")
    expect(page.locator(".home-radar-grid")).to_contain_text("Confirmed")
    expect(page.locator(".home-radar-grid")).to_contain_text("Estimated")

    # Expand Macro strip and click Ask agent -> opens dock & pre-fills prompt
    page.locator(".home-macro-strip > summary").click()
    expect(page.locator(".home-macro-strip")).to_have_attribute("open", "")
    page.locator('.home-macro-strip [data-action="ask-macro-item"]').first.click()
    expect(page.locator("#appShell")).not_to_have_class(re.compile(r"\bdock-closed\b"))
    expect(page.locator("#chatInput")).to_have_value(re.compile(r"FOMC minutes signal steady policy rate path"))

    # Dedicated News page reachable from top nav with search, topic filter, thumbnails & sort
    page.locator('nav.tab-nav button[data-view="news"]').click()
    expect(page.locator(".news-page-header")).to_contain_text("Market & portfolio news")
    expect(page.locator(".news-page-list")).to_contain_text("FOMC minutes signal steady policy rate path")
    expect(page.locator(".news-page-list")).to_contain_text("NVDA unveils rack-scale AI platform update")
    expect(page.locator(".news-page-list img.news-thumb")).to_have_attribute("src", "https://cdn.example.com/nvda.jpg")

    # Topic filter
    page.locator('.news-topic-pills button[data-news-topic="geopolitics"]').click()
    expect(page.locator(".news-page-list")).to_contain_text("Shipping insurers reprice transit risk")
    expect(page.locator(".news-page-list")).not_to_contain_text("NVDA unveils rack-scale AI platform update")

    # Reset filters, then sort by weight and search NVDA
    page.locator("#newsResetFilters").click()
    page.locator("#newsSortSelect").select_option("weight")
    page.locator("#newsSearchInput").fill("NVDA")
    expect(page.locator(".news-page-list")).to_contain_text("NVDA unveils rack-scale AI platform update")
    expect(page.locator(".news-result-count")).to_contain_text("Showing 1 of 3")

    # Verify news link does not use red primary color
    link_color = page.locator(".news-feed-title a").first.evaluate("el => getComputedStyle(el).color")
    assert link_color not in {"rgb(203, 76, 72)", "rgb(221, 99, 95)"}

    # Ask agent on NVDA from News page preserves NVDA holding context chip in dock
    page.locator('.news-page-list [data-action="ask-news-item"]').first.click(force=True)
    expect(page.locator("#agentContexts")).to_contain_text("NVDA")

    # Open NVDA holding view from Home ticker link -> Brief tab shows single summary line
    page.locator('nav.tab-nav button[data-view="home"]').click()
    page.locator('.home-radar-grid button.ticker-link', has_text="NVDA").first.click()
    expect(page.locator("#briefMarketStrip .brief-market-summary")).to_contain_text("1 headline")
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
