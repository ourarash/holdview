from .core import column, dec, fields, sma

SPEC = {'name': 'Bollinger bands', 'group': 'stretch', 'render': 'overlay',
        'defaults': {'period': 20, 'multiplier': '2'}, 'fields': ['bb_upper', 'bb_lower', 'bb_middle'],
        'explanation': 'Closing-price bands show how far price sits from its recent average.',
        'formula': 'Bands = SMA(n) ± multiplier × population standard deviation of the last n closes'}


def compute(rows, p, **_):
    close, n = column(rows, 'close'), p['period']
    middle = sma(close, n)
    upper, lower = [], []
    for i, avg in enumerate(middle):
        spread = (sum((v-avg)**2 for v in close[i-n+1:i+1])/n).sqrt() * dec(p['multiplier']) if avg is not None else None
        upper.append(avg+spread if spread is not None else None)
        lower.append(avg-spread if spread is not None else None)
    return fields(bb_upper=upper, bb_lower=lower, bb_middle=middle)


def minimum(p):
    return p['period']
