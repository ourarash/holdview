"""Basic portfolio observations and explicit, per-account trade candidates."""
from decimal import Decimal, ROUND_UP
from urllib.parse import quote

from .balances import account_name, tax_bucket
from .portfolio import number, out, portfolio, pretrade
from .store import read_record
from .readiness import account_readiness


def finding(identity, kind, title, priority, state, reason, *, tickers=None, accounts=None, measures=None, **extra):
    return dict(id=identity, kind=kind, **{'class': 'condition'}, title=title, priority=priority,
                state=state, reason=reason, tickers=tickers or [], accounts=accounts or [],
                sources=[{'kind': 'check', 'name': kind}], measures=out(measures or {}),
                trade_candidates=[], **extra)


def audit(store, position_state=None):
    from .portfolio_briefing import positions_confirmed
    p = position_state if position_state is not None else portfolio(store, raw=True)
    today = store.today()
    policy = read_record(store.path('AGENTS.md'))[0]
    accounts = p['snapshot']['accounts']
    confirmed = positions_confirmed(store, p)
    rows = []
    oldest = min((a.get('as_of') or today.isoformat() for a in accounts), default=today.isoformat())
    for account in accounts:
        key = (account['broker'], account['account'])
        readiness = account_readiness(account, p['holdings'], today, confirmed)
        item = finding(f'data:{quote(key[0], safe="")}:{quote(key[1], safe="")}', 'data',
                       f'Refresh data · {account_name(account)}', readiness['priority'], readiness['state'], readiness['reason'],
                       accounts=[{'broker': key[0], 'account': key[1]}], measures=readiness['measures'],
                       as_of=account.get('as_of') or '', description=readiness['description'], data_checks=readiness['checks'])
        rows.append(item)
    # A missing category is a labelling task, not stale data.
    account_info = {(a['broker'], a['account']): a for a in accounts}
    affected = []
    for holding in p['holdings']:
        unknown = [a for a in holding['accounts'] if a.get('asset_type') == 'unclassified']
        if unknown:
            affected.append({'ticker': holding['ticker'], 'description': holding.get('description') or next((a['description'] for a in unknown if a.get('description')), ''),
                'accounts': [{'broker': a['broker'], 'account': a['account'],
                              'label': account_name(account_info.get((a['broker'], a['account']), a))} for a in unknown]})
    affected.sort(key=lambda h: h['ticker'])
    unclassified = [h['ticker'] for h in affected]
    if unclassified or accounts:
        shown = ', '.join(unclassified[:8]) + (f' and {len(unclassified) - 8} more' if len(unclassified) > 8 else '')
        rows.append(finding('classify:portfolio', 'classify', f'Classify holdings · {len(unclassified)} without a category' if unclassified else 'Holdings classified', 'P2',
                            'active' if unclassified else 'clear',
                            f'Choose categories for {shown}. Category breakdowns and stock/sector checks are incomplete; total portfolio values still include these holdings.' if unclassified else 'Every holding has a category',
                            tickers=unclassified, accounts=[dict(broker=b, account=a) for b, a in sorted({(a['broker'], a['account']) for h in affected for a in h['accounts']})],
                            measures={'tickers': unclassified}, affected_holdings=affected))
    if not accounts:
        rows.append(finding('data:portfolio', 'data', 'Import portfolio data', 'P0', 'active', 'Import positions before checking your portfolio.'))
    for h in p['holdings']:
        if h['asset_type'] != 'stock':
            continue
        ticker = h['ticker']
        cap = number(p['settings']['position_cap_pct'])
        weight = h.get('weight_total') if p['values_complete'] and p['total'] else None
        active = weight is not None and weight > cap
        lots = h.get('lots') or []
        newest = max((l.get('acquired', '') for l in lots), default='')
        employer = ticker == policy.get('employer_ticker') or any(l.get('origin') in {'RSU vest', 'ESPP purchase'} for l in lots) or any('award' in account_name(a).lower() for a in h['accounts'])
        reason = (f'{weight:.2f}% of total portfolio vs {cap:g}% cap; based on positions as of {oldest}' if weight is not None
                  else 'Needs complete values in every account to measure portfolio weights')
        item = finding(f'concentration:{ticker}', 'concentration', f'{ticker} · ' + ('employer-stock concentration' if employer else 'position concentration'),
                       'P0', 'active' if active else 'clear' if weight is not None else 'unavailable', reason,
                       tickers=[ticker], accounts=[{'broker': a['broker'], 'account': a['account']} for a in h['accounts']],
                       measures={'weight': weight, 'cap': cap, 'excess_points': max(Decimal(0), weight-cap) if weight is not None else None,
                                 'newest_acquisition': newest, 'as_of': oldest, 'employer_stock': bool(employer),
                                 'value': h.get('value'), 'excess_value': max(Decimal(0), h['value']-p['total']*cap/100) if weight is not None else None})
        candidates, detail = [], []
        if active and h.get('price') and number(h['price']) > 0:
            price = number(h['price'])
            # Round up at broker-compatible six-decimal share precision so the cap is covered.
            remaining = ((h['value'] - p['total'] * cap / 100) / price).quantize(Decimal('.000001'), rounding=ROUND_UP)
            eligible = []
            for lot in lots:
                account = next((a for a in accounts if a['broker'] == lot['broker'] and a['account'] == lot['account']), {})
                bucket = tax_bucket(account)
                note = ''
                if not lot.get('reconciled') or (bucket == 'taxable' and lot.get('cost_basis') is None):
                    note = 'Needs reconciled lots with basis (see Data readiness)' if bucket == 'taxable' else 'Needs reconciled lots (see Data readiness)'
                elif lot.get('origin') == 'ESPP purchase':
                    note = 'ESPP holding-period rules may apply; check the offering date before selling'
                elif bucket == 'taxable' and lot.get('term') == 'short' and lot.get('days_to_long_term') is not None and lot['days_to_long_term'] <= int(p['settings']['tax_long_term_notice_days']):
                    note = f'Wait until {lot["long_term_on"]}'
                elif bucket == 'taxable' and lot.get('term') not in {'short', 'long'}:
                    note = 'Holding term unavailable'
                elif number(lot['shares']) <= 0:
                    note = 'Lot has zero shares'
                if not note:
                    shares = number(lot['shares'])
                    unit_gain = (price - number(lot['cost_basis']) / shares) if bucket == 'taxable' else Decimal(0)
                    value = next((number(a['value']) for a in h['accounts'] if a['broker'] == lot['broker'] and a['account'] == lot['account']), Decimal(0))
                    eligible.append(((0, -value, lot['acquired']) if bucket != 'taxable' else (1, unit_gain, 0 if lot.get('term') == 'long' else 1, lot['acquired']), lot))
                detail.append(dict(lot_id=lot['lot_id'], broker=lot['broker'], account=lot['account'], acquired=lot['acquired'],
                                   shares=lot['shares'], cost_basis=lot['cost_basis'], gain=lot.get('gain'), term=lot.get('term'), origin=lot.get('origin', ''), note=note))
            for a in h['accounts']:
                acct = next((x for x in accounts if x['broker'] == a['broker'] and x['account'] == a['account']), {})
                if tax_bucket(acct) != 'taxable' and a.get('lots_match') is None and number(a['shares']) > 0:
                    value = number(a['value']) if a.get('value') is not None else Decimal(0)
                    eligible.append(((0, -value, ''), {'broker': a['broker'], 'account': a['account'], 'shares': a['shares'], 'lot_id': None}))
            by_account = {}
            for _, lot in sorted(eligible, key=lambda pair: pair[0]):
                if remaining <= 0:
                    break
                qty = min(remaining, number(lot['shares']))
                key = (lot['broker'], lot['account'])
                candidate = by_account.setdefault(key, dict(action='sell', ticker=ticker, broker=key[0], account=key[1],
                    shares=Decimal(0), price=price, price_as_of=h['price_as_of'], lots=[]))
                candidate['shares'] += qty
                if lot.get('lot_id') is not None:
                    candidate['lots'].append(dict(lot_id=lot['lot_id'], shares=str(qty)))
                remaining -= qty
            for candidate in by_account.values():
                candidate['shares'] = str(candidate['shares'])
                candidate['price'] = str(candidate['price'])
                try:
                    checked = pretrade(store, candidate, position_state=p)
                except ValueError as exc:
                    detail.append({'note': str(exc)})
                    continue
                candidates.append({**candidate, 'preview': checked})
        item['trade_candidates'] = candidates
        item['lots'] = out(detail)
        rows.append(item)
    for item in rows:
        item.setdefault('as_of', oldest)
        item['facts_section'] = f'portfolio/facts.md#{item["id"].replace(":", "-")}'
    return rows, p


