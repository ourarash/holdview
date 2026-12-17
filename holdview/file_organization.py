"""Readable source locations, with byte-preserving moves and legacy references."""
import json
import os
import re
from pathlib import Path

from .store import digest, now, read_record, uid


def clean(value):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]', '-', str(value)).strip(' .-')[:120]


def destination(store, row, reserved=None):
    symbols=[s.strip() for s in row.get('tickers','').split(',') if s.strip()]
    company=symbols[0] if len(symbols)==1 and re.fullmatch(r'[A-Z0-9.^-]{1,25}',symbols[0]) else 'shared' if len(symbols)>1 else 'unfiled'
    kind=row.get('report_type','')
    category='summaries' if row.get('derived')=='true' or 'assistant summary' in kind.lower() else 'filings' if re.search(r'\b(10-[QK]|8-K|Form )',kind,re.I) else 'reports'
    parts=[row.get('report_date') or ('Captured '+row['captured'][:10] if row.get('captured') else 'Date unknown'),row.get('provider'),kind]
    if not any(parts[1:]):
        title=Path(row.get('name') or '').stem
        title=re.sub(r'^[a-f0-9]{12,64}-','',title)
        title=re.sub(r'^(?:Date unknown|\d{4}-\d{2}-\d{2}) - ','',title)
        if len(symbols)==1:title=re.sub(r'^'+re.escape(symbols[0])+r'\s*[-·]\s*','',title)
        if row.get('report_date'):title=re.sub(r'\s*[-·]\s*'+re.escape(row['report_date'])+r'$','',title)
        if not title or re.search(r'PdfLoader|^[a-f0-9]{16,}|^\d{8}T',title,re.I): title='Research document'
        parts.append(title)
    name=' - '.join(clean(v) for v in parts if v)+'.pdf'
    base=f'research/{company}/{category}'
    candidate=f'{base}/{name}';n=2;reserved=reserved or set()
    while candidate in reserved or (store.root/candidate).exists() and candidate!=(row.get('location') or row['path']):
        candidate=f'{base}/{Path(name).stem} ({n}).pdf';n+=1
    return candidate


def aliases(store):
    path=store.root/'research/aliases.json'
    return json.loads(path.read_text()) if path.exists() else {}


def reference_signature(store):
    identities=store.identities();entries=[]
    for folder in ('research','reviews','briefs','chats','journal','notes'):
        for path in (store.root/folder).rglob('*'):
            if not path.is_file() or 'migrations' in path.parts or path.name=='aliases.json' or path==store.root/'research/index.csv':continue
            location=str(path.relative_to(store.root))
            entries.append((identities.get(location,location),digest(path.read_bytes())))
    return digest(json.dumps(sorted(entries)))


