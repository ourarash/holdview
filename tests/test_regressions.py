from datetime import datetime, timedelta, timezone
import json
import threading
from urllib.request import Request, urlopen

import pytest

from holdview.imports import SCHEMAS, import_csv
from holdview.market import adjusted_chart_rows, decision_scorecard, event_study, refresh_prices
from holdview.portfolio import portfolio, pretrade
from holdview.server import App, make_server
from holdview.store import csv_text, markdown_record


def import_position(store, broker, account, shares, price, as_of='2026-11-27'):
    row=dict(broker=broker,account=account,account_type='IRA',as_of=as_of,ticker='NVDA',asset_type='stock',shares=str(shares),price=str(price),cost_basis='100')
    return import_csv(store,{'kind':'positions','content':csv_text([row],SCHEMAS['positions'])})


def test_account_diffs_survive_other_broker_lots_transactions_and_unchanged_positions(store):
    import_position(store,'Merrill','M',10,100)
    import_position(store,'Schwab','S',20,100)
    import_position(store,'Merrill','M',15,110)
    import_position(store,'Schwab','S',25,110)
    before=portfolio(store)['changes']
    assert {c['account'] for c in before if c['kind']=='shares'}=={'M','S'}
    assert len([c for c in before if c['kind']=='price'])==2
    lot=dict(broker='Merrill',account='M',ticker='NVDA',lot_id='L',acquired='2020-01-01',shares='15',cost_basis='100')
    import_csv(store,{'kind':'lots','content':csv_text([lot],SCHEMAS['lots']),'metadata':{'as_of':'2026-11-27'}})
    txn=dict(broker='Merrill',account='M',date='2026-11-26',ticker='NVDA',action='buy',shares='5',price='110',amount='550',realized_gain='',transaction_id='T')
    import_csv(store,{'kind':'transactions','content':csv_text([txn],SCHEMAS['transactions']),'metadata':{'coverage_start':'2026-11-01','coverage_end':'2026-11-27'}})
    import_position(store,'Merrill','M',15,110,as_of='2026-11-28')
    assert sorted(portfolio(store)['changes'],key=lambda c:(c['account'],c['kind']))==sorted(before,key=lambda c:(c['account'],c['kind']))
    assert any('Price moved' in t for q in portfolio(store)['queue'] for t in q['triggers'])


def test_missing_newer_account_price_does_not_erase_known_quote(store):
    import_position(store,'Merrill','M',10,100,as_of='2026-11-26')
    import_position(store,'Schwab','S',20,'',as_of='2026-11-27')
    holding=portfolio(store)['holdings'][0]
    assert holding['price']==100
    assert holding['price_as_of']=='2026-11-26'
    assert not holding['value_complete']


def test_new_review_after_same_day_decision_remains_pending(demo):
    current=portfolio(demo)
    decision=demo.log_decision({'ticker':'NVDA','action':'hold','reason':'Morning decision','recheck':'2027-01-01'},current)
    later=(datetime.fromisoformat(decision['created'])+timedelta(seconds=1)).isoformat()
    demo.write('reviews/review-later.md',markdown_record({'kind':'review','ticker':'NVDA','created':later,'snapshot':current['snapshot']['id']},'New evidence'))
    assert next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')['status']=='awaiting_decision'


def test_pretrade_reports_single_stock_and_sector_concentration(demo):
    result=pretrade(demo,{'ticker':'NVDA','action':'sell','shares':'60','price':'148','broker':'Merrill','account':'Rollover IRA'})
    assert result['after_stock_weight'] < result['before_stock_weight']
    assert result['after_sector_weight']==100
    assert result['sector']=='Technology'
    assert result['within_sector_cap'] is False
    assert any('sector cap' in w for w in result['warnings'])


