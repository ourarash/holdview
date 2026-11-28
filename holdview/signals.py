"""Directional trend readings and immutable observations, not trade predictions."""
import copy
import json
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from .indicators import compute, catalog, MODULES
from .indicators.core import dec, sign, mean, clamp
from .signal_config import config
from .store import digest, now

GROUPS = ('trend', 'momentum', 'stretch', 'drawdown')
DIRECTIONAL = ('trend', 'momentum', 'drawdown')
SCORE_FORMULAS = {
    'sma': 'Mean of price placement (mean signs of close minus each SMA) and sign(fast SMA minus slow SMA).',
    'macd': 'Sign of MACD minus its signal line: -1, 0 or +1.',
    'roc': 'Mean of the signs of short and long rate of change.',
    'rsi': 'At/below the configured low threshold: +1; at/above the high threshold: -1; otherwise 0.',
    'bollinger': 'Close below the lower band: +1; above the upper band: -1; otherwise 0.',
    'drawdown': 'Clamp 1 + 2 × drawdown% / configured deep-drawdown threshold to -1…+1.',
}


def exact_json(value):
    return json.dumps(value, default=str, sort_keys=True, separators=(',', ':'))


def module_score(name, row, settings, parameters=None):
    def values(*keys):
        return all(row.get(k) is not None for k in keys)
    if name == 'sma' and values('close', 'sma50', 'sma200'):
        c, fast, slow = (dec(row[k]) for k in ('close', 'sma50', 'sma200'))
        placement = mean([sign(c-fast), sign(c-slow)])
        return mean([placement, sign(fast-slow)])
    if name == 'macd' and values('macd_hist'):
        return sign(row['macd_hist'])
    if name == 'roc' and values('roc_short', 'roc_long'):
        return mean([sign(row['roc_short']), sign(row['roc_long'])])
    if name == 'rsi' and values('rsi'):
        return Decimal(1) if row['rsi'] <= dec(settings['rsi_low']) else Decimal(-1) if row['rsi'] >= dec(settings['rsi_high']) else Decimal(0)
    if name == 'bollinger' and values('close', 'bb_lower', 'bb_upper'):
        c = dec(row['close'])
        return Decimal(1) if c < row['bb_lower'] else Decimal(-1) if c > row['bb_upper'] else Decimal(0)
    if name == 'drawdown' and values('drawdown_pct'):
        return clamp(1 + 2*row['drawdown_pct']/dec(settings['deep_drawdown_pct']))
    module = MODULES.get(name)
    scorer = getattr(module, 'score', None)
    return scorer(row, settings, parameters or MODULES[name].SPEC['defaults']) if scorer else None


def gauge(rows, choices, *, session_open=None):
    computed = compute(rows, choices['parameters'], interval=choices['interval'], session_open=session_open)
    latest = computed[-1] if computed else {}
    modules = {}
    grouped = {group: [] for group in GROUPS}
    specs = catalog(choices['parameters'])
    for name in choices['enabled']:
        spec = specs[name]
        value = module_score(name, latest, choices['thresholds'], choices['parameters'][name])
        modules[name] = {**spec, 'score': value, 'values': {'close': latest.get('close'), **{k: latest.get(k) for k in spec['fields']}},
                         'score_formula': SCORE_FORMULAS.get(name) or spec.get('score_formula'), 'thresholds': choices['thresholds'],
                         'available': bool(latest) and len(rows) >= spec['minimum_history']
                                      and (value is not None if spec['group'] else
                                           all(latest.get(k) is not None for k in spec['fields']))}
        if spec['group'] and value is not None:
            grouped[spec['group']].append(value)
    inputs = [{'name': group.title(), 'key': group, 'score': mean(grouped[group]),
               'modules': [name for name, module in modules.items() if module['group'] == group],
               'directional': group in DIRECTIONAL} for group in GROUPS]
    usable = [i for i in inputs if i['directional'] and i['score'] is not None and dec(choices['weights'][i['key']]) > 0]
    weight = sum((dec(choices['weights'][i['key']]) for i in usable), Decimal(0))
    score = sum((i['score']*dec(choices['weights'][i['key']]) for i in usable), Decimal(0))/weight if len(usable) >= 2 and weight else None
    label = ('Not enough history' if score is None else 'Strong trend' if score >= dec(choices['thresholds']['strong'])
             else 'Weak trend' if score <= dec(choices['thresholds']['weak']) else 'Mixed trend')
    stretch = next(i['score'] for i in inputs if i['key'] == 'stretch')
    return {'score': score, 'label': label, 'inputs': inputs, 'modules': modules, 'available': len(usable),
            'total': 3, 'all_available': sum(i['score'] is not None for i in inputs), 'all_total': 4,
            'stretch_label': 'Unavailable' if stretch is None else 'Oversold' if stretch > 0 else 'Overbought' if stretch < 0 else 'Within recent range',
            'formula': 'Weighted mean of available Trend, Momentum and Drawdown groups. Each group averages its enabled available modules. '
                       'Stretch is a separate mean-reversion companion and never moves this directional needle.',
            'latest': latest, 'rows': computed}


