"""What sales growth does today's price assume? A reverse discounted-cash-flow check.

Forward valuation guesses growth to get a price. This starts from the price and solves for the growth that
justifies it, so there is no forecast here. The approach follows the reverse-DCF idea in
rollingSirius/equity-research-skill (MIT); the code is Holdview's own.
"""
from datetime import date

from .fundamentals import _parse_iso_date, load_fundamentals_record

YEARS = 10
RETURNS = (0.08, 0.09, 0.10)
CENTRAL = 0.09
LATER_GROWTH = 0.03
MAX_GROWTH = 0.50
MIN_GROWTH = -0.50


def value_at(growth, sales, margin, required_return, later_growth=LATER_GROWTH, years=YEARS):
    """Today's worth of the cash a business produces if sales grow at `growth`, then slow to `later_growth`."""
    total = 0.0
    for year in range(1, years + 1):
        cash = sales * (1 + growth) ** year * margin
        total += cash / (1 + required_return) ** year
    return total + cash * (1 + later_growth) / (required_return - later_growth) / (1 + required_return) ** years


def required_growth(target, sales, margin, required_return):
    """Yearly sales growth (a fraction) that makes the business worth `target`; None when no growth rate can."""
    if target <= 0 or sales <= 0 or margin <= 0:
        return None
    low, high = MIN_GROWTH, MAX_GROWTH
    if value_at(high, sales, margin, required_return) < target:
        return float('inf')
    if value_at(low, sales, margin, required_return) > target:
        return low
    for _ in range(60):
        middle = (low + high) / 2
        if value_at(middle, sales, margin, required_return) < target:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def _pct(value):
    return f'{value:.0f}%' if abs(value) >= 10 else f'{value:.1f}%'


def _money(value):
    return f'{"−" if value < 0 else ""}${abs(value):.2f}'


def summarize(rows, past, past_years, *, spending_up=False):
    """The conclusion in words: how the growth this price needs compares with what the company has delivered.

    It describes how much the price asks for. It never says buy, sell or fairly valued.
    """
    if past is None:
        return None
    by = {r['case']: r for r in rows}
    need = {k: r['growth_needed_pct'][f'{CENTRAL:.0%}'] for k, r in by.items()}
    kept = {k: r['cash_per_100_sales'] for k, r in by.items()}
    # Within two points of past growth counts as keeping pace.
    met = {k: isinstance(v, float) and v <= past + 2 for k, v in need.items()}
    goal = f'To earn {CENTRAL:.0%} a year at this price'
    record = f'Sales grew {_pct(past)} a year over the past {past_years} fiscal years'

    def growth(case):
        value = need[case]
        if value is None:
            return 'no sales growth would be enough, because the business is spending more cash than it brings in'
        if value == 'over_50':
            return 'sales would need to grow more than 50% a year'
        return f'sales would need to grow about {_pct(value)} a year' if value > 0 else 'sales would not need to grow at all'

    # Matching a fast past is still a lot to ask for ten years running.
    very_fast = ' Few companies keep growing that fast for that long.'
    if met['today']:
        easy = need['today'] <= past - 3
        title = 'This price asks for less growth than the company has been delivering.' if easy else \
            'This price asks the company to keep up its past growth.'
        if need['today'] > 20:
            title = f'This price asks the company to keep growing very fast for {YEARS} years.'
        text = f'{goal}, {growth("today")} for {YEARS} years, with cash flow staying as it is today. {record}.'
        if need['today'] > 20:
            text += very_fast
        elif past > 25:
            text += ' Growth that fast rarely lasts, so past growth is a weak guide here.'
        if not met['average']:
            text += f' It also relies on today’s cash flow, which is better than usual: at its recent average, {growth("average")}.'
        watch = f'Sales growth. The price is harder to justify if it settles below {_pct(max(need["today"], 0))} a year.'
    elif met['average'] or met['best']:
        case = 'average' if met['average'] else 'best'
        where = 'its recent average' if case == 'average' else 'its best recent year'
        title = f'This price holds up only if cash flow returns to {where}.'
        cause = ', mainly because it is spending more on equipment and buildings' if spending_up else ''
        now = f'the company keeps {_money(kept["today"])} of every $100 in sales' if kept['today'] >= 0 else \
            f'the company spends {_money(-kept["today"])} more than it brings in for every $100 of sales'
        text = (f'{goal}, {growth(case)} for {YEARS} years, and cash flow would need to recover. The sales growth has a precedent: '
                f'{record[0].lower() + record[1:]}. The cash flow is the problem: {now}, '
                f'compared with keeping {_money(kept[case])} in {where}{cause}. If that does not change, {growth("today")}.')
        if need[case] > 20:
            text += very_fast
        watch = (f'Cash kept per $100 of sales. Moving from {_money(kept["today"])} toward {_money(kept[case])} supports the price. '
                 'Staying where it is does not.')
    else:
        title = 'This price asks for more growth than the company has been delivering.'
        text = f'{goal}, {growth("best")} for {YEARS} years, even if cash flow matches its best recent year. {record}.'
        watch = 'Sales growth and cash kept per $100 of sales. At least one has to improve and stay there. Otherwise, expect less than ' \
                f'{CENTRAL:.0%} a year on these assumptions.'
    return {'title': title, 'text': text, 'watch': watch}


