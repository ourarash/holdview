"""Tests for Phases 2, 3, and 4: UI APIs, SEC XBRL fundamentals, calendar sync, FMP Starter, and CLI."""

from __future__ import annotations

import io
import json
import sys
from datetime import timedelta
from urllib.error import HTTPError

from holdview.cli import main as cli_main
from holdview.evidence_requests import requests_view
from holdview.fundamentals import (
    fundamentals_context_slice,
    load_fundamentals_record,
    normalize_sec_companyfacts,
    refresh_fundamentals,
    refresh_macro_fundamentals,
    sync_earnings_calendar,
)
from holdview.news import refresh_news
from holdview.onboarding import market_capabilities
from holdview.portfolio_briefing import home_radar
from holdview.server import App
from holdview.workflows import Jobs


def _sample_companyfacts():
    return {
        "cik": 320193,
        "entityName": "Demo Corp",
        "facts": {
            "us-gaap": {
                "RevenueFromContractWithCustomerExcludingAssessedTax": {
                    "units": {
                        "USD": [
                            # Prior-year Q3 (90d)
                            {
                                "start": "2025-07-01",
                                "end": "2025-09-30",
                                "val": 80_000_000_000,
                                "accn": "0000320193-25-000010",
                                "filed": "2025-11-01",
                                "form": "10-Q",
                            },
                            # 9M YTD cumulative (273d) - MUST be excluded from quarterly revenue_latest!
                            {
                                "start": "2026-01-01",
                                "end": "2026-09-30",
                                "val": 270_000_000_000,
                                "accn": "0000320193-26-000090",
                                "filed": "2026-11-01",
                                "form": "10-Q",
                            },
                            # Original Q3 10-Q (91d)
                            {
                                "start": "2026-07-01",
                                "end": "2026-09-30",
                                "val": 90_000_000_000,
                                "accn": "0000320193-26-000090",
                                "filed": "2026-11-01",
                                "form": "10-Q",
                            },
                            # Restated Q3 10-Q/A (91d) - MUST win via filed date + accession!
                            {
                                "start": "2026-07-01",
                                "end": "2026-09-30",
                                "val": 92_000_000_000,
                                "accn": "0000320193-26-000150",
                                "filed": "2026-11-18",
                                "form": "10-Q/A",
                            },
                        ]
                    }
                },
                "NetIncomeLoss": {
                    "units": {
                        "USD": [
                            {
                                "start": "2026-07-01",
                                "end": "2026-09-30",
                                "val": 20_000_000_000,
                                "accn": "0000320193-26-000150",
                                "filed": "2026-11-18",
                                "form": "10-Q/A",
                            }
                        ]
                    }
                },
                "CashAndCashEquivalentsAtCarryingValue": {
                    "units": {
                        "USD": [
                            {
                                "end": "2026-09-30",
                                "val": 30_000_000_000,
                                "accn": "0000320193-26-000150",
                                "filed": "2026-11-18",
                                "form": "10-Q/A",
                            }
                        ]
                    }
                },
                "LongTermDebtNoncurrent": {
                    "units": {
                        "USD": [
                            {
                                "end": "2026-09-30",
                                "val": 10_000_000_000,
                                "accn": "0000320193-26-000150",
                                "filed": "2026-11-18",
                                "form": "10-Q/A",
                            }
                        ]
                    }
                },
                "DebtCurrent": {
                    "units": {
                        "USD": [
                            {
                                "end": "2026-09-30",
                                "val": 2_000_000_000,
                                "accn": "0000320193-26-000150",
                                "filed": "2026-11-18",
                                "form": "10-Q/A",
                            }
                        ]
                    }
                },
            }
        },
    }


