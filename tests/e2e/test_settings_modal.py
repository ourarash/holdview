"""Proseview-style Settings modal: tabs, dirty guard, theme, and inline restart."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_settings_modal_tabs_dirty_guard_save_and_escape(browser_page):
    page = browser_page
    page.locator(".workspace-options > summary").click()
    page.locator(".workspace-options-menu").get_by_role("button", name="Settings", exact=True).click()

    dialog = page.locator("#settingsDialog")
    expect(dialog).to_be_visible()
    save_btn = dialog.locator("#settingsSaveBtn")
    expect(save_btn).to_be_disabled()

    # Restart inline confirmation cancels on Escape without closing Settings.
    restart = dialog.locator("#settingsRestartHoldviewBtn")
    restart.click()
    expect(restart).to_have_text("Confirm restart")
    page.keyboard.press("Escape")
    expect(restart).to_have_text("Restart")
    expect(dialog).to_be_visible()

    # Arrow-key tab navigation moves to Goals & policy.
    general_tab = dialog.get_by_role("tab", name="General", exact=True)
    general_tab.focus()
    page.keyboard.press("ArrowDown")
    goals_tab = dialog.get_by_role("tab", name="Goals & policy", exact=True)
    expect(goals_tab).to_have_attribute("aria-selected", "true")

    # Editing marks Save enabled; closing prompts inline before discarding.
    dialog.locator("[name=horizon]").fill("15 years")
    expect(save_btn).to_be_enabled()
    page.keyboard.press("Escape")
    expect(dialog.locator("#settingsBanner")).to_contain_text("unsaved changes")
    dialog.locator("#settingsKeepEditingBtn").click()
    expect(dialog.locator("#settingsBanner")).to_be_hidden()
    expect(dialog).to_be_visible()

    # Appearance theme applies immediately without marking Save dirty after reset.
    dialog.get_by_role("tab", name="Appearance", exact=True).click()
    dialog.get_by_role("button", name="Graphite Light", exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme", "graphite-light")
    dialog.get_by_role("button", name="Graphite Dark", exact=True).click()
    expect(page.locator("html")).to_have_attribute("data-theme", "graphite-dark")

    # Saving persists changes via Cmd/Ctrl+Enter.
    dialog.get_by_role("tab", name="Goals & policy", exact=True).click()
    dialog.locator("[name=horizon]").press("ControlOrMeta+Enter")
    expect(save_btn).to_have_text("Saved")
    expect(save_btn).to_be_disabled()

    # Clean Escape closes the modal cleanly.
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
