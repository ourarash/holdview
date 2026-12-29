"""Small Markdown cases: a conversation, notes, and an optional conclusion."""
import json
import re

from .store import digest, markdown_record, now, read_record, uid


def case_path(store, identity):
    if not isinstance(identity, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,110}', identity):
        raise ValueError('Invalid case id')
    return store.path(f'cases/{identity}/case.md')


def _next_comment_number(store, identity):
    folder = store.root / 'cases' / identity / 'comments'
    used = []
    legacy = 0
    for path in folder.glob('*.md'):
        if re.fullmatch(r'[0-9]+', path.stem):
            used.append(int(path.stem))
        else:
            try:
                meta, _ = read_record(path)
                if meta.get('author') != 'holdview':
                    legacy += 1
            except Exception:
                pass
    meta, _ = read_record(case_path(store, identity))
    last = str(meta.get('last_comment_number', '0'))
    return max([legacy, int(last) if last.isdigit() else 0, *used]) + 1


def _numbered_cases(store, *, reserve=False):
    """Assign references once; keep the counter even if a case is removed."""
    with store.lock:
        records = []
        for path in store.path('cases/_').parent.glob('*/case.md'):
            meta, body = read_record(path)
            if meta.get('id') == path.parent.name:
                records.append((path, meta, body))
        records.sort(key=lambda row: (str(row[1].get('created', '')), row[1]['id']))
        counter = store.path('cases/sequence.json')
        saved = int(json.loads(counter.read_text())['last']) if counter.is_file() else 1000
        highest = max([1000, saved, *(int(m['number'][3:]) for _, m, _ in records if re.fullmatch(r'CS-[0-9]+', str(m.get('number', ''))))])
        used = set()
        for path, meta, body in records:
            number = str(meta.get('number', ''))
            if not re.fullmatch(r'CS-[0-9]+', number) or number in used:
                highest += 1
                meta['number'] = number = f'CS-{highest}'
                store.write(str(path.relative_to(store.root)), markdown_record(meta, body))
            used.add(number)
        number = None
        if reserve:
            highest += 1
            number = f'CS-{highest}'
        if highest != saved:
            store.write('cases/sequence.json', json.dumps({'last': highest}) + '\n')
        return records, number


def list_cases(store):
    records, _ = _numbered_cases(store)
    rows = []
    for path, meta, body in records:
        comments = store.records(f'cases/{meta["id"]}/comments')
        threads = store.records(f'cases/{meta["id"]}/threads')
        search_text = meta['number'] + '\n' + body + '\n' + '\n'.join(c['body'] for c in comments)
        search_text += '\n' + '\n'.join(str(t.get('title') or '') for t in threads)
        updated = max([str(meta.get('updated', '')), *(str(t.get('created', '')) for t in threads)])
        comment_count = sum(1 for c in comments if c.get('author') != 'holdview')
        rows.append({**meta, 'updated': updated, 'comment_count': comment_count, 'body': body, 'search_text': search_text, 'path': str(path.relative_to(store.root))})
    return sorted(rows, key=lambda c: str(c.get('updated', '')), reverse=True)


def get_case(store, identity):
    with store.lock:
        if isinstance(identity, str) and re.fullmatch(r'CS-[0-9]+', identity, re.IGNORECASE):
            reference = identity.upper()
            if case_path(store, reference).is_file():
                identity = reference
            else:
                records, _ = _numbered_cases(store)
                identity = next((meta['id'] for _, meta, _ in records if meta['number'] == reference), None)
                if identity is None:
                    raise ValueError('Case not found')
        path = case_path(store, identity)
        if not path.is_file():
            raise ValueError('Case not found')
        meta, body = read_record(path)
        if meta.get('id') != identity:
            raise ValueError('Case id does not match its folder')
        if not re.fullmatch(r'CS-[0-9]+', str(meta.get('number', ''))):
            _numbered_cases(store)
            meta, body = read_record(path)
        comments = sorted(
            store.records(f'cases/{identity}/comments'),
            key=lambda c: (str(c.get('created', '')), int(c['number']) if str(c.get('number', '')).isdigit() else 0, c.get('path', '')),
        )
        return {**meta, 'body': body, 'path': str(path.relative_to(store.root)),
                'hash': digest(path.read_bytes()), 'comments': comments}


