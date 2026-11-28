from holdview.weekly import WeeklyReviews, refresh_all, save_defaults, review_defaults
from holdview.workflows import Jobs
from test_workflows import RecordingRunner
import time


def test_refresh_all_reports_partial_failures_and_missing_sec_contact(demo, monkeypatch):
    monkeypatch.setattr('holdview.weekly.sec_contact_ready', lambda store: False)
    monkeypatch.setattr('holdview.weekly.refresh_many', lambda store: {'results':{'NVDA':{},'SPY':{'cached':True}},'errors':{'MSFT':'Provider unavailable'},'quotes':{}})
    result = refresh_all(demo)
    assert result['tickers']['NVDA']['prices'] == 'updated'
    assert result['tickers']['MSFT']['prices'] == 'error'
    assert result['tickers']['SPY']['prices'] == 'cached'
    assert 'SEC contact' in result['tickers']['NVDA']['filings']


def test_bounded_weekly_reviews_finish_separately_and_remember_reviewers(demo):
    save_defaults(demo, {'agent':'codex','roles':{'bull':'codex','bear':'codex','risk':'codex'},'question':'do not remember this'})
    assert 'question' not in review_defaults(demo)
    jobs = Jobs(demo, RecordingRunner()); batches = WeeklyReviews(demo, jobs)
    run = batches.start({'tickers':['NVDA','MSFT']})
    for _ in range(200):
        result = batches.list()[0]
        if result['status'] == 'completed': break
        time.sleep(.02)
    assert result['status'] == 'completed'
    assert all(item['status'] == 'completed' and item['path'] for item in result['items'])
    assert len([r for r in demo.records('reviews') if r['kind']=='review']) == 2
    assert WeeklyReviews(demo, jobs).list()[0]['status'] == 'completed'
    jobs.close()
