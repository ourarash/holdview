"""A derived findings queue with durable, user-owned review history."""
from datetime import date, timedelta
import json
import re
from urllib.parse import quote

from .events import portfolio_events
from .portfolio import portfolio
from .portfolio_audit import audit, facts, finding, section
from .store import digest, now, markdown_record, read_record, uid


FIELDS = ['id', 'class', 'first_seen', 'last_seen', 'last_state', 'last_state_at', 'decision', 'until', 'baseline', 'policy_hash', 'case', 'reason', 'updated', 'needs_review']
HISTORY = ['at', 'id', 'type', 'from_state', 'to_state', 'decision', 'measures', 'note']


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), default=str)


def append_history(store, rows):
    """Add rows to the append-only history; existing rows are never rewritten."""
    for row in rows:
        store.append('findings/history.csv', {key: row.get(key, '') for key in HISTORY})


def meaningful(item, baseline, settings):
    if item.get('class') == 'manual':
        return False
    current = item['measures']
    if not baseline:
        return bool(current)
    if item['kind'] == 'concentration':
        return (current.get('cap') != baseline.get('cap') or
                (baseline.get('weight') is None and current.get('weight') is not None) or
                current.get('newest_acquisition', '') > baseline.get('newest_acquisition', '') or
                (current.get('weight') is not None and baseline.get('weight') is not None and
                 current['weight'] - baseline['weight'] > float(settings.get('resurface_points', 2))))
    if item['kind'] == 'classify':
        return bool(set(current.get('tickers', [])) - set(baseline.get('tickers', [])))
    if item['kind'] == 'data':
        return current.get('as_of') != baseline.get('as_of') or set(current.get('issues', [])) - set(baseline.get('issues', [])) != set()
    return current.get('event_id') != baseline.get('event_id')


def _events(store, p, checks):
    rows = []
    weights = {h['ticker']: float(h.get('weight_total') or 0) for h in p['holdings']}
    concentrated = {t for i in checks if i['kind'] == 'concentration' and i['state'] == 'active' for t in i['tickers']}
    today = store.today()
    for event in portfolio_events(store, p, kinds={'filing', 'tax_lot'}):
        ticker, kind = event['ticker'], event['kind']
        # Price/import changes and ordinary headlines are context. Findings need
        # a failing portfolio check or a specific issue that warrants review.
        if kind in {'cap', 'news', 'position'}:
            continue
        if kind == 'filing':
            try:
                occurred = date.fromisoformat(str(event.get('date', ''))[:10])
            except ValueError:
                continue
            if not today - timedelta(days=7) <= occurred <= today:
                continue
        if kind == 'filing' and not event.get('serious'):
            continue
        if kind == 'tax_lot' and ticker not in concentrated:
            continue
        accounts = []
        if kind == 'tax_lot':
            kind = 'ltcg_wait'
            identity = ':'.join(['ltcg_wait', ticker] + [quote(str(event[k]), safe='') for k in ('broker', 'account', 'lot_id')])
            accounts = [{'broker': event['broker'], 'account': event['account']}]
            event_id = event['long_term_on']
        elif kind == 'filing':
            identity = f'filing:{ticker}:{event["accession"]}'
            event_id = event['accession']
        else:
            continue
        weight = weights.get(ticker, 0)
        priority = 'P0' if event.get('serious') and weight >= float(p['settings'].get('minor_position_pct', 1.5)) else 'P1'
        item = finding(identity, kind, f'{ticker} · {event["title"]}', priority, 'active', event['title'],
                       tickers=[ticker], accounts=accounts, measures={'event_id': event_id}, as_of=event['date'])
        item.update({'class': 'event', 'sources': [{'kind': 'event', 'name': event['kind'], 'url': event.get('source_url', '')}],
                     'facts_section': '', 'event': event})
        rows.append(item)
    return rows


