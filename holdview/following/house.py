"""House periodic transaction reports: the Clerk's public yearly index, so you can pick a member instead of hunting.

The Clerk publishes one ZIP per year listing every financial disclosure filed (member, district, filing type,
date, document ID). Filing type "P" is a periodic transaction report, the stock-trade disclosure; its PDF lives
at a fixed official URL built from the year and document ID. Nothing here reads the PDFs: a saved report goes
through the existing agent-proposes, you-confirm Congress flow.
"""
import io
import json
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime
from urllib.request import Request, urlopen

BASE = 'https://disclosures-clerk.house.gov/public_disc'
MAX_AGE = 24 * 3600


def _fetch(url):
    request = Request(url, headers={'User-Agent': 'Holdview local research app'})
    with urlopen(request, timeout=60) as response:
        return response.read(40 * 1024 * 1024)


def report_url(year, doc_id):
    return f'{BASE}/ptr-pdfs/{int(year)}/{int(doc_id)}.pdf'


def annual_url(year, doc_id):
    return f'{BASE}/financial-pdfs/{int(year)}/{int(doc_id)}.pdf'


def parse(data, year):
    """Trade reports (kind P) and annual disclosures (kind O, the yearly list of assets) from one index ZIP."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        name = next((n for n in archive.namelist() if n.lower().endswith('.xml')), None)
        if not name:
            raise ValueError('The House index had no XML listing')
        root = ET.fromstring(archive.read(name))
    rows = []
    for member in root.iter('Member'):
        text = lambda tag: (member.findtext(tag) or '').strip()
        doc, kind = text('DocID'), text('FilingType')
        if kind not in {'P', 'O'} or not doc.isdigit():
            continue
        try:
            filed = datetime.strptime(text('FilingDate'), '%m/%d/%Y').date().isoformat()
        except ValueError:
            filed = ''
        first, last = text('First'), text('Last')
        rows.append({'first': first, 'last': last, 'name': ' '.join(p for p in (text('Prefix'), first, last, text('Suffix')) if p),
                     'district': text('StateDst'), 'year': int(year), 'doc_id': doc, 'filed': filed, 'kind': kind,
                     'url': report_url(year, doc) if kind == 'P' else annual_url(year, doc)})
    return rows


FIRST_YEAR = 2015  # the House index lists trade reports from 2015 on


def index(store, years, *, fetch=_fetch):
    """Cached index rows for the given years. This year and last are re-downloaded at most once a day;
    older years no longer change, so they are downloaded once."""
    rows, errors = [], []
    current = store.today().year
    for year in years:
        cache = f'following/house-index-{int(year)}.v2.json'
        path = store.path(cache)
        fresh = path.exists() and (int(year) < current - 1 or time.time() - path.stat().st_mtime < MAX_AGE)
        try:
            if not fresh:
                parsed = parse(fetch(f'{BASE}/financial-pdfs/{int(year)}FD.zip'), year)
                store.write(cache, json.dumps(parsed))
            rows += json.loads(path.read_text())
        except (OSError, ValueError, zipfile.BadZipFile, ET.ParseError) as exc:
            if path.exists():
                rows += json.loads(path.read_text())
            errors.append(f'{year}: {exc}')
    return rows, errors


def member_key(row):
    """One person across years: first and last name plus state (districts change with redistricting)."""
    return '|'.join((row['first'].casefold(), row['last'].casefold(), row['district'][:2]))


def members(store, *, fetch=_fetch, today=None):
    """Members with trade reports this year and last, most reports first."""
    year = (today or store.today()).year
    rows, errors = index(store, [year, year - 1], fetch=fetch)
    grouped = {}
    for row in rows:
        if row.get('kind', 'P') != 'P':
            continue
        key = member_key(row)
        name = ' '.join(p for p in (row['first'], row['last']) if p)  # no "Hon." prefix: it is on nearly every row
        item = grouped.setdefault(key, {'id': key, 'name': name, 'last': row['last'],
                                        'district': row['district'], 'reports': []})
        item['reports'].append({k: row[k] for k in ('doc_id', 'year', 'filed', 'url')})
    # Trades you already confirmed from a report, whatever the stock: the Following feed only keeps
    # held and watched tickers, but the picker should show everything a report you read contains.
    from .service import items
    confirmed = {}
    for row in items(store):
        if row['source_kind'] == 'congress' and row.get('source_url'):
            confirmed.setdefault(row['source_url'], []).append(
                {k: row.get(k) for k in ('id', 'type', 'ticker', 'security', 'traded', 'owner', 'range_label', 'amount_lower', 'amount_upper')})
    follows = {f['id']: f for f in followed(store)}
    result = []
    for item in grouped.values():
        # Followed members: pinned in the picker, with a count of reports filed since you last opened them.
        mine = follows.get(item['id'])
        item['followed'] = bool(mine)
        item['new'] = sum(r['filed'] > mine['seen'] for r in item['reports']) if mine else 0
        for report in item['reports']:
            report['trades'] = sorted(confirmed.get(report['url'], []), key=lambda t: t.get('traded') or '', reverse=True)
        item['reports'].sort(key=lambda r: r['filed'], reverse=True)
        item['count'] = len(item['reports'])
        item['latest'] = item['reports'][0]['filed']
        item['reports'] = item['reports'][:12]
        result.append(item)
    result.sort(key=lambda m: (-m['count'], m['last']))
    return {'members': result, 'errors': errors, 'source': f'{BASE.rsplit("/", 1)[0]}/FinancialDisclosure'}


def followed(store):
    """House members you follow, like bookmarks: {id, name, district, followed, seen}."""
    from .service import load
    return load(store, 'house-follows', [])


def follow(store, member_id, *, remove=False, fetch=_fetch):
    """Follow (or stop following) a House member from the index. Reports already filed count as seen."""
    from .service import save
    rows = [f for f in followed(store) if f['id'] != member_id]
    if not remove:
        member = next((m for m in members(store, fetch=fetch)['members'] if m['id'] == member_id), None)
        if not member:
            raise ValueError('This needs a House member from the trade report index')
        rows.append({'id': member['id'], 'name': member['name'], 'district': member['district'],
                     'followed': store.today().isoformat(), 'seen': member['latest']})
    save(store, 'house-follows', rows)
    return {'followed': not remove, 'id': member_id}


def mark_seen(store, member_id, latest):
    """Opening a followed member clears their new-report count."""
    from .service import save
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(latest)):
        raise ValueError('This needs the latest filing date as YYYY-MM-DD')
    rows = followed(store)
    for row in rows:
        if row['id'] == member_id and latest > row['seen']:
            row['seen'] = latest
    save(store, 'house-follows', rows)
    return {'seen': True}


def _checked(store, year, doc_id):
    if not str(doc_id).isdigit() or not str(year).isdigit() or not 2008 <= int(year) <= store.today().year:
        raise ValueError('This needs a House report year and document ID from the index')
    return int(year), int(doc_id)


def report_pdf(store, year, doc_id, *, fetch=_fetch):
    """The official report PDF, downloaded once and kept in a private cache (not added to Sources)."""
    year, doc_id = _checked(store, year, doc_id)
    cache = f'following/house-reports/{year}-{doc_id}.pdf'
    path = store.path(cache)
    if path.exists():
        return path.read_bytes()
    data = fetch(report_url(year, doc_id))
    if not data.startswith(b'%PDF-'):
        raise ValueError('The House Clerk did not return a PDF for this report')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def save_report(store, year, doc_id, name='', filed='', *, fetch=_fetch):
    """Download one official report PDF into Sources & PDFs, with its official URL recorded."""
    from ..research import upload_pdf
    _checked(store, year, doc_id)
    if filed and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(filed)):
        raise ValueError('This needs the filing date as YYYY-MM-DD')
    url = report_url(year, doc_id)
    data = report_pdf(store, year, doc_id, fetch=fetch)
    label = re.sub(r'[^A-Za-z0-9 .-]', '', str(name))[:80].strip() or 'House member'
    row = upload_pdf(store, f'{label} House trade report {int(doc_id)}.pdf', data, filed or '', source_url=url,
                     details={'provider': 'U.S. House Clerk', 'report_type': 'Periodic transaction report'})
    # An identical PDF saved earlier keeps its own record; the reader still needs this report's official URL.
    return {**row, 'source_url': row.get('source_url') or url}


# The e-filed report's transaction table, read straight from the PDF's text (no AI). pypdf gives one
# line per wrapped cell line: an asset (owner code first, ending in an asset code like [ST]), then the
# transaction line (type, trade date, notification date, amount range), then small-caps labels whose
# letters come out as "F S: New", "S O: <subholding>", "D: <description>".
_TXN = re.compile(r'^(P|S \(partial\)|S|E)\s+(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+(.+)$')
# Cells pypdf ran together on one line: a transaction after asset text, or an amount's second line after an asset code.
_INLINE = re.compile(r'\s+(?=(?:P|S \(partial\)|S|E)\s+\d{2}/\d{2}/\d{4}\s+\d{2}/\d{2}/\d{4}\s)|(?<=\])\s+(?=\$|Over )')
_CODE = re.compile(r'\[([A-Z]{2})\]$')
_LABEL = re.compile(r'^([A-Z](?:\s[A-Z])*)\s?:\s*(.*)$')
_HEADER = ('Gains >', '$200?', 'ID Owner Asset', 'Date Notification', 'Amount Cap.', 'Filing ID #', '* For the complete')
_OWNERS = {'SP': 'spouse', 'JT': 'joint', 'DC': 'dependent child'}
_TYPES = {'P': 'buy', 'S': 'sell', 'S (partial)': 'partial sale', 'E': 'exchange'}


def _iso(day):
    month, date, year = day.split('/')
    return f'{year}-{month}-{date}'


def parse_report(pages):
    """Trade rows from a House periodic transaction report's page texts. Empty for scanned reports."""
    lines = []
    for page in pages:
        for raw in (page or '').splitlines():
            line = ' '.join(raw.replace('\x00', '').split())
            if line:
                lines.extend(part.strip() for part in _INLINE.sub('\n', line).split('\n'))
    if not any(line.startswith('Gains >') for line in lines):
        return []
    rows, buffer, started, i = [], [], False, 0
    pending = None  # an asset whose transaction line hasn't come yet

    def finish(row, text):
        owner = re.match(r'^(SP|JT|DC)\s+', text)
        if owner:
            row['owner'] = _OWNERS[owner.group(1)]
            text = text[owner.end():]
        code = _CODE.search(text)
        if code:
            row['asset_code'] = code.group(1)
            text = text[:code.start()].strip()
        ticker = re.findall(r'\(([A-Z][A-Z0-9.\-]{0,9})\)', text)
        if ticker:
            row['ticker'] = ticker[-1]
            text = text[:text.rfind(f'({ticker[-1]})')].strip() + text[text.rfind(f'({ticker[-1]})') + len(ticker[-1]) + 2:]
        row['asset'] = re.sub(r'\s*-\s*$', '', ' '.join(text.split()))

    while i < len(lines):
        line = lines[i]
        if line.startswith('Gains >'):
            started = True
        txn = _TXN.match(line) if started else None
        label = _LABEL.match(line) if started else None
        if txn:
            amount = txn.group(4)
            while amount.endswith('-') and i + 1 < len(lines) and lines[i + 1].startswith(('$', 'Over')):
                i += 1
                amount += ' ' + lines[i]
            row = {'type': _TYPES[txn.group(1)], 'traded': _iso(txn.group(2)), 'notified': _iso(txn.group(3)),
                   'amount': ' '.join(amount.split()), 'owner': 'self', 'asset': '', 'ticker': '', 'asset_code': '',
                   'subholding': '', 'description': ''}
            text = pending if pending is not None else ' '.join(buffer)
            finish(row, text)
            # A row split by a page break: its asset's last line (with the [ST] code) comes on the next page.
            row['_open'] = pending is None
            rows.append(row)
            pending, buffer = None, []
        elif not started or line.startswith(_HEADER) or line in ('Type', 'Date', 'Transaction'):
            pass
        elif line.startswith(('$', 'Over')) and rows and rows[-1]['amount'].endswith('-'):
            rows[-1]['amount'] += ' ' + line  # the amount's second line, after a page break
        elif label:
            key = {'S O': 'subholding', 'D': 'description'}.get(label.group(1))
            if key and rows:
                rows[-1][key] = label.group(2)
            buffer = []
        else:
            buffer.append(line)
            if _CODE.search(line):
                text = ' '.join(buffer)
                buffer = []
                if rows and rows[-1]['_open']:
                    finish(rows[-1], f"{rows[-1]['asset']} {text}".strip())
                    rows[-1]['_open'] = False
                else:
                    pending = text
        i += 1
    for row in rows:
        row.pop('_open')
    return rows


