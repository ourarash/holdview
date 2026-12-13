"""Saved web captures open as the formatted original, sandboxed and script-free."""
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import pytest
from playwright.sync_api import expect

from holdview.store import markdown_record
from test_web_original import save_capture


def test_original_viewer_http_headers_and_refusals(app):
    source = save_capture(app['store'])
    with urlopen(app['url'] + '/api/research/original?path=' + quote(source['context'])) as response:
        assert "frame-src 'self'" in response.headers['Content-Security-Policy']
        assert b'sandbox="allow-same-origin"' in response.read()
    with urlopen(app['url'] + '/api/research/original/page?path=' + quote(source['archive'])) as response:
        policy = response.headers['Content-Security-Policy']
        assert "script-src 'none'" in policy and "default-src 'none'" in policy and "form-action 'none'" in policy
        assert b'<script' not in response.read()
    with urlopen(app['url'] + '/api/research/original/part?id=2&path=' + quote(source['archive'])) as response:
        assert response.headers['Content-Type'] == 'image/png' and 'sandbox' in response.headers['Content-Security-Policy']
    for url in ('/api/research/original?path=research/web/unknown.mhtml', '/api/research/original/part?id=3&path=' + quote(source['archive'])):
        with pytest.raises(HTTPError) as error:
            urlopen(app['url'] + url)
        assert error.value.code == 400


@pytest.mark.e2e_browser
def test_brief_citation_opens_the_styled_original(browser_page, app):
    page = browser_page
    source = save_capture(app['store'])
    body = ('# NVDA\n\n## Takeaway\n\nA saved research takeaway.\n\n## Evidence\n\n'
            f'[Fact] Margins held up ([Merrill snapshot]({source["context"]}#analysts)).\n')
    app['store'].write('briefs/NVDA.md', markdown_record(dict(kind='brief', ticker='NVDA', created='2026-12-01T12:00:00+00:00'), body))
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    page.reload()
    page.get_by_role('button', name='Open all').click()
    link = page.get_by_role('link', name='Merrill snapshot')
    expect(link).to_have_attribute('href', '/api/research/original?path=' + quote(source['context'], safe=''))
    expect(page.locator('a.source-text-link')).to_have_attribute('href', source['context'])
    with page.expect_popup() as popup:
        link.click()
    viewer = popup.value
    expect(viewer.get_by_text('Captured Nov 29, 2026 at 1:14 PM PST',exact=False)).to_be_visible()
    expect(viewer.get_by_role('link', name='Text version')).to_be_visible()
    frame = viewer.frame_locator('iframe[title="Saved original page"]')
    heading = frame.get_by_role('heading', name='Synthetic Stock Story')
    expect(heading).to_be_visible()
    expect(heading).to_have_css('color', 'rgb(1, 2, 3)')  # From the archived stylesheet.
    frame.get_by_role('img', name='logo').wait_for()
    assert frame.get_by_role('img', name='logo').evaluate('image => image.complete && image.naturalWidth') == 1
    assert frame.locator('script').count() == 0
    viewer.close()


@pytest.mark.e2e_browser
def test_explorer_opens_and_downloads_original_archive_without_changing_markdown(browser_page,app):
    page=browser_page
    source=save_capture(app['store'])
    original=app['store'].path(source['archive']).read_bytes()
    markdown=app['store'].path(source['context']).read_text()
    page.reload()
    company=page.locator('details[data-tree-key="company:NVDA"]')
    company.wait_for()
    company.evaluate('node=>node.open=true')
    archive=page.locator(f'#fileTree [data-file="{source["archive"]}"]')
    expect(archive.locator('.tree-tag')).to_have_text('MHTML')
    expect(archive).to_contain_text('Original page')
    text=page.locator(f'#fileTree [data-file="{source["context"]}"]')
    expect(text).to_contain_text('Extracted text')
    archive.click()
    viewer=page.frame_locator('iframe[title="Saved page viewer"]')
    expect(viewer.get_by_text('Captured Nov 29, 2026 at 1:14 PM PST',exact=False)).to_be_visible()
    expect(viewer.frame_locator('iframe[title="Saved original page"]').get_by_role('heading',name='Synthetic Stock Story')).to_be_visible()
    page.locator(f'#fileTree [data-file-menu="{source["archive"]}"]').click()
    expect(page.get_by_role('menuitem',name='Duplicate as note…')).to_have_count(0)
    with page.expect_download() as downloaded:
        page.get_by_role('menuitem',name='Download',exact=True).click()
    assert downloaded.value.path().read_bytes()==original
    page.locator(f'#fileTree [data-file-menu="{source["archive"]}"]').click()
    page.get_by_role('menuitem',name='Read extracted text').click()
    expect(page.get_by_role('heading',name='Prepared source note')).to_be_visible()
    assert app['store'].path(source['context']).read_text()==markdown
    assert app['store'].path(source['archive']).read_bytes()==original
