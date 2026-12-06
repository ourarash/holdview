import json
from urllib.error import HTTPError

from holdview.daily_refresh import DailyRefresh
from holdview.env import load_dotenv, parse_dotenv
from holdview.news import (
    RateLimitError,
    load_macro_news,
    load_news,
    load_news_record,
    refresh_macro_news,
    refresh_news,
    sanitize_error,
    sanitize_url,
)
from holdview.portfolio_briefing import compact_portfolio_pack, home_radar
from holdview.server import App
from holdview.weekly import refresh_all
from holdview.workflows import Jobs

FED_ATOM = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Federal Reserve issues FOMC statement on policy rates</title>
    <link href="https://www.federalreserve.gov/newsevents/pressreleases/monetary20261205a.htm" />
    <updated>2026-12-05T19:00:00Z</updated>
    <summary>The Committee maintained the target range for the federal funds rate.</summary>
  </entry>
</feed>"""

YAHOO_GENERAL_RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <item>
    <title>Red Sea shipping disruptions lift oil prices</title>
    <link>https://finance.yahoo.com/news/red-sea-oil.html</link>
    <pubDate>Sat, 06 Dec 2026 08:00:00 +0000</pubDate>
    <description>Energy futures climbed after carrier reroutes.</description>
  </item>
</channel></rss>"""


def test_dotenv_parsing_and_precedence(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "export FINNHUB_API_KEY='from_file'\n"
        'SEC_USER_AGENT="Holdview User user@example.com"\n'
        "ALREADY_SET=ignored\n",
        encoding="utf-8",
    )
    parsed = parse_dotenv(env_file.read_text())
    assert parsed["FINNHUB_API_KEY"] == "from_file"
    assert parsed["SEC_USER_AGENT"] == "Holdview User user@example.com"

    fake_env = {"ALREADY_SET": "from_shell"}
    loaded = load_dotenv([env_file], environ=fake_env)
    assert loaded == [str(env_file)]
    assert fake_env["FINNHUB_API_KEY"] == "from_file"
    assert fake_env["ALREADY_SET"] == "from_shell"

    # Default auto-discovery skips .env under E2E isolation.
    assert load_dotenv(environ={"HOLDVIEW_E2E": "1"}) == []