def report_trades(store, year, doc_id, *, fetch=_fetch):
    """The trades listed in one House report, read from its text, plus the official URL."""
    from pypdf import PdfReader
    data = report_pdf(store, year, doc_id, fetch=fetch)
    trades = read_trades(data)
    if not trades:  # fall back to plain text for a layout the table reader doesn't know
        trades = parse_report([page.extract_text() or '' for page in PdfReader(io.BytesIO(data)).pages])
    return {'url': report_url(int(year), int(doc_id)), 'trades': trades}


# Reading the report as a table: every piece of text keeps its position, so each piece falls under the
# column heading above it. This one reader handles the current trade report layout, the older one
# (2014-2022) and the annual report's list of assets, where reading plain text runs columns together.
_LABELS = {'fs': 'status', 'filingstatus': 'status', 'so': 'subholding', 'subholdingof': 'subholding',
           'd': 'description', 'description': 'description', 'l': 'location', 'location': 'location',
           'c': 'comment', 'comments': 'comment', 'comment': 'comment'}
_TYPE = re.compile(r'^(P|S \(partial\)|S|E)$')
_VALUE = re.compile(r'^(\$[\d,]+|Over \$|None|Undetermined|Spouse/DC Over)')
_RANGE = re.compile(r'\$([\d,]+)(?:\s*-\s*\$([\d,]+))?')


