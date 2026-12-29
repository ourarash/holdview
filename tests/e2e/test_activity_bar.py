"""Proseview / VS Code-style left activity bar on desktop with mobile drawer fallback."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_activity_bar_navigates_and_survives_collapsing_files(browser_page):
    page = browser_page
    rail = page.locator("#activityBar")
    expect(rail).to_be_visible()
    assert rail.bounding_box()["width"] == 48

    # Inline sidebar nav is hidden on desktop so screen readers / tests see one nav.
    expect(page.locator(".sidebar-main-nav")).to_be_hidden()

    # Collapse Files via rail button and verify navigation stays reachable.
    files_btn = page.locator("#activityFilesBtn")
    expect(files_btn).to_have_attribute("aria-pressed", "true")
    files_btn.click()
    expect(files_btn).to_have_attribute("aria-pressed", "false")
    expect(page.locator(".repo-sidebar")).to_be_hidden()

    # Switch views from the rail while Files is closed.
    rail.get_by_role("button", name="Portfolio", exact=True).click()
    expect(page).to_have_title("Portfolio — Holdview")
    expect(rail.get_by_role("button", name="Portfolio", exact=True)).to_have_attribute("aria-current", "page")

    rail.get_by_role("button", name="Findings", exact=True).click()
    expect(page).to_have_title("Findings — Holdview")
    expect(rail.get_by_role("button", name="Findings", exact=True)).to_have_attribute("aria-current", "page")

    rail.get_by_role("button", name="Cases", exact=True).click()
    expect(page).to_have_title("Cases — Holdview")

    rail.get_by_role("button", name="Home", exact=True).click()
    expect(page).to_have_title("Today — Holdview")
    expect(page.locator("#queueCount")).to_have_attribute("data-badge-title", "Daily review queue")

    # Bare "B" shortcut reopens Files.
    page.keyboard.press("b")
    expect(files_btn).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".repo-sidebar")).to_be_visible()

    # Settings gear opens #settingsDialog directly.
    page.locator("#activitySettingsBtn").click()
    expect(page.locator("#settingsDialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#settingsDialog")).to_be_hidden()


def test_activity_bar_hides_on_phone_and_uses_drawer_nav(browser_page):
    page = browser_page
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("#activityBar")).to_be_hidden()
    page.get_by_role("button", name="Toggle files", exact=True).click()
    expect(page.locator(".sidebar-main-nav")).to_be_visible()
    page.locator(".sidebar-main-nav").get_by_role("button", name="Portfolio", exact=True).click()
    expect(page).to_have_title("Portfolio — Holdview")