def preview(store):
    reserved=set();moves=[]
    for path in (store.root/'research/migrations').glob('*.json'):
        ledger=json.loads(path.read_text())
        if ledger.get('status')=='prepared':
            result={'moves':[],'pending_migration':str(path.relative_to(store.root)),'last_migration':str(path.relative_to(store.root))}
            result['signature']=digest(json.dumps(result,sort_keys=True));return result
    rows=store.rows('research/index.csv');updates=[]
    from .file_catalog import catalog
    associations={f['path']:f['tickers'] for f in catalog(store) if f['role']=='pdf'}
    for saved in rows:
        row=dict(saved)
        from .pdf_identity import prepare_pdf
        proposed=prepare_pdf(store,Path(row['path']).name,store.path(row['path']).read_bytes())
        changed={key:proposed[key] for key in ('tickers','provider','report_type','report_date','captured','source_url') if not row.get(key) and proposed.get(key)}
        if proposed.get('derived'):
            for key,value in {'derived':'true','description':proposed['description']}.items():
                if row.get(key)!=value:changed[key]=value
        if changed:
            changed['metadata_evidence']=json.dumps(proposed['metadata_evidence'])
            updates.append({'path':row['path'],'values':changed});row.update(changed)
        if not row.get('tickers') and associations.get(row['path']):row['tickers']=','.join(associations[row['path']])

        if digest(store.path(row['path']).read_bytes())!=row['hash']:raise ValueError('this needs the unchanged indexed PDF before organizing files')
        target=destination(store,row,reserved);reserved.add(target)
        current=str(store.path(row['path']).relative_to(store.root))
        if target!=current:
            moves.append({'old':current,'new':target,'hash':row['hash'],'kind':'pdf'})
    for record in store.records('reviews'):
        if record.get('kind')!='review' or not re.fullmatch('[A-Z0-9.^-]{1,25}',record.get('ticker','')):continue
        day=clean(record.get('created','Date unknown').replace(':','-'))
        target=f"reviews/{record['ticker']}/{day} - Review.md"
        current=record.get('location',record['path'])
        if target==current:continue
        n=2;base=target
        while target in reserved or (store.root/target).exists():
            target=str(Path(base).with_stem(Path(base).stem+f' ({n})'));n+=1
        reserved.add(target)
        moves.append({'old':current,'new':target,'hash':digest(store.path(record['path']).read_bytes()),'kind':'review'})
    # Keep each assisted capture's metadata, readable copy and archive together.
    for path in (store.root/'research/web').glob('*-metadata.json'):
        source=json.loads(path.read_text())
        from .web_sources import corrected_kind
        ticker=source.get('ticker','')
        if not re.fullmatch('[A-Z0-9.^-]{1,25}',ticker):continue
        group=f"research/{ticker}/captures/{clean(source.get('captured','Date unknown')[:10])} - {clean((corrected_kind(source) or 'Web source').replace('_',' ').title())}"
        files=[(path,'metadata.json')]+[(store.path(source[k]),{'archive':'Original','reader':'Reader','context':'Source'}[k]+Path(source[k]).suffix) for k in ('archive','reader','context') if source.get(k)]
        number=1;base=group
        while any(group+'/'+name in reserved or (store.root/group/name).exists() for _,name in files):
            number+=1;group=base+f' ({number})'
        for original,name in files:
            old=str(original.relative_to(store.root));target=group+'/'+name
            reserved.add(target)
            moves.append({'old':old,'new':target,'hash':digest(original.read_bytes()),'kind':'capture'})
    documents=[]
    for item in store.root.rglob('*'):
        if item.is_file() and item.suffix.lower() in {'.md','.csv','.json'} and 'migrations' not in item.parts and item.name!='aliases.json':
            documents.append((str(item.relative_to(store.root)),item.read_text(errors='replace')))
    for move in moves:move['references']=[name for name,text in documents if move['old'] in text]
    index=store.path('research/index.csv')
    result={'moves':moves,'index_hash':digest(index.read_bytes()) if index.exists() else None,'aliases':aliases(store),'metadata_updates':updates}
    completed=[]
    for path in (store.root/'research/migrations').glob('*.json'):
        ledger=json.loads(path.read_text())
        if ledger.get('status')=='complete':completed.append((ledger['created'],str(path.relative_to(store.root))))
    result['last_migration']=max(completed)[1] if completed else None
    result['signature']=digest(json.dumps(result,sort_keys=True))
    return result


