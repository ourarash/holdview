"""Show a saved MHTML web capture as it looked when captured, without running any of it.

The capture is third-party content. It is parsed read-only, every script, event handler,
frame, form target, refresh and <base> is removed, and only parts stored inside the archive
are referenced: the viewer never fetches anything from the original site.
"""
import email
import re
import threading
from collections import OrderedDict
from email import policy
from html import escape
from html.parser import HTMLParser
from urllib.parse import urldefrag, urlencode, urljoin

from .capture_time import capture_time

PAGE_CSP = ("default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
            "script-src 'none'; form-action 'none'; base-uri 'none'; frame-ancestors 'self'")
# A part opened directly (e.g. an SVG) must not run as Holdview.
PART_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; sandbox"
WRAPPER_CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; base-uri 'none'; form-action 'none'"

PART_TYPES = re.compile(r'^(image/|font/|text/css$|application/(font-|x-font-|vnd\.ms-fontobject$|octet-stream$))')
DROP_WITH_CONTENT = {'script', 'noscript', 'iframe', 'frame', 'frameset', 'object', 'applet', 'noembed', 'noframes', 'xmp', 'plaintext'}
DROP_VOID = {'embed', 'base', 'param', 'portal'}
URL_ATTRS = {'src', 'href', 'xlink:href', 'poster', 'background', 'data', 'lowsrc', 'dynsrc'}
SRCSET_ATTRS = {'srcset', 'imagesrcset'}
DROP_ATTRS = {'action', 'formaction', 'target', 'formtarget', 'ping', 'srcdoc', 'http-equiv', 'manifest', 'integrity', 'nonce'}
CSS_URL = re.compile(r'''url\(\s*(['"]?)([^'")]*?)\1\s*\)|@import\s+(['"])([^'"]*)\3''', re.I)

_cache = OrderedDict()
_lock = threading.Lock()
CACHE_SIZE = 3


class Capture:
    def __init__(self, raw):
        message = email.message_from_bytes(raw, policy=policy.compat32)
        self.parts, self.index = [], {}
        start = (message.get_param('start') or '').strip('<>')
        for part in message.walk():
            if part.is_multipart():
                continue
            body = part.get_payload(decode=True) or b''
            location = (part.get('Content-Location') or '').strip()
            cid = (part.get('Content-ID') or '').strip().strip('<>')
            self.parts.append({'type': part.get_content_type(), 'charset': part.get_content_charset() or 'utf-8',
                               'location': location, 'cid': cid, 'body': body})
            n = len(self.parts) - 1
            for key in (location and urldefrag(location)[0], location, cid and 'cid:' + cid):
                if key:
                    self.index.setdefault(key, n)
        html = [n for n, p in enumerate(self.parts) if p['type'] == 'text/html']
        if not html:
            raise ValueError('this saved web page has no HTML part to show')
        self.main = next((n for n in html if start and self.parts[n]['cid'] == start), html[0])
        self.title = message.get('Subject', '')
        self.rendered = {}

    def lookup(self, url, base):
        url = (url or '').strip()
        if not url or url.startswith('#') or url.lower().startswith('data:'):
            return None
        if not url.lower().startswith('cid:'):
            url = urljoin(base or '', url)
        bare, fragment = urldefrag(url)
        n = self.index.get(url, self.index.get(bare))
        if n is None or not PART_TYPES.match(self.parts[n]['type']):
            return None
        return n, fragment

    def base_for(self, n):
        location = self.parts[n]['location']
        return location if location.lower().startswith(('http://', 'https://')) else self.parts[self.main]['location']


def load(path):
    """Parsed capture, cached by file identity: archives are large and never rewritten."""
    stat = path.stat()
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    with _lock:
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key]
    capture = Capture(path.read_bytes())
    with _lock:
        _cache[key] = capture
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return capture


def part_url(archive, n, fragment=''):
    return '/api/research/original/part?' + urlencode({'path': archive, 'id': n}) + ('#' + fragment if fragment else '')


