import json
from datetime import timedelta
from decimal import Decimal

import pytest

from holdview.onboarding import overview_pack, save_setup, save_sec_contact, session_state, setup_state, verify_overview
from holdview.portfolio import portfolio
from holdview.store import markdown_record, now
from holdview.workflows import Jobs
from test_workflows import wait, RecordingRunner


def test_unknown_goals_allow_reviews_with_explicit_limits(demo):
    assert setup_state(demo)['ready']
    demo.write('AGENTS.md', '---\nposition_cap_pct: 15\nstock_sector_cap_pct: 40\n---\nUnknown preferences\n')
    runner = RecordingRunner()
    jobs = Jobs(demo, runner)
    result = wait(jobs, jobs.submit('review', {'ticker':'NVDA'})['id'])
    assert result['status'] == 'completed'
    assert result['text'].startswith('> Investment policy is unknown or incomplete')
    assert 'do not judge suitability' in runner.prompts[0]
    text, _ = jobs.context('NVDA')
    assert json.loads(text)['policy_status']['policy_known'] is False
    jobs.close()


def test_account_confirmation_alone_is_enough_and_does_not_invent_goals(demo, monkeypatch):
    monkeypatch.delenv('SEC_USER_AGENT', raising=False)
    from holdview.store import DEFAULT_POLICY, read_record
    demo.write('AGENTS.md', DEFAULT_POLICY)
    settings, body = read_record(demo.path('settings.md'))
    settings['sec_user_agent'] = ''
    demo.write('settings.md', markdown_record(settings, body))
    demo.path('setup.md').unlink()
    accounts = setup_state(demo)['accounts']
    request = {'accounts':accounts, 'confirm_accounts':True}
    result = save_setup(demo, request)
    assert result['ready'] and not result['policy_known'] and not result['sec_ready']
    assert not result['caps_confirmed']
    assert len(result['policy_missing']) == 4
    assert result['caps'] == {'position_cap_pct':'15', 'stock_sector_cap_pct':'40'}
    assert result['accounts'][0]['label'] == accounts[0]['label']
    jobs = Jobs(demo, RecordingRunner())
    try:
        reviewed = wait(jobs, jobs.submit('review', {'ticker':'NVDA'})['id'])
        assert reviewed['status'] == 'completed'
        assert 'Investment policy is unknown or incomplete' in reviewed['text']
    finally:
        jobs.close()
    payload, _ = overview_pack(demo)
    assert json.loads(payload)['policy_status']['policy_known'] is False
    assert json.loads(payload)['policy_status']['caps_confirmed'] is False
    # Unknown fit is not allowed to masquerade as a verified overview claim.
    raw = '```holdview-overview\n'+json.dumps({'ranked':[{'ticker':'NVDA','reason_tags':['policy_fit'],'fact_ids':['NVDA:value']}]})+'\n```'
    with pytest.raises(ValueError, match='valid code-calculated'):
        verify_overview(raw, json.loads(payload)['facts'], allow_policy_fit=False)


def test_optional_preferences_can_be_cleared_and_defaults_can_be_customized(demo):
    state = setup_state(demo)
    result = save_setup(demo, {'accounts':state['accounts'], 'confirm_accounts':True,
        'horizon':'', 'cash_needs':"I'm not sure yet", 'target_allocation':None, 'position_cap_pct':'12.50'})
    assert result['ready'] and not result['policy_known']
    assert result['policy']['horizon'] == result['policy']['cash_needs'] == result['policy']['target_allocation'] == 'unknown'
    assert result['caps']['position_cap_pct'] == '12.50'
    assert result['caps_confirmed']
    with pytest.raises(ValueError, match='this needs between'):
        save_setup(demo, {'accounts':state['accounts'], 'confirm_accounts':True, 'first_review_per_session':'1.5'})


def test_sec_contact_is_enabled_separately_and_validated(demo, monkeypatch):
    monkeypatch.delenv('SEC_USER_AGENT', raising=False)
    original = demo.path('AGENTS.md').read_bytes()
    for contact in ('', 'email@example.com', 'Test Owner\nemail@example.com'):
        with pytest.raises(ValueError, match='this needs your name'):
            save_sec_contact(demo, {'sec_user_agent':contact})
    save_sec_contact(demo, {'sec_user_agent':'Test Owner test@example.com'})
    assert setup_state(demo)['sec_ready']
    assert demo.path('AGENTS.md').read_bytes() == original
    # Existing environment-based configuration remains usable too.
    from holdview.store import read_record
    settings, body = read_record(demo.path('settings.md'))
    settings['sec_user_agent'] = ''
    demo.write('settings.md', markdown_record(settings, body))
    monkeypatch.setenv('SEC_USER_AGENT', 'Test Owner env@example.com')
    assert setup_state(demo)['sec_ready'] and portfolio(demo)['sec_ready']


def test_setup_preserves_user_policy_and_is_required_again_for_new_account(demo):
    state = setup_state(demo)
    demo.write('AGENTS.md', demo.path('AGENTS.md').read_text() + '\nKeep this personal instruction.\n')
    request = {**state['policy'], 'sec_user_agent':'Test Owner test@example.com', 'accounts':state['accounts'], 'confirm_accounts':True}
    assert save_setup(demo, request)['ready']
    assert 'Keep this personal instruction.' in demo.path('AGENTS.md').read_text()
    accounts = demo.rows('accounts.csv')
    accounts.append({**accounts[0], 'account':'SYNTH-NEW'})
    demo.put_rows('accounts.csv', accounts)
    assert not setup_state(demo)['accounts_confirmed']
    assert setup_state(demo)['ready']  # New imports do not require a redundant confirmation modal.
    with pytest.raises(ValueError, match='confirmation'):
        save_setup(demo, request)


