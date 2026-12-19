"""Saved Today remains usable while fresh state and filesystem scans are held."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_saved_today_is_interactive_before_revalidation_and_file_scans(browser_page, app):
    page = browser_page
    # Populate the server's saved view using only this disposable demo workspace.
    app['api']('/api/state')
    core, scans = [], []

    def hold_fresh_state(route):
        if route.request.headers.get('x-holdview-startup') == '1':
            route.continue_()
        else:
            core.append(route)

    page.route('**/api/state', hold_fresh_state)
    page.route('**/api/state/section?name=files', lambda route: scans.append(route))
    page.route('**/api/state/section?name=inbox', lambda route: scans.append(route))
    page.goto(app['url'] + '/?startup-test=1#view=home')
    expect(page.locator('#workspaceCacheStatus')).to_contain_text('Showing saved data')
    expect(page.locator('#appShell')).not_to_have_attribute('inert', '')
    expect(page.locator('.snapshot-card')).to_be_visible()
    expect(page.get_by_role('region', name='Portfolio movers', exact=True)).to_be_visible()
    expect(page.locator('#workspaceOpening')).to_have_count(0)
    page.get_by_role('button', name='Portfolio', exact=True).click()
    expect(page.get_by_role('heading', name='Portfolio', exact=True)).to_be_visible()
    page.locator('.tab-nav [data-view=home]').click()
    tile = page.locator('.heat-tile').first
    tile.focus()
    tooltip = page.get_by_role('tooltip')
    expect(tooltip).to_be_visible()
    # Cached rendering and navigation succeeded before the fresh request is released.
    page.wait_for_function('document.querySelector("#workspaceCacheStatus")?.hidden === false')
    assert core
    for route in core:
        route.continue_()
    page.unroute('**/api/state', hold_fresh_state)
    expect(page.locator('#workspaceCacheStatus')).to_be_hidden()
    expect(tile).to_be_focused()
    expect(tooltip).to_be_visible()
    page.wait_for_function('document.querySelector("#fileTree")?.getAttribute("aria-busy") === "true"')
    app['store'].write('notes/background-arrival.md', 'Synthetic background arrival')
    page.get_by_role('button', name='More actions for Settings', exact=True).click()
    menu = page.locator('#sidebarContextMenu')
    expect(menu.get_by_role('menuitem', name='Edit', exact=True)).to_be_visible()
    assert len(scans) == 2
    with page.expect_response('**/api/state/section?name=files') as response:
        for route in scans:
            route.continue_()
    response.value.finished()
    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
    expect(menu.get_by_role('menuitem', name='Edit', exact=True)).to_be_visible()
    page.keyboard.press('Escape')
    page.unroute('**/api/state/section?name=files')
    page.unroute('**/api/state/section?name=inbox')
    expect(page.locator('#fileTree')).to_have_attribute('aria-busy', 'false')
    expect(page.locator('#fileTree')).to_contain_text('background-arrival')


def test_failed_revalidation_keeps_saved_today_and_offers_retry(browser_page, app):
    page = browser_page
    app['api']('/api/state')

    def fail_fresh_state(route):
        if route.request.headers.get('x-holdview-startup') == '1':
            route.continue_()
        else:
            route.fulfill(status=500, json={'error': 'Synthetic refresh failure'})

    page.route('**/api/state', fail_fresh_state)
    page.goto(app['url'] + '/?startup-test=1#view=home')
    status = page.locator('#workspaceCacheStatus')
    expect(status).to_contain_text('Update failed')
    expect(page.locator('.snapshot-card')).to_be_visible()
    page.unroute('**/api/state', fail_fresh_state)
    status.get_by_role('button', name='Retry', exact=True).click()
    expect(status).to_be_hidden()
    expect(page.locator('.snapshot-card')).to_be_visible()
