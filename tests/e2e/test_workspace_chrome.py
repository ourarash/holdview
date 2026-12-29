"""Workspace controls stay discoverable without competing with navigation."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_header_back_and_reload_follow_the_current_page(browser_page):
    page = browser_page
    controls = page.get_by_role('group', name='Page navigation', exact=True)
    back = controls.get_by_role('button', name='Back', exact=True)
    reload = controls.get_by_role('button', name='Reload Holdview', exact=True)
    expect(back).to_be_visible()
    expect(reload).to_be_visible()
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='NVDA', exact=True).click()
    expect(page).to_have_title('NVDA · Brief — Holdview')
    back.click()
    expect(page).to_have_title('Portfolio — Holdview')
    expect(page.locator('.holdings-table')).to_be_visible()
    page.evaluate('window.holdviewReloadMarker = true')
    with page.expect_navigation(wait_until='domcontentloaded'):
        reload.click()
    expect(page).to_have_title('Portfolio — Holdview')
    expect(page.locator('.holdings-table')).to_be_visible()
    assert page.evaluate('window.holdviewReloadMarker === undefined')
    back.click()
    expect(page).to_have_title('Today — Holdview')


def test_agents_use_the_proseview_toolbar_toggle_and_keep_drafts(browser_page, tmp_path):
    page = browser_page
    launcher = page.get_by_role('button', name='Toggle agents', exact=True)
    panel = page.get_by_role('complementary', name='AI agents', exact=True)
    expect(page.locator('.workspace-header .toolbar-actions > :last-child')).to_have_attribute('id', 'agentsLauncher')
    expect(page.locator('.workspace-tools')).to_have_count(0)
    expect(launcher).to_have_attribute('aria-expanded', 'false')
    header, toggle = page.locator('.workspace-header').bounding_box(), launcher.bounding_box()
    assert header['x'] + header['width'] - toggle['x'] - toggle['width'] < 20
    page.screenshot(path=str(tmp_path / 'desktop-closed.png'))

    launcher.click()
    expect(launcher).to_have_attribute('aria-expanded', 'true')
    expect(panel).to_be_visible()
    expect(page.locator('#chatInputEditor')).to_be_focused()
    assert panel.locator('.discuss-header').bounding_box()['height'] == 49
    page.get_by_role('tab', name='Group', exact=True).click()
    page.locator('#groupInput').fill('Keep this research question while I browse.')
    page.screenshot(path=str(tmp_path / 'desktop-open.png'))
    page.locator('#groupInput').press('Escape')
    expect(panel).to_be_hidden()
    expect(launcher).to_be_focused()
    launcher.press('Enter')
    expect(page.locator('#groupInputEditor')).to_be_focused()
    expect(page.locator('#groupInput')).to_have_value('Keep this research question while I browse.')
    page.get_by_role('button', name='Close agents', exact=True).click()
    expect(launcher).to_have_attribute('aria-expanded', 'false')
    expect(launcher).to_be_focused()


@pytest.mark.parametrize('width,height', [(320, 740), (390, 844), (768, 1024), (1024, 768)])
def test_workspace_controls_fit_and_agents_remain_reachable(browser_page, width, height, tmp_path):
    page = browser_page
    page.set_viewport_size({'width': width, 'height': height})
    launcher = page.get_by_role('button', name='Toggle agents', exact=True)
    expect(launcher).to_be_in_viewport()
    for name in ['Back', 'Reload Holdview']:
        control = page.get_by_role('button', name=name, exact=True)
        expect(control).to_be_in_viewport()
        assert control.evaluate('(el) => { const r = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }')
    expect(page.get_by_role('button', name='Refresh all stocks', exact=True)).to_be_in_viewport()
    assert page.locator('body').evaluate('(el) => el.scrollWidth <= innerWidth + 1')
    page.screenshot(path=str(tmp_path / f'header-{width}.png'))
    # Compact content areas may wrap navigation and actions into separate rows.
    compact = page.locator('.main-area').bounding_box()['width'] <= 600
    assert page.locator('.workspace-header').bounding_box()['height'] < (155 if compact else 115)
    launcher.click()
    expect(launcher).to_have_attribute('aria-expanded', 'true')
    panel = page.locator('#discussPanel')
    for tab in panel.get_by_role('tab').all():
        expect(tab).to_be_in_viewport()
    expect(page.locator('#chatInput')).to_be_in_viewport()
    if width <= 760:
        expect(page.get_by_role('tab', name='Codex', exact=True)).to_be_focused()
        box = panel.bounding_box()
        assert box['x'] >= 0 and box['x'] + box['width'] <= width
        assert box['height'] == height
    else:
        assert page.locator('.main-area').bounding_box()['width'] >= 359
    page.screenshot(path=str(tmp_path / f'workspace-{width}.png'))
    page.get_by_role('button', name='Close agents', exact=True).click()
    expect(launcher).to_be_focused()


def test_escape_dismisses_the_model_picker_before_agents(browser_page):
    page = browser_page
    launcher = page.get_by_role('button', name='Toggle agents', exact=True)
    launcher.click()
    page.locator('#discussModelChip').click()
    expect(page.locator('#discussModelPicker')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#discussModelPicker')).to_be_hidden()
    expect(launcher).to_have_attribute('aria-expanded', 'true')
    page.keyboard.press('Escape')
    expect(launcher).to_have_attribute('aria-expanded', 'false')


def test_phone_tools_support_theme_privacy_and_claim_navigation(browser_page, tmp_path):
    page = browser_page
    page.set_viewport_size({'width': 390, 'height': 844})
    page.locator('.workspace-options > summary').click()
    theme = page.get_by_role('button', name='Toggle theme', exact=True)
    theme.click()
    expect(page.locator('html')).to_have_attribute('data-theme', 'graphite-light')
    page.screenshot(path=str(tmp_path / 'phone-light.png'))
    page.reload()
    page.locator('#appShell:not([inert])').wait_for()
    expect(page.locator('html')).to_have_attribute('data-theme', 'graphite-light')
    page.locator('.workspace-options > summary').click()
    page.get_by_role('button', name='Privacy screen', exact=True).click()
    expect(page.locator('#privacyOverlay')).to_be_visible()
    page.keyboard.press('Escape')
    expect(page.locator('#privacyOverlay')).to_be_hidden()
    # The panel uses the viewport and leaves no permanent rail or floating bar.
    page.goto(page.url.split('#')[0] + '#view=research&tab=claims')
    expect(page.locator('.claim-bottom-nav')).to_be_visible()
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    send = page.locator('#sendChat')
    # The claim navigation must not cover the composer's Send button.
    assert send.evaluate('(el) => { const r = el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2)); }')
    page.screenshot(path=str(tmp_path / 'phone-claims-agents.png'))
    page.get_by_role('button', name='Close agents', exact=True).click()
    expect(page.locator('.claim-bottom-nav')).to_be_in_viewport()


def test_workspace_options_support_keyboard_and_outside_dismissal(browser_page):
    page = browser_page
    options = page.locator('.workspace-options > summary')
    options.focus()
    options.press('Enter')
    expect(page.get_by_role('button', name='Privacy screen', exact=True)).to_be_visible()
    options.press('Tab')
    expect(page.get_by_role('button', name='Privacy screen', exact=True)).to_be_focused()
    page.keyboard.press('Escape')
    expect(page.locator('.workspace-options')).not_to_have_attribute('open', '')
    expect(options).to_be_focused()
    options.click()
    page.get_by_role('button', name='Home', exact=False).first.click()
    expect(page.locator('.workspace-options')).not_to_have_attribute('open', '')


def test_ticker_chart_and_command_search_use_the_same_agent_panel(browser_page, tmp_path):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='NVDA', exact=True).click()
    page.get_by_role('button', name='Chart & indicators', exact=True).click()
    expect(page.locator('#chartMount canvas').first).to_be_visible()
    page.screenshot(path=str(tmp_path / 'ticker-chart-closed.png'))
    page.keyboard.press('ControlOrMeta+k')
    page.get_by_role('textbox', name='Search', exact=True).fill('Agents')
    page.get_by_role('button', name='Open Agents', exact=True).click()
    expect(page.locator('#agentsLauncher')).to_have_attribute('aria-expanded', 'true')
    expect(page.locator('#discussPanel')).to_be_visible()
    expect(page.locator('#chatInputEditor')).to_be_focused()
    page.screenshot(path=str(tmp_path / 'ticker-chart-open.png'))
    page.get_by_role('button', name='Close agents', exact=True).click()
    expect(page.locator('#agentsLauncher')).to_have_attribute('aria-expanded', 'false')
    expect(page.locator('#chartMount canvas').first).to_be_visible()


def test_at_file_mention_creates_inline_chip_inside_composer(browser_page, app):
    page = browser_page
    page.get_by_role('button', name='Toggle agents', exact=True).click()
    chat = page.locator('#chatInput')
    editor = page.locator('#chatInputEditor')
    editor.click()
    editor.type('in @')
    picker = page.locator('#discussContextPicker')
    expect(picker).to_be_visible()
    first = picker.locator('[data-agent-context]').first
    target_path = first.get_attribute('data-agent-context')
    target_name = target_path.split('/')[-1]
    first.click()
    expect(picker).to_be_hidden()
    # Chip lives inside the composer box, NOT outside in #agentContexts.
    chip = page.locator('#chatInputEditor .chat-mention-chip')
    expect(chip).to_have_count(1)
    expect(chip).to_contain_text(f'@{target_name}')
    expect(page.locator('#agentContexts')).not_to_contain_text(target_name)
    expect(chat).to_have_value(f'in @{target_name} ')
    # Removing the chip removes both the chip and the mention token.
    chip.get_by_role('button', name=f'Remove @{target_name}', exact=True).click()
    expect(page.locator('#chatInputEditor .chat-mention-chip')).to_have_count(0)
    expect(chat).to_have_value('in  ')