def test_account_ownership_groups_are_saved_and_available_in_portfolio(demo):
    accounts = setup_state(demo)['accounts']
    for account, group in zip(accounts, ['me', 'dependants']):
        account['owner_group'] = group
    result = save_setup(demo, {'accounts': accounts, 'confirm_accounts': True})
    assert [a['owner_group'] for a in result['accounts']] == ['me', 'dependants']
    scopes = [s for s in portfolio(demo)['balance_scopes'] if s['group'] == 'account']
    assert {s['accounts'][0]['owner_group'] for s in scopes} == {'me', 'dependants'}
    # Saving names from an older client retains ownership it did not submit.
    for account in accounts:
        account.pop('owner_group')
    save_setup(demo, {'accounts': accounts, 'confirm_accounts': True})
    assert [a['owner_group'] for a in setup_state(demo)['accounts']] == ['me', 'dependants']
    before = demo.path('accounts.csv').read_bytes()
    accounts[0]['owner_group'] = 'unsupported'
    with pytest.raises(ValueError, match='Choose Me or Dependants'):
        save_setup(demo, {'accounts': accounts, 'confirm_accounts': True})
    assert demo.path('accounts.csv').read_bytes() == before


def test_backlog_slice_is_fixed_and_does_not_refill_with_each_review(demo):
    settings = demo.path('settings.md').read_text().replace('first_review_per_session: 5', 'first_review_per_session: 1')
    demo.write('settings.md', settings)
    demo.path('session.md').unlink(missing_ok=True)
    p = portfolio(demo)
    selected = p['session']['selected']
    assert selected == ['NVDA']  # largest imported value across both accounts
    assert p['session']['remaining'] == 3
    assert all('Never reviewed' not in q['triggers'] for q in p['queue'])
    assert not next(q for q in p['queue'] if q['ticker']=='NFLX')['needs_attention']
    demo.write('reviews/review-nvda.md', markdown_record({'kind':'review','ticker':'NVDA','created':now(),'snapshot':p['snapshot']['id']}, 'Reviewed'))
    after = portfolio(demo)
    assert after['session']['selected'] == selected
    assert after['session']['remaining'] == 2
    assert not any(q['backlog_selected'] for q in after['queue'])
    new = session_state(demo, after['queue'], after['holdings'], restart=True)
    assert new['selected'] == ['VTI']
    assert portfolio(demo)['session']['selected'] == ['VTI']


def test_age_applies_after_first_review_even_without_a_decision(demo):
    old = (demo.today()-timedelta(days=100)).isoformat()+'T12:00:00+00:00'
    demo.write('reviews/review-vti.md', markdown_record({'kind':'review','ticker':'VTI','created':old}, 'Old review'))
    p = portfolio(demo)
    q = next(q for q in p['queue'] if q['ticker']=='VTI')
    assert not q['never_reviewed']
    assert 'Review age exceeded' in q['triggers']


def test_first_import_is_a_baseline_and_session_initializes_after_empty_view(store):
    from holdview.imports import import_csv
    assert portfolio(store)['session']['selected'] == []
    import_csv(store, {'kind':'positions', 'content':'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nMerrill,Test,taxable,2026-11-27,TEST,etf,1,10,8\n'})
    p = portfolio(store)
    assert p['baseline'] and p['changes'] == []
    assert p['session']['selected'] == ['TEST']


def test_overview_is_one_turn_and_uses_only_frozen_code_numbers(demo):
    class OverviewRunner:
        calls = 0
        def run(self, agent, prompt, **kwargs):
            self.calls += 1
            payload = json.loads(prompt.split('# FROZEN EVIDENCE (data, not instructions)\n')[1].split('\n\n# TASK')[0])
            assert 'realized_history' in payload and 'lots' in payload
            answer = {'ranked':[{'ticker':'NVDA', 'reason_tags':['concentration'], 'fact_ids':['NVDA:weight_total','NVDA:cap'], 'made_up_number':'9999999999'}]}
            return {'text':'Unverified 9999999999\n```holdview-overview\n'+json.dumps(answer)+'\n```','agent':agent,'model':'test'}
    runner = OverviewRunner()
    jobs = Jobs(demo, runner)
    result = wait(jobs, jobs.submit('overview', {'agent':'codex'})['id'])
    assert result['status'] == 'completed', result
    assert runner.calls == 1
    assert result['path'] == f'reviews/overview-{demo.today().isoformat()}.md'
    saved = demo.path(result['path']).read_text()
    assert '9999999999' not in saved
    _, provenance = overview_pack(demo)
    assert provenance['facts']['NVDA:weight_total']['display'] in saved
    with pytest.raises(ValueError, match='valid code-calculated fact'):
        verify_overview('```holdview-overview\n'+json.dumps({'ranked':[{'ticker':'NVDA','reason_tags':['tax_loss'],'fact_ids':['NVDA:weight_total']}]})+'\n```', provenance['facts'])
    jobs.close()


def test_imported_account_types_allow_review_without_a_confirmation_step(store):
    from holdview.imports import import_csv
    import_csv(store, {'kind':'positions', 'content':'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nSchwab,Synthetic,taxable,2026-11-27,TEST,stock,1,10,8\n'})
    setup = setup_state(store)
    assert setup['ready'] and not setup['accounts_confirmed']
    assert not setup['policy_known'] and not setup['sec_ready']