def _data_dates(item, p):
    if item['kind'] == 'filing':
        return {'Filed': [str(item.get('as_of') or '')[:10]]}
    keys = {(a['broker'], a['account']) for a in item.get('accounts', [])}
    all_accounts = p['snapshot']['accounts']
    accounts = [a for a in all_accounts if not keys or (a['broker'], a['account']) in keys]
    # Every account contributes to the total used for concentration weights.
    if item['kind'] == 'concentration':
        accounts = all_accounts
    selected = {(a['broker'], a['account']) for a in accounts}
    dates = {'Holdings': sorted({a.get('as_of') or '' for a in accounts}) or ['']}
    if item['kind'] in {'data', 'concentration'}:
        positions = [a for h in p['holdings'] for a in h['accounts']
                     if (a['broker'], a['account']) in selected and a.get('asset_type') not in {'cash', 'money_market'}]
        if positions:
            tickers = set(item.get('tickers') or [])
            focused = [a for h in p['holdings'] if h['ticker'] in tickers for a in h['accounts']
                       if (a['broker'], a['account']) in selected and a.get('asset_type') not in {'cash', 'money_market'}] if item['kind'] == 'concentration' and tickers else positions
            price_dates = sorted({str(a.get('price_as_of') or '')[:10] if a.get('price') is not None else '' for a in (focused or positions)})
            dates['Prices'] = price_dates
            if item['kind'] == 'concentration' and focused:
                all_dates = sorted({str(a.get('price_as_of') or '')[:10] if a.get('price') is not None else '' for a in positions})
                if all_dates != price_dates:
                    dates['Other portfolio prices'] = all_dates
    uses_lots = (item['kind'] == 'ltcg_wait' or
                 item['kind'] == 'data' and any(c['kind'] == 'lots' and c['status'] != 'optional' for c in item.get('data_checks', [])) or
                 item['kind'] == 'concentration' and bool(item.get('lots')))
    if uses_lots:
        lot_accounts = [a for a in accounts if not keys or (a['broker'], a['account']) in keys]
        dates['Tax lots'] = sorted({a.get('lots_as_of') or '' for a in lot_accounts}) or ['']
    return dates


def _added_findings(store):
    rows = {}
    folder = store.root / 'findings' / 'added'
    if not folder.is_dir():
        return rows
    for path in sorted(folder.glob('*.md')):
        rel = str(path.relative_to(store.root))
        try:
            meta, body = read_record(path)
        except Exception:
            continue
        identity = str(meta.get('id') or f'manual:{path.stem}')
        priority = meta.get('priority') if meta.get('priority') in {'P0', 'P1', 'P2'} else 'P1'
        title = str(meta.get('title') or path.stem).strip()[:160]
        source = {k: meta.get(k, '') for k in ('source', 'message', 'agent', 'model', 'source_created', 'snapshot', 'as_of')}
        source['review_date'] = str(meta.get('review_date') or meta.get('created') or '')[:10]
        first_line = next((line.strip() for line in body.splitlines() if line.strip() and not line.strip().startswith('#')), '')
        summary = (first_line[:220] + ('…' if len(first_line) > 220 else '')) if first_line else 'Kept from chat'
        sources = [{'kind': 'chat', 'name': source['source']}] if source.get('source') else []
        rows[identity] = {
            'id': identity,
            'class': 'manual',
            'kind': 'agent_suggestion',
            'title': title,
            'priority': priority,
            'state': 'active',
            'reason': summary,
            'tickers': list(meta.get('tickers') or []),
            'accounts': list(meta.get('accounts') or []),
            'measures': {},
            'sources': sources,
            'source': source,
            'quote': body.strip(),
            'data_checks': [],
            'candidates': [],
            'as_of': str(meta.get('as_of') or ''),
            'facts_section': 'portfolio/facts.md',
            'path': rel,
        }
    return rows


