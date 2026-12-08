"""Fund profiles from SEC 13F quarterly holdings reports: what a fund owns, what it changed last quarter,
and which of its stocks you also hold. Built on demand when you open a fund, cached until it files again."""
from __future__ import annotations

import json
import time
from decimal import Decimal
from urllib.request import Request, urlopen

from ..indicators.core import dec
from ..store import now
from .parsers import cik
from .sec import SEC, recent
from .service import load, people, record_fund, save

PROFILE_VERSION = 1

# Well-known managers, pinned to the SEC filer that actually files their 13F (checked Dec 2026; Pershing Square
# moved its filings from Pershing Square Capital Management to Pershing Square Inc. in 2026).
KNOWN = [
    ('0001067983', 'Berkshire Hathaway', 'Warren Buffett'),
    ('0002026053', 'Pershing Square', 'Bill Ackman'),
    ('0001350694', 'Bridgewater Associates', 'Ray Dalio’s firm'),
    ('0001536411', 'Duquesne Family Office', 'Stanley Druckenmiller'),
    ('0001656456', 'Appaloosa', 'David Tepper'),
    ('0001061768', 'Baupost Group', 'Seth Klarman'),
    ('0001040273', 'Third Point', 'Dan Loeb'),
    ('0000921669', 'Icahn Enterprises', 'Carl Icahn'),
    ('0001709323', 'Himalaya Capital', 'Li Lu'),
    ('0001029160', 'Soros Fund Management', 'George Soros’s firm'),
    ('0001697748', 'ARK Investment Management', 'Cathie Wood'),
    ('0001167483', 'Tiger Global', 'Chase Coleman'),
    ('0001135730', 'Coatue', 'Philippe Laffont'),
    ('0001061165', 'Lone Pine Capital', 'Stephen Mandel’s firm'),
    ('0001103804', 'Viking Global', 'Andreas Halvorsen'),
    ('0001112520', 'Akre Capital', 'Chuck Akre’s firm'),
    ('0001166559', 'Gates Foundation Trust', 'Gates Foundation'),
]
FIGI_URL = 'https://api.openfigi.com/v3/mapping'
FIGI_BATCH = 10      # jobs per request without an API key
FIGI_REQUESTS = 20   # per profile build; OpenFIGI allows 25 a minute without a key


def funds(store):
    """The well-known list plus any other fund you follow, followed ones first."""
    followed = {r['id']: r for r in people(store) if r['kind'] == 'funds'}
    rows = [{'id': i, 'name': name, 'manager': who, 'followed': i in followed} for i, name, who in KNOWN]
    known = {r['id'] for r in rows}
    rows += [{'id': r['id'], 'name': _title(r['name']), 'manager': '', 'followed': True} for r in followed.values() if r['id'] not in known]
    return {'funds': sorted(rows, key=lambda r: not r['followed'])}


def search(store, query, sec=None):
    """Fund managers that file 13F reports, by name or CIK. Each filer appears once."""
    query = str(query).strip()
    if not query:
        return []
    found = {}
    for i, name, who in KNOWN:
        if query.casefold() in f'{name} {who}'.casefold() or query.lstrip('0') == i.lstrip('0'):
            found[i] = {'id': i, 'name': name, 'manager': who}
    sec = sec or SEC(store)
    if query.isdigit():
        data = sec.submissions(query)
        forms = data.get('filings', {}).get('recent', {}).get('form', [])
        if any(f.startswith('13F-HR') for f in forms):
            found.setdefault(cik(query), {'id': cik(query), 'name': _title(data['name']), 'manager': ''})
        return list(found.values())
    # Full-text search over 13F filings only, so banks and companies with a similar name don't show up.
    for row in sec.search_managers(query, '13F-HR', listed=False):
        found.setdefault(row['cik'], {'id': row['cik'], 'name': _title(row['name']), 'manager': ''})
    return list(found.values())[:12]


