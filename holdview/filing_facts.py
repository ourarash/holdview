"""Plain-English descriptions of SEC filings: what an 8-K is about, key numbers for quarterly and annual
reports, and a clean readable copy of the filing itself (cached, so an agent can be given it as a source)."""
from __future__ import annotations

import json
import re
from datetime import date
from html import escape
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from .store import digest, markdown_record, now

FORM_NAMES = {
    "10-Q": "Quarterly report", "10-K": "Annual report", "8-K": "Event report", "6-K": "Foreign company report",
    "20-F": "Annual report (foreign company)",
}

# 8-K item codes -> what happened, in plain words. Routine items say little on their own.
ITEM_LABELS = {
    "1.01": "Signed a major agreement",
    "1.02": "Ended a major agreement",
    "1.03": "Bankruptcy or receivership",
    "1.04": "Mine safety violation",
    "1.05": "Cybersecurity incident",
    "2.01": "Completed an acquisition or sale",
    "2.02": "Earnings results",
    "2.03": "Took on new debt",
    "2.04": "Debt payment brought forward",
    "2.05": "Restructuring or layoff costs",
    "2.06": "Wrote down an asset",
    "3.01": "Stock exchange listing notice",
    "3.02": "Sold shares privately",
    "3.03": "Changed shareholder rights",
    "4.01": "Changed auditor",
    "4.02": "Past results can no longer be relied on",
    "5.01": "Change in control of the company",
    "5.02": "Executive or director change",
    "5.03": "Changed bylaws or fiscal year",
    "5.04": "Employee plan trading suspended",
    "5.05": "Changed code of ethics",
    "5.07": "Shareholder vote results",
    "5.08": "Shareholder nomination deadline",
    "7.01": "Investor presentation or announcement",
    "8.01": "Other company announcement",
    "9.01": "Financial statements and exhibits",
}
# Items that are paperwork on their own; a filing with only these sorts below the rest.
ROUTINE_ITEMS = {"5.03", "5.05", "5.07", "5.08", "9.01"}
# Items worth flagging: they can change the case for owning the stock.
SERIOUS_ITEMS = {"1.03", "1.05", "2.04", "2.06", "3.01", "4.01", "4.02", "5.01"}


def item_codes(row):
    return [c.strip() for c in str(row.get("items") or "").split(",") if c.strip()]


def describe(row):
    """{label, items, routine, serious} for one filings/events.csv row."""
    form = str(row.get("form") or "")
    codes = item_codes(row)
    if form == "8-K" and codes:
        meaningful = [c for c in codes if c not in ROUTINE_ITEMS] or codes
        labels = [ITEM_LABELS.get(c, f"Item {c}") for c in meaningful if c != "9.01"] or [ITEM_LABELS.get(meaningful[0], "Event report")]
        return {"label": " · ".join(dict.fromkeys(labels)), "items": codes,
                "routine": all(c in ROUTINE_ITEMS for c in codes), "serious": any(c in SERIOUS_ITEMS for c in codes)}
    return {"label": FORM_NAMES.get(form, f"Form {form}" if form else "SEC filing"), "items": codes, "routine": False, "serious": False}


def _money(value):
    v = abs(float(value))
    sign = "-" if float(value) < 0 else ""
    for size, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if v >= size:
            return f"{sign}${v / size:.1f}{suffix}"
    return f"{sign}${v:,.0f}"


def _days(a, b):
    try:
        return (date.fromisoformat(str(a)[:10]) - date.fromisoformat(str(b)[:10])).days
    except ValueError:
        return None


def _near(a, b, days=15):
    gap = _days(a, b)
    return gap is not None and abs(gap) <= days


def _at(history, period_end, offset_days=0):
    """History value whose period ends within 15 days of period_end minus offset_days."""
    for h in history or []:
        gap = _days(period_end, h.get("period_end"))
        if gap is not None and abs(gap - offset_days) <= 15 and h.get("value") is not None:
            return float(h["value"])
    return None


def _change(now_value, then_value):
    if now_value is None or then_value in (None, 0):
        return ""
    pct = (now_value - then_value) / abs(then_value) * 100
    return f" ({'+' if pct >= 0 else ''}{pct:.0f}% vs a year earlier)"


