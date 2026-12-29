"""The Files panel can fold every folder at once."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e_browser


def test_collapse_all_folders_closes_every_open_folder_and_stays_closed(browser_page):
    page = browser_page
    tree = page.locator('#fileTree')
    expect(tree.locator('details[data-tree-key]').first).to_be_attached()
    # Holding folders start closed by default, while the Holdings section itself is collapsible.
    expect(tree.locator('details[data-tree-key^="company:"][open]')).to_have_count(0)
    holdings_sec = tree.locator('details[data-tree-key="section:holdings"]')
    expect(holdings_sec).to_have_attribute('open', '')
    holdings_sec.locator('> summary').click()
    expect(holdings_sec).not_to_have_attribute('open', '')
    holdings_sec.locator('> summary').click()
    expect(holdings_sec).to_have_attribute('open', '')
    tree.locator('details[data-tree-key]').evaluate_all('(ds) => ds.forEach((d) => { d.open = true; })')
    toggle = page.locator('#treeFoldToggle')
    expect(toggle).to_have_text('Collapse all')
    toggle.click()
    expect(tree.locator('details[open]')).to_have_count(0)
    expect(toggle).to_have_text('Expand all')
    # Switching views redraws the tree; folders stay folded.
    page.locator('#activityBar button[data-view="news"]').click()
    page.locator('#activityBar button[data-view="home"]').click()
    expect(tree.locator('details[open]')).to_have_count(0)
    # The same button now unfolds every folder.
    toggle.click()
    expect(toggle).to_have_text('Collapse all')
    assert tree.locator('details[data-tree-key]:not(.older-files):not([open])').count() == 0


def test_opening_a_ticker_opens_its_files_folder(browser_page):
    page = browser_page
    tree = page.locator('#fileTree')
    folder = tree.locator('details[data-tree-key="company:NVDA"]')
    expect(folder).to_be_attached()
    page.locator('#treeFoldToggle').click()
    expect(tree.locator('details[open]')).to_have_count(0)
    page.locator('#activityBar button[data-view="portfolio"]').click()
    page.locator('.holdings-table .ticker-link', has_text="NVDA").first.click()
    expect(folder).to_have_attribute('open', '')
    # Only NVDA's folder opens; the rest stay folded.
    assert tree.locator('details[data-tree-key^="company:"][open]').count() == 1
