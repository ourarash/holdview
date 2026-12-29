"""Portfolio URL filter sync, scoped review-batch popover, and dismissible error banner."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_portfolio_filters_sync_to_url_and_reload(browser_page, app):
    page = browser_page
    page.goto(app['url'] + '/#view=portfolio')
    expect(page.locator('.holdings-table')).to_be_visible()
    assert page.url.endswith('#view=portfolio')

    page.get_by_role('button', name='Flagged', exact=True).click()
    assert 'filter=flagged' in page.url
    expect(page.locator('.holding-flag-reason').first).to_be_visible()

    page.get_by_role('button', name='By account', exact=True).click()
    assert 'group=accounts' in page.url

    page.get_by_role('button', name='% of single stocks', exact=True).click()
    assert 'basis=stocks' in page.url

    page.locator('select[name="holdingsSort"]').select_option('ticker')
    page.locator('select[name="holdingsDirection"]').select_option('asc')
    assert 'sort=ticker' in page.url
    assert 'dir=asc' in page.url

    # Select one account and verify accounts param round-trips across reload.
    account_btn = page.locator('[data-hv-toggle-account]').first
    account_key = account_btn.get_attribute('data-hv-toggle-account')
    account_btn.click()
    assert 'accounts=' in page.url

    url_before = page.url
    page.reload()
    expect(page.locator('[data-holding-filter="flagged"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('[data-portfolio-grouping="accounts"]')).to_have_class('filter-pill active')
    expect(page.locator('[data-weight-basis="stocks"]')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('select[name="holdingsSort"]')).to_have_value('ticker')
    expect(page.locator('select[name="holdingsDirection"]')).to_have_value('asc')
    expect(page.locator(f'[data-hv-toggle-account="{account_key}"]')).to_have_attribute('aria-pressed', 'false')
    assert page.url == url_before


def test_review_batch_popover_scopes_previews_and_dismisses(browser_page, app):
    page = browser_page
    page.goto(app['url'] + '/#view=portfolio')
    menu = page.locator('.review-batch-menu')
    expect(menu).to_be_visible()

    # Opens popover with reasons and Escape closes it.
    menu.locator('summary').click()
    expect(menu).to_have_attribute('open', '')
    popover = menu.locator('.review-batch-popover')
    expect(popover).to_contain_text('Start background AI reviews')
    expect(popover.locator('.review-batch-item').first).to_be_visible()
    page.keyboard.press('Escape')
    expect(menu).not_to_have_attribute('open', '')

    # Re-open, toggle one checkbox off, verify button count updates, click outside closes.
    menu.locator('summary').click()
    boxes = popover.locator('input[name="reviewBatchTicker"]')
    total = boxes.count()
    assert total >= 1
    boxes.first.uncheck()
    start_btn = popover.get_by_role('button', name='Select at least 1' if total == 1 else f'Start {total - 1} AI review' + ('' if total - 1 == 1 else 's'))
    expect(start_btn).to_be_visible()
    if total == 1:
        expect(start_btn).to_be_disabled()
    else:
        expect(start_btn).to_be_enabled()

    page.locator('h2', has_text='Portfolio').click()
    expect(menu).not_to_have_attribute('open', '')

    # Submit a mocked batch and confirm it passes the checked ticker list and switches button state.
    captured = {}
    def handle_batch(route):
        captured['body'] = route.request.post_data_json
        route.fulfill(status=400, json={'error': 'A weekly review is already running. Open it from Home.'})

    page.route('**/api/reviews/batch', handle_batch)
    menu.locator('summary').click()
    boxes = popover.locator('input[name="reviewBatchTicker"]')
    chosen = boxes.first.input_value()
    for i in range(boxes.count()):
        if i == 0:
            boxes.nth(i).check()
        else:
            boxes.nth(i).uncheck()
    popover.locator('[data-action="review-batch-start"]').click()
    assert captured['body'] == {'tickers': [chosen]}

    # Error banner renders with a dismiss button and clears cleanly on click.
    banner = page.locator('#notice .error-banner')
    expect(banner).to_contain_text('A weekly review is already running. Open it from Home.')
    banner.get_by_role('button', name='Dismiss error', exact=True).click()
    expect(page.locator('#notice')).to_be_empty()


def test_late_data_keeps_review_picker_and_selections(browser_page, app):
    page = browser_page
    data = app['api']('/api/state')
    signals = app['api']('/api/state/section?name=signals')
    data.update(deferred=['signals', 'home_radar'], signals={})
    data.pop('startup_cache', None)
    held_signals, held_radar = [], []
    page.route('**/api/state', lambda route: route.fulfill(json=data))
    page.route('**/api/state/section?name=signals', lambda route: held_signals.append(route))
    page.route('**/api/state/section?name=home_radar', lambda route: held_radar.append(route))
    with page.expect_request(lambda r: r.url.endswith('name=signals')), page.expect_request(lambda r: r.url.endswith('name=home_radar')):
        page.goto(app['url'] + '/?late-review=1#view=portfolio')
    menu = page.locator('.review-batch-menu')
    menu.locator('summary').click()
    boxes = menu.locator('input[name="reviewBatchTicker"]')
    boxes.first.uncheck()
    selected = boxes.evaluate_all('(nodes) => nodes.filter(n => n.checked).map(n => n.value)')
    held_signals[0].fulfill(json=signals)
    expect(page.locator('body')).to_have_attribute('data-signals-loading', '0')
    expect(menu).to_have_attribute('open', '')
    assert boxes.evaluate_all('(nodes) => nodes.filter(n => n.checked).map(n => n.value)') == selected
    # Tabbing out of the picker must not make a late radar update close it either.
    page.get_by_role('button', name='Holdview Home', exact=True).focus()
    with page.expect_response(lambda r: r.url.endswith('name=home_radar')) as completed:
        held_radar[0].fulfill(json={'home_radar': {}})
    completed.value.finished()
    page.evaluate('() => new Promise(requestAnimationFrame)')
    expect(menu).to_have_attribute('open', '')
    assert boxes.evaluate_all('(nodes) => nodes.filter(n => n.checked).map(n => n.value)') == selected