def _fragments(data):
    """Text pieces per page as (x, y, text), top of the page first."""
    from pypdf import PdfReader
    pages = []
    for page in PdfReader(io.BytesIO(data)).pages:
        found = []

        def visit(text, cm, tm, font, size):
            text = text.replace('\x00', '')
            if text.strip():
                found.append((tm[4] * cm[0] + cm[4], tm[5] * cm[3] + cm[5], ' '.join(text.split())))
        try:
            page.extract_text(visitor_text=visit)
        except Exception:  # a damaged page reads as empty; the report then counts as unreadable
            found = []
        pages.append(sorted(found, key=lambda f: (-round(f[1], 1), f[0])))
    return pages


def _lines(pieces):
    """Pieces in one column grouped into lines (same height), top first."""
    lines = []
    for x, y, text in sorted(pieces, key=lambda p: (-p[1], p[0])):
        if lines and abs(lines[-1][0] - y) < 2:
            lines[-1][1].append((x, text))
        else:
            lines.append([y, [(x, text)]])
    return [' '.join(t for _, t in sorted(parts)) for _, parts in lines]


def _header(page, names):
    """Column starts from this page's heading row, or None if the page has no heading."""
    anchor = next((f for f in page if f[2].lower() == 'asset'), None)
    if not anchor:
        return None
    row = [f for f in page if abs(f[1] - anchor[1]) < 2]
    cols = []
    for x, _, text in row:
        key = text.lower()
        if key in names:
            cols.append((x, names[key]))
    # The heading can take three lines ("Cap." / "Gains >" / "$200?"); rows start below its last line.
    words = set(names) | {'type', 'date', 'gains >', '$200?', '$1,000?'}
    bottom = min(f[1] for f in page if anchor[1] - 30 < f[1] <= anchor[1] + 1 and f[2].lower() in words)
    return sorted(cols), bottom


