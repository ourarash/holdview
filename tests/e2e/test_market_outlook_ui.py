from datetime import datetime
import json
import re

import pytest
from playwright.sync_api import Error, expect

from holdview.market_outlook import CACHE, evidence_snapshot, outlook_view
from test_market_outlook import cached_market


@pytest.fixture
def held_history_routes():
    routes = {'prices': [], 'filings': []}
    yield routes
    for group in routes.values():
        for route in group:
            try:
                route.fulfill(status=503, json={'error': 'Synthetic request released at teardown'})
            except Error:
                pass


def seed_market(store, current):
    cache = cached_market(current)
    for symbol, row in cache['quotes'].items():
        price = 27001.25 if symbol in {'NQ=F', '^NDX'} else 47505.5 if symbol in {'YM=F', '^DJI'} else 7100.25
        row.update(price=price, previous_close=price - 50, change=50, change_pct=50 / (price - 50) * 100)
    store.write(CACHE, json.dumps(cache))


@pytest.mark.e2e_browser
@pytest.mark.parametrize('stamp,label,primary,width,local_time,next_open,closing', [
    pytest.param('2026-12-14T14:00:00+00:00', 'Premarket', 'S&P 500 futures', 1440,
                 '6:00 AM PST', 'Today · 6:30 AM PST', '',
                 marks=pytest.mark.browser_context_args(timezone_id='America/Los_Angeles', locale='en-US')),
    pytest.param('2026-12-14T16:00:00+00:00', 'Market open', 'S&P 500', 390,
                 '8:00 AM PST', 'Tomorrow · 6:30 AM PST', '1:00 PM PST close',
                 marks=pytest.mark.browser_context_args(timezone_id='America/Los_Angeles', locale='en-US')),
    pytest.param('2026-12-14T22:00:00+00:00', 'After hours', 'S&P 500', 1440,
                 '7:00 AM GMT+9', 'Today · 11:30 PM GMT+9', '',
                 marks=pytest.mark.browser_context_args(timezone_id='Asia/Tokyo', locale='en-US')),
    pytest.param('2026-12-25T16:00:00+00:00', 'Regular market closed', 'S&P 500 futures', 390,
                 '8:00 AM PST', 'Mon, Dec 28 · 6:30 AM PST', '',
                 marks=pytest.mark.browser_context_args(timezone_id='America/Los_Angeles', locale='en-US')),
    pytest.param('2026-07-13T15:00:00+00:00', 'Market open', 'S&P 500', 1440,
                 '8:00 AM PDT', 'Tomorrow · 6:30 AM PDT', '1:00 PM PDT close',
                 marks=pytest.mark.browser_context_args(timezone_id='America/Los_Angeles', locale='en-US')),
])
def test_today_market_context_adapts_to_the_session(browser_page, app, stamp, label, primary, width,
                                                   local_time, next_open, closing, tmp_path):
    page = browser_page
    current = datetime.fromisoformat(stamp)
    seed_market(app['store'], current)
    data = outlook_view(app['store'], current=current)
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**data, 'running': False}))
    page.set_viewport_size({'width': width, 'height': 1000})
    page.reload()
    card = page.get_by_role('region', name='Market outlook')
    expect(card).to_contain_text(label)
    # The current session’s quotes lead, followed by a narrower clock column.
    rows = card.locator('.outlook-column[data-kind]')
    expect(rows).to_have_count(2)
    expect(rows.first).to_have_attribute('data-kind', 'futures' if primary.endswith('futures') else 'index')
    expect(rows.first.locator('.outlook-quote').first).to_have_attribute('title', re.compile('^' + re.escape(primary) + ':'))
    expect(rows.first.get_by_role('rowheader')).to_have_text(['S&P 500', 'Nasdaq-100', 'Dow'])
    page.wait_for_function("""sideBySide => {
        const cols = [...document.querySelectorAll('.outlook-column')];
        if (cols.length !== 2) return false;
        const [left, right] = cols.map(el => el.getBoundingClientRect());
        const clock = document.querySelector('.market-clock').getBoundingClientRect();
        return left.width > 0 && right.width > 0 && (sideBySide
          ? left.x < right.x && right.x < clock.x && Math.abs(left.y-right.y) < 2
            && clock.width < Math.min(left.width, right.width)
          : left.y < right.y);
    }""", arg=width > 700)
    expect(card.locator('.market-analog-clock')).to_be_visible()
    expect(card.locator('.market-clock time')).to_have_text(local_time)
    expect(card.locator('.market-clock time')).to_have_attribute('title', 'Your local time')
    expect(card.locator('.clock-hour')).to_have_attribute('transform', f'rotate({int(local_time.split(":")[0]) % 12 * 30} 32 32)')
    expect(card.locator('.market-next-open strong')).to_have_text(next_open)
    if label == 'Market open':
        expect(card.get_by_role('progressbar', name='U.S. trading day elapsed')).to_have_attribute('aria-valuenow', '23')
        expect(card.locator('.market-session-axis')).to_contain_text(closing)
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
    ticker = tile.get_attribute('data-ticker')
    q = data['holdings'][ticker]
    exp_price = f"${q['price']:,.2f}"
    sign = '+' if q['change'] > 0 else '−' if q['change'] < 0 else ''
    exp_move = f"{sign}${abs(q['change']):,.2f} ({sign}{abs(q['change_pct']):.2f}%)"
    expect(tile.locator('.hv-heat-price')).to_have_text(exp_price)
    tile.focus()
    tooltip = page.get_by_role('tooltip')
    expect(tooltip).to_be_visible()
    expect(tooltip).to_contain_text('Price')
    expect(tooltip).to_contain_text(exp_price)
    expect(tooltip).to_contain_text('Today’s move')
    expect(tooltip).to_contain_text(exp_move)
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


