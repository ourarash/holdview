"""Durable, provider-visible research conversations (never private reasoning)."""
from __future__ import annotations

import json
from uuid import uuid4

from .store import now

VISIBLE_EVENTS = {
    'provider.status', 'response.delta', 'response.completed', 'activity.updated',
    'progress.delta', 'warning', 'error', 'turn.completed', 'call.completed',
    'input.batch',
}


def start_thread(store, job, role, agent, prompt):
    ident = uuid4().hex
    base = f'reviews/runs/thread-{job["id"]}-{ident}'
    # Large, exact inputs are fetched only when inspected, never on every poll.
    store.write(base + '.txt', prompt)
    thread = {
        'id': ident, 'role': role, 'agent': agent, 'started_at': now(),
        'prompt_path': base + '.txt', 'event_path': base + '.jsonl',
    }
    job.setdefault('threads', []).append(thread)
    return thread


def record_event(store, thread, event):
    if event.get('type') not in VISIBLE_EVENTS:
        return
    row = {**event, 'at': now()}
    with store.path(thread['event_path']).open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    thread['last_event_at'] = row['at']


def read_thread(store, thread):
    """Fold streamed chunks and tool lifecycles into ordered, complete items."""
    result = {**thread, 'items': []}
    items, indexed, pending = result['items'], {}, None
    path = store.path(thread['event_path'])
    for line in path.read_text().splitlines() if path.is_file() else []:
        try:
            event = json.loads(line)
        except ValueError:
            continue  # A stopped process can leave one partial final line.
        kind, stamp = event.get('type'), event.get('at')
        for key in ('thread_id', 'turn_id', 'model'):
            if event.get(key):
                result[key] = event[key]
        if kind == 'provider.status':
            result['status'] = event['phase']
        elif kind == 'input.batch':
            result['input_coverage'] = {k: v for k, v in event.items() if k not in {'type', 'input'}}
        elif kind in {'response.delta', 'response.completed'}:
            key = event.get('item_id')
            item = indexed.get(('message', key)) if key else pending
            if item is None and pending and pending['status'] == 'streaming' and pending.get('_anonymous'):
                item = pending
            if item is None:
                item = {'kind': 'message', 'text': '', 'at': stamp, 'status': 'streaming',
                        'id': key or f'message-{len(items)}', '_anonymous': not key}
                items.append(item)
            if key:
                indexed['message', key] = item
            if kind == 'response.delta':
                item['text'] += str(event.get('text', ''))
                pending = item
            else:
                item.update(text=event.get('text', ''), status='completed',
                            phase=event.get('phase') or 'final_answer')
                pending = None
        elif kind == 'activity.updated':
            activity = event.get('activity') or {}
            key = activity.get('id')
            item = indexed.get(('tool', key)) if key else None
            if item is None:
                item = {'at': stamp, 'kind': 'tool', 'id': key or f'tool-{len(items)}'}
                items.append(item)
                if key:
                    indexed['tool', key] = item
            item.update({k: v for k, v in activity.items() if v is not None and v != ''})
            item['activity_kind'] = item.get('activity_kind') or activity.get('kind')
            item['kind'] = 'tool'
        elif kind == 'call.completed':
            text = event.get('text', '')
            finals = [i for i in items if i['kind'] == 'message' and i.get('phase') == 'final_answer']
            if text and text.strip() != '\n\n'.join(i['text'] for i in finals).strip():
                if pending and pending['text'].strip() == text.strip():
                    pending.update(status='completed', phase='final_answer')
                else:
                    items.append({'kind': 'message', 'id': 'result', 'at': stamp,
                                  'text': text, 'status': 'completed', 'phase': 'final_answer'})
            result['status'] = 'completed'
        elif kind in {'progress.delta', 'warning', 'error'}:
            items.append({'kind': kind, 'id': f'event-{len(items)}', 'at': stamp,
                          'text': event.get('text') or event.get('message', '')})
            if kind == 'error':
                result['status'] = 'failed'
        elif kind == 'turn.completed':
            result['status'] = event.get('status')
    for item in items:
        item.pop('_anonymous', None)
    if result.get('input_coverage', {}).get('status') != 'completed' and result.get('input_coverage') and result.get('status') == 'completed':
        result['status'] = 'working'
    return result