def _column(cols, x):
    name = None
    for start, col in cols:
        if x + 4 >= start:
            name = col
    return name


def _split_asset(lines):
    """The asset name (lines before any label) and the labelled details under it."""
    asset, details, current = [], {}, None
    for line in lines:
        key = re.sub(r'\s', '', line.split(':', 1)[0]).lower() if ':' in line else ''
        if key in _LABELS:
            current = _LABELS[key]
            details[current] = line.split(':', 1)[1].strip()
        elif current:
            details[current] = f'{details[current]} {line}'.strip()
        else:
            asset.append(line)
    return ' '.join(asset), details


def _asset_fields(text):
    """Owner code, asset code, ticker and clean name from an asset cell.

    Older reports print names in small capitals, which read back as "(gE)" or "(AAPl)", so codes and
    tickers are matched in any case and upper-cased; "401(k)"-style parentheses after a digit are not tickers.
    """
    out = {'owner': 'self', 'asset_code': '', 'ticker': ''}
    owner = re.match(r'^(SP|JT|DC)\s+', text)
    if owner:
        out['owner'] = _OWNERS[owner.group(1)]
        text = text[owner.end():]
    code = re.search(r'\[([A-Za-z]{2})\]', text)
    if code:
        out['asset_code'] = code.group(1).upper()
        text = (text[:code.start()] + text[code.end():]).strip()
    found = None
    for match in re.finditer(r'(?<![0-9])\(\s*([A-Za-z][A-Za-z.\s-]{0,9})\)', text):
        symbol = re.sub(r'\s', '', match.group(1))
        if 1 <= len(symbol) <= 6 and re.fullmatch(r'[A-Za-z]+(?:[.-][A-Za-z]{1,2})?', symbol):
            found = (match, symbol.upper())
    if found:
        out['ticker'] = found[1]
        text = text[:found[0].start()] + text[found[0].end():]
    name = re.sub(r'\s*[-,]\s*$', '', ' '.join(text.split()))
    out['asset'] = name[:1].upper() + name[1:]
    return out