@pytest.mark.e2e_browser
@pytest.mark.parametrize('width', [1440, 390])
def test_vix_stays_inside_outlook_with_dated_trend_and_unavailable_state(browser_page, app, width, tmp_path):
    from datetime import timedelta
    page = browser_page
    current = datetime.fromisoformat('2026-12-14T22:00:00+00:00')
    days = [datetime(2026, 11, 3) + timedelta(days=i) for i in range(42)]
    points = [{'date': d.date().isoformat(), 'close': 20 + (i % 3) * .4 - i * .08}
              for i, d in enumerate(d for d in days if d.weekday() < 5)]
    assert len(points) == 30
    points[-2]['close'], points[-1]['close'] = 19.0, 18.5
    app['store'].put_rows('prices/^VIX.csv', [
        {'date': p['date'], 'open': str(p['close']), 'high': str(p['close'] + .1),
         'low': str(p['close'] - .1), 'close': str(p['close']), 'volume': '0',
         'adjusted_close': str(p['close'])} for p in points])
    cache = cached_market(current)
    cache['vix'] = {'points': points, 'fetched_at': current.isoformat(), 'attempted_at': current.isoformat()}
    app['store'].write(CACHE, json.dumps(cache))
    data = outlook_view(app['store'], current=current)
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**data, 'running': False}))
    page.set_viewport_size({'width': width, 'height': 1000})
    page.reload()
    card = page.get_by_role('region', name='Market outlook')
    vix = card.get_by_role('group', name='VIX volatility', exact=True)
    expect(vix).to_contain_text('18.50')
    expect(vix).to_contain_text('−0.50 (−2.63%)')
    expect(vix).to_contain_text('Daily close · Dec 14')
    expect(vix).to_contain_text('Higher means more uncertainty')
    expect(vix.get_by_role('img', name=re.compile('VIX, 30 daily closes'))).to_be_visible()
    expect(vix.get_by_role('link', name='VIX', exact=True)).to_have_attribute('href', '#view=ticker&ticker=%5EVIX&tab=chart')
    expect(vix.get_by_role('link', name='Cboe', exact=True)).to_have_attribute('href', re.compile('^https://www.cboe.com/'))
    assert vix.locator('.card').count() == 0
    gauge = vix.locator('.outlook-vix-gauge')
    expect(gauge).to_be_visible()
    expect(gauge.locator('.vix-zone-pill')).to_have_text('Normal')
    expect(gauge).to_have_attribute('data-badge-title', 'VIX 18.50 · Normal')
    assert gauge.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
    assert page.locator('body').evaluate('el => el.scrollWidth <= innerWidth + 1')
    card.screenshot(path=str(tmp_path / f'market-outlook-vix-{width}.png'))
    data['vix'].update(error='Synthetic provider outage', stale=True)
    page.reload()
    expect(vix).to_contain_text('18.50')
    expect(vix).to_contain_text('Saved close')
    data['vix'].update(value=None, points=[])
    page.reload()
    expect(vix).to_contain_text('Daily close unavailable')
    expect(vix.get_by_role('img')).to_have_count(0)
    expect(vix.locator('strong')).to_have_count(0)
    expect(vix.locator('.outlook-vix-gauge')).to_have_count(0)
    # Use the standard ticker route even when the outlook's daily close is missing.
    vix.get_by_role('link', name='VIX', exact=True).press('Enter')
    expect(page).to_have_title('^VIX · Chart — Holdview')
    expect(page.locator('.ticker-title-line h1')).to_have_text('^VIX')
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.get_by_role('button', name='Back', exact=True).click()
    expect(page).to_have_title('Today — Holdview')
    expect(vix).to_be_visible()


