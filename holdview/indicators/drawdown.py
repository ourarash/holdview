from .core import HUNDRED, column, extrema, fields

SPEC = {'name': 'Trailing high', 'group': 'drawdown', 'render': 'overlay',
        'defaults': {'period': 252}, 'fields': ['trailing_high', 'drawdown_pct'],
        'explanation': 'How far the close is below the highest high in the full trailing window.',
        'formula': 'Drawdown % = 100 × (close / highest high over n bars - 1)'}


def compute(rows, p, **_):
    highs = extrema(rows, p['period'], 'high', highest=True)
    close = column(rows, 'close')
    return fields(trailing_high=highs, drawdown_pct=[HUNDRED*(c/h-1) if h and c is not None else None
                                                   for c, h in zip(close, highs)])


def minimum(p):
    return p['period']
