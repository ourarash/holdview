"""Fidelity "Portfolio Positions" CSV (Positions page → Download).

The export is one table followed by free-text disclaimer lines, one of which says when it was
downloaded. Each account appears under its number with a plain name such as "Individual" or
"ROTH IRA". Holdview keeps the account number as the stable ID and the name as the label.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

BROKER = 'Fidelity'
# Columns every Fidelity positions export has, whichever layout version it is.
CORE = {'symbol', 'description', 'quantity', 'last price', 'current value'}
ACCOUNT_COLUMNS = ({'account number', 'account name'}, {'account name/number'})
# Tax-advantaged registrations Holdview treats as IRA: gains are not taxed when sold.
SHELTERED = re.compile(r'\b(IRA|ROTH|ROLLOVER|SEP|SIMPLE|401\s*\(?[KA]\)?|403\s*\(?B\)?|457|HSA|KEOGH|BROKERAGELINK)\b', re.I)
TICKER_CHARS = set('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^')
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


def _header_index(rows):
    for index, row in enumerate(rows[:5]):
        if any(cell.strip() for cell in row):
            return index
    return None


def detect(headers):
    # Fidelity has used both "Last Price" and "Last price" style headers, so compare them in lower case.
    names = {h.strip().lower() for h in headers}
    return CORE <= names and any(cols <= names for cols in ACCOUNT_COLUMNS)


def detect_text(text):
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _header_index(rows)
    return index is not None and detect(rows[index])


def amount(value):
    """'$1,234.56', '+$1.20', '-$3.00', '(4.00)' → Decimal; '--', '' and 'n/a' → None."""
    raw = str(value or '').strip().replace(',', '').replace('$', '').replace('%', '')
    if raw in {'', '--', 'n/a', 'N/A'}:
        return None
    if raw.startswith('(') and raw.endswith(')'):
        raw = '-' + raw[1:-1]
    raw = raw.removeprefix('+')
    try:
        result = Decimal(raw)
    except InvalidOperation:
        raise ValueError(f'this needs a number; got {value!r}') from None
    if not result.is_finite():
        raise ValueError(f'this needs a number; got {value!r}')
    return result


def downloaded_on(text, filename=''):
    """The date in the 'Date downloaded …' footer line, else in a Portfolio_Positions_Dec-18-2026 filename."""
    for source in (text, filename):
        match = re.search(r'([A-Za-z]{3})-(\d{1,2})-(\d{4})', source if source is filename else
                          ' '.join(re.findall(r'Date downloaded[^\n"]*', source, re.I)))
        if match and match.group(1).lower() in MONTHS:
            return date(int(match.group(3)), MONTHS[match.group(1).lower()], int(match.group(2))).isoformat()
        match = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', source if source is filename else
                          ' '.join(re.findall(r'Date downloaded[^\n"]*', source, re.I)))
        if match:
            return date(int(match.group(3)), int(match.group(1)), int(match.group(2))).isoformat()
    return ''


def account_type(name, number=''):
    # Workplace plans (401(k), 403(b)) carry short all-digit plan numbers and are often named after the employer.
    workplace = number.isdigit() and len(number) <= 6
    return 'IRA' if workplace or SHELTERED.search(name or '') or 'health savings' in (name or '').lower() else 'taxable'


def _records(text):
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _header_index(rows)
    if index is None or not detect(rows[index]):
        raise ValueError('this needs the Fidelity positions header row (Positions → Download)')
    headers = [h.strip().lower() for h in rows[index]]
    for line, values in enumerate(rows[index + 1:], index + 2):
        if not any(v.strip() for v in values):
            break  # A blank line ends the table; the disclaimer text follows it.
        if len(values) < len(CORE) or len(values) > len(headers) + 1:
            break
        yield line, dict(zip(headers, (v.strip() for v in values)))


def _account(raw):
    if 'account number' in raw:
        number, name = raw.get('account number', ''), raw.get('account name', '')
    else:
        combined = raw.get('account name/number', '')
        match = re.match(r'(.*?)\s*([A-Z]?\d{3,}[A-Z0-9]*)\s*$', combined)
        name, number = (match.group(1).strip(' -'), match.group(2)) if match else (combined, combined)
    number = number.strip()
    if not number:
        raise ValueError('this needs the Fidelity account number')
    return number, (name.strip() or number)


def parse(text, as_of='', account_types=None, asset_types=None, filename=''):
    """Return (positions, accounts, warnings). Positions use Holdview's positions schema."""
    from .imports import SCHEMAS
    as_of = as_of or downloaded_on(text, filename)
    if not as_of:
        raise ValueError('this needs the date these holdings were downloaded')
    as_of = date.fromisoformat(as_of).isoformat()
    account_types, asset_types = dict(account_types or {}), dict(asset_types or {})
    merged, accounts, warnings = {}, {}, []
    for line, raw in _records(text):
        try:
            symbol = raw['symbol'].strip()
            description = raw.get('description', '')
            if not symbol or symbol.lower().startswith('pending activity'):
                continue  # Unsettled cash, already counted by Fidelity in the core position.
            number, name = _account(raw)
            value, quantity, price = amount(raw.get('current value')), amount(raw.get('quantity')), amount(raw.get('last price'))
            basis = amount(raw.get('cost basis total'))
            core = symbol.endswith('*') or 'money market' in description.lower() or symbol.upper() in {'CORE', 'CASH'}
            ticker = symbol.rstrip('*').upper()
            if core:
                if value is None:
                    continue
                quantity, price, basis, asset, active = value, Decimal(1), None, 'money_market', 'false'
            else:
                if ticker.startswith('-') or quantity is None:
                    warnings.append(f'Skipped {symbol} in {name}: options and rows without a share count are not imported.')
                    continue
                if quantity < 0:
                    warnings.append(f'Skipped {symbol} in {name}: short positions are not supported.')
                    continue
                if any(c not in TICKER_CHARS for c in ticker):
                    warnings.append(f'Skipped {symbol} in {name}: not a ticker Holdview can track.')
                    continue
                # A 9-character ID with digits is a CUSIP (bond, CD): no market quote, value per unit from Fidelity.
                active = 'false' if len(ticker) == 9 and ticker[0].isdigit() else 'true'
                if active == 'false' and value is not None and quantity:
                    price = value / quantity
                asset = asset_types.get(ticker, 'unclassified')
            key = (number, ticker)
            if key in merged:  # The same security held in both the cash and margin parts of one account.
                row = merged[key]
                row['_qty'] += quantity
                row['_value'] = None if row['_value'] is None or value is None else row['_value'] + value
                row['_basis'] = None if row['_basis'] is None or basis is None else row['_basis'] + basis
                continue
            accounts.setdefault(number, {'account': number, 'name': name, 'account_type': account_types.get(number) or account_type(name, number), 'holdings': 0, 'value': Decimal(0)})
            merged[key] = {'broker': BROKER, 'account': number, 'ticker': ticker, 'asset_type': asset, 'description': description,
                           'registration': name, 'active_ticker': active, '_qty': quantity, '_price': price, '_value': value, '_basis': basis}
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    if not merged:
        raise ValueError('this Fidelity file has no holdings to import')
    positions = []
    for (number, ticker), row in merged.items():
        acct = accounts[number]
        acct['holdings'] += 1
        acct['value'] += row['_value'] or 0
        out = {field: '' for field in SCHEMAS['positions']}
        out.update({k: v for k, v in row.items() if not k.startswith('_')})
        out.update(account_type=acct['account_type'], as_of=as_of, shares=str(row['_qty']),
                   price='' if row['_price'] is None else str(row['_price']),
                   cost_basis='' if row['_basis'] is None else str(row['_basis']),
                   market_value='' if row['_value'] is None else str(row['_value']),
                   security_id=ticker, source_format='fidelity', basis_source='fidelity' if row['_basis'] is not None else '')
        positions.append(out)
    return positions, [{**a, 'value': str(a['value'])} for a in accounts.values()], warnings


