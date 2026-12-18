"""HSBC Securities (USA) brokerage downloads, from Pershing's NetXInvestor site ("Manage my brokerage account").

Each page's download icon offers Export to Excel (.xlsx); Holdview turns the workbook into CSV text first.
Every export starts with a few title lines (the page name, "Account Number: …", totals) above its table, and gives
dates as spreadsheet day numbers (46374 is Dec 18, 2026).

- Holdings (Holdings.xlsx): one line per holding with Security ID, Quantity, Price, Market Value and Gain/Loss $.
- Unrealized Gain/Loss (UnrealizedGainLoss_MM_DD_YYYY.xlsx): a total line per holding, then its tax lots.
- History (History.xlsx): dividends, buys, sells, splits and fees for the period chosen on the page.
- Realized Gain/Loss (RealizedGainLoss_MM_DD_YYYY.xlsx): the gain on each sale, by lot.
"""
from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from .broker_common import activity_rows, amount, day, summary, ticker_or_blank

BROKER = 'HSBC'
NAME = 'Brokerage Account'
HOLDINGS = {'security id', 'cusip', 'account number', 'description', 'asset classification', 'quantity', 'price',
            'market value', 'gain/loss $'}
LOTS = {'security', 'account number', 'quantity', 'unit cost', 'total cost', 'term', 'opening trade date',
        'opening transaction', 'lot #'}
HISTORY = {'date', 'type', 'security id', 'activity description', 'net amount', 'details', 'trade date', 'quantity',
           'price', 'settlement date'}
REALIZED = {'security', 'account number', 'gain / loss', 'opening date', 'cost basis', 'closing date', 'proceeds',
            'quantity', 'term'}
CASH_IDS = {'USD999997'}
SPREADSHEET_EPOCH = date(1899, 12, 30)


def _rows(text):
    return [[c.strip() for c in r] for r in csv.reader(io.StringIO(text.lstrip('\ufeff')))]


def _table(text, columns):
    """(title lines, [(line, row dict)]) for the export's table with these columns, or (lines, None)."""
    rows = _rows(text)
    for i, cells in enumerate(rows):
        names = [c.lower() for c in cells]
        if columns <= set(names):
            body = [(n, dict(zip(names, r))) for n, r in enumerate(rows[i + 1:], i + 2) if any(r)]
            return [' '.join(c for c in r if c) for r in rows[:i]], body
    return [' '.join(c for c in r if c) for r in rows[:12]], None


def _detect(text, columns):
    return _table(text, columns)[1] is not None


def detect_text(text):
    return _detect(text, HOLDINGS)


def detect_activity(text):
    return _detect(text, HISTORY)


def detect_lots(text):
    return _detect(text, LOTS)


def detect_realized(text):
    return _detect(text, REALIZED)


def _day(value, label):
    """A spreadsheet day number (46374) or a written date (12/18/2026); '' for N/A."""
    raw = str(value or '').strip()
    if raw in {'', 'N/A', 'Multiple'}:
        return ''
    if re.fullmatch(r'\d{5}(\.\d+)?', raw):
        return (SPREADSHEET_EPOCH + timedelta(days=int(float(raw)))).isoformat()
    return day(raw, label)


def _title_day(lines, label):
    for line in lines:
        match = re.search(r'(?:as of|as of date)\s*:?\s*(\d{1,2}/\d{1,2}/\d{4})', line, re.I)
        if match:
            return day(match.group(1), label)
    return ''


def _filename_day(filename):
    match = re.search(r'(\d\d)[_-](\d\d)[_-](20\d\d)', filename or '')
    if match:
        m, d, y = (int(x) for x in match.groups())
        try:
            return date(y, m, d).isoformat()
        except ValueError:
            return ''
    return ''


def _number(value, label):
    raw = str(value or '').strip()
    if raw in {'', 'N/A', '--'}:
        return None
    try:
        return amount(raw)
    except ValueError:
        raise ValueError(f'{label}: this needs a number; got {value!r}') from None


def _asset(ticker, name, classification, asset_types):
    upper = f' {name.upper()} '
    if ticker in CASH_IDS:
        return 'cash'
    if 'MONEY MARKET' in upper or 'MONEY MKT' in upper:
        return 'money_market'
    if ticker in asset_types:
        return asset_types[ticker]
    if ' ETF ' in upper or ' TR UNIT' in upper or ' GOLD SHS' in upper or ' ETF' in upper:
        return 'etf'
    if len(ticker) == 5 and ticker.endswith('X'):
        return 'fund'
    return 'stock' if classification.lower() == 'equity' else 'unclassified'