def _resolve_chat_source(store, data):
    source = str(data.get('source') or '').strip()
    if not source:
        return {}
    target = store.path(source)
    rel = str(target.relative_to(store.root))
    if target.suffix != '.md' or not (rel.startswith('chats/') or (rel.startswith('cases/') and '/threads/' in rel)):
        raise ValueError('Choose a saved chat turn')
    record, answer = read_record(target)
    if record.get('kind') != 'chat':
        raise ValueError('Choose a chat answer')
    messages = list(record.get('history') or []) + [
        {'role': 'user', 'text': record.get('question', '')},
        {'role': 'assistant', 'text': answer},
    ]
    raw_index = data.get('message')
    index = len(messages) - 1 if raw_index in (None, '') else int(raw_index)
    if not 0 <= index < len(messages) or messages[index].get('role') != 'assistant':
        raise ValueError('Choose an agent reply')
    body = messages[index]['text']
    original = record if index == len(messages) - 1 else None
    source_path = rel
    if original is None and record.get('conversation_id'):
        folder = str(target.parent.relative_to(store.root))
        for turn in store.records(folder):
            if (turn.get('conversation_id') == record['conversation_id'] and
                    len(turn.get('history') or []) + 1 == index and turn['body'].strip() == body.strip()):
                original = turn
                source_path = turn['path']
                break
    original = original or {}
    reported = next((m for m in reversed(original.get('agents') or [])
                     if isinstance(m, dict) and m.get('role') == 'answer'), {})
    snapshot = (original.get('provenance') or {}).get('snapshot', original.get('snapshot', ''))
    return {
        'source': source_path,
        'message': index,
        'agent': original.get('agent') or messages[index].get('agent') or 'unknown',
        'model': original.get('model') or reported.get('model') or 'unknown',
        'snapshot': snapshot,
        'source_created': original.get('created', ''),
    }


