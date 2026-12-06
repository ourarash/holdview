"""Reuse unchanged reviewer passes while retaining their original evidence provenance."""
import re

from .store import read_record

ROLES = {'bull', 'bear', 'risk'}


def retained_passes(store, path, ticker, rerun_roles):
    if not isinstance(rerun_roles, list) or not rerun_roles or set(rerun_roles) - ROLES:
        raise ValueError('this needs the affected bull, bear or risk passes')
    if not str(path).startswith('reviews/'):
        raise ValueError('this needs a saved holding review')
    meta, body = read_record(store.path(path))
    if meta.get('kind') != 'review' or meta.get('ticker') != ticker:
        raise ValueError('this needs a saved review for the same ticker')
    text = body.partition('## Independent agent passes')[2]
    chunks = re.split(r'^### (Bull|Bear|Risk)\s*$', text, flags=re.M)
    passes = {chunks[i].lower():chunks[i+1].strip() for i in range(1,len(chunks)-1,2)}
    if set(passes) != ROLES or any(not t for t in passes.values()):
        raise ValueError('this needs a review with all three saved passes; run a full review instead')
    retained = {r:t for r,t in passes.items() if r not in rerun_roles}
    contexts = {r: meta.get('retained_contexts', {}).get(r) or {k:meta.get(k) for k in
                ('inputs_signature','policy_hash','evidence','snapshot','attachments','agent_instructions','web_research','created')} for r in retained}
    return {'passes':retained, 'contexts':contexts,
            'threads':[t for t in meta.get('threads', []) if t.get('role') in retained],
            'calls':{r:c for r,c in meta.get('agent_calls', {}).items() if r in retained},
            'models':[m for m in meta.get('agents', []) if m.get('role') in retained]}
