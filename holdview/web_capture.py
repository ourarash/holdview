"""Direct .mhtml and .html web-archive import and sanitized reader preparation."""
from __future__ import annotations

import base64
from datetime import date
from email import policy
from email.parser import BytesParser
from html import escape, unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import quote, urlparse

from .store import digest, now
from .capture_time import capture_time

WEB_CAPTURE_LIMIT = 30 * 1024 * 1024
WEB_CAPTURE_SUFFIXES = {'.mhtml', '.mht', '.html', '.htm'}
INLINE_IMAGE_TYPES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}
CAPTURE_LABELS = {'merrill_stock_story': 'Merrill Stock Story', 'merrill_fundamentals': 'Merrill Fundamentals'}


def _clean_slug(text):
    slug = re.sub(r'[^A-Za-z0-9._-]+', '-', str(text or '')).strip('-.')
    return (slug[:64] or 'web-capture')


def _decode_bytes(raw, charset=None):
    for enc in [charset, 'utf-8', 'cp1252', 'latin-1']:
        if not enc:
            continue
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode('utf-8', errors='replace')


def _extract_mhtml(data):
    """Return (html_text, source_url, inline_assets) parsed from an MHTML archive."""
    msg = BytesParser(policy=policy.default).parsebytes(data)
    root_url = str(msg.get('Snapshot-Content-Location') or msg.get('Content-Location') or '').strip()
    html_text = ''
    assets = {}
    parts = list(msg.walk()) if msg.is_multipart() else [msg]
    for part in parts:
        ctype = (part.get_content_type() or '').lower()
        payload = part.get_payload(decode=True)
        if payload is None:
            continue
        loc = str(part.get('Content-Location') or '').strip()
        cid = str(part.get('Content-ID') or '').strip().strip('<>')
        if ctype == 'text/html' and not html_text:
            html_text = _decode_bytes(payload, part.get_content_charset())
            if not root_url and loc:
                root_url = loc
        elif ctype in INLINE_IMAGE_TYPES and len(payload) <= 512 * 1024:
            uri = f'data:{ctype};base64,{base64.b64encode(payload).decode("ascii")}'
            if loc:
                assets[loc] = uri
            if cid:
                assets['cid:' + cid] = uri
    if not html_text:
        raise ValueError('this needs an MHTML archive containing a readable HTML document')
    return html_text, root_url, assets


def _extract_html_url(html_text):
    saved_match = re.search(r'<!--\s*saved from url=\(\d+\)(https?://[^\s>]+)\s*-->', html_text, re.I)
    if saved_match:
        return saved_match.group(1).strip()
    for pattern in (
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\'](https?://[^"\']+)["\']',
        r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\'](https?://[^"\']+)["\']',
    ):
        match = re.search(pattern, html_text, re.I)
        if match:
            return unescape(match.group(1).strip())
    return ''


class _Sanitizer(HTMLParser):
    """Build sanitized readable HTML body and structured plain-text blocks."""

    DROP_TAGS = {'script', 'noscript', 'iframe', 'object', 'embed', 'style', 'svg', 'template', 'nav'}
    VOID_TAGS = {'br', 'hr', 'img', 'wbr'}
    BLOCK_TAGS = {'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li', 'blockquote', 'pre', 'tr', 'section', 'article', 'div'}
    ALLOW_TAGS = {
        'main', 'article', 'section', 'header', 'footer', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'p', 'div', 'span', 'strong', 'b', 'em', 'i', 'small', 'ul', 'ol', 'li', 'blockquote',
        'pre', 'code', 'table', 'thead', 'tbody', 'tr', 'th', 'td', 'a', 'img', 'br', 'hr', 'dl', 'dt', 'dd',
    }

    def __init__(self, assets=None):
        super().__init__(convert_charrefs=True)
        self.assets = assets or {}
        self.skip_depth = 0
        self.in_title = False
        self.title_parts = []
        self.html_out = []
        self.lines = []
        self._buf = []

    def _flush(self):
        text = ' '.join(''.join(self._buf).split())
        self._buf.clear()
        if text:
            self.lines.append(text)

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag == 'title' and self.skip_depth == 0:
            self.in_title = True
            return
        if tag in self.DROP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK_TAGS:
            self._flush()
        if tag not in self.ALLOW_TAGS:
            return
        safe_attrs = []
        for k, v in attrs:
            key = k.lower()
            val = '' if v is None else str(v)
            if key.startswith('on') or key in {'style', 'class', 'id', 'srcset'}:
                continue
            if tag == 'a' and key == 'href':
                low = val.strip().lower()
                if low.startswith(('http://', 'https://', '#')):
                    safe_attrs.append(('href', val.strip()))
                    safe_attrs.append(('target', '_blank'))
                    safe_attrs.append(('rel', 'noopener noreferrer'))
            elif tag == 'img' and key == 'src':
                mapped = self.assets.get(val.strip()) or (val.strip() if val.strip().startswith('data:image/') else '')
                if mapped:
                    safe_attrs.append(('src', mapped))
            elif key in {'alt', 'title', 'colspan', 'rowspan'}:
                safe_attrs.append((key, val))
        attr_str = ''.join(f' {k}="{escape(v, quote=True)}"' for k, v in safe_attrs)
        if tag == 'img' and not any(k == 'src' for k, _ in safe_attrs):
            return
        self.html_out.append(f'<{tag}{attr_str}>')

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag == 'title':
            self.in_title = False
            return
        if tag in self.DROP_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if tag in self.BLOCK_TAGS:
            self._flush()
        if tag in self.ALLOW_TAGS and tag not in self.VOID_TAGS:
            self.html_out.append(f'</{tag}>')

    def handle_data(self, data):
        if self.in_title:
            self.title_parts.append(data)
            return
        if self.skip_depth:
            return
        self._buf.append(data)
        self.html_out.append(escape(data, quote=False))

    def finish(self):
        self._flush()
        title = ' '.join(''.join(self.title_parts).split())
        # Deduplicate immediate consecutive identical lines often produced by responsive DOM clones.
        deduped = []
        for line in self.lines:
            if not deduped or deduped[-1] != line:
                deduped.append(line)
        return title, ''.join(self.html_out), deduped


