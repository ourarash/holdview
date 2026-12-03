import json
import pytest
from playwright.sync_api import expect

from holdview.qr import svg as qr_svg


@pytest.mark.e2e_browser
def test_connect_phone_badge_popover_and_qr_modal(browser_page, app):
    page = browser_page

    # 1. When remote mode is off, badge stays hidden and + Start -> Connect phone shows CLI command.
    expect(page.locator('#remoteBadgeWrap')).to_be_hidden()
    page.get_by_role('button', name='+ Start', exact=True).click()
    page.get_by_role('button', name='Connect phone (QR code)').click()
    expect(page.locator('#modalTitle')).to_have_text('Connect phone')
    expect(page.locator('#modalBody')).to_contain_text('serve --remote')
    page.get_by_role('button', name='Close dialog').click()

    # 2. When remote mode is active, Connect phone header badge + popover + QR modal appear cleanly.
    remote_url = 'https://mac.tail1234.ts.net:8443'
    page.route(
        '**/api/state',
        lambda route: route.fulfill(
            status=200,
            content_type='application/json',
            body=json.dumps({
                **app['api']('/api/state'),
                'remote': {
                    'enabled': True,
                    'phone': False,
                    'url': remote_url,
                    'phones': 1,
                    'last_seen': 1795971200.0,
                },
            }),
        ),
    )
    page.route(
        '**/api/remote',
        lambda route: route.fulfill(
            status=200,
            content_type='application/json',
            body=json.dumps({
                'ok': True,
                'enabled': True,
                'phone': False,
                'url': remote_url,
                'phones': 1,
                'last_seen': 1795971200.0,
                'qr': qr_svg(remote_url, label=f'QR code for {remote_url}'),
            }),
        ),
    )
    page.reload()
    page.locator('#appShell:not([inert])').wait_for(state='attached')

    badge = page.locator('#remoteBadge')
    expect(badge).to_be_visible()
    expect(badge).to_have_class('remote-badge is-live')

    badge.click()
    popover = page.locator('#remotePopover')
    expect(popover).to_be_visible()
    expect(popover).to_contain_text('Phone connected now')
    expect(popover).to_contain_text('mac.tail1234.ts.net:8443')

    popover.get_by_role('button', name='Show QR code').click()
    expect(popover).to_be_hidden()
    expect(page.locator('#modalTitle')).to_have_text('Connect phone')
    expect(page.locator('#remoteQrBox svg')).to_be_visible()
    expect(page.locator('#modalBody')).to_contain_text(remote_url)
    expect(page.locator('#modalBody')).to_contain_text('Tailscale admin console')
