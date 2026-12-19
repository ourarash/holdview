"""Market panels stay usable while slower saved-data requests finish."""
from datetime import datetime, timedelta, timezone
from collections import defaultdict
import json
import re

import pytest
from playwright.sync_api import Error, expect

from holdview.market_outlook import CACHE

pytestmark = pytest.mark.e2e_browser


@pytest.fixture
def pending_routes():
    pending = defaultdict(list)
    yield pending
    for routes in pending.values():
        for route in routes:
            try:
                route.fulfill(status=503, json={'error': 'Synthetic request released at teardown'})
            except Error:
                pass


def saved_closes():
    today = datetime.now(timezone.utc).date()
    return [{'date': (today - timedelta(days=29-i)).isoformat(), 'close': 18 + i / 20}
            for i in range(30)]


def news_response(ticker):
    return {'items': [{'article_id': 'synthetic-market-news', 'title': 'Synthetic market update',
                      'url': 'https://example.com/synthetic-market-update', 'source': 'Synthetic source',
                      'ticker': ticker, 'published_at': datetime.now(timezone.utc).isoformat()}]}


@pytest.mark.parametrize('width', [1440, 390])
def test_vix_market_draws_existing_closes_while_news_and_prices_are_held(browser_page, app, width, tmp_path, pending_routes):
    page = browser_page
    points = saved_closes()
    app['store'].write(CACHE, json.dumps({'vix': {'points': points}}))
    pending_news, pending_prices, company_calls = pending_routes['news'], pending_routes['prices'], []
    page.route('**/api/news?ticker=%5EVIX&limit=10', lambda route: pending_news.append(route))
    page.route('**/api/prices?ticker=%5EVIX', lambda route: pending_prices.append(route))
    page.route('**/api/quotes?ticker=%5EVIX', lambda route: pending_routes['quote'].append(route))

    def fundamentals(route):
        company_calls.append(route.request.url)
        route.fulfill(json={})

    page.route('**/api/fundamentals?ticker=%5EVIX', fundamentals)
    page.set_viewport_size({'width': width, 'height': 1000})
    page.reload()
    vix = page.get_by_role('group', name='VIX volatility', exact=True)
    expect(vix).to_contain_text('19.45')
    vix.get_by_role('link', name='VIX', exact=True).click()
    page.locator('.ws-subtabs [data-tab=market]').click()
    card = page.locator('[data-price-perf="^VIX"]')
    expect(card.locator('.pp-chart svg')).to_be_visible(timeout=1500)
    expect(card.locator('.pp-price-value')).to_contain_text('19.45')
    expect(page.locator('.market-news-card [role=status]')).to_have_text('Loading saved news…')
    expect(page.locator('.market-fund-card')).to_have_count(0)
    expect(page.locator('[data-ticker-activity]')).to_have_count(0)
    expect(page.locator('[data-quote-strip="^VIX"]')).to_be_visible()
    assert not company_calls
    assert pending_news and pending_prices
    pending_routes['quote'].pop().fulfill(json={'quote': {
        'price': 19.45, 'previous_close': 19.4, 'as_of': points[-1]['date'],
        'source': 'yahoo', 'kind': 'Last trade'}})
    expect(page.locator('[data-quote-strip="^VIX"]')).to_contain_text('Prev close')
    card.get_by_role('tab', name='1W', exact=True).click()
    card.evaluate('el => el.dataset.kept = "yes"')
    page.screenshot(path=str(tmp_path / f'vix-market-loading-{width}.png'))
    pending_news.pop().fulfill(json=news_response('^VIX'))
    expect(page.locator('.market-news-card')).to_contain_text('Synthetic market update')
    expect(card).to_have_attribute('data-kept', 'yes')
    expect(card.get_by_role('tab', name='1W', exact=True)).to_have_attribute('aria-selected', 'true')
    # A failed history read retains the usable, dated closes already on screen.
    pending_prices.pop().fulfill(status=503, json={'error': 'Synthetic saved-history failure'})
    expect(card.locator('.pp-chart svg')).to_be_visible()
    expect(card.locator('.pp-price-value')).to_contain_text('19.45')
    assert page.locator('body').evaluate('el => el.scrollWidth <= innerWidth + 1')


@pytest.mark.parametrize('first', ['news', 'fundamentals'])
def test_market_sections_complete_independently_without_resetting_price_range(browser_page, app, first, pending_routes):
    page = browser_page
    pending = pending_routes
    page.route('**/api/news?ticker=NVDA&limit=10', lambda route: pending['news'].append(route))
    page.route('**/api/fundamentals?ticker=NVDA', lambda route: pending['fundamentals'].append(route))
    page.route('**/api/prices?ticker=NVDA', lambda route: route.fulfill(json={'rows': saved_closes()}))
    page.goto(app['url'] + '#view=ticker&ticker=NVDA&tab=market')
    card = page.locator('[data-price-perf="NVDA"]')
    expect(card.locator('.pp-chart svg')).to_be_visible(timeout=1500)
    expect(page.locator('.market-news-card [role=status]')).to_be_visible()
    expect(page.locator('.market-fund-card [role=status]')).to_be_visible()
    card.get_by_role('tab', name='1W', exact=True).click()
    card.evaluate('el => el.dataset.kept = "yes"')
    responses = {'news': news_response('NVDA'),
                 'fundamentals': {'metrics': {'pe_ttm': {'value': 25.0, 'unit': 'x', 'source': 'finnhub'}}}}
    other = 'fundamentals' if first == 'news' else 'news'
    selectors = {'news': '.market-news-card', 'fundamentals': '.market-fund-card'}
    pending[first].pop().fulfill(json=responses[first])
    expect(page.locator(selectors[first] + ' [role=status]')).to_have_count(0)
    expect(page.locator(selectors[other] + ' [role=status]')).to_be_visible()
    pending[other].pop().fulfill(json=responses[other])
    expect(page.locator('.market-news-card')).to_contain_text('Synthetic market update')
    expect(page.locator('.market-fund-card')).to_contain_text(re.compile(r'25(?:\.0+)?×'))
    expect(card).to_have_attribute('data-kept', 'yes')
    expect(card.get_by_role('tab', name='1W', exact=True)).to_have_attribute('aria-selected', 'true')
