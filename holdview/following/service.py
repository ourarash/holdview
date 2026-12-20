"""Cached disclosed activity and explicit local follows; no background monitor."""
import copy
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from .parsers import cik, day, fund_diff
from .sec import SEC
from ..indicators.core import dec
from ..store import digest, now

DEFAULTS = {'sources': {'insiders': True, 'funds': False, 'congress': False}, 'scope': 'held_watch',
            'collapse_routine': True, 'cluster_on': True, 'cluster_people': 2, 'cluster_days': 30,
            'large_on': True, 'large_amount': '250000', 'fund_exit_on': True, 'fund_cut_pct': '50',
            'history_days': 90, 'max_filings': 25}


def load(store, name, fallback):
    path = store.path('following/'+name+'.json')
    return json.loads(path.read_text()) if path.exists() else copy.deepcopy(fallback)


def save(store, name, value):
    store.write('following/'+name+'.json', json.dumps(value, default=str, ensure_ascii=False, indent=2))


def settings(store):
    saved = load(store, 'settings', {})
    return {**copy.deepcopy(DEFAULTS), **saved, 'sources': {**DEFAULTS['sources'], **saved.get('sources', {})}}


def save_settings(store, value):
    if not isinstance(value, dict) or set(value)-set(DEFAULTS):
        raise ValueError('This needs known Following settings')
    cfg = {**settings(store), **value}
    if not isinstance(cfg['sources'], dict) or set(cfg['sources']) != set(DEFAULTS['sources']):
        raise ValueError('This needs Insiders, Funds and Congress source choices')
    for key in ('collapse_routine', 'cluster_on', 'large_on', 'fund_exit_on'):
        if type(cfg[key]) is not bool:
            raise ValueError('This needs an on/off choice for '+key)
    if any(type(v) is not bool for v in cfg['sources'].values()) or cfg['scope'] not in {'held_watch', 'followed'}:
        raise ValueError('This needs supported Following sources and scope')
    for key, low, high in [('cluster_people', 2, 50), ('cluster_days', 1, 365), ('history_days', 1, 730), ('max_filings', 1, 100)]:
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError(f'This needs {key} from {low} to {high} in whole numbers')
    for key, low, high in [('large_amount', 0, 10**12), ('fund_cut_pct', 0, 100)]:
        try:
            number = dec(cfg[key])
        except ValueError:
            raise ValueError('This needs a positive finite '+key) from None
        if number is None or not low < number <= high:
            raise ValueError('This needs a positive '+key+' within its supported range')
        cfg[key] = str(number)
    save(store, 'settings', cfg)
    return cfg


def people(store):
    return load(store, 'people', [])


def follow(store, kind, ident, *, remove=False, client=None):
    if kind not in {'funds', 'insiders', 'congress'}:
        raise ValueError('This needs a fund, insider or Congress follow')
    ident = cik(ident) if kind != 'congress' else str(ident)
    rows = people(store)
    if remove:
        save(store, 'people', [r for r in rows if (r['kind'], r['id']) != (kind, ident)])
        return {'removed': True}
    if kind == 'congress':
        row = next((i for i in items(store) if i['source_kind'] == 'congress' and i['person_id'] == ident), None)
        if not row:
            raise ValueError('This needs a member identified in a confirmed official filing')
        name = row['person']
    else:
        submission = (client or SEC(store)).submissions(ident)
        name = submission['name']
        forms = submission.get('filings', {}).get('recent', {}).get('form', [])
        if kind == 'funds' and not any(f in {'13F-HR', '13F-HR/A'} for f in forms):
            raise ValueError('This needs a manager CIK with SEC 13F holdings reports')
    if kind == 'funds':
        cfg = settings(store)
        if not cfg['sources']['funds']:
            save_settings(store, {**cfg, 'sources': {**cfg['sources'], 'funds': True}})
    row = {'kind': kind, 'id': ident, 'name': name, 'created': now()}
    rows = [r for r in rows if (r['kind'], r['id']) != (kind, ident)]+[row]
    save(store, 'people', rows)
    return row


