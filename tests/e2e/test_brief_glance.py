"""Briefs without a checked overview get a short extractive summary that links to its sections."""
import re

import pytest
from playwright.sync_api import expect

from holdview.store import markdown_record

pytestmark = pytest.mark.e2e_browser

BODY = '''# NVDA

## What's new (2026-11-29)

- **Price:** The close was $150.49 [Fact, snapshot].

## Thesis (sourced views, not yours)

Your own thesis is not recorded. The sourced case for holding is the analyst view:

- **Bull case:** AI infrastructure spending is large. Spending could reach $3 trillion by 2030 [Analyst opinion, Morningstar].

## Risks

- **Customer concentration:** A few large customers buy most chips [Analyst opinion, Morningstar].
- **China:** Export rules limit sales [Fact, filing].
- **Volatility:** Beta is 2.2 [Fact, broker].
- **Trend:** See the signal section below.
- **Valuation:** Multiples could compress [Inference].

## Invalidation (conditions to watch)

These are conditions that would weaken the case:

- Large customers shift to in-house chips.
- AI spending forecasts are cut.

## Missing evidence

- No 10-Q is attached.
- Forward guidance is missing.

Sources:

- [Snapshot](https://example.com/snapshot)

### Evidence request notes

- Evidence suggestion not added: need and why are required
'''


def test_brief_without_overview_shows_glance_and_no_stray_takeaway(browser_page, app):
    app['store'].write('briefs/NVDA.md', markdown_record(dict(kind='brief', ticker='NVDA', created='2026-11-29T12:00:00+00:00'), BODY))
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief'); page.reload()
    card = page.get_by_role('region', name='Brief summary', exact=True)
    expect(card).to_be_visible()
    # A paragraph deep in Thesis must not be promoted to the takeaway (it ended in a dangling colon).
    expect(page.get_by_role('region', name='Brief takeaway')).to_have_count(0)
    rows = card.locator('.brief-glance-row')
    expect(rows.locator('dt')).to_have_text(['Case for holding', 'Main risks', 'What would change it', 'Not yet checked'])
    risks = rows.nth(1)
    expect(risks.locator('li')).to_have_count(3)
    expect(risks.locator('li').first).to_contain_text('Customer concentration — A few large customers buy most chips.')
    expect(risks.locator('li').first.locator('.brief-glance-kind')).to_have_text('analyst view')
    expect(card).not_to_contain_text('See the signal section')
    expect(card).not_to_contain_text('[Fact')
    expect(rows.nth(3).get_by_role('button')).to_have_text('Details ↓')  # Sources and appended notes are not gaps
    expect(card).not_to_contain_text('Evidence suggestion not added')
    risks.get_by_role('button', name='All 4 in Risks').click()
    section = page.locator('.brief-section', has=page.locator('summary', has_text='Risks'))
    expect(section).to_have_attribute('open', '')
    expect(section.locator('summary')).to_be_focused()


def test_opening_takeaway_paragraph_is_kept_with_its_list(browser_page, app):
    body = '''# NVDA

## What's new (2026-11-29)

**Holding seems reasonable.** Two things matter most:

- Data center demand.
- Gross margin.

## Business

- **What it does:** Chips.
'''
    app['store'].write('briefs/NVDA.md', markdown_record(dict(kind='brief', ticker='NVDA', created='2026-11-29T12:00:00+00:00'), body))
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief'); page.reload()
    takeaway = page.get_by_role('region', name='Brief takeaway', exact=True)
    expect(takeaway).to_contain_text('Holding seems reasonable.')
    expect(takeaway.locator('li')).to_have_text(['Data center demand.', 'Gross margin.'])
    expect(page.get_by_role('region', name='Brief summary')).to_have_count(0)  # too few matching sections for a summary


VIEWS = '''# NVDA

## What's new (2026-11-29)

- **Analyst ratings:** CFRA issued a Buy rating with a $200 12-month target. Morningstar has a Sell rating [Fact, `research/web/x-context.md`].
- **Technical readings:** Trading Central, as of 2026-11-28, gives a bullish short-term outlook and bearish mid-term and long-term outlooks [Fact, snapshot].

## Latest quarter

- **Revenue:** Revenue was $115.84 billion, up 7.63% [Fact, filing].
- **Earnings:** EPS was $2.68 [Fact, filing].
'''