def bar_complete(row, interval, metadata, current=None):
    if not row:
        return False
    current = current or datetime.now(timezone.utc)
    zone = ZoneInfo(metadata.get('timezone') or 'UTC')
    day = current.astimezone(zone).date()
    date_text = row['date'][:10]
    if interval in {'1m', '5m', '15m', '1h'}:
        seconds = {'1m': 60, '5m': 300, '15m': 900, '1h': 3600}[interval]
        return bool(row.get('timestamp')) and int(row['timestamp'])+seconds <= current.timestamp()
    if interval == '1wk':
        bar = datetime.fromisoformat(date_text).date()
        return bar-timedelta(days=bar.weekday()) < day-timedelta(days=day.weekday())
    if interval == '1mo':
        return date_text[:7] < day.isoformat()[:7]
    if date_text < day.isoformat():
        return True
    end = metadata.get('regular_end')
    return bool(date_text == day.isoformat() and end and int(end) <= current.timestamp()
                and datetime.fromtimestamp(int(end), zone).date() == day)


def reading(store, ticker, *, interval=None, source=None, portfolio=None, log_source='on_demand', log=True,
            include_rows=True, parameters_override=None):
    from .market import prices_for_chart, price_cache_base
    from .price_cache import active_base
    from .portfolio import portfolio as portfolio_view
    from .actions import action_for
    choices = config(store, ticker, interval, source)
    if parameters_override:
        from .indicators import parameters
        choices['parameters'] = parameters({name: {**p, **parameters_override.get(name, {})}
                                            for name, p in choices['parameters'].items()})
    interval, source = choices['interval'], choices['source']
    if interval in {'1m', '5m', '15m', '1h'}:
        if source not in {'', 'yahoo'}:
            raise ValueError('This needs Yahoo Finance for minute or hourly candles')
        source = choices['source'] = 'yahoo'
    data = prices_for_chart(store, ticker, source, interval)
    metadata = next(iter(data['source']), {})
    session_open = (datetime.fromtimestamp(int(metadata['regular_start']), ZoneInfo(metadata['timezone'])).strftime('%H:%M:%S')
                    if metadata.get('regular_start') and metadata.get('timezone') else None)
    all_rows = data['rows']
    rows = [r for r in all_rows if bar_complete(r, interval, metadata)]
    p = portfolio if portfolio is not None else portfolio_view(store, raw=True)
    settings = p['settings']
    rules = {k: format(dec(settings[k]).normalize(), 'f')
             for k in ('position_cap_pct', 'stock_sector_cap_pct', 'tax_long_term_notice_days')}
    base = price_cache_base(ticker, source, interval) if source else active_base(store, ticker)
    if source == 'local' and not store.path(base + '.csv').exists():
        base = f'prices/{ticker}'
    canonical = base.split('/')[2] if base.startswith('prices/cache/') else (
        metadata.get('source') if metadata.get('source') in {'yahoo', 'tiingo', 'fmp'} else
        'local' if store.path(f'prices/cache/local/{ticker}.csv').exists() else 'legacy')
    params = {**choices, 'source': canonical, 'rules': rules, 'version': 2}
    config_hash = digest(exact_json(params))
    cached_path = store.path(base + '.csv')
    stat = cached_path.stat() if cached_path.exists() else None
    cache_key = (ticker, interval, config_hash, session_open, len(rows), (stat.st_mtime_ns, stat.st_size) if stat else None)
    cache = getattr(store, '_signal_cache', {})
    if cache_key not in cache:
        value = gauge(rows, choices, session_open=session_open)
        chart_rows = value.pop('rows')
        if len(all_rows) != len(rows):
            chart_rows = compute(all_rows, choices['parameters'], interval=interval, session_open=session_open)
        cache[cache_key] = (value, chart_rows)
        if len(cache) > 200:
            cache = {cache_key: cache[cache_key]}
        store._signal_cache = cache
    result = copy.deepcopy(cache[cache_key][0])
    if include_rows:
        result['rows'] = copy.deepcopy(cache[cache_key][1])
        from .chart_details import distances, cost_lines, technical_events
        result['distances'] = distances(result['rows'])
        result['cost_lines'] = cost_lines(p, ticker)
        result['chart_events'] = technical_events([r for r in result['rows'] if bar_complete(r, interval, metadata)], choices['thresholds'])
    result['live_bars_excluded'] = len(all_rows)-len(rows)
    result['catalog'] = catalog(choices['parameters'])
    latest = result['latest']
    result.update(ticker=ticker, interval=interval, source=metadata.get('source') or source or 'local',
                  price_source='' if canonical == 'legacy' else canonical,
                  metadata=metadata, adjusted=data['adjusted'], adjustment_note=data['chart_note'],
                  created=now(), config_hash=config_hash, params=params,
                  bar=str(latest.get('timestamp') or latest.get('date') or ''),
                  bar_date=latest.get('end_date', latest.get('date', ''))[:10],
                  bar_time=latest.get('date', ''),
                  complete=bar_complete(latest, interval, metadata))
    result['action'] = action_for(store, ticker, p, result)
    result['evidence_hash'] = digest(exact_json({k: result[k] for k in ('ticker', 'interval', 'bar', 'config_hash', 'score', 'inputs', 'modules')} )
                                     + exact_json({k: v for k, v in result['action'].items() if k != 'created'}))
    if log and result['bar']:
        append_reading(store, result, log_source)
    return result


