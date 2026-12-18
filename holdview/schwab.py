"""Charles Schwab downloads.

Positions (Accounts → Positions → Export): a title line "Positions for All-Accounts as of 10:16 AM ET,
12/18/2026", then for each account a line naming it ("Individual ...123"), its table and an "Account Total"
row. A single-account export names the account in the title instead.

History (Accounts → History → Export): one account per file, a Date/Action/Symbol/Description/Quantity/
Price/Fees & Comm/Amount table. Older exports name the account in a title line; newer ones only in the
file name (Individual_XXX123_Transactions_20261218-101623.csv), so the dialog asks when neither does.
"""
from __future__ import annotations

import csv
import io
import re
from decimal import Decimal

from .broker_common import activity_rows, amount, day, filename_day, is_day, summary, ticker_or_blank
from .fidelity import account_type as guess_type

BROKER = 'Schwab'
CASH_LINES = {'cash & cash investments', 'cash & money market', 'cash and money market', 'cash'}


def _rows(text):
    return list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))


def _column(header):
    """Schwab writes headers like "Qty (Quantity)" and "Mkt Val (Market Value)"; map them to one name."""
    h = header.strip().lower()
    if h == 'symbol':
        return 'symbol'
    if h.startswith('description') or h == 'name':
        return 'description'
    if h.startswith('qty') or h.startswith('quantity'):
        return 'quantity'
    if h.startswith('mkt val') or h.startswith('market value'):
        return 'value'
    if h == 'price' or h.startswith('price (') or h == 'last price':
        return 'price'
    if h.startswith('cost basis'):
        return 'basis'
    if h.startswith('security type') or h.startswith('asset type'):
        return 'type'
    return h


def _is_positions_header(row):
    names = {_column(c) for c in row}
    return {'symbol', 'quantity', 'value'} <= names


def detect_text(text):
    rows = _rows(text)
    return bool(rows) and any(_is_positions_header(r) for r in rows[:12]) and \
        any('positions for' in ' '.join(r).lower() for r in rows[:2] if r)


def _account_parts(label):
    """'Roth Contributory IRA ...456' → ('Roth Contributory IRA', '456')."""
    match = re.match(r'(.*?)\s*(?:\.\.\.|…|XXXX-?|\*{2,})(\w+)\s*$', label.strip())
    return (match.group(1).strip() or label.strip(), match.group(2)) if match else (label.strip(), '')


def _as_of(rows, filename):
    title = ' '.join(rows[0]) if rows else ''
    match = re.search(r'(\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4})', title)
    return day(match.group(1).replace('/', '-') if match.group(1)[:4].isdigit() and match.group(1)[4] == '/' else match.group(1), 'the as-of date') if match else filename_day(filename)


ASSET = [('equity', 'stock'), ('etf', 'etf'), ('closed end', 'etf'), ('mutual fund', 'fund'), ('money market', 'money_market'),
         ('fixed income', 'bond'), ('bond', 'bond'), ('option', 'option')]


def parse(text, as_of='', account_types=None, asset_types=None, filename=''):
    from .imports import SCHEMAS
    rows = _rows(text)
    as_of = as_of or _as_of(rows, filename)
    if not as_of:
        raise ValueError('this needs the date these holdings were downloaded')
    account_types, asset_types = dict(account_types or {}), dict(asset_types or {})
    title = ' '.join(rows[0]).strip() if rows else ''
    single = re.search(r'positions for account (.+?) as of', title, re.I)
    current = single.group(1).strip() if single else ''
    headers, accounts, positions, warnings = None, {}, [], []
    for line, values in enumerate(rows[1:], 2):
        cells = [v.strip() for v in values]
        filled = [c for c in cells if c]
        if not filled:
            headers = None
            continue
        if _is_positions_header(cells):
            headers = [_column(c) for c in cells]
            continue
        if headers is None:
            if len(filled) == 1:
                current = filled[0]  # The line naming the next account.
            continue
        raw = dict(zip(headers, cells))
        symbol = raw.get('symbol', '')
        if symbol.lower().startswith(('account total', 'positions total')) or not symbol:
            continue
        if not current:
            raise ValueError(f'Line {line}: this needs the account name line above the table')
        name, digits = _account_parts(current)
        try:
            value, quantity, price, basis = (amount(raw.get(k)) for k in ('value', 'quantity', 'price', 'basis'))
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
        kind = raw.get('type', '').lower()
        asset = next((a for k, a in ASSET if k in kind), '')
        if symbol.lower() in CASH_LINES:
            if value is None:
                continue
            ticker, quantity, price, basis, asset, active = 'CASH', value, Decimal(1), None, 'cash', 'false'
        else:
            ticker = ticker_or_blank(symbol)
            if asset == 'option' or not ticker or quantity is None:
                warnings.append(f'Skipped {symbol} in {name}: options and rows without a share count are not imported.')
                continue
            if quantity < 0:
                warnings.append(f'Skipped {symbol} in {name}: short positions are not supported.')
                continue
            active = 'true'
            if asset == 'money_market':
                price, basis, active = Decimal(1), None, 'false'
            elif asset == 'bond' or (len(ticker) == 9 and ticker[0].isdigit()):
                asset, active = 'unclassified', 'false'  # Bonds and CDs have no market quote: keep Schwab's value.
                if value is not None and quantity:
                    price = value / quantity
            asset = asset if asset in {'stock', 'etf', 'fund', 'money_market', 'cash'} else asset_types.get(ticker, 'unclassified')
        account = current
        accounts.setdefault(account, {'account': account, 'name': name, 'masked': digits,
                                      'account_type': account_types.get(account) or guess_type(name),
                                      'holdings': 0, 'value': Decimal(0)})
        out = {field: '' for field in SCHEMAS['positions']}
        description = raw.get('description', '')
        out.update(broker=BROKER, account=account, ticker=ticker, asset_type=asset, description='' if description == '--' else description,
                   registration=name, active_ticker=active, as_of=as_of, shares=str(quantity),
                   price='' if price is None else str(price), cost_basis='' if basis is None else str(basis),
                   market_value='' if value is None else str(value), security_id=ticker, source_format='schwab',
                   basis_source='schwab' if basis is not None else '')
        positions.append(out)
        accounts[account]['holdings'] += 1
        accounts[account]['value'] += value or 0
    if not positions:
        raise ValueError('this Schwab file has no holdings to import')
    for p in positions:
        p['account_type'] = accounts[p['account']]['account_type']
    return positions, [{**a, 'value': str(a['value'])} for a in accounts.values()], warnings


