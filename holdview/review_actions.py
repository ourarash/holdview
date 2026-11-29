"""Explicit, source-linked agent judgments; no verdict inferred from free text."""
import json
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

from .store import digest

LABELS = {'Hold', 'Watch', 'Consider trim', 'Consider adding', 'Review now'}
PROMPT = '''\nAppend one fenced holdview-action JSON object with ticker, verdict, reason, events.
verdict must be one of Hold, Watch, Consider trim, Consider adding, Review now.
reason must be an exact short passage from your visible answer and is labeled inference.
Each events entry needs date (YYYY-MM-DD), kind (fact / analyst opinion / inference), reason (an exact passage),
and source (a URL or local source path explicitly present in the frozen facts; include #page=N for a PDF).
Only include material developments that warrant reconsidering the holding. Never invent an event to fill this section.
Use events: [] when none qualifies. Each independent pass supplies its own verdict. Synthesis must not invent agreement.
These are research judgments, never orders, and cannot override code concentration/trigger rules.
'''


def latest_review(store, ticker):
    """Use saved creation time, not filename sort order or verdict availability."""
    def created(row):
        try:
            value = datetime.fromisoformat(row.get('created', '').replace('Z', '+00:00'))
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
        except (ValueError, TypeError):
            return datetime.min.replace(tzinfo=timezone.utc)
    return max((r for r in store.records('reviews') if r.get('kind') == 'review' and r.get('ticker') == ticker),
               key=lambda r: (created(r), r['path']), default=None)


def structured(answer):
    marker = '```holdview-action\n'
    if marker not in answer:
        return None, ''
    prose, raw = answer.split(marker, 1)
    try:
        value, end = json.JSONDecoder().raw_decode(raw.lstrip())
        if not raw.lstrip()[end:].lstrip().startswith('```') or not isinstance(value, dict):
            raise ValueError()
        return value, prose
    except (ValueError, TypeError):
        raise ValueError('This needs one valid holdview-action JSON object')


def source_index(pack):
    sources = {}
    def visit(value):
        if isinstance(value, dict):
            for key in ('path', 'url', 'source_url'):
                uri = value.get(key)
                if isinstance(uri, str) and (uri.startswith(('https://', 'http://', 'research/', 'sources/', 'filings/'))):
                    sources[uri.split('#', 1)[0]] = value.get('hash')
            for item in value.values():
                visit(item)
        elif isinstance(value, list):
            for item in value:
                visit(item)
    visit(pack)
    return sources


def assess(answer, ticker, pack, today):
    try:
        value, prose = structured(answer)
        if value is None:
            return None, [], ['Action verdict unavailable: this needs an explicit reviewer assessment.']
        if value.get('ticker') != ticker or value.get('verdict') not in LABELS:
            raise ValueError('This needs the supplied ticker and a known action label')
        reason = value.get('reason')
        if not isinstance(reason, str) or not 1 <= len(reason) <= 1200 or reason not in prose:
            raise ValueError('This needs an exact action-reason passage from the answer')
        if not isinstance(value.get('events'), list) or len(value['events']) > 10:
            raise ValueError('This needs at most ten sourced events')
        sources = source_index(pack)
        events, notes = [], []
        for event in value['events']:
            try:
                if not isinstance(event, dict) or event.get('kind') not in {'fact', 'analyst opinion', 'inference'}:
                    raise ValueError('This needs an event claim label')
                day = date.fromisoformat(event.get('date', ''))
                if day > today:
                    raise ValueError('This needs an event date on or before today')
                passage, source = event.get('reason'), event.get('source')
                if not isinstance(passage, str) or not 1 <= len(passage) <= 1200 or passage not in prose:
                    raise ValueError('This needs an exact sourced-event passage from the answer')
                if not isinstance(source, str) or source.split('#', 1)[0] not in sources:
                    raise ValueError('This needs an event source saved in the frozen fact pack')
                if source.startswith(('http:', 'https:')) and urlsplit(source).scheme not in {'http', 'https'}:
                    raise ValueError('This needs an HTTP source URL')
                events.append({'date': day.isoformat(), 'kind': event['kind'], 'reason': passage, 'source': source,
                               'source_hash': sources[source.split('#', 1)[0]],
                               'verification': 'Source identity attached; the event claim is agent judgment, not code-certified.'})
            except (ValueError, TypeError) as exc:
                notes.append('Event not used: '+str(exc))
        return {'verdict': value['verdict'], 'reason': reason, 'kind': 'inference'}, events, notes
    except (ValueError, TypeError) as exc:
        return None, [], ['Action verdict not used: '+str(exc)]


def agreement(passes):
    values = [row['verdict'] for row in passes.values() if row]
    return 'Unavailable: fewer than three explicit pass verdicts' if len(values) != 3 else (
        'All three pass verdicts agree' if len(set(values)) == 1 else 'Pass verdicts differ')


def freshness(store, review):
    from .file_catalog import catalog, input_signature
    from .following.service import signature, facts
    from .claims.store import signature as claims_signature, facts as claims_facts
    if (review.get('claims_hash') is not None and review['claims_hash'] != claims_signature(store,review['ticker']) or
            review.get('claims_hash') is None and claims_facts(store,review['ticker'])['items']):
        return True, 'New or corrected public claims are available.'
    current = signature(store, review['ticker'])
    if (review.get('following_hash') is not None and current != review['following_hash']
            or review.get('following_hash') is None and facts(store, review['ticker'])['items']):
        return True, 'New or changed disclosed-activity evidence is available.'
    if review.get('inputs_signature') != input_signature(store, review['ticker']):
        return True, 'Relevant broker facts or policy changed, or the saved input signature is unavailable.'
    row = next((r for r in catalog(store) if r['path'] == review['path']), None)
    if not row or row['freshness'] != 'current':
        return True, row['freshness_reason'] if row else 'Saved review freshness is unavailable.'
    brief = store.path('briefs/'+review['ticker']+'.md')
    current = brief.read_text() if brief.exists() else ''
    if review.get('brief_hash') != digest(current):
        return True, 'The investment brief changed after this review.'
    for source in review.get('attachments') or []:
        path = store.path(source['path'])
        if not path.exists() or digest(path.read_bytes()) != source.get('hash'):
            return True, 'An attached source changed or is unavailable.'
    return False, 'Current against the saved broker facts, policy, brief and available research.'


def pending_events(store, review, journal):
    if not review or journal and journal['created'] >= review.get('created', ''):
        return []
    values = []
    for event in review.get('action_events') or []:
        path = event['source'].split('#', 1)[0]
        if event.get('source_hash') and not path.startswith(('http://', 'https://')):
            original = store.path(path)
            if not original.exists() or digest(original.read_bytes()) != event['source_hash']:
                continue
        values.append(event)
    return values
