"""Which stock and which report a downloaded file is, read from the file itself first.

A broker's download names are arbitrary ("apple3.pdf", "PdfLoader.pdf"), so the printed first page
decides when it can: publisher, ticker and report date, with the same checks the Merrill collector
uses. The file name is only a fallback, matched against tickers and company names Holdview knows.
"""
import io
import re
from pathlib import Path

PUBLISHERS = [
    ('Morningstar', r'Morningstar\s+Equity\s+Analyst\s+Report', 'Equity Analyst Report'),
    ('BofA', r'BofA\s+(?:(?:GLOBAL\s+)?RESEARCH|Securities)|Bank of America', 'Global Research Report'),
    ('CFRA', r'\bCFRA\b', 'Stock Report'),
]
# Also used by merrill_research.import_report; keep the name. CFRA prints listings like "NasdaqGS : AAPL" or "NYSE American : X".
EXCHANGE = r'(?:NYSE(?:\s+(?:American|Arca))?|(?i:nasdaq)(?:GS|GM|CM)?|AMEX)'
# Words that start company names without telling them apart.
GENERIC = {'the', 'inc', 'corp', 'corporation', 'company', 'co', 'group', 'holdings', 'holding', 'ltd', 'plc',
           'class', 'common', 'stock', 'shares', 'fund', 'trust', 'etf', 'and', 'of', 'new', 'american', 'first'}
NAME_NOISE = {'merrill', 'edge', 'profile', 'stock', 'story', 'report', 'research', 'pdf', 'download', 'downloads',
              'cfra', 'morningstar', 'bofa', 'global', 'equity', 'analyst', 'copy', 'final'}


def known_companies(store):
    """{ticker: company name} for holdings, the watchlist and saved quotes."""
    names = {}
    snapshot = store.snapshot() or {}
    for row in snapshot.get('positions', []):
        ticker = (row.get('ticker') or '').upper().strip()
        if ticker and row.get('asset_type') not in ('cash', 'money_market'):
            names.setdefault(ticker, row.get('description') or '')
    for row in store.rows('watchlist.csv'):
        ticker = (row.get('ticker') or '').upper().strip()
        if ticker:
            names.setdefault(ticker, row.get('name') or row.get('description') or '')
    # Stocks the research has asked documents for count too.
    try:
        import json
        requests = json.loads(store.path('evidence/requests.json').read_text())
    except (OSError, ValueError):
        requests = {}
    for row in requests.values() if isinstance(requests, dict) else []:
        ticker = str(row.get('ticker') or '').upper().strip() if isinstance(row, dict) else ''
        if ticker:
            names.setdefault(ticker, '')
    for ticker in list(names):
        quote = next(iter(store.rows(f'prices/quotes/{ticker}.csv')), {})
        if quote.get('company_name'):
            names[ticker] = quote['company_name']
    return names


def _company_word(name):
    words = [w for w in re.findall(r'[a-z0-9]+', (name or '').lower()) if w not in GENERIC and len(w) >= 3]
    return words[0] if words else ''


def ticker_from_name(name, companies):
    """A ticker from a download name: an exact ticker token, else one company's distinctive name word."""
    stem = Path(name).stem
    tokens = set(re.findall(r'[A-Za-z][A-Za-z0-9.]*', stem))
    upper = {t for t in tokens if t.isupper() and len(t) >= 2 and t in companies}
    if len(upper) == 1:
        return next(iter(upper))
    lowered = {t.lower() for t in tokens}
    ticker_hits = {t for t in companies if len(t) >= 3 and t.lower() in lowered}
    if len(ticker_hits) == 1:
        return next(iter(ticker_hits))
    words = {w for w in re.findall(r'[a-z]+', stem.lower()) if w not in NAME_NOISE}
    hits = {t for t, company in companies.items() if _company_word(company) and _company_word(company) in words}
    return next(iter(hits)) if len(hits) == 1 else ''


def _ticker_patterns(symbol):
    s = re.escape(symbol) + r'(?![A-Za-z0-9.-])'
    return [r'(?:Trading Symbol|Ticker|Symbol)\s*:\s*' + s, EXCHANGE + r'\s*:\s*' + s,
            r'(?m)^.{2,120}\s+' + s + r'\s+[Q★☆]{1,5}\b', r'BofA Ticker\s*/\s*Exchange\s+' + s + r'\s*/',
            r'Bloomberg\s*/\s*Reuters\s+' + s + r'\s+US\s*/']


def identify_pdf(store, name, data, companies):
    from pypdf import PdfReader
    from .merrill_research import _report_date
    result = {'kind': 'pdf', 'ticker': '', 'ticker_from': '', 'provider': '', 'report_type': '', 'report_date': ''}
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(''):
            return result
        text = (reader.pages[0].extract_text() or '') if reader.pages else ''
    except Exception:
        text = ''
    for provider, pattern, report_type in PUBLISHERS:
        if re.search(pattern, text[:6000], re.I):
            result.update(provider=provider, report_type=report_type, report_date=_report_date(text, provider, store.today()))
            break
    header = text[:30_000] if result['provider'] == 'BofA' else text[:2500]
    printed = {t for t in companies if any(re.search(p, header) for p in _ticker_patterns(t))}
    if not printed:
        labelled = set(re.findall(r'(?:Trading Symbol|Ticker|Symbol|' + EXCHANGE[3:-1] + r')\s*:\s*([A-Z][A-Z0-9.-]{0,9})\b', header))
        printed = labelled if len(labelled) == 1 else set()
    if len(printed) == 1:
        result.update(ticker=next(iter(printed)), ticker_from='document')
    else:
        guess = ticker_from_name(name, companies)
        if guess:
            result.update(ticker=guess, ticker_from='file name')
    return result


def identify_web(store, name, data, companies):
    """A saved page (.mhtml/.html): the ticker from its title, saved address or name."""
    head = data[:20_000].decode('utf-8', 'replace')
    subject = re.search(r'^Subject:\s*(.+(?:\n[ \t].+)*)', head, re.M)
    title = re.sub(r'\s+', ' ', subject[1]).strip() if subject else ''
    if not title:
        found = re.search(r'<title[^>]*>([^<]{1,300})</title>', head, re.I)
        title = found[1].strip() if found else ''
    location = re.search(r'^Snapshot-Content-Location:\s*(\S+)', head, re.M)
    url = location[1] if location else ''
    label = 'Merrill Stock Story' if re.search(r'stock[ -]?story', ' '.join([title, url, name]), re.I) else 'Saved web page'
    result = {'kind': 'web', 'ticker': '', 'ticker_from': '', 'provider': 'Merrill' if 'Merrill' in label else '',
              'report_type': label, 'report_date': ''}
    for text in (url, title):
        found = re.search(r'stock-story/([A-Z0-9.]{1,12})\b', text, re.I) or re.search(r'Profile[:_]\s*([A-Z][A-Z0-9.]{0,9})\s*-', text)
        if found:
            return {**result, 'ticker': found[1].upper(), 'ticker_from': 'document'}
    guess = ticker_from_name(name, companies) or ticker_from_name(title + '.x', companies)
    return {**result, 'ticker': guess, 'ticker_from': 'file name' if guess else ''}