def section(item, *, heading=True):
    lines = [f'## {item["title"]}', '', f'Finding: {item["id"]} · {item["priority"]} · {item["state"]}', '', item['reason'], ''] if heading else []
    for source in item.get('sources', []):
        if source.get('url'):
            lines.append(f"- [{source.get('name', 'Source')}]({source['url']})")
    for check in item.get('data_checks', []):
        lines += [f"### {check['label']} · {check['status']}", '', check['current'], check['impact'], '']
        lines += [f"- {a['ticker']}: {a['detail']}" for a in check['affected']]
        lines += ['Update: ' + ', '.join(a['label'] for a in check['actions']), ''] if check['actions'] else []
    if item.get('affected_holdings'):
        lines += ['| Holding | Description | Accounts |', '| --- | --- | --- |']
        for h in item['affected_holdings']:
            values = [h['ticker'], h['description'], ', '.join(a['broker']+' · '+a['label'] for a in h['accounts'])]
            lines.append('| ' + ' | '.join(str(v).replace('|', '\\|').replace('\n', ' ') for v in values) + ' |')
        lines += ['', 'Choose each category in the finding and save classifications. This is a P2 labelling task; refreshing the broker export is not required.', '']
    if item.get('trade_candidates'):
        lines += ['### Per-account candidates', '', '| Broker / account | Shares | Assumed price | Estimated gain |', '| --- | ---: | ---: | ---: |']
        for c in item['trade_candidates']:
            gain = c['preview']['realized_gain']
            lines.append(f'| {c["broker"]} / {c["account"]} | {c["shares"]} | {c["price"]} | {gain if gain is not None else "Internal tax-advantaged trade"} |')
        lines += ['', 'Heuristic: tax-advantaged shares first; remaining eligible taxable lots by gain per share ascending. Rates are not assumed. Each candidate is checked on its own; this is not a claim of lowest tax cost.', '']
    if item.get('lots'):
        lines += ['| Account / lot | Acquired | Shares | Basis | Gain | Note |', '| --- | --- | ---: | ---: | ---: | --- |']
        for lot in item['lots']:
            lines.append('| ' + ' | '.join(str(v if v is not None else 'Unavailable').replace('|', '\\|').replace('\n', ' ') for v in (
                f'{lot.get("broker", "")} / {lot.get("account", "")} / {lot.get("lot_id", "")}', lot.get('acquired', ''), lot.get('shares', ''), lot.get('cost_basis', ''), lot.get('gain', ''), lot.get('note', ''))) + ' |')
    return '\n'.join(lines) + '\n'


