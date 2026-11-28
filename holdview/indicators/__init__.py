"""Pure Decimal indicators shared by charts, signals and frozen agent facts."""
from . import sma, rsi, bollinger, macd, roc, drawdown
from .core import dec

MODULES = {module.__name__.rsplit('.', 1)[-1]: module
           for module in (sma, rsi, bollinger, macd, roc, drawdown)}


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
            fractional = key == 'multiplier'
            if numeric is None or (not 0 < numeric <= 10 if fractional
                                   else numeric != int(numeric) or not 2 <= numeric <= 2000):
                raise ValueError('This needs whole indicator periods from 2 to 2000; multipliers from 0 to 10')
            p[key] = format(numeric.normalize(), 'f') if fractional else int(numeric)
        if name in {'sma', 'macd'} and p['fast'] >= p['slow']:
            raise ValueError(name.upper() + ' fast period must be shorter than its slow period')
        if name == 'roc' and p['short'] >= p['long']:
            raise ValueError('ROC short period must be shorter than its long period')
        result[name] = p
    return result


def compute(rows, values=None, *, interval='1d'):
    params = parameters(values)
    output = [dict(row) for row in rows]
    for name, module in MODULES.items():
        for target, calculated in zip(output, module.compute(rows, params[name], interval=interval)):
            target.update(calculated)
    return output


def catalog(values=None):
    params = parameters(values)
    return {name: {**module.SPEC, 'parameters': params[name], 'minimum_history': module.minimum(params[name])}
            for name, module in MODULES.items()}