def test_late_signals_preserve_open_views_tooltip_and_focused_citation(browser_page, app):
    page = browser_page
    app['store'].write('briefs/NVDA.md', markdown_record(
        dict(kind='brief', ticker='NVDA', created='2026-11-29T12:00:00+00:00'), VIEWS))
    data = app['api']('/api/state')
    signals = {'signals': data['signals'], 'actions': data.get('actions', {})}
    data['signals'] = {}
    data['deferred'] = ['signals']
    data.pop('startup_cache', None)
    pending = []
    page.route('**/api/state', lambda route: route.fulfill(json=data))
    page.route('**/api/state/section?name=signals', lambda route: pending.append(route))
    with page.expect_request('**/api/state/section?name=signals'):
        page.goto(app['url']+'/?late-signals=1#view=ticker&ticker=NVDA&tab=brief')
    views = page.get_by_role('region', name='Where the views point', exact=True)
    expect(views).to_be_visible()
    info = views.get_by_role('button', name='About Analysts', exact=True)
    info.click()
    views.get_by_text('Show each view', exact=True).click()
    citation = views.get_by_role('button', name='CFRA: Buy · $200. Show in brief')
    citation.focus()
    expect(citation).to_be_focused()
    assert pending
    with page.expect_response('**/api/state/section?name=signals') as response:
        for route in pending:
            route.fulfill(json=signals)
    response.value.finished()
    expect(views).to_have_attribute('data-has-signal', '1')
    expect(views.locator('.brief-stance-details')).to_have_attribute('open', '')
    expect(info).to_have_attribute('aria-expanded', 'true')
    expect(views.locator('.brief-stance-about:visible')).to_contain_text('CFRA, Morningstar')
    expect(citation).to_be_focused()
    expect(views.locator('.brief-stance-source')).to_contain_text(['Analysts', 'Trading Central', 'Price signal'])
    citation.click()
    expect(page.locator('.brief-source-highlight')).to_contain_text('CFRA issued a Buy rating')


def test_views_row_number_grid_quiet_sources_and_price_basis(browser_page, app):
    store = app['store']
    store.write('snapshots/test-snap-positions.csv', 'broker,account,as_of,ticker,price\nMerrill,A1,2026-11-27,NVDA,150.49\n')
    store.write('briefs/NVDA.md', markdown_record(dict(kind='brief', ticker='NVDA', created='2026-11-29T12:00:00+00:00', snapshot='test-snap'), VIEWS))
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief'); page.reload()
    # E: the brief says which price it was written against.
    expect(page.locator('.brief-price-basis')).to_contain_text('from Nov 27 ($150.49)')
    # B: analyst ratings and outlooks quoted from the brief, with a plain verdict.
    views = page.get_by_role('region', name='Where the views point', exact=True)
    # The picture comes first, above the summary card, and reads as one line of dots per group.
    assert views.bounding_box()['y'] < page.locator('.brief-price-basis').bounding_box()['y']
    lines = views.locator('.brief-stance-line')
    # One Buy and one Sell cancel out: the verdict says Mixed rather than picking a side.
    expect(lines.nth(0)).to_contain_text('Mixed')
    expect(lines.nth(0)).to_contain_text('1 Buy, 1 Sell · target $200')
    expect(lines.nth(1)).to_contain_text('Mixed')
    expect(lines.nth(1)).to_contain_text('Bullish short · Bearish mid, long')
    # Each group explains itself on demand.
    info = views.get_by_role('button', name='About Trading Central', exact=True)
    info.click()
    expect(info).to_have_attribute('aria-expanded', 'true')
    expect(views.locator('.brief-stance-about:visible')).to_contain_text('reads price charts, not company results')
    views.get_by_role('button', name='About Analysts', exact=True).click()
    expect(views.locator('.brief-stance-about:visible')).to_have_count(1)
    expect(views.locator('.brief-stance-about:visible')).to_contain_text('CFRA, Morningstar')
    views.get_by_text('Show each view', exact=True).click()
    expect(views.locator('.brief-stance-name')).to_contain_text(['Analysts', 'Trading Central'])
    expect(views.get_by_role('button', name='CFRA: Buy · $200. Show in brief')).to_have_attribute('data-stance', '1')
    expect(views.get_by_role('button', name='Morningstar: Sell. Show in brief')).to_have_attribute('data-stance', '-1')
    expect(views.get_by_role('button', name='Mid-term: bearish. Show in brief')).to_be_visible()
    views.get_by_role('button', name='CFRA: Buy · $200. Show in brief').click()
    expect(page.locator('.brief-source-highlight')).to_contain_text('CFRA issued a Buy rating')
    # C: labeled bullets become a label | text grid with figures marked.
    grid = page.locator('ul.brief-kv').nth(1)
    expect(grid.locator('.brief-kv-label')).to_have_text(['Revenue', 'Earnings'])
    expect(grid.locator('.brief-num')).to_have_text(['$115.84 billion', '7.63%', '$2.68'])
    # D: source tags (including ones with code spans) become quiet icons with the source on hover.
    quiet = page.locator('.brief-sections .claim-pill.claim-quiet')
    expect(quiet).to_have_count(4)
    expect(quiet.first).to_have_attribute('title', 'From a source, research/web/x-context.md')
    expect(page.locator('.brief-sections')).not_to_contain_text('[Fact')


