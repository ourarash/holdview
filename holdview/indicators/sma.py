from .core import column, fields, sma

SPEC = {'name': 'Moving averages', 'group': 'trend', 'render': 'overlay',
        'defaults': {'fast': 50, 'slow': 200}, 'fields': ['sma50', 'sma200'],
        'explanation': 'Average closing prices over the last fast and slow full windows.',
        'formula': 'SMA(n) = sum(last n closes) / n'}


def compute(rows, p, **_):
    close = column(rows, 'close')
    return fields(sma50=sma(close, p['fast']), sma200=sma(close, p['slow']))


def minimum(p):
    return max(p.values())