def preview(text, filename='', asset_types=None):
    as_of = downloaded_on(text, filename)
    positions, accounts, warnings = parse(text, as_of or datetime.now().date().isoformat(), asset_types=asset_types, filename=filename)
    return {'format': 'fidelity', 'broker': BROKER, 'as_of': as_of, 'accounts': accounts, 'warnings': warnings,
            'positions': [{k: p[k] for k in ('account', 'ticker', 'description', 'shares', 'market_value', 'cost_basis', 'asset_type')} for p in positions]}


# Tax lots: Purchase history → "Download tax lots", one file per holding and account
# (e.g. ORCL_Tax_Lots_Acct_3989_Dec-18-2026.csv). Two title lines name the security and account.
LOT_COLUMNS = {'acquired', 'term', 'quantity', 'cost basis total'}


def _lot_header(rows):
    for index, row in enumerate(rows[:8]):
        if LOT_COLUMNS <= {c.strip().lower() for c in row}:
            return index
    return None


def detect_lots(text):
    return _lot_header(list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))) is not None


def _us_day(value, label):
    try:
        return datetime.strptime(value.strip(), '%m/%d/%Y').date().isoformat()
    except ValueError:
        raise ValueError(f'this needs {label} as MM/DD/YYYY; got {value!r}') from None


