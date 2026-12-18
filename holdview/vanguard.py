"""Vanguard's Download center file (OfxDownload.csv, "Spreadsheet-compatible CSV").

One file holds two tables for every account you picked: holdings (Account Number, Investment Name,
Symbol, Shares, Share Price, Total Value), then after blank lines the transactions for the date range
you chose. It names accounts only by number and has no cost basis or download date, so the dialog
asks for the tax treatment, the holdings date and the history range.
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal

from .broker_common import activity_rows, amount, day, is_day, summary, ticker_or_blank

BROKER = 'Vanguard'
HOLDINGS = {'account number', 'investment name', 'symbol', 'shares', 'share price', 'total value'}
TRADES = {'account number', 'trade date', 'transaction type', 'symbol', 'shares', 'net amount'}
# Workplace plans (a 401(k) Vanguard runs for an employer) download in their own layout: the plan's number and name,
# and funds named without a ticker, such as a collective trust.
PLAN_HOLDINGS = {'plan number', 'plan name', 'fund name', 'shares', 'price', 'total value'}
PLAN_TRADES = {'account number', 'trade date', 'transaction activity', 'transaction description', 'investment name',
               'share price', 'transaction shares', 'dollar amount'}
PLAN_ACTIONS = [('purchase', 'deposit'), ('investment expense', 'fee'), ('transfer in', 'transfer'), ('transfer out', 'transfer'),
                ('dividend', 'dividend'), ('withdrawal', 'withdrawal'), ('distribution', 'withdrawal'), ('fee', 'fee')]
SETTLEMENT_FUNDS = {'VMFXX', 'VMRXX', 'VUSXX', 'VMSXX', 'VYFXX', 'VCTXX', 'VMMXX'}


def _rows(text):
    return list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))


def _tables(text):
    """{'holdings': [(line, dict)], 'trades': [(line, dict)]}."""
    out, headers, which = {'holdings': [], 'trades': []}, None, None
    for line, values in enumerate(_rows(text), 1):
        cells = [v.strip() for v in values]
        names = {c.lower() for c in cells if c}
        if HOLDINGS <= names or PLAN_HOLDINGS <= names:
            headers, which = [c.lower() for c in cells], 'holdings'
            continue
        if TRADES <= names or PLAN_TRADES <= names:
            headers, which = [c.lower() for c in cells], 'trades'
            continue
        if not any(cells):
            continue
        if headers:
            raw = dict(zip(headers, cells))
            if 'plan number' in raw:  # A plan's holdings row, in the brokerage names.
                raw = {**raw, 'account number': raw['plan number'], 'investment name': raw.get('fund name', ''),
                       'share price': raw.get('price', ''), 'symbol': raw.get('symbol', '')}
            out[which].append((line, raw))
    return out


def detect_text(text):
    head = _rows(text)[:3]
    return any((HOLDINGS <= names or PLAN_HOLDINGS <= names) for names in ({c.strip().lower() for c in r} for r in head))


def detect_activity(text):
    return any((TRADES <= names or PLAN_TRADES <= names) for names in ({c.strip().lower() for c in r} for r in _rows(text)))


def fund_id(name):
    """A stable id for a plan fund with no ticker: "Target Retire 2045 Tr" → TAR-RET-2045-TR. Never a live quote."""
    words = [w for w in ''.join(c if c.isalnum() else ' ' for c in name.upper()).split() if w]
    return '-'.join(w if w.isdigit() else w[:3] for w in words)[:20] or 'PLAN-FUND'


def _asset(ticker, name, asset_types):
    upper = name.upper()
    if ticker in SETTLEMENT_FUNDS or 'MONEY MARKET' in upper or 'SETTLEMENT FUND' in upper:
        return 'money_market'
    if ticker in asset_types:
        return asset_types[ticker]
    if ' ETF' in f' {upper}':
        return 'etf'
    if len(ticker) == 5 and ticker.endswith('X'):
        return 'fund'  # Mutual fund tickers are five letters ending in X.
    return 'unclassified'


def parse(text, as_of='', account_types=None, asset_types=None, filename=''):
    from datetime import date
    from .imports import SCHEMAS
    as_of = as_of or date.today().isoformat()
    account_types, asset_types = dict(account_types or {}), dict(asset_types or {})
    accounts, positions, warnings = {}, [], []
    for line, raw in _tables(text)['holdings']:
        number = raw.get('account number', '')
        name = raw.get('investment name', '')
        try:
            shares, price, value = amount(raw.get('shares')), amount(raw.get('share price')), amount(raw.get('total value'))
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
        plan = 'plan number' in raw
        ticker = ticker_or_blank(raw.get('symbol')) or (fund_id(name) if plan and name else '')
        if not number:
            continue
        if not ticker or shares is None:
            warnings.append(f'Skipped {name or raw.get("symbol")} in {number}: no ticker or share count (bonds and CDs bought by CUSIP aren\'t in this file\'s symbols).')
            continue
        if shares <= 0:
            continue
        asset = asset_types.get(ticker) or 'fund' if plan else _asset(ticker, name, asset_types)
        # A plan fund (often a collective trust) has no public quote: Holdview keeps the plan's own price.
        active = 'false' if asset == 'money_market' or plan else 'true'
        if asset == 'money_market':
            price = Decimal(1)
        accounts.setdefault(number, {'account': number, 'name': raw.get('plan name') or number, 'masked': number[-4:],
                                     'account_type': account_types.get(number) or ('IRA' if plan else 'taxable'),
                                     'holdings': 0, 'value': Decimal(0)})
        out = {field: '' for field in SCHEMAS['positions']}
        out.update(broker=BROKER, account=number, ticker=ticker, asset_type=asset, description=name, active_ticker=active,
                   as_of=as_of, shares=str(shares), price='' if price is None else str(price),
                   market_value='' if value is None else str(value), security_id=ticker, source_format='vanguard',
                   account_type=accounts[number]['account_type'], registration=raw.get('plan name', ''))
        positions.append(out)
        accounts[number]['holdings'] += 1
        accounts[number]['value'] += value or 0
    if not positions:
        raise ValueError('this Vanguard file has no holdings to import')
    warnings.append("Vanguard's download has no cost basis, so gains and the tax estimate stay unavailable for these holdings.")
    return positions, [{**a, 'value': str(a['value'])} for a in accounts.values()], warnings


def preview(text, filename='', asset_types=None):
    positions, accounts, warnings = parse(text, asset_types=asset_types, filename=filename)
    result = {'format': 'vanguard', 'broker': BROKER, 'as_of': '', 'accounts': accounts, 'warnings': warnings,
              'positions': [{k: p[k] for k in ('account', 'ticker', 'description', 'shares', 'market_value', 'cost_basis', 'asset_type')} for p in positions]}
    if detect_activity(text):
        act = parse_activity(text, filename)
        result['activity'] = {'rows': len(act['rows']), 'start': act['start'], 'end': act['end'],
                              'sales': sum(r['action'] == 'sell' for r in act['rows']),
                              'identical': sum(bool(r['identical_group']) for r in act['rows'])}
        if act.get('note'):
            result['warnings'].append(act['note'])
    return result


ACTIONS = [
    ('buy', 'buy'), ('sell', 'sell'), ('reinvestment', 'drip'), ('dividend', 'dividend'), ('capital gain', 'dividend'),
    ('distribution', 'dividend'), ('interest', 'interest'), ('sweep', 'transfer'), ('funds received', 'deposit'),
    ('contribution', 'deposit'), ('withdrawal', 'withdrawal'), ('transfer', 'transfer'), ('conversion', 'transfer'),
    ('fee', 'fee'), ('stock split', 'split'), ('corp action', 'other'),
]


def _plan_trade(raw):
    """A workplace plan's history line: contributions buy shares, fees sell a sliver of them."""
    kind = raw.get('transaction description', '')
    action = next((a for p, a in PLAN_ACTIONS if kind.lower().startswith(p)), 'other')
    quantity, value = amount(raw.get('transaction shares')), amount(raw.get('dollar amount'))
    if action == 'fee' and value:
        value, quantity = -abs(value), -abs(quantity or 0) or None
    name = raw.get('investment name', '')
    return {'account': raw.get('account number', ''), 'date': day(raw['trade date'], 'the trade date'),
            'ticker': fund_id(name) if name else '', 'action': action, 'quantity': quantity or None,
            'price': amount(raw.get('share price')) or None, 'amount': value,
            'description': kind or f"Plan activity {raw.get('transaction activity', '')}".strip(), 'description2': name}


