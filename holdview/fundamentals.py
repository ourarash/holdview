"""Normalized fundamentals, SEC XBRL companyfacts, and earnings calendar sync."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .news import (
    FINNHUB_BASE,
    RateLimitError,
    _call_fetcher,
    _pace_finnhub,
    default_tickers,
    sanitize_error,
    sanitize_url,
)
from .portfolio import digest
from .store import now

SEC_COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
FMP_BASE = "https://financialmodelingprep.com/stable"
STALE_SECONDS = 86400
MAX_SLICE_BYTES = 4000

DURATION_METRICS = {
    "revenue_latest": (
        "USD",
        [
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "SalesRevenueNet",
            "Revenues",
            "RevenueFromContractWithCustomerIncludingAssessedTax",
        ],
    ),
    "net_income_latest": ("USD", ["NetIncomeLoss", "ProfitLoss"]),
    "diluted_eps_latest": (
        "USD/shares",
        ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    ),
    "diluted_shares_latest": (
        "shares",
        ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    ),
}

NONCURRENT_DEBT_TAGS = {
    "LongTermDebtNoncurrent",
    "LongTermDebtAndCapitalLeaseObligationsNoncurrent",
    # Companies that borrow through notes (Oracle, for one) report "notes payable" instead of "debt".
    # These are added to a current figure only when both are on the same balance-sheet date.
    "LongTermNotesAndLoans",
    "LongTermNotesPayable",
}
FLOW_TOTAL_METRICS = {"revenue_latest", "net_income_latest"}

INSTANT_METRICS = {
    "cash_latest": (
        "USD",
        [
            "CashAndCashEquivalentsAtCarryingValue",
            "CashCashEquivalentsAndShortTermInvestments",
            "Cash",
        ],
    ),
    "long_term_debt_latest": (
        "USD",
        [
            "LongTermDebtNoncurrent",
            "LongTermDebtAndCapitalLeaseObligationsNoncurrent",
            "LongTermNotesAndLoans",
            "LongTermNotesPayable",
            "LongTermDebt",
        ],
    ),
    "debt_current_latest": (
        "USD",
        ["DebtCurrent", "ShortTermBorrowings", "LongTermDebtCurrent", "NotesPayableCurrent"],
    ),
}

ANNUAL_FORMS = {"10-K", "10-K/A"}
QUARTER_OR_ANNUAL_FORMS = {"10-Q", "10-Q/A", "10-K", "10-K/A"}
CALENDAR_FIELDS = ["ticker", "date", "status", "source", "confirmed_at", "fetched_at"]


class PlanUnavailableError(ValueError):
    """Raised when an optional third-party API endpoint is outside the configured plan."""

    def __init__(self, message, code=403):
        super().__init__(message)
        self.code = code


def _finnhub_key():
    return str(os.environ.get("FINNHUB_API_KEY", "") or "").strip()


def _fmp_key():
    return str(os.environ.get("FMP_API_KEY", "") or "").strip()


def _is_stale(timestamp, *, max_age_seconds=STALE_SECONDS):
    if not timestamp:
        return True
    try:
        dt = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - dt.astimezone(timezone.utc)).total_seconds()
        return age > max_age_seconds
    except ValueError:
        return True


def _fetch_json_api(url, *, headers=None, fetcher=None, timeout=15):
    """Fetch JSON over urllib or an injected test fetcher, tagging HTTP 402/403/429."""
    if fetcher is not None:
        raw = _call_fetcher(fetcher, url, headers=headers)
        if isinstance(raw, (bytes, bytearray)):
            return json.loads(raw.decode("utf-8"))
        if isinstance(raw, str):
            return json.loads(raw)
        return raw

    req_headers = {"User-Agent": "Holdview/1.0", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    try:
        with urlopen(Request(url, headers=req_headers), timeout=timeout) as resp:
            payload = resp.read(25_000_001)
        if len(payload) > 25_000_000:
            raise ValueError("Response too large")
        return json.loads(payload.decode("utf-8"))
    except HTTPError as exc:
        if exc.code == 429:
            raise RateLimitError(f"Rate limited (HTTP 429) on {sanitize_url(url)}") from None
        if exc.code in (401, 402, 403):
            raise PlanUnavailableError(f"Unavailable on current API plan (HTTP {exc.code})", code=exc.code) from None
        raise ValueError(f"HTTP {exc.code} fetching {sanitize_url(url)}") from None
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ValueError(sanitize_error(exc)) from None


def _parse_iso_date(value):
    text = str(value or "").strip()[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _is_number(val):
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _metric_currency(unit):
    if unit in {"USD", "USD/shares"}:
        return "USD"
    return None


def _select_duration_entries(facts_us_gaap, unit, tags, *, min_days, max_days, allowed_forms):
    """Collect valid SEC XBRL duration entries sorted newest-period and latest-amendment first."""
    candidates = []
    for tag_idx, tag in enumerate(tags):
        tag_obj = facts_us_gaap.get(tag)
        if not isinstance(tag_obj, dict):
            continue
        units = tag_obj.get("units") or {}
        rows = units.get(unit)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            form = str(row.get("form") or "").upper()
            if form not in allowed_forms:
                continue
            val = row.get("val")
            if not _is_number(val):
                continue
            start_d = _parse_iso_date(row.get("start"))
            end_d = _parse_iso_date(row.get("end"))
            filed_d = _parse_iso_date(row.get("filed"))
            if not start_d or not end_d or not filed_d:
                continue
            days = (end_d - start_d).days
            if not (min_days <= days <= max_days):
                continue
            accn = str(row.get("accn") or "").strip()
            candidates.append(
                {
                    "sort_key": (end_d.isoformat(), filed_d.isoformat(), accn, -tag_idx),
                    "entry": {
                        "value": float(val),
                        "currency": _metric_currency(unit),
                        "unit": unit,
                        "period_start": start_d.isoformat(),
                        "period_end": end_d.isoformat(),
                        "filed": filed_d.isoformat(),
                        "form": form,
                        "accession": accn,
                        "xbrl_tag": tag,
                        "source": "sec_xbrl",
                    },
                    "end_date": end_d,
                }
            )
    candidates.sort(key=lambda c: c["sort_key"], reverse=True)
    return candidates


def _select_instant_entry(facts_us_gaap, unit, tags):
    """Pick the latest instantaneous balance-sheet XBRL fact with no period_start."""
    candidates = []
    for tag_idx, tag in enumerate(tags):
        tag_obj = facts_us_gaap.get(tag)
        if not isinstance(tag_obj, dict):
            continue
        rows = (tag_obj.get("units") or {}).get(unit)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            form = str(row.get("form") or "").upper()
            if form not in QUARTER_OR_ANNUAL_FORMS or row.get("start"):
                continue
            val = row.get("val")
            if not _is_number(val):
                continue
            end_d = _parse_iso_date(row.get("end"))
            filed_d = _parse_iso_date(row.get("filed"))
            if not end_d or not filed_d:
                continue
            accn = str(row.get("accn") or "").strip()
            candidates.append(
                {
                    "sort_key": (end_d.isoformat(), filed_d.isoformat(), accn, -tag_idx),
                    "entry": {
                        "value": float(val),
                        "currency": _metric_currency(unit),
                        "unit": unit,
                        "period_start": None,
                        "period_end": end_d.isoformat(),
                        "filed": filed_d.isoformat(),
                        "form": form,
                        "accession": accn,
                        "xbrl_tag": tag,
                        "source": "sec_xbrl",
                    },
                }
            )
    candidates.sort(key=lambda c: c["sort_key"], reverse=True)
    return candidates[0]["entry"] if candidates else None


def _non_stock_symbols(store):
    positions = store.snapshot().get("positions") or []
    return {
        str(r.get("ticker") or "").upper()
        for r in positions
        if r.get("asset_type") in {"cash", "money_market", "etf", "bond_fund"} and r.get("ticker")
    }


def _derive_q4_from_annual(us_gaap, unit, ann_cand):
    """Derive discrete Q4 from full-year 10-K minus 9M 10-Q YTD for flow totals when aligned."""
    ann_entry = ann_cand["entry"]
    ann_end = ann_cand["end_date"]
    tag = ann_entry["xbrl_tag"]
    ytd_cands = _select_duration_entries(
        us_gaap, unit, [tag], min_days=255, max_days=285, allowed_forms={"10-Q", "10-Q/A"}
    )
    for ytd in ytd_cands:
        gap = (ann_end - ytd["end_date"]).days
        if 75 <= gap <= 105:
            q4_val = round(ann_entry["value"] - ytd["entry"]["value"], 6)
            return {
                "sort_key": (ann_end.isoformat(), ann_entry["filed"], ann_entry["accession"], 1),
                "end_date": ann_end,
                "entry": {
                    "value": q4_val,
                    "currency": ann_entry["currency"],
                    "unit": unit,
                    "period_start": (ytd["end_date"] + timedelta(days=1)).isoformat(),
                    "period_end": ann_entry["period_end"],
                    "filed": ann_entry["filed"],
                    "form": ann_entry["form"],
                    "accession": ann_entry["accession"],
                    "xbrl_tag": tag,
                    "source": "sec_xbrl",
                    "derived_q4": True,
                },
            }
    return None


def _compute_yoy(candidates):
    """Compute YoY % change from the latest discrete quarterly fact against ~1y earlier."""
    if not candidates:
        return None
    latest = candidates[0]
    latest_val = latest["entry"]["value"]
    latest_end = latest["end_date"]
    for prev in candidates[1:]:
        gap = (latest_end - prev["end_date"]).days
        if 340 <= gap <= 390:
            prev_val = prev["entry"]["value"]
            if prev_val:
                pct = round(((latest_val - prev_val) / abs(prev_val)) * 100.0, 2)
                return {
                    "value": pct,
                    "currency": None,
                    "unit": "%",
                    "period_start": latest["entry"]["period_start"],
                    "period_end": latest["entry"]["period_end"],
                    "filed": latest["entry"]["filed"],
                    "form": latest["entry"]["form"],
                    "accession": latest["entry"]["accession"],
                    "xbrl_tag": latest["entry"]["xbrl_tag"],
                    "source": "sec_xbrl",
                    "period_type": "quarter_yoy",
                }
    return None


HISTORY_QUARTERS = 8


def _quarter_history(candidates, *, size=HISTORY_QUARTERS):
    """Return the last `size` quarterly values, oldest first, with None-valued gaps for missing quarters.

    `candidates` is sorted newest period and latest filing first, so the first hit per period is the
    most recently filed (restated) value. Periods whose ends fall within 15 days are the same quarter.
    """
    distinct = []
    for cand in candidates:
        end = cand["end_date"]
        if any(abs((end - kept["end_date"]).days) <= 15 for kept in distinct):
            continue
        distinct.append(cand)
        if len(distinct) >= size:
            break
    if not distinct:
        return []
    latest_end = distinct[0]["end_date"]
    # Keep only quarters inside the window that `size` consecutive quarters would cover.
    window_days = int((size - 1) * 91.3) + 20
    distinct = [c for c in distinct if (latest_end - c["end_date"]).days <= window_days]
    distinct.reverse()
    slots = []
    for idx, cand in enumerate(distinct):
        if idx:
            gap_days = (cand["end_date"] - distinct[idx - 1]["end_date"]).days
            missing = max(0, round(gap_days / 91.3) - 1)
            slots.extend({"period_end": None, "value": None} for _ in range(missing))
        entry = cand["entry"]
        slots.append({
            "period_end": entry["period_end"],
            "value": entry["value"],
            **({"derived_q4": True} if entry.get("derived_q4") else {}),
        })
    return slots[-size:]


CASH_FLOW_TAGS = {
    "revenue": DURATION_METRICS["revenue_latest"][1],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capital_spending": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "stock_pay": ["ShareBasedCompensation"],
}
# Each group holds alternative names for one balance-sheet line, so only one per group is counted.
INVESTMENT_TAGS = (
    ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    ["MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent"],
)


def _near(day, other, slack=15):
    return abs((day - other).days) <= slack


def _latest_twelve_months(us_gaap, tags, annual):
    """Last full year, plus this year so far, minus the same months a year earlier."""
    start, end = _parse_iso_date(annual["entry"]["period_start"]), annual["end_date"]
    partial = _select_duration_entries(us_gaap, "USD", tags, min_days=75, max_days=290, allowed_forms={"10-Q", "10-Q/A"})
    current = next((c for c in partial if c["end_date"] > end and _near(_parse_iso_date(c["entry"]["period_start"]), end)), None)
    if current is None:
        return {"value": annual["entry"]["value"], "period_end": annual["entry"]["period_end"]}
    before = next((c for c in partial if _near(c["end_date"], current["end_date"] - timedelta(days=365))
                   and _near(_parse_iso_date(c["entry"]["period_start"]), start)), None)
    if before is None:
        return None
    return {"value": annual["entry"]["value"] + current["entry"]["value"] - before["entry"]["value"],
            "period_end": current["entry"]["period_end"]}


def cash_flow_history(payload, *, size=6):
    """Yearly and latest-twelve-month sales, operating cash flow and capital spending from SEC companyfacts.

    10-Q cash flow is reported year to date, so single quarters are not available. A year is kept only when
    all three figures exist for it.
    """
    us_gaap = ((payload or {}).get("facts") or {}).get("us-gaap") or {}
    if not isinstance(us_gaap, dict):
        return {}
    annual = {}
    for name, tags in CASH_FLOW_TAGS.items():
        kept = []
        for cand in _select_duration_entries(us_gaap, "USD", tags, min_days=330, max_days=385, allowed_forms=ANNUAL_FORMS):
            if not any(_near(cand["end_date"], k["end_date"]) for k in kept):
                kept.append(cand)
        annual[name] = kept
    needed = ("revenue", "operating_cash_flow", "capital_spending")
    years = []
    for cand in annual["revenue"][: size + 2]:
        row = {"period_end": cand["entry"]["period_end"]}
        for name in CASH_FLOW_TAGS:
            hit = next((c for c in annual[name] if _near(c["end_date"], cand["end_date"])), None)
            row[name] = hit["entry"]["value"] if hit else None
        if all(row[n] is not None for n in needed) and row["revenue"] > 0:
            years.append(row)
    years = sorted(years, key=lambda r: r["period_end"])[-size:]
    latest = {}
    if years and annual["revenue"] and years[-1]["period_end"] == annual["revenue"][0]["entry"]["period_end"]:
        found = {}
        for name, tags in CASH_FLOW_TAGS.items():
            newest = annual[name][0] if annual[name] else None
            if newest and _near(newest["end_date"], annual["revenue"][0]["end_date"]):
                found[name] = _latest_twelve_months(us_gaap, tags, newest)
        ends = {found[n]["period_end"] for n in needed if found.get(n)}
        if all(found.get(n) for n in needed) and len(ends) == 1 and found["revenue"]["value"] > 0:
            end = ends.pop()
            latest = {"period_end": end, **{n: found[n]["value"] for n in needed}}
            pay = found.get("stock_pay")
            latest["stock_pay"] = pay["value"] if pay and pay["period_end"] == end else None
    investments = [hit for hit in (_select_instant_entry(us_gaap, "USD", tags) for tags in INVESTMENT_TAGS) if hit]
    return {"years": years, "latest": latest,
            "investments": [{k: h[k] for k in ("value", "period_end", "xbrl_tag")} for h in investments]}


def normalize_sec_companyfacts(payload):
    """Normalize SEC EDGAR companyfacts JSON into quarterly, annual, and balance-sheet metrics."""
    us_gaap = ((payload or {}).get("facts") or {}).get("us-gaap") or {}
    if not isinstance(us_gaap, dict):
        return {}, {}, ""

    metrics = {}
    annual_metrics = {}
    latest_accession = ""
    latest_filed = ""

    def _track_accn(entry):
        nonlocal latest_accession, latest_filed
        if not entry:
            return
        filed = str(entry.get("filed") or "")
        accn = str(entry.get("accession") or "")
        if accn and (filed, accn) > (latest_filed, latest_accession):
            latest_filed, latest_accession = filed, accn

    for name, (unit, tags) in DURATION_METRICS.items():
        q_cands = _select_duration_entries(
            us_gaap, unit, tags, min_days=75, max_days=105, allowed_forms=QUARTER_OR_ANNUAL_FORMS
        )
        ann_cands = _select_duration_entries(
            us_gaap, unit, tags, min_days=330, max_days=385, allowed_forms=ANNUAL_FORMS
        )
        if ann_cands:
            annual_metrics[name] = {**ann_cands[0]["entry"], "period_type": "annual"}
            _track_accn(annual_metrics[name])
            if name in FLOW_TOTAL_METRICS:
                for ann_item in ann_cands[:3]:
                    if not any(abs((ann_item["end_date"] - q["end_date"]).days) <= 15 for q in q_cands):
                        derived = _derive_q4_from_annual(us_gaap, unit, ann_item)
                        if derived is not None:
                            q_cands.append(derived)
                q_cands.sort(key=lambda c: c["sort_key"], reverse=True)
            ann_latest = ann_cands[0]
            q_latest_end = q_cands[0]["end_date"] if q_cands else None
            if q_cands and ann_latest["end_date"] > q_latest_end:
                q_cands[0]["entry"]["stale_quarter"] = True
                q_cands[0]["entry"]["note"] = (
                    f"Through {q_latest_end.isoformat()}; newer {ann_latest['entry']['form']} "
                    f"({ann_latest['end_date'].isoformat()}) Q4 not derived"
                )

        if q_cands:
            metrics[name] = {**q_cands[0]["entry"], "period_type": "quarter", "history": _quarter_history(q_cands)}
            _track_accn(metrics[name])
            if name == "revenue_latest":
                yoy = _compute_yoy(q_cands)
                if yoy is not None:
                    metrics["revenue_yoy_pct"] = yoy
            elif name == "diluted_eps_latest":
                yoy = _compute_yoy(q_cands)
                if yoy is not None:
                    metrics["eps_yoy_pct"] = yoy
        else:
            metrics[name] = None

    for name, (unit, tags) in INSTANT_METRICS.items():
        entry = _select_instant_entry(us_gaap, unit, tags)
        metrics[name] = entry
        _track_accn(entry)

    lt = metrics.get("long_term_debt_latest")
    cur = metrics.get("debt_current_latest")
    if lt and cur and lt.get("xbrl_tag") in NONCURRENT_DEBT_TAGS and lt["period_end"] == cur["period_end"]:
        total_debt_val = lt["value"] + cur["value"]
        metrics["total_debt_latest"] = {
            "value": total_debt_val,
            "currency": "USD",
            "unit": "USD",
            "period_start": None,
            "period_end": lt["period_end"],
            "filed": lt["filed"],
            "form": lt["form"],
            "accession": lt["accession"],
            "xbrl_tag": "+".join(m["xbrl_tag"] for m in (lt, cur)),
            "source": "sec_xbrl",
        }
    elif lt and lt.get("xbrl_tag") == "LongTermDebt" and not cur:
        # Consolidated LongTermDebt tag already includes current maturities.
        metrics["total_debt_latest"] = {**lt}

    cash = metrics.get("cash_latest")
    tot_debt = metrics.get("total_debt_latest")
    if cash and tot_debt and cash.get("period_end") == tot_debt.get("period_end"):
        metrics["net_cash_latest"] = {
            "value": round(cash["value"] - tot_debt["value"], 2),
            "currency": "USD",
            "unit": "USD",
            "period_start": None,
            "period_end": cash["period_end"],
            "filed": cash["filed"],
            "form": cash["form"],
            "accession": cash["accession"],
            "xbrl_tag": f"{cash['xbrl_tag']} - {tot_debt['xbrl_tag']}",
            "source": "sec_xbrl",
        }

    return metrics, annual_metrics, latest_accession


def _latest_filing_accession(store, ticker):
    filings = [
        r
        for r in store.rows("filings/events.csv")
        if str(r.get("ticker") or "").upper() == ticker
        and str(r.get("form") or "").upper() in QUARTER_OR_ANNUAL_FORMS
    ]
    if not filings:
        return ""
    filings.sort(key=lambda r: (str(r.get("filed") or r.get("date") or ""), str(r.get("accession") or "")), reverse=True)
    return str(filings[0].get("accession") or "")


def _resolve_cik(store, ticker, *, sec_fetcher=None):
    with store.lock:
        rows = store.rows("filings/tickers.csv")
    hit = next((r for r in rows if str(r.get("ticker") or "").upper() == ticker and r.get("cik")), None)
    if hit:
        return str(hit["cik"]).zfill(10)
    if sec_fetcher is not None:
        return ""
    from .following.sec import SEC

    _pace_sec()
    sec = SEC(store)
    company = sec.company(ticker)
    return str(company.get("cik") or "").zfill(10)


_sec_lock = threading.Lock()
_sec_last = 0.0


def _pace_sec():
    global _sec_last
    with _sec_lock:
        wait = 0.14 - (time.monotonic() - _sec_last)
        if wait > 0:
            time.sleep(wait)
        _sec_last = time.monotonic()


def _fetch_sec_companyfacts(store, ticker, *, sec_fetcher=None):
    cik10 = _resolve_cik(store, ticker, sec_fetcher=sec_fetcher)
    if not cik10:
        if sec_fetcher is None:
            raise ValueError(f"No SEC CIK available for {ticker}")
        cik10 = "0000000000"
    url = SEC_COMPANYFACTS_URL.format(cik=cik10)
    if sec_fetcher is not None:
        return _fetch_json_api(url, fetcher=sec_fetcher)
    from .following.sec import SEC

    _pace_sec()
    return SEC(store).get(url)


def _fetch_finnhub_metrics(ticker, *, fetcher=None, fetched_at=""):
    key = _finnhub_key()
    if not key:
        return {}
    url = f"{FINNHUB_BASE}/stock/metric?symbol={quote(ticker)}&metric=all"
    if fetcher is None:
        _pace_finnhub()
    payload = _fetch_json_api(url, headers={"X-Finnhub-Token": key}, fetcher=fetcher)
    metric_map = payload.get("metric") if isinstance(payload, dict) else None
    if not isinstance(metric_map, dict):
        return {}

    fetched = fetched_at or now()
    mapping = [
        ("pe_ttm", "peBasicExclExtraTTM", "x", None),
        ("pb", "pbQuarterly", "x", None),
        ("ps_ttm", "psTTM", "x", None),
        ("gross_margin_pct", "grossMarginTTM", "%", None),
        ("operating_margin_pct", "operatingMarginTTM", "%", None),
        ("roe_pct", "roeTTM", "%", None),
        ("beta", "beta", "x", None),
        ("week52_high", "52WeekHigh", "USD", "USD"),
        ("week52_low", "52WeekLow", "USD", "USD"),
        ("market_cap_m", "marketCapitalization", "USD_M", "USD"),
    ]
    out = {}
    for target_key, finnhub_field, unit, currency in mapping:
        val = metric_map.get(finnhub_field)
        if _is_number(val):
            out[target_key] = {
                "value": round(float(val), 4),
                "currency": currency,
                "unit": unit,
                "period_start": None,
                "period_end": None,
                "fetched_at": fetched,
                "filed": None,
                "form": None,
                "accession": None,
                "xbrl_tag": None,
                "source": "finnhub",
            }
    return out


def _fmp_can_update(existing):
    return existing is None or (isinstance(existing, dict) and existing.get("source") == "fmp")


def _fetch_fmp_enrichment(ticker, existing_metrics, *, fetcher=None):
    """Optionally enrich missing fundamentals or Starter annual multiples via FMP."""
    key = _fmp_key()
    if not key:
        return {}, {}, None
    headers = {"apikey": key}
    extra_metrics = {}
    extra_annual = {}
    as_of = date.today().isoformat()

    try:
        ratios_url = f"{FMP_BASE}/ratios-ttm?symbol={quote(ticker)}"
        ratios = _fetch_json_api(ratios_url, headers=headers, fetcher=fetcher)
        if isinstance(ratios, list) and ratios and isinstance(ratios[0], dict):
            row = ratios[0]
            for mkey, fmp_field, unit in (
                ("pe_ttm", "priceToEarningsRatioTTM", "x"),
                ("pb", "priceToBookRatioTTM", "x"),
                ("ps_ttm", "priceToSalesRatioTTM", "x"),
                ("gross_margin_pct", "grossProfitMarginTTM", "%"),
                ("operating_margin_pct", "operatingProfitMarginTTM", "%"),
            ):
                if _fmp_can_update(existing_metrics.get(mkey)) and _is_number(row.get(fmp_field)):
                    val = float(row[fmp_field])
                    if unit == "%" and abs(val) <= 1.5:
                        val = val * 100.0
                    extra_metrics[mkey] = {
                        "value": round(val, 4),
                        "currency": None,
                        "unit": unit,
                        "period_start": None,
                        "period_end": as_of,
                        "filed": None,
                        "form": None,
                        "accession": None,
                        "xbrl_tag": None,
                        "source": "fmp",
                    }
    except PlanUnavailableError as exc:
        return {}, {}, {"status": "unavailable_on_plan", "code": exc.code, "note": sanitize_error(exc)}

    try:
        inc_url = f"{FMP_BASE}/income-statement?symbol={quote(ticker)}&period=quarter&limit=1"
        inc = _fetch_json_api(inc_url, headers=headers, fetcher=fetcher)
        if isinstance(inc, list) and inc and isinstance(inc[0], dict):
            row = inc[0]
            period_label = str(row.get("period") or "")
            is_annual = period_label.upper() == "FY"
            target_bag = extra_annual if is_annual else extra_metrics
            period_type = "annual" if is_annual else "quarter"
            p_end = str(row.get("date") or as_of)[:10]
            for mkey, fmp_field, unit, cur in (
                ("revenue_latest", "revenue", "USD", "USD"),
                ("net_income_latest", "netIncome", "USD", "USD"),
                ("diluted_eps_latest", "epsDiluted", "USD/shares", "USD"),
            ):
                if (not is_annual and _fmp_can_update(existing_metrics.get(mkey))) or is_annual:
                    if _is_number(row.get(fmp_field)):
                        target_bag[mkey] = {
                            "value": float(row[fmp_field]),
                            "currency": cur,
                            "unit": unit,
                            "period_start": None,
                            "period_end": p_end,
                            "filed": str(row.get("fillingDate") or row.get("filingDate") or "")[:10] or None,
                            "form": None,
                            "accession": None,
                            "xbrl_tag": None,
                            "source": "fmp",
                            "period_type": period_type,
                        }
    except PlanUnavailableError as exc:
        return (
            extra_metrics,
            extra_annual,
            {"status": "unavailable_on_plan", "code": exc.code, "note": sanitize_error(exc)},
        )

    return extra_metrics, extra_annual, {"status": "ok", "attempted_at": now()}


def _filing_url_for_accession(store, sym, accn):
    filings = [
        r
        for r in store.rows("filings/events.csv")
        if str(r.get("ticker") or "").upper() == sym and r.get("url")
    ]
    if not filings:
        return ""
    if accn:
        exact = next((r for r in filings if str(r.get("accession") or "") == accn), None)
        if exact:
            return sanitize_url(exact.get("url"))
    filings.sort(key=lambda r: (str(r.get("filed") or r.get("date") or ""), str(r.get("accession") or "")), reverse=True)
    return sanitize_url(filings[0].get("url"))


def load_fundamentals_record(store, ticker):
    """Read cached fundamentals JSON for a ticker without crashing on missing or corrupt files."""
    sym = str(ticker or "").strip().upper()
    default = {
        "ticker": sym,
        "fetched_at": "",
        "attempted_at": "",
        "error": None,
        "sec_latest_accession": "",
        "sec_latest_url": "",
        "sources": {},
        "metrics": {},
        "annual_metrics": {},
        "cash_flow": None,
        "stale": True,
    }
    if not sym:
        return default
    path = store.path(f"research/fundamentals/{sym}.json")
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return default
        fetched_at = str(data.get("fetched_at") or "")
        accn = str(data.get("sec_latest_accession") or "")
        return {
            "ticker": sym,
            "fetched_at": fetched_at,
            "attempted_at": str(data.get("attempted_at") or ""),
            "error": data.get("error"),
            "sec_latest_accession": accn,
            "sec_latest_url": _filing_url_for_accession(store, sym, accn),
            "sources": data.get("sources") if isinstance(data.get("sources"), dict) else {},
            "metrics": data.get("metrics") if isinstance(data.get("metrics"), dict) else {},
            "annual_metrics": data.get("annual_metrics") if isinstance(data.get("annual_metrics"), dict) else {},
            "cash_flow": data.get("cash_flow") if isinstance(data.get("cash_flow"), dict) else None,
            "stale": _is_stale(fetched_at),
        }
    except (OSError, json.JSONDecodeError):
        return default


def refresh_fundamentals(store, tickers=None, *, force=False, fetcher=None, sec_fetcher=None, progress=None, max_age_seconds=STALE_SECONDS):
    """Fetch, normalize, and cache SEC XBRL + Finnhub/FMP fundamentals per ticker."""
    if fetcher is None and sec_fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "updated": 0, "skipped": "demo_or_e2e", "errors": []}

    from concurrent.futures import ThreadPoolExecutor, as_completed

    non_stock = _non_stock_symbols(store)
    chosen = []
    seen = set()
    for t in (tickers if tickers else default_tickers(store, stocks_only=True)):
        sym = str(t or "").strip().upper()
        if sym and sym != "MACRO" and sym not in non_stock and sym not in seen:
            seen.add(sym)
            chosen.append(sym)
    chosen = chosen[:20]

    sec_ready = bool(store.settings().get("sec_user_agent") or os.environ.get("SEC_USER_AGENT"))
    finnhub_ready = bool(_finnhub_key())
    fmp_ready = bool(_fmp_key())
    ttl = STALE_SECONDS if max_age_seconds <= 0 else max_age_seconds
    finnhub_rate_limited = threading.Event()

    def _refresh_one(sym):
        prior = load_fundamentals_record(store, sym)
        attempt = now()
        merged_metrics = dict(prior.get("metrics") or {})
        merged_annual = dict(prior.get("annual_metrics") or {})
        sources = dict(prior.get("sources") or {})
        accn = prior.get("sec_latest_accession") or ""
        ticker_errors = []
        any_success = False

        known_filing_accn = _latest_filing_accession(store, sym)
        sec_info = sources.get("sec_xbrl") if isinstance(sources.get("sec_xbrl"), dict) else {}
        # Records saved before quarterly history existed need one re-fetch to fill the bar charts.
        cached_revenue = merged_metrics.get("revenue_latest")
        needs_history = (
            isinstance(cached_revenue, dict) and cached_revenue.get("source") == "sec_xbrl" and "history" not in cached_revenue
        )
        # Likewise for records saved before cash flow was collected.
        cash_flow = prior.get("cash_flow")
        needs_history = needs_history or cash_flow is None
        sec_cached_ok = sec_info.get("status") == "ok" and bool(sec_info.get("fetched_at")) and not needs_history
        sec_fresh = sec_cached_ok and (
            (bool(known_filing_accn) and accn == known_filing_accn)
            or not _is_stale(sec_info.get("fetched_at"), max_age_seconds=STALE_SECONDS)
        )

        if (sec_ready or sec_fetcher is not None) and (force or not sec_fresh):
            try:
                raw_facts = _fetch_sec_companyfacts(store, sym, sec_fetcher=sec_fetcher)
                sec_metrics, sec_annual, parsed_accn = normalize_sec_companyfacts(raw_facts)
                cash_flow = cash_flow_history(raw_facts)
                for k in list(merged_metrics):
                    if isinstance(merged_metrics[k], dict) and merged_metrics[k].get("source") == "sec_xbrl" and k not in sec_metrics:
                        del merged_metrics[k]
                for k, v in sec_metrics.items():
                    if v is not None or k not in merged_metrics:
                        merged_metrics[k] = v
                for k, v in sec_annual.items():
                    merged_annual[k] = v
                if parsed_accn:
                    accn = parsed_accn
                elif known_filing_accn:
                    accn = known_filing_accn
                sources["sec_xbrl"] = {
                    "status": "ok",
                    "fetched_at": attempt,
                    "accession": accn,
                }
                any_success = True
            except Exception as exc:
                err_txt = sanitize_error(exc)
                ticker_errors.append(f"sec: {err_txt}")
                sources["sec_xbrl"] = {**sec_info, "status": "error", "attempted_at": attempt, "error": err_txt}

        if finnhub_ready and not finnhub_rate_limited.is_set():
            fh_info = sources.get("finnhub") if isinstance(sources.get("finnhub"), dict) else {}
            if force or _is_stale(fh_info.get("fetched_at"), max_age_seconds=ttl):
                try:
                    fh_metrics = _fetch_finnhub_metrics(sym, fetcher=fetcher, fetched_at=attempt)
                    merged_metrics.update(fh_metrics)
                    sources["finnhub"] = {"status": "ok", "fetched_at": attempt}
                    any_success = True
                except RateLimitError as exc:
                    finnhub_rate_limited.set()
                    err_txt = sanitize_error(exc)
                    ticker_errors.append(f"finnhub: {err_txt}")
                    sources["finnhub"] = {**fh_info, "status": "rate_limited", "attempted_at": attempt, "error": err_txt}
                except Exception as exc:
                    err_txt = sanitize_error(exc)
                    ticker_errors.append(f"finnhub: {err_txt}")
                    sources["finnhub"] = {**fh_info, "status": "error", "attempted_at": attempt, "error": err_txt}

        if fmp_ready:
            fmp_info = sources.get("fmp") if isinstance(sources.get("fmp"), dict) else {}
            if force or _is_stale(fmp_info.get("fetched_at"), max_age_seconds=ttl):
                try:
                    fmp_m, fmp_ann, fmp_status = _fetch_fmp_enrichment(sym, merged_metrics, fetcher=fetcher)
                    for k, v in fmp_m.items():
                        if _fmp_can_update(merged_metrics.get(k)):
                            merged_metrics[k] = v
                    for k, v in fmp_ann.items():
                        if _fmp_can_update(merged_annual.get(k)):
                            merged_annual[k] = v
                    if fmp_status:
                        sources["fmp"] = {**fmp_info, **fmp_status, "fetched_at": attempt if fmp_status.get("status") == "ok" else fmp_info.get("fetched_at", "")}
                        if fmp_status.get("status") == "unavailable_on_plan":
                            ticker_errors.append(f"fmp: {fmp_status.get('note') or 'Unavailable on current plan'}")
                    if fmp_status and fmp_status.get("status") == "ok":
                        any_success = True
                except Exception as exc:
                    err_txt = sanitize_error(exc)
                    ticker_errors.append(f"fmp: {err_txt}")
                    sources["fmp"] = {**fmp_info, "status": "error", "attempted_at": attempt, "error": err_txt}

        err_summary = "; ".join(ticker_errors) if ticker_errors else None
        if any_success or ticker_errors:
            fetched_at = attempt if any_success else prior.get("fetched_at", "")
            record = {
                "ticker": sym,
                "fetched_at": fetched_at,
                "attempted_at": attempt,
                "error": err_summary,
                "sec_latest_accession": accn,
                "sources": sources,
                "metrics": merged_metrics,
                "annual_metrics": merged_annual,
                **({"cash_flow": cash_flow} if cash_flow is not None else {}),
            }
            with store.lock:
                store.write(f"research/fundamentals/{sym}.json", json.dumps(record, indent=2, ensure_ascii=False))
        return sym, any_success, err_summary

    updated = 0
    errors = []
    total = len(chosen)
    if not chosen:
        return {"as_of": now(), "updated": 0, "tickers": [], "errors": []}

    max_workers = 1 if (fetcher is not None or sec_fetcher is not None) else min(4, total)
    if max_workers == 1:
        for idx, sym in enumerate(chosen, 1):
            _, ok, err_summary = _refresh_one(sym)
            if ok:
                updated += 1
            if err_summary:
                errors.append({"ticker": sym, "error": err_summary})
            if progress is not None:
                progress(idx, total, sym)
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(_refresh_one, sym): sym for sym in chosen}
            done = 0
            for future in as_completed(futures):
                sym, ok, err_summary = future.result()
                if ok:
                    updated += 1
                if err_summary:
                    errors.append({"ticker": sym, "error": err_summary})
                done += 1
                if progress is not None:
                    progress(done, total, sym)

    return {"as_of": now(), "updated": updated, "tickers": chosen, "errors": errors}


def _fetch_finnhub_calendar_bulk(chosen_set, *, today_d, horizon_d, fetcher=None):
    """Fetch upcoming earnings in one Finnhub bulk request and filter locally."""
    key = _finnhub_key()
    if not key or not chosen_set:
        return {}
    url = f"{FINNHUB_BASE}/calendar/earnings?from={today_d.isoformat()}&to={horizon_d.isoformat()}"
    if fetcher is None:
        _pace_finnhub()
    payload = _fetch_json_api(url, headers={"X-Finnhub-Token": key}, fetcher=fetcher)
    rows = payload.get("earningsCalendar") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return {}
    earliest = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        sym = str(row.get("symbol") or "").strip().upper()
        if sym not in chosen_set:
            continue
        ev_date = _parse_iso_date(row.get("date"))
        if ev_date and today_d <= ev_date <= horizon_d:
            ev_iso = ev_date.isoformat()
            if sym not in earliest or ev_iso < earliest[sym]:
                earliest[sym] = ev_iso
    return {
        sym: {"date": ev_iso, "source": f"https://finnhub.io/stock/{quote(sym)}"}
        for sym, ev_iso in earliest.items()
    }


def _fetch_fmp_earnings_date(ticker, *, today_d, horizon_d, fetcher=None):
    key = _fmp_key()
    if not key:
        return None
    url = f"{FMP_BASE}/earnings?symbol={quote(ticker)}"
    payload = _fetch_json_api(url, headers={"apikey": key}, fetcher=fetcher)
    if not isinstance(payload, list):
        return None
    upcoming = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        ev_date = _parse_iso_date(row.get("date"))
        if ev_date and today_d <= ev_date <= horizon_d:
            upcoming.append(ev_date.isoformat())
    if not upcoming:
        return None
    upcoming.sort()
    return {
        "date": upcoming[0],
        "source": f"https://financialmodelingprep.com/financial-summary/{quote(ticker)}",
    }


def sync_earnings_calendar(store, tickers=None, *, fetcher=None, progress=None, max_age_seconds=0):
    """Sync upcoming estimated earnings dates into calendar.csv while preserving confirmed and manual dates."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "updated": 0, "skipped": "demo_or_e2e", "errors": []}
    if not _finnhub_key() and not _fmp_key():
        return {"as_of": now(), "updated": 0, "skipped": "no_calendar_provider", "errors": []}

    today_d = store.today()
    today_iso = today_d.isoformat()
    horizon_d = today_d + timedelta(days=120)
    non_stock = _non_stock_symbols(store)
    chosen = []
    seen = set()
    for t in (tickers if tickers else default_tickers(store, stocks_only=True)):
        sym = str(t or "").strip().upper()
        if sym and sym != "MACRO" and sym not in non_stock and sym not in seen:
            seen.add(sym)
            chosen.append(sym)
    chosen = chosen[:20]

    existing_rows = store.rows("calendar.csv")
    need_sync = []
    for sym in chosen:
        if any(
            str(r.get("ticker") or "").upper() == sym
            and (
                str(r.get("status") or "") in {"confirmed", "reported"}
                or (str(r.get("status") or "") == "estimated" and not r.get("fetched_at"))
            )
            and str(r.get("date") or "") >= today_iso
            for r in existing_rows
        ):
            continue
        if max_age_seconds > 0:
            est_row = next(
                (
                    r
                    for r in existing_rows
                    if str(r.get("ticker") or "").upper() == sym
                    and str(r.get("status") or "") == "estimated"
                    and str(r.get("date") or "") >= today_iso
                    and r.get("fetched_at")
                ),
                None,
            )
            if est_row and not _is_stale(est_row.get("fetched_at"), max_age_seconds=max_age_seconds):
                continue
        need_sync.append(sym)

    updates = {}
    errors = []
    if need_sync and _finnhub_key():
        if progress is not None:
            progress(1, max(1, len(need_sync)), "calendar")
        try:
            updates.update(_fetch_finnhub_calendar_bulk(set(need_sync), today_d=today_d, horizon_d=horizon_d, fetcher=fetcher))
        except Exception as exc:
            errors.append({"ticker": "CALENDAR", "error": sanitize_error(exc)})

    missing_after_fh = [sym for sym in need_sync if sym not in updates]
    if missing_after_fh and _fmp_key():
        total = len(missing_after_fh)
        for idx, sym in enumerate(missing_after_fh, 1):
            if progress is not None:
                progress(idx, total, sym)
            try:
                hit = _fetch_fmp_earnings_date(sym, today_d=today_d, horizon_d=horizon_d, fetcher=fetcher)
                if hit:
                    updates[sym] = hit
            except Exception as exc:
                errors.append({"ticker": sym, "error": sanitize_error(exc)})

    if not updates:
        return {"as_of": now(), "updated": 0, "errors": errors}

    attempt = now()
    updated_count = 0
    replaced_estimated = []
    with store.lock:
        rows = [
            {
                "ticker": str(r.get("ticker") or "").upper(),
                "date": str(r.get("date") or ""),
                "status": str(r.get("status") or ""),
                "source": sanitize_url(r.get("source") or ""),
                "confirmed_at": str(r.get("confirmed_at") or ""),
                "fetched_at": str(r.get("fetched_at") or ""),
            }
            for r in store.rows("calendar.csv")
        ]
        for sym, hit in updates.items():
            new_date = hit["date"]
            # Preserve any upcoming confirmed, reported, or hand-entered estimated event untouched.
            if any(
                r["ticker"] == sym
                and r["date"] >= today_iso
                and (r["status"] in {"confirmed", "reported"} or (r["status"] == "estimated" and not r["fetched_at"]))
                for r in rows
            ):
                continue
            kept = []
            for r in rows:
                if r["ticker"] == sym and r["status"] == "estimated" and r["fetched_at"] and r["date"] >= today_iso:
                    if r["date"] != new_date:
                        replaced_estimated.append((sym, r["date"]))
                    continue
                kept.append(r)
            kept.append(
                {
                    "ticker": sym,
                    "date": new_date,
                    "status": "estimated",
                    "source": sanitize_url(hit["source"]),
                    "confirmed_at": "",
                    "fetched_at": attempt,
                }
            )
            rows = kept
            updated_count += 1
        rows.sort(key=lambda r: (r["date"], r["ticker"]))
        store.put_rows("calendar.csv", rows, CALENDAR_FIELDS)

    if replaced_estimated:
        _expire_superseded_earnings_requests(store, replaced_estimated)

    return {"as_of": attempt, "updated": updated_count, "errors": errors}


