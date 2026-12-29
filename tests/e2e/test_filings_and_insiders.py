import re

import pytest
from playwright.sync_api import expect

from holdview.store import digest, markdown_record
from test_following_browser import seed as seed_insiders

pytestmark = pytest.mark.e2e_browser


def news_tab(page):
    page.reload()
    page.locator('.home-tabs [data-mode="news"]').click()


def test_filing_rows_say_what_happened_and_open_a_clean_copy_and_summary(browser_page, app):
    store = app['store']
    day = (store.today()).isoformat()
    acc = '0001045810-26-000099'
    store.put_rows('filings/events.csv', [
        {'ticker': 'NVDA', 'date': day, 'form': '8-K', 'accession': acc, 'url': 'https://www.sec.gov/Archives/edgar/data/1/x/nvda-8k.htm',
         'first_seen': day, 'items': '2.02,9.01', 'report_date': day}],
        ['ticker', 'date', 'form', 'accession', 'url', 'first_seen', 'items', 'report_date'])
    # A saved clean copy, so the test needs no SEC download.
    store.write(f'filings/text/NVDA-{acc}.md', markdown_record({'kind': 'sec_filing', 'ticker': 'NVDA'}, 'Record revenue of $96.2 billion.'))
    store.write(f'filings/text/NVDA-{acc}.html', '<h2>Press release</h2><p>Record revenue of $96.2 billion.</p>')
    page = browser_page
    news_tab(page)
    row = page.locator('.home-catalysts .home-filing', has_text='NVDA')
    expect(row).to_contain_text('Earnings results (8-K)')
    row.get_by_role('button', name='Read', exact=True).click()
    expect(page.locator('#modalBody')).to_contain_text('Record revenue of $96.2 billion.')
    expect(page.locator('#modalBody').get_by_role('link', name=re.compile('Open on SEC.gov'))).to_have_attribute('href', re.compile(r'^https://www\.sec\.gov/'))
    text_bounds = page.locator('.filing-reader-article p').evaluate('''(el) => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return range.getBoundingClientRect().toJSON();
    }''')
    middle = text_bounds['y'] + text_bounds['height'] / 2
    page.mouse.move(text_bounds['left'], middle)
    page.mouse.down()
    page.mouse.move(text_bounds['right'] + 2, middle, steps=8)
    page.mouse.up()
    action = page.locator('#modal').get_by_role('button', name='Ask about this passage', exact=True)
    expect(action).to_be_in_viewport()
    action.click()
    expect(page.locator('#modal')).to_be_hidden()
    expect(page.locator('#chatInputEditor')).to_contain_text('How does this passage')
    expect(page.locator('#agentContexts [data-remove-context]')).to_contain_text('Record revenue of $96.2 billion.')
    assert not app['api']('/api/state')['jobs']

    row.get_by_role('button', name='Read', exact=True).click()
    with page.expect_request(lambda r: r.method == 'POST' and f'filings/text/NVDA-{acc}.md' in (r.post_data or '')) as sent:
        page.locator('#modalBody').get_by_role('button', name='Summarize', exact=True).click()
    assert 'Summarize the attached NVDA SEC filing (Earnings results' in sent.value.post_data
    path = f'filings/text/NVDA-{acc}.md'
    attachments = sent.value.post_data_json['attachments']
    assert {'path': path, 'hash': digest(store.path(path).read_bytes()),
            'label': f'NVDA Form 8-K · {day}', 'selection': 'Record revenue of $96.2 billion.'} in attachments
    assert {'path': path, 'hash': digest(store.path(path).read_bytes())} in attachments
    expect(page.locator('#modal')).not_to_have_attribute('open', '')


