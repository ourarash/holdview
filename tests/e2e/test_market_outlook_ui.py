from datetime import datetime
import json
import re

import pytest
from playwright.sync_api import expect

from holdview.market_outlook import CACHE, evidence_snapshot, outlook_view
from test_market_outlook import cached_market


def seed_market(store, current):
    cache = cached_market(current)
    for symbol, row in cache['quotes'].items():
        price = 27001.25 if symbol in {'NQ=F', '^NDX'} else 47505.5 if symbol in {'YM=F', '^DJI'} else 7100.25
        row.update(price=price, previous_close=price - 50, change=50, change_pct=50 / (price - 50) * 100)
    store.write(CACHE, json.dumps(cache))


@pytest.mark.e2e_browser
@pytest.mark.parametrize('stamp,label,primary,width', [
    ('2026-12-14T14:00:00+00:00', 'Premarket', 'S&P 500 futures', 1440),
    ('2026-12-14T16:00:00+00:00', 'Market open', 'S&P 500', 390),
    ('2026-12-14T22:00:00+00:00', 'After hours', 'S&P 500', 1440),
    ('2026-12-25T16:00:00+00:00', 'Regular market closed', 'S&P 500 futures', 390),
])
def test_today_market_context_adapts_to_the_session(browser_page, app, stamp, label, primary, width, tmp_path):
    page = browser_page
    current = datetime.fromisoformat(stamp)
    seed_market(app['store'], current)
    data = outlook_view(app['store'], current=current)
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**data, 'running': False}))
    page.set_viewport_size({'width': width, 'height': 1000})
    page.reload()
    card = page.get_by_role('region', name='Market outlook')
    expect(card).to_contain_text(label)
    # Two columns in the same card, with the current session’s quotes first.
    rows = card.locator('.outlook-column[data-kind]')
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_attribute('data-kind', 'futures' if primary.endswith('futures') else 'index')
    expect(rows.first.locator('.outlook-quote').first).to_have_attribute('title', re.compile('^' + re.escape(primary) + ':'))
    expect(rows.first.get_by_role('rowheader')).to_have_text(['S&P 500', 'Nasdaq-100', 'Dow'])
    page.wait_for_function("""sideBySide => {
        const cols = [...document.querySelectorAll('.outlook-column')];
        if (cols.length !== 2) return false;
        const [left, right] = cols.map(el => el.getBoundingClientRect());
        return left.width > 0 && right.width > 0 && (sideBySide
          ? left.x < right.x && Math.abs(left.y-right.y) < 2
          : left.y < right.y);
    }""", arg=width > 700)
    expect(card.locator('.market-analog-clock')).to_be_visible()
    expect(card.locator('.market-clock')).to_contain_text('New York')
    expect(card.locator('.market-next-open')).to_contain_text('ET')
    if label == 'Market open':
        expect(card.get_by_role('progressbar', name='U.S. trading day elapsed')).to_have_attribute('aria-valuenow', '23')
        expect(card.locator('.market-session-axis')).to_contain_text('4:00 PM ET close')
    else:
        expect(card.get_by_role('progressbar', name='U.S. trading day elapsed')).to_have_count(0)
        expect(card.locator('.market-clock-detail')).to_contain_text('Opens in')
        if label == 'Regular market closed':
            expect(card.locator('.market-clock-detail')).to_have_text(re.compile(r'Opens in \d+d \d+h'))
    expect(card.locator('.outlook-source')).to_have_attribute('title', re.compile('quotes may be delayed'))
    # Refreshing lives in the top bar's Refresh all stocks, so the card has no button of its own.
    expect(card.locator('[data-action="market-outlook-refresh"]')).to_have_count(0)
    if label == 'Market open':
        expect(card.get_by_role('button', name='Ask agent', exact=True)).to_have_attribute('title', re.compile('outlook for the rest of today'))
        expect(rows.nth(1)).to_contain_text('Futures')
    assert page.locator('body').evaluate('el => el.scrollWidth <= innerWidth + 1')
    page.screenshot(path=str(tmp_path / f'market-outlook-{width}.png'))
    page.get_by_role('button', name='News', exact=True).first.click()
    expect(page.get_by_role('region', name='Market outlook')).to_have_count(0)


@pytest.mark.e2e_browser
def test_ask_agent_attaches_a_frozen_snapshot_and_waits_for_send(browser_page, app):
    page = browser_page
    current = datetime.fromisoformat('2026-12-14T16:00:00+00:00')
    seed_market(app['store'], current)
    app['store'].write('research/news/MACRO.json', json.dumps({'fetched_at': current.isoformat(), 'items': [
        {'title': 'Synthetic overnight policy news', 'published_at': '2026-12-14T12:00:00+00:00',
         'url': 'https://example.com/overnight', 'source': 'Synthetic source'}]}))
    market = outlook_view(app['store'], current=current)
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**market, 'running': False}))
    snapshots = []
    def prepare(route):
        snapshots.append(evidence_snapshot(app['store'], current=current))
        route.fulfill(json=snapshots[-1])
    page.route('**/api/market/outlook/snapshot', prepare)
    page.reload()
    card = page.get_by_role('region', name='Market outlook')
    expect(card).to_contain_text('Market open')
    card.get_by_role('button', name='Ask agent', exact=True).click()
    expect(page.locator('#chatInput')).to_have_value(re.compile('outlook for the rest of today'))
    expect(page.locator('#agentContexts')).to_contain_text('Market outlook snapshot')
    assert not app['api']('/api/state')['jobs']
    frozen = app['store'].path(snapshots[0]['path']).read_bytes()
    assert b'Synthetic overnight policy news' in frozen and b'"holdings"' in frozen
    app['store'].write(CACHE, json.dumps({'quotes': {}}))
    page.get_by_role('button', name='Send', exact=True).click()
    expect(page.locator('#chatLog')).to_contain_text('Review concentration against your policy', timeout=15000)
    assert app['store'].path(snapshots[0]['path']).read_bytes() == frozen


