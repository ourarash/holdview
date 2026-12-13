"""Fetchable evidence gaps, explicit skips and source-backed completion."""
import json
import re
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlparse

from .store import digest, now
from .evidence_matches import load_matches, validate_match, confirmed_match, date_fits

REQUEST_TTL_DAYS = 14

SOURCES = {
    'merrill_holdings': ('positions', ['Merrill → Download/Export → Spreadsheets and text', 'Select Holdings, both accounts and Close of business', 'Click Download yourself']),
    'merrill_lots': ('lots', ['Merrill → Download/Export → Spreadsheets and text → Security', 'Check Tax lots only; select both accounts and the same COB date as Holdings', 'Click Download yourself']),
    'merrill_activity': ('transactions', ['Merrill → Download/Export → Activity', 'Select both accounts and the missing date range', 'Click Download yourself']),
    'merrill_realized': ('realized', ['Merrill → Download/Export → Realized gain/loss → Tax lots', 'Choose the tax year and both accounts', 'Click Download yourself']),
    'merrill_research': ('research', ['Merrill → Research → search the ticker', 'Open the newest BofA, CFRA or Morningstar report and check its date', 'Click Download yourself']),
    'web': ('web', ['Open the linked original source', 'Save the relevant document and confirm its ticker and date in the inbox']),
    'SEC': ('filings', ['Use Fetch SEC filings; set your name and contact email if required']),
}


def _load(store, path, default):
    target = store.path(path)
    return json.loads(target.read_text()) if target.exists() else default


def research_matches(store, ticker):
    return [row for row in store.rows('research/index.csv') if ticker in row.get('tickers', '').split(',')
            or re.match(re.escape(ticker) + r'(?:\W|$)', row['name'].upper())]


def ingest_requests(store, answer, *, ticker='', requested_by='', allowed_tickers=None, persist=True):
    """Invalid suggestions are retained as a note, not turned into fetch actions."""
    matches = list(re.finditer(r'```holdview-evidence\s*\n(.*?)```', answer, re.S))
    if not matches:
        if '```holdview-evidence' in answer:
            return answer.split('```holdview-evidence',1)[0], [], ['An incomplete evidence block was not added.']
        return answer, [], []
    if len(matches) != 1:
        return re.sub(r'```holdview-evidence\s*\n(.*?)```', '', answer, flags=re.S), [], ['Multiple evidence blocks were not added; this needs one validated list.']
    match = matches[0]
    prose = answer[:match.start()] + answer[match.end():]
    notes, accepted = [], []
    try:
        raw = json.loads(match[1])['evidence_requests']
        if not isinstance(raw, list) or len(raw) > 10:
            raise ValueError('at most ten requests')
    except (ValueError, TypeError, KeyError):
        return prose, [], ['Evidence suggestions had an invalid structure and were not added.']
    for row in raw:
        try:
            symbol = row.get('ticker') or ticker
            source = row['source']
            if source not in SOURCES or not re.fullmatch(r'[A-Z0-9.^-]{1,25}', symbol):
                raise ValueError('unknown source or ticker')
            if allowed_tickers is not None and symbol not in allowed_tickers:
                raise ValueError('ticker is outside the supplied portfolio')
            if not all(isinstance(row.get(key), str) and 0 < len(row[key]) <= 1200 for key in ('need', 'why')):
                raise ValueError('need and why are required')
            if re.search(r'\d', row['why']):
                raise ValueError('unverified numeric reason; displayed position figures come from code')
            url = row.get('url', '')
            if source == 'web' and (urlparse(url).scheme != 'https' or url not in prose):
                raise ValueError('web requests need a cited original HTTPS URL')
            if url and (urlparse(url).scheme != 'https' or not urlparse(url).hostname):
                raise ValueError('source matches need an original HTTPS URL')
            criteria = validate_match(row.get('match'), source, store.today())
            affects = row.get('affects', ['bull','bear','risk'])
            if not isinstance(affects, list) or not affects or set(affects) - {'bull','bear','risk'}:
                raise ValueError('unknown review pass')
            kind = SOURCES[source][0]
            accepted.append({'id':digest(json.dumps([symbol, source, row['need'], requested_by, url, criteria], sort_keys=True))[:20], 'ticker':symbol,
                             'type':kind, 'source':source, 'url':url, 'match':criteria, 'need':row['need'], 'why':row['why'],
                             'affects':affects, 'requested_by':requested_by, 'created':now(), 'status':'open'})
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            notes.append('Evidence suggestion not added: ' + str(exc))
    if persist:
        save_requests(store, accepted)
    return prose, accepted, notes