def create_case(store, data):
    from .findings import FIELDS, append_history, view
    with store.lock:
        result = view(store)
        finding_id = str(data.get('finding') or '')
        item = next((i for i in result['findings'] if i['id'] == finding_id), None)
        if finding_id and not item:
            raise ValueError('Finding no longer available')
        if item and item.get('case') and item.get('case_status') == 'open':
            return get_case(store, item['case'])
        title = str(data.get('title') or (item or {}).get('title') or 'New case').strip()[:160]
        if not title:
            raise ValueError('Give the case a title')
        _, number = _numbered_cases(store, reserve=True)
        identity = number
        meta = dict(id=identity, number=number, title=title, status='open', resolution='', created=now(), updated=now(),
                    findings=[finding_id] if item else [], baselines={finding_id: item['measures']} if item else {},
                    priority=(item or {}).get('priority', 'P1'), tickers=(item or {}).get('tickers', []),
                    accounts=(item or {}).get('accounts', []))
        description = str(data['description']).strip() if 'description' in data else ((item or {}).get('reason') or 'Work through the question in the case thread.')
        source_info = (item or {}).get('source') or {}
        if item and item.get('class') == 'manual' and source_info.get('source') and 'description' not in data:
            description = f"Agent suggestion kept from [{source_info['source']}]({source_info['source']}).\n\n{item.get('quote', description)}"
        body = '# ' + title + '\n\n## Description\n\n' + description + '\n'
        store.write(f'cases/{identity}/case.md', markdown_record(meta, body), immutable=True)
        (store.root / 'cases' / identity / 'threads').mkdir()
        (store.root / 'cases' / identity / 'comments').mkdir()
        if item:
            comment_meta = {'author': 'holdview', 'created': now(), 'snapshot': result.get('snapshot', ''), 'as_of': item['as_of']}
            if item.get('class') == 'manual' and source_info.get('source'):
                comment_meta.update(source=source_info['source'], message=source_info.get('message', ''),
                                    agent=source_info.get('agent', ''), model=source_info.get('model', ''),
                                    source_created=source_info.get('source_created', ''))
            store.write(f'cases/{identity}/comments/facts.md', markdown_record(comment_meta, item['detail']), immutable=True)
            rows = store.rows('findings/queue.csv')
            record = next(r for r in rows if r['id'] == finding_id)
            record.update(decision='case', case=identity, baseline=json.dumps(item['measures']), updated=now(), needs_review='')
            store.put_rows('findings/queue.csv', rows, FIELDS)
            append_history(store, [dict(at=now(), id=finding_id, type='action', from_state=item['state'], to_state=item['state'],
                                        decision='case', measures=json.dumps(item['measures']), note='Created case ' + identity)])
        return get_case(store, identity)