def map_cusip(store, data):
    symbol, identifier = str(data.get('ticker', '')).upper(), str(data.get('cusip', '')).upper()
    source = str(data.get('source', ''))
    if not re.fullmatch(r'[A-Z0-9]{9}', identifier) or not re.fullmatch(r'[A-Z0-9^][A-Z0-9.^-]{0,24}', symbol):
        raise ValueError('This needs a reported CUSIP and exact sourced ticker')
    if urlsplit(source).scheme != 'https' or not urlsplit(source).hostname:
        raise ValueError('This needs a source URL confirming the CUSIP/ticker mapping')
    rows = load(store, 'cusips', {})
    rows[identifier] = {'ticker': symbol, 'source': source, 'created': now()}
    save(store, 'cusips', rows)
    return rows[identifier]


def items(store):
    mapping = load(store, 'cusips', {})
    # Tickers looked up for fund profiles fill in where nobody confirmed a mapping by hand.
    figi = {c: r for c, r in load(store, 'cusip-figi', {}).items() if r.get('ticker')}
    values = load(store, 'items', [])
    for row in values:
        if row['source_kind'] == 'funds':
            matched = mapping.get(row['cusip']) or figi.get(row['cusip'])
            row['ticker'] = matched['ticker'] if matched else None
            row['mapping_source'] = matched['source'] if matched else None
    return values


def retain(store, rows):
    with store.lock:
        old = {r['id']: r for r in load(store, 'items', [])}
        stamp = now()
        for row in rows:
            old[row['id']] = {**row, 'first_seen': old.get(row['id'], {}).get('first_seen', stamp)}
        save(store, 'items', list(old.values()))


def refresh(store, *, p=None, client=None):
    import os
    cfg = settings(store)
    if client is None and (store.path('DEMO.md').exists() or os.environ.get('HOLDVIEW_E2E') == '1'):
        return {'message': 'Demo/test workspace: live SEC refresh is disabled; synthetic fixtures are used.', 'statuses': load(store, 'status', {})}
    from ..portfolio import portfolio
    p = p or portfolio(store, raw=True)
    statuses = load(store, 'status', {})
    if not cfg['sources']['insiders'] and not cfg['sources']['funds']:
        return {'statuses': statuses, 'message': 'Congress uses selected official filings and explicit confirmation; no automatic site scraping.'}
    def run(key, action):
        previous = statuses.get(key, {})
        try:
            details = action()
            statuses[key] = {'checked': now(), 'updated': now(), 'error': None, **details}
        except (ValueError, OSError) as exc:
            statuses[key] = {**previous, 'checked': now(), 'error': str(exc)}
        save(store, 'status', statuses)
    try:
        client = client or SEC(store)
    except ValueError as exc:
        for source, enabled in cfg['sources'].items():
            if enabled and source != 'congress':
                statuses[source] = {**statuses.get(source, {}), 'checked': now(), 'error': str(exc)}
        save(store, 'status', statuses)
        return {'statuses': statuses}
    since = (store.today()-timedelta(days=cfg['history_days'])).isoformat()
    if cfg['sources']['insiders']:
        for ticker in sorted({q['ticker'] for q in p['queue']}):
            def issuer(ticker=ticker):
                rows, coverage = client.insiders(ticker, since, cfg['max_filings'])
                retain(store, rows)
                return coverage
            run('insiders:'+ticker, issuer)
        for person in [r for r in people(store) if r['kind'] == 'insiders']:
            def owner(person=person):
                rows, coverage = client.owner_trades(person['id'], since, cfg['max_filings'])
                retain(store, rows)
                return coverage
            run('insider:'+person['id'], owner)
    if cfg['sources']['funds']:
        for person in [r for r in people(store) if r['kind'] == 'funds']:
            def manager(person=person):
                latest, previous = client.fund(person['id'])
                return record_fund(store, person, latest, previous)
            run('funds:'+person['id'], manager)
    return {'statuses': statuses, 'message': 'Following refresh complete. Failures retain the last available data.'}


