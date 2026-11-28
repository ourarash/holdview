"""Prospective, interval-specific outcomes from immutable closed-candle readings."""
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .indicators.core import dec, mean
from .signal_config import HORIZONS


def price_history(store, ticker, source, interval='1d'):
    from .market import prices_for_chart
    try:
        data = prices_for_chart(store, ticker, source, interval,
                                base_override=f'prices/{ticker}' if not source else None)
    except ValueError:
        return []
    return [r for r in data['rows'] if r.get('adjusted_close')]


def outcome(store, row, horizon, cache):
    interval, source = row['interval'], row['price_source']
    aggregate = interval if interval in {'1wk', '1mo'} else '1d'
    def history(ticker):
        key = (ticker, source, aggregate)
        if key not in cache:
            cache[key] = price_history(store, ticker, source, aggregate)
        return cache[key]
    if row['complete'] != 'true' or not row['adjusted_price']:
        return None, 'Incomplete candle or adjustment data unavailable'
    stock, spy = history(row['ticker']), history('SPY')
    start = row['bar_date']
    spy_start = next((i for i, r in enumerate(spy) if r.get('end_date', r['date'])[:10] == start), None)
    if spy_start is None:
        return None, 'Adjusted SPY baseline unavailable'
    target_i = spy_start+horizon
    if target_i >= len(spy):
        return None, 'Horizon not covered yet'
    target = spy[target_i]
    end = target.get('end_date', target['date'])[:10]
    from .signals import bar_complete
    if not bar_complete(target, aggregate, {}):
        return None, 'Target candle is not closed'
    end_stock = next((r for r in stock if r.get('end_date', r['date'])[:10] == end), None)
    if not end_stock:
        return None, 'Adjusted stock price on the exact target session unavailable'
    baseline = dec(row['adjusted_price'])
    spy_base, spy_end = dec(spy[spy_start]['adjusted_close']), dec(target['adjusted_close'])
    if interval in {'1m', '5m', '15m', '1h'}:
        key = ('SPY', source, interval)
        if key not in cache:
            cache[key] = price_history(store, 'SPY', source, interval)
        intraday = next((r for r in cache[key] if str(r.get('timestamp')) == row['bar']), None)
        if not intraday:
            return None, 'Adjusted SPY candle at the exact intraday baseline unavailable'
        spy_base = dec(intraday['adjusted_close'])
    if baseline is None or baseline <= 0 or spy_base is None or spy_base <= 0 or spy_end is None:
        return None, 'Positive adjusted baselines unavailable'
    stock_return = 100*(dec(end_stock['adjusted_close'])/baseline-1)
    spy_return = 100*(spy_end/spy_base-1)
    trim = row['action'] == 'Consider trim'
    directional = row['action'] in {'Consider trim', 'Hold', 'Consider adding'}
    return {'ticker_return_pct': stock_return, 'spy_return_pct': spy_return, 'end': end,
            'excess_pct': stock_return-spy_return,
            'action_vs_doing_nothing_pct': -stock_return if trim else stock_return if directional else None,
            'action_vs_spy_pct': spy_return-stock_return if trim else stock_return-spy_return if directional else None}, None


def scorecard(store, ticker=None, interval=None, config_hash=None):
    readings = [r for r in store.rows('signals/readings.csv') if (not ticker or r['ticker'] == ticker)
                and (not interval or r['interval'] == interval) and (not config_hash or r['config_hash'] == config_hash)]
    groups, excluded, cache = defaultdict(list), defaultdict(int), {}
    for row in readings:
        params = json.loads(row['params_json'])
        horizons = params.get('horizons', HORIZONS[row['interval']])
        for horizon in horizons:
            result, error = outcome(store, row, horizon, cache)
            if error:
                excluded[error] += 1
                continue
            modules = json.loads(row['modules_json'])
            buckets = [('action', row['action'], None if row['action'] in {'Watch', 'Review now'}
                        else -1 if row['action'] == 'Consider trim' else 1),
                       ('gauge', row['label'], 1 if row['label'] == 'Strong trend' else -1 if row['label'] == 'Weak trend' else None)]
            buckets += [('indicator', name+': '+('positive' if dec(m['score']) > 0 else 'negative' if dec(m['score']) < 0 else 'neutral'),
                         1 if dec(m['score']) > 0 else -1 if dec(m['score']) < 0 else None)
                        for name, m in modules.items() if m.get('score') is not None]
            buckets += [('indicator', name+': context', None) for name, m in modules.items()
                        if m.get('available') and m.get('group') is None]
            for kind, label, direction in buckets:
                key = (row['ticker'], row['interval'], row['config_hash'], horizon, kind, label, direction)
                groups[key].append({**result, 'start': row['bar_date'], 'bar': row['bar']})
    records = []
    for (symbol, scale, settings, horizon, kind, label, direction), results in sorted(groups.items(), key=lambda pair: str(pair[0])):
        n = len(results)
        avg = mean([r['excess_pct'] for r in results])
        hit = Decimal(sum(direction*r['excess_pct'] > 0 for r in results))/n*100 if direction else None
        ordered = sorted(results, key=lambda r: (r['start'], r['bar']))
        overlap = any(a['end'] > b['start'] or a['start'] == b['start'] for a, b in zip(ordered, ordered[1:]))
        records.append({'ticker': symbol, 'interval': scale, 'config_hash': settings, 'horizon': horizon,
                        'unit': 'weeks' if scale == '1wk' else 'months' if scale == '1mo' else 'trading sessions',
                        'kind': kind, 'label': label, 'samples': n, 'average_return_pct': mean([r['ticker_return_pct'] for r in results]),
                        'average_vs_spy_pct': avg, 'hit_rate_pct': hit, 'direction': direction,
                        'average_vs_doing_nothing_pct': mean([r['action_vs_doing_nothing_pct'] for r in results]) if kind == 'action' else None,
                        'average_action_vs_spy_pct': mean([r['action_vs_spy_pct'] for r in results]) if kind == 'action' else None,
                        'overlapping_windows': overlap, 'too_few': n < 30,
                        'no_edge': bool(n >= 30 and direction and direction*avg <= 0),
                        'interpretation': 'Too few to trust' if n < 30 else 'No positive average edge versus SPY' if direction and direction*avg <= 0
                                          else 'Historical observations; overlapping windows are not independent'})
    return {'records': records, 'readings': len(readings), 'excluded': dict(excluded),
            'methodology': ['Only readings saved prospectively from closed candles are scored; no backfilled indicator signals.',
                            'Each interval, parameter set and price source has a separate track record. Missing adjustments are excluded.',
                            'Horizon targets use actual cached SPY trading sessions; the stock must have the exact target date.',
                            'Action outcomes are hypothetical per dollar: trim = cash versus keeping shares; hold/add = shares versus cash. Fees, taxes and cash interest excluded.',
                            'Watch and Review now are prompts to investigate, without a directional hit rate.',
                            'A hit means outperformance for positive readings and underperformance for negative readings. Neutral readings have no hit rate.',
                            'Under 30 outcomes is too few to trust. Overlapping forward windows are flagged, not counted as independent evidence.']}