@pytest.mark.e2e_browser
@pytest.mark.parametrize('width', [1440, 390])
@pytest.mark.parametrize('fail_first', [False, True])
def test_vix_draws_saved_closes_before_first_history_download(browser_page, app, width, fail_first, tmp_path, held_history_routes):
    from datetime import timedelta
    page = browser_page
    current = datetime.fromisoformat('2026-12-14T22:00:00+00:00')
    points = [{'date': (current.date() - timedelta(days=29-i)).isoformat(), 'close': 18 + i / 20}
              for i in range(30)]
    cache = cached_market(current)
    cache['vix'] = {'points': points, 'fetched_at': current.isoformat()}
    app['store'].write(CACHE, json.dumps(cache))
    market = outlook_view(app['store'], current=current)
    bars = [{'date': p['date'], 'open': str(p['close']), 'high': str(p['close'] + .1),
             'low': str(p['close'] - .1), 'close': str(p['close']), 'volume': '0',
             'adjusted_close': str(p['close'])} for p in points]
    app['store'].put_rows('prices/cache/yahoo/^VIX.csv', bars)
    app['store'].put_rows('prices/cache/yahoo/^VIX-source.csv', [{'source': 'yahoo', 'interval': '1d'}])
    ready, pending = {'history': False}, held_history_routes['prices']
    filings = held_history_routes['filings']

    def real_workspace_mode(route):
        response = route.fetch()
        state = response.json()
        state.update(demo=False, market_outlook=market)
        state['deferred'] = list(dict.fromkeys([*(state.get('deferred') or []), 'filings']))
        route.fulfill(response=response, json=state)

    def saved_history(route):
        route.fulfill(json={'rows': bars if ready['history'] else [],
                            'source': [{'source': 'yahoo', 'interval': '1d'}], 'interval': '1d'})

    page.route('**/api/state', real_workspace_mode)
    page.route('**/api/market/outlook/refresh', lambda route: route.fulfill(json={**market, 'running': False}))
    page.route('**/api/prices?ticker=%5EVIX&source=yahoo&interval=1d', saved_history)
    page.route('**/api/prices/refresh', lambda route: pending.append(route))
    page.route('**/api/state/section?name=filings', lambda route: filings.append(route))
    page.route('**/api/quotes/refresh', lambda route: route.fulfill(json={'quote': None}))
    page.set_viewport_size({'width': width, 'height': 1000})
    with page.expect_request('**/api/state/section?name=filings'):
        page.reload()
    vix = page.get_by_role('group', name='VIX volatility', exact=True)
    with page.expect_request(lambda r: r.url.endswith('/api/prices/refresh') and r.post_data_json['ticker'] == '^VIX'):
        vix.get_by_role('link', name='VIX', exact=True).click()
    preview = page.locator('[data-vix-preview]')
    expect(preview.locator('canvas').first).to_be_visible(timeout=1500)
    expect(preview).to_contain_text('30 daily closes')
    expect(preview.get_by_role('status')).to_have_text('Loading full price history…')
    assert len(pending) == 1
    preview.screenshot(path=str(tmp_path / f'vix-first-load-{width}.png'))
    if fail_first:
        pending[0].fulfill(status=503, json={'error': 'Synthetic history outage'})
        expect(preview.get_by_role('status')).to_contain_text('Showing saved Cboe daily closes')
        expect(preview.locator('canvas').first).to_be_visible()
        assert len(pending) == 1  # An outage must not start a second automatic download.
        assert filings
        with page.expect_response('**/api/state/section?name=filings') as updated_filings:
            for route in filings:
                route.continue_()
        updated_filings.value.finished()
        page.unroute('**/api/state/section?name=filings')
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        expect(preview.get_by_role('status')).to_contain_text('Showing saved Cboe daily closes')
        assert len(pending) == 1
        with page.expect_request('**/api/prices/refresh'):
            preview.get_by_role('button', name='Retry full history', exact=True).click()
        expect(preview.locator('canvas').first).to_be_visible()
        assert len(pending) == 2
    ready['history'] = True
    pending[-1].fulfill(json={'rows': len(bars), 'ticker': '^VIX', 'interval': '1d'})
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    expect(preview).to_have_count(0)
    page.get_by_role('button', name='Back', exact=True).click()
    expect(page.get_by_role('region', name='Market outlook')).to_be_visible()