def apply(store, signature):
    with store.lock:
        plan=preview(store)
        if plan.get('pending_migration'):raise ValueError('this needs recovery of the interrupted file move; use Undo file moves first')
        if plan['signature']!=signature:raise ValueError('this needs a fresh file-organization preview; files changed')
        before=store.path('research/index.csv').read_text() if plan['index_hash'] else None
        old_aliases=plan['aliases'];updated={**old_aliases,**{m['old']:m['new'] for m in plan['moves']}}
        moved=[];ident=uid();manifest=f'research/migrations/{ident}.json'
        ledger={**plan,'created':now(),'index_before':before,'reference_signature':reference_signature(store),'status':'prepared'}
        store.write(manifest,json.dumps(ledger),immutable=True)
        try:
            store.write('research/aliases.json',json.dumps(updated,sort_keys=True))
            for move in plan['moves']:
                source=store.root/move['old'];target=store.root/move['new']
                if digest(source.read_bytes())!=move['hash'] or target.exists():raise ValueError('this needs unchanged sources and empty destinations')
                target.parent.mkdir(parents=True,exist_ok=True);os.replace(source,target);moved.append(move)
            rows=store.rows('research/index.csv')
            for row in rows:
                row.update(next((u['values'] for u in plan.get('metadata_updates',[]) if u['path']==row['path']),{}))
                row['document_id']=row.get('document_id') or row['hash']
                previous=Path(row.get('location') or row['path']).name
                row['location']=str(store.path(row['path']).relative_to(store.root))
                # A name that was just the old file name follows the rename; a name you typed is kept.
                if row.get('name','')==previous or re.search(r'PdfLoader|^[a-f0-9]{12,}|^\d{8}T',row.get('name',''),re.I):row['name']=Path(row['location']).name
            if rows:
                from .store import csv_text
                fields=list(dict.fromkeys(k for r in rows for k in r))
                ledger['index_after_hash']=digest(csv_text(rows,fields));store.write(manifest,json.dumps(ledger))
                store.put_rows('research/index.csv',rows,fields)
            ledger.update(status='complete',index_after_hash=digest(store.path('research/index.csv').read_bytes()) if before is not None else None)
            store.write(manifest,json.dumps(ledger))
        except Exception:
            for move in reversed(moved):os.replace(store.root/move['new'],store.root/move['old'])
            store.write('research/aliases.json',json.dumps(old_aliases))
            if before is not None:store.write('research/index.csv',before)
            ledger['status']='rolled back';store.write(manifest,json.dumps(ledger));raise
        return {'moved':len(moved),'manifest':manifest,'rollback_available':True}


def rollback(store, manifest):
    if not re.fullmatch(r'research/migrations/[A-Za-z0-9-]+\.json',manifest):raise ValueError('this needs a saved migration manifest')
    with store.lock:
        ledger=json.loads(store.path(manifest).read_text())
        if ledger['status'] not in {'complete','prepared'}:raise ValueError('this needs a completed or interrupted migration')
        index=store.path('research/index.csv')
        actual_index=digest(index.read_bytes()) if index.exists() else None
        allowed={ledger.get('index_after_hash')} if ledger['status']=='complete' else {ledger.get('index_hash'),ledger.get('index_after_hash')}
        if actual_index not in allowed:raise ValueError('this needs manual rollback because the report index has changed')
        if ledger.get('reference_signature') and reference_signature(store)!=ledger['reference_signature']:
            raise ValueError('this needs manual rollback because later research or decisions were saved')
        moved=[]
        for move in ledger['moves']:
            for key in ('old','new'):
                candidate=(store.root/move[key]).resolve()
                if Path(move[key]).is_absolute() or not candidate.is_relative_to(store.root) or candidate==store.root:
                    raise ValueError('File moves must stay inside the workspace')
            old,new=store.root/move['old'],store.root/move['new']
            if new.exists() and not old.exists() and digest(new.read_bytes())==move['hash']:moved.append(move)
            elif ledger['status']=='prepared' and old.exists() and not new.exists() and digest(old.read_bytes())==move['hash']:continue
            else:raise ValueError('this needs unchanged moved files and empty original paths')
        for move in reversed(moved):
            target=store.root/move['old'];target.parent.mkdir(parents=True,exist_ok=True);os.replace(store.root/move['new'],target)
        if ledger['index_before'] is not None:store.write('research/index.csv',ledger['index_before'])
        store.write('research/aliases.json',json.dumps(ledger['aliases']))
        ledger['status']='rolled back';store.write(manifest,json.dumps(ledger))
        return {'restored':len(ledger['moves'])}