def test_split_adjusted_chart_and_event_window_preserve_raw_baselines(store):
    rows=[]
    for i in range(20):
        day=(datetime(2024,1,2)+timedelta(days=i)).date().isoformat()
        raw=1000 if i < 10 else 100
        rows.append(dict(date=day,open=str(raw),high=str(raw),low=str(raw),close=str(raw),volume='100',adjusted_close='100'))
    for ticker in ('NVDA','SPY'):
        store.put_rows(f'prices/{ticker}.csv',rows,SCHEMAS['prices'])
    chart, adjusted=adjusted_chart_rows(rows)
    assert adjusted and all(float(r['close'])==100 for r in chart)
    assert store.rows('prices/NVDA.csv')[0]['close']=='1000'
    result=event_study(store,'NVDA',[{'timestamp':'2024-01-02T08:00:00-05:00','source':'https://example.com/news'}])
    assert result['events'][0]['returns']['NVDA']['20']==pytest.approx(0)
    rows[0]['adjusted_close']=''
    assert adjusted_chart_rows(rows)[1] is False


def test_exit_scorecard_distinguishes_cash_and_spy_reinvestment(store):
    rows=[dict(date='2024-01-02',open='100',high='100',low='100',close='100',volume='100',adjusted_close='100'),
          dict(date='2024-04-02',open='50',high='50',low='50',close='50',volume='100',adjusted_close='50')]
    store.put_rows('prices/NVDA.csv',rows,SCHEMAS['prices'])
    spy=[{**rows[0]},{**rows[1],**{f:'105' for f in ('open','high','low','close','adjusted_close')}}]
    store.put_rows('prices/SPY.csv',spy,SCHEMAS['prices'])
    store.append('journal/decisions.csv',dict(id='D',ticker='NVDA',action='trim',date='2024-01-02',created='2024-01-02T00:00:00Z',price='100',price_as_of='2024-01-02',spy='100',spy_as_of='2024-01-02',reason='Exit',invalidation='',recheck='2024-04-02',trigger_kind='',trigger_value='',snapshot='',review='',provenance='{}'))
    store.append('journal/events.csv',dict(id='F',decision_id='D',type='fill',date='2024-01-02',created='2024-01-02T00:00:00Z',shares='100',price='100',account='Test',transaction_id=''))
    horizon=decision_scorecard(store)['records'][0]['horizons'][0]
    assert horizon['vs_doing_nothing']==pytest.approx(5000)
    assert horizon['vs_spy']==pytest.approx(-500)
    assert horizon['reinvest_spy_vs_holding']==pytest.approx(5500)


def test_ipv6_host_header_is_recognized(store):
    app=App(store)
    server=make_server(app,0)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        request=Request(f'http://127.0.0.1:{server.server_port}/api/health',headers={'Host':f'[::1]:{server.server_port}'})
        with urlopen(request) as response:assert json.load(response)['ok']
    finally:
        server.shutdown();server.server_close();app.jobs.close()


def test_missing_import_dates_have_actionable_errors(store):
    with pytest.raises(ValueError,match='positions as-of date'):
        import_position(store,'Merrill','M',10,100,as_of='')
    import_position(store,'Merrill','M',10,100)
    row=dict(broker='Merrill',account='M',ticker='NVDA',lot_id='L',acquired='2020-01-01',shares='10',cost_basis='100')
    with pytest.raises(ValueError,match='lots as-of date'):
        import_csv(store,{'kind':'lots','content':csv_text([row],SCHEMAS['lots'])})
    txn=dict(broker='Merrill',account='M',date='2026-11-26',ticker='NVDA',action='buy',shares='1',price='100',amount='100',realized_gain='',transaction_id='T')
    with pytest.raises(ValueError,match='coverage start'):
        import_csv(store,{'kind':'transactions','content':csv_text([txn],SCHEMAS['transactions'])})
    with pytest.raises(ValueError,match='coverage end'):
        import_csv(store,{'kind':'transactions','content':csv_text([txn],SCHEMAS['transactions']),'metadata':{'coverage_start':'2026-11-01'}})


def test_append_reads_only_the_header(store,monkeypatch):
    store.append('journal/test.csv',{'a,b':'one','c':'two'})
    monkeypatch.setattr(store,'rows',lambda _:pytest.fail('append must not load the whole CSV'))
    store.append('journal/test.csv',{'a,b':'three','c':'four'})
    assert 'three' in store.path('journal/test.csv').read_text()