def key_numbers(row, fundamentals):
    """'Revenue $96.2B (+68% vs a year earlier) · EPS $1.85 (+60% …)' for a 10-Q/10-K, from cached SEC XBRL data."""
    if str(row.get("form") or "") not in {"10-Q", "10-K"} or not fundamentals:
        return ""
    metrics = fundamentals.get("metrics") or {}
    annual = fundamentals.get("annual_metrics") or {}
    period = str(row.get("report_date") or "")
    accession = str(row.get("accession") or "")
    parts = []
    for key, name, money, yoy_key in (("revenue_latest", "Revenue", True, "revenue_yoy_pct"), ("diluted_eps_latest", "EPS", False, "eps_yoy_pct")):
        whole_year = annual.get(key) if row.get("form") == "10-K" else None
        if whole_year and (whole_year.get("accession") == accession or (period and _near(period, whole_year.get("period_end")))):
            # The annual record carries no history, so the yearly change is left out rather than guessed.
            parts.append(f"{name} {_money(whole_year['value']) if money else f'${float(whole_year['value']):.2f}'} for the year")
            continue
        metric = metrics.get(key) or {}
        history = metric.get("history") or []
        end = period or (metric.get("period_end") if metric.get("accession") == accession else "")
        value = _at(history, end) if end else None
        change = _change(value, _at(history, end, 365)) if value is not None else ""
        if value is None and end and metric.get("value") is not None and _near(end, metric.get("period_end")):
            # Records saved before quarter history was kept: the latest value and its stored yearly change.
            value = float(metric["value"])
            yoy = (metrics.get(yoy_key) or {}).get("value")
            change = f" ({'+' if yoy >= 0 else ''}{yoy:.0f}% vs a year earlier)" if isinstance(yoy, (int, float)) else ""
        if value is None:
            continue
        shown = _money(value) if money else f"${value:.2f}"
        parts.append(f"{name} {shown}{change}")
    return " · ".join(parts)


def load_fundamentals(store, ticker):
    path = store.path(f"research/fundamentals/{str(ticker).upper()}.json")
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, ValueError):
        return None


def enrich(store, row, cache=None):
    """Filing row plus label, routine/serious flags and key numbers."""
    cache = {} if cache is None else cache
    sym = str(row.get("ticker") or "").upper()
    if sym not in cache:
        cache[sym] = load_fundamentals(store, sym)
    info = describe(row)
    return {**info, "numbers": key_numbers(row, cache[sym]), "cached": filing_text_path(row) if store.path(filing_text_path(row)).is_file() else ""}


# ---- Clean reader -----------------------------------------------------------------------------------------

def filing_text_path(row):
    acc = re.sub(r"[^0-9A-Za-z-]", "", str(row.get("accession") or ""))
    sym = re.sub(r"[^0-9A-Za-z.-]", "", str(row.get("ticker") or "").upper())
    return f"filings/text/{sym}-{acc}.md"