def parse_lots(text, filename=''):
    """Return {'ticker', 'account', 'account_name', 'as_of', 'lots'}; lots use Holdview's lots schema."""
    import json
    from .imports import SCHEMAS
    from .store import digest
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _lot_header(rows)
    if index is None:
        raise ValueError('this needs a Fidelity tax lots download (Purchase history → Download tax lots)')
    titles = [r[0].strip() for r in rows[:index] if r and r[0].strip()]
    security = re.match(r'([A-Z0-9.\-^]+)\*{0,2}\s*(?:\((.*)\))?$', titles[0]) if titles else None
    account = re.match(r'([A-Z]?\d+[A-Z0-9]*)\s*(?:\((.*)\))?$', titles[1]) if len(titles) > 1 else None
    if not security or not account:
        raise ValueError('this needs the security and account lines at the top of the Fidelity tax lots file')
    ticker, number, name = security.group(1), account.group(1), (account.group(2) or account.group(1)).strip()
    as_of = downloaded_on(text, filename)
    if not as_of:
        raise ValueError('this needs the date the tax lots were downloaded')
    headers = [h.strip().lower() for h in rows[index]]
    lots, seen = [], {}
    for line, values in enumerate(rows[index + 1:], index + 2):
        if len(values) < len(LOT_COLUMNS) or not values[0].strip()[:1].isdigit():
            break  # Disclaimer text follows the last lot.
        raw = dict(zip(headers, (v.strip() for v in values)))
        try:
            acquired = _us_day(raw['acquired'], 'the acquired date')
            shares, basis = amount(raw['quantity']), amount(raw['cost basis total'])
            if shares is None or shares <= 0 or basis is None:
                raise ValueError('this needs a positive quantity and a cost basis for every lot')
            term = {'short': 'short', 'long': 'long'}.get(raw.get('term', '').lower(), '')
            identity = [number, ticker, acquired, str(shares), str(basis)]
            seen[json.dumps(identity)] = seen.get(json.dumps(identity), 0) + 1
            out = {field: '' for field in SCHEMAS['lots']}
            gain, value, unit = amount(raw.get('$ total gain/loss')), amount(raw.get('current value')), amount(raw.get('average cost basis'))
            out.update(broker=BROKER, account=number, ticker=ticker, acquired=acquired, shares=str(shares), cost_basis=str(basis),
                       lot_id='fidelity-' + digest(json.dumps([identity, seen[json.dumps(identity)]]))[:24],
                       security_id=ticker, reported_term=term, source_format='fidelity',
                       reported_gain='' if gain is None else str(gain), market_value='' if value is None else str(value),
                       unit_cost='' if unit is None else str(unit))
            lots.append(out)
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    if not lots:
        raise ValueError('this Fidelity tax lots file has no lots')
    return {'ticker': ticker, 'account': number, 'account_name': name, 'as_of': as_of, 'lots': lots}


