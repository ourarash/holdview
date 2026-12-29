"""Continue saved research against its original facts; promote only explicit saves."""
import json
import re

from .research import attach_context
from .store import digest, markdown_record, now, read_record, uid


def brief_from_answer(store, data):
    """Read the exact saved answer and its frozen sources for visual finalization."""
    path = data.get('path', '')
    if not path.startswith('chats/') or not path.endswith('.md'):
        raise ValueError('This needs a saved conversation answer')
    record, body = read_record(store.path(path))
    if record.get('kind') != 'chat' or digest(store.path(path).read_bytes()) != data.get('hash'):
        raise ValueError('This needs the unchanged conversation answer')
    ticker = str(data.get('ticker') or record.get('ticker') or '').upper()
    if not ticker or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^' for c in ticker):
        raise ValueError('This needs the stock symbol for the saved answer')
    if record.get('ticker') and ticker != record['ticker']:
        raise ValueError('Choose the same stock as this saved answer')
    # A conversational handoff before the actual brief is not its takeaway.
    # Keep the original transcript intact and retain all text from the heading on.
    offset=0;fence=None
    for line in body.splitlines(keepends=True):
        marker=re.match(r'^\s*(`{3,}|~{3,})',line)
        if marker:
            if fence is None:fence=marker[1][0]
            elif marker[1][0]==fence:fence=None
        elif fence is None and re.fullmatch(r'# '+re.escape(ticker)+r'(?:[ \t][^\n]*)?\s*',line):
            preface=body[:offset].strip()
            if not preface or (len(preface)<1000 and re.search(r'\b(?:revised brief below|this session is read-only|saved file remains unchanged|here is (?:the|your) (?:revised |updated )?brief)\b',preface,re.I)):
                body=body[offset:]
            break
        offset+=len(line)
    from .brief_overview import unpack
    body, _, _ = unpack(body)
    from .chat_context import frozen_pack
    payload = frozen_pack(store, record['evidence'])
    sources = payload.get('attachments', []) + payload.pop('added_for_discussion', [])
    payload['attachments'] = list({(r['path'],r.get('hash'),r.get('page')):r for r in sources}.values())
    payload['brief'] = body
    expected = record.get('brief_hash') or digest('')
    current = store.path(f'briefs/{ticker}.md')
    if current.exists():
        meta, saved = read_record(current)
        # Upgrade a prior plain-text promotion of this exact answer, without
        # treating a later human edit as permission to overwrite their changes.
        original = read_record(store.path(path))[1]
        if meta.get('from_discussion') == path and saved.strip() == original.strip():
            expected = digest(current.read_bytes())
    return dict(path=path,record=record,ticker=ticker,body=body,payload=payload,expected=expected)


def original_context(store, data):
    """Read the immutable inputs a research conversation started with."""
    origin = data.get('discussion_origin') or {}
    previous = data.get('discussion_previous')
    if previous:
        if not str(previous).startswith('chats/') or not str(previous).endswith('.md'):
            raise ValueError('this needs the saved prior conversation turn')
        record, _ = read_record(store.path(previous))
        if record.get('kind') != 'chat' or record.get('discussion_origin') != origin:
            raise ValueError('this needs a prior turn from the same research conversation')
        from .chat_context import frozen_pack
        payload = frozen_pack(store, record['evidence'])
        provenance = {k: record[k] for k in ('continued_from', 'continued_hash', 'original_evidence', 'brief_hash', 'capture_id', 'capture_hash') if k in record}
    elif origin.get('evaluation_path'):
        from .claims.store import records
        entry=next((r for r in records(store,'evaluations') if r['facts_path']==origin['evaluation_path']),None)
        if not entry:raise ValueError('this needs a saved claim assessment')
        saved=json.loads(store.path(entry['facts_path']).read_text())
        payload=saved['facts']
        payload['saved_assessment']=saved['evaluation']
        provenance={'continued_from':entry['facts_path'],'capture_id':payload['capture']['id'],'capture_hash':payload['capture']['hash']}
    elif origin.get('capture_id'):
        from .claims.store import get_capture
        cap = get_capture(store, origin['capture_id'])
        payload = {'as_of': cap['created'], 'capture': cap, 'policy_status': {'policy_known': False}, 'signals': []}
        provenance = {'capture_id': cap['id'], 'capture_hash': cap['hash']}
    else:
        path = origin.get('path', '')
        if not path.startswith(('reviews/', 'briefs/', 'digests/', 'investigations/', 'chats/')) or not path.endswith('.md'):
            raise ValueError('this needs a saved research document to continue')
        target = store.path(path)
        checksum = digest(target.read_bytes())
        if origin.get('hash') != checksum:
            raise ValueError('this needs the unchanged saved document; reopen it before continuing')
        record, body = read_record(target)
        if record.get('evidence'):
            from .chat_context import frozen_pack
            payload = frozen_pack(store, record['evidence'])
            # Attachments added to a saved answer are part of that answer's
            # original inputs when a new discussion starts from it.
            payload['attachments'] = (payload.get('attachments') or []) + (payload.pop('added_for_discussion', []) or [])
        else:
            payload = {'as_of': record.get('created'), 'policy_status': {'policy_known': False}, 'signals': []}
        payload['discussion_document'] = {'path': path, 'hash': checksum, 'created': record.get('created'), 'body': body}
        provenance = {'continued_from': path, 'continued_hash': checksum, 'original_evidence': record.get('evidence'),
                      'brief_hash':checksum if path.startswith('briefs/') else record.get('brief_hash')}
    return payload, provenance


def discussion_context(store, data):
    payload, provenance = original_context(store, data)
    # New attachments are explicitly separate from the original facts.
    from .claims.research import fit_reports
    additions = fit_reports(attach_context(store, data.get('attachments') or [], max_characters=None),
                            data.get('question', ''), limit=120_000)
    payload['added_for_discussion'] = additions
    provenance.update(discussion_origin=data.get('discussion_origin') or {},
                      attachments=[{k:v for k,v in r.items() if k!='text'} for r in additions])
    return json.dumps(payload, default=str), provenance


def save_answer(store, data):
    """No client-supplied prose/stance: save an actual completed conversation turn."""
    path = data.get('path', '')
    if not path.startswith('chats/') or not path.endswith('.md'):
        raise ValueError('this needs a saved conversation answer')
    with store.lock:
        record, body = read_record(store.path(path))
        if record.get('kind') != 'chat' or digest(store.path(path).read_bytes()) != data.get('hash'):
            raise ValueError('this needs the unchanged conversation answer')
        ticker = str(data.get('ticker') or record.get('ticker') or '').upper()
        if not ticker or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^' for c in ticker):
            raise ValueError('this needs the stock symbol for the saved answer')
        ident = uid()
        meta = {k:record[k] for k in ('evidence', 'agents', 'attachments', 'discussion_origin', 'brief_hash', 'web_research') if k in record}
        meta.update(ticker=ticker, created=now(), from_discussion=path, sources_status='See linked conversation and saved inputs')
        if data.get('kind') == 'brief':
            from .brief_changes import save_brief
            meta['kind'] = 'brief'
            expected=record.get('brief_hash') or digest('')
            return {'path': save_brief(store,ticker,ident,expected,markdown_record(meta,body),record['agent'],record.get('agents',[]))}
        if data.get('kind') != 'review':
            raise ValueError('this needs a brief or review save action')
        meta.update(kind='review', focus='Updated in conversation', action_assessment=None)
        result = f'reviews/review-{ticker}-{ident}.md'
        store.write(result,markdown_record(meta,body),immutable=True)
        return {'path':result}