def _same_day(metric, day):
    return isinstance(metric, dict) and metric.get('value') is not None and metric.get('period_end') == day


def _shares(record):
    options = [m for m in ((record.get(k) or {}).get('diluted_shares_latest') for k in ('metrics', 'annual_metrics'))
               if isinstance(m, dict) and m.get('value')]
    return max(options, key=lambda m: str(m.get('period_end') or ''), default=None)


def expectations(store, ticker, *, price=None, price_date=None, record=None):
    """Return the check, a plain reason it cannot be done, or None when this is not an SEC-reporting company."""
    record = record or load_fundamentals_record(store, ticker)
    metrics, flow = record.get('metrics') or {}, record.get('cash_flow')
    if (record.get('sources') or {}).get('sec_xbrl') is None or not isinstance(metrics.get('revenue_latest'), dict):
        return None

    def cannot(reason):
        return {'ticker': record['ticker'], 'available': False, 'reason': reason}

    sic = next((str(r.get('sic') or '') for r in store.rows('sectors.csv') if r.get('ticker') == record['ticker']), '')
    if sic.isdigit() and 6000 <= int(sic) <= 6799:
        return cannot('Banks, insurers and property companies need a different method, because their cash flow includes customer deposits or property deals.')
    if flow is None:
        return {**cannot('Its cash flow figures have not been downloaded from the SEC yet.'), 'needs_refresh': True}
    latest, years = flow.get('latest') or {}, (flow.get('years') or [])[-5:]
    if not latest or len(years) < 3:
        return cannot('The SEC data has no matching sales, operating cash flow and capital spending for the latest year and at least three past years.')
    if price is None:
        from .quotes import latest_quote
        quote = latest_quote(store, record['ticker']) or {}
        price, price_date = quote.get('price'), quote.get('as_of')
    try:
        price = float(price)
    except (TypeError, ValueError):
        return cannot('There is no saved share price.')
    shares, cash = _shares(record), metrics.get('cash_latest')
    if price <= 0 or not shares or not isinstance(cash, dict) or cash.get('value') is None:
        return cannot('The SEC data is missing the share count or cash balance.')
    day = cash['period_end']
    ends = [_parse_iso_date(d) for d in (day, latest['period_end'], shares.get('period_end'))]
    if None in ends or (max(ends) - min(ends)).days > 100:
        return cannot('The latest share count, cash balance and cash flow come from different periods.')
    notes = []
    if _same_day(metrics.get('total_debt_latest'), day):
        debt = metrics['total_debt_latest']['value']
    elif _same_day(metrics.get('long_term_debt_latest'), day):
        debt = metrics['long_term_debt_latest']['value']
        notes.append('Only long-term debt was found; any debt due within a year is not included.')
    else:
        return cannot('The SEC data has no debt figure for the latest quarter in a form Holdview can read, and guessing could badly skew the answer.')
    investments = sum(r['value'] for r in flow.get('investments') or [] if r.get('period_end') == day)
    if not investments:
        notes.append('No separate investments were found, so only cash is counted.')
    market_value = price * shares['value']
    reported = metrics.get('market_cap_m')
    if isinstance(reported, dict) and reported.get('value'):
        ratio = market_value / (float(reported['value']) * 1e6)
        if not 0.67 < ratio < 1.5:
            return cannot('Price times share count does not match the reported market value, which can happen after a stock split.')
    target = market_value + debt - cash['value'] - investments

    def margin(row):
        return (row['operating_cash_flow'] - row['capital_spending']) / row['revenue']

    best = max(years, key=margin)
    average = sum(r['operating_cash_flow'] - r['capital_spending'] for r in years) / sum(r['revenue'] for r in years)
    cases = [('today', 'Cash flow stays as it is today', margin(latest)),
             ('average', f'Returns to its {len(years)}-year average', average),
             ('best', f'Returns to its best year ({best["period_end"][:4]})', margin(best))]
    rows = []
    for key, label, share in cases:
        growth = {}
        for rate in RETURNS:
            found = required_growth(target, latest['revenue'], share, rate)
            growth[f'{rate:.0%}'] = None if found is None else 'over_50' if found == float('inf') else round(found * 100, 1)
        rows.append({'case': key, 'label': label, 'cash_per_100_sales': round(share * 100, 1), 'growth_needed_pct': growth})
    if target <= 0:
        return cannot('Its cash and investments are worth more than its shares and debt, so the price assumes no growth.')
    span = (date.fromisoformat(years[-1]['period_end']) - date.fromisoformat(years[0]['period_end'])).days / 365.25
    past = (years[-1]['revenue'] / years[0]['revenue']) ** (1 / span) - 1 if years[0]['revenue'] > 0 and span > 0 else None
    recent = metrics.get('revenue_yoy_pct')
    usual_spending = sum(r['capital_spending'] for r in years) / sum(r['revenue'] for r in years)
    extra_spending = latest['capital_spending'] / latest['revenue'] - usual_spending
    spending_up = extra_spending > 0 and extra_spending > (average - margin(latest)) / 2
    return {
        'ticker': record['ticker'], 'available': True, 'price': price, 'price_date': price_date,
        'years': YEARS, 'central_return': f'{CENTRAL:.0%}', 'later_growth_pct': LATER_GROWTH * 100, 'rows': rows,
        'summary': summarize(rows, None if past is None else round(past * 100, 1), round(span), spending_up=spending_up),
        'past_growth_pct': None if past is None else round(past * 100, 1), 'past_years': round(span),
        'latest_quarter_growth_pct': recent.get('value') if isinstance(recent, dict) else None,
        'inputs': {'market_value': market_value, 'debt': debt, 'cash': cash['value'], 'investments': investments,
                   'balance_date': day, 'sales': latest['revenue'], 'operating_cash_flow': latest['operating_cash_flow'],
                   'capital_spending': latest['capital_spending'], 'stock_pay': latest.get('stock_pay'), 'period_end': latest['period_end']},
        'notes': notes,
    }


def for_agents(result):
    """Compact form for briefs and reviews."""
    if not result or not result.get('available'):
        return None
    keep = ('price', 'price_date', 'years', 'central_return', 'later_growth_pct', 'rows', 'past_growth_pct', 'past_years',
            'latest_quarter_growth_pct', 'inputs', 'notes')
    return {**{k: result[k] for k in keep},
            'how_to_use': ('Calculated by Holdview from SEC figures; do not recompute it. It gives the yearly sales growth for 10 years that '
                           'would justify the price at 8%, 9% and 10% required returns. It is not a forecast or a price target. When you discuss '
                           'valuation, compare the growth needed with past growth, name the cash-flow case you find most realistic and why, and '
                           'state that stock pay is not subtracted.')}
