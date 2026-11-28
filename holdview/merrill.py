"""Strict Merrill Download/Export tables. Parsing never calls an agent or the web."""
from collections import Counter, defaultdict
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
import io
import json

from .store import digest

COMMON = ['COB Date', 'Security #', 'Symbol', 'CUSIP #', 'Security Description', 'Account Nickname', 'Account Registration', 'Account #']
HEADERS = {
    'positions': COMMON + ['Quantity', 'Price ($)', 'Value ($)', 'Unrealized Gain/Loss ($)', 'Unrealized Gain/Loss (%)', 'Cumulative Investment Return ($)', 'Cumulative Investment Return (%)', 'Accrued Interest ($)'],
    'lots': COMMON + ['Acquisition Date', 'Quantity', 'Unit Cost ($)', 'Cost Basis ($)', 'Value ($)', 'Unrealized Gain/Loss ($)', 'Unrealized Gain/Loss (%)', 'Short/Long'],
    'transactions': ['Trade Date', 'Settlement Date', 'Pending/Settled', 'Account Nickname', 'Account Registration', 'Account #', 'Type', 'Description 1 ', 'Description 2', 'Symbol/CUSIP #', 'Quantity', 'Price ($)', 'Amount ($)'],
    'realized': ['Security', 'Security Description', 'Account Nickname', 'Account Registration', 'Account #', 'Acquisition Date', 'Liquidation Date', 'Quantity', 'Acquisition Price ($)', 'Acquisition Cost ($)', 'Liquidation Price ($)', 'Liquidation Amount ($)', 'Gain/Loss ($)', 'Short/Long', ''],
}
REGISTRATIONS = {'CMA-Edge': 'taxable', 'IRA-Edge': 'IRA'}
TERMS = {'(Long Term)': 'long', '(Short Term)': 'short', '--': ''}
ACTIONS = {
    ('DividendAndInterest', 'Dividend'): 'dividend',
    ('DividendAndInterest', 'Foreign Dividend'): 'dividend',
    ('DividendAndInterest', 'Bank Interest'): 'interest',
    ('DividendAndInterest', 'Miscellaneous Dividend'): 'dividend',
    ('Other', 'Deposit'): 'deposit', ('Other', 'Withdrawal'): 'withdrawal',
    ('Other', 'Cash In Lieu of Shares'): 'cash_in_lieu',
    ('Other', 'Depository Bank (ADR) Fee'): 'fee',
    ('SecurityTransactions', 'Purchase'): 'buy', ('SecurityTransactions', 'Sale'): 'sell',
    ('SecurityTransactions', 'Dividend'): 'stock_dividend',
    ('SecurityTransactions', 'Exchange'): 'exchange',
    ('SecurityTransactions', 'Stock Dividend Due Bill'): 'due_bill',
}
EXTRA_POSITION_FIELDS = ['security_id', 'cusip', 'description', 'registration', 'market_value', 'reported_gain', 'active_ticker', 'source_format', 'basis_source']
EXTRA_LOT_FIELDS = ['security_id', 'reported_term', 'reported_gain', 'market_value', 'unit_cost', 'source_format']
EXTRA_ACTIVITY_FIELDS = ['settlement_date', 'settled', 'type', 'description', 'description2', 'source_quantity', 'identical_group', 'security_id', 'source_format', 'cash_sweep']
REALIZED_FIELDS = ['broker', 'account', 'account_type', 'security_id', 'ticker', 'description', 'acquired', 'sold', 'shares', 'unit_cost', 'cost_basis', 'price', 'proceeds', 'realized_gain', 'term', 'realized_id', 'source_format', 'source_hash']


def detect(headers):
    return next((kind for kind, expected in HEADERS.items() if headers == expected), None)


def decimal(value, label, optional=False):
    raw = str(value).strip()
    if raw == '--' and optional:
        return ''
    try:
        raw = raw.replace(',', '')
        if raw.startswith('(') and raw.endswith(')'):
            raw = '-' + raw[1:-1]
        result = Decimal(raw)
        if not result.is_finite():
            raise InvalidOperation()
        return str(result)
    except InvalidOperation:
        raise ValueError(f'this needs a numeric {label}; got {value!r}') from None


def day(value, label):
    try:
        return datetime.strptime(value.strip(), '%m/%d/%Y').date().isoformat()
    except ValueError:
        raise ValueError(f'this needs {label} in M/D/YYYY format; got {value!r}') from None


def account(row):
    registration = row['Account Registration'].strip()
    if registration not in REGISTRATIONS:
        raise ValueError(f'this needs a registration mapping for {registration!r}')
    identifier = row['Account #'].strip()
    if not identifier or identifier == '--':
        raise ValueError('this needs Account # as the stable Merrill account ID')
    return {'broker': 'Merrill', 'account': identifier, 'account_type': REGISTRATIONS[registration], 'registration': registration}


def term(row):
    value = row['Short/Long'].strip()
    if value not in TERMS:
        raise ValueError(f'this needs a holding-period mapping for {value!r}')
    return TERMS[value]


