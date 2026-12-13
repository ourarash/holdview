import base64
import json
import re

import pytest

from holdview import web_original
from holdview.store import digest
from holdview.web_sources import saved_web_sources

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==')
PAGE = '''<!DOCTYPE html><html><head><base href="https://evil.example/">
<meta http-equiv="refresh" content="0;url=https://evil.example/">
<link rel="stylesheet" href="cid:css-1@mhtml.blink"><link rel="preload" href="https://broker.example/x.js">
<script>window.stolen = document.cookie</script></head>
<body onload="alert(1)"><h1 class="headline" onclick="steal()">Synthetic Stock Story</h1>
<p style="background:url(assets/logo.png)">Price &amp; margin &lt;up&gt;</p>
<img src="https://broker.example/assets/logo.png" onerror="steal()" alt="logo">
<img src="https://cdn.example/missing.png" alt="missing">
<a href="https://broker.example/trade" target="_top">Trade</a> <a href="javascript:steal()">Bad</a> <a href="#top">Top</a>
<form action="https://broker.example/order"><button formaction="https://evil.example">Buy</button></form>
<iframe src="cid:frame-2@mhtml.blink"><p>inside frame</p></iframe>
<svg><script>steal()</script><set attributeName="href" to="javascript:steal()"/></svg>
</body></html>'''
CSS = '.headline{color:rgb(1, 2, 3);background:url("assets/logo.png")} @import "https://cdn.example/other.css";'


def mhtml(page=PAGE):
    boundary = '----Boundary--test'
    def part(headers, body):
        return f'--{boundary}\r\n' + ''.join(f'{k}: {v}\r\n' for k, v in headers.items()) + '\r\n' + body + '\r\n'
    return ('From: <Saved by Blink>\r\nSnapshot-Content-Location: https://broker.example/story\r\nSubject: Synthetic\r\n'
            f'MIME-Version: 1.0\r\nContent-Type: multipart/related;\r\n\ttype="text/html";\r\n\tboundary="{boundary}"\r\n\r\n'
            + part({'Content-Type': 'text/html', 'Content-ID': '<frame-1@mhtml.blink>', 'Content-Transfer-Encoding': 'base64',
                    'Content-Location': 'https://broker.example/story#/NVDA'}, base64.encodebytes(page.encode()).decode())
            + part({'Content-Type': 'text/css', 'Content-Transfer-Encoding': 'quoted-printable',
                    'Content-Location': 'cid:css-1@mhtml.blink'}, CSS)
            + part({'Content-Type': 'image/png', 'Content-Transfer-Encoding': 'base64',
                    'Content-Location': 'https://broker.example/assets/logo.png'}, base64.encodebytes(PNG).decode())
            + part({'Content-Type': 'text/html', 'Content-ID': '<frame-2@mhtml.blink>', 'Content-Transfer-Encoding': 'quoted-printable'},
                   '<script>steal()</script>')
            + f'--{boundary}--\r\n').encode()


def save_capture(store, ticker='NVDA', stamp='2026-11-29'):
    """Registered synthetic capture with an original, reader and text extract."""
    base = f'research/web/abc123-{ticker}-Stock-Story-{stamp}'
    raw = mhtml()
    record = {'ticker': ticker, 'kind': 'merrill_stock_story', 'captured': stamp + 'T21:14:00+00:00',
              'source_url': 'https://broker.example/story#/' + ticker, 'archive': base + '.mhtml',
              'reader': base + '-reader.html', 'context': base + '-context.md', 'hash': digest(raw)}
    store.path(record['archive']).parent.mkdir(parents=True, exist_ok=True)
    store.path(record['archive']).write_bytes(raw)
    store.write(record['reader'], '<!doctype html><h1>Readable source</h1>')
    store.write(record['context'], '# Prepared source note\nSynthetic dated facts.\n')
    store.write(base + '-metadata.json', json.dumps(record))
    return record


def test_original_page_keeps_styles_and_images_but_no_scripts_or_exits(store):
    source = save_capture(store)
    before = store.path(source['archive']).read_bytes()
    capture = web_original.load(store.path(source['archive']))
    html = web_original.page(capture, source['archive']).decode()
    assert 'Synthetic Stock Story' in html and 'Price &amp; margin &lt;up&gt;' in html
    for banned in ('<script', 'onclick', 'onload', 'onerror', 'javascript:', '<iframe', 'inside frame', 'http-equiv',
                   '<base', 'evil.example', 'action=', 'formaction', 'preload', '<set', 'target='):
        assert banned not in html.lower(), banned
    assert 'href="#top"' in html
    assert '<a title="https://broker.example/trade">Trade</a>' in html
    assert not re.search(r'(src|href)="https?:', html)
    refs = re.findall(r'/api/research/original/part\?[^"\')]+', html)
    assert len(refs) == 3  # stylesheet, inline-style image, archived img (missing img dropped)
    assert 'alt="missing"' in html and 'src' not in re.search(r'<img[^>]*alt="missing"[^>]*>', html).group(0)
    css_id = int(re.search(r'id=(\d+)', refs[0]).group(1))
    css, kind = web_original.part(capture, source['archive'], css_id)
    assert kind.startswith('text/css') and b'rgb(1, 2, 3)' in css and b'/api/research/original/part' in css
    assert b'cdn.example' not in css
    image_id = int(re.search(r'id=(\d+)', refs[-1].replace('&amp;', '&')).group(1))
    assert web_original.part(capture, source['archive'], image_id) == (PNG, 'image/png')
    with pytest.raises(ValueError):
        web_original.part(capture, source['archive'], 3)  # Saved frames are HTML, never served.
    assert store.path(source['archive']).read_bytes() == before
    assert web_original.load(store.path(source['archive'])) is capture


def test_original_viewer_refuses_unregistered_or_unavailable_paths(store):
    source = save_capture(store)
    sources = saved_web_sources(store)
    assert web_original.find_source(sources, source['context'])['archive'] == source['archive']
    for path in ('research/web/other.mhtml', 'briefs/NVDA.md', '../outside.mhtml'):
        with pytest.raises(ValueError, match='registered'):
            web_original.find_source(sources, path)
    store.path(source['reader']).unlink()
    with pytest.raises(ValueError, match='available'):
        web_original.find_source(saved_web_sources(store), source['archive'])


def test_wrapper_shows_capture_details_and_sandboxes_the_page(store):
    source = save_capture(store)
    html = web_original.wrapper(source, source['archive'], '<aside>Older than 30 days</aside>')
    assert 'Nov 29, 2026 at 1:14 PM PST' in html and 'https://broker.example/story#/NVDA' in html
    assert 'Text version' in html and 'Download archive' in html and 'Older than 30 days' in html
    frame = re.search(r'<iframe[^>]*>', html).group(0)
    assert 'sandbox="allow-same-origin"' in frame and 'allow-scripts' not in html and '<script' not in html
    assert "script-src 'none'" in web_original.PAGE_CSP and "form-action 'none'" in web_original.PAGE_CSP
    assert 'Nov 29, 2026 at 4:14 PM EST' in web_original.wrapper(source,source['archive'],timezone='America/New_York')
