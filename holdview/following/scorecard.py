"""Unweighted public-information outcomes; never score before disclosure."""
from calendar import monthrange
from datetime import date
from decimal import Decimal

from .service import people, active_items
from .parsers import cik
from ..indicators.core import dec, mean
from ..market import prices_for_chart


def scorecard(store, kind, ident):
    ident = cik(ident) if kind in {'funds', 'insiders'} else str(ident)
    person = next((p for p in people(store) if p['kind'] == kind and p['id'] == ident), None)
    if not person:
        raise ValueError('This needs an explicitly followed person or fund')
    cache, excluded, candidates = {}, {}, {}
    def history(symbol):
        if symbol not in cache:
            data = prices_for_chart(store, symbol)
            cache[symbol] = data['rows'] if data['adjusted'] else []
        return cache[symbol]
    def exclude(reason):
        excluded[reason] = excluded.get(reason, 0)+1
    for row in active_items(store):
        matches = (kind == 'funds' and row.get('manager_id') == ident or
                   kind == 'congress' and row.get('person_id') == ident or
                   kind == 'insiders' and any(o['cik'] == ident for o in row.get('owners', [])))
        if not matches or row['type'] != 'buy' or row.get('routine'):
            continue
        if row.get('put_call') or row.get('share_type', 'SH') != 'SH':
            exclude('Options/principal are not scored as common-stock purchases'); continue
        if not row.get('ticker'):
            exclude('Sourced ticker mapping unavailable'); continue
        candidates.setdefault((row['ticker'], row['disclosed']), row)
    groups = {months: [] for months in (1, 3, 6)}
    spy = history('SPY')
    for (symbol, disclosed), row in candidates.items():
        stock = {r['date']: r for r in history(symbol)}
        if not any(r['date'] <= disclosed for r in spy):
            exclude('SPY cache does not cover the disclosure date'); continue
        start = next((r for r in spy if r['date'] > disclosed), None)
        if not start or start['date'] not in stock:
            exclude('Adjusted stock/SPY opening prices after disclosure unavailable'); continue
        a, b = dec(stock[start['date']]['open']), dec(start['open'])
        if a is None or b is None or a <= 0 or b <= 0:
            exclude('Positive adjusted opening baselines unavailable'); continue
        day = date.fromisoformat(disclosed)
        for months in groups:
            total_month = day.year*12+day.month-1+months
            year, month = divmod(total_month, 12)
            target = date(year, month+1, min(day.day, monthrange(year, month+1)[1])).isoformat()
            finish = next((r for r in spy if r['date'] >= target), None)
            from ..signals import bar_complete
            if not finish or not bar_complete(finish, '1d', {}) or finish['date'] not in stock:
                exclude('Exact closed stock/SPY target session unavailable'); continue
            ret = 100*(dec(stock[finish['date']]['close'])/a-1)
            benchmark = 100*(dec(finish['close'])/b-1)
            groups[months].append({'ticker': symbol, 'disclosed': disclosed, 'entry': start['date'], 'end': finish['date'],
                                   'return_pct': ret, 'spy_pct': benchmark, 'excess_pct': ret-benchmark, 'source': row['source_url']})
    records = []
    for months, values in groups.items():
        ordered = sorted(values, key=lambda r: r['entry'])
        n = len(values)
        records.append({'months': months, 'samples': n, 'average_return_pct': mean([r['return_pct'] for r in values]),
                        'average_vs_spy_pct': mean([r['excess_pct'] for r in values]),
                        'hit_rate_pct': Decimal(sum(r['excess_pct'] > 0 for r in values))*100/n if n else None,
                        'too_few': n < 10, 'overlap': any(a['end'] >= b['entry'] for a, b in zip(ordered, ordered[1:])),
                        'outcomes': values})
    return {'person': person['name'], 'records': records, 'excluded': excluded,
            'methodology': 'One unweighted observation per ticker and disclosure date. Entry is the next cached SPY session open strictly after disclosure; target is the first closed cached session on/after the 1/3/6-month calendar anniversary. Exact adjusted stock/SPY dates must match. Amount ranges are never converted to midpoints or allocation weights. Below ten observations is too few to trust; overlapping windows and selection of currently followed people limit interpretation. Fees, tax and execution slippage excluded.'}
