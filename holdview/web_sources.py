"""Dated web captures prepared with the user's browser before a review."""
import json
from urllib.parse import urlparse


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
        source['name'] = source.get('name') or source['ticker'] + ' · Merrill Stock Story'
        source['available'] = all(store.path(source[key]).is_file() for key in ('archive', 'reader', 'context'))
        from .research_figures import prepared_figures
        source['figures'] = prepared_figures(store, source.get('figures'))
        sources.append(source)
    return sorted(sources, key=lambda source: source.get('captured', ''), reverse=True)
