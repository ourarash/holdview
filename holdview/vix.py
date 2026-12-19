"""Cboe daily VIX closes; independent of broker positions and live quote prices."""
import csv
from datetime import datetime
import io
import math
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

HISTORY_URL = 'https://cdn-api.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv'
SOURCE_URL = 'https://www.cboe.com/tradable-products/vix/vix-historical-data/'
ET = ZoneInfo('America/New_York')


def fetch_history(url=HISTORY_URL):
    request = Request(url, headers={'User-Agent': 'Holdview/0.1', 'Accept': 'text/csv'})
    with urlopen(request, timeout=8) as response:
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise ValueError('VIX history response was too large')
    return data.decode('utf-8-sig')


def parse_history(text, current):
    if not isinstance(text, str):
        raise ValueError('VIX history must be CSV text')
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    if not {'DATE', 'CLOSE'}.issubset(reader.fieldnames or []):
        raise ValueError('VIX history is missing its date or close column')
    latest = current.astimezone(ET).date().isoformat()
    points = {}
    for row in reader:
        try:
            day = datetime.strptime(row['DATE'].strip(), '%m/%d/%Y').date().isoformat()
            value = float(row['CLOSE'])
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        if day <= latest and math.isfinite(value) and value > 0:
            points[day] = value
    if not points:
        raise ValueError('VIX history has no usable daily closes')
    return [{'date': day, 'close': points[day]} for day in sorted(points)[-30:]]


def refresh_due(record, current, expected_close, *, force=False):
    if force:
        return True
    try:
        attempted = datetime.fromisoformat(str(record.get('attempted_at')).replace('Z', '+00:00'))
        if attempted.tzinfo is None:
            attempted = None
    except ValueError:
        attempted = None
    if attempted and 0 <= (current - attempted).total_seconds() < 3600:
        return False
    points = record.get('points') or []
    expected = expected_close.astimezone(ET).date().isoformat() if expected_close else ''
    return bool(record.get('error')) or not points or not expected or points[-1]['date'] < expected


def view(record, expected_close):
    points = record.get('points') or []
    last = points[-1] if points else None
    previous = points[-2] if len(points) > 1 else None
    value = last['close'] if last else None
    change = value - previous['close'] if previous else None
    expected = expected_close.astimezone(ET).date().isoformat() if expected_close else ''
    return {'value': value, 'as_of': last['date'] if last else None,
            'change': change, 'change_pct': change / previous['close'] * 100 if previous else None,
            'previous_date': previous['date'] if previous else None, 'points': points,
            'source': 'Cboe', 'source_url': SOURCE_URL, 'history_url': HISTORY_URL,
            'fetched_at': record.get('fetched_at'), 'error': record.get('error'),
            'stale': bool(record.get('error') or not last or (expected and last['date'] < expected))}
