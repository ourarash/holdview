"""Everything Holdview knows about who traded one stock: company insiders (SEC Form 4), the well-known and
followed funds that hold it (their latest 13F) and members of Congress (House trade reports already read)."""
from __future__ import annotations

import json
import re
import time
from datetime import date, timedelta

from . import funds as fund_profiles
from .house import member_key
from .service import items, load

TICKER = re.compile(r'[A-Z][A-Z0-9.\-]{0,9}')


def activity(store, ticker, *, build=False, budget=6.0, sec=None, figi=None, today=None):
    ticker = str(ticker).strip().upper()
    if not TICKER.fullmatch(ticker):
        raise ValueError('This needs a stock ticker')
    today = today or time.strftime('%Y-%m-%d')
    fund_rows, pending, errors = _funds(store, ticker, build=build, budget=budget, sec=sec, figi=figi, today=today)
    return {'ticker': ticker, 'insiders': _insiders(store, ticker, today), 'funds': fund_rows, 'funds_pending': pending,
            'funds_checked': len(_fund_list(store)) - pending, 'congress': _congress(store, ticker), 'errors': errors}


def _insiders(store, ticker, today):
    rows = [r for r in items(store) if r['source_kind'] == 'insiders' and r.get('ticker') == ticker]
    notable = [r for r in rows if not r.get('routine') and r.get('type') in {'buy', 'sell'}]
    since = (date.fromisoformat(today) - timedelta(days=90)).isoformat()
    recent = [r for r in notable if str(r.get('traded') or r.get('disclosed') or '') >= since]
    total = lambda kind: sum(float(r.get('amount') or 0) for r in recent if r['type'] == kind)
    keep = ('id', 'person', 'owners', 'type', 'shares', 'price', 'amount', 'traded', 'disclosed', 'planned', 'source_url')
    trades = sorted(({k: r.get(k) for k in keep} for r in notable), key=lambda r: str(r['traded'] or r['disclosed'] or ''), reverse=True)
    return {'trades': trades[:60], 'count': len(notable), 'routine': len(rows) - len(notable),
            'bought_90d': total('buy'), 'sold_90d': total('sell'),
            'buyers_90d': len({r.get('person') for r in recent if r['type'] == 'buy'}),
            'sellers_90d': len({r.get('person') for r in recent if r['type'] == 'sell'}),
            'checked': (load(store, 'status', {}).get('insiders:'+ticker) or {}).get('updated')}


def _fund_list(store):
    return fund_profiles.funds(store)['funds']


def _funds(store, ticker, *, build, budget, sec, figi, today):
    """Funds holding the ticker in their latest report. With build, loads reports not yet checked today,
    a few seconds at a time, so the caller can ask again until nothing is pending."""
    start, rows, pending, errors = time.monotonic(), [], 0, []
    for f in _fund_list(store):
        cached = load(store, f'fund-profile/{f["id"]}', {})
        fresh = cached.get('v') == fund_profiles.PROFILE_VERSION and cached.get('checked') == today
        result = cached.get('profile') if cached.get('v') == fund_profiles.PROFILE_VERSION else None
        if build and not fresh:
            if time.monotonic() - start < budget:
                try:
                    fund_profiles.profile(store, f['id'], sec=sec, figi=figi, today=today)
                    result = load(store, f'fund-profile/{f["id"]}', {}).get('profile')
                except ValueError as exc:
                    errors.append(f'{f["name"]}: {exc}')
            else:
                pending += 1
        elif not result:
            pending += 1
        for h in (result or {}).get('holdings', []) + [c for c in (result or {}).get('changes', []) if c['change'] == 'sold']:
            if h.get('ticker') == ticker:
                rows.append({'fund_id': f['id'], 'fund': f['name'], 'manager': f['manager'], 'followed': f['followed'],
                             'option': h['option'], 'value': h['value'], 'weight': h['weight'], 'change': h['change'],
                             'change_pct': h['change_pct'], 'moved': h['moved'], 'quarter': result['quarter'], 'filed': result['filed']})
    rows.sort(key=lambda r: (r['change'] == 'sold', -r['weight']))
    return rows, pending, errors


def _congress(store, ticker):
    """Trades in the ticker from House reports Holdview has already read, plus trades you confirmed."""
    who = {}
    for path in store.path('following').glob('house-index-*.v2.json'):
        try:
            for row in json.loads(path.read_text()):
                who[f"{row['year']}-{row['doc_id']}"] = row
        except (OSError, ValueError, KeyError):
            continue
    trades = []
    folder = store.path('following/house-profile')
    for path in sorted(folder.glob('ptr-*.json')) if folder.exists() else []:
        key = path.stem[4:]
        try:
            saved = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        row = who.get(key)
        for t in saved.get('trades', []):
            if (t.get('ticker') or '').upper() != ticker or not row:
                continue
            trades.append({'member': re.sub(r'^Hon\.?\s+', '', row['name']), 'member_id': member_key(row), 'district': row['district'],
                           'type': t['type'], 'amount': t['amount'], 'owner': t.get('owner', ''), 'traded': t.get('traded', ''),
                           'filed': row['filed'], 'url': row['url'], 'asset_code': t.get('asset_code', '')})
    seen = {(t['member'], t['traded'], t['type'], t['amount']) for t in trades}
    for r in items(store):
        if r['source_kind'] == 'congress' and r.get('ticker') == ticker:
            k = (r.get('person', ''), r.get('traded', ''), r.get('type', ''), r.get('amount_text', ''))
            if k not in seen:
                trades.append({'member': r.get('person', ''), 'member_id': r.get('person_id', ''), 'district': '', 'type': r.get('type', ''),
                               'amount': r.get('amount_text') or '', 'owner': r.get('owner', ''), 'traded': r.get('traded', ''),
                               'filed': r.get('disclosed', ''), 'url': r.get('source_url', ''), 'asset_code': ''})
    trades.sort(key=lambda t: t['traded'], reverse=True)
    return {'trades': trades[:60], 'count': len(trades), 'reports_read': len(list(folder.glob('ptr-*.json'))) if folder.exists() else 0}


def refresh_insiders(store, ticker, *, client=None, days=365, limit=40):
    """Read this company's recent Form 4 filings from the SEC now, for a stock page (any stock, held or not)."""
    import os
    from ..store import now
    from .sec import SEC
    from .service import retain, save
    ticker = str(ticker).strip().upper()
    if not TICKER.fullmatch(ticker):
        raise ValueError('This needs a stock ticker')
    if client is None and (store.path('DEMO.md').exists() or os.environ.get('HOLDVIEW_E2E') == '1'):
        raise ValueError('Demo/test workspace: live SEC refresh is disabled')
    client = client or SEC(store)
    since = (store.today() - timedelta(days=days)).isoformat()
    statuses = load(store, 'status', {})
    try:
        rows, coverage = client.insiders(ticker, since, limit)
    except (ValueError, OSError) as exc:
        statuses['insiders:'+ticker] = {**statuses.get('insiders:'+ticker, {}), 'checked': now(), 'error': str(exc)}
        save(store, 'status', statuses)
        raise
    retain(store, rows)
    statuses['insiders:'+ticker] = {'checked': now(), 'updated': now(), 'error': None, **coverage}
    save(store, 'status', statuses)
    return {'read': len(rows), **coverage}