def _view(store, p):
    from .cases import list_cases
    checks, _ = audit(store, p)
    sheet = facts(store, checks, p)
    merged = {i['id']: i for i in checks}
    for item in _events(store, p, checks):
        merged.setdefault(item['id'], item)
    for identity, manual in _added_findings(store).items():
        merged.setdefault(identity, manual)
    # Retain the shared producer as provenance on the single concentration row.
    for item in merged.values():
        if item['kind'] == 'concentration' and item['state'] == 'active':
            item['sources'].append({'kind': 'event', 'name': 'cap'})
    prior_rows = store.rows('findings/queue.csv')
    saved = {r['id']: r for r in prior_rows}
    cases = {c['id']: c for c in list_cases(store)}
    stamp = now()
    today = store.today().isoformat()
    policy_hash = digest(store.path('AGENTS.md').read_bytes())
    history = store.rows('findings/history.csv')
    observations = {h['id']: h for h in history if h['type'] == 'observed'}
    past_issues = {h['id'] for h in history if h['type'] == 'observed' and h['to_state'] in {'active', 'unavailable'}}
    added = []
    for identity, prior in list(saved.items()):
        if identity not in merged and identity.startswith('concentration:'):
            ticker = identity.split(':', 1)[1]
            merged[identity] = finding(identity, 'concentration', f'{ticker} · position concentration', 'P0',
                'clear' if p['values_complete'] else 'unavailable',
                'Position is no longer held' if p['values_complete'] else 'Complete values are needed', tickers=[ticker])
    # Passing a check for the first time is not a finding. Preserve previously
    # raised conditions so users can still inspect how a real issue cleared.
    for identity, item in list(merged.items()):
        prior = saved.get(identity, {})
        if item['state'] == 'clear' and identity not in past_issues and not (prior.get('decision') or prior.get('case')):
            del merged[identity]
    for identity, prior in list(saved.items()):
        if identity not in merged and not (prior.get('decision') or prior.get('case')) and (prior['class'] == 'event' or identity not in past_issues):
            del saved[identity]
    output = []
    for identity, item in merged.items():
        item.setdefault('as_of', today)
        item.setdefault('facts_section', 'portfolio/facts.md')
        prior = saved.get(identity)
        record = dict(prior) if prior else {k: '' for k in FIELDS}
        record.update(id=identity, **{'class': item['class']})
        record['first_seen'] = record['first_seen'] or stamp
        record['last_seen'] = record['last_seen'] or stamp
        previous_state = record['last_state']
        observed = observations.get(identity)
        previous_event = json.loads(observed['measures'] or '{}').get('event_id') if observed else None
        baseline = json.loads(record['baseline'] or '{}')
        recurrence = previous_state == 'clear' and item['state'] == 'active'
        new_event = item['class'] == 'event' and previous_event != item['measures'].get('event_id')
        material = meaningful(item, baseline, p['settings']) or recurrence
        linked = cases.get(record.get('case'))
        if linked:
            baseline = baseline or linked.get('baselines', {}).get(identity, {})
            material = meaningful(item, baseline, p['settings']) or recurrence
            if material and item['state'] == 'active' and record.get('needs_review') != '1':
                record['needs_review'] = '1'
                if linked['status'] == 'closed':
                    store.write(f"cases/{linked['id']}/comments/{uid()}.md", markdown_record({'created': stamp, 'author': 'holdview'}, 'This finding warrants another look. The case remains closed until you reopen it.\n\n' + section(item)), immutable=True)
        if (observed or {}).get('to_state', '') != item['state'] or new_event:
            added.append(dict(at=stamp, id=identity, type='observed', from_state=(observed or {}).get('to_state', ''), to_state=item['state'],
                              decision=record['decision'], measures=_json(item['measures']), note='New event occurrence' if new_event else ''))
            record['last_state'] = item['state']
            record['last_state_at'] = stamp
        record['last_state'] = item['state']
        if record['decision'] and material and item['state'] == 'active' and not linked:
            record.update(decision='', until='', baseline=_json(item['measures']))
        if not record['baseline']:
            record['baseline'] = _json(item['measures'])
        if not record['policy_hash']:
            record['policy_hash'] = policy_hash
        quiet = record['decision'] in {'accepted', 'dismissed', 'reviewed', 'resolved'} and not material
        snoozed = record['decision'] == 'snoozed' and record['until'] > today and not material
        in_case = bool(linked) and record['decision'] == 'case' and not (material or record.get('needs_review') == '1')
        seen_day = stamp[:10]
        if prior is None or record != prior or str(prior.get('last_seen', ''))[:10] != seen_day:
            record['last_seen'] = stamp
            saved[identity] = record
        item.update(first_seen=record['first_seen'], last_seen=saved[identity]['last_seen'], last_checked=stamp,
                    data_dates={} if item['class'] == 'manual' else _data_dates(item, p), decision=record['decision'], until=record['until'],
                    case=record.get('case', ''), case_status=(linked or {}).get('status', ''),
                    visible=item['state'] != 'clear' and not (quiet or snoozed or in_case),
                    has_change=bool(record['decision']) and (material or record.get('needs_review') == '1'),
                    detail=(f"### {item['title']}\n\n{item['quote']}" if item['class'] == 'manual' else section(item)),
                    evidence=(item['quote'] if item['class'] == 'manual' else section(item, heading=False)))
        output.append(item)
    if len(saved) != len(prior_rows) or any(saved.get(r['id']) != r for r in prior_rows):
        store.put_rows('findings/queue.csv', list(saved.values()), FIELDS)
    append_history(store, added)
    history += added
    output.sort(key=lambda i: (i['priority'], i['first_seen'], i['id']))
    return dict(findings=output, counts={priority: sum(i['visible'] and i['priority'] == priority for i in output) for priority in ['P0', 'P1', 'P2']},
                cases=list(cases.values()), facts=sheet, history=[h for h in history if h['id'] in merged], snapshot=p['snapshot']['id'])


def view(store, position_state=None):
    with store.lock:
        return _view(store, position_state if position_state is not None else portfolio(store, raw=True))