def _rows(data, names, anchor_col, is_anchor, schedule=None):
    """Records of a report table: one per anchor piece, with every column's text lines under it."""
    records, cols, bottom, section, last = [], None, None, None, None
    for number, page in enumerate(_fragments(data)):
        head = _header(page, names)
        if head:
            cols, bottom = head
        if not cols:
            continue
        asset_x = next((x for x, n in cols if n == 'asset'), 0)
        shift = -1000 * number  # keeps pieces from later pages below earlier ones when a row spans pages
        # The asset-type footnote ends the table on a page; what follows is the signature block.
        end = max((f[1] for f in page if f[2].startswith('* For the complete')), default=None)
        owned = []
        for x, y, text in page:
            if end is not None and y <= end + 1:
                continue
            # Annual reports have lettered schedules; a heading like "S A: A..." starts schedule A.
            heading = re.match(r'^S ([A-Z]):', text) if x < asset_x - 1 else None
            if heading:
                section = heading.group(1)
                continue
            if schedule and section != schedule:
                continue
            if head and y >= bottom - 1:
                continue
            if text.startswith(('Filing ID #', '* For the complete', '* Asset class details')):
                continue
            owned.append((x, y, text, _column(cols, x)))
        tops = []
        for x, y, text, col in owned:
            if col != anchor_col:
                continue
            # A range's second line ("$25,000,000" under "$5,000,001 -") is not a new row, even across a page break.
            wrapped = last and last[1].rstrip().endswith('-') and (
                (last[2] == number and 0 < last[0] - y < 16) or (last[2] != number and not tops))
            if is_anchor(text) and not wrapped:
                tops.append(y)
            last = (y, text, number)
        tops = sorted(set(tops), reverse=True)
        new = [{} for _ in tops]
        for x, y, text, col in owned:
            target = next((i for i, top in enumerate(tops) if y <= top + 2 and (i + 1 == len(tops) or y > tops[i + 1] + 2)), None)
            if target is None:
                if records:  # above this page's first row: the previous page's last row carries on
                    records[-1].setdefault(col, []).append((x, y + shift, text))
                continue
            new[target].setdefault(col, []).append((x, y + shift, text))
        records += new
    return [{col: _lines(pieces) for col, pieces in record.items() if col} for record in records]


