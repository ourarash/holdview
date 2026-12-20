from pathlib import Path
from urllib.parse import urlencode

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def clipboard(page):
    script = "Object.defineProperty(navigator, 'clipboard', {configurable:true, value:{writeText:async text=>{window.copiedText=text;}}});"
    page.add_init_script(script)
    page.evaluate(script)


def copy_menu(page):
    page.get_by_label('Copy page or file path', exact=True).click()
    return page.get_by_role('group', name='Copy page', exact=True)


def test_copy_menu_offers_the_current_url_on_non_file_pages(browser_page):
    page = browser_page
    clipboard(page)
    menu = copy_menu(page)
    expect(menu.get_by_role('button')).to_have_count(1)
    menu.get_by_role('button', name='Copy page URL', exact=True).click()
    assert page.evaluate('window.copiedText') == page.url
    page.get_by_role('button', name='Portfolio', exact=True).click()
    menu = copy_menu(page)
    expect(menu.get_by_role('button')).to_have_count(1)
    menu.get_by_role('button', name='Copy page URL', exact=True).click()
    assert page.evaluate('window.copiedText') == page.url
    copy_menu(page)
    page.keyboard.press('Escape')
    expect(page.locator('#pageCopy')).not_to_have_attribute('open', '')


def test_copy_menu_resolves_file_paths_and_does_not_reuse_them_on_other_pages(browser_page, app):
    page = browser_page
    clipboard(page)
    page.goto(app['url']+'/?copy-test=file#'+urlencode({'view':'file', 'path':'AGENTS.md'}))
    expect(page.locator('#appShell')).not_to_have_attribute('inert', '')
    menu = copy_menu(page)
    menu.get_by_role('button', name='Copy relative file path', exact=True).click()
    page.wait_for_function("window.copiedText === 'AGENTS.md'")
    menu = copy_menu(page)
    menu.get_by_role('button', name='Copy absolute file path', exact=True).click()
    page.wait_for_function('value => window.copiedText === value', arg=str(app['store'].root/'AGENTS.md'))
    menu = copy_menu(page)
    menu.get_by_role('button', name='Copy page URL', exact=True).click()
    assert page.evaluate('window.copiedText') == page.url
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(copy_menu(page).get_by_role('button')).to_have_count(1)


def test_copy_menu_works_for_pdf_and_case_pages(browser_page, app):
    page = browser_page
    clipboard(page)
    report = app['store'].rows('research/index.csv')[0]
    page.goto(app['url']+'/?copy-test=pdf#'+urlencode({'view':'pdf', 'path':report['path'], 'page':1}))
    expect(page.locator('#appShell')).not_to_have_attribute('inert', '')
    copy_menu(page).get_by_role('button', name='Copy relative file path', exact=True).click()
    info = app['api']('/api/files/info?'+urlencode({'path':report['path']}))
    relative = str(Path(info['absolute_path']).relative_to(app['store'].root))
    page.wait_for_function('value => window.copiedText === value', arg=relative)
    case = app['api']('/api/cases/create', {'title':'Synthetic review'})
    page.goto(app['url']+'/?copy-test=case#'+urlencode({'view':'case', 'case':case['number']}))
    expect(page.locator('#caseNotes')).to_be_attached()
    copy_menu(page).get_by_role('button', name='Copy relative file path', exact=True).click()
    page.wait_for_function('value => window.copiedText === value', arg=f"cases/{case['id']}/case.md")
    copy_menu(page).get_by_role('button', name='Copy page URL', exact=True).click()
    page.wait_for_function('value => window.copiedText === value', arg=page.url)
    assert '#view=case&case='+case['number'] in page.url
