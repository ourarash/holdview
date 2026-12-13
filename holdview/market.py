"""On-demand price and filing adapters, including keyless Yahoo daily charts."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import statistics
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .imports import parse_csv, SCHEMAS
from .price_cache import active_base, active_rows, activate
from .store import csv_text, digest, now
from .portfolio import number


def fetch_json(url, headers=None):
    try:
        request = Request(url, headers={"Accept": "application/json", **(headers or {})})
        with urlopen(request, timeout=25) as response:
            return json.load(response)
    except HTTPError as exc:
        if exc.code == 404:
            raise ValueError("No data found for this symbol (HTTP 404)") from None
        if exc.code == 429:
            raise ValueError("The provider is temporarily rate-limiting requests. Try again later.") from None
        raise ValueError(f"Data provider returned HTTP {exc.code}. Check access and plan coverage.") from None
    except (URLError, TimeoutError) as exc:
        raise ValueError("Data provider could not be reached; cached data was preserved") from None


YAHOO_INTERVALS = {"1m": ("5d", 60), "5m": ("1mo", 60), "15m": ("1mo", 60), "1h": ("1y", 300), "1d": ("5y", 900)}
CHART_INTERVALS = {*YAHOO_INTERVALS, "1wk", "1mo"}


def price_cache_base(ticker, source="", interval="1d"):
    ticker = str(ticker).strip().upper()
    if not ticker or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in ticker):
        raise ValueError("Invalid ticker")
    if source not in {"", "local", "yahoo", "tiingo", "fmp"}:
        raise ValueError("Unknown cached price source")
    if interval not in CHART_INTERVALS:
        raise ValueError("Choose a supported candle interval")
    if interval in {"1m", "5m", "15m", "1h"}:
        if source != "yahoo":
            raise ValueError("Minute and hourly candles use Yahoo Finance")
        return f"prices/cache/yahoo/{interval}/{ticker}"
    return f"prices/cache/{source}/{ticker}" if source else f"prices/{ticker}"


def yahoo_prices(ticker, interval="1d"):
    """Read Yahoo candles; intraday rows retain their exact exchange timestamps."""
    if interval not in YAHOO_INTERVALS:
        raise ValueError("Choose a supported Yahoo candle interval")
    intraday = interval != "1d"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='')}?" + urlencode({
        "range": YAHOO_INTERVALS[interval][0], "interval": interval, "events": "div,splits", "includeAdjustedClose": "true", "includePrePost": "false",
    })
    try:
        payload = fetch_json(url, {"User-Agent": "Mozilla/5.0"})
    except ValueError as exc:
        raise ValueError(f"Could not load {ticker} from Yahoo Finance. {exc}") from None
    chart = payload.get("chart") or {}
    if chart.get("error") or not chart.get("result"):
        error = chart.get("error") or {}
        raise ValueError(f"Yahoo Finance has no {interval} prices for {ticker}. " + str(error.get("description") or "Check the ticker symbol."))
    result = chart["result"][0]
    meta = result.get("meta") or {}
    try:
        tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
    except ZoneInfoNotFoundError:
        tz = timezone(timedelta(seconds=int(meta.get("gmtoffset") or 0)))
    indicators = result.get("indicators") or {}
    quotes = (indicators.get("quote") or [{}])[0]
    adjusted = (indicators.get("adjclose") or [{}])[0].get("adjclose") or []
    regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
    splits = []
    for event in ((result.get("events") or {}).get("splits") or {}).values():
        try:
            stamp, ratio = int(event["date"]), float(event["numerator"]) / float(event["denominator"])
            if not math.isfinite(ratio) or ratio <= 0:
                raise ValueError()
            splits.append((stamp, ratio))
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            raise ValueError(f"Yahoo Finance returned invalid split metadata for {ticker}; cached prices were preserved") from None
    live_day = None
    if not intraday and regular.get("start"):
        try:
            live_day = datetime.fromtimestamp(int(regular["start"]), tz).date().isoformat()
        except (TypeError, ValueError, OverflowError, OSError):
            live_day = None
    rows = {}
    for i, stamp in enumerate(result.get("timestamp") or []):
        values = {field: (quotes.get(field) or [])[i] if i < len(quotes.get(field) or []) else None
                  for field in ("open", "high", "low", "close", "volume")}
        # A holiday or partial provider row can contain nulls. Never fabricate bars.
        if stamp is None or any(type(values[f]) not in (float, int) or not math.isfinite(values[f]) or values[f] <= 0
                                for f in ("open", "high", "low", "close")):
            continue
        stamp = int(stamp)
        if intraday and regular.get("start") and regular.get("end"):
            # Yahoo can append a live quote separately from its candle. Merge
            # it into that candle and omit the closing snapshot outside session.
            if stamp >= int(regular["end"]):
                continue
            if stamp >= int(regular["start"]):
                seconds = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600}[interval]
                stamp = int(regular["start"]) + (stamp - int(regular["start"])) // seconds * seconds
        moment = datetime.fromtimestamp(stamp, tz)
        day = moment.isoformat(timespec="seconds") if intraday else moment.date().isoformat()
        adj = adjusted[i] if i < len(adjusted) else None
        volume = values["volume"]
        # Yahoo OHLC is already split-adjusted. Recover the nominal historical
        # price for execution baselines, keeping adjusted close separately.
        factor = 1 if intraday else math.prod(ratio for split_date, ratio in splits if stamp < split_date)
        previous = rows.get(day)
        rows[day] = {"date": day, **{f: str(values[f] * factor) for f in ("open", "high", "low", "close")},
                     "volume": str(volume) if type(volume) in (int, float) and math.isfinite(volume) and volume >= 0 else "",
                     "adjusted_close": str(adj) if type(adj) in (int, float) and math.isfinite(adj) and adj > 0 else ""}
        if not intraday and day == live_day:
            # Yahoo's still-forming daily bar can briefly report a last price
            # outside its own high/low (common right after the open). Those
            # trades happened, so widen the live bar's range instead of letting
            # validation reject the ticker's whole history and fresh quote.
            # Closed historical bars stay strictly validated.
            prices = [float(rows[day][f]) for f in ("open", "high", "low", "close")]
            rows[day]["high"], rows[day]["low"] = str(max(prices)), str(min(prices))
        if intraday:
            rows[day]["timestamp"] = str(int(stamp))
            if previous:
                rows[day].update(open=previous["open"], high=str(max(float(previous["high"]), float(rows[day]["high"]))),
                                 low=str(min(float(previous["low"]), float(rows[day]["low"]))),
                                 volume=str(max(float(previous["volume"]), float(rows[day]["volume"]))) if previous["volume"] and rows[day]["volume"] else previous["volume"] or rows[day]["volume"])
    if not rows:
        raise ValueError(f"Yahoo Finance returned no complete {interval} price bars for {ticker}. Check the symbol or try again later.")
    return sorted(rows.values(), key=lambda row: int(row["timestamp"]) if intraday else row["date"]), {"currency": meta.get("currency", ""), "timezone": str(tz),
                                           "url": f"https://finance.yahoo.com/quote/{quote(ticker, safe='')}/history/", "interval": interval,
                                           "history_range": YAHOO_INTERVALS[interval][0], "cache_seconds": str(YAHOO_INTERVALS[interval][1]),
                                           "quote_price": str(meta.get("regularMarketPrice") or ""), "quote_timestamp": str(meta.get("regularMarketTime") or ""),
                                           "regular_start": str(regular.get("start") or ""), "regular_end": str(regular.get("end") or ""),
                                           "company_name": str(meta.get("longName") or meta.get("shortName") or ""),
                                           "ohlc_basis": "provider-intraday-v1" if intraday else "nominal-v1"}


def refresh_prices(store, ticker, source, *, use_cache=False, interval="1d"):
    ticker = ticker.upper().strip()
    if not ticker or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in ticker):
        raise ValueError("Invalid ticker")
    price_cache_base(ticker, source, interval)
    interval = "1d" if interval in {"1wk", "1mo"} else interval
    start = (store.today() - timedelta(days=365 * 5)).isoformat()
    details = {}
    if source == "yahoo":
        cache = price_cache_base(ticker, source, interval)
        saved = store.rows(cache + "-source.csv")
        basis = "nominal-v1" if interval == "1d" else "provider-intraday-v1"
        if use_cache and saved and saved[0].get("ohlc_basis") == basis and store.rows(cache + ".csv"):
            try:
                age = datetime.now(timezone.utc) - datetime.fromisoformat(saved[0]["fetched"])
                if timedelta(0) <= age < timedelta(seconds=YAHOO_INTERVALS[interval][1]):
                    return {"cached": True, "ticker": ticker, "interval": interval}
            except (ValueError, KeyError, TypeError):
                pass
        rows, details = yahoo_prices(ticker, interval)
        if interval != "1d":
            with store.lock:
                store.put_rows(cache + ".csv", rows, SCHEMAS["prices"] + ["timestamp"])
                store.put_rows(cache + "-source.csv", [{"source": "yahoo", "fetched": now(),
                               "adjustment": "Intraday OHLC and volume as supplied by Yahoo Finance", **details}])
            return {"rows": len(rows), "ticker": ticker, "interval": interval}
    elif source == "tiingo":
        key = os.environ.get("TIINGO_API_KEY", "")
        if not key:
            raise ValueError("This needs TIINGO_API_KEY in the server environment, or import a price CSV")
        result = fetch_json(f"https://api.tiingo.com/tiingo/daily/{ticker}/prices?" + urlencode({"startDate": start}), {"Authorization": "Token " + key})
        if not isinstance(result, list) or not result:
            raise ValueError("Tiingo returned no historical prices")
        rows = [{"date": r["date"][:10], **{f: str(r[f]) for f in ("open", "high", "low", "close", "volume")}, "adjusted_close": str(r["adjClose"])} for r in result]
    elif source == "fmp":
        key = os.environ.get("FMP_API_KEY", "")
        if not key:
            raise ValueError("This needs FMP_API_KEY in the server environment, or import a price CSV")
        result = fetch_json("https://financialmodelingprep.com/stable/historical-price-eod/full?" + urlencode({"symbol": ticker, "from": start, "apikey": key}))
        if not isinstance(result, list) or not result:
            raise ValueError("FMP returned no history for this symbol; free-tier coverage may be limited")
        # Do not label a split-adjusted close as dividend-adjusted total return.
        rows = [{"date": r["date"], **{f: str(r[f]) for f in ("open", "high", "low", "close", "volume")}, "adjusted_close": str(r.get("adjClose", ""))} for r in result]
    else:
        raise ValueError("Choose yahoo, tiingo or fmp; local CSVs are imported directly")
    adjustment = {"yahoo": "Yahoo OHLC restored to nominal historical prices using reported splits; adjusted close includes splits/dividends when supplied",
                  "tiingo": "split and dividend adjusted close", "fmp": "provider adjusted close when supplied; raw OHLC"}[source]
    # Provider responses are caches, not user exports. Validate before replacing
    # anything, then update the selected-history pointer under the store lock.
    rows = parse_csv("prices", csv_text(rows, SCHEMAS["prices"]))
    cache = price_cache_base(ticker, source)
    metadata = [{"source": source, "fetched": now(), "adjustment": adjustment, **details}]
    with store.lock:
        store.put_rows(cache + ".csv", rows, SCHEMAS["prices"])
        store.put_rows(cache + "-source.csv", metadata)
        activate(store, ticker, source)
    return {"rows": len(rows), "ticker": ticker, "interval": interval}


def refresh_many(store, tickers=None, use_cache=False, progress=None):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from .quotes import latest_quote
    if tickers is None:
        tickers = [r["ticker"] for r in store.snapshot()["positions"] if r["asset_type"] not in {"cash", "money_market"} and r.get('active_ticker') != 'false']
        tickers += [r["ticker"] for r in store.rows("watchlist.csv")] + ["SPY"]
    if not isinstance(tickers, list) or len(tickers) > 200:
        raise ValueError("Choose at most 200 tickers to refresh")
    tickers = sorted(set(str(t).upper().strip() for t in tickers))
    for ticker in tickers:
        price_cache_base(ticker, "yahoo")
    results, errors = {}, {}
    total = len(tickers)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(refresh_prices, store, t, "yahoo", use_cache=use_cache): t for t in tickers}
        done = 0
        for future in as_completed(futures):
            ticker = futures[future]
            try:
                results[ticker] = future.result()
            except ValueError as exc:
                errors[ticker] = str(exc)
            done += 1
            if progress is not None:
                progress(done, total, ticker)
    return {"results": results, "errors": errors, "quotes": {t: latest_quote(store, t) for t in tickers}}


def symbol_search(query):
    query = str(query).strip()
    if not 1 <= len(query) <= 80:
        raise ValueError("Enter a ticker or company name (up to 80 characters)")
    result = fetch_json("https://query1.finance.yahoo.com/v1/finance/search?" + urlencode({"q": query, "quotesCount": 10, "newsCount": 0}), {"User-Agent": "Mozilla/5.0"})
    return [{"ticker": r["symbol"], "name": r.get("longname") or r.get("shortname") or r["symbol"], "exchange": r.get("exchange", "")}
            for r in result.get("quotes", []) if r.get("symbol") and r.get("quoteType") in {"EQUITY", "ETF", "MUTUALFUND", "INDEX"}
            and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in r["symbol"])]


# Fixed, transparent SIC ranges; ambiguous and unmapped codes remain unclassified.
# When ranges overlap, the narrowest one wins (e.g. 3711 cars inside 3700-3799 transportation equipment).
SIC_SECTORS = [(100, 999, "Consumer Staples"), (1000, 1499, "Materials"), (1300, 1399, "Energy"),
               (1500, 1799, "Industrials"), (2000, 2199, "Consumer Staples"), (2200, 2399, "Consumer Discretionary"),
               (2800, 2829, "Materials"), (2830, 2839, "Healthcare"), (2900, 2999, "Energy"),
               (3500, 3599, "Industrials"), (3570, 3579, "Technology"), (3660, 3699, "Technology"),
               (3840, 3859, "Healthcare"), (4000, 4799, "Industrials"), (4800, 4899, "Communication Services"),
               (4900, 4999, "Utilities"), (5000, 5199, "Industrials"), (5200, 5999, "Consumer Discretionary"),
               (6000, 6499, "Financials"), (6500, 6599, "Real Estate"), (6700, 6799, "Financials"),
               (7000, 7299, "Consumer Discretionary"), (7370, 7379, "Technology"), (8000, 8099, "Healthcare"),
               # Added later; these only fill codes the ranges above left unclassified.
               (2400, 2499, "Materials"), (2500, 2599, "Consumer Discretionary"), (2600, 2699, "Materials"),
               (2700, 2799, "Communication Services"), (2840, 2849, "Consumer Staples"), (2850, 2899, "Materials"),
               (3000, 3099, "Materials"), (3010, 3011, "Consumer Discretionary"), (3020, 3021, "Consumer Discretionary"),
               (3100, 3199, "Consumer Discretionary"), (3200, 3399, "Materials"), (3400, 3499, "Industrials"),
               (3600, 3649, "Industrials"), (3630, 3639, "Consumer Discretionary"), (3650, 3659, "Consumer Discretionary"),
               (3700, 3799, "Industrials"), (3710, 3719, "Consumer Discretionary"), (3750, 3751, "Consumer Discretionary"),
               (3800, 3839, "Technology"), (3810, 3812, "Industrials"), (3826, 3826, "Healthcare"),
               (3860, 3869, "Technology"), (3870, 3879, "Consumer Discretionary"), (3900, 3999, "Consumer Discretionary"),
               (7300, 7369, "Industrials"), (7310, 7319, "Communication Services"), (7380, 7399, "Industrials"),
               (7500, 7699, "Industrials"), (7800, 7899, "Communication Services"), (7900, 7999, "Consumer Discretionary"),
               (8100, 8199, "Industrials"), (8200, 8299, "Consumer Discretionary"), (8700, 8799, "Industrials"),
               (8731, 8731, "Healthcare")]


def sic_sector(sic, mapping=None):
    """Broad sector for an SEC SIC code; the narrowest matching range wins."""
    ranges = SIC_SECTORS if mapping is None else [(int(r["sic_from"]), int(r["sic_through"]), r["sector"]) for r in mapping]
    matching = [(hi - lo, sector) for lo, hi, sector in ranges if lo <= sic <= hi]
    return min(matching)[1] if matching else "unclassified"


def _sic_mapping(store):
    """The saved SIC ranges, plus any built-in range added since they were saved. Call with store.lock held."""
    mapping = store.rows("sic-sectors.csv")
    saved = {(r["sic_from"], r["sic_through"]) for r in mapping}
    added = [{"sic_from": str(lo), "sic_through": str(hi), "sector": sector} for lo, hi, sector in SIC_SECTORS
             if (str(lo), str(hi)) not in saved]
    if added:
        mapping = mapping + added
        store.put_rows("sic-sectors.csv", mapping)
    return mapping


def refresh_filings(store, ticker, *, max_age_seconds=0):
    user_agent = store.settings().get("sec_user_agent", "") or os.environ.get("SEC_USER_AGENT", "")
    if not user_agent or "@" not in user_agent:
        raise ValueError("This needs SEC_USER_AGENT identifying you and a contact email (SEC fair-access requirement)")
    headers = {"User-Agent": user_agent}
    sym = ticker.upper()
    if max_age_seconds > 0:
        with store.lock:
            status_row = next((r for r in store.rows("filings/status.csv") if r.get("ticker", "").upper() == sym), None)
            sector_row = next((r for r in store.rows("sectors.csv") if r.get("ticker", "").upper() == sym), None)
            existing_events = store.rows("filings/events.csv")
        if status_row and sector_row and status_row.get("checked_at"):
            try:
                checked_dt = datetime.fromisoformat(str(status_row["checked_at"]).replace("Z", "+00:00"))
                if checked_dt.tzinfo is None:
                    checked_dt = checked_dt.replace(tzinfo=timezone.utc)
                age = (datetime.now(timezone.utc) - checked_dt.astimezone(timezone.utc)).total_seconds()
                if 0 <= age <= max_age_seconds:
                    if sector_row.get("sector", "unclassified") == "unclassified" and str(sector_row.get("sic", "")).isdigit():
                        # A newer SIC table may cover this code now: re-derive locally, no SEC call needed.
                        with store.lock:
                            sector = sic_sector(int(sector_row["sic"]), _sic_mapping(store))
                            if sector != "unclassified":
                                sectors = {r["ticker"]: r for r in store.rows("sectors.csv")}
                                sector_row = sectors[sector_row["ticker"]] = {**sector_row, "sector": sector, "as_of": store.today().isoformat()}
                                store.put_rows("sectors.csv", list(sectors.values()))
                    return {
                        "ticker": ticker,
                        "filings": sum(r.get("ticker", "").upper() == sym for r in existing_events),
                        "sector": sector_row.get("sector", "unclassified"),
                        "cached": True,
                    }
            except ValueError:
                pass
    with store.lock:
        entries = store.rows("filings/tickers.csv")
    if not entries:
        raw = fetch_json("https://www.sec.gov/files/company_tickers.json", headers)
        entries = [{"ticker": r["ticker"], "cik": str(r["cik_str"]), "name": r["title"]} for r in raw.values()]
        with store.lock:
            if not store.rows("filings/tickers.csv"):
                store.put_rows("filings/tickers.csv", entries)
    company = next((r for r in entries if r["ticker"] == sym), None)
    if not company:
        raise ValueError("Ticker is not in SEC's company mapping; it stays unclassified")
    raw = fetch_json("https://data.sec.gov/submissions/CIK" + company["cik"].zfill(10) + ".json", headers)
    recent = raw.get("filings", {}).get("recent", {})
    required = ("accessionNumber", "form", "filingDate", "primaryDocument")
    if not all(k in recent for k in required) or len({len(recent[k]) for k in required}) != 1:
        raise ValueError("SEC submission schema did not match the expected fields")
    sic = int(raw.get("sic") or 0)
    with store.lock:
        old = {r["accession"]: r for r in store.rows("filings/events.csv")}
        events_changed = False
        # 8-K item codes ("2.02,9.01") say what a filing is about; reportDate is the period or event it covers.
        item_codes = recent.get("items") if len(recent.get("items") or []) == len(recent["accessionNumber"]) else None
        report_dates = recent.get("reportDate") if len(recent.get("reportDate") or []) == len(recent["accessionNumber"]) else None
        for i, accession in enumerate(recent["accessionNumber"]):
            form = recent["form"][i]
            if form not in {"10-Q", "10-K", "8-K", "20-F", "6-K"}:
                continue
            about = {"items": str(item_codes[i] or "") if item_codes else "", "report_date": str(report_dates[i] or "") if report_dates else ""}
            if accession in old and any(about[k] and not old[accession].get(k) for k in about):
                events_changed = True
                old[accession] = {**old[accession], **{k: v for k, v in about.items() if v}}
            if accession not in old:
                events_changed = True
                old[accession] = {
                    "ticker": sym,
                    "date": recent["filingDate"][i],
                    "form": form,
                    "accession": accession,
                    "first_seen": now(),
                    "url": f"https://www.sec.gov/Archives/edgar/data/{int(company['cik'])}/{accession.replace('-', '')}/{recent['primaryDocument'][i]}",
                    **about,
                }
        if events_changed:
            store.put_rows("filings/events.csv", [{**{"items": "", "report_date": ""}, **r} for r in sorted(old.values(), key=lambda r: r["date"])],
                           ["ticker", "date", "form", "accession", "url", "first_seen", "items", "report_date"])
        sector = sic_sector(sic, _sic_mapping(store))
        sectors = {r["ticker"]: r for r in store.rows("sectors.csv")}
        sectors[sym] = {"ticker": sym, "sic": str(sic), "sector": sector, "source": "SEC EDGAR fixed SIC mapping", "as_of": store.today().isoformat()}
        store.put_rows("sectors.csv", list(sectors.values()))
        refreshed = {r["ticker"]: r for r in store.rows("filings/status.csv")}
        refreshed[sym] = {"ticker": sym, "checked_at": now()}
        store.put_rows("filings/status.csv", list(refreshed.values()))
        total_filings = sum(r["ticker"] == sym for r in old.values())
    return {"ticker": ticker, "filings": total_filings, "sector": sector}


def adjusted_chart_rows(rows):
    """Normalize plotting bars without changing raw execution-price baselines."""
    if not rows or not all(r.get("adjusted_close") and number(r["close"]) > 0 for r in rows):
        return rows, False
    output = []
    for row in rows:
        factor = number(row["adjusted_close"]) / number(row["close"])
        output.append({**row, **{field: str(number(row[field]) * factor) for field in ("open", "high", "low", "close")}})
    return output, True


def prices_for_chart(store, ticker, source="", interval="1d", *, base_override=None):
    from .quotes import latest_quote
    if not source and interval in {'1m', '5m', '15m', '1h'}:
        source = 'yahoo'
    price_cache_base(ticker, source, interval)
    base = base_override or (price_cache_base(ticker, source, interval) if source else active_base(store, ticker))
    if source == 'local' and not store.path(base + '.csv').exists():
        base = f'prices/{ticker}'
    metadata = store.rows(base + "-source.csv")
    rows, adjusted = adjusted_chart_rows(store.rows(base + ".csv"))
    note = "OHLC adjusted for splits/dividends using the provider's adjusted close; volume as supplied." if adjusted else "Unadjusted OHLC: adjustment data is incomplete; splits/dividends may affect this chart."
    if interval in {"1m", "5m", "15m", "1h"}:
        note = "Regular-session intraday OHLC and volume as supplied by Yahoo Finance. Adjusted close is unavailable for most intraday series."
    if interval in {"1wk", "1mo"} and rows:
        if not adjusted:
            raise ValueError("Weekly and monthly candles need complete adjusted daily history")
        groups = {}
        for row in rows:
            day = date.fromisoformat(row["date"])
            key = (day - timedelta(days=day.weekday())).isoformat() if interval == "1wk" else row["date"][:7]
            groups.setdefault(key, []).append(row)
        rows = [{"date": group[0]["date"], "end_date": group[-1]["date"], "open": group[0]["open"], "high": str(max(number(r["high"]) for r in group)),
                 "low": str(min(number(r["low"]) for r in group)), "close": group[-1]["close"], "adjusted_close": group[-1]["adjusted_close"],
                 "volume": str(sum(number(r["volume"]) for r in group)) if all(r["volume"] for r in group) else ""}
                for group in groups.values()]
        note = "Candles aggregated from split/dividend-adjusted daily bars. First and current periods may contain a partial week/month."
    return {"rows": rows, "quote": latest_quote(store, ticker), "source": [{**m, "interval": interval} for m in metadata], "interval": interval,
            "adjusted": adjusted, "chart_note": note}


def event_study(store, ticker, events):
    if not events or len(events) > 500:
        raise ValueError("Confirm between 1 and 500 sourced events")
    price_data = {t: sorted(active_rows(store, t), key=lambda r: r["date"]) for t in {ticker, "SPY"}}
    if any(not rows for rows in price_data.values()):
        raise ValueError("This needs cached OHLC price history for the ticker and SPY")
    results, windows = [], []
    from datetime import datetime
    from zoneinfo import ZoneInfo
    for event in events:
        timestamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00"))
        if not timestamp.tzinfo or not str(event.get("source", "")).startswith("https://"):
            raise ValueError("Every event needs a timezone-aware timestamp and HTTPS source")
        eastern = timestamp.astimezone(ZoneInfo("America/New_York"))
        same_open = (eastern.hour, eastern.minute) < (9, 30)
        entry_date = eastern.date().isoformat()
        item = {"timestamp": event["timestamp"], "source": event["source"], "returns": {}}
        for symbol, rows in price_data.items():
            idx = next((i for i, r in enumerate(rows) if r["date"] > entry_date or (same_open and r["date"] == entry_date)), None)
            if idx is None:
                item["returns"][symbol] = None
                continue
            start = rows[idx]
            item["entry"] = start["date"]
            output = {}
            for days in (1, 5, 20):
                end_idx = idx + days - 1
                finish = rows[end_idx] if end_idx < len(rows) else None
                if finish and start.get("adjusted_close") and finish.get("adjusted_close") and float(start["close"]) > 0:
                    adjusted_open = float(start["open"]) * float(start["adjusted_close"]) / float(start["close"])
                    output[str(days)] = (float(finish["adjusted_close"]) / adjusted_open - 1) * 100 if adjusted_open > 0 else None
                else:
                    output[str(days)] = None
            item["returns"][symbol] = output
            if symbol == ticker:
                end_idx = min(idx + 19, len(rows) - 1)
                windows.append((start["date"], rows[end_idx]["date"]))
        results.append(item)
    independent, last_end = 0, ""
    for start, end in sorted(windows):
        if start > last_end:
            independent += 1
            last_end = end
    summary = {}
    for symbol in price_data:
        summary[symbol] = {}
        for days in (1, 5, 20):
            vals = [r["returns"][symbol][str(days)] for r in results if r["returns"][symbol] and r["returns"][symbol][str(days)] is not None]
            summary[symbol][str(days)] = {"n": len(vals), "median": statistics.median(vals) if vals else None, "min": min(vals) if vals else None, "max": max(vals) if vals else None}
    return {"events": results, "summary": summary, "total": len(events), "independent_episodes": independent,
            "warning": "Too few independent episodes to trust" if independent < 10 else "Historical association; event selection is not causal evidence",
            "return_type": "Split/dividend-adjusted open-to-close returns; unavailable without adjusted close at both endpoints"}


def decision_scorecard(store):
    """Score only observable baselines and filled amounts; expose each assumption."""
    from datetime import datetime
    from calendar import monthrange
    records = []
    def horizon(day, months):
        year = day.year + (day.month - 1 + months) // 12
        month = (day.month - 1 + months) % 12 + 1
        return day.replace(year=year, month=month, day=min(day.day, monthrange(year, month)[1]))
    def growth(symbol, baseline_date, baseline_price, end):
        rows = active_rows(store, symbol)
        start = next((r for r in rows if r['date'] == baseline_date), None)
        finish = next((r for r in rows if r['date'] >= end.isoformat()), None)
        if not start or not finish or not start['adjusted_close'] or not finish['adjusted_close']:
            return None
        adjusted_baseline = float(baseline_price) * float(start['adjusted_close']) / float(start['close'])
        return float(finish['adjusted_close']) / adjusted_baseline - 1 if adjusted_baseline else None
    today = store.today()
    for entry in store.journal():
        if entry['action'] == 'watch':
            continue
        fills = [e for e in entry['events'] if e['type'] == 'fill']
        if entry['action'] != 'hold' and not fills:
            records.append({'decision_id':entry['id'], 'ticker':entry['ticker'], 'status':'Not scored: no execution recorded', 'horizons':[]})
            continue
        row = {'decision_id':entry['id'], 'ticker':entry['ticker'], 'action':entry['action'], 'date':entry['date'], 'status':'Evaluated where adjusted history is available', 'horizons':[]}
        for months in (3, 6, 12):
            target = horizon(date.fromisoformat(entry['date']), months)
            result = {'months':months, 'target':target.isoformat(), 'ticker_return_pct':None, 'spy_return_pct':None, 'vs_doing_nothing':None, 'vs_spy':None, 'reinvest_spy_vs_holding':None}
            if target > today:
                result['status'] = 'Not due yet'
            elif not entry['price'] or not entry['price_as_of'] or not entry['spy'] or not entry['spy_as_of']:
                result['status'] = 'Missing recorded baseline'
            else:
                stock = growth(entry['ticker'], entry['price_as_of'], entry['price'], target)
                spy = growth('SPY', entry['spy_as_of'], entry['spy'], target)
                result.update(ticker_return_pct=stock*100 if stock is not None else None, spy_return_pct=spy*100 if spy is not None else None)
                if stock is None or spy is None:
                    result['status'] = 'Needs adjusted price history through horizon'
                elif entry['action'] == 'hold':
                    result.update(status='Reviewed hold · percentage points', vs_doing_nothing=0, vs_spy=(stock-spy)*100)
                else:
                    delta, benchmark, reinvested, complete = 0., 0., 0., True
                    for fill in fills:
                        if fill['date'] > target.isoformat():
                            continue
                        change = growth(entry['ticker'], fill['date'], fill['price'], target)
                        spy_rows = active_rows(store, 'SPY')
                        baseline = next((r for r in spy_rows if r['date'] == fill['date']), None)
                        alternative = growth('SPY', fill['date'], baseline['close'], target) if baseline else None
                        if change is None or alternative is None:
                            complete=False; break
                        amount = float(fill['shares'])*float(fill['price'])
                        if entry['action'] == 'add':
                            delta += amount*change
                            benchmark += amount*(change-alternative)
                        else:
                            delta -= amount*change
                            benchmark -= amount*alternative
                            reinvested += amount*(alternative-change)
                    if complete:
                        result.update(status='Recorded fills · dollars; idle cash return assumed zero', vs_doing_nothing=delta, vs_spy=benchmark,
                                      reinvest_spy_vs_holding=reinvested if entry['action'] in {'sell', 'trim'} else None)
                    else:
                        result['status']='Needs adjusted history for every recorded fill'
            row['horizons'].append(result)
        records.append(row)
    return {'records':records, 'assumptions':['Returns use recorded prices adjusted by cached daily dividend/split factors.','End value uses first available trading close on or after each horizon; missing history is never filled.','Unexecuted proposals are not scored as trades. Fees, taxes and cash interest are excluded.','Trade counterfactual: buy versus retaining cash; sell/trim versus retaining the sold shares.','For sell/trim, cash vs SPY compares idle proceeds with investing those proceeds in SPY. The separate reinvest-in-SPY column compares that hypothetical exit with keeping the sold shares.']}


def portfolio_what_if(store, start, end, cap_largest_pct=None):
    """Today's holdings replayed backward, with explicit coverage and selection bias."""
    from .portfolio import portfolio
    if date.fromisoformat(start) >= date.fromisoformat(end):
        raise ValueError("Start date must be before end date")
    p = portfolio(store)
    values, skipped = [], []
    for holding in p['holdings']:
        if holding['asset_type'] in {'cash','money_market'}:
            values.append({'ticker':holding['ticker'], 'weight':holding['weight_total'], 'return_pct':0})
            continue
        prices = active_rows(store, holding['ticker'])
        first = next((r for r in prices if r['date'] >= start), None)
        last = next((r for r in reversed(prices) if r['date'] <= end), None)
        if not first or not last or first['date'] >= last['date'] or not first['adjusted_close'] or not last['adjusted_close']:
            skipped.append(holding['ticker']); continue
        values.append({'ticker':holding['ticker'], 'weight':holding['weight_total'], 'return_pct':(float(last['adjusted_close'])/float(first['adjusted_close'])-1)*100})
    total_return = sum(r['weight']/100*r['return_pct'] for r in values) if not skipped and p['values_complete'] else None
    spy = active_rows(store, 'SPY')
    first = next((r for r in spy if r['date'] >= start), None)
    last = next((r for r in reversed(spy) if r['date'] <= end), None)
    benchmark = (float(last['adjusted_close'])/float(first['adjusted_close'])-1)*100 if first and last and first['adjusted_close'] and last['adjusted_close'] else None
    capped_return, released_cash = None, None
    if cap_largest_pct not in (None, ""):
        cap = float(cap_largest_pct)
        if not 0 < cap <= 100:
            raise ValueError("Position cap must be between 0 and 100 percent")
        largest = max((r for r in values if any(h['ticker'] == r['ticker'] and h['asset_type'] not in {'cash','money_market'} for h in p['holdings'])), key=lambda r:r['weight'] or 0, default=None)
        if largest and total_return is not None:
            released_cash = max(0, largest['weight'] - cap)
            capped_return = total_return - released_cash/100*largest['return_pct']
    return {'start':start,'end':end,'return_pct':total_return,'spy_return_pct':benchmark,'capped_return_pct':capped_return,'released_cash_pct':released_cash,'holdings':values,'missing':skipped,
            'warning':"Survivorship and selection bias: this replays today's holdings and weights backward. Cash earns zero; fees and taxes excluded."}