def parse(text, as_of='', account_types=None, asset_types=None, filename=''):
    from .imports import SCHEMAS
    lines, body = _table(text, HOLDINGS)
    as_of = as_of or _title_day(lines, 'the holdings date') or date.today().isoformat()
    account_types, asset_types = dict(account_types or {}), dict(asset_types or {})
    accounts, positions, warnings = {}, [], []
    for line, raw in body:
        number = raw.get('account number', '')
        security = raw.get('security id', '').upper()
        if not number or not security:
            continue
        try:
            shares = _number(raw.get('quantity'), f'Line {line} quantity')
            price = _number(raw.get('price'), f'Line {line} price')
            value = _number(raw.get('market value'), f'Line {line} market value')
            gain = _number(raw.get('gain/loss $'), f'Line {line} gain')
        except ValueError as exc:
            raise ValueError(str(exc)) from None
        if not shares or shares <= 0:
            continue
        name = raw.get('description', '')
        asset = _asset(security, name, raw.get('asset classification', ''), asset_types)
        ticker = 'CASH' if asset == 'cash' else ticker_or_blank(security)
        if not ticker:
            warnings.append(f'Skipped {name or security}: no ticker Holdview can track.')
            continue
        if asset in {'cash', 'money_market'}:
            price, basis = Decimal(1), value
        else:
            # A gain of exactly zero on a fund is HSBC saying it has no cost basis (shares transferred in without one).
            basis = None if gain is None or (gain == 0 and value) else value - gain
            if basis is None:
                warnings.append(f'{ticker}: HSBC has no cost basis for these shares, so its gain stays unknown.')
        accounts.setdefault(number, {'account': number, 'name': NAME, 'masked': number[-4:],
                                     'account_type': account_types.get(number) or 'taxable', 'holdings': 0, 'value': Decimal(0)})
        out = {field: '' for field in SCHEMAS['positions']}
        out.update(broker=BROKER, account=number, ticker=ticker, asset_type=asset, description=name,
                   active_ticker='false' if asset in {'cash', 'money_market'} else 'true', as_of=as_of, shares=str(shares),
                   price='' if price is None else str(price), market_value='' if value is None else str(value),
                   cost_basis='' if basis is None else str(basis), security_id=security, cusip=raw.get('cusip', ''),
                   source_format='hsbc', basis_source='hsbc' if basis is not None else '', registration=NAME,
                   reported_gain='' if gain is None or basis is None else str(gain),
                   account_type=accounts[number]['account_type'])
        positions.append(out)
        accounts[number]['holdings'] += 1
        accounts[number]['value'] += value or 0
    if not positions:
        raise ValueError('this HSBC holdings file has no holdings to import')
    return positions, [{**a, 'value': str(a['value'])} for a in accounts.values()], warnings


def preview(text, filename='', asset_types=None):
    positions, accounts, warnings = parse(text, asset_types=asset_types, filename=filename)
    return {'format': 'hsbc', 'broker': BROKER, 'as_of': positions[0]['as_of'], 'accounts': accounts, 'warnings': warnings,
            'positions': [{k: p[k] for k in ('account', 'ticker', 'description', 'shares', 'market_value', 'cost_basis', 'asset_type')} for p in positions]}


def parse_lots(text, filename='', as_of=''):
    """Every dated lot. A holding's total line and lots HSBC holds without a date or basis are left out."""
    from .imports import SCHEMAS
    from .store import digest
    lines, body = _table(text, LOTS)
    as_of = as_of or _title_day(lines, 'the lots date') or _filename_day(filename) or date.today().isoformat()
    lots, skipped, seen, current = [], [], Counter(), None
    for line, raw in body:
        holding = (raw.get('account number', ''), raw.get('security', ''))
        if holding != current:
            # Each holding opens with its total line; with a single lot that line repeats the lot exactly.
            current = holding
            continue
        ticker = ticker_or_blank(raw.get('security'))
        acquired = _day(raw.get('opening trade date'), f'line {line} opening date')
        shares = _number(raw.get('quantity'), f'Line {line} quantity')
        cost = _number(raw.get('total cost'), f'Line {line} total cost')
        if not ticker or not shares:
            continue
        described = raw.get('symbol description', '').upper()
        if ticker in CASH_IDS or ticker.startswith('MMF') or 'MONEY MARKET' in described or 'CURRENCY' in described:
            continue  # Cash and the money market fund have no tax lots.
        if not acquired or (not cost and raw.get('opening transaction') == 'TOA'):
            skipped.append(f'{ticker} {shares}')
            continue
        identity = [raw.get('account number', ''), ticker, acquired, str(shares), str(cost), raw.get('lot #', '')]
        seen[json.dumps(identity)] += 1
        term = raw.get('term', '').lower()
        out = {field: '' for field in SCHEMAS['lots']}
        out.update(broker=BROKER, account=raw.get('account number', ''), ticker=ticker, acquired=acquired, shares=str(shares),
                   cost_basis=str(cost), unit_cost=str(_number(raw.get('unit cost'), 'unit cost') or ''),
                   market_value=str(_number(raw.get('market value'), 'market value') or ''),
                   reported_gain=str(_number(raw.get('unrealized gain/loss ($)'), 'gain') or ''),
                   reported_term=term if term in {'long', 'short'} else '', security_id=ticker, source_format='hsbc-lots',
                   lot_id='hsbc-' + digest(json.dumps([identity, seen[json.dumps(identity)]]))[:24])
        lots.append(out)
    if not lots:
        raise ValueError('this HSBC gain/loss file has no dated tax lots')
    warnings = [f"HSBC has no purchase date or cost for {', '.join(skipped)} shares (transferred in without basis), so those aren't lots."] if skipped else []
    return {'lots': lots, 'as_of': as_of, 'account': lots[0]['account'], 'warnings': warnings}


