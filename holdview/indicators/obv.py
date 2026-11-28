from .core import ZERO, column, fields, sign

SPEC = {
    'name': 'On-balance volume', 'group': None, 'render': 'pane',
    'defaults': {'lookback': 20}, 'fields': ['obv', 'obv_change'],
    'explanation': 'Adds volume on rising closes and subtracts it on falling closes; confirmation context, never a gauge vote.',
    'formula': 'OBV starts at 0 on the first cached bar; subsequent signed volume is cumulative. Change compares OBV with lookback bars ago. Missing volume invalidates the cumulative series.'}


def compute(rows, p, **_):
    close, volume = column(rows, 'close'), column(rows, 'volume')
    values, total, valid = [], ZERO, True
    for i, (c, v) in enumerate(zip(close, volume)):
        valid = valid and c is not None and v is not None and v >= 0
        if valid and i:
            total += sign(c-close[i-1])*v
        values.append(total if valid else None)
    n = p['lookback']
    change = [values[i]-values[i-n] if i >= n and values[i] is not None and values[i-n] is not None
              else None for i in range(len(rows))]
    return fields(obv=values, obv_change=change)


def minimum(p):
    return p['lookback']+1