def rewrite_css(capture, archive, css, base):
    def replace(match):
        url = match.group(2) if match.group(2) is not None else match.group(4)
        if url.strip().startswith('#') or url.strip().lower().startswith('data:'):
            return match.group(0)
        found = capture.lookup(url, base)
        target = part_url(archive, *found) if found else 'data:,'
        return f'url("{target}")' if match.group(2) is not None else f'@import "{target}"'
    return CSS_URL.sub(replace, css)


class _Sanitizer(HTMLParser):
    def __init__(self, capture, archive):
        super().__init__(convert_charrefs=True)
        self.capture, self.archive, self.out = capture, archive, []
        self.base = capture.parts[capture.main]['location']
        self.skip, self.in_style = [], False

    def url(self, value):
        found = self.capture.lookup(value, self.base)
        return part_url(self.archive, *found) if found else None

    def attrs(self, tag, attrs):
        kept = []
        for name, value in attrs:
            name = name.lower()
            if name.startswith('on') or name in DROP_ATTRS:
                continue
            if value is not None and re.match(r'\s*(javascript|vbscript):', value, re.I):
                continue
            if name in URL_ATTRS:
                if value is None:
                    continue
                if value.strip().startswith('#'):
                    kept.append((name, value))
                    continue
                if tag in {'a', 'area'}:
                    kept.append(('title', value))  # Original link target, shown as text only.
                    continue
                value = self.url(value)
                if not value:
                    continue
            elif name in SRCSET_ATTRS and value:
                candidates = []
                for item in value.split(','):
                    bits = item.strip().split(None, 1)
                    target = bits and self.url(bits[0])
                    if target:
                        candidates.append(' '.join([target, *bits[1:]]))
                if not candidates:
                    continue
                value = ', '.join(candidates)
            elif name == 'style' and value:
                value = rewrite_css(self.capture, self.archive, value, self.base)
            kept.append((name, value))
        return kept

    def emit_tag(self, tag, attrs, close):
        if self.skip:
            if tag in DROP_WITH_CONTENT and not close:
                self.skip.append(tag)
            return
        if tag in DROP_WITH_CONTENT:
            if not close:
                self.skip.append(tag)
            return
        if tag in DROP_VOID or (tag == 'meta' and any(n.lower() in {'http-equiv', 'charset'} for n, _ in attrs)):
            return
        if tag in {'set', 'animate'} and any(n.lower() == 'attributename' and (v or '').lower() in {'href', 'xlink:href'} for n, v in attrs):
            return
        if tag == 'link':
            rel = next((v or '' for n, v in attrs if n.lower() == 'rel'), '').lower().split()
            if not {'stylesheet', 'icon'} & set(rel):
                return
        attrs = self.attrs(tag, attrs)
        if tag == 'link' and not any(n == 'href' for n, _ in attrs):
            return
        text = ''.join(f' {n}' if v is None else f' {n}="{escape(v, quote=True)}"' for n, v in attrs)
        self.out.append(f'<{tag}{text}{" /" if close else ""}>')
        if tag == 'style' and not close:
            self.in_style = True

    def handle_starttag(self, tag, attrs):
        self.emit_tag(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self.emit_tag(tag, attrs, True)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag in DROP_WITH_CONTENT or tag in DROP_VOID:
            return
        if tag == 'style':
            self.in_style = False
        self.out.append(f'</{tag}>')

    def handle_data(self, data):
        if self.skip:
            return
        if self.in_style:
            self.out.append(rewrite_css(self.capture, self.archive, data, self.base).replace('</', '<\\/'))
        else:
            self.out.append(escape(data, quote=False))

    def handle_decl(self, decl):
        if decl.lower().startswith('doctype'):
            self.out.append(f'<!{decl}>')


def page(capture, archive):
    """The main HTML part, script-free and pointing only at archived parts."""
    if 'page' not in capture.rendered:
        part = capture.parts[capture.main]
        sanitizer = _Sanitizer(capture, archive)
        sanitizer.feed(part['body'].decode(part['charset'], 'replace'))
        sanitizer.close()
        document = ''.join(sanitizer.out)
        # Links in the capture stay visible but cannot leave the saved page.
        guard = '<style>a[title]{cursor:default}</style>'
        document = document.replace('</head>', guard + '</head>', 1) if '</head>' in document else guard + document
        capture.rendered['page'] = ('<!DOCTYPE html>' if not document.lstrip().lower().startswith('<!doctype') else '') + document
    return capture.rendered['page'].encode('utf-8')


def part(capture, archive, n):
    if not 0 <= n < len(capture.parts) or n == capture.main:
        raise ValueError('this archived page has no such saved part')
    item = capture.parts[n]
    if not PART_TYPES.match(item['type']):
        raise ValueError('only archived styles, images and fonts can be shown')
    if item['type'] == 'text/css':
        key = ('css', n)
        if key not in capture.rendered:
            css = item['body'].decode('utf-8', 'surrogateescape')
            capture.rendered[key] = rewrite_css(capture, archive, css, capture.base_for(n)).encode('utf-8', 'surrogateescape')
        return capture.rendered[key], 'text/css; charset=utf-8'
    return item['body'], item['type']


def wrapper(source, archive, notice='', *, timezone='America/Los_Angeles'):
    """Small Holdview frame around the sandboxed capture (no scripts in either document)."""
    captured = escape(capture_time(source.get('captured', ''), timezone))
    frame = '/api/research/original/page?' + urlencode({'path': archive})
    text = '/#' + urlencode({'view': 'file', 'path': source['context']})
    download = '/api/research/archive?' + urlencode({'path': archive})
    identity = f'<p class="note">{escape(source["identity_note"])}</p>' if source.get('identity_note') else ''
    return f'''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(source.get('name') or 'Saved web page')} · original</title>
<style>
html,body{{height:100%;margin:0}}body{{display:flex;flex-direction:column;font:14px/1.5 system-ui,sans-serif;color:#1d2433;background:#f4f5f7}}
header{{padding:10px 16px;border-bottom:1px solid #d6d9df;background:#fff;display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline}}
h1{{font-size:15px;margin:0}}.meta{{color:#5b6475;overflow-wrap:anywhere}}nav{{margin-left:auto;display:flex;gap:12px}}
a{{color:#1f5fbf}}.note,aside{{flex-basis:100%;margin:4px 0 0;padding:8px 10px;border:1px solid #c9a227;border-radius:6px;background:#fff8e1}}
iframe{{flex:1;border:0;width:100%;background:#fff}}
@media (prefers-color-scheme:dark){{body{{background:#14171c;color:#e4e7ec}}header{{background:#1c2027;border-color:#333a45}}.meta{{color:#9aa3b2}}a{{color:#7fb0ff}}.note,aside{{background:#2b2512;border-color:#7a6418}}}}
</style></head><body>
<header><h1>{escape(source.get('name') or 'Saved web page')}</h1>
<span class="meta">Captured {captured} · Original page: <span>{escape(source.get('source_url', ''))}</span></span>
<nav><a href="{escape(text, quote=True)}" target="_blank" rel="noopener">Text version</a><a href="{escape(download, quote=True)}">Download archive</a></nav>
{identity}{notice}</header>
<iframe src="{escape(frame, quote=True)}" sandbox="allow-same-origin" title="Saved original page" referrerpolicy="no-referrer"></iframe>
</body></html>'''


def find_source(sources, relative):
    """The registered capture that owns this archive, text or reader path."""
    source = next((s for s in sources if relative in {s.get('archive'), s.get('context'), s.get('reader')}), None)
    if not source or not source['available']:
        raise ValueError('this needs an available, registered web-source capture')
    return source