def save_case(store, data):
    from .findings import FIELDS, append_history, view
    identity = str(data.get('id') or '')
    with store.lock:
        current = get_case(store, identity)
        identity = current['id']
        if data.get('hash') != current['hash']:
            raise ValueError('This case changed. Reload before saving your notes.')
        meta, body = read_record(case_path(store, identity))
        status = data.get('status', meta['status'])
        if status not in {'open', 'closed'}:
            raise ValueError('Choose open or closed')
        priority = data.get('priority', meta.get('priority', 'P1'))
        if priority not in {'P0', 'P1', 'P2'}:
            raise ValueError('Choose P0, P1 or P2')
        closing = status == 'closed' and meta['status'] != 'closed'
        reopening = status == 'open' and meta['status'] == 'closed'
        rows = store.rows('findings/queue.csv')
        flagged = {r['id'] for r in rows if r.get('case') == identity and r.get('needs_review') == '1'}
        # Closing, reopening or saving an open case is the user's look at the
        # change: record new baselines so the same change does not keep resurfacing.
        if closing or reopening or (status == 'open' and flagged):
            result = view(store)
            by_id = {i['id']: i for i in result['findings']}
            baselines = dict(meta.get('baselines') or {})
            for key in meta['findings']:
                if key in by_id and (closing or reopening or key in flagged):
                    baselines[key] = by_id[key]['measures']
            meta['baselines'] = baselines
            note = ('Closed case ' if closing else 'Reopened case ' if reopening else 'Reviewed change in case ') + identity
            rows = store.rows('findings/queue.csv')
            added = []
            for row in rows:
                if row.get('case') == identity and row['id'] in baselines and (closing or reopening or row['id'] in flagged):
                    row.update(decision='case', until='', baseline=json.dumps(baselines[row['id']]), updated=now(), needs_review='')
                    added.append(dict(at=now(), id=row['id'], type='action', from_state=row['last_state'], to_state=row['last_state'],
                                      decision='case', measures=row['baseline'], note=note))
            store.put_rows('findings/queue.csv', rows, FIELDS)
            append_history(store, added)
        meta.update(status=status, priority=priority, title=str(data.get('title', meta['title'])).strip()[:160] or meta['title'],
                    resolution=str(data.get('resolution', meta.get('resolution', ''))), updated=now())
        saved_body = str(data.get('body', body))
        if 'title' in data:
            saved_body = re.sub(r'^# [^\n]*', lambda _: '# ' + meta['title'], saved_body, count=1)
        store.write(f'cases/{identity}/case.md', markdown_record(meta, saved_body))
        return get_case(store, identity)


def add_comment(store, data):
    identity = str(data.get('id') or '')
    with store.lock:
        identity = get_case(store, identity)['id']
        num = _next_comment_number(store, identity)
        meta = {'author': 'you', 'number': num, 'created': now()}
        body = str(data.get('text') or '').strip()
        if data.get('source'):
            source = str(data['source'])
            target = store.path(source)
            rel = str(target.relative_to(store.root))
            if target.suffix != '.md' or not (rel.startswith('chats/') or rel.startswith('cases/') and '/threads/' in rel):
                raise ValueError('Choose a saved chat turn')
            source = rel
            record, answer = read_record(target)
            if record.get('kind') != 'chat':
                raise ValueError('Choose a chat answer')
            messages = list(record.get('history') or []) + [{'role': 'user', 'text': record.get('question', '')}, {'role': 'assistant', 'text': answer}]
            index = int(data.get('message', len(messages)-1))
            if not 0 <= index < len(messages) or messages[index].get('role') != 'assistant':
                raise ValueError('Choose an agent reply')
            body = messages[index]['text']
            original = record if index == len(messages)-1 else None
            if original is None and record.get('conversation_id'):
                folder = str(target.parent.relative_to(store.root))
                for turn in store.records(folder):
                    if (turn.get('conversation_id') == record['conversation_id'] and
                            len(turn.get('history') or []) + 1 == index and turn['body'].strip() == body.strip()):
                        original = turn
                        source = turn['path']
                        break
            # An old reply quoted in a newer transcript is not evidence of the newer
            # turn's date, snapshot or model. Leave unavailable provenance explicit.
            original = original or {}
            reported = next((m for m in reversed(original.get('agents') or [])
                             if isinstance(m, dict) and m.get('role') == 'answer'), {})
            meta.update(author='agent', source=source, message=index,
                        agent=original.get('agent') or messages[index].get('agent') or 'unknown',
                        model=original.get('model') or reported.get('model') or 'unknown',
                        snapshot=(original.get('provenance') or {}).get('snapshot', original.get('snapshot', '')),
                        source_created=original.get('created', ''))
        if meta.get('snapshot'):
            dates = [a.get('as_of', '') for a in store.rows(f"snapshots/{meta['snapshot']}-accounts.csv") if a.get('as_of')]
            meta['as_of'] = min(dates, default='')
        if not body:
            raise ValueError('Write a comment')
        body = re.sub(r'\n*```holdview-signal-claims[\s\S]*?(?:```|$)\s*$', '', body).strip()
        path = f'cases/{identity}/comments/{num}.md'
        store.write(path, markdown_record(meta, body), immutable=True)
        case_meta, case_body = read_record(case_path(store, identity))
        case_meta['last_comment_number'] = num
        case_meta['updated'] = now()
        store.write(f'cases/{identity}/case.md', markdown_record(case_meta, case_body))
        return get_case(store, identity)


