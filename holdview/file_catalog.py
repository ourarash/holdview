"""Display roles and explainable freshness; filenames and original files stay unchanged."""
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from pathlib import PurePosixPath

from .store import digest, read_record
from .web_sources import saved_web_sources

POSITION_FIELDS=('broker','account','account_type','ticker','asset_type','shares','cost_basis','security_id')
LOT_FIELDS=('broker','account','ticker','lot_id','acquired','shares','cost_basis')
HISTORY_FIELDS=('broker','account','ticker','date','action','shares','price','amount','realized_gain','acquired','sold','cost_basis','proceeds')


def _hash(rows, fields, ticker=''):
    numeric={'shares','cost_basis','price','amount','realized_gain','proceeds'}
    def value(row,key):
        raw=row.get(key,'')
        if key in numeric and raw not in {'',None}:
            try:
                number=Decimal(str(raw))
                if not number.is_finite():raise ValueError()
                text=format(number,'f')
                return (text.rstrip('0').rstrip('.') if '.' in text else text) if number else '0'
            except (InvalidOperation,ValueError):
                raise ValueError('this needs parsed Decimal broker facts for freshness checks') from None
        return raw
    selected=[{k:value(r,k) for k in fields} for r in rows if not ticker or r.get('ticker')==ticker]
    return digest(json.dumps(sorted(selected,key=lambda r:json.dumps(r,sort_keys=True)),sort_keys=True))


def input_signature(store,ticker='',snapshot=None):
    """Exclude snapshot IDs and import/check times; hash actual relevant broker facts."""
    snap=snapshot if snapshot is not None else store.snapshot()
    result={'positions':_hash(snap['positions'],POSITION_FIELDS,ticker),'lots':_hash(snap['lots'],LOT_FIELDS,ticker)}
    if snapshot is None:
        result.update(activity=_hash(store.rows('transactions.csv'),HISTORY_FIELDS,ticker),
                      realized=_hash(store.rows('realized.csv'),HISTORY_FIELDS,ticker),
                      sectors=_hash(store.rows('sectors.csv'),('ticker','sector'),ticker),
                      policy=digest(store.path('AGENTS.md').read_bytes()))
    return result


def _day(value, timezone=None):
    try:
        if timezone and 'T' in str(value):
            instant=datetime.fromisoformat(str(value).replace('Z','+00:00'))
            if not instant.tzinfo:return None
            return instant.astimezone(ZoneInfo(timezone)).date()
        return date.fromisoformat(str(value)[:10])
    except (ValueError,TypeError): return None


def _after(value,reference,timezone):
    try:
        if 'T' in str(value) and 'T' in str(reference):
            left=datetime.fromisoformat(str(value).replace('Z','+00:00'))
            right=datetime.fromisoformat(str(reference).replace('Z','+00:00'))
            if left.tzinfo and right.tzinfo:return left>right
        left,right=_day(value,timezone),_day(reference,timezone)
        return bool(left and right and left>right)
    except (ValueError,TypeError):return False


def _short(value,timezone=None):
    day=_day(value,timezone)
    return day.strftime('%b %-d') if day else 'date unknown'


def _analysis_date(value, timezone):
    try:
        instant = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if instant.tzinfo:
            return instant.astimezone(ZoneInfo(timezone)).strftime('%b %-d, %-I:%M %p')
    except (ValueError, TypeError):
        pass
    return _short(value, timezone)


