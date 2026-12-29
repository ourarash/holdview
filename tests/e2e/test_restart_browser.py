"""Inline Restart Holdview UI, confirmation and post-reload toast."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_restart_asks_first_and_cancel_esc_and_outside_send_nothing(browser_page):
    page = browser_page
    requests: list[str] = []
    page.on("request", lambda r: requests.append(r.url) if "/api/restart" in r.url else None)

    options = page.locator(".workspace-options")
    options.locator("summary").click()
    restart = page.locator("#restartHoldviewBtn")
    confirm = page.locator("#restartHoldviewRow [data-restart-confirm]")
    msg = page.locator("#restartHoldviewMsg")

    # Inline confirmation: no dialog overlay, focus lands on Confirm restart.
    restart.click()
    expect(restart).to_have_text("Confirm restart")
    expect(confirm).to_be_visible()
    expect(msg).to_have_text("The page reloads when the server is back.")
    assert page.locator("dialog[open]").count() == 0
    assert page.evaluate("document.activeElement.id") == "restartHoldviewBtn"

    # Cancel restores the button and keeps the menu open.
    confirm.get_by_role("button", name="Cancel", exact=True).click()
    assert confirm.count() == 0
    expect(restart).to_have_text("Restart")
    expect(msg).to_have_text("")
    expect(options).to_have_attribute("open", "")
    assert page.evaluate("document.activeElement.id") == "restartHoldviewBtn"

    # Escape backs out of confirmation first, leaving the menu open.
    restart.click()
    expect(confirm).to_be_visible()
    page.keyboard.press("Escape")
    assert confirm.count() == 0
    expect(restart).to_have_text("Restart")
    expect(options).to_have_attribute("open", "")

    # Clicking outside confirmation (still inside the menu) backs out and keeps menu open.
    restart.click()
    expect(confirm).to_be_visible()
    page.locator("#restartHoldviewRow .restart-label").click()
    assert confirm.count() == 0
    expect(options).to_have_attribute("open", "")

    # Pressing Escape a second time closes the menu itself.
    page.keyboard.press("Escape")
    expect(options).not_to_have_attribute("open", "")
    assert requests == []


def test_restart_guards_unsaved_edits_before_confirming(browser_page):
    page = browser_page
    page.evaluate("window.addEventListener('beforeunload', (e) => e.preventDefault())")
    page.locator(".workspace-options > summary").click()
    page.locator("#restartHoldviewBtn").click()
    expect(page.locator("#restartHoldviewRow [data-restart-confirm]")).to_have_count(0)
    expect(page.locator("#restartHoldviewMsg")).to_have_text("Save or discard your unsaved edits first.")


def test_page_says_holdview_restarted_after_a_restart_reload(browser_page):
    page = browser_page
    toast = page.locator("#toast")
    assert toast.is_hidden()
    page.evaluate("sessionStorage.setItem('holdview-restarted-at', String(Date.now()))")
    page.reload(wait_until="load")
    toast.wait_for(state="visible")
    assert "Holdview restarted." in toast.inner_text()
    page.reload(wait_until="load")
    assert toast.is_hidden()


def test_settings_page_includes_inline_restart_control(browser_page):
    page = browser_page
    page.goto(page.url.split("#")[0] + "#view=settings")
    restart = page.locator("#settingsRestartHoldviewBtn")
    expect(restart).to_be_visible()
    restart.click()
    expect(restart).to_have_text("Confirm restart")
    page.locator("#settingsRestartHoldviewRow [data-restart-cancel]").click()
    expect(restart).to_have_text("Restart")
