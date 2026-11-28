"""Shared Decimal arithmetic. None is unavailable, never a substitute zero."""
from decimal import Decimal, InvalidOperation

ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)


def dec(value):
    if value is None or value == '':
        return None
    try:
        result = Decimal(str(value))
        if result.is_finite():
            return result
    except (InvalidOperation, ValueError):
        pass
    raise ValueError('This needs a finite numeric indicator input')


def column(rows, name):
    return [dec(row.get(name)) for row in rows]


def sign(value):
    return None if value is None else ONE if value > 0 else -ONE if value < 0 else ZERO


def mean(values):
    return sum(values, ZERO) / len(values) if values and all(v is not None for v in values) else None


def clamp(value):
    return None if value is None else max(-ONE, min(ONE, value))


def sma(values, period):
    return [mean(values[i-period+1:i+1]) if i >= period-1 else None for i in range(len(values))]


def smooth(values, period, *, wilder=False):
    """Full-window seed. A missing input resets the seed; no gap filling."""
    result, window, previous = [], [], None
    alpha = ONE / period if wilder else Decimal(2) / (period+1)
    for value in values:
        if value is None:
            window, previous = [], None
        elif previous is None:
            window.append(value)
            if len(window) == period:
                previous = mean(window)
        else:
            previous = previous + alpha * (value-previous)
        result.append(previous)
    return result


def extrema(rows, period, field, *, highest):
    values = column(rows, field)
    output = []
    for i in range(len(rows)):
        window = values[i-period+1:i+1]
        output.append((max(window) if highest else min(window))
                      if i >= period-1 and all(v is not None for v in window) else None)
    return output


def true_ranges(rows):
    hi, lo, close = (column(rows, key) for key in ('high', 'low', 'close'))
    result = []
    for i in range(len(rows)):
        if hi[i] is None or lo[i] is None or hi[i] < lo[i] or (i and close[i-1] is None):
            result.append(None)
        else:
            result.append(max(hi[i]-lo[i], abs(hi[i]-close[i-1]), abs(lo[i]-close[i-1])) if i else hi[i]-lo[i])
    return result


def fields(**series):
    n = len(next(iter(series.values()))) if series else 0
    return [{key: values[i] for key, values in series.items()} for i in range(n)]
