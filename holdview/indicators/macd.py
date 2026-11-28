from .core import column, fields, smooth

SPEC = {'name': 'MACD', 'group': 'momentum', 'render': 'pane',
        'defaults': {'fast': 12, 'slow': 26, 'signal': 9}, 'fields': ['macd', 'macd_signal', 'macd_hist'],
        'explanation': 'The difference between fast and slow exponential averages, compared with its own signal line.',
        'formula': 'MACD = EMA(fast) - EMA(slow); signal = EMA(MACD); histogram = MACD - signal'}


def compute(rows, p, **_):
    close = column(rows, 'close')
    fast, slow = smooth(close, p['fast']), smooth(close, p['slow'])
    macd = [a-b if a is not None and b is not None else None for a, b in zip(fast, slow)]
    signal = smooth(macd, p['signal'])
    return fields(macd=macd, macd_signal=signal,
                  macd_hist=[a-b if a is not None and b is not None else None for a, b in zip(macd, signal)])


def minimum(p):
    return p['slow']+p['signal']-1