def test_sec_companyfacts_duration_filtering_and_amendment_priority():
    metrics, annual, accn = normalize_sec_companyfacts(_sample_companyfacts())
    rev = metrics["revenue_latest"]
    assert rev is not None
    assert rev["value"] == 92_000_000_000.0  # Not 270B YTD, and 10-Q/A wins over 10-Q
    assert rev["period_start"] == "2026-07-01"
    assert rev["period_end"] == "2026-09-30"
    assert rev["accession"] == "0000320193-26-000150"
    assert rev["form"] == "10-Q/A"
    assert rev["xbrl_tag"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert metrics["revenue_yoy_pct"]["value"] == 15.0  # (92B - 80B) / 80B * 100
    assert metrics["diluted_eps_latest"] is None  # Missing metrics stay None, not 0
    assert metrics["cash_latest"]["period_start"] is None
    assert metrics["total_debt_latest"]["value"] == 12_000_000_000.0
    assert metrics["net_cash_latest"]["value"] == 18_000_000_000.0
    assert accn == "0000320193-26-000150"
    assert annual == {}

    # Missing current debt must not be treated as zero when only noncurrent debt exists.
    no_cur = _sample_companyfacts()
    no_cur["facts"]["us-gaap"].pop("DebtCurrent")
    m_no_cur, _, _ = normalize_sec_companyfacts(no_cur)
    assert "total_debt_latest" not in m_no_cur
    assert "net_cash_latest" not in m_no_cur


def test_notes_payable_count_as_debt_and_beat_an_older_debt_tag():
    # Shaped like Oracle's filings: an old LongTermDebt fact, then debt reported as notes payable.
    def fact(end, val, form="10-Q", filed=None):
        return {"units": {"USD": [{"end": end, "val": val, "accn": "A-" + end, "filed": filed or end, "form": form}]}}
    payload = {"facts": {"us-gaap": {
        "CashAndCashEquivalentsAtCarryingValue": fact("2026-11-30", 33_884_000_000),
        "LongTermDebt": fact("2022-05-31", 0, "10-K", "2022-06-20"),
        "DebtCurrent": fact("2026-05-31", 7_199_000_000, "10-K", "2026-06-20"),
        "NotesPayableCurrent": fact("2026-11-30", 9_924_000_000),
        "LongTermNotesAndLoans": fact("2026-11-30", 124_927_000_000),
    }}}
    metrics, _, _ = normalize_sec_companyfacts(payload)
    debt = metrics["total_debt_latest"]
    assert debt["value"] == 134_851_000_000.0 and debt["period_end"] == "2026-11-30"
    assert debt["xbrl_tag"] == "LongTermNotesAndLoans+NotesPayableCurrent"
    assert metrics["net_cash_latest"]["value"] == 33_884_000_000.0 - 134_851_000_000.0


def test_refresh_fundamentals_skips_when_filing_unchanged_and_handles_fmp_402(demo, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Holdview Test test@example.com")
    monkeypatch.setenv("FINNHUB_API_KEY", "secret_finnhub_tok")
    monkeypatch.setenv("FMP_API_KEY", "secret_fmp_tok")

    demo.put_rows(
        "filings/tickers.csv",
        [{"ticker": "NVDA", "cik": "0001045810", "title": "NVIDIA Corp"}],
    )
    demo.put_rows(
        "filings/events.csv",
        [
            {
                "ticker": "NVDA",
                "form": "10-Q",
                "filed": "2026-11-18",
                "accession": "0000320193-26-000150",
                "report_date": "2026-09-30",
                "description": "Q3",
                "url": "https://www.sec.gov/Archives/edgar/data/1045810/x",
            }
        ],
    )

    sec_calls = []

    def sec_fetch(url):
        sec_calls.append(url)
        return json.dumps(_sample_companyfacts()).encode("utf-8")

    def api_fetch(url, headers=None):
        if "finnhub.io" in url:
            assert headers == {"X-Finnhub-Token": "secret_finnhub_tok"}
            return json.dumps({"metric": {"peBasicExclExtraTTM": 42.5, "grossMarginTTM": 74.2}}).encode("utf-8")
        if "financialmodelingprep.com" in url:
            assert headers == {"apikey": "secret_fmp_tok"}
            raise HTTPError(url, 402, "Payment Required", None, io.BytesIO(b"upgrade"))
        raise AssertionError(url)

    # Refresh explicitly wraps PlanUnavailableError in _fetch_json_api when fetcher=None; simulate via _fetch_json_api behavior:
    def api_fetch_or_402(url, headers=None):
        if "financialmodelingprep.com" in url:
            from holdview.fundamentals import PlanUnavailableError
            raise PlanUnavailableError("Unavailable on Starter plan", code=402)
        return api_fetch(url, headers=headers)

    res1 = refresh_fundamentals(demo, ["NVDA"], fetcher=api_fetch_or_402, sec_fetcher=sec_fetch)
    assert res1["updated"] == 1
    assert len(sec_calls) == 1

    rec = load_fundamentals_record(demo, "NVDA")
    assert rec["metrics"]["revenue_latest"]["value"] == 92_000_000_000.0
    assert rec["metrics"]["pe_ttm"]["value"] == 42.5
    assert rec["metrics"]["pe_ttm"]["currency"] is None
    assert rec["metrics"]["pe_ttm"]["source"] == "finnhub"
    assert rec["sources"]["fmp"]["status"] == "unavailable_on_plan"
    assert "secret_fmp_tok" not in json.dumps(rec)
    assert "secret_finnhub_tok" not in json.dumps(rec)

    # Re-running with identical accession does not re-download SEC companyfacts
    res2 = refresh_fundamentals(demo, ["NVDA"], fetcher=api_fetch_or_402, sec_fetcher=sec_fetch)
    assert len(sec_calls) == 1
    assert rec["metrics"]["revenue_latest"]["value"] == 92_000_000_000.0


def test_calendar_sync_preserves_confirmed_moves_estimated_and_closes_requests(demo, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "secret_finnhub_tok")
    today = demo.today()
    old_est = (today + timedelta(days=20)).isoformat()
    new_est = (today + timedelta(days=27)).isoformat()
    conf_date = (today + timedelta(days=12)).isoformat()

    # Seed NVDA provider-fetched estimated (which will move), AAPL confirmed, and MSFT manual estimated (preserved)
    msft_manual = (today + timedelta(days=18)).isoformat()
    demo.put_rows(
        "calendar.csv",
        [
            {"ticker": "NVDA", "date": old_est, "status": "estimated", "source": "https://example.com/old", "confirmed_at": "", "fetched_at": "2026-12-01T00:00:00Z"},
            {"ticker": "AAPL", "date": conf_date, "status": "confirmed", "source": "https://apple.com/ir", "confirmed_at": "2026-04-01T10:00:00Z", "fetched_at": ""},
            {"ticker": "MSFT", "date": msft_manual, "status": "estimated", "source": "https://microsoft.com/ir", "confirmed_at": "", "fetched_at": ""},
        ],
    )
    # Trigger open 'Confirm the earnings date' request for old NVDA estimate
    before_reqs = requests_view(demo)["requests"]
    assert any(r["ticker"] == "NVDA" and r["status"] == "open" and "earnings" in r["need"].lower() for r in before_reqs)

    cal_calls = []

    def fetch_cal(url, headers=None):
        cal_calls.append(url)
        return json.dumps(
            {
                "earningsCalendar": [
                    {"symbol": "NVDA", "date": new_est},
                    {"symbol": "AAPL", "date": (today + timedelta(days=25)).isoformat()},
                    {"symbol": "MSFT", "date": (today + timedelta(days=29)).isoformat()},
                ]
            }
        ).encode("utf-8")

    res = sync_earnings_calendar(demo, ["NVDA", "AAPL", "MSFT"], fetcher=fetch_cal)
    assert len(cal_calls) == 1  # Single bulk Finnhub calendar call
    assert res["updated"] == 1  # AAPL confirmed + MSFT manual estimated skipped

    rows = demo.rows("calendar.csv")
    nvda_rows = [r for r in rows if r["ticker"] == "NVDA"]
    assert len(nvda_rows) == 1  # Old estimate replaced, no duplicate
    assert nvda_rows[0]["date"] == new_est
    assert nvda_rows[0]["status"] == "estimated"
    assert nvda_rows[0]["confirmed_at"] == ""
    assert nvda_rows[0]["fetched_at"] != ""
    assert "secret_finnhub_tok" not in nvda_rows[0]["source"]

    aapl_rows = [r for r in rows if r["ticker"] == "AAPL"]
    assert len(aapl_rows) == 1
    assert aapl_rows[0]["date"] == conf_date
    assert aapl_rows[0]["status"] == "confirmed"
    assert aapl_rows[0]["confirmed_at"] == "2026-04-01T10:00:00Z"

    msft_rows = [r for r in rows if r["ticker"] == "MSFT"]
    assert len(msft_rows) == 1 and msft_rows[0]["date"] == msft_manual and msft_rows[0]["fetched_at"] == ""

    # Manual POST /api/calendar earlier than every existing row must not crash on fetched_at
    earliest_date = (today + timedelta(days=2)).isoformat()
    App(demo).post("/api/calendar", {"ticker": "NVDA", "date": earliest_date, "status": "confirmed", "source": "https://investor.nvidia.com"})
    assert any(r["ticker"] == "NVDA" and r["date"] == earliest_date and r["fetched_at"] == "" for r in demo.rows("calendar.csv"))

    # Superseded NVDA request expired cleanly
    reqs = json.loads(demo.path("evidence/requests.json").read_text(encoding="utf-8"))
    statuses = [r["status"] for r in reqs.values() if r["ticker"] == "NVDA" and r["type"] == "earnings"]
    assert "expired" in statuses


def test_fmp_macro_treasury_and_home_radar_and_context_budget(demo, monkeypatch):
    monkeypatch.setenv("FMP_API_KEY", "secret_fmp_key")
    monkeypatch.setenv("FINNHUB_API_KEY", "secret_finnhub_key")

    def fetch_treasury(url, headers=None):
        assert headers == {"apikey": "secret_fmp_key"}
        return json.dumps([{"date": "2026-12-05", "year2": 4.12, "year10": 4.35}]).encode("utf-8")

    m_res = refresh_macro_fundamentals(demo, fetcher=fetch_treasury)
    assert m_res["status"] == "updated"
    assert demo.path("research/macro.json").exists()

    # Seed news + fundamentals + upcoming earnings
    today = demo.today()
    est_day = (today + timedelta(days=8)).isoformat()
    conf_day = (today + timedelta(days=5)).isoformat()
    demo.put_rows(
        "calendar.csv",
        [
            {"ticker": "NVDA", "date": conf_day, "status": "confirmed", "source": "https://nvidianews.nvidia.com", "confirmed_at": "2026-12-01T00:00:00Z", "fetched_at": ""},
            {"ticker": "AAPL", "date": est_day, "status": "estimated", "source": "https://finnhub.io/stock/AAPL", "confirmed_at": "", "fetched_at": "2026-12-05T00:00:00Z"},
        ],
    )
    refresh_news(
        demo,
        ["NVDA"],
        fetcher=lambda u, h=None: json.dumps([{"headline": "NVDA ships next-gen rack", "datetime": 1796500000, "url": "https://example.com/nvda", "source": "Reuters", "summary": "Demand stays strong"}]).encode("utf-8"),
    )
    demo.write(
        "research/news/MACRO.json",
        json.dumps({"fetched_at": "2026-12-06T00:00:00Z", "provider": "rss", "error": None, "items": [{"title": "Fed holds steady", "topic": "rates", "published": "2026-12-06", "source": "Federal Reserve RSS", "url": "https://federalreserve.gov/a"}]}),
    )
    demo.write(
        "research/fundamentals/NVDA.json",
        json.dumps({"fetched_at": "2026-12-06T00:00:00Z", "sec_latest_accession": "0001-26-1", "sources": {"sec_xbrl": {"status": "ok"}}, "metrics": {"revenue_latest": {"value": 35e9, "unit": "USD", "currency": "USD", "period_end": "2026-10-25", "source": "sec_xbrl", "xbrl_tag": "Revenues", "accession": "0001-26-1", "filed": "2026-11-20"}}}),
    )

    radar = home_radar(demo)
    assert radar["macro_news"]["items"][0]["title"] == "Fed holds steady"
    assert radar["macro_news"]["treasury_rates"]["year10"] == 4.35
    assert any(u["ticker"] == "NVDA" and "Confirmed" in u["badge"] for u in radar["upcoming_30d"])
    assert any(u["ticker"] == "AAPL" and "Estimated" in u["badge"] for u in radar["upcoming_30d"])
    assert any(w["ticker"] == "NVDA" for w in radar["what_changed"])

    caps = market_capabilities(demo)
    assert caps["finnhub"] is True and caps["fmp"] is True
    app = App(demo)
    state_json = json.dumps(app.state())
    assert "secret_fmp_key" not in state_json
    assert "secret_finnhub_key" not in state_json

    fund_slice = fundamentals_context_slice(demo, "NVDA")
    assert len(json.dumps(fund_slice).encode("utf-8")) <= 4000
    assert fund_slice["metrics"]["revenue_latest"]["xbrl_tag"] == "Revenues"

    ctx_text, _ = Jobs(demo).context("NVDA")
    ctx = json.loads(ctx_text)
    assert "fundamentals" in ctx
    assert "macro_news" in ctx


def test_cli_refresh_subcommand(demo, capsys):
    rc = cli_main(["--data", str(demo.root), "refresh"])
    assert rc is None
    out = json.loads(capsys.readouterr().out)
    assert "fundamentals" in out and "calendar" in out and "news" in out


def test_bugfix_regressions_topic_urls_fmp_debt_q4_and_filings(demo, monkeypatch):
    from holdview.news import _classify_topic, fetch_ticker_news, sanitize_url

    # 1. Word-boundary topic classification & safe URLs
    assert _classify_topic("Microsoft software sales beat") == "macro"
    assert _classify_topic("Apple warns on supply") == "macro"
    assert _classify_topic("Fed-up investors exit growth funds") == "macro"
    assert _classify_topic("Oil prices surge after Red Sea strike") == "geopolitics"
    assert sanitize_url("javascript:alert(1)") == ""
    assert sanitize_url("https://example.com/news?apikey=abc&q=1") == "https://example.com/news?q=1"

    # 2. FMP stock news + image sanitization & never saving stale to disk
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setenv("FMP_API_KEY", "secret_fmp")
    fmp_payload = json.dumps(
        [
            {
                "title": "FMP News Story",
                "publishedDate": "2026-12-06 10:00:00",
                "url": "https://example.com/fmp",
                "image": "https://cdn.example.com/thumb.jpg?apikey=secret_fmp",
                "site": "FMP",
                "text": "Body",
            },
            {
                "title": "FMP HTTP Image Ignored",
                "publishedDate": "2026-12-06 09:00:00",
                "url": "https://example.com/fmp2",
                "image": "http://insecure.example.com/thumb.jpg",
                "site": "FMP",
            },
        ]
    ).encode("utf-8")
    fmp_items = fetch_ticker_news("NVDA", fetcher=lambda u, headers=None: fmp_payload)
    assert len(fmp_items) == 2 and fmp_items[0]["provider"] == "fmp"
    assert fmp_items[0]["image"] == "https://cdn.example.com/thumb.jpg"
    assert "image" not in fmp_items[1]
    refresh_news(demo, ["NVDA"], fetcher=lambda u, headers=None: fmp_payload)
    saved_disk = json.loads(demo.path("research/news/NVDA.json").read_text(encoding="utf-8"))
    assert "stale" not in saved_disk

    # 3. Debt non-double-counting (LongTermDebt vs LongTermDebtCurrent) + mismatched period_end guard
    debt_payload = {
        "facts": {
            "us-gaap": {
                "LongTermDebt": {"units": {"USD": [{"end": "2026-09-30", "val": 50_000, "accn": "A1", "filed": "2026-11-01", "form": "10-Q"}]}},
                "LongTermDebtCurrent": {"units": {"USD": [{"end": "2026-09-30", "val": 10_000, "accn": "A1", "filed": "2026-11-01", "form": "10-Q"}]}},
                "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [{"end": "2026-09-30", "val": 80_000, "accn": "A1", "filed": "2026-11-01", "form": "10-Q"}]}},
            }
        }
    }
    dm, _, _ = normalize_sec_companyfacts(debt_payload)
    assert "total_debt_latest" not in dm  # LongTermDebt + LongTermDebtCurrent must not double-count!

    # 4. Derived Q4 from 10-K minus 9M YTD (both current and prior year for YoY), and stale_quarter flag on EPS
    q4_payload = {
        "facts": {
            "us-gaap": {
                "Revenues": {
                    "units": {
                        "USD": [
                            {"start": "2025-01-01", "end": "2025-09-30", "val": 70_000, "accn": "P3", "filed": "2025-11-01", "form": "10-Q"},
                            {"start": "2025-01-01", "end": "2025-12-31", "val": 100_000, "accn": "PK", "filed": "2026-02-15", "form": "10-K"},
                            {"start": "2026-07-01", "end": "2026-09-30", "val": 30_000, "accn": "Q3", "filed": "2026-11-01", "form": "10-Q"},
                            {"start": "2026-01-01", "end": "2026-09-30", "val": 85_000, "accn": "Q3", "filed": "2026-11-01", "form": "10-Q"},
                            {"start": "2026-01-01", "end": "2026-12-31", "val": 120_000, "accn": "K1", "filed": "2027-02-15", "form": "10-K"},
                        ]
                    }
                },
                "EarningsPerShareDiluted": {
                    "units": {
                        "USD/shares": [
                            {"start": "2026-07-01", "end": "2026-09-30", "val": 1.25, "accn": "Q3", "filed": "2026-11-01", "form": "10-Q"},
                            {"start": "2026-01-01", "end": "2026-12-31", "val": 5.10, "accn": "K1", "filed": "2027-02-15", "form": "10-K"},
                        ]
                    }
                },
            }
        }
    }
    qm, _, _ = normalize_sec_companyfacts(q4_payload)
    assert qm["revenue_latest"]["value"] == 35_000.0
    assert qm["revenue_latest"]["derived_q4"] is True
    assert qm["revenue_latest"]["period_end"] == "2026-12-31"
    assert qm["revenue_yoy_pct"]["value"] == 16.67  # (35k - 30k) / 30k
    assert qm["diluted_eps_latest"]["value"] == 1.25
    assert qm["diluted_eps_latest"]["stale_quarter"] is True
    # Quarterly history for the bar charts: oldest first, derived Q4s marked, missing quarters as gaps.
    assert qm["revenue_latest"]["history"] == [
        {"period_end": "2025-12-31", "value": 30_000.0, "derived_q4": True},
        {"period_end": None, "value": None},
        {"period_end": None, "value": None},
        {"period_end": "2026-09-30", "value": 30_000.0},
        {"period_end": "2026-12-31", "value": 35_000.0, "derived_q4": True},
    ]
    assert qm["diluted_eps_latest"]["history"] == [{"period_end": "2026-09-30", "value": 1.25}]

    # 5. Filings date column feeds home_radar feed & what_changed (capped at 5) + ETF skipped + all_news_view
    from holdview.news import all_news_view
    from holdview.portfolio import portfolio
    today = demo.today().isoformat()
    demo.put_rows(
        "filings/events.csv",
        [{"ticker": "NVDA", "date": today, "form": "10-K", "accession": "0001-26-99", "url": "https://sec.gov/x", "first_seen": today}],
    )
    p_no_changes = {**portfolio(demo, raw=True), "changes": []}
    radar = home_radar(demo, p_no_changes)
    assert len(radar["what_changed"]) <= 5
    assert any(f["ticker"] == "NVDA" and f["kind"] == "10-K" and f["date"] == today for f in radar["feed"])
    assert any(w["ticker"] == "NVDA" and w["kind"] == "filing" for w in radar["what_changed"])
    all_news = all_news_view(demo)
    assert any(it["ticker"] == "NVDA" and it["title"] == "FMP News Story" for it in all_news["items"])
    # ETF VTI (from demo portfolio) skipped cleanly with 0 errors in fundamentals/calendar
    etf_res = refresh_fundamentals(demo, ["VTI"], fetcher=lambda u, h=None: b"{}", sec_fetcher=lambda u: b"{}")
    assert etf_res["updated"] == 0 and etf_res["errors"] == []


def test_lite_state_and_section_endpoints(demo):
    demo.write("reviews/nvda-test.md", "---\nkind: review\nticker: NVDA\ncreated: '2026-12-06'\n---\nFull review body text")
    app = App(demo)
    lite = app.state(lite=True)
    assert lite["reviews_bodies_deferred"] is True
    assert set(lite["deferred"]) == {"signals", "following", "filings", "home_radar", "files", "inbox"}
    assert lite["following"] is None
    assert all("body" not in r for r in lite["reviews"])

    sig_sec = app.state_section("signals")
    assert "signals" in sig_sec and "NVDA" in sig_sec["signals"]
    # Second lite call reuses warm signals cache immediately
    lite2 = app.state(lite=True)
    assert "signals" not in lite2["deferred"]
    assert "NVDA" in lite2["signals"]

    assert "following" in app.state_section("following")
    assert "filings" in app.state_section("filings")
    rev = app.state_section("review_body", path=lite["reviews"][0]["path"])
    assert "Full review body text" in rev["body"]


def test_p1_fmp_refresh_overwrites_stale_fmp_and_finnhub_falls_back_to_rss(demo, monkeypatch):
    from holdview.news import fetch_ticker_news

    # 1. Finnhub HTTP error (not 429) falls back cleanly to Yahoo Finance RSS.
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_key")
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    rss_xml = b'<?xml version="1.0"?><rss version="2.0"><channel><item><title>Fallback RSS Story</title><link>https://example.com/rss</link><pubDate>Sat, 06 Dec 2026 08:00:00 +0000</pubDate></item></channel></rss>'

    def finnhub_err_then_rss(url, headers=None):
        if "finnhub.io" in url:
            raise ValueError("HTTP 500 upstream error")
        return rss_xml

    items = fetch_ticker_news("NVDA", fetcher=finnhub_err_then_rss)
    assert len(items) == 1 and items[0]["title"] == "Fallback RSS Story" and items[0]["provider"] == "rss"

    # 2. Subsequent FMP refresh updates FMP-sourced ratios cleanly.
    monkeypatch.delenv("FINNHUB_API_KEY", raising=False)
    monkeypatch.setenv("FMP_API_KEY", "fmp_key")
    pe_val = [25.0]

    def fmp_fetcher(url, headers=None):
        if "ratios-ttm" in url:
            return json.dumps([{"priceToEarningsRatioTTM": pe_val[0]}]).encode("utf-8")
        return b"[]"

    refresh_fundamentals(demo, ["NVDA"], force=True, fetcher=fmp_fetcher, sec_fetcher=lambda u: b"{}")
    assert load_fundamentals_record(demo, "NVDA")["metrics"]["pe_ttm"]["value"] == 25.0
    pe_val[0] = 31.5
    refresh_fundamentals(demo, ["NVDA"], force=True, fetcher=fmp_fetcher, sec_fetcher=lambda u: b"{}")
    assert load_fundamentals_record(demo, "NVDA")["metrics"]["pe_ttm"]["value"] == 31.5

    # 3. Stale sec_xbrl total_debt_latest/net_cash_latest pruned when new SEC facts lack DebtCurrent
    demo.write(
        "research/fundamentals/NVDA.json",
        json.dumps(
            {
                "fetched_at": "2026-12-01T00:00:00Z",
                "sec_latest_accession": "OLD",
                "sources": {"sec_xbrl": {"status": "ok", "fetched_at": "2026-12-01T00:00:00Z"}},
                "metrics": {
                    "long_term_debt_latest": {"value": 100.0, "source": "sec_xbrl"},
                    "total_debt_latest": {"value": 100.0, "source": "sec_xbrl"},
                    "net_cash_latest": {"value": 50.0, "source": "sec_xbrl"},
                },
            }
        ),
    )
    no_cur = _sample_companyfacts()
    no_cur["facts"]["us-gaap"].pop("DebtCurrent")
    monkeypatch.delenv("FMP_API_KEY", raising=False)
    refresh_fundamentals(demo, ["NVDA"], force=True, sec_fetcher=lambda u: json.dumps(no_cur).encode("utf-8"))
    pruned = load_fundamentals_record(demo, "NVDA")["metrics"]
    assert "total_debt_latest" not in pruned and "net_cash_latest" not in pruned

    # 4. FMP 402 plan limitation populates errors list instead of appearing error-free
    monkeypatch.setenv("FMP_API_KEY", "fmp_key")
    from holdview.fundamentals import PlanUnavailableError
    err_res = refresh_fundamentals(
        demo,
        ["NVDA"],
        force=False,
        fetcher=lambda u, h=None: (_ for _ in ()).throw(PlanUnavailableError("Plan limit", code=402)),
        sec_fetcher=lambda u: b"{}",
    )
    assert err_res["errors"] and "fmp" in err_res["errors"][0]["error"].lower()

    # 5. POST /api/collect/news with MACRO executes cleanly without NameError
    monkeypatch.setattr("holdview.server.refresh_macro_news", lambda store, **kw: {"status": "updated", "items": 2, "errors": []})
    macro_post = App(demo).post("/api/collect/news", {"tickers": ["MACRO"], "include_macro": True})
    assert macro_post["macro"]["status"] == "updated"
