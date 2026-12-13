from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import threading

import pytest

from holdview.daily_refresh import DailyRefresh


def eligible(store):
    store.put_rows('watchlist.csv', [{'ticker':'TEST'}])
    return store


def checked(**fields):
    return {'tickers':{'TEST':{'prices':'updated','filings':'updated',**fields}},'results':{},'errors':{}}


def test_one_daily_attempt_survives_tabs_reload_and_restart_but_manual_can_retry(store,monkeypatch):
    eligible(store); day=[date(2026,11,30)]; calls=[]
    monkeypatch.setattr(store,'today',lambda:day[0])
    def work(store,progress):
        calls.append(1); progress('filings','Checking TEST'); return checked()
    service=DailyRefresh(store,work)
    first=service.start(); assert service.done.wait(3)
    assert service.status()['status']=='complete'
    assert service.start()['id']==first['id']
    reopened=DailyRefresh(store,work)
    assert reopened.start()['id']==first['id'] and len(calls)==1
    day[0]=date(2026,12,1)
    second=reopened.start(); assert reopened.done.wait(3)
    assert second['id']!=first['id'] and len(calls)==2
    assert reopened.status()['timezone']=='America/Los_Angeles'
    reopened.start(force=True); assert reopened.done.wait(3)
    assert len(calls)==3


def test_concurrent_start_and_explicit_workflow_share_one_nonblocking_job(store,monkeypatch):
    eligible(store); entered=threading.Event(); finish=threading.Event(); calls=[]
    def work(store,progress):
        calls.append(1); entered.set(); assert finish.wait(3); return checked()
    service=DailyRefresh(store,work)
    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses=list(pool.map(lambda _:service.start(),range(8)))
        assert entered.wait(1)
        assert len({s['id'] for s in statuses})==1 and len(calls)==1
        assert service.status()['status']=='running'
        joined=threading.Event(); original=service.start
        def start(*,force=False):
            result=original(force=force)
            if force:joined.set()
            return result
        monkeypatch.setattr(service,'start',start)
        explicit=pool.submit(service.run_sync)
        assert joined.wait(1)
        finish.set()
        assert explicit.result(timeout=3)==checked()
    assert len(calls)==1


def test_failed_or_partial_attempts_keep_saved_data_and_do_not_retry_on_every_open(store):
    eligible(store); store.write('prices/TEST.csv','date,close\n2026-11-27,12.34\n')
    previous=store.path('prices/TEST.csv').read_bytes()
    attempts=[]
    def work(store,progress):
        attempts.append(1)
        if len(attempts)==1: return checked(price_error='Provider unavailable',prices='error')
        raise ValueError('Offline')
    service=DailyRefresh(store,work)
    service.start(); assert service.done.wait(3)
    assert service.status()['status']=='partial'
    assert service.status()['summary']['tickers_with_errors']==1
    assert service.status()['stage']=='Finished checking prices and filings · 1 price not updated (TEST)'
    for _ in range(3):service.start()
    assert len(attempts)==1
    service.start(force=True); assert service.done.wait(3)
    assert service.status()['status']=='failed' and service.status()['stage']=='Offline'
    assert store.path('prices/TEST.csv').read_bytes()==previous
    assert DailyRefresh(store,work).start()['status']=='failed'


def test_missing_sec_contact_is_visible_and_interrupted_attempt_needs_explicit_retry(store):
    eligible(store)
    service=DailyRefresh(store,lambda store,progress:checked(filings='skipped: set SEC contact to fetch filings and sectors'))
    service.start(); assert service.done.wait(3)
    assert service.status()['status']=='complete' and service.status()['summary']['sec_contact_needed']
    value=service.status();value['status']='running'
    store.write('research/refresh-status.json',json.dumps(value))
    restarted=DailyRefresh(store,lambda store,progress:checked())
    assert restarted.start()['status']=='interrupted'
    restarted.start(force=True);assert restarted.done.wait(3)
    assert restarted.status()['status']=='complete'


def test_demo_and_empty_workspaces_do_not_make_automatic_network_requests(store):
    def forbidden(*args,**kwargs):pytest.fail('Automatic network work was not expected')
    service=DailyRefresh(store,forbidden)
    assert service.start()['status']=='disabled'
    eligible(store);store.write('DEMO.md','Demo workspace')
    assert service.start()['status']=='disabled'
    assert not store.path('research/refresh-status.json').exists()


def test_tracked_predictions_do_not_make_cash_balances_market_tickers(demo,monkeypatch):
    from holdview.weekly import refresh_all
    requested=[]
    monkeypatch.setattr('holdview.claims.store.claims',lambda store:[{'ticker':'NVDA','benchmark':'SPY'}])
    monkeypatch.setattr('holdview.claims.scoring.score_all',lambda *args,**kwargs:None)
    monkeypatch.setattr('holdview.weekly.portfolio',lambda *args,**kwargs:{'holdings':[{'ticker':'NVDA','asset_type':'stock'},{'ticker':'CASH','asset_type':'cash'}],'queue':[]})
    monkeypatch.setattr('holdview.weekly.refresh_many',lambda store,tickers:requested.extend(tickers) or {'results':{},'errors':{}})
    monkeypatch.setattr('holdview.following.service.refresh',lambda *args,**kwargs:{})
    refresh_all(demo)
    assert set(requested)=={'NVDA','SPY',*(r['ticker'] for r in demo.rows('watchlist.csv'))}


@pytest.mark.parametrize('tracking',[False,True])
def test_inactive_import_identifier_is_a_named_skip_not_a_failed_quote(demo,monkeypatch,tracking):
    from holdview.weekly import refresh_all
    snapshot=demo.snapshot();positions=snapshot['positions']
    positions.append({**positions[0],'ticker':'33813J106','active_ticker':'false','description':'FISKER INC','cusip':'33813J106','asset_type':'stock'})
    path=f'snapshots/{snapshot["id"]}-positions.csv'
    demo.put_rows(path,positions,list(dict.fromkeys(k for row in positions for k in row)))
    original=demo.path(path).read_bytes();requested=[]
    monkeypatch.setattr('holdview.weekly.portfolio',lambda *args,**kwargs:{'holdings':positions,'queue':[]})
    monkeypatch.setattr('holdview.weekly.sec_contact_ready',lambda store:False)
    monkeypatch.setattr('holdview.claims.store.claims',lambda store:[{'ticker':'NVDA','benchmark':'SPY'}] if tracking else [])
    monkeypatch.setattr('holdview.claims.scoring.score_all',lambda *args,**kwargs:None)
    monkeypatch.setattr('holdview.following.service.refresh',lambda *args,**kwargs:{})
    def fetch(store,ticker,*args,**kwargs):
        requested.append(ticker);return {'rows':1}
    monkeypatch.setattr('holdview.market.refresh_prices',fetch)
    service=DailyRefresh(demo,refresh_all)
    service.start(force=True);assert service.done.wait(3)
    result=service.status()
    assert '33813J106' not in requested
    assert result['status']=='complete'
    assert result['summary']['prices_skipped']==1 and result['summary']['tickers_with_errors']==0
    assert result['summary']['sec_contact_needed']
    assert result['tickers']['33813J106']['name']=='FISKER INC'
    assert result['tickers']['33813J106']['prices']=='skipped'
    assert demo.path(path).read_bytes()==original
