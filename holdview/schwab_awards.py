"""Schwab Equity Award Center: the Equity Details export (.xlsx) as one account's holdings and vest lots.

Equity Awards → View Equity Details → Export gives a spreadsheet with one row per vest: the award, the date
acquired, the price that day (the cost basis per share) and the shares still held ("Available to Sell").
The spreadsheet is turned into CSV text first (``xlsx_to_csv``), so the rest of the import reads it like any download.
"""
from __future__ import annotations

import csv
import io
import json
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime
from decimal import Decimal

from .broker_common import filename_day
from .fidelity import amount

BROKER = 'Schwab'
ACCOUNT = 'Equity Awards'
NAME = 'Equity Award Center'
COLUMNS = ['award date', 'symbol', 'award id', 'share type', 'market value', 'date acquired', 'acquisition price', 'shares', 'available to sell']
_NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def _cell_index(ref):
    letters = re.match(r'[A-Z]+', ref or '')
    index = 0
    for ch in letters.group(0) if letters else '':
        index = index * 26 + ord(ch) - 64
    return index - 1


def xlsx_rows(data):
    """The first worksheet's rows as lists of text; standard library only."""
    try:
        book = zipfile.ZipFile(io.BytesIO(data))
        names = book.namelist()
        shared = []
        if 'xl/sharedStrings.xml' in names:
            for item in ET.fromstring(book.read('xl/sharedStrings.xml')).iter(_NS + 'si'):
                shared.append(''.join(t.text or '' for t in item.iter(_NS + 't')))
        sheets = sorted((n for n in names if re.match(r'xl/worksheets/sheet\d+\.xml$', n)), key=lambda n: int(re.search(r'(\d+)\.xml$', n).group(1)))
        if not sheets:
            raise ValueError
        rows = []
        for row in ET.fromstring(book.read(sheets[0])).iter(_NS + 'row'):
            values = []
            for cell in row.iter(_NS + 'c'):
                at = _cell_index(cell.get('r'))
                while at > len(values):
                    values.append('')
                kind, value = cell.get('t'), cell.find(_NS + 'v')
                if kind == 's' and value is not None:
                    values.append(shared[int(value.text)])
                elif kind == 'inlineStr':
                    values.append(''.join(t.text or '' for t in cell.iter(_NS + 't')))
                else:
                    values.append(value.text or '' if value is not None else '')
            rows.append(values)
        return rows
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError, IndexError):
        raise ValueError('this needs an Excel (.xlsx) download') from None


def xlsx_to_csv(data):
    out = io.StringIO()
    csv.writer(out, lineterminator='\n').writerows(xlsx_rows(data))
    return out.getvalue()


def _rows(text):
    return list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))


def detect_text(text):
    rows = _rows(text)
    return bool(rows) and set(COLUMNS) <= {c.strip().lower() for c in rows[0]}


HISTORY = {'date', 'action', 'symbol', 'description', 'quantity', 'amount', 'awardid', 'vestfairmarketvalue'}
ACTIONS = {'deposit': 'buy', 'dividend': 'dividend', 'journal': 'journal', 'sale': 'sell', 'wire transfer': 'withdrawal',
           'tax withholding': 'fee', 'adjustment': 'other'}


def detect_activity(text):
    rows = _rows(text)
    return bool(rows) and HISTORY <= {c.strip().lower() for c in rows[0]}