def facts(store, items=None, position_state=None):
    if items is None:
        items, position_state = audit(store, position_state)
    p = position_state if position_state is not None else portfolio(store, raw=True)
    lines = ['# Portfolio facts', '', f'As of {store.today()} · snapshot {p["snapshot"]["id"] or "not imported"}',
             f'Position cap: {p["settings"]["position_cap_pct"]}% of total portfolio. Sector cap: {p["settings"]["stock_sector_cap_pct"]}% of single stocks.',
             f'Long-term notice: {p["settings"]["tax_long_term_notice_days"]} days.', '', '## Accounts', '']
    policy = read_record(store.path('AGENTS.md'))[0]
    lines += ['Goals: ' + '; '.join(f'{key}: {policy.get(key) or "not set"}' for key in ('horizon', 'cash_needs', 'target_allocation', 'loss_tolerance')), '']
    for a in p['snapshot']['accounts']:
        lines.append(f'- {a["broker"]} / {account_name(a)}: {tax_bucket(a)}; positions as of {a.get("as_of") or "unavailable"}')
    for kind, label in [('data', 'Data readiness'), ('concentration', 'Concentration'), ('classify', 'Classification')]:
        lines += ['', f'# {label}', '']
        relevant = [i for i in items if i['kind'] == kind and i['state'] != 'clear']
        lines.extend(section(i) for i in relevant)
        if not relevant:
            lines.append('Nothing found.')
    result = '\n'.join(lines)
    if len(result.encode()) > 12_000:
        result = result.encode()[:11_700].decode('utf-8', errors='ignore').rsplit('\n', 1)[0] + '\n\nFurther detail omitted; open the finding for its complete lot table.\n'
    target = store.path('portfolio/facts.md')
    if not target.is_file() or target.read_text(encoding='utf-8') != result:
        store.write('portfolio/facts.md', result)
    return result
