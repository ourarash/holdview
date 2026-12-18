"""Shared pieces of the broker download readers (Schwab, Vanguard): dates, activity rows, stable IDs."""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime

from .fidelity import TICKER_CHARS, amount  # noqa: F401  (re-exported for the readers)


def day(value, label):
    """MM/DD/YYYY, M/D/YY or YYYY-MM-DD → ISO date. Schwab's "12/14/2026 as of 12/13/2026" uses the first date."""
    raw = str(value or '').strip().split(' as of ')[0].strip()
    for fmt in ('%m/%d/%Y', '%Y-%m-%d', '%m/%d/%y'):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            pass
    raise ValueError(f'this needs {label} as a date; got {value!r}')


def is_day(value):
    try:
        day(value, '')
        return True
    except ValueError:
        return False


def filename_day(filename):
    """A date in the file name: 2026-12-18, 20261218 or 12-18-2026."""
    name = filename or ''
    for pattern, order in ((r'(20\d\d)-(\d\d)-(\d\d)', 'ymd'), (r'(20\d\d)(\d\d)(\d\d)', 'ymd'), (r'(\d\d)-(\d\d)-(20\d\d)', 'mdy')):
        match = re.search(pattern, name)
        if match:
            a, b, c = (int(x) for x in match.groups())
            y, m, d = (a, b, c) if order == 'ymd' else (c, a, b)
            try:
                return date(y, m, d).isoformat()
            except ValueError:
                continue
    return ''


def ticker_or_blank(symbol):
    """A tradable ticker, or '' for cash lines, options and other symbols Holdview can't track."""
    ticker = str(symbol or '').strip().rstrip('*').upper()
    return ticker if ticker and all(c in TICKER_CHARS for c in ticker) else ''


def activity_rows(items, broker, source):
    """items: dicts with account, date, ticker, action, quantity, price, amount, settlement_date, description,
    description2, type, cash_sweep. Returns transactions rows with stable IDs; exact repeats share an identical_group."""
    from .imports import SCHEMAS
    from .store import digest
    seen, out = Counter(), []
    for item in items:
        quantity, price, value = item.get('quantity'), item.get('price'), item.get('amount')
        row = {field: '' for field in SCHEMAS['transactions']}
        row.update(broker=broker, account=item['account'], date=item['date'], ticker=item.get('ticker', ''), action=item['action'],
                   shares='' if quantity is None else str(abs(quantity)), source_quantity='' if quantity is None else str(quantity),
                   price='' if price is None else str(price), amount='' if value is None else str(value),
                   settlement_date=item.get('settlement_date', ''), settled='Settled', type=item.get('type', ''),
                   description=item.get('description', ''), description2=item.get('description2', ''),
                   security_id=item.get('ticker', ''), source_format=source, cash_sweep='true' if item.get('cash_sweep') else 'false')
        identity = [item['account'], item['date'], row['description'], row['ticker'], row['source_quantity'], row['price'], row['amount'], row['settlement_date']]
        key = digest(json.dumps(identity))
        seen[key] += 1
        row['transaction_id'] = f'{source}-' + digest(json.dumps([identity, seen[key]]))[:24]
        row['_key'] = key
        out.append(row)
    for row in out:
        key = row.pop('_key')
        row['identical_group'] = key if seen[key] > 1 else ''
    return out


def summary(rows, start, end, downloaded, covers):
    return {'rows': rows, 'accounts': sorted({r['account'] for r in rows}), 'start': start, 'end': end,
            'downloaded': downloaded, 'actions': dict(Counter(r['action'] for r in rows)), 'covers': covers}
