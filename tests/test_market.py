from datetime import date,timedelta

import pytest

from holdview.market import event_study, portfolio_what_if, decision_scorecard
from holdview.store import csv_text
from holdview.imports import SCHEMAS, import_csv
from holdview.portfolio import portfolio


def test_event_timestamps_use_first_open_after_news_and_actual_trading_days(demo):
    prices=demo.rows('prices/NVDA.csv')
    day=prices[-50]['date']
    pre=event_study(demo,'NVDA',[{'timestamp':day+'T08:00:00-05:00','source':'https://example.com/news'}])
    during=event_study(demo,'NVDA',[{'timestamp':day+'T10:00:00-05:00','source':'https://example.com/news'}])
    assert pre['events'][0]['entry']==day
    assert during['events'][0]['entry']>day
    expected=(float(prices[-50]['close'])/float(prices[-50]['open'])-1)*100
    assert pre['summary']['NVDA']['1']['median']==pytest.approx(expected)
    assert 'Too few' in pre['warning']
    with pytest.raises(ValueError,match='timezone-aware'):
        event_study(demo,'NVDA',[{'timestamp':day+'T08:00:00','source':'https://example.com/news'}])


def test_what_if_refuses_to_show_partial_portfolio_return_as_complete(demo):
    prices=demo.rows('prices/NVDA.csv')
    result=portfolio_what_if(demo,prices[0]['date'],prices[-1]['date'])
    assert result['return_pct'] is not None
    assert 'bias' in result['warning']
    demo.path('prices/MSFT.csv').unlink()
    result=portfolio_what_if(demo,prices[0]['date'],prices[-1]['date'])
    assert result['return_pct'] is None
    assert result['missing']==['MSFT']


def test_scorecard_defers_unexecuted_decisions_and_uses_total_return(demo):
    p=portfolio(demo)
    entry=demo.log_decision({'ticker':'NVDA','action':'trim','reason':'Reduce risk','recheck':(demo.today()+timedelta(days=30)).isoformat()},p)
    score=decision_scorecard(demo)
    assert 'no execution' in score['records'][0]['status']
    hold=demo.log_decision({'ticker':'NVDA','action':'hold','reason':'Reaffirm','recheck':(demo.today()+timedelta(days=30)).isoformat()},p)
    score=decision_scorecard(demo)
    assert all(h['status']=='Not due yet' for h in score['records'][0]['horizons'])


def test_scorecard_handles_dividends_splits_and_execution_direction(store):
    from holdview.store import markdown_record
    from holdview.market import decision_scorecard
    # A price halving with a split should not appear as a 50% loss.
    prices=[{'date':'2024-01-02','open':'100','high':'101','low':'99','close':'100','volume':'100','adjusted_close':'50'},
            {'date':'2024-04-02','open':'55','high':'56','low':'54','close':'55','volume':'200','adjusted_close':'55'}]
    for ticker in ('TEST','SPY'):
        store.put_rows(f'prices/{ticker}.csv',prices,SCHEMAS['prices'])
    store.append('journal/decisions.csv',{'id':'hold1','ticker':'TEST','action':'hold','date':'2024-01-02','created':'2024-01-02T00:00:00Z','price':'100','price_as_of':'2024-01-02','spy':'100','spy_as_of':'2024-01-02','reason':'Review','invalidation':'','recheck':'2024-04-02','trigger_kind':'','trigger_value':'','snapshot':'','review':'','provenance':'{}'})
    result=decision_scorecard(store)['records'][0]['horizons'][0]
    assert result['ticker_return_pct']==pytest.approx(10)
    assert result['vs_doing_nothing']==0
    assert result['vs_spy']==pytest.approx(0)


def test_price_sources_do_not_mix_cached_history(store):
    rows=[{'date':'2026-01-02','open':'100','high':'101','low':'99','close':'100','volume':'1000','adjusted_close':'100'}]
    import_csv(store,{'kind':'prices','ticker':'TEST','content':csv_text(rows,SCHEMAS['prices']),'source':'tiingo'})
    rows[0]['close']='100.5'
    import_csv(store,{'kind':'prices','ticker':'TEST','content':csv_text(rows,SCHEMAS['prices']),'source':'fmp'})
    assert store.rows('prices/cache/tiingo/TEST.csv')[0]['close']=='100'
    assert store.rows('prices/cache/fmp/TEST.csv')[0]['close']=='100.5'
