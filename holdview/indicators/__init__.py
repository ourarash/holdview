"""Pure Decimal indicators shared by charts, signals and frozen agent facts."""
from . import sma, rsi, bollinger, macd, roc, drawdown, ichimoku, stochastic, atr, adx, obv, vwap, sequential
from .core import dec

MODULES = {module.__name__.rsplit('.', 1)[-1]: module
           for module in (sma, rsi, bollinger, macd, roc, drawdown, ichimoku, stochastic, atr, adx, obv, vwap, sequential)}
DEFAULT_ENABLED = ('sma', 'rsi', 'bollinger', 'macd', 'roc', 'drawdown')


def parameters(values=None):
    values = values or {}
    if not isinstance(values, dict) or set(values) - set(MODULES):
        raise ValueError('This needs known indicator names')
    result = {}
    for name, module in MODULES.items():
        supplied = values.get(name, {})
        if not isinstance(supplied, dict) or set(supplied) - set(module.SPEC['defaults']):
            raise ValueError('This needs known parameters for ' + name)
        p = {**module.SPEC['defaults'], **supplied}
        for key, value in p.items():
            numeric = dec(value)
            custom = module.SPEC.get('ranges', {}).get(key)
            lower, upper, whole = custom or (('.1', 10, False) if key == 'multiplier' else (2, 2000, True))
            if numeric is None or not dec(lower) <= numeric <= dec(upper) or (whole and numeric != int(numeric)):
                raise ValueError(f'This needs {name} {key} from {lower} to {upper}' + (' in whole bars' if whole else ''))
            p[key] = int(numeric) if whole else format(numeric.normalize(), 'f')
        if name in {'sma', 'macd'} and p['fast'] >= p['slow']:
            raise ValueError(name.upper() + ' fast period must be shorter than its slow period')
        if name == 'roc' and p['short'] >= p['long']:
            raise ValueError('ROC short period must be shorter than its long period')
        if name == 'stochastic' and dec(p['low']) >= dec(p['high']):
            raise ValueError('This needs Stochastic low below high')
        result[name] = p
    return result


def compute(rows, values=None, *, interval='1d', session_open=None):
    params = parameters(values)
    output = [dict(row) for row in rows]
    for name, module in MODULES.items():
        for target, calculated in zip(output, module.compute(rows, params[name], interval=interval, session_open=session_open)):
            target.update(calculated)
    return output


def catalog(values=None):
    params = parameters(values)
    return {name: {**module.SPEC, 'parameters': params[name], 'minimum_history': module.minimum(params[name])}
            for name, module in MODULES.items()}