# Activity: Activity & Orders → Download (Accounts_History.csv). Fidelity allows at most 93 days per
# download, so a year arrives as several files; each covers every account in the All accounts view.
ACTIVITY_COLUMNS = {'run date', 'account', 'action', 'symbol', 'quantity', 'amount ($)'}
# First matching prefix wins. Anything unlisted is kept as 'other' with its original wording.
ACTIVITY_ACTIONS = [
    ('YOU BOUGHT', 'buy'), ('YOU SOLD', 'sell'), ('REINVESTMENT', 'drip'),
    ('DIVIDEND RECEIVED', 'dividend'), ('SHORT-TERM CAP GAIN', 'dividend'), ('LONG-TERM CAP GAIN', 'dividend'),
    ('INTEREST EARNED', 'interest'), ('CASH CONTRIBUTION', 'deposit'), ('CONTRIBUTIONS', 'deposit'),
    ('ELECTRONIC FUNDS TRANSFER RECEIVED', 'deposit'), ('ELECTRONIC FUNDS TRANSFER PAID', 'withdrawal'),
    ('TRANSFERRED FROM', 'transfer'), ('TRANSFERRED TO', 'transfer'), ('TRANSFER OF ASSETS', 'transfer'),
    ('ADMINISTRATIVE FEES', 'fee'), ('RECORDKEEPING FEE', 'fee'), ('FEE CHARGED', 'fee'),
    ('JOURNALED', 'journal'), ('FOREIGN TAX PAID', 'fee'),
]


def _activity_header(rows):
    for index, row in enumerate(rows[:10]):
        if ACTIVITY_COLUMNS <= {c.strip().lower() for c in row}:
            return index
    return None


def detect_activity(text):
    return _activity_header(list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))) is not None


def activity_action(text):
    upper = text.strip().upper()
    return next((action for prefix, action in ACTIVITY_ACTIONS if upper.startswith(prefix)), 'other')


