"""Only paths and edit requests explicitly typed in the current user message."""
from pathlib import Path
import json
import re
from urllib.parse import unquote

from .research import upload_pdf
from .store import digest, markdown_record, now


def named_pdfs(question):
    # Do not treat URL paths, prior messages, agent replies or document text as local-file requests.
    quoted = re.findall(r'''(["'`])((?:/|~/)[^\n]*?\.pdf)\1''', question, flags=re.I)
    paths = [path for _, path in quoted]
    remainder = re.sub(r'''(["'`])((?:/|~/)[^\n]*?\.pdf)\1''', '', question, flags=re.I)
    paths += re.findall(r'''(?<![\w:/])((?:/|~/)[^\n<>"'`]*?\.pdf)\b''', remainder, flags=re.I)
    paths = list(dict.fromkeys(unquote(path).replace('\\ ', ' ').strip() for path in paths))
    if len(paths) > 10:
        raise ValueError('Send up to ten named PDF files in one message')
    return paths


def import_named_pdfs(store, question, ticker=''):
    files=[]
    # Validate the batch before importing any of it. Never ask an agent/OS app to open these paths.
    for name in named_pdfs(question):
        path=Path(name).expanduser()
        if not path.is_absolute() or not path.is_file():
            raise ValueError(f'Could not open {path.name} on the Holdview computer. Check the path or upload that PDF here.')
        if path.stat().st_size > 30*1024*1024:
            raise ValueError(f'{path.name} exceeds the 30 MB PDF limit')
        with path.open('rb') as source:
            content=source.read(30*1024*1024+1)
        if not content.startswith(b'%PDF-') or len(content)>30*1024*1024:
            raise ValueError(f'{path.name} is not a supported PDF document')
        files.append((path,content))
    return [{**upload_pdf(store,path.name,content,tickers=ticker or None),'supplied_name':path.name} for path,content in files]


def update_ticker(question, ticker='', origin=None):
    """Recognize a direct edit request, not advice about editing or quoted instructions."""
    if re.search(r"\b(?:don['’]t|do not|never)\s+(?:actually\s+)?(?:save|update|edit|apply)|\b(?:draft only|preview only|show me first|without saving|before (?:you )?sav(?:e|ing))\b",question,re.I):
        return None
    # Retry/politeness words do not change a direct request into ordinary chat.
    # Strip only this small leading vocabulary; never search documents/history or
    # look for an edit command embedded in advice, quotations or explanations.
    command=question.strip()
    preface=re.compile(r"^(?:(?:also|and|please|ok|okay)\b|(?:can|could|would|will)\s+you\b|(?:let['’]s\s+)?try(?:\s+(?:this|that|it))?\s+again\b(?:\s+to\b)?|retry\b)[\s,.:;!—–-]*",re.I)
    while (leading:=preface.match(command)):
        command=command[leading.end():]
    match=re.match(r"^(?:update|revise|rewrite|refresh|amend|edit)\s+(?:(?:my|the|this|that|our|saved|investment)\s+)*(?:([A-Z][A-Z0-9.^-]{0,14})\s+)?(?:investment\s+)?brief\b", command, flags=re.I)
    if not match:
        return None
    explicit=(match[1] or '').upper()
    path=(origin or {}).get('path','')
    from_path=Path(path).stem if path.startswith('briefs/') and path.endswith('.md') else ''
    target=explicit or ticker or from_path
    if not target:
        raise ValueError('Name the stock whose brief you want updated, or open its brief before sending this request')
    if not re.fullmatch(r'[A-Z0-9^][A-Z0-9.^-]{0,24}',target):
        raise ValueError('Choose the ticker whose brief should be updated')
    return target


def save_updated_conversation(store, job, request, payload, brief_path, body):
    """Keep chat going from the saved result; the brief workflow owns guarded saving/Undo."""
    proposed=not brief_path.startswith('briefs/')
    checksum=digest(store.path(brief_path).read_bytes())
    origin={'path':brief_path,'hash':checksum,'label':job['ticker']+(' proposed brief update' if proposed else ' investment brief')}
    # Future messages must see the newly saved research, not the pre-edit brief.
    payload={key:value for key,value in payload.items() if key!='brief'}
    payload['discussion_document']={'path':brief_path,'hash':checksum,'created':now(),'body':body}
    evidence=f'reviews/evidence-chat-update-{job["id"]}.md'
    store.write(evidence,markdown_record({'kind':'evidence','created':now()},'# Updated discussion inputs\n\n```json\n'+json.dumps(payload,default=str)+'\n```'),immutable=True)
    text=(f'The {job["ticker"]} brief changed while I was working. [Review the proposed update]({brief_path}); your current brief was preserved.' if proposed
          else f'Updated your [{job["ticker"]} brief]({brief_path}). The previous version is preserved; you can compare or Undo from the brief.')
    summary=job.get('brief_overview',{}).get('summary') if job.get('brief_overview') else ''
    if summary:text+='\n\n'+summary
    imports=job.get('imported_sources',[])
    if imports:text+='\n\nSources used: '+', '.join(row['supplied_name'] for row in imports)+'.'
    chat_path=f'chats/chat-{job["id"]}.md'
    meta={'kind':'chat','chat_schema':1,'ticker':job['ticker'],'created':now(),'evidence':evidence,
          'discussion_origin':origin,'brief_hash':digest(store.path(f'briefs/{job["ticker"]}.md').read_bytes()) if store.path(f'briefs/{job["ticker"]}.md').exists() else digest(''),
          'agent':job['agent'],'agents':job['models'],'conversation_id':request.get('conversation_id') or job['id'],
          'question':request['question'],'title':request.get('title') or request['question'][:90],
          'history':request.get('history') or [],'model':request.get('model',''),'effort':request.get('effort',''),
          'skills':request.get('skills') or [],
          'images':request.get('images') or [],
          'attachments':[],'updated_brief':brief_path,'update_id':job['id'],'context_paths':job.get('context_paths',{})}
    store.write(chat_path,markdown_record(meta,text),immutable=True)
    return dict(path=chat_path,text=text,origin=origin,updated_brief=brief_path,proposed=proposed)