def edit_comment(store, data):
    identity = str(data.get('id') or '')
    rel = str(data.get('path') or '')
    text = str(data.get('text') or '').strip()
    if not text:
        raise ValueError('Write a comment')
    with store.lock:
        identity = get_case(store, identity)['id']
        target = store.path(rel)
        clean = str(target.relative_to(store.root))
        prefix = f'cases/{identity}/comments/'
        if not clean.startswith(prefix) or target.suffix != '.md' or not target.is_file():
            raise ValueError('Choose a comment in this case')
        meta, _ = read_record(target)
        if meta.get('author') == 'holdview':
            raise ValueError('Holdview system notes cannot be edited')
        meta['updated'] = now()
        store.write(clean, markdown_record(meta, text))
        case_meta, case_body = read_record(case_path(store, identity))
        case_meta['updated'] = now()
        store.write(f'cases/{identity}/case.md', markdown_record(case_meta, case_body))
        return get_case(store, identity)


def delete_comment(store, data):
    identity = str(data.get('id') or '')
    rel = str(data.get('path') or '')
    with store.lock:
        identity = get_case(store, identity)['id']
        target = store.path(rel)
        clean = str(target.relative_to(store.root))
        prefix = f'cases/{identity}/comments/'
        if not clean.startswith(prefix) or target.suffix != '.md' or not target.is_file():
            raise ValueError('Choose a comment in this case')
        meta, _ = read_record(target)
        if meta.get('author') == 'holdview':
            raise ValueError('Holdview system notes cannot be deleted')
        last_number = _next_comment_number(store, identity) - 1
        target.unlink()
        case_meta, case_body = read_record(case_path(store, identity))
        case_meta['last_comment_number'] = last_number
        case_meta['updated'] = now()
        store.write(f'cases/{identity}/case.md', markdown_record(case_meta, case_body))
        return get_case(store, identity)


def context(store, identity):
    case = get_case(store, identity)
    comments = []
    remaining = 24_000
    by_activity = sorted(case['comments'], key=lambda c: (str(c.get('updated') or c.get('created', '')), str(c.get('created', ''))))
    for comment in reversed(by_activity):
        if remaining <= 0:
            break
        text = comment['body'][:remaining]
        if not text:
            continue
        comments.append({**{k: comment.get(k) for k in ('number', 'path', 'created', 'updated', 'author', 'agent', 'model', 'source', 'source_created', 'as_of') if k in comment},
                         'text': text, 'truncated': len(text) < len(comment['body'])})
        remaining -= len(text)
    omitted = len(case['comments']) - len(comments)
    return {'case': {k: case.get(k) for k in ('id', 'number', 'title', 'status', 'priority', 'resolution', 'body', 'findings', 'tickers', 'accounts', 'updated', 'path')},
            'comments_recent_first': comments, 'comments_total': len(case['comments']),
            'comments_omitted': omitted, 'comments_truncated': bool(omitted or any(c['truncated'] for c in comments))}