def _infer_ticker(ticker, name, source_url, title, lines):
    cleaned = str(ticker or '').upper().strip()
    if cleaned:
        if not re.fullmatch(r'[A-Z0-9.^-]{1,25}', cleaned):
            raise ValueError('this needs a valid ticker symbol')
        return cleaned
    for text in (source_url or '', Path(name or '').stem, title or ''):
        match = re.search(r'stock-story/([A-Z0-9.^-]{1,12})\b', text, re.I)
        if match:
            return match.group(1).upper()
        # Chrome names a saved Merrill page after its title: "Merrill Edge - Profile: AAPL - APPLE INC. - Stock Story"
        # (the colon becomes "_" in the file name).
        match = re.search(r'\bProfile[:_]\s*([A-Z][A-Z0-9.]{0,9})\s+-', text)
        if match:
            return match.group(1)
        lead = re.match(r'^([A-Z]{1,6})\b(?:\s*[-·_:]|$)', text.strip())
        if lead:
            return lead.group(1)
    sample = ' '.join(lines[:10])
    match = re.search(r'\bStock Story\s*[-·:]\s*([A-Z]{1,6})\b', sample)
    if match:
        return match.group(1)
    raise ValueError('Select or enter a ticker for this web archive')


def _infer_kind(source_url, title, name, lines):
    parsed = urlparse(source_url or '')
    host = (parsed.hostname or '').lower()
    merrill_host = host == 'ml.com' or host.endswith('.ml.com') or host == 'merrilledge.com' or host.endswith('.merrilledge.com')
    path = parsed.path.lower()
    # The saved page route is stronger evidence than shared navigation labels.
    if merrill_host and path.endswith('/ristocksfundamentals.aspx'):
        return 'merrill_fundamentals'
    if merrill_host and (path.endswith('/ristocksstory.aspx') or re.match(r'^/?stock-story/', parsed.fragment, re.I)):
        return 'merrill_stock_story'
    label = (title or Path(name or '').stem).lower()
    if merrill_host or re.search(r'\bmerrill\b', label):
        if re.search(r'\bfundamentals\b', label):
            return 'merrill_fundamentals'
        if re.search(r'\bstock story\b', label):
            return 'merrill_stock_story'
    return 'web_capture'


def _context_page_text(content):
    marker = '\n## Captured page text\n\n'
    if marker not in content:
        return ''
    return content.split(marker, 1)[1].rstrip('\n')


