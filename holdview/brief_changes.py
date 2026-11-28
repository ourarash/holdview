"""Agent brief updates with exact history, explicit acceptance and guarded Undo."""
import difflib
import json

import yaml

from .store import digest, markdown_record, now, uid

MARKER='<!-- holdview-original -->\n'


def _load(store):
    path=store.path('briefs/changes.json')
    return json.loads(path.read_text()) if path.exists() else {}


def _write(store, rows):
    store.write('briefs/changes.json',json.dumps(rows))


def _history(store,ticker,ident,text):
    path=f'reviews/brief-history-{ticker}-{ident}.md'
    header=markdown_record({'kind':'brief_history','ticker':ticker,'created':now(),'hash':digest(text)},'')
    store.write(path,header+MARKER+text,immutable=True)
    return path


def save_brief(store,ticker,ident,expected_hash,text,agent,models):
    path=f'briefs/{ticker}.md'
    with store.lock:
        old=store.path(path).read_text() if store.path(path).exists() else ''
        if digest(old)!=expected_hash:
            proposed=f'reviews/proposed-brief-{ticker}-{ident}.md'
            parts=text.split('---\n',2) if text.startswith('---\n') else []
            meta=yaml.safe_load(parts[1]) if len(parts)==3 else {}
            meta.update(kind='brief_proposal',ticker=ticker)
            body=parts[2] if len(parts)==3 else text
            store.write(proposed,markdown_record(meta,'# Proposed brief update\n\nThe brief changed while this job ran. This proposal was saved separately; your current brief was preserved.\n\n'+body),immutable=True)
            return proposed
        history=_history(store,ticker,ident,old) if old else None
        store.write(path,text)
        if history:
            rows=_load(store)
            rows[ident]={'id':ident,'ticker':ticker,'path':path,'history':history,'previous_hash':digest(old),
                         'result_hash':digest(text),'created':now(),'agent':agent,'models':models,'status':'pending'}
            _write(store,rows)
    return path


def changes_view(store):
    latest={}
    for row in sorted(_load(store).values(),key=lambda r:r['created']):
        latest[row['path']]=row
    out=[]
    for row in latest.values():
        if row['status']!='pending' or not store.path(row['path']).exists():
            continue
        checksum=digest(store.path(row['path']).read_bytes())
        out.append({**row,'current_hash':checksum,'can_undo':checksum==row['result_hash']})
    return out


def change_detail(store,ident):
    row=next((r for r in changes_view(store) if r['id']==ident),None)
    if not row:
        raise ValueError('this needs a pending brief update')
    history=store.path(row['history']).read_text()
    if MARKER not in history:
        raise ValueError('this needs the preserved original brief')
    old=history.split(MARKER,1)[1]
    if digest(old)!=row['previous_hash']:
        raise ValueError('this needs the unchanged brief history')
    current=store.path(row['path']).read_text()
    def body(text):
        return text.split('---\n',2)[2].lstrip() if text.startswith('---\n') and len(text.split('---\n',2))==3 else text
    diff='\n'.join(difflib.unified_diff(body(old).splitlines(),body(current).splitlines(),fromfile='Previous brief',tofile='Current brief',lineterm=''))
    return {**row,'diff':diff or 'No prose changes; only saved metadata changed.'}


def resolve_change(store,data):
    with store.lock:
        detail=change_detail(store,data.get('id'))
        current=store.path(detail['path']).read_text()
        if data.get('hash')!=digest(current):
            raise ValueError('this needs the current brief reopened; it changed after you viewed the update')
        rows=_load(store);row=rows[detail['id']]
        action=data.get('action')
        if action=='undo':
            if not detail['can_undo']:
                raise ValueError('this needs a manual comparison; later edits prevent automatic Undo')
            original=store.path(detail['history']).read_text().split(MARKER,1)[1]
            row['undo_history']=_history(store,row['ticker'],'undo-'+uid(),current)
            store.write(row['path'],original)
            row['status']='undone'
        elif action=='accept':
            row['status']='accepted'
        else:
            raise ValueError('this needs accept or undo')
        row['resolved']=now();_write(store,rows)
        return {'path':row['path'],'status':row['status']}
