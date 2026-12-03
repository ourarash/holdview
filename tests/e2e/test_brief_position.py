"""Citation round trips preserve the reader, including late source-image layout."""
import io
from urllib.parse import quote

import pytest
from PIL import Image
from playwright.sync_api import expect

from holdview.store import markdown_record

pytestmark=pytest.mark.e2e_browser


def long_brief(app, ticker='NVDA', image=False):
    doc=app['api']('/api/state')['research'][0]
    paragraphs='\n\n'.join(f'[Inference] Saved explanation {i}: cash generation and investment spending need to be considered together.' for i in range(14))
    body=f'# {ticker}\n\n## Takeaway\n\nA saved research takeaway.\n\n'
    for i in range(5):
        body+=f'## Evidence {i+1}\n\n{paragraphs}\n\n'
        if i==1 and image:body+='![Original source figure](/api/research/clip.png?id='+'a'*64+')\n\n'
        if i==3:body+=f'[Read original source]({quote(doc["path"],safe="/")}#page=2&quote=sustained%20margin%20decline)\n\n'
    app['store'].write(f'briefs/{ticker}.md',markdown_record(dict(kind='brief',ticker=ticker,created='2026-12-01T12:00:00+00:00'),body))
    return body


def reading_state(page):
    return page.evaluate('''() => ({top:document.querySelector('.main-area').scrollTop,
        open:[...document.querySelectorAll('.brief-section')].map(s=>s.open),
        mode:document.querySelector('.brief-reader').dataset.reportExpansion || ''})''')


def expect_position(page,saved):
    expect(page.locator('.brief-section')).to_have_count(len(saved['open']))
    page.wait_for_function('''saved => {
        const rows=[...document.querySelectorAll('.brief-section')];
        return rows.length===saved.open.length && rows.every((s,i)=>s.open===saved.open[i]) &&
          Math.abs(document.querySelector('.main-area').scrollTop-saved.top)<3;
    }''',arg=saved)


@pytest.mark.parametrize('back',['button','browser','reload_then_browser'])
def test_open_all_and_scroll_survive_pdf_citation_return(browser_page,app,back):
    page=browser_page;long_brief(app)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    page.get_by_role('button',name='Open all',exact=True).click()
    citation=page.get_by_role('link',name='Read original source',exact=True)
    citation.scroll_into_view_if_needed()
    saved=reading_state(page)
    assert saved['top']>1000 and all(saved['open'])
    citation.click()
    expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    if back=='reload_then_browser':
        page.reload();expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    if back=='button':page.get_by_role('button',name='← Back',exact=True).click()
    else:page.go_back()
    expect_position(page,saved)
    expect(page.get_by_role('button',name='Open all',exact=True)).to_be_disabled()


def test_mixed_sections_and_position_survive_multiple_citation_visits(browser_page,app):
    page=browser_page;long_brief(app)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    page.get_by_role('button',name='Open all',exact=True).click()
    page.locator('.brief-section').nth(1).locator('summary').click()
    page.locator('.brief-section').nth(4).locator('summary').click()
    for _ in range(2):
        citation=page.get_by_role('link',name='Read original source',exact=True)
        citation.scroll_into_view_if_needed();saved=reading_state(page)
        assert saved['open']==[True,False,True,True,False]
        citation.click();expect(page.locator('#pdfTextLayer span').first).to_be_visible()
        page.go_back();expect_position(page,saved)


def test_return_position_waits_for_late_figure_without_fighting_user_scroll(browser_page,app):
    page=browser_page;long_brief(app,image=True)
    output=io.BytesIO();Image.new('RGB',(800,500),'white').save(output,format='PNG')
    requests=[]
    def serve(route):
        requests.append(route)
        if len(requests)==1:route.fulfill(body=output.getvalue(),content_type='image/png')
    page.route('**/api/research/clip.png?*',serve)
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief')
    page.get_by_role('button',name='Open all',exact=True).click()
    page.locator('.brief-reader img').wait_for(state='visible')
    citation=page.get_by_role('link',name='Read original source',exact=True)
    citation.scroll_into_view_if_needed();saved=reading_state(page)
    citation.click();expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    page.go_back();expect(page.locator('.brief-reader')).to_be_visible()
    # Chromium may reuse its decoded image across SPA routes. Force a fresh,
    # delayed image element to exercise layout restoration after real loading.
    with page.expect_request('**/api/research/clip.png?*delayed=1'):
        page.locator('.brief-reader img').evaluate('''image => {
            const fresh=image.cloneNode();fresh.loading='eager';fresh.src+='&delayed=1';image.replaceWith(fresh);
        }''')
    page.wait_for_function('document.querySelector(".brief-reader img")?.complete === false')
    assert len(requests)==2
    requests[1].fulfill(body=output.getvalue(),content_type='image/png')
    page.wait_for_function('document.querySelector(".brief-reader img")?.complete === true')
    expect_position(page,saved)
    area=page.locator('.main-area');area.hover();page.mouse.wheel(0,-400)
    page.wait_for_function('top => document.querySelector(".main-area").scrollTop < top-100',arg=saved['top'])


def test_brief_reading_state_is_scoped_to_the_ticker(browser_page,app):
    page=browser_page;long_brief(app,'NVDA');long_brief(app,'VTI')
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    page.get_by_role('button',name='Open all',exact=True).click()
    citation=page.get_by_role('link',name='Read original source',exact=True)
    citation.scroll_into_view_if_needed();saved=reading_state(page)
    citation.click();expect(page.locator('#pdfTextLayer span').first).to_be_visible()
    page.goto(app['url']+'/#view=ticker&ticker=VTI&tab=brief');page.reload()
    expect(page.get_by_role('heading',name='Investment brief',exact=True)).to_be_visible()
    assert not any(reading_state(page)['open'])
    page.goto(app['url']+'/#view=ticker&ticker=NVDA&tab=brief');page.reload()
    expect_position(page,saved)
