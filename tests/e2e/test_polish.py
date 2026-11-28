import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_review_labels_citation_spacing_and_library_routes(browser_page, app):
    from holdview.store import markdown_record, now
    store=app['store'];page=browser_page
    store.write('reviews/facts-synthetic.md','# Saved facts')
    store.write('reviews/review-NVDA-polish.md',markdown_record({'kind':'review','ticker':'NVDA','created':now(),'evidence':'reviews/facts-synthetic.md','agents':[{'role':role,'agent':'codex','model':'synthetic-model'} for role in ['bull','bear','risk']]},'## Decision summary\n\nA saved quote.[^snapshot]\n\n## Independent agent passes\n\n### Bull\n\nA position.'))
    page.goto(app['url']+'/#view=research&tab=reviews')
    rows=page.locator('#mainContent')
    expect(rows).to_contain_text('codex · synthetic-model')
    expect(rows).not_to_contain_text('Agent not recorded')
    page.get_by_role('button',name='Briefs',exact=True).click()
    expect(page).to_have_url(re.compile('view=research&tab=briefs'))
    page.reload()
    expect(page.get_by_role('button',name='Briefs',exact=True)).to_have_class('active')
    page.go_back()
    expect(page.get_by_role('heading',name='Saved reviews',exact=True)).to_be_visible()
    page.locator('[data-review-path="reviews/review-NVDA-polish.md"]').click()
    expect(page.locator('.review-view')).to_contain_text('A saved quote. Saved facts')
    page.get_by_role('navigation',name='Main views').get_by_role('button',name='Journal',exact=True).click()
    page.get_by_role('button',name='Scorecard',exact=True).click()
    expect(page).to_have_url(re.compile('view=journal&tab=scorecard'))
    page.reload()
    expect(page.locator('#scorecardPanel')).to_contain_text('No eligible decisions')
    expect(page.locator('.scorecard-methodology')).not_to_have_attribute('open','')
    page.get_by_text('Methodology ⓘ',exact=True).click()
    expect(page.locator('.scorecard-methodology')).to_have_attribute('open','')
    page.get_by_role('button',name='Entries',exact=True).click()
    page.go_back()
    expect(page.get_by_role('button',name='Scorecard',exact=True)).to_have_class('active')
    page.goto(app['url']+'/#view=research&tab=sources')
    row=page.locator('.research-pdf-row').first
    expect(row.get_by_role('checkbox')).to_be_visible()
    assert row.get_by_role('checkbox').evaluate('(el)=>el.closest(".file-card") !== null')
