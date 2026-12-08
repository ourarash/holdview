"""Manual, bounded public SEC retrieval; no portfolio amounts leave the machine."""
import json
import os
import re
import time
from pathlib import PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .parsers import cik, day, form4, form13f, xml_document


class SEC:
    def __init__(self, store):
        self.store = store
        self.contact = store.settings().get('sec_user_agent') or os.environ.get('SEC_USER_AGENT', '')
        if '@' not in self.contact:
            raise ValueError('This needs your SEC name and contact email in Settings')
        self.last = 0

    def get(self, url, *, raw=False):
        delay = .13-(time.monotonic()-self.last)
        if delay > 0:
            time.sleep(delay)
        self.last = time.monotonic()
        try:
            request = Request(url, headers={'User-Agent': self.contact, 'Accept': 'application/json, application/xml, text/xml'})
            with urlopen(request, timeout=25) as response:
                data = response.read(25_000_001)
            if len(data) > 25_000_000:
                raise ValueError('This needs a source document smaller than 25 MB')
            return data if raw else json.loads(data)
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ValueError('SEC unavailable; cached Following data was preserved: '+str(exc)) from None

    def submissions(self, ident):
        value = self.get('https://data.sec.gov/submissions/CIK'+cik(ident)+'.json')
        if not value.get('name') or cik(value.get('cik', ident)) != cik(ident):
            raise ValueError('This needs SEC submissions for the requested CIK')
        return value

    def company(self, ticker=None):
        entries = self.store.rows('filings/tickers.csv')
        if not entries:
            raw = self.get('https://www.sec.gov/files/company_tickers.json')
            if not isinstance(raw, dict) or not all(isinstance(r, dict) and {'ticker', 'cik_str', 'title'} <= r.keys() for r in raw.values()):
                raise ValueError('This needs the expected SEC company/ticker mapping')
            entries = [{'ticker': r['ticker'], 'cik': cik(r['cik_str']), 'name': r['title']} for r in raw.values()]
            self.store.put_rows('filings/tickers.csv', entries)
        if ticker is None:
            return entries
        row = next((r for r in entries if r['ticker'] == ticker), None)
        if not row:
            raise ValueError('This needs a sourced issuer CIK for '+ticker+'; funds/cash may have no Form 4 coverage')
        return row

    def raw_filing(self, ident, accession, filename):
        if not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):
            raise ValueError('This needs a valid SEC accession number')
        filename = PurePosixPath(filename).name
        if not re.fullmatch(r'[A-Za-z0-9_.-]+\.xml', filename, re.I):
            raise ValueError('This needs the original SEC XML filename')
        folder = f'https://www.sec.gov/Archives/edgar/data/{int(cik(ident))}/{accession.replace("-", "")}/'
        path = 'following/raw/'+accession+'-'+filename
        target = self.store.path(path)
        if not target.exists():
            self.store.write(path, self.get(folder+filename, raw=True).decode('utf-8-sig'), immutable=True)
        return target.read_bytes(), folder+filename

    def insiders(self, ticker, since, limit):
        company = self.company(ticker)
        data = self.submissions(company['cik'])
        filings = recent(data)
        selected = [r for r in filings if r['form'] in {'4', '4/A'} and r['filingDate'] >= since]
        result = []
        for row in selected[:limit]:
            content, source = self.raw_filing(company['cik'], row['accessionNumber'], row['primaryDocument'])
            result += form4(content, accession=row['accessionNumber'], disclosed=row['filingDate'], source=source, issuer_cik=company['cik'])
        return result, {'filings_read': min(len(selected), limit), 'available_recent_filings': len(selected),
                        'limited': len(selected) > limit, 'since': since,
                        'coverage': 'Recent SEC submissions only; bounded to '+str(limit)+' filings per refresh. Amendments are retained as routine, not double-counted as new buys.'}

    def fund(self, ident):
        data = self.submissions(ident)
        selected = [r for r in recent(data) if r['form'] in {'13F-HR', '13F-HR/A'}]
        reports, added = {}, {}
        for row in selected[:12]:
            cover, url = self.raw_filing(ident, row['accessionNumber'], row['primaryDocument'])
            folder = url.rsplit('/', 1)[0]+'/'
            listing = self.get(folder+'index.json')
            files = listing.get('directory', {}).get('item')
            if not isinstance(files, list):
                raise ValueError('This needs the SEC filing-folder document index')
            tables = []
            for file in files:
                name = file.get('name', '')
                if not name.lower().endswith('.xml') or name == PurePosixPath(row['primaryDocument']).name:
                    continue
                raw, _ = self.raw_filing(ident, row['accessionNumber'], name)
                try:
                    xml_document(raw, 'informationTable')
                except ValueError:
                    continue
                tables.append(raw)
            if len(tables) != 1:
                raise ValueError('This needs exactly one complete SEC 13F information table')
            report = form13f(cover, tables[0], filed=row['filingDate'], source=url, accession=row['accessionNumber'])
            if report['amendment'] == 'NEW HOLDINGS':
                added.setdefault(report['quarter'], []).append(report)  # Filed after the original, so seen first.
                continue
            reports.setdefault(report['quarter'], report)  # Latest restatement wins.
            if len(reports) >= 2:
                break
        for quarter, extra in added.items():
            if quarter in reports:
                base = reports[quarter]
                reports[quarter] = {**base, 'positions': base['positions'] + [p for r in extra for p in r['positions']],
                                    'amended_by': [r['accession'] for r in extra]}
        quarters = sorted(reports, reverse=True)
        if len(quarters) < 2:
            raise ValueError('This needs two comparable SEC quarterly holdings reports')
        latest, previous = (reports[q] for q in quarters[:2])
        from datetime import date, timedelta
        end = date.fromisoformat(latest['quarter'])
        month = end.month-2
        prior = (date(end.year, month, 1)-timedelta(days=1)).isoformat()
        if previous['quarter'] != prior:
            raise ValueError('This needs the immediately preceding quarter; missing quarters are not skipped')
        return latest, previous

    def owner_trades(self, ident, since, limit):
        data = self.submissions(ident)
        selected = [r for r in recent(data) if r['form'] in {'4', '4/A'} and r['filingDate'] >= since]
        rows = []
        for row in selected[:limit]:
            raw, source = self.raw_filing(ident, row['accessionNumber'], row['primaryDocument'])
            parsed = form4(raw, accession=row['accessionNumber'], disclosed=row['filingDate'], source=source)
            rows += [r for r in parsed if any(o['cik'] == cik(ident) for o in r['owners'])]
        return rows, {'filings_read': min(len(selected), limit), 'limited': len(selected) > limit, 'since': since}

    def search_managers(self, query, form='13F-HR', listed=True):
        query = str(query).strip()
        if not query:
            return []
        if query.isdigit():
            value = self.submissions(query)
            return [{'cik': cik(query), 'name': value['name']}]
        # Listed companies first (insiders), unless the caller wants 13F filers only (funds).
        matches = [r for r in self.company() if query.casefold() in r['name'].casefold()] if listed else []
        if matches:
            return list({cik(r['cik']): {'cik': cik(r['cik']), 'name': r['name']} for r in matches}.values())[:10]
        if form not in {'13F-HR', '4'}:
            raise ValueError('This needs a fund or insider search')
        data = self.get('https://efts.sec.gov/LATEST/search-index?'+urlencode({'q': query, 'forms': form, 'from': 0, 'size': 30}))
        hits = data.get('hits', {}).get('hits')
        if not isinstance(hits, list):
            raise ValueError('This needs the current SEC fund-name search response; enter a CIK instead')
        result = {}
        for hit in hits:
            row = hit.get('_source', {})
            for name in row.get('display_names') or []:
                match = re.fullmatch(r'(.*?)\s*\(CIK\s+(\d{1,10})\)', name)
                if match and all(token in match[1].casefold() for token in query.casefold().split()):
                    ident = cik(match[2])
                    result[ident] = {'cik': ident, 'name': match[1].strip()}
        return list(result.values())[:10]


def recent(data):
    value = data.get('filings', {}).get('recent', {})
    keys = ('accessionNumber', 'form', 'filingDate', 'primaryDocument')
    if not all(isinstance(value.get(k), list) for k in keys) or len({len(value[k]) for k in keys}) != 1:
        raise ValueError('This needs the expected SEC submissions columns')
    rows = [dict(zip(keys, values)) for values in zip(*(value[k] for k in keys))]
    for row in rows:
        day(row['filingDate'])
    return sorted(rows, key=lambda r: (r['filingDate'], r['accessionNumber']), reverse=True)
