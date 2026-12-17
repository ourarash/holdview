"""Remove a research file from a stock without destroying it.

The original bytes move to removed/<stamp>/ inside the workspace (outside the file library, so they
stop appearing in lists, search and agent context) together with a record that can put them back.
"""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .store import now, uid

ROOT = 'removed'


def _pdf_row(store, path):
    return next((r for r in store.rows('research/index.csv') if path in (r.get('path'), r.get('location'))), None)


def _web_source(store, path):
    for meta in (store.root / 'research').rglob('*metadata.json'):
        try:
            source = json.loads(meta.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(source, dict) and path in {source.get(k) for k in ('archive', 'reader', 'context')}:
            return source, meta
    return None, None


def _citing_briefs(store, paths):
    """Briefs whose text points at any of these files (plain or URL-encoded)."""
    needles = {p for p in paths if p} | {quote(p) for p in paths if p}
    found = []
    folder = store.root / 'briefs'
    for brief in sorted(folder.glob('*.md')) if folder.is_dir() else []:
        text = brief.read_text(errors='replace')
        if any(n in text for n in needles):
            found.append(brief.stem)
    return found


def removal_plan(store, path):
    """What removing this file would move, and who still cites it."""
    path = str(path or '')
    if not path.startswith('research/'):
        raise ValueError('Only research files can be removed here')
    row = _pdf_row(store, path)
    if row:
        files = [store.path(row['path'])]
        from .inbox import _day
        what = ' '.join(filter(None, [row.get('provider', ''), row.get('report_type', '')]))
        label = ' · '.join(filter(None, [what, _day(row.get('report_date', ''))])) if what else (row.get('name') or Path(row['path']).name)
        return {'kind': 'pdf', 'row': row, 'files': files, 'label': label,
                'cited_by': _citing_briefs(store, [row.get('path', ''), row.get('location', '')])}
    source, meta = _web_source(store, path)
    if source:
        files = [store.path(source[k]) for k in ('archive', 'reader', 'context')] + [meta]
        return {'kind': 'web', 'source': source, 'files': files, 'label': source.get('name') or 'Saved web page',
                'cited_by': _citing_briefs(store, [source.get(k, '') for k in ('archive', 'reader', 'context')])}
    raise ValueError('That file is not a saved research report or page')


def remove_research(store, data):
    plan = removal_plan(store, data.get('path'))
    if data.get('confirmed') is not True:
        return {'label': plan['label'], 'cited_by': plan['cited_by'], 'kind': plan['kind']}
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uid()[-8:]
    folder = store.root / ROOT / stamp
    moves = []
    with store.lock:
        for real in plan['files']:
            if not real.is_file():
                continue
            rel = real.relative_to(store.root)
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(real), str(target))
            moves.append({'from': str(rel), 'to': str(target.relative_to(store.root))})
        if plan['kind'] == 'pdf':
            rows = [r for r in store.rows('research/index.csv') if r.get('path') != plan['row'].get('path')]
            fields = list(dict.fromkeys(k for r in rows + [plan['row']] for k in r))
            store.put_rows('research/index.csv', rows, fields)
        record = {'id': stamp, 'removed': now(), 'label': plan['label'], 'kind': plan['kind'], 'moves': moves,
                  'row': plan.get('row'), 'cited_by': plan['cited_by']}
        (folder / 'record.json').parent.mkdir(parents=True, exist_ok=True)
        (folder / 'record.json').write_text(json.dumps(record, indent=2))
    return {'id': stamp, 'label': plan['label'], 'message': f"Removed {plan['label']}"}


def restore_research(store, ident):
    ident = str(ident or '')
    folder = (store.root / ROOT / ident).resolve()
    if not ident or not folder.is_relative_to((store.root / ROOT).resolve()) or not (folder / 'record.json').is_file():
        raise ValueError('That removal cannot be found')
    record = json.loads((folder / 'record.json').read_text())
    with store.lock:
        for move in record['moves']:
            source, target = store.root / move['to'], store.root / move['from']
            if target.exists():
                raise ValueError(f"{move['from']} already exists again, so nothing was restored")
        for move in record['moves']:
            target = store.root / move['from']
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(store.root / move['to']), str(target))
        if record['kind'] == 'pdf' and record.get('row'):
            rows = store.rows('research/index.csv') + [record['row']]
            store.put_rows('research/index.csv', rows, list(dict.fromkeys(k for r in rows for k in r)))
        shutil.rmtree(folder)
    return {'message': f"Restored {record['label']}"}
