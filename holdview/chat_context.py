"""Readable context previews and the actual instructions saved for chat turns."""
import json
import re

from .store import digest, now, read_record


def frozen_pack(store, path):
    _, body = read_record(store.path(path))
    try:
        return json.loads(body.split('```json\n', 1)[1].split('\n```', 1)[0])
    except (IndexError, json.JSONDecodeError):
        raise ValueError('this needs the structured facts saved with this review; this older file contains only text') from None


def preview_context(store, data):
    """Show dates and source labels without rebuilding facts or opening attached files."""
    originals = []
    if data.get('discussion_origin'):
        from .discussions import original_context
        payload, _ = original_context(store, data)
        snapshot = (payload.get('portfolio') or {}).get('snapshot') or {}
        summary = payload.get('portfolio_summary') or {}
        accounts = snapshot.get('accounts', []) if isinstance(snapshot, dict) and 'accounts' in snapshot else summary.get('accounts', [])
        originals = payload.get('attachments') or []
        if payload.get('capture'):
            originals = [*originals, {'name': 'Saved original post'}]
    else:
        snapshots = store.rows('snapshots/index.csv')
        accounts = store.rows(f"snapshots/{snapshots[-1]['id']}-accounts.csv") if snapshots else []

    reports = {r['path']: r['name'] for r in store.rows('research/index.csv')}

    def sources(rows):
        items = []
        for row in rows:
            path = row.get('path') or ''
            name = row.get('label') or row.get('name') or reports.get(path) or path.rsplit('/', 1)[-1]
            if name:
                items.append({'name': name, 'page': row.get('page'), 'selection': bool(row.get('selection'))})
        return items

    return {
        'positions_dates': sorted({row['as_of'] for row in (accounts or []) if row.get('as_of')}),
        'original_sources': sources(originals),
        'attached_sources': sources(data.get('attachments') or []),
    }


def record_turn(store, job, data, prompt, role, agent, model, effort, instructions):
    """Called immediately before the runner, including for turns that later fail."""
    path = f"chats/context-{job['id']}-{re.sub('[^a-z0-9-]', '-', role.lower())}.json"
    origin = dict(data.get('discussion_origin') or {})
    if origin.get('path'):
        target = store.path(origin['path'])
        meta, _ = read_record(target) if target.exists() else ({}, '')
        document = (data.get('_fact_pack') or {}).get('discussion_document') or {}
        origin.update(created=document.get('created') or meta.get('created'), kind=origin.get('kind') or meta.get('kind'))
    store.write(path, json.dumps({'created': now(), 'agent': agent, 'model': model,
        'effort': effort, 'web': bool(data.get('web')), 'question': data.get('question', ''),
        'prompt_card': data.get('prompt_card', ''), 'origin': origin,
        'skills': data.get('skills', []),
        'images': data.get('_image_context', []),
        'evidence': job['provenance']['evidence'], 'instructions': instructions,
        'prompt': prompt}, ensure_ascii=False), immutable=True)
    return path


def describe(store, payload, origin=None, **turn):
    origin = dict(origin or {})
    document = payload.get('discussion_document') or {}
    if origin.get('path'):
        target = store.path(origin['path'])
        meta, _ = read_record(target) if target.exists() else ({}, '')
        origin.setdefault('created', document.get('created') or meta.get('created'))
        origin.setdefault('kind', meta.get('kind'))
        origin['hash'] = document.get('hash') or origin.get('hash')
        origin['current_matches'] = target.is_file() and (not origin['hash'] or digest(target.read_bytes()) == origin['hash'])
    reports = {r['path']: r for r in store.rows('research/index.csv')}
    sources = []
    for scope, rows in [('original', payload.get('attachments') or []),
                        ('added', payload.get('added_for_discussion') or [])]:
        for row in rows:
            path = row.get('path')
            if not path:
                continue
            target = store.path(path)
            known = reports.get(path, {})
            exists = target.is_file()
            matches = exists and (not row.get('hash') or digest(target.read_bytes()) == row['hash'])
            selection = row.get('selection')
            quote = selection if isinstance(selection, str) else row.get('text') if selection else None
            sources.append({k: row.get(k) or known.get(k) for k in ('hash', 'page', 'report_date', 'captured', 'source_url')} | {
                'path': path, 'name': row.get('name') or known.get('name') or target.name,
                'scope': scope, 'selection': bool(selection), 'quote': quote, 'available': matches,
                'status': 'Available' if matches else 'Original file changed' if exists else 'File missing'})
    if payload.get('capture'):
        capture = payload['capture']
        sources.append({'scope': 'original', 'name': 'Saved original post', 'path': '',
            'source_url': capture.get('url'), 'captured': capture.get('created'),
            'text': capture.get('text'), 'available': True, 'status': 'Saved capture'})
    portfolio = payload.get('portfolio') or payload.get('portfolio_summary') or {}
    snapshot = portfolio.get('snapshot') or {}
    return {'origin': origin, 'as_of': payload.get('as_of'), 'sources': sources,
        'portfolio': {'total': portfolio.get('total'), 'as_of': snapshot.get('created') if isinstance(snapshot, dict) else None,
                      'holdings': portfolio.get('holdings') or [], 'values_complete': portfolio.get('values_complete')},
        'policy': payload.get('policy'), 'policy_status': payload.get('policy_status') or {},
        'saved_document': document.get('body'), 'chart': payload.get('chart'), **turn}


def saved_turn(store, path):
    if not re.fullmatch(r'chats/context-[A-Za-z0-9-]+\.json', str(path)):
        raise ValueError('this needs a saved conversation context')
    turn = json.loads(store.path(path).read_text())
    payload = frozen_pack(store, turn['evidence'])
    for record in store.records('chats'):
        role = next((role for role, value in record.get('context_paths', {}).items() if value == path), None)
        if role:
            turn['resolved_model'] = next((m['model'] for m in record.get('agents', []) if m.get('role') == role), None)
            break
    return describe(store, payload, turn.pop('origin', None), saved=True, **turn)