def test_http_snapshot_preserves_evidence_without_starting_an_agent(app):
    app['store'].write(CACHE, json.dumps(cached_market()))
    snapshot = app['api']('/api/market/outlook/snapshot', {})
    assert snapshot['hash'] and app['store'].path(snapshot['path']).is_file()
    assert len(app['api']('/api/market/outlook')['quotes']) == 6
    assert not app['api']('/api/state')['jobs']


@pytest.mark.e2e_browser
def test_today_ranks_portfolio_gainers_and_losers_with_dollar_impact(browser_page, app):
    page = browser_page
    current = datetime.fromisoformat('2026-12-14T16:00:00+00:00')
    seed_market(app['store'], current)
    data = outlook_view(app['store'], current=current)
    holdings = [h for h in app['api']('/api/state')['portfolio']['holdings'] if h['asset_type'] not in ('cash', 'money_market')]
    assert len(holdings) >= 3
    moves = {h['ticker']: pct for h, pct in zip(holdings, [4.0, -3.0, 1.0] + [0.5] * (len(holdings) - 3))}
    data['holdings'] = {t: {'price': 100 + pct, 'previous_close': 100, 'change': pct, 'change_pct': pct,
                            'as_of': current.isoformat(), 'stale': False} for t, pct in moves.items()}
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**data, 'running': False}))
    page.reload()
    card = page.get_by_role('region', name='Portfolio movers')
    up, down = holdings[0]['ticker'], holdings[1]['ticker']
    expect(card.locator('.movers-col').first.locator('.mover-row').first).to_contain_text(up)
    top_gainer = card.locator('.movers-col').first.locator('.mover-row').first
    expect(top_gainer.locator('.mover-nums')).to_contain_text(re.compile(r'\+\$[\d,]+'))
    expect(top_gainer.locator('.mover-nums')).to_contain_text('+4.00%')
    expect(card.locator('.movers-col').nth(1).locator('.mover-row').first).to_contain_text(down)
    expect(card.locator('.movers-breadth')).to_contain_text('1 down')
    # Current value of the priced holdings leads, then today's change; the snapshot total shows the same change.
    expect(card.locator('.movers-value')).to_have_text(re.compile(r'^\$[\d,]+\.\d\d$'))
    day = card.locator('.movers-total strong').inner_text()
    expect(page.locator('.snapshot-card .hero-day')).to_contain_text(day)
    expect(page.locator('.snapshot-card .hero-day')).to_contain_text('today')
    # Dollar and percent sit together, so there is no ranking switch, and the heatmap shows without opening anything.
    expect(card.locator('[data-action="movers-sort"]')).to_have_count(0)
    expect(card.locator('.heat-tile')).to_have_count(len(holdings))
    expect(card.locator('.heat-tile').first).to_be_visible()
    expect(card.locator('.hv-heat-legend')).to_contain_text('Size = portfolio weight')
    expect(card.locator('.hv-heat-legend')).to_contain_text('Color = today’s % move')
    tile = card.locator('.heat-tile').first
    tile.focus()
    tooltip = page.get_by_role('tooltip')
    expect(tooltip).to_be_visible()
    expect(tooltip).to_contain_text('Position value')
    expect(tooltip).to_contain_text('Portfolio weight')
    expect(tooltip).to_contain_text('Dollar impact')
    expect(tile).to_have_attribute('aria-describedby', 'hvHeatmapTooltip')
    page.keyboard.press('Escape')
    expect(tooltip).to_be_hidden()
    tile.hover()
    expect(tooltip).to_be_visible()
    page.wait_for_function("Math.abs(document.querySelector('.snapshot-card').getBoundingClientRect().height-document.querySelector('.portfolio-movers').getBoundingClientRect().height)<1")
    snapshot, movers = page.locator('.snapshot-card').bounding_box(), card.bounding_box()
    assert snapshot['x'] < movers['x'] and abs(snapshot['y'] - movers['y']) < 2
    card.locator('.movers-col').nth(1).locator('.mover-row').first.click()
    expect(page.locator('.ticker-price')).to_be_visible()
    # The top bar's Refresh all stocks also refreshes the market and holding quotes behind Today's top cards.
    page.get_by_role('button', name='Home', exact=False).first.click()
    with page.expect_request(lambda r: r.url.endswith('/api/market/outlook/refresh') and (r.post_data_json or {}).get('force')):
        page.get_by_role('button', name='Refresh all stocks').first.click()
