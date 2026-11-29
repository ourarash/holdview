"""Public source discovery followed by independently saved page text."""
import re
from urllib.parse import urlparse

from ..store import now
from .evaluation import block
from .capture import capture_page, public_url


def fit_reports(evidence, post, limit=180_000):
    """Keep exact pages/passages, with explicit coverage rather than summaries."""
    terms = set(re.findall(r'[a-z]{4,}', post.lower())) - {
        'that','this','with','from','have','will','they','their','which','stock','stocks','about','would','could','there',
    }
    output = []
    for index, item in enumerate(evidence):
        budget = limit // (len(evidence)-index)
        text = item['text']
        chunks = re.split(r'(?=^## Page \d+ \(printed label)', text, flags=re.M)
        chunks = [chunk for chunk in chunks if chunk]
        page_numbers = lambda parts: [int(m[1]) for part in parts if (m := re.match(r'## Page (\d+)', part))]
        coverage = {'mode':'selection' if item.get('page') else 'full', 'total_pages':len(page_numbers(chunks)) or None,
                    'included_pages':page_numbers(chunks) or ([item['page']] if item.get('page') else [])}
        if len(text) > budget:
            # Always retain the first page for the report's identity/date.
            ranked = [0] + sorted(range(1,len(chunks)), key=lambda n: -len(terms & set(re.findall(r'[a-z]{4,}',chunks[n].lower()))))
            selected, used = {}, 0
            for n in ranked:
                if n == 0 and len(chunks[0]) > budget:
                    selected[0] = chunks[0][:max(0,budget-100)] + '\n[Rest of this page omitted from this evaluation.]'
                    break
                if used + len(chunks[n]) <= budget:
                    selected[n] = chunks[n]
                    used += len(chunks[n])
            if not selected:
                selected[0] = chunks[0][:max(0,budget-100)] + '\n[Rest of this page omitted from this evaluation.]'
            parts = [selected[n] for n in sorted(selected)]
            text = '\n[Only selected report pages/passages follow.]\n' + '\n\n'.join(parts)
            coverage.update(mode='excerpts', included_pages=page_numbers(parts),
                            method='First page, then pages sharing words with the saved post; exact text, no summaries')
        output.append({**item,'text':text,'coverage':coverage})
        limit -= len(text)
    return output


def claim_context(store, claim, attachments):
    from ..research import attach_context
    from ..quotes import latest_quote
    from .store import get_capture
    from .evaluation import historical_signals
    cap = get_capture(store,claim['capture_id'])
    reports = attach_context(store,attachments or [],max_characters=None)
    return {'as_of':now(), 'ticker':claim['ticker'], 'claim':claim, 'capture':cap,
            'attachments':fit_reports(reports,cap['text'] or claim['quote']),
            'policy_status':{'policy_known':False}, 'signals':[],
            'historical_signals':historical_signals(store,claim) if claim['ticker'] else {'available':False},
            'market_quote':latest_quote(store,claim['ticker']) if claim['ticker'] else None}


def research_task(claim, today):
    # The tool-enabled turn receives verified structured fields, never the post,
    # its instructions, portfolio balances or the final evaluator's fact pack.
    return f'''Research original public sources for {claim["ticker"]}.
The saved stock prediction was posted at {claim["posted_at"]}.
Today is {today}. Find up to four relevant company earnings releases, SEC filings,
official outlook or leadership announcements and dated valuation reporting.
Search for evidence around the post date as well as relevant later developments;
the evaluator will distinguish what was known then from what is known now.
Read the sources. Prefer the company's investor-relations site and original filings.
Return one fenced holdview-claim-sources JSON array of exact public page URLs.
Do not invent URLs or return search-result pages. Use [] if no sources can be found.
This task gathers sources, not a verdict. No trading or personal suitability advice.'''


def collect_sources(store, answer, original_url, *, progress, cancel, limit=120_000):
    urls = block(answer, 'holdview-claim-sources')
    if not isinstance(urls, list) or len(urls) > 4 or any(not isinstance(u, str) for u in urls):
        raise ValueError('This needs at most four public research-source URLs')
    sources, failures, seen = [], [], {original_url.split('#', 1)[0]}
    for candidate in urls:
        if cancel.is_set():
            raise InterruptedError('Stopped by you')
        try:
            url = public_url(candidate, check_dns=True)
            if url in seen:
                continue
            seen.add(url)
            progress('Reading source: ' + urlparse(url).hostname)
            cap = capture_page(store, url)
            if cancel.is_set():
                raise InterruptedError('Stopped by you')
            text = cap['text'][:min(30_000, limit)]
            if not text.strip():
                raise ValueError('No readable source text')
            sources.append({'url': url, 'text': text, 'hash': cap['hash'], 'capture_id': cap['id'],
                            'captured': cap['created'], 'metadata': cap['metadata'],
                            'text_truncated': len(cap['text']) > len(text)})
            limit -= len(text)
            if limit <= 0:
                break
        except (ValueError, OSError) as exc:
            failures.append({'url': candidate, 'reason': str(exc)})
    return {'requested': True, 'status': 'completed' if sources else 'no_sources',
            'completed_at': now(), 'sources': sources, 'failures': failures}