def record_fund(store, person, latest, previous):
    """Put a followed fund's quarter-over-quarter changes into the feed (Home and brief read them from there)."""
    rows = []
    for row in fund_diff(latest, previous):
        rows.append({**row, 'id': digest(person['id']+latest['accession']+row['key']),
                     'source_kind': 'funds', 'manager_id': person['id'], 'person': person['name'],
                     'source_url': latest['source_url'], 'type': 'buy' if row['change'] in {'new', 'added'} else
                     'sell' if row['change'] in {'trimmed', 'exited'} else 'reported', 'routine': row['change'] == 'unchanged'})
    retain(store, rows)
    save(store, 'fund-'+person['id'], {'latest': latest, 'previous': previous})
    return {'quarter': latest['quarter'], 'coverage': latest['coverage'], 'complete': latest['complete']}


def active_items(store):
    cfg, follows = settings(store), people(store)
    dismissed = set(load(store, 'dismissed', []))
    fund_ids = {r['id'] for r in follows if r['kind'] == 'funds'}
    return [r for r in items(store) if r['id'] not in dismissed and cfg['sources'][r['source_kind']]
            and (r['source_kind'] != 'funds' or r['manager_id'] in fund_ids)]


def trigger_context(store):
    """Read shared inputs once for a portfolio calculation."""
    cfg, values = settings(store), active_items(store)
    by_ticker, requests, latest = {}, {}, {}
    for row in values:
        by_ticker.setdefault(row.get('ticker'), []).append(row)
        if row['source_kind'] == 'funds':
            manager = row['manager_id']
            latest[manager] = max(latest.get(manager, ''), row['quarter'])
    if cfg['fund_exit_on']:
        for manager in latest:
            latest[manager] = load(store, 'fund-'+manager, {}).get('latest', {}).get('quarter', latest[manager])
    for row in load(store, 'review-requests', []):
        requests.setdefault(row['ticker'], []).append(row)
    return {'settings': cfg, 'items': by_ticker, 'requests': requests, 'fund_quarters': latest, 'today': store.today()}


def triggers(store, ticker, holding, journal, *, context=None):
    if not holding:
        return []
    context = trigger_context(store) if context is None else context
    cfg, values, today = context['settings'], context['items'].get(ticker, []), context['today']
    cutoff = (today-timedelta(days=cfg['cluster_days'])).isoformat()
    def unhandled(row):
        return not journal or row.get('first_seen', '') > journal['created']
    buys = [r for r in values if r.get('ticker') == ticker and r['source_kind'] == 'insiders' and r['type'] == 'buy'
            and not r['routine'] and cutoff <= r['traded'] <= today.isoformat() and unhandled(r)]
    result = []
    owners = []
    for row in buys:
        group = {owner['cik'] for owner in row['owners']}
        related = [old for old in owners if old & group]
        for old in related:
            group |= old
            owners.remove(old)
        owners.append(group)
    if cfg['cluster_on'] and len(owners) >= cfg['cluster_people']:
        result.append({'key': 'insider-cluster:'+digest(''.join(sorted(r['id'] for r in buys))),
                       'text': f'Insider buying: {len(owners)} independent reporting-owner groups in {cfg["cluster_days"]} days',
                       'source': buys[0]['source_url']})
    if cfg['large_on']:
        for row in buys:
            if row.get('amount') is not None and dec(row['amount']) >= dec(cfg['large_amount']):
                result.append({'key': 'insider-large:'+row['id'], 'text': 'Insider buying: a reported open-market buy exceeds your threshold', 'source': row['source_url']})
    if cfg['fund_exit_on']:
        latest = context['fund_quarters']
        fresh_after = (today-timedelta(days=cfg['history_days'])).isoformat()
        for row in values:
            if (row.get('ticker') == ticker and row['source_kind'] == 'funds' and not row['put_call'] and row['share_type'] == 'SH'
                    and row['quarter'] == latest[row['manager_id']] and row['disclosed'] >= fresh_after
                    and unhandled(row) and row.get('cut_pct') is not None and dec(row['cut_pct']) >= dec(cfg['fund_cut_pct'])):
                result.append({'key': 'fund-cut:'+row['id'], 'text': 'Fund exited' if row['change'] == 'exited' else 'Followed fund cut its reported position', 'source': row['source_url']})
    for row in context['requests'].get(ticker, []):
        if row['ticker'] == ticker and (not journal or row['created'] > journal['created']):
            result.append({'key': 'following-review:'+row['id'], 'text': 'Following item selected for review', 'source': row['source']})
    return result


