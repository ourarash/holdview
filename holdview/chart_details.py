"""Exact chart annotations; rendering never supplies financial calculations."""
from decimal import Decimal as D

from .indicators.core import dec

PRICE_FIELDS = ('sma50', 'sma200', 'bb_upper', 'bb_lower', 'bb_middle', 'trailing_high',
                'tenkan', 'kijun', 'cloud_a', 'cloud_b', 'chikou', 'vwap')


def distances(rows):
    return [{key: (100*(dec(row[key])/dec(row['close'])-1) if row.get(key) is not None
                   and dec(row.get('close')) not in (None, D(0)) else None)
             for key in PRICE_FIELDS} for row in rows]


def fibonacci(rows):
    if not rows or any(dec(r.get(k)) is None for r in rows for k in ('high', 'low')):
        return {'levels': [], 'unavailable': 'This needs visible candles with known highs and lows.'}
    # Ties use the most recent observed extreme, disclosed in the explanation.
    high_i = max(range(len(rows)), key=lambda i: (dec(rows[i]['high']), i))
    low_i = min(range(len(rows)), key=lambda i: (dec(rows[i]['low']), -i))
    hi, lo = dec(rows[high_i]['high']), dec(rows[low_i]['low'])
    if high_i == low_i or hi <= lo:
        return {'levels': [], 'unavailable': 'This needs distinct visible swing-high and swing-low candles.'}
    up = high_i > low_i
    return {'direction': 'upward' if up else 'downward', 'high': hi, 'low': lo,
            'high_date': rows[high_i]['date'], 'low_date': rows[low_i]['date'],
            'method': 'Most recent highest high and lowest low in the visible cached candles; this is a range retracement, not a predicted target.',
            'levels': [{'ratio': ratio, 'price': hi-(hi-lo)*D(ratio) if up else lo+(hi-lo)*D(ratio)}
                       for ratio in ('.236', '.382', '.500', '.618')]}


def cost_lines(p, ticker):
    h = next((h for h in p['holdings'] if h['ticker'] == ticker), None)
    missing = {'average': None, 'lots': [], 'unavailable': 'This needs current reconciled lots and complete cost basis for every account.'}
    if (not h or not h['basis_complete'] or not h['shares'] or not h['lots']
            or any(not a.get('lots_match') or not a.get('lots_fresh') for a in h['accounts'])
            or any(not l.get('reconciled') or l.get('cost_basis') is None or l['shares'] <= 0 for l in h['lots'])
            or sum(l['cost_basis'] for l in h['lots']) != h['cost_basis']):
        return missing
    return {'average': h['cost_basis']/h['shares'],
            'lots': [{'price': l['cost_basis']/l['shares'], 'lot_id': l['lot_id'], 'shares': l['shares'],
                      'account': l['account_label'], 'term': l['term'], 'acquired': l['acquired']} for l in h['lots']],
            'unavailable': None, 'method': 'Imported basis divided by reconciled shares; fees, tax rates and hypothetical sale quantities are not assumed.'}


def technical_events(rows, thresholds):
    events = []
    def add(row, study, direction, reason, metrics):
        events.append({'time': str(row.get('timestamp') or row['date']), 'date': row['date'],
                       'study': study, 'direction': direction, 'reason': reason, 'metrics': metrics,
                       'coverage': 'Historical chart annotation, not a prospectively logged prediction or an execution price.'})
    for prior, row in zip(rows, rows[1:]):
        old, new = dec(prior.get('macd_hist')), dec(row.get('macd_hist'))
        if old is not None and new is not None and (old <= 0 < new or old >= 0 > new):
            add(row, 'MACD', 1 if new > 0 else -1, f'MACD histogram crossed zero: {old} → {new}.', {'previous': old, 'current': new})
        old, new = dec(prior.get('rsi')), dec(row.get('rsi'))
        lo, hi = dec(thresholds['rsi_low']), dec(thresholds['rsi_high'])
        if old is not None and new is not None and (old <= lo < new or old >= hi > new):
            add(row, 'RSI', 1 if new > old else -1, f'RSI left the low/high threshold range: {old} → {new}; thresholds {lo}/{hi}.', {'previous': old, 'current': new, 'low': lo, 'high': hi})
        if all(r.get(k) is not None for r in (prior, row) for k in ('sma50', 'sma200')):
            old, new = dec(prior['sma50'])-dec(prior['sma200']), dec(row['sma50'])-dec(row['sma200'])
            if old <= 0 < new or old >= 0 > new:
                add(row, 'SMA cross', 1 if new > 0 else -1, f'Fast-minus-slow SMA crossed zero: {old} → {new}.', {'previous_spread': old, 'current_spread': new})
        if row.get('seq_setup') == 9:
            add(row, 'Seq 9', -row['seq_direction'], 'Sequential setup completed nine strict comparisons with four bars earlier.'
                + (' Perfected 9.' if row.get('seq_perfected') else ' Not perfected.'), {'setup': 9, 'direction': row['seq_direction']})
    return events