def parse_activity(text, filename='', account=''):
    """Transaction History → Export (CSV). Each transaction may be followed by detail lines with no date:
    a vest's award and fair market value, or a sale's lots with their cost and realized gain."""
    from .broker_common import activity_rows, summary
    rows = _rows(text)
    if not detect_activity(text):
        raise ValueError('this needs the Equity Award Center transaction history export')
    headers = [h.strip().lower() for h in rows[0]]
    events = []
    for line, values in enumerate(rows[1:], 2):
        raw = dict(zip(headers, (v.strip() for v in values)))
        try:
            if raw.get('date'):
                events.append({'raw': raw, 'details': [], 'line': line})
            elif events and any(raw.values()):
                events[-1]['details'].append(raw)
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    items, gains = [], []
    for event in events:
        raw, details = event['raw'], event['details']
        try:
            text_action = raw.get('action', '')
            action = ACTIONS.get(text_action.lower(), 'other')
            quantity, value, fees = amount(raw.get('quantity')), amount(raw.get('amount')), amount(raw.get('feesandcommissions'))
            when = _day(raw['date'], 'the date')
            description, description2, price, gain = text_action, raw.get('description', ''), None, None
            if action == 'buy':
                # A vest: shares arrive at the day's fair market value, which is their cost basis.
                vest = details[0] if details else {}
                price = amount(vest.get('vestfairmarketvalue'))
                granted = vest.get('awarddate', '')
                description = f"RSU vest · award {vest.get('awardid', '')}" + (f" granted {granted}" if granted else '')
                description2 = f"vested {vest.get('vestdate', '')}" if vest.get('vestdate') else ''
            elif action == 'sell':
                lots = [d for d in details if d.get('shares')]
                gain = sum((amount(d.get('realizedgainloss')) or Decimal(0) for d in lots), Decimal(0)) if lots else None
                prices = {d.get('saleprice') for d in lots if d.get('saleprice')}
                price = amount(prices.pop()) if len(prices) == 1 else None
                terms = sorted({d.get('holdingperiod', '').lower() for d in lots if d.get('holdingperiod')})
                description2 = f"{len(lots)} lots" + (f", {' and '.join(terms)}" if terms else '') + (f' · fees {fees}' if fees else '')
                if quantity is not None:
                    quantity = -abs(quantity)
            items.append({'account': account or ACCOUNT, 'date': when, 'ticker': raw.get('symbol', '').upper(), 'action': action,
                          'quantity': quantity, 'price': price, 'amount': value, 'description': description, 'description2': description2})
            gains.append(gain)
        except ValueError as exc:
            raise ValueError(f"Line {event['line']}: {exc}") from None
    out = activity_rows(items, BROKER, 'schwab-awards')
    for row, gain in zip(out, gains):
        if gain is not None:
            row['realized_gain'] = str(gain)
    dates = sorted(r['date'] for r in out)
    end = max(filename_day(filename) or '', dates[-1] if dates else '')
    return summary(out, dates[0] if dates else '', end, filename_day(filename), [account or ACCOUNT])


def _day(value, label):
    raw = str(value or '').strip()
    for fmt in ('%m-%d-%Y', '%m/%d/%Y', '%Y-%m-%d'):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f'this needs {label} as a date; got {value!r}')


def vests(text):
    """Every vest row, held or not, with Holdview's names; checked as it is read."""
    rows = _rows(text)
    if not rows or not detect_text(text):
        raise ValueError('this needs the Equity Award Center Equity Details export')
    headers = [h.strip().lower() for h in rows[0]]
    out = []
    for line, values in enumerate(rows[1:], 2):
        raw = dict(zip(headers, (v.strip() for v in values)))
        if not raw.get('symbol'):
            continue  # The totals and the disclaimer lines.
        try:
            held, deposited, price, value = (amount(raw.get(k)) for k in ('available to sell', 'shares', 'acquisition price', 'market value'))
            if held is None or price is None or held < 0:
                raise ValueError('this needs the shares available and the acquisition price on every vest')
            out.append({'ticker': raw['symbol'].upper(), 'award_id': raw.get('award id', ''), 'award_date': _day(raw['award date'], 'the award date'),
                        'share_type': raw.get('share type', ''), 'acquired': _day(raw['date acquired'], 'the date acquired'),
                        'deposited': deposited or Decimal(0), 'held': held, 'price': price, 'value': value or Decimal(0)})
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    if not out:
        raise ValueError('this Equity Details export has no awards')
    return out


