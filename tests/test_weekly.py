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


def test_brief_preferences_survive_restart_without_changing_review_defaults(demo):
    from holdview.server import App
    from test_workflows import wait
    app=App(demo,RecordingRunner())
    before=app.state()['review_defaults']
    options={'kind':'brief','ticker':'MSFT','agent':'codex','model':'chosen-brief-model','effort':'high','web':False,'question':'Do not remember this question'}
    job=app.post('/api/jobs',dict(options))
    assert wait(app.jobs,job['id'])['status']=='completed'
    expected={k:options[k] for k in ('agent','model','effort','web')}
    assert app.state()['brief_defaults']==expected
    assert app.state()['review_defaults']==before
    app.jobs.close()
    reopened=App(demo,RecordingRunner())
    assert reopened.state()['brief_defaults']==expected
    assert reopened.state()['review_defaults']==before
    reopened.jobs.close()


def test_refresh_all_skips_sec_filings_for_funds_classified_after_import(demo, monkeypatch):
    # Broker exports can leave an ETF 'unclassified'; asset-types.csv then holds its confirmed type.
    demo.put_rows('asset-types.csv', [{'ticker':'MSFT','asset_type':'etf','source':'test','as_of':'2026-11-28'}])
    looked_up = []
    monkeypatch.setattr('holdview.weekly.sec_contact_ready', lambda store: True)
    monkeypatch.setattr('holdview.weekly.refresh_many', lambda store: {'results':{'NVDA':{},'MSFT':{}},'errors':{},'quotes':{}})
    def filings(store, ticker, **kwargs):
        looked_up.append(ticker); return {'filings':1,'sector':'Technology'}
    monkeypatch.setattr('holdview.weekly.refresh_filings', filings)
    result = refresh_all(demo)
    assert result['tickers']['MSFT']['filings'] == 'skipped: ETF/fund'
    assert looked_up == ['NVDA']


def test_a_weekly_batch_with_a_failed_review_is_not_called_complete(demo):
    class FailingRunner(RecordingRunner):
        def run(self, agent, prompt, **kwargs):
            raise ValueError('Reviewer unavailable')
    jobs = Jobs(demo, FailingRunner()); batches = WeeklyReviews(demo, jobs)
    batches.start({'tickers':['NVDA','MSFT']})
    for _ in range(300):
        result = batches.list()[0]
        if result['status'] not in {'queued', 'running'}: break
        time.sleep(.02)
    assert result['status'] == 'partial'
    assert {i['status'] for i in result['items']} == {'failed'}
    jobs.close()


def test_holdings_of_an_interrupted_weekly_batch_do_not_stay_running(demo):
    from holdview.store import markdown_record
    demo.write('reviews/batch-old.md', markdown_record({'id':'old','kind':'weekly_batch','created':'2026-12-01T00:00:00+00:00','status':'running',
        'items':[{'ticker':'NVDA','status':'completed'},{'ticker':'MSFT','status':'running'},{'ticker':'AAPL','status':'queued'}]}, '# Weekly'))
    jobs = Jobs(demo, RecordingRunner())
    [run] = [r for r in WeeklyReviews(demo, jobs).list() if r['id'] == 'old']
    assert run['status'] == 'interrupted'
    assert [i['status'] for i in run['items']] == ['completed', 'interrupted', 'interrupted']
    jobs.close()
