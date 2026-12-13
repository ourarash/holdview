from datetime import datetime, timezone

import pytest

from holdview import market


def chart_payload():
    stamps=[int(datetime(2024,1,d,23,30,tzinfo=timezone.utc).timestamp()) for d in (2,3,4)]
    return {'chart':{'error':None,'result':[{'meta':{'symbol':'NVDA','exchangeTimezoneName':'Asia/Tokyo','currency':'USD'},'timestamp':stamps,'indicators':{'quote':[{'open':[100,None,110],'high':[102,None,113],'low':[99,None,109],'close':[101,None,112],'volume':[1000,None,1200]}],'adjclose':[{'adjclose':[50.5,None,None]}]}}]}}


def test_yahoo_without_keys_normalizes_exchange_days_and_keeps_missing_adjustments_unknown(store,monkeypatch):
    calls=[]
    def fetch(url,headers):calls.append((url,headers));return chart_payload()
    monkeypatch.setattr(market,'fetch_json',fetch)
    market.refresh_prices(store,' nvda ','yahoo',use_cache=True)
    rows=store.rows('prices/cache/yahoo/NVDA.csv')
    assert len(rows)==2
    assert rows[0]['date']=='2024-01-03'  # Exchange date, not UTC date.
    assert float(rows[0]['close'])==101
    assert rows[0]['adjusted_close']=='50.5'
    assert rows[1]['adjusted_close']==''
    assert 'range=5y' in calls[0][0] and 'NVDA?' in calls[0][0]
    assert calls[0][1]['User-Agent']
    assert store.rows('prices/cache/yahoo/NVDA-source.csv')[0]['currency']=='USD'
    assert market.refresh_prices(store,'NVDA','yahoo',use_cache=True)['cached']
    assert len(calls)==1
    market.refresh_prices(store,'NVDA','yahoo')
    assert len(calls)==2
    assert market.refresh_prices(store,'NVDA','yahoo',use_cache=True)['cached']
    assert len(calls)==2
    assert not store.rows('snapshots/index.csv')
    assert not list(store.path('exports').glob('*.csv'))
    assert not store.path('prices/NVDA.csv').exists()


def test_yahoo_errors_preserve_cached_prices_and_report_unknown_symbols(store,monkeypatch):
    monkeypatch.setattr(market,'fetch_json',lambda *args:chart_payload())
    market.refresh_prices(store,'NVDA','yahoo')
    before=store.path('prices/cache/yahoo/NVDA.csv').read_bytes()
    monkeypatch.setattr(market,'fetch_json',lambda *args:{'chart':{'error':{'description':'No such ticker'},'result':None}})
    with pytest.raises(ValueError,match='No such ticker'):market.refresh_prices(store,'NVDA','yahoo')
    assert store.path('prices/cache/yahoo/NVDA.csv').read_bytes()==before
    with pytest.raises(ValueError,match='Invalid ticker'):market.refresh_prices(store,'../NVDA','yahoo')


def test_yahoo_replaces_old_adjustment_history_instead_of_mixing_revisions(store,monkeypatch):
    monkeypatch.setattr(market,'fetch_json',lambda *args:chart_payload())
    market.refresh_prices(store,'NVDA','yahoo')
    old=store.rows('prices/cache/yahoo/NVDA.csv')
    store.put_rows('prices/cache/yahoo/NVDA.csv',[{**old[0],'date':'2000-01-01'},*old])
    payload=chart_payload();payload['chart']['result'][0]['indicators']['quote'][0]['close'][0]=100.5
    monkeypatch.setattr(market,'fetch_json',lambda *args:payload)
    market.refresh_prices(store,'NVDA','yahoo')
    assert len(store.rows('prices/cache/yahoo/NVDA.csv'))==2


def test_yahoo_reconstructs_nominal_prices_for_pre_split_execution_baselines(store,monkeypatch):
    payload=chart_payload();result=payload['chart']['result'][0]
    result['events']={'splits':{'split':{'date':result['timestamp'][2],'numerator':10,'denominator':1}}}
    result['indicators']['adjclose'][0]['adjclose']=[101,None,112]
    monkeypatch.setattr(market,'fetch_json',lambda *args:payload)
    market.refresh_prices(store,'NVDA','yahoo')
    rows=store.rows('prices/cache/yahoo/NVDA.csv')
    assert float(rows[0]['open'])==1000
    assert float(rows[0]['close'])==1010
    assert float(rows[1]['close'])==112
    plotted,adjusted=market.adjusted_chart_rows(rows)
    assert adjusted and float(plotted[0]['open'])==pytest.approx(100)
    assert store.rows('prices/cache/yahoo/NVDA-source.csv')[0]['ohlc_basis']=='nominal-v1'


