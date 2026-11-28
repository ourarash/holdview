"""Validate assistant-prepared source figures and calculate chart geometry exactly."""
from datetime import date
from decimal import Decimal, InvalidOperation

from .store import digest


def figure_facts(value):
    """Layout percentages are display geometry, never research statistics."""
    if isinstance(value, dict):
        return {key: figure_facts(item) for key, item in value.items()
                if key not in {'width', 'benchmark_width', 'price_width', 'estimate_height', 'reported_height', 'maximum'}}
    if isinstance(value, list):
        return [figure_facts(item) for item in value]
    return value


def prepared_figures(store, figures):
    if not figures:
        return {}
    if not isinstance(figures, dict) or set(figures) - {'risks', 'beta', 'valuations', 'earnings', 'revenue_mix', 'technical'}:
        raise ValueError('this needs recognized research figure sections')

    def required(row, *keys):
        if not isinstance(row, dict):
            raise ValueError('this needs a source figure record')
        for key in keys:
            if row.get(key) in (None, ''):
                raise ValueError(f'this needs {key} for the source figure')

    def dated(row):
        required(row, 'date')
        date.fromisoformat(row['date'])
        return dict(row)

    def number(value):
        if value is None or isinstance(value, (float, bool)):
            raise ValueError('this needs an exact decimal string for the source figure')
        try:
            result = Decimal(value)
        except (InvalidOperation, TypeError, ValueError):
            raise ValueError('this needs a decimal figure from the source') from None
        if not result.is_finite():
            raise ValueError('this needs a finite source figure')
        return result

    def width(value, maximum):
        return str(number(value) / maximum * 100) if maximum > 0 and number(value) >= 0 else None

    result = {}
    risks = []
    for row in figures.get('risks', []):
        required(row, 'provider', 'label', 'value', 'path', 'hash', 'page', 'explanation')
        item = dated(row)
        if not isinstance(row['page'], int) or isinstance(row['page'], bool) or row['page'] < 1:
            raise ValueError('this needs the original PDF page number for the risk rating')
        if not row['path'].startswith('research/') or not row['path'].lower().endswith('.pdf'):
            raise ValueError('this needs the original research PDF for the risk rating')
        target = store.path(row['path'])
        item['available'] = target.is_file() and digest(target.read_bytes()) == row['hash']
        if row.get('scale') and row['value'] not in row['scale']:
            raise ValueError('this needs the rating category from the source scale')
        risks.append(item)
    result['risks'] = risks
    if figures.get('beta'):
        item = dated(figures['beta'])
        required(item, 'value', 'benchmark', 'period')
        maximum = max(number(item['value']), number(item['benchmark']))
        item.update(width=width(item['value'], maximum), benchmark_width=width(item['benchmark'], maximum))
        result['beta'] = item
    if figures.get('valuations'):
        item = dated(figures['valuations'])
        required(item, 'price', 'items')
        for row in item['items']:
            required(row, 'provider', 'rating', 'value', 'measure', 'date_note')
            if number(row['value']) < 0:
                raise ValueError('this needs a nonnegative analyst valuation')
        if number(item['price']) < 0:
            raise ValueError('this needs a nonnegative quoted price')
        maximum = max([number(item['price'])] + [number(row['value']) for row in item['items']])
        result['valuations'] = {**item, 'maximum': str(maximum), 'price_width': width(item['price'], maximum),
                                'items': [{**row, 'width': width(row['value'], maximum)} for row in item['items']]}
    if figures.get('earnings'):
        item = dated(figures['earnings'])
        required(item, 'estimate', 'reported', 'definition')
        maximum = max(number(item['estimate']), number(item['reported']))
        if min(number(item['estimate']), number(item['reported'])) < 0:
            maximum = Decimal(0)  # Show signed figures as text, rather than misleading positive bars.
        result['earnings'] = {**item, 'estimate_height': width(item['estimate'], maximum), 'reported_height': width(item['reported'], maximum)}
    if figures.get('revenue_mix'):
        item = dated(figures['revenue_mix'])
        required(item, 'items')
        for row in item['items']:
            required(row, 'label', 'value')
            if number(row['value']) < 0:
                raise ValueError('this needs nonnegative source revenue percentages')
        if sum((number(row['value']) for row in item['items']), Decimal(0)) != 100:
            raise ValueError('this needs source revenue percentages totaling exactly 100')
        result['revenue_mix'] = item
    if figures.get('technical'):
        item = dated(figures['technical'])
        required(item, 'provider', 'items')
        for row in item['items']:
            required(row, 'period', 'view')
        result['technical'] = item
    return result