def security(row, asset_types):
    symbol, cusip, description = row['Symbol'].strip(), row['CUSIP #'].strip(), row['Security Description'].strip()
    ident = row['Security #'].strip()
    if not ident or ident == '--':
        raise ValueError('this needs Security # for every Merrill holding or lot')
    cash = (symbol == '--' and cusip == '990156937' and description == 'ML DIRECT DEPOSIT PROGRM') or (symbol == 'IIAXX' and description == 'BANK OF AMERICA, NA RASP')
    if symbol == '--' and not cash:
        if not cusip or cusip == '--':
            raise ValueError('this needs a CUSIP for a security with no active ticker')
        symbol, active = cusip, 'false'
    else:
        symbol, active = ('ML-CASH' if symbol == '--' else symbol), ('false' if cash else 'true')
    if any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^' for c in symbol):
        raise ValueError(f'this needs a security-identifier mapping for {symbol!r}')
    asset = 'cash' if cash else 'stock' if cusip == '33813J106' and description == 'FISKER INC' else asset_types.get(symbol, 'unclassified')
    if asset not in {'stock', 'etf', 'fund', 'cash', 'money_market', 'unclassified'}:
        raise ValueError(f'this needs a supported asset classification for {symbol}')
    return {'ticker': symbol, 'security_id': ident, 'cusip': cusip, 'description': description, 'asset_type': asset, 'active_ticker': active}


def parse(text, expected_kind=None, asset_types=None):
    reader = csv.reader(io.StringIO(text.lstrip('\ufeff')))
    headers = next(reader, [])
    kind = detect(headers)
    if kind is None:
        raise ValueError('this needs a supported exact Merrill header row; received ' + repr(headers))
    if expected_kind and kind != expected_kind:
        raise ValueError(f'this needs the Merrill {expected_kind} headers; received {kind}')
    rows, accounts, seen = [], {}, set()
    occurrences = Counter()
    for line, values in enumerate(reader, 2):
        if len(values) != len(headers) or (kind == 'realized' and values[-1].strip()):
            raise ValueError(f'Line {line}: this needs exactly {len(headers)} columns and the documented empty trailing column')
        raw = dict(zip(headers, values))
        try:
            acct = account(raw)
            accounts[acct['account']] = acct
            row = {'broker': 'Merrill', 'account': acct['account'], 'source_format': 'merrill'}
            if kind in {'positions', 'lots'}:
                sec = security(raw, asset_types or {})
                row.update(ticker=sec['ticker'], security_id=sec['security_id'])
                as_of = day(raw['COB Date'], 'COB Date')
                row['shares'] = decimal(raw['Quantity'], 'Quantity')
                if Decimal(row['shares']) < 0 or (kind == 'lots' and Decimal(row['shares']) == 0):
                    raise ValueError('this needs non-negative holdings and positive lot quantities')
                row['market_value'] = decimal(raw['Value ($)'], 'Value', optional=True)
                row['reported_gain'] = decimal(raw['Unrealized Gain/Loss ($)'], 'Unrealized Gain/Loss', optional=True)
                row['as_of'] = as_of
                if kind == 'positions':
                    row.update(**sec, account_type=acct['account_type'], registration=acct['registration'], price=decimal(raw['Price ($)'], 'Price', optional=True), cost_basis='', basis_source='')
                    key = (row['account'], row['security_id'])
                    if key in seen:
                        raise ValueError('this needs one holding per account and security')
                    seen.add(key)
                    if row['price'] and Decimal(row['price']) < 0:
                        raise ValueError('this needs a non-negative price')
                    if row['price'] and row['market_value'] and abs(Decimal(row['shares'])*Decimal(row['price'])-Decimal(row['market_value'])) > Decimal('.01'):
                        raise ValueError('this needs Quantity × Price to reconcile with Value within one cent')
                else:
                    row.update(acquired=day(raw['Acquisition Date'], 'Acquisition Date'), cost_basis=decimal(raw['Cost Basis ($)'], 'Cost Basis', optional=True), unit_cost=decimal(raw['Unit Cost ($)'], 'Unit Cost', optional=True), reported_term=term(raw))
                    identity = [row[k] for k in ('account', 'security_id', 'acquired', 'unit_cost', 'shares', 'cost_basis')]
                    key = json.dumps(identity)
                    occurrences[key] += 1
                    row['lot_id'] = 'merrill-' + digest(json.dumps([identity, occurrences[key]]))[:24]
            elif kind == 'transactions':
                pair = (raw['Type'].strip(), raw['Description 1 '].strip())
                if pair not in ACTIONS:
                    raise ValueError(f'this needs an activity mapping for Type/Description 1 {pair!r}')
                status = raw['Pending/Settled'].strip()
                if status not in {'Pending', 'Settled'}:
                    raise ValueError(f'this needs a Pending/Settled mapping for {status!r}')
                quantity = decimal(raw['Quantity'], 'Quantity', optional=True)
                row.update(date=day(raw['Trade Date'], 'Trade Date'), settlement_date=day(raw['Settlement Date'], 'Settlement Date'),
                           ticker=raw['Symbol/CUSIP #'].strip(), action=ACTIONS[pair], source_quantity=quantity,
                           shares=str(abs(Decimal(quantity))) if quantity else '', price=decimal(raw['Price ($)'], 'Price', optional=True),
                           amount=decimal(raw['Amount ($)'], 'Amount', optional=True), realized_gain='', settled=status,
                           type=pair[0], description=pair[1], description2=raw['Description 2'].strip(), security_id='',
                           cash_sweep='true' if pair == ('Other', 'Deposit') and raw['Symbol/CUSIP #'].strip() == '990156937' else 'false')
                if not row['ticker'] or row['ticker'] == '--':
                    raise ValueError('this needs Symbol/CUSIP # for this activity')
                if row['action'] == 'buy' and (not quantity or Decimal(quantity) <= 0):
                    raise ValueError('this needs a positive purchase quantity')
                if row['action'] == 'sell' and (not quantity or Decimal(quantity) >= 0):
                    raise ValueError('this needs a negative Merrill sale quantity')
                identity = [row['account'], row['date'], row['settlement_date'], *pair, raw['Symbol/CUSIP #'].strip(), quantity, row['price'], row['amount']]
                key = digest(json.dumps(identity))
                occurrences[key] += 1
                row.update(transaction_id='merrill-' + digest(json.dumps([identity, occurrences[key]])), identical_group='', _duplicate_key=key)
            else:
                ident = raw['Security'].strip()
                if not ident or ident == '--':
                    raise ValueError('this needs the Merrill internal Security identifier')
                row.update(account_type=acct['account_type'], security_id=ident, ticker='', description=raw['Security Description'].strip(),
                           acquired=day(raw['Acquisition Date'], 'Acquisition Date'), sold=day(raw['Liquidation Date'], 'Liquidation Date'),
                           shares=decimal(raw['Quantity'], 'Quantity'), unit_cost=decimal(raw['Acquisition Price ($)'], 'Acquisition Price', optional=True),
                           cost_basis=decimal(raw['Acquisition Cost ($)'], 'Acquisition Cost', optional=True), price=decimal(raw['Liquidation Price ($)'], 'Liquidation Price', optional=True),
                           proceeds=decimal(raw['Liquidation Amount ($)'], 'Liquidation Amount', optional=True), realized_gain=decimal(raw['Gain/Loss ($)'], 'Gain/Loss', optional=True), term=term(raw))
                # Historical realized exports also contain signed dispositions.
                # Preserve their source quantity; never rebuild current shares.
                if row['acquired'] > row['sold']:
                    raise ValueError('this needs Acquisition Date no later than Liquidation Date')
                identity = [row[k] for k in REALIZED_FIELDS if k not in {'realized_id', 'ticker', 'description', 'source_format', 'source_hash'}]
                key = json.dumps(identity)
                occurrences[key] += 1
                row['realized_id'] = digest(json.dumps([identity, occurrences[key]]))
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
        rows.append(row)
    if not rows:
        raise ValueError('this needs at least one Merrill data row')
    if kind == 'transactions':
        for row in rows:
            key = row.pop('_duplicate_key')
            if occurrences[key] > 1:
                row['identical_group'] = key
    dates = {r['as_of'] for r in rows if 'as_of' in r}
    if dates and len(dates) != 1:
        raise ValueError('this needs one COB Date per Merrill file')
    return {'kind': kind, 'rows': rows, 'accounts': list(accounts.values()), 'as_of': next(iter(dates), '')}


