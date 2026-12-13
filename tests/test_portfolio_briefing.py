import json
import time

from holdview.portfolio_briefing import compact_portfolio_pack, home_radar, unpack, verify
from holdview.store import digest
from holdview.workflows import Jobs


class BriefingRunner:
    def run(self, agent, prompt, **kwargs):
        return {
            'text': (
                '## Portfolio summary\n\n'
                'Concentration sits in NVDA while several small positions remain under 1.5%.\n\n'
                '```holdview-portfolio-briefing\n'
                + json.dumps({
                    'title': 'Concentrated in semis with cash reserve low',
                    'summary': 'Top stock exceeds cap while tail positions crowd tracking.',
                    'healthy': 'Core winners are compounding in tax-advantaged accounts.',
                    'risk': 'Largest position exceeds cap; check cash buffer before adding.',
                    'sequencing': 'Harvest eligible long-term losses before trimming winners.',
                    'priorities': [
                        {'ticker': 'NVDA', 'reason': 'Largest position', 'hint': 'Trim above cap'},
                        {'ticker': 'FAKE', 'reason': 'Hallucinated ticker', 'hint': 'Ignore'},
                    ],
                })
                + '\n```\n'
            ),
            'agent': agent,
            'model': 'test-model',
            'thread_id': 'briefing-thread',
        }


def _wait(jobs, ident):
    for _ in range(200):
        job = jobs.get(ident)
        if job['status'] not in {'running', 'queued'}:
            return job
        time.sleep(0.01)
    raise AssertionError('Job did not finish')


def test_home_radar_and_compact_pack(demo):
    news_path = demo.root / 'research' / 'news' / 'NVDA.json'
    news_path.parent.mkdir(parents=True, exist_ok=True)
    news_path.write_text(json.dumps([{'title': 'NVDA launches chip', 'published': '2026-10-01', 'url': 'https://example.com'}]))

    radar = home_radar(demo)
    assert len(radar['risk_checks']) == 3
    assert {r['id'] for r in radar['risk_checks']} == {'largest', 'sector', 'cash'}
    assert 'count' in radar['tail'] and 'top5_weight_pct' in radar['tail']
    assert any(item['ticker'] == 'NVDA' and item['kind'] == 'News' for item in radar['feed'])

    pack_json, prov = compact_portfolio_pack(demo)
    pack = json.loads(pack_json)
    assert 'top_positions' in pack and len(pack['top_positions']) <= 15
    assert 'radar' in pack and 'policy_status' in pack
    assert 'NVDA' in prov['tickers']
    assert prov['policy_hash'] == digest(pack['policy'])


def test_portfolio_briefing_workflow_and_restore(demo):
    runner = BriefingRunner()
    jobs = Jobs(demo, runner)
    try:
        started = jobs.submit('portfolio_briefing', {'agent': 'codex', 'question': 'Focus on concentration'})
        result = _wait(jobs, started['id'])
        assert result['status'] == 'completed', result
        briefing = result['portfolio_briefing']
        assert briefing['title'] == 'Concentrated in semis with cash reserve low'
        tickers = [p['ticker'] for p in briefing['priorities']]
        assert 'NVDA' in tickers
        assert 'FAKE' not in tickers
        assert demo.path(result['path']).exists()
    finally:
        jobs.close()

    reopened = Jobs(demo, BriefingRunner())
    try:
        restored = reopened.get(started['id'])
        assert restored['status'] == 'completed'
        assert restored['portfolio_briefing']['priorities'][0]['ticker'] == 'NVDA'
    finally:
        reopened.close()


def test_unpack_and_verify_handles_invalid_json():
    body, parsed, note = unpack('Plain markdown without fenced block')
    assert parsed is None and note is None
    assert 'Plain markdown' in body
    assert verify(None, {'NVDA'}) is None


def test_home_radar_reports_largest_single_stock(demo):
    from holdview.portfolio import portfolio
    raw = portfolio(demo, raw=True)
    stocks = [h for h in raw['holdings'] if h['asset_type'] == 'stock' and h['value'] is not None]
    expected = max(stocks, key=lambda h: h['value'])
    check = next(r for r in home_radar(demo, raw)['risk_checks'] if r['id'] == 'largest')
    assert check['ticker'] == expected['ticker']
    assert check['detail'].startswith(f"{expected['ticker']} {float(expected['weight_total']):.1f}%")
    cap = float(raw['settings']['position_cap_pct'])
    assert check['status'] == ('warn' if float(expected['weight_total']) > cap else 'ok')


def test_day_moves_use_only_the_latest_session_and_list_stale_quotes():
    from holdview.portfolio_briefing import _day_moves
    holdings = [
        {'ticker': 'AAA', 'value': '100', 'quote': {'price': '11', 'previous_close': '10', 'as_of': '2026-12-10'}},
        {'ticker': 'BBB', 'value': '50', 'quote': {'price': '20', 'previous_close': '25', 'as_of': '2026-12-07'}},
        {'ticker': 'CCC', 'value': '0', 'quote': {}},
    ]
    day = _day_moves(holdings)
    assert day['as_of'] == '2026-12-10'
    assert set(day['moves']) == {'AAA'}
    assert abs(day['moves']['AAA']['change'] - 1) < 1e-9 and abs(day['moves']['AAA']['change_pct'] - 10) < 1e-9
    assert day['stale'] == ['BBB']  # Dec 7's move must not count as today's.


def test_no_trades_confirmation_applies_only_to_the_current_snapshot(demo):
    from holdview.portfolio_briefing import confirm_positions, positions_confirmed
    assert positions_confirmed(demo) is None
    saved = confirm_positions(demo)
    assert positions_confirmed(demo) == demo.today().isoformat() == saved['confirmed_on']
    demo.write('snapshots/confirmed.json', json.dumps({'snapshot': 'an-older-import', 'confirmed_on': '2026-01-01'}))
    assert positions_confirmed(demo) is None