def parse(text, as_of='', account_types=None, asset_types=None, filename='', cash=''):
    """One holding per symbol still held, valued at Schwab's market value, plus the cash you enter (the export has none).

    Returns (positions, accounts, warnings)."""
    from .imports import SCHEMAS
    as_of = as_of or filename_day(filename)
    if not as_of:
        raise ValueError('this needs the date the Equity Details were exported')
    account_type = (account_types or {}).get(ACCOUNT) or 'taxable'
    held = [v for v in vests(text) if v['held'] > 0]
    if not held:
        raise ValueError('every award in this export has been sold or transferred: nothing is held')
    positions = []
    for ticker in dict.fromkeys(v['ticker'] for v in held):
        mine = [v for v in held if v['ticker'] == ticker]
        shares = sum((v['held'] for v in mine), Decimal(0))
        value = sum((v['value'] for v in mine), Decimal(0))
        basis = sum((v['held'] * v['price'] for v in mine), Decimal(0)).quantize(Decimal('0.01'))
        out = {field: '' for field in SCHEMAS['positions']}
        out.update(broker=BROKER, account=ACCOUNT, account_type=account_type, as_of=as_of, ticker=ticker, asset_type='stock',
                   description=f'{ticker} from stock awards', registration=NAME, active_ticker='true', shares=str(shares),
                   price=str((value / shares).quantize(Decimal('0.0001'))) if value and shares else '', cost_basis=str(basis),
                   market_value=str(value), security_id=ticker, source_format='schwab-awards', basis_source='schwab')
        positions.append(out)
    balance = amount(cash) if str(cash or '').strip() else None
    if balance is not None and balance < 0:
        raise ValueError('this needs a cash balance of zero or more')
    if balance:
        out = {field: '' for field in SCHEMAS['positions']}
        out.update(broker=BROKER, account=ACCOUNT, account_type=account_type, as_of=as_of, ticker='CASH', asset_type='cash',
                   description='Cash in the Equity Award Center', registration=NAME, active_ticker='false', shares=str(balance),
                   price='1', market_value=str(balance), security_id='CASH', source_format='schwab-awards', basis_source='entered')
        positions.append(out)
    accounts = [{'account': ACCOUNT, 'name': NAME, 'masked': '', 'account_type': account_type, 'holdings': len(positions),
                 'value': str(sum((Decimal(p['market_value']) for p in positions), Decimal(0)))}]
    warnings = [] if balance is not None else ['The export has no cash balance: enter the cash Equity Awards shows, if any.']
    return positions, accounts, warnings


def parse_lots(text, filename='', as_of=''):
    """Each vest still held is a tax lot: the price on the date acquired is its cost basis per share."""
    from .imports import SCHEMAS
    from .store import digest
    as_of = as_of or filename_day(filename)
    if not as_of:
        raise ValueError('this needs the date the Equity Details were exported')
    lots, seen = [], {}
    for v in vests(text):
        if v['held'] <= 0:
            continue
        identity = json.dumps([v['ticker'], v['award_id'], v['acquired']])
        seen[identity] = seen.get(identity, 0) + 1
        out = {field: '' for field in SCHEMAS['lots']}
        out.update(broker=BROKER, account=ACCOUNT, ticker=v['ticker'], acquired=v['acquired'], shares=str(v['held']),
                   cost_basis=str((v['held'] * v['price']).quantize(Decimal('0.01'))), unit_cost=str(v['price']),
                   market_value=str(v['value']), security_id=v['ticker'], source_format='schwab-awards',
                   lot_id='schwab-award-' + digest(json.dumps([identity, seen[identity]]))[:24],
                   award_id=v['award_id'], award_date=v['award_date'], award_shares=str(v['deposited']))
        lots.append(out)
    return {'as_of': as_of, 'lots': lots}


def preview(text, filename='', asset_types=None):
    from datetime import date
    as_of = filename_day(filename)
    positions, accounts, warnings = parse(text, as_of or date.today().isoformat(), filename=filename)
    lots = parse_lots(text, filename, as_of or date.today().isoformat())['lots']
    awards = sorted({(v['award_id'], v['award_date']) for v in vests(text)}, key=lambda a: a[1])
    return {'format': 'schwab', 'broker': BROKER, 'source': 'schwab-awards', 'as_of': as_of, 'accounts': accounts, 'warnings': warnings,
            'positions': [{k: p[k] for k in ('account', 'ticker', 'description', 'shares', 'market_value', 'cost_basis', 'asset_type')} for p in positions],
            'lots': {'count': len(lots), 'first': min(l['acquired'] for l in lots), 'last': max(l['acquired'] for l in lots), 'awards': len(awards)}}