def parse_holdings(text, asset_types=None):
    return parse(text, 'positions', asset_types)


def parse_tax_lots(text, asset_types=None):
    return parse(text, 'lots', asset_types)


def parse_activity(text):
    return parse(text, 'transactions')


def parse_realized_lots(text):
    return parse(text, 'realized')


def reconcile(positions, lots, *, require_all=True):
    grouped = defaultdict(list)
    for lot in lots:
        grouped[(lot['broker'], lot['account'], lot['ticker'])].append(lot)
    position_keys = {(r['broker'], r['account'], r['ticker']) for r in positions}
    if set(grouped) - position_keys:
        raise ValueError('this needs a holding for every imported tax-lot security')
    enriched = []
    for position in positions:
        row = dict(position)
        key = row['broker'], row['account'], row['ticker']
        entries = grouped.get(key, [])
        exempt = row.get('cusip') == '990156937' and row.get('asset_type') == 'cash'
        if entries and sum((Decimal(l['shares']) for l in entries), Decimal(0)) != Decimal(row['shares']):
            raise ValueError(f"this needs matching tax-lot and holding quantities for {row['ticker']} ({row.get('registration', 'Merrill')}); no data was imported")
        if require_all and not entries and not exempt:
            raise ValueError(f"this needs tax lots for {row['ticker']}; only the documented cash sweep may have no lots")
        if row.get('source_format') == 'merrill':
            row['cost_basis'] = str(sum((Decimal(l['cost_basis']) for l in entries), Decimal(0))) if entries and all(l['cost_basis'] != '' for l in entries) else ''
            row['basis_source'] = 'tax_lots' if row['cost_basis'] != '' else ''
        enriched.append(row)
    return enriched
