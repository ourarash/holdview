import json

import pytest
from playwright.sync_api import expect
from test_price_expectations import facts

from holdview.fundamentals import refresh_fundamentals

pytestmark = pytest.mark.e2e_browser


def open_brief(page, ticker):
    page.evaluate("(t) => { location.hash = '#view=ticker&ticker=' + t + '&tab=brief'; }", ticker)


def test_brief_tab_shows_what_the_price_assumes(browser_page, app):
    page = browser_page
    refresh_fundamentals(app['store'], ['NVDA'], sec_fetcher=lambda *a, **k: facts())
    open_brief(page, 'NVDA')
    card = page.locator('.price-expectations')
    expect(card.get_by_role('heading')).to_have_text('What is this price assuming?')
    expect(card.locator('tbody tr')).to_have_count(3)
    expect(card).to_contain_text('To earn 9% a year at this price')
    expect(card).to_contain_text('What to watch:')
    expect(card.locator('.pe-track b')).to_have_count(3)
    # The bar and the past-growth line share one scale, so their lengths compare as their values do.
    ratio = card.evaluate('''el => parseFloat(el.querySelector('.pe-track b').style.width)
      / parseFloat(el.querySelector('.pe-line.is-past').style.left)''')
    data = page.evaluate("fetch('/api/fundamentals?ticker=NVDA').then(r => r.json()).then(d => d.price_expectations)")
    assert ratio == pytest.approx(data['rows'][0]['growth_needed_pct']['9%'] / data['past_growth_pct'], rel=0.01)
    card.locator('summary', has_text='How this is calculated').click()
    expect(card.locator('details').last).to_contain_text('company stock is not subtracted')
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')


def test_brief_tab_explains_a_missing_figure(browser_page, app):
    page = browser_page
    refresh_fundamentals(app['store'], ['NVDA'], sec_fetcher=lambda *a, **k: facts(debt=None))
    open_brief(page, 'NVDA')
    expect(page.locator('.price-expectations')).to_contain_text('Can’t calculate this for NVDA')
    expect(page.locator('.price-expectations table')).to_have_count(0)


def test_growth_columns_fit_on_a_phone(browser_page, app):
    page = browser_page
    refresh_fundamentals(app['store'], ['NVDA'], sec_fetcher=lambda *a, **k: facts())
    page.set_viewport_size({'width': 390, 'height': 844})
    open_brief(page, 'NVDA')
    page.locator('.price-expectations summary', has_text='See all the numbers').click()
    last = page.locator('.price-expectations tbody tr').first.locator('td').last
    expect(last).to_be_visible()
    box = last.bounding_box()
    assert box['x'] + box['width'] <= 390


def test_old_record_loads_cash_flow_from_the_card(browser_page, app):
    page, store = browser_page, app['store']
    refresh_fundamentals(store, ['NVDA'], sec_fetcher=lambda *a, **k: facts())
    path = 'research/fundamentals/NVDA.json'
    full = store.path(path).read_text()
    old = json.loads(full)
    old.pop('cash_flow')
    store.write(path, json.dumps(old))
    sent = []

    def collect(route):
        # Stands in for the SEC download, which tests never make.
        sent.append(route.request.post_data_json)
        store.write(path, full)
        route.fulfill(json={'updated': 1, 'tickers': ['NVDA'], 'errors': []})

    page.route('**/api/collect/fundamentals', collect)
    open_brief(page, 'NVDA')
    page.locator('.price-expectations').get_by_role('button', name='Load cash flow').click()
    expect(page.locator('.price-expectations tbody tr')).to_have_count(3)
    assert sent == [{'tickers': ['NVDA'], 'force': True}]
