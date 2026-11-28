"""Disclosed 9/13 counting variant; not a licensed DeMARK implementation."""
from .core import column, fields, ZERO, ONE

SPEC = {
    'name': 'Sequential count (9/13)', 'group': 'stretch', 'render': 'markers', 'defaults': {},
    'fields': ['seq_setup', 'seq_countdown', 'seq_direction', 'seq_perfected', 'seq_deferred'],
    'explanation': 'Counts sustained price comparisons and possible exhaustion; a completed count does not predict a reversal.',
    'formula': 'Setup: 9 consecutive close comparisons with 4 bars earlier. Countdown: 13 nonconsecutive closes beyond the high/low 2 bars earlier, with a 13-vs-8 qualifier. See signals.md for the exact cancellation/recycling variant.',
    'score_formula': 'Completed downward setup 9 or countdown 13: +1; upward: -1; other fully seeded bars: 0.'}


def compute(rows, p, **_):
    close, high, low = (column(rows, k) for k in ('close', 'high', 'low'))
    result = []
    run, direction, active, count, eighth, level, old_size = 0, 0, 0, 0, None, None, None
    for i, c in enumerate(close):
        ready = i >= 4 and all(x is not None for x in (c, close[i-4], high[i], low[i]))
        d = (-1 if c < close[i-4] else 1 if c > close[i-4] else 0) if ready else 0
        run = run+1 if d and d == direction else 1 if d else 0
        direction = d
        setup, tick, perfected, deferred = (run if 1 <= run <= 9 else 0), 0, False, False
        if not ready:
            active, count, eighth, level, old_size = 0, 0, None, None, None
        if active and i >= 1 and all(x is not None for x in (high[i], low[i], close[i-1])):
            true_low, true_high = min(low[i], close[i-1]), max(high[i], close[i-1])
            if (active == -1 and true_low > level) or (active == 1 and true_high < level):
                active, count = 0, 0
        if run == 9:
            window = range(i-8, i+1)
            valid = all(high[j] is not None and low[j] is not None and close[j-1] is not None for j in window)
            if valid:
                top = max(max(high[j], close[j-1]) for j in window)
                bottom = min(min(low[j], close[j-1]) for j in window)
                size = top-bottom
                recycle = bool(active == d and old_size is not None and old_size <= size <= 2*old_size)
                if active != d or recycle:
                    active, count, eighth = d, 0, None
                    level = top if d == -1 else bottom
                    old_size = size
                levels = low if d == -1 else high
                comparator = min if d == -1 else max
                reference = comparator(levels[i-3], levels[i-2])
                perfected = (comparator(levels[i-1], levels[i]) <= reference if d == -1
                             else comparator(levels[i-1], levels[i]) >= reference)
        if run == 22 and active == d:
            count, eighth = 0, None
        if active and i >= 2 and all(v is not None for v in (c, low[i-2], high[i-2])):
            eligible = c <= low[i-2] if active == -1 else c >= high[i-2]
            if eligible:
                qualifies = count != 12 or (low[i] <= eighth if active == -1 else high[i] >= eighth)
                if qualifies:
                    count += 1
                    tick = count
                    if count == 8:
                        eighth = c
                    if count == 13:
                        tick_direction, active = active, 0
                else:
                    deferred = True
        result.append({'seq_setup': setup if ready else None, 'seq_countdown': tick if ready and i >= 12 else None,
                       'seq_direction': tick_direction if tick == 13 else active or d,
                       'seq_perfected': perfected, 'seq_deferred': deferred})
    return result


def minimum(p):
    return 13


def score(row, thresholds, p):
    if row.get('seq_setup') is None or row.get('seq_countdown') is None:
        return None
    return -ONE*row['seq_direction'] if row['seq_setup'] == 9 or row['seq_countdown'] == 13 else ZERO