PROMPT = '''\nAlongside the prose Missing evidence, optionally return one fenced holdview-evidence JSON object:
{"evidence_requests":[{"ticker":"TICKER","need":"One concrete document","why":"How this could change the decision, without numeric claims; code adds verified position figures","source":"merrill_research","url":"","affects":["bear","risk"]}]}.
Use only merrill_holdings, merrill_lots, merrill_activity, merrill_realized, merrill_research, web, or SEC.
Optionally include match with provider, title, not_before and not_after (YYYY-MM-DD) to identify a specific document, or tax_year for merrill_realized.
For SEC filing links specify match.filing_form (10-Q, 10-K, 8-K, 20-F or 6-K); use web with an exact cited URL when the original document is essential.
Specific provider/title requests require the user to confirm the matching PDF. Do not present any other same-ticker report as a substitute.
For web, cite the exact original HTTPS URL in the prose too. Request only things available at that source.
For a holding review, also include decision_contexts in that same JSON object:
[{"ticker":"TICKER","close_call":true,"disagreement":true,"basis":"An exact passage from your prose explaining the close decision or material reviewer disagreement"}].
Use true only when your synthesis explicitly establishes that judgment, false when it does not, and null when unassessed.
Include an exact prose passage for every true judgment. These are labeled agent judgments, not confidence probabilities.
For overviews/briefs, omit decision_contexts unless the supplied evidence supports the assessment.
Use [] when nothing worth fetching could change the decision. Never invent a request just to fill the section.
'''