def append_reading(store, result, source):
    if source not in {'batch', 'on_demand'}:
        raise ValueError('This needs batch or on_demand reading provenance')
    row = {'ticker': result['ticker'], 'interval': result['interval'], 'bar': result['bar'],
           'config_hash': result['config_hash'], 'params_json': exact_json(result['params']),
           'created': result['created'], 'bar_date': result['bar_date'], 'source': source,
           'price_source': result['price_source'], 'complete': str(result['complete']).lower(),
           'adjusted_price': str(result['latest'].get('adjusted_close') or '') if result['adjusted'] else '',
           'score': str(result['score']) if result['score'] is not None else '',
           'label': result['label'], 'inputs_json': exact_json(result['inputs']),
           'modules_json': exact_json(result['modules']), 'action': result['action']['label'],
           'chips_json': exact_json(result['action']['chips'])}
    key_fields = ('ticker', 'interval', 'bar', 'config_hash')
    key = tuple(row[k] for k in key_fields)
    with store.lock:
        keys = {tuple(r[k] for k in key_fields) for r in store.rows('signals/readings.csv')}
        # The first observation is immutable even if a live candle changes later.
        if key not in keys:
            store.append('signals/readings.csv', row)
            return True
    return False


def summaries(store, p):
    result = {}
    for row in p['queue']:
        ticker = row['ticker']
        try:
            value = reading(store, ticker, portfolio=p, include_rows=False)
            result[ticker] = {k: v for k, v in value.items() if k not in {'rows', 'latest'}}
        except ValueError as exc:
            result[ticker] = {'ticker': ticker, 'score': None, 'label': 'Unavailable', 'error': str(exc)}
    return result