def upload_web_capture(store, name, data, *, ticker='', source_url='', captured='', dedupe_text=False):
    """Validate, archive, sanitize and index a saved .mhtml or .html webpage."""
    suffix = Path(str(name or '')).suffix.lower()
    if suffix not in WEB_CAPTURE_SUFFIXES:
        raise ValueError('this needs a Chrome .mhtml or .html web archive')
    if not data or not isinstance(data, (bytes, bytearray)):
        raise ValueError('this needs a non-empty .mhtml or .html file')
    raw = bytes(data)
    if len(raw) > WEB_CAPTURE_LIMIT:
        raise ValueError('Web archive exceeds the 30 MB local upload limit')

    captured_iso = str(captured or now()).strip()
    date.fromisoformat(captured_iso[:10])
    day = captured_iso[:10]
    captured_display = capture_time(captured_iso, store.settings()['timezone'])

    if suffix in {'.mhtml', '.mht'}:
        html_text, embedded_url, assets = _extract_mhtml(raw)
    else:
        html_text = _decode_bytes(raw)
        embedded_url = _extract_html_url(html_text)
        assets = {}

    parser = _Sanitizer(assets)
    parser.feed(html_text)
    parser.close()
    title, body_html, lines = parser.finish()
    if not lines:
        raise ValueError('No readable text could be extracted from this web archive')

    resolved_url = str(source_url or embedded_url or '').strip()
    symbol = _infer_ticker(ticker, name, resolved_url, title, lines)
    kind = _infer_kind(resolved_url, title, name, lines)

    url_inferred = False
    if urlparse(resolved_url).scheme not in {'http', 'https'} or not urlparse(resolved_url).hostname:
        url_inferred = True
        if kind == 'merrill_stock_story':
            resolved_url = f'https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/{symbol}/0'
        else:
            resolved_url = f'https://captured-page.local/{quote(Path(name).name)}'

    checksum = digest(raw)
    from .web_sources import saved_web_sources
    with store.lock:
        existing = next((s for s in saved_web_sources(store) if s['hash'] == checksum and s['available']), None)
        if existing:
            return {**existing, 'duplicate': True}

        label_part = _clean_slug(CAPTURE_LABELS.get(kind) or Path(name).stem)
        stem = f'research/web/{checksum[:12]}-{symbol}-{label_part}-{day}'
        archive_rel = stem + ('.mhtml' if suffix in {'.mhtml', '.mht'} else '.html')
        reader_rel = stem + '-reader.html'
        context_rel = stem + '-context.md'
        meta_rel = stem + '-metadata.json'

        display_name = f'{symbol} · {CAPTURE_LABELS.get(kind) or title or Path(name).stem}'

        reader_doc = (
            '<!doctype html><meta charset="utf-8">'
            f'<title>{escape(display_name)}</title>'
            '<style>body{font-family:system-ui,-apple-system,sans-serif;max-width:74ch;margin:28px auto;padding:0 18px;line-height:1.65;color:#1f2328}'
            'header{border-bottom:1px solid #d0d7de;padding-bottom:12px;margin-bottom:20px}'
            'small{color:#57606a;display:block}table{border-collapse:collapse;margin:14px 0}th,td{border:1px solid #d0d7de;padding:6px 10px;text-align:left}</style>'
            '<body>'
            f'<header><h1>{escape(display_name)}</h1>'
            f'<small>Captured {escape(captured_display)} · Source: {escape(resolved_url)}</small></header>'
            f'<main>{body_html}</main>'
            '</body>'
        )

        text_body = '\n\n'.join(lines)
        if len(text_body) > 120_000:
            text_body = text_body[:120_000] + '\n\n[Truncated cleanly at 120,000 characters; unchanged archive preserved.]'

        if dedupe_text:
            latest = next(
                (s for s in saved_web_sources(store)
                 if s['available'] and s['ticker'] == symbol and s['kind'] == kind and s['source_url'] == resolved_url),
                None,
            )
            if latest and _context_page_text(store.path(latest['context']).read_text(encoding='utf-8')) == text_body:
                return {**latest, 'duplicate': True}

        heading = f'# {symbol} — {CAPTURE_LABELS[kind]} snapshot' if kind in CAPTURE_LABELS else f'# {display_name}'
        note_lines = [
            heading,
            '',
            f'Captured: {captured_display}',
            f'Source: {resolved_url}' + (' (fallback metadata URL; original URL not embedded in saved file)' if url_inferred else ''),
            f'Archive: {archive_rel}',
            f'Archive SHA-256: {checksum}',
            f'Reader: {reader_rel}',
            f'Capture method: Direct {suffix} upload in Holdview; extracted visible text from original archive. Capture date is separate from dates reported inside the page. Original archive unchanged.',
            '',
            '## Captured page text',
            '',
            text_body,
        ]

        record = {
            'ticker': symbol,
            'kind': kind,
            'name': display_name,
            'page_title': title,
            'original_name': Path(name).name,
            'captured': captured_iso,
            'source_url': resolved_url,
            'archive': archive_rel,
            'hash': checksum,
            'reader': reader_rel,
            'context': context_rel,
        }

        archive_target = store.path(archive_rel)
        archive_target.parent.mkdir(parents=True, exist_ok=True)
        with archive_target.open('xb') as f:
            f.write(raw)
        store.write(reader_rel, reader_doc, immutable=True)
        store.write(context_rel, '\n'.join(note_lines) + '\n', immutable=True)
        store.write(meta_rel, json.dumps(record, indent=2), immutable=True)
        return {**record, 'available': True, 'size_bytes': len(raw), 'duplicate': False}