def requests_view(store, portfolio=None):
    from .portfolio import portfolio as calculate
    p = portfolio if portfolio is not None else calculate(store, raw=True)
    today = store.today()
    holdings = {row['ticker']: row for row in p['holdings']}
    accounts = {(a['broker'], a['account']):a for a in store.rows('accounts.csv')}
    with store.lock:
        saved = _load(store, 'evidence/requests.json', {})
        skips = _load(store, 'evidence/skips.json', {})
        confirmations = load_matches(store)
        report_index = store.rows('research/index.csv')
        imports = {r['hash']:r for r in store.rows('exports/imports.csv')}
        realized = store.rows('realized.csv')
        def add(symbol, source, need, why, affects, condition):
            kind = SOURCES[source][0]
            ident = digest(json.dumps(['code', symbol, kind, condition]))[:20]
            saved.setdefault(ident, {'id':ident,'ticker':symbol,'type':kind,'source':source,'url':'','need':need,'why':why,
                                     'affects':affects,'requested_by':'code','created':now(),'status':'open'})
            if saved[ident]['status']=='open':
                saved[ident].update(need=need, why=why)
        cutoff = today - timedelta(days=30)
        for symbol, h in holdings.items():
            if h['asset_type'] in {'cash','money_market'} or h.get('active_ticker') in {False, 'false'}:
                continue
            if not h['lots'] or any(not lot['reconciled'] for lot in h['lots']):
                add(symbol, 'merrill_lots', 'Current tax lots for ' + symbol, 'Lot-level tax impact is unavailable until lots reconcile with holdings.', ['risk'], p['snapshot']['id'])
            covered = activity_complete(store, accounts.values(), today)
            if not covered:
                # Keyed to the imported snapshot, not today's date, so one open request
                # per holding persists instead of a new copy appearing every day.
                add(symbol, 'merrill_activity', 'Recent account activity for ' + symbol, 'Recent purchases and reinvestments are needed for the wash-sale check.', ['risk'], p['snapshot']['id'])
            dates = [a.get('as_of','') for a in h['accounts']]
            if not dates or not min(dates) or min(dates) < (today-timedelta(days=14)).isoformat():
                add(symbol, 'merrill_holdings', 'Fresh holdings for ' + symbol, 'The saved position is older than the session cadence or has no date.', ['risk'], min(dates, default=''))
            reports = research_matches(store, symbol)
            verified = [m for m in confirmations.values() if m.get('kind')=='research' and m['ticker']==symbol
                        and (today-timedelta(days=365)).isoformat() <= m.get('report_date','') <= today.isoformat()
                        and any(r['path']==m['path'] and r['hash']==m['hash'] for r in report_index)]
            if not verified:
                candidate = any((today-timedelta(days=365)).isoformat() <= r.get('report_date','') <= today.isoformat() for r in reports)
                add(symbol, 'merrill_research', ('Confirm a saved research report for ' if candidate else 'A dated research report for ') + symbol,
                    'A saved PDF may already answer this. Confirm it against the request before downloading another report.' if candidate else 'No recent confirmed report is available to check the current thesis.', ['bull','bear'], today.year)
        for row in store.rows('calendar.csv'):
            if row['status'] == 'estimated' and row['date'] >= today.isoformat() and row['ticker'] in holdings:
                ident = digest('earnings'+row['ticker']+row['date'])[:20]
                saved.setdefault(ident, {'id':ident,'ticker':row['ticker'],'type':'earnings','source':'web','url':row['source'],
                    'need':'Confirm the earnings date','why':'The saved date is estimated; the re-check schedule depends on it.',
                    'affects':['bull','bear','risk'],'requested_by':'code','created':now(),'status':'open'})
        # Open requests do not pile up: an older code request superseded by a newer one
        # for the same holding and kind, or any request left open past
        # REQUEST_TTL_DAYS, expires (its history stays in requests.json).
        newest = {}
        for request in saved.values():
            if request['requested_by'] == 'code' and request['status'] == 'open':
                key = (request['ticker'], request['type'])
                if request.get('created', '') > newest.get(key, ''):
                    newest[key] = request.get('created', '')
        stale_before = (today - timedelta(days=REQUEST_TTL_DAYS)).isoformat()
        for request in saved.values():
            if request['ticker'] not in holdings and request['requested_by'] == 'code':
                request['status'] = 'expired'
            if request['status'] == 'open' and (
                    request.get('created', '')[:10] < stale_before
                    or (request['requested_by'] == 'code' and request.get('created', '') < newest.get((request['ticker'], request['type']), ''))):
                request.update(status='expired', expired=now())
            if request['status'] != 'open':
                continue
            symbol, kind = request['ticker'], request['type']
            h = holdings.get(symbol)
            match = confirmed_match(store, request, report_index, confirmations)
            matches = [match] if match else []
            criteria = request.get('match', {})
            if not matches and kind in {'research','web'} and request.get('url') and not (criteria.get('provider') or criteria.get('title')):
                matches = [{'path':r['path'],'hash':r['hash']} for r in research_matches(store,symbol)
                           if r.get('source_url')==request['url'] and r['uploaded']>=request['created'] and date_fits(request,r.get('report_date',''),today)]
            if kind=='research' and request['requested_by']=='code' and not matches:
                matches = [{'path':m['path'],'hash':m['hash']} for m in confirmations.values() if m.get('kind')=='research' and m['ticker']==symbol
                           and date_fits(request,m.get('report_date',''),today) and any(r['path']==m['path'] and r['hash']==m['hash'] for r in report_index)]
            if kind == 'filings' and not matches and not (criteria.get('provider') or criteria.get('title')) and (criteria.get('filing_form') or request.get('url')):
                refreshed=any(r['ticker']==symbol and r.get('checked_at','')>=request['created'] for r in store.rows('filings/status.csv'))
                filings=[r for r in store.rows('filings/events.csv') if r['ticker']==symbol
                         and (not criteria.get('filing_form') or r['form']==criteria['filing_form'])
                         and (not request.get('url') or r['url']==request['url']) and date_fits(request,r['date'],today)]
                if refreshed and filings:
                    request.update(status='fetched',attachments=[],resolved=now(),resolution='Requested filing links refreshed')
            if kind=='realized':
                rows=[r for r in realized if r.get('ticker')==symbol and r.get('source_hash') in imports
                      and imports[r['source_hash']]['kind']=='realized' and imports[r['source_hash']]['created']>=request['created']
                      and (not criteria.get('tax_year') or r['sold'][:4]==str(criteria['tax_year']))
                      and criteria.get('not_before','')<=r['sold']<=criteria.get('not_after','9999')]
                if rows:
                    request.update(status='fetched', attachments=[], resolved=now(), source_hashes=sorted({r['source_hash'] for r in rows}),
                                   realized_rows=len(rows),resolution='New realized lot records imported for this ticker; an absent row is not a zero')
            if kind == 'earnings' and any(r['ticker'] == symbol and r['status'] == 'confirmed' and r['date'] >= today.isoformat() and r.get('confirmed_at','') >= request['created'] for r in store.rows('calendar.csv')):
                request.update(status='fetched', attachments=[], resolved=now())
            if matches:
                request.update(status='fetched', attachments=[matches[-1]], resolved=now())
            elif h and kind == 'lots' and h['lots'] and all(l['reconciled'] for l in h['lots']):
                request.update(status='fetched', attachments=[], resolved=now())
            elif h and kind == 'positions' and h['accounts'] and all(a.get('as_of','') >= (today-timedelta(days=14)).isoformat() for a in h['accounts']):
                request.update(status='fetched', attachments=[], resolved=now())
            elif kind == 'transactions' and h and activity_complete(store, accounts.values(), today):
                request.update(status='fetched', attachments=[], resolved=now())
        store.write('evidence/requests.json', json.dumps(saved))
        cards = []
        minor_pct = Decimal(str(p['settings'].get('minor_position_pct', 1.5)))
        in_review = {q['ticker'] for q in p.get('queue') or [] if q.get('needs_attention')}
        reviews = store.records('reviews')
        for request in saved.values():
            if request['status'] not in {'open','fetched'} or skips.get(request['type'],0) >= 3:
                continue
            h = holdings.get(request['ticker'], {})
            weight = h.get('weight_total')
            if request['requested_by'] == 'code' and (
                    (weight is not None and weight < minor_pct) or request['ticker'] not in in_review):
                # Routine paperwork shows only for holdings up for a decision now and
                # big enough for it to matter; agent requests from a brief always show.
                continue
            close = 1 + int(any(l.get('term') == 'short' and l.get('days_to_long_term') is not None and l['days_to_long_term'] <= 30 for l in h.get('lots',[])))
            latest = next((r for r in reviews if r.get('kind') == 'review' and r.get('ticker') == request['ticker']), None)
            if request['status'] == 'fetched' and not latest:
                continue
            gain = h.get('gain')
            close += int(gain is not None and gain < 0 and h.get('value') is not None and abs(gain) > h['value'] * Decimal('0.25'))
            close += int(weight is not None and weight >= Decimal(str(p['settings']['position_cap_pct'])) * Decimal('0.9'))
            assessment = next((a for a in ((latest or {}).get('decision_contexts') or []) if isinstance(a,dict) and a.get('ticker') == request['ticker']), None)
            if assessment:
                close += int(assessment.get('close_call') is True) + int(assessment.get('disagreement') is True)
            rank = Decimal(str(weight)) * close if weight is not None else None
            cards.append({**request, 'decision_context':assessment, 'candidate_reports':[r['path'] for r in research_matches(store,request['ticker'])] if request['type'] in {'research','web','filings'} else [], 'review': latest['path'] if latest else None, 'steps':SOURCES[request['source']][1], 'weight':str(weight) if weight is not None else None,
                          'value':str(h['value']) if h.get('value') is not None and h.get('value_complete', True) else None, 'rank':str(rank) if rank is not None else None})
        cards.sort(key=lambda r:(r['rank'] is not None, Decimal(r['rank'] or '-1'), r['status']=='fetched'), reverse=True)
        # One account activity export covers every holding; show a single card for it.
        activity = [c for c in cards if c['requested_by'] == 'code' and c['type'] == 'transactions' and c['status'] == 'open']
        if len(activity) > 1:
            keep = activity[0]
            keep.update(need=f"Recent account activity (covers {len(activity)} holdings under review)",
                        covers=[c['ticker'] for c in activity])
            cards = [c for c in cards if c is keep or c not in activity]
        return {'requests':cards, 'suppressed':{k:v for k,v in skips.items() if v>=3}}