def suggested_coverage(dates, downloaded=''):
    """Fidelity's quarter presets: the quarter holding these dates, ending no later than the download day."""
    if not dates:
        return '', ''
    first, last = min(dates), max(dates)
    q_start = date(first.year, 3 * ((first.month - 1) // 3) + 1, 1)
    q_end = date(q_start.year + (q_start.month == 10), (q_start.month + 2) % 12 + 1, 1)
    q_end = date.fromordinal(q_end.toordinal() - 1)
    if last > q_end:  # Not a single quarter: claim only the span the rows show.
        return first.isoformat(), last.isoformat()
    end = min(q_end, date.fromisoformat(downloaded)) if downloaded else q_end
    return q_start.isoformat(), max(end, last).isoformat()


def parse_activity(text, filename=''):
    """Return {'rows', 'accounts', 'start', 'end', 'downloaded', 'actions'}; rows use the transactions schema."""
    import json
    from collections import Counter
    from .imports import SCHEMAS
    from .store import digest
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _activity_header(rows)
    if index is None:
        raise ValueError('this needs a Fidelity activity download (Activity & Orders → Download)')
    headers = [h.strip().lower() for h in rows[index]]
    out, seen, accounts, actions = [], Counter(), {}, Counter()
    for line, values in enumerate(rows[index + 1:], index + 2):
        if len(values) < len(ACTIVITY_COLUMNS) or not re.match(r'\d{1,2}/\d{1,2}/\d{4}$', values[0].strip()):
            continue  # Blank lines and the disclaimer text around the table.
        raw = dict(zip(headers, (v.strip() for v in values)))
        try:
            when = _us_day(raw['run date'], 'the run date')
            number = raw.get('account number') or raw.get('account', '')
            if not number:
                raise ValueError('this needs the account number')
            accounts.setdefault(number, raw.get('account', number))
            action = activity_action(raw['action'])
            actions[action] += 1
            ticker = raw.get('symbol', '').rstrip('*').upper()
            if ticker and any(c not in TICKER_CHARS for c in ticker):
                raise ValueError(f'this needs a ticker Holdview can track; got {raw.get("symbol")!r}')
            quantity, price, value = amount(raw.get('quantity')), amount(raw.get('price ($)')), amount(raw.get('amount ($)'))
            fees = sum((amount(raw.get(k)) or 0) for k in ('commission ($)', 'fees ($)'))
            settle = raw.get('settlement date', '')
            row = {field: '' for field in SCHEMAS['transactions']}
            row.update(broker=BROKER, account=number, date=when, ticker=ticker, action=action,
                       shares='' if quantity is None else str(abs(quantity)), source_quantity='' if quantity is None else str(quantity),
                       price='' if price is None else str(price), amount='' if value is None else str(value),
                       settlement_date=_us_day(settle, 'the settlement date') if settle else '', settled='Settled',
                       type=raw.get('type', ''), description=raw['action'], description2=raw.get('description', ''),
                       security_id=ticker, source_format='fidelity', cash_sweep='false')
            if fees:
                row['description2'] = (row['description2'] + f' · commission and fees {fees}').strip(' ·')
            identity = [number, when, raw['action'], ticker, row['source_quantity'], row['price'], row['amount'], settle]
            key = digest(json.dumps(identity))
            seen[key] += 1
            row['transaction_id'] = 'fidelity-' + digest(json.dumps([identity, seen[key]]))[:24]
            row['_key'] = key
            out.append(row)
        except ValueError as exc:
            raise ValueError(f'Line {line}: {exc}') from None
    for row in out:  # Identical rows on one day (two equal purchases, say) are both real; mark them for review.
        key = row.pop('_key')
        row['identical_group'] = key if seen[key] > 1 else ''
    downloaded = downloaded_on(text, filename)
    dates = [date.fromisoformat(r['date']) for r in out]
    start, end = suggested_coverage(dates, downloaded)
    return {'rows': out, 'accounts': accounts, 'start': start, 'end': end, 'downloaded': downloaded, 'actions': dict(actions)}


# Closed positions (Positions → view Closed positions → Download): realized gain per security and account
# for one tax year. Only a sale that is the year's single sale of that security in that account can take
# the total as its own gain; anything else stays unknown.
CLOSED_COLUMNS = {'symbol', 'proceeds', 'short-term gain/loss', 'long-term gain/loss'}


def detect_closed(text):
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _header_index(rows)
    return index is not None and CLOSED_COLUMNS <= {c.strip().lower() for c in rows[index]}


def parse_closed(text):
    rows = list(csv.reader(io.StringIO(text.lstrip('\ufeff'))))
    index = _header_index(rows)
    headers = [h.strip().lower() for h in rows[index]]
    result = []
    for values in rows[index + 1:]:
        if not any(v.strip() for v in values):
            break
        raw = dict(zip(headers, (v.strip() for v in values)))
        number, _ = _account(raw)
        short, long_ = amount(raw.get('short-term gain/loss')), amount(raw.get('long-term gain/loss'))
        total = amount(raw.get('total term gain/loss') or raw.get('total gain/loss'))
        result.append({'account': number, 'ticker': raw['symbol'].rstrip('*').upper(), 'short': short, 'long': long_,
                       'total': total if total is not None else (short or 0) + (long_ or 0),
                       'cost': amount(raw.get('cost basis') or raw.get('cost')), 'proceeds': amount(raw.get('proceeds'))})
    return {'year': int(downloaded_on(text)[:4]) if downloaded_on(text) else date.today().year, 'rows': result}


def apply_closed(store, text):
    """Fill realized_gain on Fidelity sales the Closed positions file pins down exactly."""
    from .imports import SCHEMAS
    closed = parse_closed(text)
    transactions = store.rows('transactions.csv')
    filled, unresolved = [], []
    for item in closed['rows']:
        sales = [t for t in transactions if t.get('source_format') == 'fidelity' and t['action'] == 'sell'
                 and t['account'] == item['account'] and t['ticker'] == item['ticker'] and t['date'][:4] == str(closed['year'])]
        if len(sales) == 1 and (item['proceeds'] is None or abs(amount(sales[0]['amount']) - item['proceeds']) <= Decimal('0.01')):
            term = 'short' if item['long'] in (None, 0) else 'long' if item['short'] in (None, 0) else 'mixed'
            sales[0].update(realized_gain=str(item['total']), description2=(sales[0].get('description2', '') + f' · realized {term}-term per Fidelity closed positions').strip(' ·'))
            filled.append(item['ticker'])
        else:
            unresolved.append(item['ticker'])
    if filled:
        store.put_rows('transactions.csv', transactions, SCHEMAS['transactions'] + ['_id'])
    return {'year': closed['year'], 'filled': filled, 'unresolved': unresolved}