ACTIONS = [
    ('cash dividend', 'dividend'), ('foreign security dividend', 'dividend'), ('dividend', 'dividend'),
    ('short term capital gain', 'dividend'), ('long term capital gain', 'dividend'), ('reinvest', 'drip'),
    ('buy', 'buy'), ('sell', 'sell'), ('stock split', 'split'), ('fee', 'fee'), ('agent servicing fee', 'fee'),
    ('interest', 'interest'), ('funds received', 'deposit'), ('deposit', 'deposit'), ('wire', 'transfer'),
    ('withdrawal', 'withdrawal'), ('journal', 'journal'), ('cusip change', 'other'),
]


def parse_activity(text, filename=''):
    lines, body = _table(text, HISTORY)
    account = next((m.group(1) for l in lines if (m := re.search(r'Account(?: Number)?\s*:\s*(\S+)', l))), '')
    items = []
    for line, raw in body:
        when = _day(raw.get('date'), f'line {line} date')
        if not when:
            continue
        kind = ' '.join(raw.get('activity description', '').split())
        action = next((a for p, a in ACTIONS if kind.lower().startswith(p)), 'other')
        quantity = _number(raw.get('quantity'), f'Line {line} quantity') or None
        price = _number(raw.get('price'), f'Line {line} price') or None
        items.append({'account': account, 'date': when, 'ticker': ticker_or_blank(raw.get('security id')), 'action': action,
                      'quantity': quantity, 'price': price if action in {'buy', 'sell'} else None,
                      'amount': _number(raw.get('net amount'), f'Line {line} amount'),
                      'settlement_date': _day(raw.get('settlement date'), 'settlement date'),
                      'description': kind, 'description2': ' '.join(raw.get('details', '').split())})
    dates = sorted(i['date'] for i in items)
    return summary(activity_rows(items, BROKER, 'hsbc'), dates[0] if dates else '', dates[-1] if dates else '', '',
                   [account] if account else [])


def parse_realized(text):
    """One total per sale: HSBC's "Multiple" line where a sale spans lots, else the lot's own line."""
    lines, body = _table(text, REALIZED)
    sales, totals = {}, {}
    for line, raw in body:
        ticker = ticker_or_blank(raw.get('security'))
        gain = _number(raw.get('gain / loss'), f'Line {line} gain')
        if not ticker or gain is None:
            continue
        closed = _day(raw.get('closing date'), f'line {line} closing date')
        quantity = _number(raw.get('quantity'), 'quantity')
        proceeds = _number(raw.get('proceeds'), 'proceeds')
        key = (raw.get('account number', ''), ticker)
        if not closed:  # "Multiple": the sale's total across its lots.
            totals[key] = {'gain': gain, 'proceeds': proceeds, 'quantity': quantity, 'term': raw.get('term', '').lower()}
            continue
        sale = sales.setdefault((*key, closed), {'gain': Decimal(0), 'proceeds': Decimal(0), 'quantity': Decimal(0), 'terms': set()})
        sale['gain'] += gain
        sale['proceeds'] += proceeds or 0
        sale['quantity'] += quantity or 0
        sale['terms'].add(raw.get('term', '').lower())
    return {'sales': sales, 'totals': totals}


def apply_realized(store, text):
    """Fill realized_gain on HSBC sales by account, ticker, date and shares."""
    from .imports import SCHEMAS
    realized = parse_realized(text)
    transactions = store.rows('transactions.csv')
    filled, unresolved = [], []
    for (account, ticker, closed), sale in realized['sales'].items():
        matches = [t for t in transactions if t['broker'] == BROKER and t['action'] == 'sell' and t['account'] == account
                   and t['ticker'] == ticker and t['date'] == closed and amount(t['shares'] or '0') == sale['quantity']]
        if len(matches) == 1 and abs(amount(matches[0]['amount']) - sale['proceeds']) <= Decimal('0.05'):
            term = sale['terms'].pop() if len(sale['terms']) == 1 else 'mixed'
            matches[0].update(realized_gain=str(sale['gain']),
                              description2=(matches[0].get('description2', '') + f' · realized {term}-term per HSBC').strip(' ·'))
            filled.append(ticker)
        else:
            unresolved.append(ticker)
    if filled:
        store.put_rows('transactions.csv', transactions, SCHEMAS['transactions'] + ['_id'])
    return {'filled': filled, 'unresolved': unresolved}