def skip_request(store, ident):
    with store.lock:
        saved = _load(store, 'evidence/requests.json', {})
        if ident not in saved:
            raise ValueError('this needs a saved evidence request')
        row = saved[ident]
        if row['status'] != 'skipped':
            skips = _load(store, 'evidence/skips.json', {})
            skips[row['type']] = skips.get(row['type'],0)+1
            store.write('evidence/skips.json', json.dumps(skips))
        row['status']='skipped'
        store.write('evidence/requests.json', json.dumps(saved))
    return {'message':'Skipped; your preference is saved'}


def reset_type(store, kind):
    if kind not in {v[0] for v in SOURCES.values()} | {'earnings'}:
        raise ValueError('this needs a known request type')
    with store.lock:
        skips = _load(store, 'evidence/skips.json', {})
        skips.pop(kind, None)
        store.write('evidence/skips.json', json.dumps(skips))
        saved = _load(store, 'evidence/requests.json', {})
        for row in saved.values():
            if row['type'] == kind and row['status'] == 'skipped':
                row['status'] = 'open'
        store.write('evidence/requests.json', json.dumps(saved))
    return {'message':'Suggestions enabled again'}


def mark_used(store, ident, review_path):
    with store.lock:
        saved = _load(store, 'evidence/requests.json', {})
        if ident not in saved:
            return
        row = saved[ident]
        row.update(status='used', rerun=review_path, used_at=now())
        store.write('evidence/requests.json', json.dumps(saved))


