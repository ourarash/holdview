from .core import HUNDRED, column, fields

SPEC = {'name': 'Rate of change', 'group': 'momentum', 'render': 'pane',
        'defaults': {'short': 63, 'long': 252}, 'fields': ['roc_short', 'roc_long'],
        'explanation': 'Percentage price change over two full lookbacks, measured in candles.',
        'formula': 'ROC(n) = 100 × (close / close n bars earlier - 1)'}


def compute(rows, p, **_):
    close = column(rows, 'close')
    def roc(n):
        return [HUNDRED*(v/close[i-n]-1) if i >= n and v is not None and close[i-n] not in (None, 0)
                else None for i, v in enumerate(close)]
    return fields(roc_short=roc(p['short']), roc_long=roc(p['long']))


def minimum(p):
    return max(p.values())+1
