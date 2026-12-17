"""Dated web captures prepared with the user's browser before a review."""
import json
from urllib.parse import urlparse


def corrected_kind(source):
    """Correct old broad-domain labels from the original URL, without rewriting archived evidence."""
    from .web_capture import _infer_kind
    inferred = _infer_kind(source.get('source_url'), source.get('page_title', ''), source.get('original_name', ''), [])
    if source.get('kind') == 'merrill_stock_story' and inferred == 'merrill_fundamentals':
        return inferred
    return source.get('kind', '')


def saved_web_sources(store):
    sources = []
    for path in (store.root/'research').rglob('*metadata.json'):
        source = json.loads(path.read_text())
        if not isinstance(source,dict) or not any(k in source for k in ('archive','reader','context')):continue
        for key in ('archive', 'reader', 'context'):
            if not str(source.get(key, '')).startswith('research/'):
                raise ValueError(f'this needs a research/web/{key} path in the saved source record')
            store.path(source[key])
        if not all(source.get(key) for key in ('ticker', 'kind', 'captured', 'hash')):
            raise ValueError('this needs a ticker, source kind, capture date and archive hash')
        if urlparse(source.get('source_url', '')).scheme not in {'https', 'http'}:
            raise ValueError('this needs the original web-source URL')
        from .web_capture import CAPTURE_LABELS
        kind = corrected_kind(source)
        if kind != source['kind']:
            source.update(kind=kind, name=source['ticker'] + ' · ' + CAPTURE_LABELS['merrill_fundamentals'],
                          identity_note='This is a Merrill Fundamentals page, identified by its original URL. The original capture used an incorrect Stock Story label; its archived text is unchanged.')
        source['name'] = source.get('name') or source['ticker'] + ' · ' + CAPTURE_LABELS.get(source['kind'], 'Saved web page')
        source['available'] = all(store.path(source[key]).is_file() for key in ('archive', 'reader', 'context'))
        archive_path = store.root / source['archive']
        source['size_bytes'] = archive_path.stat().st_size if archive_path.is_file() else None
        from .research_figures import prepared_figures
        source['figures'] = prepared_figures(store, source.get('figures'))
        sources.append(source)
    return sorted(sources, key=lambda source: source.get('captured', ''), reverse=True)