class _FilingText(HTMLParser):
    """SEC HTML (often inline XBRL) -> simple safe HTML: headings, paragraphs, lists and tables only."""
    DROP = {"script", "style", "head", "title", "noscript", "ix:header", "svg", "xml"}
    KEEP = {"p", "h1", "h2", "h3", "h4", "ul", "ol", "li", "table", "tr", "td", "th", "b", "strong", "i", "em", "br"}
    BLOCK = {"div", "p", "h1", "h2", "h3", "h4", "li", "tr", "table", "center"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = []
        self.out = []
        self.lines = []
        self.buf = []
        self.open_p = False
        self.table = 0

    def _flush(self):
        text = " ".join("".join(self.buf).split())
        self.buf.clear()
        if text:
            self.lines.append(text)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        if self.skip or tag in self.DROP or "display:none" in style:
            if tag not in {"br", "img", "hr", "meta", "link", "input"}:
                self.skip.append(tag)
            return
        if tag in self.BLOCK:
            self._flush()
        if tag == "table":
            self.table += 1
        if tag == "div" and not self.table:
            self.out.append("<p>")
        elif tag in self.KEEP:
            self.out.append(f"<{tag}>")
        if tag in {"td", "th"}:
            self.buf.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag in self.BLOCK:
            self._flush()
        if tag == "table" and self.table:
            self.table -= 1
        if tag == "div" and not self.table:
            self.out.append("</p>")
        elif tag in self.KEEP and tag != "br":
            self.out.append(f"</{tag}>")
        if tag in {"td", "th"}:
            self.buf.append(" | ")

    def handle_data(self, data):
        if self.skip:
            return
        self.buf.append(data)
        self.out.append(escape(data, quote=False))

    def result(self):
        self._flush()
        html = "".join(self.out)
        # Drop empty blocks and the empty rows that SEC layout tables are full of.
        for _ in range(3):
            html = re.sub(r"<(p|li|h[1-4]|b|strong|i|em|td|th)>(?:\s|&nbsp;|\xa0)*</\1>", "", html)
            html = re.sub(r"<tr>(?:\s|<td></td>|<th></th>)*</tr>", "", html)
        html = re.sub(r"<p>(<p>)+", "<p>", re.sub(r"(</p>)+", "</p>", html))
        # Page furniture: repeated "Table of Contents" links and bare page numbers.
        html = re.sub(r"<p>\s*(?:Table of Contents|\d{1,3})\s*</p>", "", html, flags=re.I)
        furniture = re.compile(r"^(?:table of contents|\d{1,3})$", re.I)
        text = "\n\n".join(l.replace(" |  | ", " | ").strip(" |") for l in self.lines
                             if l.strip(" |") and not furniture.match(l.strip(" |").strip()))
        return html, text


def clean_filing(raw):
    parser = _FilingText()
    parser.feed(raw)
    parser.close()
    return parser.result()


def _sec_get(url, user_agent, accept="text/html"):
    host = (urlsplit(url).hostname or "").lower()
    if urlsplit(url).scheme != "https" or host not in {"www.sec.gov", "sec.gov"}:
        raise ValueError("Only SEC filings can be opened here")
    try:
        with urlopen(Request(url, headers={"User-Agent": user_agent, "Accept": accept}), timeout=25) as r:
            return r.read(12_000_000)
    except HTTPError as exc:
        raise ValueError(f"SEC returned HTTP {exc.code} for this filing") from None
    except (URLError, TimeoutError):
        raise ValueError("SEC could not be reached; try again later") from None


MAX_TEXT = 400_000


def _press_release(row, user_agent, fetch):
    """For an 8-K, the attached press release (exhibit 99.x) is usually where the substance is."""
    base = str(row.get("url") or "").rsplit("/", 1)[0]
    try:
        index = json.loads(fetch(base + "/index.json", user_agent, "application/json"))
    except (ValueError, json.JSONDecodeError):
        return None
    names = [i.get("name", "") for i in (index.get("directory") or {}).get("item", [])]
    exhibit = next((n for n in names if re.search(r"(ex|exhibit)[-_]?99", n, re.I) and n.lower().endswith((".htm", ".html"))), None)
    return f"{base}/{exhibit}" if exhibit else None


def read_filing(store, row, *, user_agent, fetch=_sec_get):
    """Clean readable copy of a filing, cached as Markdown under filings/text/ so it can be attached to a chat."""
    path = filing_text_path(row)
    target = store.path(path)
    html_target = target.with_suffix(".html")
    if not (target.is_file() and html_target.is_file()):
        if not user_agent or "@" not in user_agent:
            raise ValueError("This needs SEC_USER_AGENT identifying you and a contact email (SEC fair-access requirement)")
        parts = []
        main_url = str(row.get("url") or "")
        if row.get("form") == "8-K":
            release = _press_release(row, user_agent, fetch)
            if release:
                parts.append(("Press release", release))
        parts.append(("Filing", main_url))
        html_parts, text_parts = [], []
        for name, url in parts:
            raw = fetch(url, user_agent).decode("utf-8", "replace")
            html, text = clean_filing(raw)
            if len(parts) > 1:
                html_parts.append(f"<h2>{escape(name)}</h2>")
                text_parts.append(f"## {name}")
            html_parts.append(html)
            text_parts.append(text)
        text = "\n\n".join(text_parts)
        truncated = len(text) > MAX_TEXT
        info = describe(row)
        meta = {"kind": "sec_filing", "ticker": str(row.get("ticker") or "").upper(), "form": row.get("form"),
                "filed": row.get("date"), "accession": row.get("accession"), "source_url": main_url,
                "about": info["label"], "captured": now(), **({"truncated": True} if truncated else {})}
        store.write(path, markdown_record(meta, text[:MAX_TEXT]))
        store.write(str(html_target.relative_to(store.root)), "".join(html_parts))
    return {"path": path, "hash": digest(target.read_bytes()), "html": html_target.read_text(encoding="utf-8"),
            "url": row.get("url"), "title": f"{row.get('ticker')} · {describe(row)['label']} ({row.get('form')})", "filed": row.get("date")}


def find_filing(store, accession):
    acc = str(accession or "").strip()
    return next((r for r in store.rows("filings/events.csv") if r.get("accession") == acc), None)