def parse_activity(text, filename=''):
    from datetime import date
    from collections import Counter
    items = []
    tables = _tables(text)
    trades = tables['trades']
    # Vanguard's plan download can repeat its whole history: every line the same number of times (once per plan
    # listed on the page). A real repeat (two identical contributions) wouldn't hit every line alike, so only that
    # uniform repeat is folded back to one copy.
    copies = Counter(tuple(sorted(raw.items())) for _, raw in trades if 'transaction activity' in raw)
    repeat = min(copies.values()) if copies and len(set(copies.values())) == 1 and min(copies.values()) > 1 else 1
    if repeat > 1:
        kept, trades = Counter(), [(line, raw) for line, raw in trades]
        trades = [(line, raw) for line, raw in trades
                  if (key := tuple(sorted(raw.items()))) not in copies or kept.update([key]) or kept[key] <= copies[key] // repeat]
    for line, raw in trades:
        if not is_day(raw.get('trade date', '')):
            continue
        if 'transaction activity' in raw:
            try:
                items.append(_plan_trade(raw))
            except ValueError as exc:
                raise ValueError(f'Line {line}: {exc}') from None
            continue
        try:
            kind = raw.get('transaction type', '')
            settle = raw.get('settlement date', '')
            fees = amount(raw.get('commissions and fees'))
            items.append({'account': raw.get('account number', ''), 'date': day(raw['trade date'], 'the trade date'),
                          'settlement_date': day(settle, 'the settlement date') if is_day(settle) else '',
                          'ticker': ticker_or_blank(raw.get('symbol')),
                          'action': next((a for p, a in ACTIONS if kind.lower().startswith(p)), 'other'),
                          'quantity': amount(raw.get('shares')) or None, 'price': amount(raw.get('share price')) or None,
                          'amount': amount(raw.get('net amount')), 'type': raw.get('account type', ''),
                          'description': kind, 'cash_sweep': kind.lower().startswith('sweep'),
                          'description2': ' · '.join(x for x in [raw.get('transaction description', ''), raw.get('investment name', ''),
                                                                 f'fees {fees}' if fees else ''] if x)})
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    dates = sorted(i['date'] for i in items)
    # The file covers every account in its holdings table, even ones with no activity in the range.
    covers = sorted({raw.get('account number', '') for _, raw in tables['holdings'] if raw.get('account number')})
    if repeat > 1:
        covers_note = f'Every history line appeared {repeat} times; Holdview kept one of each.'
        result = summary(activity_rows(items, BROKER, 'vanguard'), dates[0] if dates else '', date.today().isoformat() if dates else '', '', covers)
        return {**result, 'note': covers_note}
    return summary(activity_rows(items, BROKER, 'vanguard'), dates[0] if dates else '', date.today().isoformat() if dates else '', '', covers)