def action(store, ident, operation):
    row = next((r for r in items(store) if r['id'] == ident), None)
    if not row:
        raise ValueError('This needs an existing disclosed-activity item')
    if operation == 'dismiss':
        save(store, 'dismissed', sorted(set(load(store, 'dismissed', [])) | {ident}))
    elif operation == 'review':
        if not row.get('ticker'):
            raise ValueError('This needs a sourced ticker mapping before adding the item to a review')
        rows = load(store, 'review-requests', [])
        if not any(r['id'] == ident for r in rows):
            rows.append({'id': ident, 'ticker': row['ticker'], 'created': now(), 'source': row['source_url']})
        save(store, 'review-requests', rows)
    else:
        raise ValueError('This needs Dismiss or Add to review')
    return {'saved': True}


def facts(store, ticker=None):
    values = sorted([r for r in active_items(store) if not ticker or r.get('ticker') == ticker], key=lambda r: r['disclosed'], reverse=True)
    return {'label': 'Fact: disclosed filing, not a current trading instruction',
            'items': values[:50], 'omitted_older_items': max(0, len(values)-50),
            'sources': load(store, 'status', {}), 'coverage': 'Reported transactions/quarter-end holdings only. Missing prices, mappings and trade dates remain unavailable.'}


def signature(store, ticker):
    values = [{k: v for k, v in row.items() if k not in {'first_seen', 'confirmed'}} for row in facts(store, ticker)['items']]
    return digest(json.dumps(values, sort_keys=True, default=str))


def view(store, p):
    cfg, follows = settings(store), people(store)
    held = {h['ticker'] for h in p['holdings']}
    watch = {r['ticker'] for r in store.rows('watchlist.csv')}
    seen = load(store, 'seen', {'at': ''})['at']
    values = []
    for row in active_items(store):
        owned = [r for r in follows if r['kind'] == 'insiders' and any(o['cik'] == r['id'] for o in row.get('owners', []))]
        followed = bool(owned or row['source_kind'] == 'funds' or any(r['kind'] == 'congress' and r['id'] == row.get('person_id') for r in follows))
        relevant = row.get('ticker') in held | watch or followed
        if not relevant:
            continue
        if cfg['scope'] == 'followed' and not followed:
            continue
        lag = (date.fromisoformat(row['disclosed'])-date.fromisoformat(row.get('traded') or row['quarter'])).days if row.get('traded') or row.get('quarter') else None
        values.append({**row, 'held': row.get('ticker') in held, 'watching': row.get('ticker') in watch,
                       'followed': followed, 'lag_days': lag, 'new': row.get('first_seen', '') > seen})
    return {'settings': cfg, 'people': follows, 'items': sorted(values, key=lambda r: (r['disclosed'], r['id']), reverse=True),
            'new': sum(r['new'] for r in values), 'statuses': load(store, 'status', {}),
            'starter_searches': ['Berkshire Hathaway', 'Pershing Square', 'Bridgewater Associates']}


def overlap(store, manager_id, p):
    report = load(store, 'fund-'+cik(manager_id), {}).get('latest')
    if not report:
        raise ValueError('This needs a refreshed quarterly report for this followed manager')
    positions = report['positions']
    total = sum((dec(r['value']) for r in positions), Decimal(0))
    mapping = load(store, 'cusips', {})
    holdings = {h['ticker']: h for h in p['holdings']}
    result = []
    for row in sorted(positions, key=lambda r: dec(r['value']), reverse=True)[:10]:
        symbol = mapping.get(row['cusip'], {}).get('ticker')
        own = holdings.get(symbol) if not row['put_call'] and row['share_type'] == 'SH' else None
        result.append({**row, 'ticker': symbol, 'fund_weight': 100*dec(row['value'])/total if total else None,
                       'your_weight': own.get('weight_total') if own else None})
    return {'positions': result, 'quarter': report['quarter'], 'source': report['source_url'],
            'basis': '% of the reported public 13F value, including reported options; not total fund assets. Your weight uses total imported portfolio value. Options/principal are not matched to your stock exposure.'}