def profile(store, ident, *, held=(), sec=None, figi=None, today=None):
    ident = cik(ident)
    today = today or time.strftime('%Y-%m-%d')
    name = f'fund-profile/{ident}'
    cached = load(store, name, {})
    if cached.get('v') == PROFILE_VERSION and cached.get('checked') == today and not cached.get('profile', {}).get('unmapped'):
        _record(store, ident, cached['profile'])
        return _personal(cached['profile'], held)
    sec = sec or SEC(store)
    filings = [r for r in recent(sec.submissions(ident)) if r['form'] in {'13F-HR', '13F-HR/A'}]
    if not filings:
        raise ValueError('This needs a manager that files SEC 13F holdings reports')
    newest = filings[0]['accessionNumber']
    if cached.get('v') == PROFILE_VERSION and cached.get('accession') == newest:
        result = cached['profile']
        if result.get('unmapped'):
            result = _build(store, result['_latest'], result['_previous'], figi)
    else:
        latest, previous = sec.fund(ident)
        result = _build(store, latest, previous, figi)
    save(store, name, {'v': PROFILE_VERSION, 'checked': today, 'accession': newest, 'profile': result})
    _record(store, ident, result)
    return _personal(result, held)


def _record(store, ident, result):
    """If you follow this fund, its changes go into the feed too, once per report."""
    person = next((r for r in people(store) if r['kind'] == 'funds' and r['id'] == ident), None)
    if not person or load(store, 'fund-'+ident, {}).get('latest', {}).get('accession') == result['_latest']['accession']:
        return
    record_fund(store, person, result['_latest'], result['_previous'])


def _personal(result, held):
    """Mark the stocks you own; done per request, since your holdings change more often than a 13F."""
    held = set(held)
    out = {k: v for k, v in result.items() if not k.startswith('_')}
    out['holdings'] = [{**h, 'yours': bool(h['ticker'] and not h['option'] and h['ticker'] in held)} for h in result['holdings']]
    out['changes'] = [{**h, 'yours': bool(h['ticker'] and not h['option'] and h['ticker'] in held)} for h in result['changes']]
    out['overlap'] = sorted({h['ticker'] for h in out['holdings'] if h['yours']})
    return out


def _group(report):
    """Positions by company (the first six CUSIP characters name the issuer), options kept apart from shares."""
    groups = {}
    for row in report['positions']:
        option = row['put_call'].lower() if row['put_call'] else ''
        key = row['cusip'][:6] + ('|' + option if option else '')
        g = groups.setdefault(key, {'key': key, 'issuer': row['issuer'], 'cusip': row['cusip'], 'option': option,
                                    'value': Decimal(0), 'shares': Decimal(0), 'principal': row['share_type'] == 'PRN'})
        g['value'] += dec(row['value'])
        g['shares'] += dec(row['shares'])
    return groups


def _build(store, latest, previous, figi):
    now_, before = _group(latest), _group(previous)
    total = sum((g['value'] for g in now_.values()), Decimal(0))
    prior_total = sum((g['value'] for g in before.values()), Decimal(0))
    complete = bool(latest['complete'] and previous['complete'])
    rows = []
    for key in set(now_) | set(before):
        a, b = now_.get(key), before.get(key)
        g = a or b
        price = (a['value'] / a['shares']) if a and a['shares'] else (b['value'] / b['shares']) if b and b['shares'] else Decimal(0)
        shares_now, shares_then = (a['shares'] if a else Decimal(0)), (b['shares'] if b else Decimal(0))
        if not b:
            change = 'new' if complete else 'reported'
        elif not a:
            change = 'sold' if complete else 'not reported'
        else:
            change = 'added' if shares_now > shares_then else 'trimmed' if shares_now < shares_then else 'unchanged'
        # Dollar size of the change at the latest quarter-end price (the previous one for a full sale).
        moved = (shares_now - shares_then) * price if a else -b['value']
        rows.append({'key': key, 'issuer': _title(g['issuer']), 'cusip': g['cusip'], 'option': g['option'],
                     'value': float(a['value']) if a else 0.0, 'previous_value': float(b['value']) if b else 0.0,
                     'weight': float(a['value'] / total * 100) if a and total else 0.0,
                     'shares': float(shares_now), 'previous_shares': float(shares_then),
                     'change': change, 'moved': float(moved),
                     'change_pct': float((shares_now - shares_then) / shares_then * 100) if a and b and shares_then else None})
    tickers, unmapped = _tickers(store, [r['cusip'] for r in sorted(rows, key=lambda r: -max(r['value'], r['previous_value']))], figi)
    for r in rows:
        r['ticker'] = tickers.get(r['cusip'])
    holdings = sorted((r for r in rows if r['value']), key=lambda r: -r['value'])
    changes = sorted((r for r in rows if r['change'] in {'new', 'added', 'trimmed', 'sold'} and r['moved']), key=lambda r: -abs(r['moved']))
    count = lambda kind: sum(1 for r in rows if r['change'] == kind)
    return {
        'manager': latest['manager'], 'quarter': latest['quarter'], 'previous_quarter': previous['quarter'],
        'filed': latest['disclosed'], 'source': latest['source_url'], 'complete': complete,
        'total': float(total), 'previous_total': float(prior_total), 'positions': len(holdings),
        'counts': {k: count(k) for k in ('new', 'added', 'trimmed', 'sold', 'unchanged')},
        'holdings': holdings, 'changes': changes, 'unmapped': unmapped,
        'notes': [n for n in (latest.get('value_note'), ) if n] +
                 ([] if complete else ['Some positions were kept confidential, so new and sold positions can’t be told apart from omitted ones.']),
        'coverage': 'US-listed stocks, options and convertible bonds as of the quarter’s last day. Not cash, short sales, bonds or non-US holdings.',
        '_latest': latest, '_previous': previous,
    }


