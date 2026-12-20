"""Account-specific evidence and remedies for missing or stale portfolio inputs."""
from datetime import date
from decimal import Decimal

from .balances import account_name, tax_bucket
from .portfolio import number, out


def account_readiness(account, holdings, today, confirmed):
    key = account['broker'], account['account']
    positions = [a for h in holdings for a in h['accounts'] if (a['broker'], a['account']) == key]
    lots = [lot for h in holdings for lot in h.get('lots', []) if (lot['broker'], lot['account']) == key]
    non_cash = [a for a in positions if a.get('asset_type') not in {'cash', 'money_market'}]
    checks = []
    context = dict(broker=key[0], account=key[1], account_label=account_name(account), account_type=account.get('account_type', ''))

    def check(kind, label, status, current, impact='', affected=None, priority='P1', actions=None):
        checks.append(dict(kind=kind, label=label, status=status, current=current, impact=impact,
                           affected=affected or [], priority=priority, actions=actions or []))

    def import_action(kind):
        return dict(type='import', label='Import positions' if kind == 'positions' else 'Import tax lots',
                    context={**context, 'kind': kind})

    def age_of(value):
        try:
            return (today - date.fromisoformat(str(value)[:10])).days
        except ValueError:
            return None

    as_of = account.get('as_of') or ''
    age = age_of(as_of)
    stale = age is None or age > 7
    check('positions', 'Positions', 'confirmed' if stale and confirmed else 'stale' if stale and as_of else 'missing' if stale else 'current',
          f'As of {as_of} · {age} days old' if age is not None else 'No positions date',
          ('Confirmed unchanged for this portfolio snapshot. ' if confirmed else '') + 'Trades, cash movements and corporate actions after this date may be absent.' if stale else '',
          priority='P2' if confirmed else 'P0', actions=[import_action('positions')] if stale else [])

    missing_values = [dict(ticker=a['ticker'], description=a.get('description', ''), detail='Price is missing' if a.get('price') is None else 'Broker-reported value is missing') for a in positions if a.get('value') is None]
    old_prices = [dict(ticker=a['ticker'], description=a.get('description', ''), detail=f"Price as of {a.get('price_as_of') or 'unknown'}") for a in non_cash if a.get('value') is not None and (age_of(a.get('price_as_of')) is None or age_of(a.get('price_as_of')) > 7)]
    price_affected = missing_values + old_prices
    quotes = sorted({a['ticker'] for a in positions if a.get('active_ticker') != 'false' and a.get('asset_type') not in {'cash', 'money_market'} and
                     (a.get('price') is None or any(p['ticker'] == a['ticker'] for p in old_prices))})
    price_actions = ([dict(type='prices', label='Refresh market prices', tickers=quotes)] if quotes else [])
    if any(p['ticker'] not in quotes for p in missing_values + old_prices):
        price_actions.append(import_action('positions'))
    dates = sorted({str(a.get('price_as_of') or 'unknown') for a in non_cash})
    check('values', 'Prices and values', 'missing' if missing_values else 'stale' if old_prices else 'current',
          'Prices as of ' + ', '.join(dates) if dates else 'Cash values from positions',
          'Portfolio weights cannot be measured until missing values are supplied.' if missing_values else 'Values and weights use these older prices.' if old_prices else '',
          price_affected, priority='P0' if missing_values else 'P1', actions=price_actions if price_affected else [])

    taxable = tax_bucket(account) == 'taxable'
    missing_basis = []
    for a in non_cash:
        account_lots = [l for l in lots if l['ticker'] == a['ticker']]
        details = []
        if a.get('cost_basis') is None:
            details.append('Position cost basis is missing')
        count = sum(l.get('cost_basis') is None for l in account_lots)
        if count:
            details.append(f'Cost basis missing on {count} lot(s)')
        if details:
            missing_basis.append(dict(ticker=a['ticker'], description=a.get('description', ''), detail='; '.join(details)))
    position_basis_missing = any(a.get('cost_basis') is None for a in non_cash)
    lot_basis_missing = any(l.get('cost_basis') is None for l in lots if any(a['ticker'] == l['ticker'] for a in non_cash))
    basis_actions = []
    if lot_basis_missing or (position_basis_missing and key[0] == 'Merrill'):
        basis_actions.append(import_action('lots'))
    if position_basis_missing and key[0] != 'Merrill':
        basis_actions.append(import_action('positions'))
    basis_impact = ('Position gain estimates are incomplete. ' if position_basis_missing else '') + ('Affected taxable lot suggestions need lot cost basis. ' if lot_basis_missing else '') + 'Exposure can still be measured.'
    check('basis', 'Cost basis', 'missing' if taxable and missing_basis else 'current' if taxable else 'optional',
          'Missing on the holdings below' if taxable and missing_basis else 'Available' if taxable else 'Not required for internal retirement-account trades',
          basis_impact if taxable and missing_basis else '',
          missing_basis if taxable else [], actions=basis_actions if taxable and missing_basis else [])

    lot_issues = []
    for a in non_cash:
        account_lots = [l for l in lots if l['ticker'] == a['ticker']]
        details = []
        if not account_lots and taxable:
            details.append(f"No tax lots imported; position has {a['shares']} shares")
        elif a.get('lots_match') is False:
            qty = sum((number(l['shares']) for l in account_lots), Decimal(0))
            details.append(f"Lots total {qty} shares; position has {a['shares']} shares")
        if account_lots and not a.get('lots_fresh'):
            details.append(f"Lots as of {account.get('lots_as_of') or 'unknown'}; positions as of {a.get('as_of') or as_of or 'unknown'}")
        if details:
            lot_issues.append(dict(ticker=a['ticker'], description=a.get('description', ''), detail='; '.join(details)))
    check('lots', 'Tax lots', 'missing' if any(a.get('lots_match') is None for a in non_cash) and taxable else 'mismatch' if any(a.get('lots_match') is False for a in non_cash) else 'stale' if lot_issues else 'current' if lots else 'optional',
          f"Lots as of {account.get('lots_as_of')}" if account.get('lots_as_of') else 'No tax lots imported',
          'Lot suggestions need matching share totals and the same as-of date as positions.' if lot_issues else '',
          lot_issues, actions=[import_action('lots')] if lot_issues else [])
    issues = [c for c in checks if c['status'] in {'stale', 'missing', 'mismatch', 'confirmed'}]
    reason = '; '.join((f'Positions are {age} days old' + ('; confirmed unchanged' if confirmed else '')) if c['kind'] == 'positions' and age is not None else f"{c['label']}: {c['status']}" for c in issues)
    # Retain the queue's existing baseline vocabulary: richer display evidence
    # alone must not resurface something the user has already reviewed.
    measure_issues = []
    if stale:
        measure_issues.append('stale')
    if missing_values:
        measure_issues.append('Missing position prices or values')
    if old_prices:
        measure_issues.append('Stale market prices')
    if taxable and missing_basis:
        measure_issues.append('Missing cost basis')
    if any((not a.get('lots_match') if taxable else a.get('lots_match') is False) for a in non_cash):
        measure_issues.append('Lots are missing or do not reconcile' if taxable else 'Lots do not reconcile')
    if any((not a.get('lots_fresh') if taxable else a.get('lots_match') is True and not a.get('lots_fresh')) for a in non_cash):
        measure_issues.append('Lots need refreshing')
    def names(affected):
        labels = [a.get('description') or a['ticker'] for a in affected]
        return ', '.join(labels[:4]) + (f' and {len(labels)-4} more holdings' if len(labels) > 4 else '')

    description = []
    if stale:
        if age is not None:
            day = date.fromisoformat(as_of)
            label = f"{day:%b} {day.day}, {day.year}"
            description.append(f"{account_name(account)} holdings are from {label} ({age} days old)." + (' You confirmed these holdings are unchanged.' if confirmed else ''))
        else:
            description.append('The imported positions have no as-of date, so their age is unknown.')
    if missing_values:
        description.append('Prices or values are missing for ' + names(missing_values) + '.')
    if old_prices:
        description.append('An older price is still being used for ' + names(old_prices) + '.')
    if taxable and missing_basis:
        description.append('Cost basis is missing for ' + names(missing_basis) + '.')
    if lot_issues:
        description.append('Tax lots need updating for ' + names(lot_issues) + '.')
    if stale or missing_values or old_prices:
        description.append('The account value may be out of date.')
    elif taxable and missing_basis or lot_issues:
        description.append('Some gain estimates or lot suggestions are incomplete.')
    next_step = ''
    if issues:
        imports = {action['context']['kind'] for c in issues for action in c['actions'] if action['type'] == 'import'}
        if imports:
            files = 'holdings export and matching tax-lot export for the same date' if imports == {'positions', 'lots'} else 'holdings export' if 'positions' in imports else 'tax-lot export matching the holdings date'
            next_step = f"Open {account_name(account)} in Portfolio and import a current {key[0]} {files}."
        elif any(action['type'] == 'prices' for c in issues for action in c['actions']):
            next_step = f"Open {account_name(account)} in Portfolio and refresh its market prices."
    else:
        description = ['The required account data is now available. The original data issue has cleared.']
    description_text = ' '.join(description) + ('\n\n' + next_step if next_step else '')
    return out(dict(checks=checks, description=description_text, priority=min((c['priority'] for c in issues), default='P2'),
                    state='active' if issues else 'clear', reason=reason or 'Required account data is available',
                    measures=dict(as_of=as_of, issues=measure_issues, confirmed=bool(confirmed))))
