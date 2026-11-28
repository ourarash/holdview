"""Explicit per-ticker, per-interval signal choices; never self-tuned."""
import copy
import json

from .indicators import parameters, MODULES, DEFAULT_ENABLED
from .indicators.core import dec

INTERVALS = ('1m', '5m', '15m', '1h', '1d', '1wk', '1mo')
LOOKBACKS = {'1m': (390, 1950), '5m': (78, 390), '15m': (26, 130), '1h': (7, 35),
             '1d': (63, 252), '1wk': (13, 52), '1mo': (3, 12)}
HORIZONS = {'1m': [1, 2], '5m': [1, 3], '15m': [1, 4], '1h': [1, 5, 20],
            '1d': [5, 20, 60], '1wk': [4, 13, 26], '1mo': [1, 3, 6]}


def defaults(interval='1d'):
    if interval not in INTERVALS:
        raise ValueError('This needs a supported candle interval')
    short, long = LOOKBACKS[interval]
    return {'interval': interval, 'source': '', 'parameters': parameters({'roc': {'short': short, 'long': long}, 'drawdown': {'period': long}}),
            'enabled': sorted(DEFAULT_ENABLED), 'weights': {'trend': '1', 'momentum': '1', 'drawdown': '1'},
            'thresholds': {'rsi_low': '30', 'rsi_high': '70', 'deep_drawdown_pct': '30', 'strong': '0.5', 'weak': '-0.5'},
            'horizons': HORIZONS[interval], 'notices': False}


def preferences(store):
    path = store.path('signals/preferences.json')
    return json.loads(path.read_text()) if path.exists() else {'tickers': {}}


def config(store, ticker, interval=None, source=None):
    choice = preferences(store).get('tickers', {}).get(ticker, {})
    interval = interval or choice.get('interval', '1d')
    result = copy.deepcopy(defaults(interval))
    result.update(choice.get('intervals', {}).get(interval, {}))
    result['parameters'] = parameters(result['parameters'])
    result.update(interval=interval, source=source if source is not None else choice.get('source', ''))
    return result


def save_config(store, ticker, data):
    from .market import price_cache_base
    price_cache_base(ticker)
    allowed = {'interval', 'source', 'parameters', 'enabled', 'weights', 'thresholds', 'horizons', 'notices'}
    if not isinstance(data, dict) or set(data) - allowed:
        raise ValueError('This needs known signal settings')
    current = config(store, ticker, data.get('interval'))
    source = data.get('source', current['source'])
    if source not in {'', 'local', 'yahoo', 'tiingo', 'fmp'}:
        raise ValueError('This needs an available price source')
    result = {**current, **data, 'source': source}
    supplied = data.get('parameters', {})
    parameters(supplied)  # Reject unknown names/keys before merging existing choices.
    result['parameters'] = parameters({name: {**p, **supplied.get(name, {})}
                                       for name, p in current['parameters'].items()})
    enabled = result['enabled']
    if not isinstance(enabled, list) or len(set(enabled)) != len(enabled) or set(enabled)-set(MODULES):
        raise ValueError('This needs known indicator modules without duplicates')
    result['enabled'] = sorted(enabled)
    for group in ('weights', 'thresholds'):
        expected = set(defaults(result['interval'])[group])
        values = result[group]
        if not isinstance(values, dict) or set(values) != expected:
            raise ValueError('This needs all ' + group + ' settings')
        result[group] = {k: format(dec(v).normalize(), 'f') for k, v in values.items() if dec(v) is not None}
        if set(result[group]) != expected:
            raise ValueError('This needs numeric ' + group)
    if any(not 0 <= dec(v) <= 10 for v in result['weights'].values()) or not any(dec(v) > 0 for v in result['weights'].values()):
        raise ValueError('Group weights need values from 0 to 10, with at least one enabled')
    t = {k: dec(v) for k, v in result['thresholds'].items()}
    if not (0 <= t['rsi_low'] < t['rsi_high'] <= 100 and 0 < t['deep_drawdown_pct'] <= 100
            and -1 <= t['weak'] < t['strong'] <= 1):
        raise ValueError('This needs ordered RSI/score thresholds and a drawdown threshold above 0%')
    horizons = result['horizons']
    if (not isinstance(horizons, list) or not 1 <= len(horizons) <= 5
            or any(type(n) is not int or not 1 <= n <= 1000 for n in horizons) or len(set(horizons)) != len(horizons)):
        raise ValueError('This needs one to five distinct whole-number scoring horizons from 1 to 1000')
    if type(result['notices']) is not bool:
        raise ValueError('This needs notices on or off')
    with store.lock:
        saved = preferences(store)
        choice = saved.setdefault('tickers', {}).setdefault(ticker, {})
        choice.update(interval=result['interval'], source=source)
        choice.setdefault('intervals', {})[result['interval']] = {k: v for k, v in result.items() if k not in {'interval', 'source'}}
        store.write('signals/preferences.json', json.dumps(saved, indent=2))
    return result