def add_finding(store, data):
    title = str(data.get('title') or '').strip()[:160]
    if not title:
        raise ValueError('Give the finding a title')
    priority = str(data.get('priority') or 'P1').strip().upper()
    if priority not in {'P0', 'P1', 'P2'}:
        raise ValueError('Choose P0, P1 or P2')
    quote_text = str(data.get('quote') or data.get('text') or '').strip()
    if not quote_text:
        raise ValueError('Select or enter the suggestion text to keep')
    with store.lock:
        p = portfolio(store, raw=True)
        prov = _resolve_chat_source(store, data)
        snap = prov.get('snapshot') or p['snapshot']['id']
        as_of = ''
        if snap:
            dates = [a.get('as_of', '') for a in store.rows(f'snapshots/{snap}-accounts.csv') if a.get('as_of')]
            as_of = min(dates, default='')
        if not as_of:
            dates = [a.get('as_of', '') for a in p['snapshot'].get('accounts', []) if a.get('as_of')]
            as_of = min(dates, default='')
        created = now()
        review_date = (prov.get('source_created') or created)[:10]
        slug = re.sub('[^a-z0-9]+', '-', title.lower()).strip('-')[:48] or 'suggestion'
        stamp = re.sub('[^0-9]', '', created)[:14] or uid()[:8]
        short = uid()[-6:]
        identity = f'manual:{stamp}-{slug}-{short}'
        rel = f'findings/added/{stamp}-{slug}-{short}.md'
        meta = {
            'id': identity,
            'class': 'manual',
            'kind': 'agent_suggestion',
            'title': title,
            'priority': priority,
            'created': created,
            'review_date': review_date,
            'snapshot': snap,
            'as_of': as_of,
            'tickers': [str(t).strip().upper() for t in (data.get('tickers') or []) if str(t).strip()],
            'accounts': list(data.get('accounts') or []),
            **{k: v for k, v in prov.items() if k != 'snapshot'},
        }
        store.write(rel, markdown_record(meta, quote_text), immutable=True)
        result = view(store, p)
        created_item = next((i for i in result['findings'] if i['id'] == identity), None)
        if data.get('create_case') and created_item:
            from .cases import create_case
            created_case = create_case(store, {'finding': identity, 'title': title})
            result = view(store)
            created_item = next((i for i in result['findings'] if i['id'] == identity), created_item)
            return {'finding': created_item, 'case': created_case, **result}
        return {'finding': created_item, **result}


def action(store, data):
    identity, choice = str(data.get('id', '')), str(data.get('action', ''))
    if choice not in {'accept', 'dismiss', 'snooze', 'review', 'resolve', 'reset'}:
        raise ValueError('Choose accept, dismiss, snooze, review, resolve or reset')
    with store.lock:
        result = view(store)
        item = next((i for i in result['findings'] if i['id'] == identity), None)
        if not item:
            raise ValueError('Finding no longer available; refresh the queue')
        if choice == 'review' and item['class'] != 'event':
            raise ValueError('Only events use Reviewed; use Accept for now for a condition')
        if choice == 'resolve' and item['class'] != 'manual':
            raise ValueError('Only agent suggestions use Resolved')
        until = str(data.get('until') or '')
        if choice == 'snooze' and date.fromisoformat(until) <= store.today():
            raise ValueError('Choose a future snooze date')
        rows = store.rows('findings/queue.csv')
        record = next(r for r in rows if r['id'] == identity)
        decision = {'accept': 'accepted', 'dismiss': 'dismissed', 'snooze': 'snoozed', 'review': 'reviewed', 'resolve': 'resolved', 'reset': ''}[choice]
        record.update(decision=decision, until=until if choice == 'snooze' else '', baseline=_json(item['measures']),
                      reason=str(data.get('reason') or ''), updated=now(), needs_review='')
        store.put_rows('findings/queue.csv', rows, FIELDS)
        append_history(store, [dict(at=now(), id=identity, type='action', from_state=item['state'], to_state=item['state'],
                                    decision=decision, measures=_json(item['measures']), note=record['reason'])])
        return view(store)