def preview(text, filename='', asset_types=None):
    from datetime import date
    as_of = _as_of(_rows(text), filename)
    positions, accounts, warnings = parse(text, as_of or date.today().isoformat(), asset_types=asset_types, filename=filename)
    return {'format': 'schwab', 'broker': BROKER, 'as_of': as_of, 'accounts': accounts, 'warnings': warnings,
            'positions': [{k: p[k] for k in ('account', 'ticker', 'description', 'shares', 'market_value', 'cost_basis', 'asset_type')} for p in positions]}


# History
HISTORY = {'date', 'action', 'symbol', 'description', 'quantity', 'price', 'amount'}
ACTIONS = [
    ('reinvest shares', 'drip'), ('reinvest dividend', 'dividend'), ('buy to', 'other'), ('sell to', 'other'),
    ('buy', 'buy'), ('sell', 'sell'), ('stock plan activity', 'buy'),
    ('qualified dividend', 'dividend'), ('non-qualified div', 'dividend'), ('cash dividend', 'dividend'),
    ('special dividend', 'dividend'), ('pr yr', 'dividend'), ('long term cap gain', 'dividend'), ('short term cap gain', 'dividend'),
    ('cash in lieu', 'cash_in_lieu'), ('bank interest', 'interest'), ('credit interest', 'interest'), ('bond interest', 'interest'),
    ('margin interest', 'fee'), ('adr mgmt fee', 'fee'), ('service fee', 'fee'), ('foreign tax', 'fee'), ('nra tax', 'fee'),
    ('cash/stock merger', 'merger'), ('cash merger', 'merger'), ('final cash liquid', 'merger'), ('misc cash entry', 'cash'),
    ('stock split', 'split'), ('reverse split', 'split'), ('journal', 'journal'), ('security transfer', 'transfer'),
    ('internal transfer', 'transfer'), ('moneylink', 'cash'), ('wire', 'cash'), ('funds', 'cash'), ('ach', 'cash'),
]


def _history_header(rows):
    for index, row in enumerate(rows[:6]):
        if HISTORY <= {c.strip().lower() for c in row}:
            return index
    return None


def detect_activity(text):
    return _history_header(_rows(text)) is not None


def account_from(text, filename):
    """The account an export belongs to, from the old title line or the file name; '' when neither says."""
    rows = _rows(text)
    title = ' '.join(rows[0]) if rows else ''
    match = re.search(r'transactions\s+for\s+account\s+(.+?)\s+as of', title, re.I)
    if match:
        return match.group(1).strip()
    match = re.match(r'(.+?)_XXX(\w+?)_Transactions', filename or '')
    return f"{match.group(1).replace('_', ' ')} ...{match.group(2)}" if match else ''