def catalog(store):
    timezone=store.settings()["timezone"]
    day_of=lambda value:_day(value,timezone)
    files=store.files();reports={r['path']:r for r in store.rows('research/index.csv')}
    sources=saved_web_sources(store)
    captures={r['context']:r for r in sources}
    archives={r['archive']:r for r in sources}
    known_paths={f['path'] for f in files}
    for path,source in archives.items():
        target=store.path(path)
        if source['available'] and path not in known_paths:
            files.append({'path':path,'location':str(target.relative_to(store.root)),
                          'name':target.name,'size':target.stat().st_size,'type':target.suffix[1:].lower(),
                          'editable':False,'renameable':False,'report':False})
    edits_path=store.path('briefs/edits.json')
    edits=json.loads(edits_path.read_text()) if edits_path.exists() else {}
    from .evidence_matches import confirmed_sources
    confirmed={}
    for item in confirmed_sources(store):confirmed.setdefault(item['path'],set()).add(item['ticker'])
    # Explicit, hash-matching attachments establish a research association without
    # guessing tickers from filenames or changing the PDF's printed metadata.
    associated={}
    for record in [*store.records('reviews'), *store.records('briefs')]:
        ticker=record.get('ticker')
        if not isinstance(ticker,str) or not re.fullmatch(r'[A-Z0-9.^-]{1,25}',ticker):continue
        for attached in record.get('attachments') or []:
            report=reports.get(attached.get('path'))
            if report and attached.get('hash')==report['hash']:
                associated.setdefault(report['path'],set()).add(ticker)
    snapshots={r['id']:r for r in store.rows('snapshots/index.csv')}
    today=store.today();limit=int(store.settings()['max_review_days'])
    rows=[];metadata={}
    for f in files:
        path=f['path'];folder=path.split('/')[0];meta={}
        if f['type']=='md' and path not in reports:
            try:
                meta,body=read_record(store.path(path))
                if not meta and folder=='notes' and body.lstrip().startswith('{'):
                    candidate=json.loads(body)
                    if isinstance(candidate,dict) and {'id','kind','status','provenance'} <= candidate.keys():meta={'kind':'data','description':'Internal saved agent run'}
                if not meta and folder=='notes' and path.endswith('-run.md') and re.search(r'^Job: \d{8}T\d{12}Z-[a-f0-9]{8}\s*$',body,re.M):
                    meta={'kind':'data','description':'Internal agent run shortcut'}
            except (ValueError,TypeError): meta={}
            if not isinstance(meta,dict): meta={}
        if path in edits and edits[path]['hash']==digest(store.path(path).read_bytes()):
            meta={**meta,'updated':edits[path]['updated']}
        metadata[path]=meta
        role=meta.get('kind') or {'briefs':'brief','digests':'digest','notes':'note','investigations':'investigation','signals':'signal','sources':'playbook'}.get(folder,'data')
        if path=='AGENTS.md': role='policy'
        if path=='settings.md': role='settings'
        if path in {'CLAUDE.md','setup.md','session.md','DEMO.md'}: role='data'
        if path in reports: role='pdf';meta=reports[path]
        if path in captures: role='capture';meta=captures[path]
        if path in archives: role='capture_archive';meta=archives[path]
        if f.get('import_original'):
            role='import_original';meta={'name': f['title'], 'created': f['imported']}
        raw=meta.get('tickers') or meta.get('ticker') or list(confirmed.get(path,[]) or associated.get(path,[]))
        tickers=raw.split(',') if isinstance(raw,str) else raw if isinstance(raw,list) else []
        tickers=sorted({t.strip().upper() for t in tickers if isinstance(t,str) and re.fullmatch(r'[A-Za-z0-9.^-]{1,25}',t.strip())})
        if role=='brief' and folder=='briefs' and not tickers:
            symbol=PurePosixPath(path).stem
            if re.fullmatch(r'[A-Z0-9.^-]{1,25}',symbol):tickers=[symbol]
        created=meta.get('updated') or meta.get('created') or ''
        report_date=meta.get('report_date','')
        when=meta.get('captured','') if role in {'capture','capture_archive'} else report_date if role=='pdf' else created
        names={'policy':'Investment policy','settings':'Settings','playbook':PurePosixPath(path).stem.title(),
               'review':'Review','overview':'Portfolio overview','digest':'Digest','brief':'Brief',
               'investigation':'Investigation','signal':'Signal research','brief_proposal':'Proposed brief','brief_history':'Previous brief','file_history':'Previous edit','weekly_batch':'Weekly reviews','claim_evaluate':'Claim check','claim_extract':'Internal claim extraction'}
        title=meta.get('name') if role in {'pdf','capture','capture_archive','import_original'} else names.get(role)
        if not title: title=PurePosixPath(path).name
        if role in {'review','overview','digest','investigation','signal','weekly_batch','claim_evaluate'} and when:title+=' · '+_analysis_date(when,timezone)
        if role=='pdf' and report_date and report_date not in title:title+=' · '+_short(report_date,timezone)
        if role in {'capture','capture_archive'}:
            title+=' · '+('Original page' if role=='capture_archive' else 'Extracted text')
            if when:title+=' · '+_analysis_date(when,timezone)
        group='policy' if role in {'policy','settings','playbook'} else 'data' if role in {'data','evidence','file_history','brief_history','claim_extract'} or folder=='chats' else 'company' if len(tickers)==1 else 'research'
        if role == 'import_original': group = 'imports'
        if folder in {'cases', 'findings', 'portfolio'}: group = 'cases' if folder == 'cases' else 'findings'
        row={**f,'role':role,'tickers':tickers,'title':title,'group':group,'sort_date':str(when),'freshness':'current',
             'description':meta.get('focus') or meta.get('description') or meta.get('report_type') or '', 'freshness_label':'','freshness_reason':'','older':role in {'brief_history','file_history'},
             # When the file came into Holdview (a report's own date is when it was published).
             'added':str(meta.get('uploaded') or meta.get('captured') or '') if role in {'pdf','capture','capture_archive'} else '',
             'provider':meta.get('provider','') if role=='pdf' else '','report_type':meta.get('report_type','') if role=='pdf' else ''}
        if role in {'capture','capture_archive'}:
            row.update(capture_context=meta['context'],capture_archive=meta['archive'],source_url=meta['source_url'],
                       description='Original saved webpage with embedded assets.' if role=='capture_archive' else 'Text extracted from the saved webpage for briefs; not an agent-written summary.')
        rows.append(row)
    by_path={r['path']:r for r in rows}
    def mark(row,state,label,reason,latest=''):
        row.update(freshness=state,freshness_label=label,freshness_reason=reason)
        saved=str(row.get('sort_date') or '')[:10]
        summaries={'superseded':'A newer version is available.', 'unknown':'Document date is unavailable.',
                   'changed':f'Relevant inputs changed since this analysis ({saved or "date unavailable"}).',
                   'new_evidence':f'{label} available since this analysis ({saved or "date unavailable"}).',
                   'aging':f'Document dated {saved}; consider checking for an update.',
                   'stale':f'Document dated {saved}; an update is due.'}
        row['freshness_summary']=summaries[state]
        if latest:row['latest_path']=latest
        if state=='superseded':row['older']=True
    # Superseding requires the same purpose, not simply another document about the company.
    groups={}
    for row in rows:
        meta=metadata[row['path']];role=row['role'];key=None
        if role=='review': key=(role,tuple(row['tickers']),str(meta.get('focus') or '').strip().casefold())
        elif role=='overview':key=(role,)
        elif role=='digest':
            sources=tuple(sorted((r.get('path',''),r.get('hash','')) for r in meta.get('attachments',[])))
            if sources:key=(role,sources)
        elif role=='pdf':
            report=reports[row['path']]
            if len(row['tickers'])==1 and report.get('provider') and report.get('report_type') and day_of(report.get('report_date')):
                key=(role,row['tickers'][0],report['provider'].strip().casefold(),report['report_type'].strip().casefold())
        elif role in {'capture','capture_archive'}:
            source=(archives if role=='capture_archive' else captures)[row['path']];key=(role,source['ticker'],source['kind'],source['source_url'])
        if key and row['sort_date']:groups.setdefault(key,[]).append(row)
    for group in groups.values():
        latest=max(group,key=lambda r:r['sort_date'])
        for row in group:
            if row['sort_date']<latest['sort_date']:
                mark(row,'superseded','Older',f"Saved {row['sort_date']}; a newer {row['role']} with the same purpose is dated {latest['sort_date']}.",latest['path'])
    for row in rows:
        original=metadata[row['path']].get('reused_from')
        if original in by_path and by_path[original]['role']=='review':
            old=by_path[original]
            mark(old,'superseded','Older',f"Review saved {old['sort_date'] or 'date unknown'}; updated by the review saved {row['sort_date'] or 'date unknown'}.",row['path'])
    signatures={};snap_cache={}
    events=store.rows('filings/events.csv')
    for row in rows:
        if row['freshness']=='superseded':continue
        role=row['role'];meta=metadata[row['path']];day=day_of(row['sort_date'])
        if role in {'pdf','capture','capture_archive'}:
            if not day:
                mark(row,'unknown','Date unknown','Report date not recorded — not inferred from upload date.');continue
            age=(today-day).days
            if age<0:mark(row,'unknown','Date needs checking',f"Recorded document date {day} is after today {today}; age is unavailable.")
            elif age>180:mark(row,'stale' if age>365 else 'aging',f'{age//30}m old',f"{'Report dated' if role=='pdf' else 'Captured'} {day}; {age} days old as of {today}.")
            continue
        if role not in {'brief','review','overview','digest'}:continue
        if not day:mark(row,'unknown','Date unknown','Saved date not recorded; freshness cannot be established.')
        elif (today-day).days>(30 if role=='digest' else limit):
            mark(row,'stale','Older digest' if role=='digest' else 'Review due',f"Saved {day}; {(today-day).days} days old as of {today} (threshold {30 if role=='digest' else limit} days).")
            if role=='digest':row['older']=True
        if role=='digest':continue
        ticker=row['tickers'][0] if len(row['tickers'])==1 else ''
        if ticker not in signatures:signatures[ticker]=input_signature(store,ticker)
        previous=meta.get('inputs_signature')
        if not previous and meta.get('snapshot') in snapshots:
            ident=meta['snapshot']
            if (ident,ticker) not in snap_cache:
                snap_cache[(ident,ticker)]=input_signature(store,ticker,{'positions':store.rows('snapshots/'+ident+'-positions.csv'),'lots':store.rows('snapshots/'+ident+'-lots.csv')})
            previous={**snap_cache[(ident,ticker)],**({'policy':meta['policy_hash']} if meta.get('policy_hash') else {})}
        changed=[key for key,value in (previous or {}).items() if key in signatures[ticker] and value!=signatures[ticker][key]]
        if changed:
            latest=store.rows('snapshots/index.csv')[-1:] or [{}]
            mark(row,'changed','Inputs changed',f"Saved {row['sort_date'] or 'date unknown'}; changed {', '.join(changed)} in current workspace (latest broker import {latest[0].get('created','date unavailable')}). Snapshot IDs and import times alone do not trigger this flag.")
        contexts=[('',meta)]+[(role.title()+' pass: ',ctx) for role,ctx in (meta.get('retained_contexts') or {}).items() if isinstance(ctx,dict)]
        for prefix,context in contexts:
            if prefix:
                previous_context=context.get('inputs_signature')
                ident=context.get('snapshot')
                if not previous_context and ident in snapshots:
                    if (ident,ticker) not in snap_cache:
                        snap_cache[(ident,ticker)]=input_signature(store,ticker,{'positions':store.rows('snapshots/'+ident+'-positions.csv'),'lots':store.rows('snapshots/'+ident+'-lots.csv')})
                    previous_context=snap_cache[(ident,ticker)]
                older_changes=[k for k,v in (previous_context or {}).items() if k in signatures[ticker] and signatures[ticker][k]!=v]
                if older_changes:mark(row,'changed','Retained inputs changed',prefix+f"Saved {context.get('created','date unknown')}; retained {', '.join(older_changes)} differ from current workspace facts checked {today}.")
            since=day_of(context.get('created'))
            if not since or not ticker:continue
            attached={a.get('path') for a in (context.get('attachments') or [])}
            filing=next((e for e in sorted(events,key=lambda e:e['date'],reverse=True) if e['ticker']==ticker and since<(day_of(e['date']) or date.min)<=today and e['form'] in {'10-Q','10-K','8-K','20-F','6-K'}),None)
            newer=next((r for r in reports.values() if ticker in by_path.get(r['path'],{}).get('tickers',[]) and r['path'] not in attached and since<(day_of(r.get('report_date')) or date.min)<=today),None)
            capture=next((s for s in captures.values() if s['ticker']==ticker and s['context'] not in attached and s['available'] and _after(s['captured'],context.get('created'),timezone) and day_of(s['captured']) and day_of(s['captured'])<=today),None)
            if filing or newer or capture:
                label='New filing' if filing else 'New report' if newer else 'New capture'
                date_text=filing['date'] if filing else newer['report_date'] if newer else capture['captured']
                reason=prefix+f"Analysis saved {context.get('created')}; {label.lower()} dated {date_text} is available. This does not establish that its conclusion is invalid."
                if row['freshness']=='changed':row['freshness_reason']+=' '+reason
                else:mark(row,'new_evidence',label,reason)
                break
    return rows
