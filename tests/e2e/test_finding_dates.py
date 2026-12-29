import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


@pytest.mark.parametrize('kind', ['data', 'concentration'])
def test_finding_dates_show_in_lists_and_details_and_update_on_check(browser_page, app, kind):
    page = browser_page
    data = app['api']('/api/findings')
    base = next(i for i in data['findings'] if i['id'] == 'concentration:NVDA')
    finding = {**base, 'id': 'dated:'+kind, 'kind': kind, 'title': 'Dated finding', 'data_checks': [],
               'last_checked': '2026-12-20T16:05:00+00:00',
               'data_dates': {'Holdings': ['2026-11-27'], 'Prices': ['2026-12-18', '2026-12-20']}}
    data['findings'] = [finding]
    data['counts'] = {'P0': 1, 'P1': 0, 'P2': 0}
    page.route('**/api/findings', lambda route: route.fulfill(json=data))
    page.goto(app['url']+'/?finding-dates='+kind+'#view=findings')
    row = page.locator('[data-finding-id="dated:'+kind+'"]')
    expect(row.locator('[data-last-checked]')).to_have_attribute('datetime', finding['last_checked'])
    expect(row.locator('[data-source-dates=Holdings]')).to_have_text('Holdings Nov 27, 2026')
    expect(row.locator('[data-source-dates=Prices]')).to_have_text('Prices Dec 18, 2026–Dec 20, 2026')
    finding['last_checked'] = '2026-12-20T16:06:00+00:00'
    page.get_by_role('button', name='Check now', exact=True).click()
    expect(row.locator('[data-last-checked]')).to_have_attribute('datetime', finding['last_checked'])
    row.get_by_role('button', name='Dated finding', exact=True).click()
    dates = page.locator('.finding-detail .finding-freshness')
    expect(dates).to_contain_text('Last checked')
    expect(dates.locator('[data-last-checked]')).to_have_attribute('datetime', finding['last_checked'])
    expect(dates.locator('[data-source-dates=Holdings]')).to_have_text('Holdings Nov 27, 2026')
    expect(dates.locator('[data-source-dates=Prices]')).to_have_text('Prices Dec 18, 2026–Dec 20, 2026')
    page.screenshot(path='/tmp/holdview-finding-dates-'+kind+'.png', full_page=True)
