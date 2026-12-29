"""End-to-end tests for Personal Financial Analyst UI flows (Phases 1-3)."""
import pytest
from playwright.sync_api import expect

from holdview.store import markdown_record

pytestmark = pytest.mark.e2e_browser


def test_home_radar_briefing_and_portfolio_filters(browser_page):
    page = browser_page
    expect(page.get_by_role('region', name='Portfolio Analyst Briefing')).to_have_count(0)
    expect(page.locator('.session-queue').get_by_role('button', name='Run briefing', exact=True)).to_be_visible()
    expect(page.locator('.home-risk-strip .risk-pill')).to_have_count(3)
    expect(page.get_by_text('Next 30 days · Tax & calendar radar')).to_be_visible()
    # Rebalancing preferences live in Settings rather than an otherwise empty card.
    page.get_by_role('button', name='Account names & owners', exact=True).click()
    dialog = page.locator('#settingsDialog')
    expect(dialog).to_be_visible()
    dialog.get_by_role('tab', name='Goals & policy', exact=True).click()
    dialog.locator('[name=tax_preference]').select_option('ira_first')
    dialog.get_by_role('button', name='Save changes', exact=True).click()
    expect(dialog.locator('#settingsSaveBtn')).to_have_text('Saved')
    page.keyboard.press('Escape')
    expect(dialog).to_be_hidden()
    expect(page.locator('.home-tab-panel')).to_be_visible()

    # Portfolio filter pills
    page.get_by_role('button', name='Portfolio', exact=True).click()
    for label in ('Flagged', 'Long-tail (<1.5%)', 'Tax-loss lots'):
        pill = page.locator('[data-holding-filter]', has_text=label)
        expect(pill).to_be_visible()
        pill.click()
        expect(pill).to_have_attribute('aria-pressed', 'true')


def test_option_cards_chart_pinning_and_fast_collect(browser_page, app):
    page = browser_page
    options = [
        {
            'id': 'A',
            'title': 'Trim 10 NVDA in IRA',
            'action': 'trim',
            'why': 'Reduces concentration above cap with zero capital gains.',
            'invalidation': 'Position falls back below cap.',
            'recheck_days': 45,
            'recommended': True,
            'source_label': 'Brief analysis',
            'source_quote': 'Growth is strong while position weight exceeds the single-stock cap.',
            'source_verified': True,
            'pretrade': {
                'before_weight': 22.5,
                'after_weight': 18.0,
                'broker': 'Merrill',
                'account': 'IRA',
                'shares': 10,
                'price': 125.0,
                'tax': 'Tax-advantaged',
                'realized_gain': None,
                'warnings': [],
            },
        },
        {
            'id': 'B',
            'title': 'Hold and set alert',
            'action': 'hold',
            'why': 'Wait for next quarter cash flow print before trimming.',
            'invalidation': 'Weight exceeds 25%.',
            'recheck_days': 30,
            'recommended': False,
            'source_label': 'Brief analysis',
            'source_quote': '',
            'source_verified': False,
            'pretrade': None,
        },
    ]
    app['store'].write(
        'briefs/NVDA.md',
        markdown_record(
            {'kind': 'brief', 'ticker': 'NVDA', 'created': '2026-11-28T15:00:00+00:00', 'options': options},
            "# NVDA\n\n## What's new (2026-11-28)\n\nGrowth is strong while position weight exceeds the single-stock cap.\n",
        ),
    )
    page.goto(app['url'] + '/#view=ticker&ticker=NVDA&tab=brief')
    page.reload()

    # Checkable option cards + compare proof + multi-select bar + Confirm prefill
    expect(page.get_by_text('Trim 10 NVDA in IRA')).to_be_visible()
    page.locator('[data-option-proof="A:math"]').click()
    expect(page.locator('[data-proof-box="A:math"]')).to_be_visible()
    page.locator('[data-option-proof="A:source"]').click()
    expect(page.locator('[data-proof-box="A:source"]')).to_contain_text('single-stock cap')
    page.locator('[data-toggle-option="A"]').check()
    expect(page.locator('.option-selection-bar')).to_be_visible()
    page.locator('[data-apply-option="A"]').click()
    expect(page.locator('#modal')).to_be_visible()
    page.get_by_role('button', name='Cancel', exact=True).click()

    # Pin chart across tabs
    page.get_by_role('button', name='Chart & indicators', exact=True).click()
    pin_btn = page.locator('#pinChartAgents')
    expect(pin_btn).to_be_visible()
    pin_btn.click()
    expect(pin_btn).to_have_attribute('aria-pressed', 'true')
    page.get_by_role('button', name='Brief', exact=True).click()
    expect(page.locator('#agentContexts')).to_contain_text('Chart ·')

    # Research Fast Collect card
    page.get_by_role('button', name='Research', exact=True).click()
    expect(page.get_by_role('region', name='Fast Collect')).to_be_visible()


def test_running_brief_shows_shimmer_banner_and_disables_duplicate_launch(browser_page, app):
    page = browser_page
    running_job = {
        'id': 'run-orcl-1',
        'kind': 'brief',
        'ticker': 'ORCL',
        'agent': 'codex',
        'depth': 'panel',
        'status': 'running',
        'created': '2026-12-05T18:50:00Z',
        'agent_calls': {'bull': {'agent': 'codex'}, 'bear': {'agent': 'claude'}, 'risk': {'agent': 'agy'}},
        'progress': [],
        'drafts': {},
        'provenance': {},
    }

    def inject_running(route):
        resp = route.fetch()
        data = resp.json()
        data['jobs'] = [running_job]
        route.fulfill(response=resp, json=data)

    page.route('**/api/state', inject_running)
    page.route('**/api/job?id=run-orcl-1', lambda route: route.fulfill(json=running_job))
    page.goto(app['url'] + '/#view=ticker&ticker=ORCL&tab=brief')
    page.reload()

    banner = page.locator('.running-research-banner')
    expect(banner).to_be_visible()
    expect(banner.locator('.shimmer-text')).to_contain_text('Building your ORCL brief')
    expect(page.get_by_role('button', name='Brief already running…')).to_be_disabled()
    expect(page.get_by_role('button', name='Choose sources & create brief')).to_have_count(0)


def test_brief_is_default_ticker_tab_and_review_demoted_to_past_reviews(browser_page):
    page = browser_page
    page.get_by_role('button', name='Portfolio', exact=True).click()
    page.get_by_role('button', name='NVDA', exact=True).click()
    expect(page.get_by_role('button', name='Brief', exact=True)).to_have_class('active')
    expect(page.get_by_role('button', name='Past reviews', exact=True)).to_be_visible()