def test_insider_card_patterns_flow_and_filters(browser_page, app):
    seed_insiders(app)
    page = browser_page
    news_tab(page)
    card = page.get_by_role('region', name='Insider trades at your holdings', exact=True)
    expect(card.locator('.insider-patterns')).to_contain_text('Buying together')
    expect(card.locator('.insider-patterns')).to_contain_text('2 insiders bought in the last 30 days')
    expect(card.get_by_role('table', name='Insider money flow by holding')).to_contain_text('NVDA')
    expect(card.locator('.insider-count')).to_contain_text('Showing 2 of 2 trades')
    card.get_by_role('button', name='Sells', exact=True).click()
    card = page.get_by_role('region', name='Insider trades at your holdings', exact=True)
    expect(card).to_contain_text('No trades match these filters.')
    expect(card.get_by_role('button', name='Sells', exact=True)).to_have_attribute('aria-pressed', 'true')
    card.get_by_role('button', name='Clear filters', exact=True).click()
    card = page.get_by_role('region', name='Insider trades at your holdings', exact=True)
    expect(card.locator('.insider-count')).to_contain_text('Showing 2 of 2 trades')
    card.get_by_label('$1M+ only').check()
    expect(page.locator('.home-insiders .insider-count')).to_contain_text('Showing 0 of 2 trades')
    page.locator('.home-insiders').get_by_label('$1M+ only').uncheck()
    page.locator('.home-insiders').get_by_label('Holding', exact=True).select_option('NVDA')
    expect(page.locator('.home-insiders .insider-count')).to_contain_text('Showing 2 of 2 trades')
    expect(page.locator('.home-insiders .home-radar-list li').first).to_contain_text('Bought')


def seed_who_else(app):
    from datetime import timedelta
    from holdview.following import service
    store = app['store']
    seed_insiders(app)
    today = store.today()
    cfg = service.settings(store)
    cfg['sources'].update(funds=True, congress=True)
    service.save_settings(store, cfg)
    service.save(store, 'people', [{'kind': 'funds', 'id': '0000000777', 'name': 'SYNTHETIC FUND'},
                                   {'kind': 'funds', 'id': '0000000778', 'name': 'SYNTHETIC FUND B'}])
    service.save(store, 'cusips', {'67066G104': {'ticker': 'NVDA', 'source': 'synthetic'}})
    fund = {'source_kind': 'funds', 'cusip': '67066G104', 'share_type': 'SH', 'put_call': '', 'quarter': '2026-09-30',
            'disclosed': (today - timedelta(days=30)).isoformat(), 'type': 'buy', 'routine': False, 'key': 'k'}
    service.retain(store, [
        {**fund, 'id': 'fund-a', 'manager_id': '0000000777', 'person': 'SYNTHETIC FUND', 'change': 'added'},
        # An older quarter for the same fund is ignored in favour of its latest report.
        {**fund, 'id': 'fund-a-old', 'manager_id': '0000000777', 'person': 'SYNTHETIC FUND', 'change': 'trimmed', 'quarter': '2026-06-30'},
        {**fund, 'id': 'fund-b', 'manager_id': '0000000778', 'person': 'SYNTHETIC FUND B', 'change': 'trimmed', 'type': 'sell'},
        {'source_kind': 'congress', 'id': 'cong-1', 'ticker': 'NVDA', 'person': 'Synthetic Member', 'person_id': 'p1', 'type': 'buy',
         'traded': (today - timedelta(days=20)).isoformat(), 'disclosed': (today - timedelta(days=5)).isoformat(),
         'amount_lower': '1001', 'amount_upper': '15000', 'range_label': '$1,001 - $15,000'},
    ])


def test_who_else_line_on_review_rows_and_brief(browser_page, app):
    seed_who_else(app)
    page = browser_page
    page.reload()
    row = page.locator('.triage-who-else[data-who-else="NVDA"]').first
    expect(row).to_contain_text('Who else:')
    expect(row).to_contain_text('Insiders bought $500K (2 people)')
    expect(row).to_contain_text('Funds you follow: 1 added, 1 trimmed (Q3 2026)')
    expect(row).to_contain_text('1 member of Congress bought ($1K–$15K)')
    expect(row.locator('button')).to_have_count(0)
    page.goto(page.url.split('#')[0] + '#view=ticker&ticker=NVDA&tab=brief')
    brief = page.locator('.brief-who-else')
    expect(brief).to_contain_text('Insiders bought $500K (2 people)')
    brief.get_by_role('button', name=re.compile('Funds you follow')).click()
    expect(page.get_by_role('heading', name='Insiders, funds & Congress', exact=True)).to_be_visible()
