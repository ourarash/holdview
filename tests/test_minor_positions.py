from datetime import timedelta

from holdview.portfolio import portfolio


def _queue(store, ticker):
    return next(q for q in portfolio(store, raw=True)['queue'] if q['ticker'] == ticker)


def test_routine_events_on_minor_positions_stay_quiet_but_rule_breaches_still_flag(demo):
    day = demo.today().isoformat()
    # Keep the synthetic snapshot's UTC date aligned with this local trading day.
    demo.put_rows('snapshots/index.csv', [{**r, 'created': day + 'T12:00:00Z'} for r in demo.rows('snapshots/index.csv')])
    demo.put_rows('filings/events.csv', [{'ticker': 'NVDA', 'form': '8-K', 'date': day, 'accession': 'a-1',
                                          'url': 'https://example.com/8k', 'first_seen': day}])
    flagged = _queue(demo, 'NVDA')
    assert f'8-K filed {day}' in flagged['triggers'] and not flagged['minor_position']

    # Treat every position as minor: the filing becomes quiet context, not a flag.
    demo.write('settings.md', '---\nminor_position_pct: 101\nposition_cap_pct: 15\n---\n')
    quiet = _queue(demo, 'NVDA')
    assert quiet['minor_position']
    assert f'8-K filed {day}' not in quiet['triggers']
    assert f'8-K filed {day}' in quiet['quiet_triggers']
    assert not any(t.startswith('Above sector cap') for t in quiet['triggers'])
    # Position cap breaches are never quieted.
    if any(t == 'Above position cap' for t in flagged['triggers']):
        assert 'Above position cap' in quiet['triggers']


def test_watchlist_tickers_are_never_minor(demo):
    demo.write('settings.md', '---\nminor_position_pct: 101\n---\n')
    demo.put_rows('watchlist.csv', [{'ticker': 'NVDA', 'trigger_kind': '', 'trigger_value': '', 'added': 'x'}])
    assert not _queue(demo, 'NVDA')['minor_position']