def parse_activity(text, filename='', account=''):
    rows = _rows(text)
    index = _history_header(rows)
    if index is None:
        raise ValueError('this needs a Schwab history export (Accounts → History → Export)')
    account = account or account_from(text, filename)
    headers = [h.strip().lower() for h in rows[index]]
    items = []
    for line, values in enumerate(rows[index + 1:], index + 2):
        raw = dict(zip(headers, (v.strip() for v in values)))
        if not is_day(raw.get('date', '')):
            continue  # "Transactions Total" and blank lines.
        try:
            text_action = raw.get('action', '')
            action = next((a for p, a in ACTIONS if text_action.lower().startswith(p)), 'other')
            value = amount(raw.get('amount'))
            if action == 'cash':
                action = 'deposit' if (value or 0) > 0 else 'withdrawal'
            fees = amount(raw.get('fees & comm'))
            items.append({'account': account, 'date': day(raw['date'], 'the date'), 'ticker': ticker_or_blank(raw.get('symbol')),
                          'action': action, 'quantity': amount(raw.get('quantity')), 'price': amount(raw.get('price')), 'amount': value,
                          'description': text_action, 'description2': raw.get('description', '') + (f' · fees {fees}' if fees else '')})
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    dates = sorted(i['date'] for i in items)
    end = max(filename_day(filename) or (dates[-1] if dates else ''), dates[-1] if dates else '')
    return summary(activity_rows(items, BROKER, 'schwab'), dates[0] if dates else '', end, filename_day(filename),
                   [account] if account else [])


# Lot details: Positions → a holding's Cost Basis → Lot Details → Export, one holding per file.
LOT_TITLE = re.compile(r'^\s*(\S+)\s+Lot Details for\s+(.*?)\s+as of\s+(.+)$', re.I)
LOT_HEADER = {'open date', 'quantity', 'cost basis'}


def _lot_header(rows):
    return next((i for i, r in enumerate(rows[:6]) if LOT_HEADER <= {c.strip().lower() for c in r}), None)


def detect_lots(text):
    rows = _rows(text)
    return bool(rows) and bool(rows[0]) and bool(LOT_TITLE.match(rows[0][0])) and _lot_header(rows) is not None


def parse_lots(text, accounts=()):
    """{'ticker', 'account', 'as_of', 'lots'}: the title names the holding and the account by its last digits.

    ``accounts`` are Holdview's Schwab account ids; the file's "...241" picks the one ending that way."""
    import json
    from .imports import SCHEMAS
    from .store import digest
    rows = _rows(text)
    title = LOT_TITLE.match(rows[0][0]) if rows and rows[0] else None
    index = _lot_header(rows)
    if not title or index is None:
        raise ValueError("this needs a Schwab Lot Details export (Positions → the holding's cost basis → Export)")
    ticker = ticker_or_blank(title.group(1))
    if not ticker:
        raise ValueError(f'this needs a ticker in the Lot Details title; got {title.group(1)!r}')
    label = title.group(2).strip()
    name, digits = _account_parts(label)
    matches = [a for a in accounts if a == label or (digits and _account_parts(a)[1] == digits)]
    if len(matches) != 1:
        raise ValueError(f'Import the Schwab positions for account {label} first' if not matches else f'{label} matches more than one Schwab account')
    stamp = re.search(r'(\d{1,2}/\d{1,2}/\d{4})', title.group(3))
    as_of = day(stamp.group(1), 'the as-of date') if stamp else ''
    if not as_of:
        raise ValueError('this needs the date in the Lot Details title')
    headers = [h.strip().lower() for h in rows[index]]
    lots, seen = [], {}
    for line, values in enumerate(rows[index + 1:], index + 2):
        raw = dict(zip(headers, (v.strip() for v in values)))
        opened = raw.get('open date', '')
        if not opened or opened.lower() == 'total':
            continue
        try:
            acquired = day(opened, 'the open date')
            shares, basis = amount(raw.get('quantity')), amount(raw.get('cost basis'))
            if shares is None or shares <= 0 or basis is None:
                raise ValueError('this needs a positive quantity and a cost basis for every lot')
            unit, value, gain = (amount(raw.get(k)) for k in ('cost/share', 'market value', 'gain/loss ($)'))
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
        term = {'long term': 'long', 'short term': 'short'}.get(raw.get('holding period', '').lower(), '')
        identity = json.dumps([matches[0], ticker, acquired, str(shares), str(basis)])
        seen[identity] = seen.get(identity, 0) + 1
        out = {field: '' for field in SCHEMAS['lots']}
        out.update(broker=BROKER, account=matches[0], ticker=ticker, acquired=acquired, shares=str(shares), cost_basis=str(basis),
                   lot_id='schwab-' + digest(json.dumps([identity, seen[identity]]))[:24], security_id=ticker,
                   reported_term=term, source_format='schwab-lots',
                   unit_cost='' if unit is None else str(unit), market_value='' if value is None else str(value),
                   reported_gain='' if gain is None else str(gain))
        lots.append(out)
    if not lots:
        raise ValueError(f'this Lot Details file for {ticker} has no lots')
    return {'ticker': ticker, 'account': matches[0], 'account_name': _account_parts(matches[0])[0], 'as_of': as_of, 'lots': lots}
