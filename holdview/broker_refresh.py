"""What a Fidelity, Schwab, Vanguard or HSBC refresh still needs to download, worked out from what Holdview already has.

An agent following the broker-refresh skill asks for this plan before it opens a broker site, and again after each
import: positions first, then activity, then the tax lots and other files the new positions and activity call for.
Nothing here touches a broker; it only reads the workspace.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

FIDELITY_DAYS = 93  # Fidelity's custom activity range is at most 93 days per download.
HSBC_DAYS = 730  # NetXInvestor's history goes back about two years.
AWARDS = 'Equity Awards'


def _number(value):
    try:
        return Decimal(str(value))
    except Exception:
        return Decimal(0)


def _ranges(start, end, days):
    """Back-to-back ranges covering start..end, newest first, each at most `days` long."""
    out, stop = [], end
    while stop >= start:
        first = max(start, stop - timedelta(days=days - 1))
        out.append({'start': first.isoformat(), 'end': stop.isoformat()})
        stop = first - timedelta(days=1)
    return out


def refresh_plan(store, today=None, brokers=('Fidelity', 'Schwab', 'Vanguard', 'HSBC')):
    today = today or date.today()
    snapshot = store.snapshot()
    accounts = [a for a in store.rows('accounts.csv') if a['broker'] in brokers]
    positions, lots = snapshot['positions'], snapshot['lots']
    transactions = store.rows('transactions.csv')
    held_lots = defaultdict(Decimal)
    for lot in lots:
        held_lots[(lot['broker'], lot['account'], lot['ticker'])] += _number(lot['shares'])
    steps = []

    def step(broker, kind, why, account='', name='', **extra):
        steps.append({'broker': broker, 'kind': kind, 'account': account, 'account_name': name, 'why': why, **extra})

    for broker in brokers:
        mine = [a for a in accounts if a['broker'] == broker]
        if not mine:
            continue
        brokerage = [a for a in mine if a['account'] != AWARDS]
        if broker == 'Vanguard':
            _vanguard(mine, today, step)
            continue
        if broker == 'HSBC':
            _hsbc(mine, positions, held_lots, transactions, today, step)
            continue
        # Positions are the cheapest download and decide the rest, so they come first.
        for account in brokerage if broker == 'Schwab' else brokerage[:1]:
            if account.get('as_of', '') < today.isoformat():
                name = account.get('registration') or account['account']
                step(broker, 'positions', f"holdings are from {account.get('as_of') or 'an unknown date'}",
                     account=account['account'] if broker == 'Schwab' else '', name=name if broker == 'Schwab' else 'All accounts')
        # Activity: from the day after the covered period to today. Fidelity's download covers every account at once.
        throughs = [a.get('transactions_through', '') for a in brokerage]
        if broker == 'Fidelity' and brokerage:
            last = min(throughs) if all(throughs) else ''
            start = date.fromisoformat(last) + timedelta(days=1) if last else today - timedelta(days=FIDELITY_DAYS - 1)
            if start <= today:
                for r in _ranges(start, today, FIDELITY_DAYS):
                    step(broker, 'activity', f"activity is covered through {last or 'no date yet'}", name='All accounts', **r)
        for account in brokerage if broker == 'Schwab' else []:
            last = account.get('transactions_through', '')
            start = date.fromisoformat(last) + timedelta(days=1) if last else None
            if start is None or start <= today:
                step(broker, 'activity', f"history is covered through {last or 'no date yet'}", account=account['account'],
                     name=account.get('registration') or account['account'],
                     start=start.isoformat() if start else '', end=today.isoformat())
        # Tax lots: a taxable holding whose lots don't add up to its shares (new, bought, sold or split).
        for p in positions:
            if p['broker'] != broker or p['account_type'] != 'taxable' or p['asset_type'] in {'cash', 'money_market'} or p['account'] == AWARDS:
                continue
            have = held_lots[(p['broker'], p['account'], p['ticker'])]
            if have != _number(p['shares']):
                step(broker, 'lots', f"lots cover {have:,} of {_number(p['shares']):,} shares", account=p['account'],
                     name=p.get('registration') or p['account'], ticker=p['ticker'])
        # Fidelity sales arrive without their gain; Closed positions fills it in.
        if broker == 'Fidelity':
            open_sales = sorted({t['date'][:4] for t in transactions if t['broker'] == broker and t['action'] == 'sell' and not t.get('realized_gain')})
            for year in open_sales:
                step(broker, 'closed', f'sales in {year} have no realized gain yet', name='All accounts', year=year)
        # Equity Award Center: its history first; the Equity Details export again only after a vest or sale.
        award = next((a for a in mine if a['account'] == AWARDS), None)
        if award:
            last = award.get('transactions_through', '')
            start = date.fromisoformat(last) + timedelta(days=1) if last else None
            if start is None or start <= today:
                step(broker, 'award-history', f"award history is covered through {last or 'no date yet'}", account=AWARDS,
                     name='Equity Award Center', start=start.isoformat() if start else '', end=today.isoformat())
            lots_as_of = award.get('lots_as_of', '')
            changed = [t for t in transactions if (t['broker'], t['account']) == (broker, AWARDS) and t['action'] in {'buy', 'sell'}
                       and t['date'] > lots_as_of]
            cash_moves = [t for t in transactions if (t['broker'], t['account']) == (broker, AWARDS)
                          and t['action'] in {'dividend', 'journal'} and t['date'] > award.get('as_of', '')]
            if changed or not lots_as_of:
                step(broker, 'award-details', 'a vest or sale came after the award lots' if changed else 'no award lots yet',
                     account=AWARDS, name='Equity Award Center')
            elif cash_moves:
                step(broker, 'award-details', 'award cash changed (a dividend or transfer); re-enter the cash shown',
                     account=AWARDS, name='Equity Award Center', cash_only=True)
    current = {b: not any(s['broker'] == b for s in steps) for b in brokers if any(a['broker'] == b for a in accounts)}
    return {'today': today.isoformat(), 'steps': steps, 'up_to_date': current}


def _next_day(last):
    return date.fromisoformat(last) + timedelta(days=1) if last else None


def _vanguard(accounts, today, step):
    """One Download center file holds holdings and history for every account picked, so one download covers both."""
    stale = [a for a in accounts if a.get('as_of', '') < today.isoformat()]
    starts = [_next_day(a.get('transactions_through', '')) for a in accounts]
    start = min((s for s in starts if s), default=None) if all(starts) else None
    names = ', '.join(a.get('registration') or a['account'] for a in accounts)
    if stale:
        step('Vanguard', 'positions', f"holdings are from {min(a.get('as_of') or 'an unknown date' for a in stale)}",
             name=names, same_file_as='activity')
    if start is None or start <= today:
        step('Vanguard', 'activity', f"history is covered through {min(a.get('transactions_through') or 'no date yet' for a in accounts)}",
             name=names, start=(start or today - timedelta(days=548)).isoformat(), end=today.isoformat(), same_file_as='positions')


def _hsbc(accounts, positions, held_lots, transactions, today, step):
    """NetXInvestor: holdings, then history, then the whole account's lots when a holding's shares changed."""
    for account in accounts:
        number, name = account['account'], account.get('registration') or account['account']
        if account.get('as_of', '') < today.isoformat():
            step('HSBC', 'positions', f"holdings are from {account.get('as_of') or 'an unknown date'}", account=number, name=name)
        start = _next_day(account.get('transactions_through', ''))
        if start is None or start <= today:
            step('HSBC', 'activity', f"history is covered through {account.get('transactions_through') or 'no date yet'}",
                 account=number, name=name, start=(start or today - timedelta(days=HSBC_DAYS - 1)).isoformat(), end=today.isoformat())
        # Shares HSBC holds without a cost basis (transferred in without one) never get lots, so they don't count.
        changed = sorted(p['ticker'] for p in positions
                         if (p['broker'], p['account']) == ('HSBC', number) and p['account_type'] == 'taxable'
                         and p['asset_type'] not in {'cash', 'money_market'} and p.get('cost_basis', '') != ''
                         and held_lots[('HSBC', number, p['ticker'])] != _number(p['shares']))
        if changed:
            step('HSBC', 'lots', f"lots don't match the shares of {', '.join(changed)}", account=number, name=name, tickers=changed)
        years = sorted({t['date'][:4] for t in transactions if (t['broker'], t['account']) == ('HSBC', number)
                        and t['action'] == 'sell' and not t.get('realized_gain')})
        for year in years:
            step('HSBC', 'closed', f'sales in {year} have no realized gain yet', account=number, name=name, year=year)