def rerun_data(store, ident):
    from .weekly import review_defaults
    cards = requests_view(store)['requests']
    row = next((r for r in cards if r['id'] == ident), None)
    if not row or row['status'] != 'fetched':
        raise ValueError('this needs imported matching evidence before re-running')
    reviews = store.records('reviews')
    original = next((r for r in reviews if r.get('kind') == 'review' and r['path'] == row['requested_by']), None)
    original = original or next((r for r in reviews if r.get('kind') == 'review' and r.get('ticker') == row['ticker']), None)
    if not original:
        raise ValueError('this needs a saved holding review; start its first review instead')
    attachments = []
    for source in original.get('attachments', []):
        item = {k:v for k,v in source.items() if k in {'path','page','hash'}}
        if source.get('selection'):
            from .store import read_record
            _, frozen = read_record(store.path(original['evidence']))
            payload = json.loads(frozen.split('```json\n',1)[1].split('```',1)[0])
            selected = next((a for a in payload.get('attachments',[]) if a['path']==source['path'] and a.get('page')==source.get('page')), None)
            if not selected or not selected.get('text'):
                raise ValueError('this needs the originally selected PDF passage reattached; run a full review instead')
            item['selection'] = selected['text']
        attachments.append(item)
    # Whole imported documents replace any earlier page-limited reference to the same file.
    new_paths = {a['path'] for a in row.get('attachments', [])}
    attachments = [a for a in attachments if a['path'] not in new_paths] + row.get('attachments', [])
    return {**review_defaults(store), 'ticker':row['ticker'], 'reuse_review':original['path'],
            'rerun_roles':row['affects'], 'evidence_request':ident, 'attachments':attachments,
            'question':'Update the affected perspectives using the newly imported evidence: '+row['need']}


def activity_complete(store, accounts, today):
    """A min/max envelope cannot establish that intermediate days are covered."""
    coverage = store.rows('activity-coverage.csv')
    cutoff = today - timedelta(days=30)
    accounts = list(accounts)
    for account in accounts:
        ranges = sorted((date.fromisoformat(r['start']), date.fromisoformat(r['end'])) for r in coverage
                        if (r['broker'],r['account']) == (account['broker'],account['account']))
        if not coverage:
            start, end = account.get('transactions_from'), account.get('transactions_through')
            ranges = [(date.fromisoformat(start),date.fromisoformat(end))] if start and end else []
        through = cutoff - timedelta(days=1)
        for start, end in ranges:
            if end < cutoff:
                continue
            if start > through + timedelta(days=1):
                break
            through = max(through, end)
        if through < today:
            return False
    return bool(accounts)


def save_requests(store, requests):
    if not requests:
        return
    with store.lock:
        saved = _load(store, 'evidence/requests.json', {})
        saved.update({row['id']:row for row in requests})
        store.write('evidence/requests.json', json.dumps(saved))
