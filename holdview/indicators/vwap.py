from datetime import datetime
from .core import ZERO, column, fields, sign

SPEC = {
    'name': 'Session VWAP', 'group': 'trend', 'render': 'overlay', 'defaults': {}, 'fields': ['vwap'],
    'explanation': 'Volume-weighted typical price since the sourced regular-session open; intraday only.',
    'formula': 'VWAP = cumulative((high+low+close)/3 × volume) / cumulative(volume), reset each session. A missing opening bar or volume makes that session unavailable.',
    'score_formula': 'Sign of close minus session VWAP; unavailable on daily or longer candles.'}


def compute(rows, p, *, interval='1d', session_open=None, **_):
    if interval not in {'1m', '5m', '15m', '1h'} or session_open is None:
        return fields(vwap=[None]*len(rows))
    hi, lo, close, volume = (column(rows, k) for k in ('high', 'low', 'close', 'volume'))
    result, day, total, size, valid, previous = [], None, ZERO, ZERO, False, None
    seconds = {'1m': 60, '5m': 300, '15m': 900, '1h': 3600}[interval]
    for i, row in enumerate(rows):
        stamp = datetime.fromisoformat(row['date'])
        if stamp.date() != day:
            day, total, size = stamp.date(), ZERO, ZERO
            valid = stamp.strftime('%H:%M:%S') == session_open
        elif previous is not None and (stamp-previous).total_seconds() != seconds:
            valid = False
        valid = valid and all(v[i] is not None for v in (hi, lo, close, volume)) and (volume[i] or 0) >= 0
        if valid:
            total += (hi[i]+lo[i]+close[i])/3*volume[i]
            size += volume[i]
        result.append(total/size if valid and size else None)
        previous = stamp
    return fields(vwap=result)


def minimum(p):
    return 1


def score(row, thresholds, p):
    return sign(row['close']-row['vwap']) if row.get('close') is not None and row.get('vwap') is not None else None
