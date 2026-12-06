"""Reject explicit input failures without treating ordinary research unknowns as errors."""
import re


class IncompleteResponseError(RuntimeError):
    pass


def failure_reason(text):
    clean = re.sub(r'[*_\x60\\]', '', str(text or '')).strip()
    patterns = (
        r"(?im)^\s*(?:I|we)\s+(?:cannot|can't|can not|am unable to|are unable to)\s+(?:fully\s+)?(?:complete|finish|perform)\s+(?:this|the|your|a|my)\s+(?:requested\s+)?(?:full\s+)?(?:risk\s+)?(?:request|review|assessment|analysis)\b",
        r"(?im)^\s*(?:the\s+)?(?:incoming|input)\s+prompt\s+(?:was|has been|is)\s+truncated\b",
        r"(?im)^\s*(?:this|my|the requested)\s+(?:risk\s+)?(?:review|assessment|analysis)\s+(?:is|remains)\s+(?:incomplete|only partial)\b",
        r"(?im)^\s*(?:I|we)\s+(?:have\s+)?(?:only received|did not receive|have not received)\s+(?:batch|part|the (?:full|complete) (?:prompt|request|documents))\b",
    )
    if any(re.search(pattern, clean[:2500]) for pattern in patterns):
        return 'The agent reported an incomplete review or truncated/missing input. Its response is preserved, but the review did not complete.'
    return ''


def require_complete(text):
    reason = failure_reason(text)
    if reason:
        raise IncompleteResponseError(reason)


def annotate(job):
    """Correct older success labels on a copy; preserve original saved artifacts."""
    incomplete = []
    for role, call in job.get('agent_calls', {}).items():
        if call.get('status') not in {'completed', 'incomplete'}:
            continue
        messages = ''.join(str(a.get('text', '')) for a in job.get('activities', [])
                           if a.get('role') == role and a.get('kind') == 'message'
                           and (not call.get('started_at') or not a.get('at') or a['at'] >= call['started_at']))
        reason = failure_reason(job.get('drafts', {}).get(role, ''))
        if not reason and call.get('input_coverage', {}).get('status') != 'completed':
            reason = failure_reason(messages)
        if reason:
            call.update(status='incomplete', error=reason)
            incomplete.append(role)
    job['incomplete_roles'] = incomplete
    return job
