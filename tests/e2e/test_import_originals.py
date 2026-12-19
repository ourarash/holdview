"""Imported originals stay readable without depending on the Downloads copy."""
import pytest
from playwright.sync_api import expect

from tests.test_fidelity import SAMPLE

pytestmark = pytest.mark.e2e_browser


@pytest.mark.parametrize('app', [False], indirect=True)
def test_named_original_is_grouped_by_broker_and_opens_the_saved_copy(browser_page, app):
    app['api']('/api/import', {'content': SAMPLE, 'filename': 'Positions from Fidelity.csv'})
    page = browser_page
    page.reload()
    section = page.get_by_role('region', name='Imported originals')
    expect(section).to_contain_text('Fidelity')
    original = section.get_by_role('button', name='Fidelity · Positions · Positions from Fidelity.csv', exact=True)
    original.click()
    expect(page.get_by_role('heading', name='Fidelity · Positions · Positions from Fidelity.csv', exact=True)).to_be_visible()
    expect(page.locator('#mainContent pre')).to_contain_text('Account Number,Account Name,Symbol')
    expect(page.locator('#mainContent pre')).to_contain_text('NVIDIA CORPORATION COM')


@pytest.mark.parametrize('app', [False], indirect=True)
def test_manual_mapping_records_the_original_filename(browser_page, app):
    page = browser_page
    content = b'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nSchwab,Synthetic account,taxable,2026-11-27,NFLX,stock,10,100,800\n'
    page.get_by_role('button', name='Import positions or PDFs', exact=True).click()
    page.locator('#csvFile').set_input_files({'name': 'My mapped positions.csv', 'mimeType': 'text/csv', 'buffer': content})
    expect(page.get_by_role('heading', name='Explicit column mapping', exact=True)).to_be_visible()
    page.get_by_role('button', name='Validate & import', exact=True).click()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    row = app['store'].rows('exports/imports.csv')[0]
    assert row['filename'] == 'My mapped positions.csv' and row['broker'] == 'Schwab'
    expect(page.get_by_role('button', name='Schwab · Positions · My mapped positions.csv', exact=True)).to_be_visible()

    confirmation = page.locator('#hvImportComplete')
    expect(confirmation).to_contain_text('My mapped positions.csv')
    confirmation.get_by_role('button', name='Review changes', exact=True).click()
    expect(page.locator('.hv-history-header h1')).to_have_text('My mapped positions.csv')
    expect(page.get_by_role('heading', name='What changed', exact=True)).to_be_visible()
    expect(page.get_by_role('dialog')).not_to_be_visible()
    page.reload()
    expect(page.locator('.hv-history-header h1')).to_have_text('My mapped positions.csv')
    page.get_by_role('button', name='Open saved original', exact=True).click()
    expect(page.locator('#mainContent pre')).to_contain_text('Synthetic account')