def test_views_row_prefers_saved_broker_page_figures(browser_page, app):
    """A brief that words ratings in a table still gets the row from the capture's checked figures."""
    import json
    store = app['store']
    base = 'research/web/abc123-ORCL-Merrill-Stock-Story-2026-11-28'
    for suffix in ('.mhtml', '-reader.html', '-context.md'):
        store.write(base + suffix, 'saved page')
    figures = {
        'valuations': {'date': '2026-11-27', 'price': '107.13', 'items': [
            {'provider': 'BofA', 'rating': 'Buy', 'value': '240.00', 'measure': '12-month price objective', 'date_note': 'Oct 29'},
            {'provider': 'CFRA', 'rating': 'Hold', 'value': '194.00', 'measure': '12-month price target', 'date_note': 'Nov 21'}]},
        'technical': {'date': '2026-11-28', 'provider': 'Trading Central', 'items': [
            {'period': '1–6 weeks', 'view': 'Bearish'}, {'period': 'More than 9 months', 'view': 'Bearish'}]},
    }
    store.write(base + '-metadata.json', json.dumps({
        'ticker': 'ORCL', 'kind': 'merrill_stock_story', 'name': 'ORCL · Merrill Stock Story', 'captured': '2026-11-28T12:00:00+00:00',
        'source_url': 'https://example.com/stock-story/ORCL', 'hash': 'a' * 64, 'archive': base + '.mhtml',
        'reader': base + '-reader.html', 'context': base + '-context.md', 'figures': figures}))
    body = "# ORCL\n\n## Valuation\n\n| Source | Rating | Target |\n|---|---|---|\n| CFRA | Hold | $194 |\n"
    store.write('briefs/ORCL.md', markdown_record(dict(kind='brief', ticker='ORCL', created='2026-12-05T12:00:00+00:00'), body))
    page = browser_page
    page.goto(app['url'] + '/#view=ticker&ticker=ORCL&tab=brief'); page.reload()
    views = page.get_by_role('region', name='Where the views point', exact=True)
    lines = views.locator('.brief-stance-line')
    expect(lines.nth(0)).to_contain_text('Positive')
    expect(lines.nth(0)).to_contain_text('1 Buy, 1 Hold · targets $194–$240')
    expect(lines.nth(1)).to_contain_text('Negative')
    expect(lines.nth(1)).to_contain_text('Bearish on every horizon: 1–6 wk, 9 mo+')
    views.get_by_role('button', name='About Analysts', exact=True).click()
    expect(views.locator('.brief-stance-about:visible')).to_contain_text('from Merrill Stock Story, Nov 27')