def test_url_and_error_sanitization(monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_secret_123")
    monkeypatch.setenv("FMP_API_KEY", "fmp_secret_456")
    cleaned = sanitize_url("https://finnhub.io/api/v1/company-news?symbol=NVDA&token=fh_secret_123")
    assert "fh_secret_123" not in cleaned
    assert "token=" not in cleaned
    assert "symbol=NVDA" in cleaned

    err = sanitize_error("Failed at https://x.test?apikey=fmp_secret_456 with key fh_secret_123")
    assert "fh_secret_123" not in err
    assert "fmp_secret_456" not in err


def test_finnhub_news_headers_cache_preservation_and_secret_non_leakage(store, monkeypatch):
    secret = "fh_super_secret_token_999"
    monkeypatch.setenv("FINNHUB_API_KEY", secret)
    store.put_rows("watchlist.csv", [{"ticker": "NVDA"}, {"ticker": "ORCL"}])
    seen_calls = []

    def ok_fetcher(url, headers=None):
        seen_calls.append((url, headers))
        return json.dumps([
            {
                "headline": "NVDA launches next-gen architecture",
                "summary": "Datacenter GPU shipments beat expectations.",
                "datetime": 1796500000,
                "url": f"https://news.example.com/nvda?token={secret}",
                "source": "Reuters",
            }
        ]).encode("utf-8")

    res = refresh_news(store, ["NVDA"], fetcher=ok_fetcher)
    assert res["updated"] == 1
    assert seen_calls[0][1]["X-Finnhub-Token"] == secret
    assert secret not in seen_calls[0][0]

    rec = load_news_record(store, "NVDA")
    assert rec["provider"] == "finnhub"
    assert rec["error"] is None
    assert rec["fetched_at"]
    assert rec["items"][0]["summary"] == "Datacenter GPU shipments beat expectations."
    assert secret not in rec["items"][0]["url"]

    # Second fetch fails with rate limit (including secret in message): cache must be preserved.
    attempts = []

    def fail_429(url, headers=None):
        attempts.append(url)
        raise RateLimitError(f"Rate limit for token={secret}")

    fail_res = refresh_news(store, ["NVDA", "ORCL"], fetcher=fail_429)
    assert len(fail_res["errors"]) == 2
    assert len(attempts) == 2  # Tries fallback provider on NVDA, then defers ORCL with 0 further calls.
    assert fail_res["coverage"]["deferred"] == 1
    after = load_news_record(store, "NVDA")
    assert after["items"] == rec["items"]
    assert after["fetched_at"] == rec["fetched_at"]
    assert after["error"] and secret not in after["error"]

    # Ensure secret never leaks anywhere on disk or in /api/session.
    for path in store.root.rglob("*"):
        if path.is_file():
            assert secret not in path.read_text(errors="ignore")
    app = App(store)
    try:
        session_json = json.dumps(app.state())
        assert secret not in session_json
    finally:
        app.jobs.close()


def test_macro_news_merge_and_bounded_fact_pack(demo, monkeypatch):
    monkeypatch.setenv("FINNHUB_API_KEY", "fh_macro_key_777")
    store = demo

    def macro_fetcher(url, headers=None):
        if "finnhub.io" in url:
            assert headers["X-Finnhub-Token"] == "fh_macro_key_777"
            return json.dumps([
                {
                    "headline": "White House outlines new tariff proposal on chip packaging",
                    "summary": "Draft notice opens 30-day industry comment window. " + ("x" * 600),
                    "datetime": 1796510000,
                    "url": "https://reuters.example/tariff",
                    "source": "Reuters",
                }
            ]).encode("utf-8")
        if "federalreserve.gov" in url:
            return FED_ATOM
        return YAHOO_GENERAL_RSS

    mres = refresh_macro_news(store, fetcher=macro_fetcher)
    assert mres["status"] == "updated"
    macro_items = load_macro_news(store, limit=10)
    topics = {item["topic"] for item in macro_items}
    assert {"policy", "rates", "geopolitics"} <= topics

    # Write ticker news in new envelope format and verify home_radar & compact_portfolio_pack.
    refresh_news(
        store,
        ["NVDA"],
        fetcher=lambda url, headers=None: json.dumps([
            {
                "headline": f"NVDA headline {i}",
                "summary": "Detailed summary " + ("y" * 350),
                "datetime": 1796510000 - i * 60,
                "url": f"https://example.com/nvda-{i}",
                "source": "CNBC",
            }
            for i in range(25)
        ]).encode("utf-8"),
    )
    assert len(load_news(store, "NVDA", limit=5)) == 5

    radar = home_radar(store)
    assert any(row["ticker"] == "NVDA" and row["kind"] == "News" for row in radar["feed"])
    assert not any(row["ticker"] == "MACRO" for row in radar["feed"])

    pack_json, _ = compact_portfolio_pack(store)
    pack = json.loads(pack_json)
    assert pack["macro_news"]["untrusted_quoted_evidence"] is True
    assert len(json.dumps(pack["macro_news"]["items"]).encode("utf-8")) <= 4200

    jobs = Jobs(store)
    try:
        ctx_json, _ = jobs.context("NVDA")
        ctx = json.loads(ctx_json)
        assert ctx["recent_news_meta"]["untrusted_quoted_evidence"] is True
        assert ctx["macro_news"]["untrusted_quoted_evidence"] is True
        recent_bytes = len(json.dumps(ctx["recent_news"]).encode("utf-8"))
        macro_bytes = len(json.dumps(ctx["macro_news"]["items"]).encode("utf-8"))
        assert recent_bytes <= 4000
        assert macro_bytes <= 4000
    finally:
        jobs.close()


def test_daily_refresh_reports_news_unavailable_without_downgrading_complete(store, monkeypatch):
    store.put_rows("watchlist.csv", [{"ticker": "TEST"}])
    monkeypatch.setattr("holdview.weekly.portfolio", lambda *args, **kwargs: {"holdings": [], "queue": []})
    monkeypatch.setattr("holdview.weekly.refresh_many", lambda s, tickers=None: {"results": {"TEST": {"rows": 5}}, "errors": {}})
    monkeypatch.setattr("holdview.weekly.sec_contact_ready", lambda s: False)
    monkeypatch.setattr("holdview.following.service.refresh", lambda *args, **kwargs: {})
    monkeypatch.setattr(
        "holdview.news.refresh_news",
        lambda s, tickers=None, **kw: {"updated": 0, "items": 0, "tickers": ["TEST"], "errors": [{"ticker": "TEST", "error": "HTTP 429"}]},
    )
    monkeypatch.setattr(
        "holdview.news.refresh_macro_news",
        lambda s, **kw: {"status": "error", "items": 0, "errors": ["HTTP 429"], "error": "HTTP 429"},
    )

    service = DailyRefresh(store, refresh_all)
    service.start(force=True)
    assert service.done.wait(3)
    st = service.status()
    assert st["status"] == "complete"
    assert st["summary"]["news_unavailable"] is True
    assert st["summary"]["news_errors"] == 1
    assert "News unavailable" in st["stage"]