_PTR_COLUMNS = {'owner': 'owner', 'asset': 'asset', 'transaction': 'type', 'date': 'traded', 'notification': 'notified', 'amount': 'amount',
                'cap.': 'gains', 'id': 'id'}
_ANNUAL_COLUMNS = {'owner': 'owner', 'asset': 'asset', 'value of asset': 'value', 'income type(s)': 'income_type', 'income': 'income',
                   'tx. >': 'tx'}


def read_trades(data):
    """Trade rows from a periodic transaction report PDF, any layout since 2014. Empty for scanned paper."""
    rows = []
    for cells in _rows(data, _PTR_COLUMNS, 'type', lambda t: bool(_TYPE.match(t.strip()))):
        kind = ' '.join(cells.get('type', [])).strip()
        traded = re.search(r'\d{2}/\d{2}/\d{4}', ' '.join(cells.get('traded', [])))
        notified = re.search(r'\d{2}/\d{2}/\d{4}', ' '.join(cells.get('notified', [])))
        amount = re.search(r'(?:Over |Spouse/DC Over )?\$[\d,]+(?:\s*-\s*\$[\d,]+)?', ' '.join(cells.get('amount', [])))
        amount = ' '.join(amount.group().split()) if amount else ''
        if amount.endswith('-'):
            amount = amount[:-1].strip()
        if kind not in _TYPES or not traded:
            continue
        asset, details = _split_asset(cells.get('asset', []))
        owner = ' '.join(cells.get('owner', [])).strip()
        fields = _asset_fields(f'{owner} {asset}'.strip() if owner in _OWNERS else asset)
        rows.append({'type': _TYPES[kind], 'traded': _iso(traded.group()), 'notified': _iso(notified.group()) if notified else '',
                     'amount': amount, **fields, 'subholding': details.get('subholding', ''), 'description': details.get('description', '')})
    return rows


def read_assets(data):
    """Schedule A of an annual financial disclosure: each asset with its owner and value range."""
    rows = []
    for cells in _rows(data, _ANNUAL_COLUMNS, 'value', lambda t: bool(_VALUE.match(t.strip())), schedule='A'):
        asset, details = _split_asset(cells.get('asset', []))
        if not asset:
            continue
        owner = ' '.join(cells.get('owner', [])).strip()
        value = ' '.join(' '.join(cells.get('value', [])).split())
        fields = _asset_fields(f'{owner} {asset}'.strip() if owner in _OWNERS else asset)
        low, high = amount_bounds(value)
        rows.append({**fields, 'value': value, 'low': low, 'high': high, 'description': details.get('description', ''),
                     'location': details.get('location', '')})
    return rows


def amount_bounds(text):
    """Dollar bounds of a disclosed range: "$1,001 - $15,000" -> (1001, 15000); "Over $X" -> (X, None)."""
    match = _RANGE.search(text or '')
    if not match:
        return None, None
    low = int(match.group(1).replace(',', ''))
    high = int(match.group(2).replace(',', '')) if match.group(2) else None
    if text.strip().lower().startswith(('over', 'spouse/dc over')):
        return low, None
    return low, high if high is not None else low
