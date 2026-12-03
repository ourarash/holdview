"""Recorded provider activity, separate from the agent's private reasoning."""
from __future__ import annotations

import json

from .store import now


def activity_update(store, job, role, activity):
    """Merge tool lifecycle updates for display and keep every reported event on disk."""
    stamp = now()
    row = {key: value for key, value in activity.items() if value is not None and value != ''}
    row.update(role=role, at=stamp)
    log = job.setdefault('activity_log', f'reviews/runs/activity-{job["id"]}.jsonl')
    path = store.path(log)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a', encoding='utf-8') as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    rows = job.setdefault('activities', [])
    existing = next((item for item in reversed(rows) if item['role'] == role and row.get('id') and item.get('id') == row['id']), None)
    if existing is None:
        existing = {'key': f'{role}:{row.get("id") or len(rows)}', 'started_at': stamp}
        rows.append(existing)
    # Preserve known start details when a completion only supplies an ID and output.
    existing.update(row)
    for field in ('output', 'text'):
        if len(str(existing.get(field, ''))) > 12_000:
            existing.update({field: str(existing[field])[:12_000], field + '_truncated': True})
    job['last_event_at'] = stamp
    call = job.get('agent_calls', {}).get(role)
    if call is not None:
        call['last_event_at'] = stamp


def save_run(store, job):
    """Keep progress/identity available when a completed run is opened after restart."""
    store.write(f'reviews/runs/{job["id"]}.json', json.dumps(job, ensure_ascii=False))