def _expire_superseded_earnings_requests(store, replaced_pairs):
    """Close superseded open 'Confirm the earnings date' requests when an estimate moves."""
    req_path = store.path("evidence/requests.json")
    if not req_path.exists():
        return
    with store.lock:
        try:
            saved = json.loads(req_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(saved, dict):
            return
        changed = False
        stamp = now()
        for sym, old_date in replaced_pairs:
            ident = digest("earnings" + sym + old_date)[:20]
            rec = saved.get(ident)
            if isinstance(rec, dict) and rec.get("status") == "open":
                rec["status"] = "expired"
                rec["resolved"] = stamp
                changed = True
        if changed:
            store.write("evidence/requests.json", json.dumps(saved, indent=2))


def refresh_macro_fundamentals(store, *, fetcher=None):
    """Optionally refresh treasury rates into research/macro.json when FMP_API_KEY is configured."""
    if fetcher is None and (store.path("DEMO.md").exists() or os.environ.get("HOLDVIEW_E2E") == "1"):
        return {"as_of": now(), "status": "skipped"}
    key = _fmp_key()
    if not key:
        return {"as_of": now(), "status": "skipped_no_key"}

    prior = load_macro_fundamentals(store)
    attempt = now()
    url = f"{FMP_BASE}/treasury-rates"
    try:
        payload = _fetch_json_api(url, headers={"apikey": key}, fetcher=fetcher)
        if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
            raise ValueError("Unexpected treasury-rates payload")
        latest = payload[0]
        rates = {
            k: latest.get(k)
            for k in ("date", "month1", "month3", "month6", "year1", "year2", "year5", "year10", "year30")
            if k in latest
        }
        record = {
            "fetched_at": attempt,
            "attempted_at": attempt,
            "source": "fmp",
            "error": None,
            "treasury_rates": rates,
        }
        store.write("research/macro.json", json.dumps(record, indent=2, ensure_ascii=False))
        return {"as_of": attempt, "status": "updated", "treasury_rates": rates}
    except Exception as exc:
        err_txt = sanitize_error(exc)
        store.write(
            "research/macro.json",
            json.dumps({**prior, "attempted_at": attempt, "error": err_txt}, indent=2, ensure_ascii=False),
        )
        return {"as_of": attempt, "status": "error", "error": err_txt}


def load_macro_fundamentals(store):
    path = store.path("research/macro.json")
    default = {"fetched_at": "", "attempted_at": "", "source": "", "error": None, "treasury_rates": {}}
    if not path.exists():
        return default
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else default
    except (OSError, json.JSONDecodeError):
        return default


def fundamentals_context_slice(store, ticker, *, max_bytes=MAX_SLICE_BYTES):
    """Return a bounded compact slice of normalized fundamentals + provenance for fact packs."""
    rec = load_fundamentals_record(store, ticker)
    metrics = rec.get("metrics") or {}
    compact_metrics = {}
    priority_keys = (
        "revenue_latest",
        "revenue_yoy_pct",
        "net_income_latest",
        "diluted_eps_latest",
        "eps_yoy_pct",
        "cash_latest",
        "long_term_debt_latest",
        "debt_current_latest",
        "total_debt_latest",
        "net_cash_latest",
        "pe_ttm",
        "pb",
        "ps_ttm",
        "gross_margin_pct",
        "operating_margin_pct",
        "roe_pct",
        "market_cap_m",
    )
    for key in priority_keys:
        m = metrics.get(key)
        if not isinstance(m, dict) or m.get("value") is None:
            continue
        compact_metrics[key] = {
            "value": m["value"],
            "unit": m.get("unit"),
            "currency": m.get("currency"),
            "period_end": m.get("period_end"),
            "source": m.get("source"),
            **({"xbrl_tag": m["xbrl_tag"]} if m.get("xbrl_tag") else {}),
            **({"accession": m["accession"]} if m.get("accession") else {}),
            **({"filed": m["filed"]} if m.get("filed") else {}),
        }

    out = {
        "ticker": rec["ticker"],
        "fetched_at": rec["fetched_at"],
        "sec_latest_accession": rec["sec_latest_accession"],
        "metrics": compact_metrics,
    }
    macro = load_macro_fundamentals(store)
    if macro.get("treasury_rates"):
        out["treasury_rates"] = macro["treasury_rates"]

    if not compact_metrics and not out.get("treasury_rates"):
        return {}

    encoded = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    while len(encoded) > max_bytes and len(compact_metrics) > 1:
        compact_metrics.pop(list(compact_metrics.keys())[-1])
        encoded = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return out