@pytest.mark.parametrize('interval,period',[('1m','5d'),('5m','1mo'),('15m','1mo'),('1h','1y')])
def test_intraday_preserves_timestamps_and_never_overwrites_daily_prices(store,monkeypatch,interval,period):
    payload=chart_payload();result=payload['chart']['result'][0]
    stamps=[int(datetime(2024,1,2,h,30,tzinfo=timezone.utc).timestamp()) for h in (14,15,16)]
    result['timestamp']=stamps;result['meta']['exchangeTimezoneName']='America/New_York'
    result['indicators']={'quote':[{'open':[100,101,102],'high':[102,103,104],'low':[99,100,101],'close':[101,102,103],'volume':[1000,1100,1200]}]}
    calls=[]
    def fetch(url,headers):calls.append(url);return payload
    monkeypatch.setattr(market,'fetch_json',fetch)
    store.write('prices/NVDA.csv','Daily baseline must stay intact\n')
    store.write('prices/NVDA-source.csv','Daily metadata must stay intact\n')
    market.refresh_prices(store,'NVDA','yahoo',interval=interval,use_cache=True)
    data=market.prices_for_chart(store,'NVDA','yahoo',interval)
    assert len(data['rows'])==3
    assert [int(r['timestamp']) for r in data['rows']]==stamps
    assert data['rows'][0]['date']=='2024-01-02T09:30:00-05:00'
    assert f'interval={interval}' in calls[0] and f'range={period}' in calls[0]
    assert data['source'][0]['interval']==interval
    assert data['rows'][0]['adjusted_close']==''
    assert market.refresh_prices(store,'NVDA','yahoo',interval=interval,use_cache=True)['cached']
    assert len(calls)==1
    assert store.path('prices/NVDA.csv').read_text()=='Daily baseline must stay intact\n'
    assert store.path('prices/NVDA-source.csv').read_text()=='Daily metadata must stay intact\n'


def test_weekly_monthly_aggregate_adjusted_daily_ohlcv_without_split_cliffs(store):
    from holdview.imports import import_csv,SCHEMAS
    from holdview.store import csv_text
    rows=[dict(date='2024-01-29',open='1000',high='1100',low='900',close='1000',volume='100',adjusted_close='100'),
          dict(date='2024-01-30',open='100',high='120',low='95',close='110',volume='200',adjusted_close='110'),
          dict(date='2024-02-01',open='110',high='115',low='105',close='112',volume='300',adjusted_close='112')]
    import_csv(store,{'kind':'prices','ticker':'NVDA','source':'yahoo','content':csv_text(rows,SCHEMAS['prices'])})
    original=store.path('prices/cache/yahoo/NVDA.csv').read_bytes()
    weekly=market.prices_for_chart(store,'NVDA','yahoo','1wk')
    assert len(weekly['rows'])==1
    bar=weekly['rows'][0]
    assert [float(bar[k]) for k in ('open','high','low','close','volume')]==[100,120,90,112,600]
    monthly=market.prices_for_chart(store,'NVDA','yahoo','1mo')
    assert len(monthly['rows'])==2
    assert float(monthly['rows'][0]['close'])==110
    assert float(monthly['rows'][0]['volume'])==300
    assert store.path('prices/cache/yahoo/NVDA.csv').read_bytes()==original
    with pytest.raises(ValueError,match='supported candle interval'):market.price_cache_base('NVDA','yahoo','bogus')
    with pytest.raises(ValueError,match='use Yahoo Finance'):market.price_cache_base('NVDA','tiingo','1h')


def test_latest_live_quote_updates_hourly_candle_without_extra_closing_bar(monkeypatch):
    payload=chart_payload();result=payload['chart']['result'][0]
    start=int(datetime(2024,1,2,14,30,tzinfo=timezone.utc).timestamp())
    result['timestamp']=[start,start+900,start+3600]
    result['meta']['currentTradingPeriod']={'regular':{'start':start,'end':start+3600}}
    result['indicators']={'quote':[{'open':[100,101,102],'high':[102,103,104],'low':[99,100,101],'close':[101,102,103],'volume':[1000,0,0]}]}
    monkeypatch.setattr(market,'fetch_json',lambda *args:payload)
    rows,_=market.yahoo_prices('NVDA','1h')
    assert len(rows)==1
    assert int(rows[0]['timestamp'])==start
    assert [float(rows[0][f]) for f in ('open','high','low','close','volume')]==[100,103,99,102,1000]


def test_yahoo_live_daily_bar_outside_its_range_does_not_fail_refresh(store,monkeypatch):
    # Right after the open Yahoo can report today's last price above the live bar's high.
    payload=chart_payload();result=payload['chart']['result'][0]
    result['meta'].update(exchangeTimezoneName='America/New_York',regularMarketPrice=115,regularMarketTime=result['timestamp'][2])
    live_start=result['timestamp'][2]
    result['meta']['currentTradingPeriod']={'regular':{'start':live_start,'end':live_start+23400}}
    quote=result['indicators']['quote'][0]
    quote['close'][2]=115  # Above the live bar's reported high of 113.
    monkeypatch.setattr(market,'fetch_json',lambda *args:payload)
    market.refresh_prices(store,'NVDA','yahoo')
    rows=store.rows('prices/cache/yahoo/NVDA.csv')
    assert float(rows[-1]['close'])==115 and float(rows[-1]['high'])==115 and float(rows[-1]['low'])==109
    assert store.rows('prices/cache/yahoo/NVDA-source.csv')[0]['quote_price']=='115'


def test_yahoo_inconsistent_closed_bar_still_fails_validation(store,monkeypatch):
    payload=chart_payload();result=payload['chart']['result'][0]
    result['meta']['exchangeTimezoneName']='America/New_York'
    live_start=result['timestamp'][2]
    result['meta']['currentTradingPeriod']={'regular':{'start':live_start,'end':live_start+23400}}
    result['indicators']['quote'][0]['close'][0]=105  # Closed bar above its own high.
    monkeypatch.setattr(market,'fetch_json',lambda *args:payload)
    with pytest.raises(ValueError,match='OHLC prices are inconsistent'):
        market.refresh_prices(store,'NVDA','yahoo')
