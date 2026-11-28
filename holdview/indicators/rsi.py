from .core import HUNDRED, ZERO, column, fields, smooth

SPEC = {'name': 'RSI', 'group': 'stretch', 'render': 'pane', 'defaults': {'period': 14}, 'fields': ['rsi'],
        'explanation': 'Wilder-smoothed gains relative to losses; high readings can persist in a strong trend.',
        'formula': 'RSI = 100 - 100 / (1 + Wilder average gain / average loss); flat = 50'}


def compute(rows, p, **_):
    close = column(rows, 'close')
    delta = [None] + [(b-a if a is not None and b is not None else None) for a, b in zip(close, close[1:])] if rows else []
    gain = smooth([None if d is None else max(ZERO, d) for d in delta], p['period'], wilder=True)
    loss = smooth([None if d is None else max(ZERO, -d) for d in delta], p['period'], wilder=True)
    values = [None if g is None or l is None else (HUNDRED if g else HUNDRED/2) if not l
              else HUNDRED-HUNDRED/(1+g/l) for g, l in zip(gain, loss)]
    return fields(rsi=values)


def minimum(p):
    return p['period']+1