def _tickers(store, cusips, figi):
    """CUSIP to ticker: confirmed mappings first, then OpenFIGI (cached; a few hundred per build)."""
    confirmed = load(store, 'cusips', {})
    cache = load(store, 'cusip-figi', {})
    out, todo = {}, []
    for c in dict.fromkeys(cusips):
        if c in confirmed:
            out[c] = confirmed[c]['ticker']
        elif c in cache:
            out[c] = cache[c]['ticker'] or None
        else:
            todo.append(c)
    lookup = figi or _figi
    batches = [todo[i:i + FIGI_BATCH] for i in range(0, len(todo), FIGI_BATCH)]
    done = 0
    for batch in batches[:FIGI_REQUESTS]:
        try:
            found = lookup(batch)
        except ValueError:
            break  # Rate limited or offline: the rest stays unmapped until the next open.
        for c in batch:
            ticker = found.get(c) or ''
            cache[c] = {'ticker': ticker, 'source': 'OpenFIGI', 'checked': now()}
            out[c] = ticker or None
        done += len(batch)
    if done:
        save(store, 'cusip-figi', cache)
    return out, len(todo) - done


def _figi(batch):
    body = json.dumps([{'idType': 'ID_CUSIP', 'idValue': c, 'exchCode': 'US'} for c in batch]).encode()
    request = Request(FIGI_URL, data=body, headers={'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=20) as response:
            answer = json.loads(response.read(2_000_000))
    except Exception as exc:  # noqa: BLE001 - any network failure leaves the batch for later
        raise ValueError(f'OpenFIGI unavailable: {exc}') from None
    found = {}
    for c, item in zip(batch, answer):
        data = item.get('data') or []
        if data and data[0].get('ticker'):
            found[c] = data[0]['ticker'].replace('/', '-').upper()
    return found


SMALL = {'of', 'and', 'the', 'for', 'de', 'a'}
KEEP = {'ETF', 'SPDR', 'REIT', 'LP', 'LLC', 'PLC', 'NV', 'SA', 'AG', 'ADR', 'US', 'USA', 'II', 'III', 'S&P', 'ETN', 'NA', 'HLDGS', 'TR', 'INC'}


def _title(name):
    """SEC names come in capitals ('APPLE INC'); show them the way people write them ('Apple Inc')."""
    name = str(name).strip()
    if name != name.upper():
        return name
    words = []
    for i, w in enumerate(name.split()):
        bare = w.strip('.,/()')
        if bare in KEEP - {'INC', 'HLDGS', 'TR'} or (len(bare) <= 3 and not bare.isalpha()):
            words.append(w)
        elif i and w.lower() in SMALL:
            words.append(w.lower())
        else:
            words.append(w[:1] + w[1:].lower())
    return ' '.join(words)
