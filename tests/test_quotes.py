from datetime import datetime, timezone

import pytest

from holdview.market import prices_for_chart
from holdview.quotes import latest_quote, refresh_quote
from holdview.store import now


def test_latest_quote_reads_daily_history_once_for_price_previous_close_and_ranges(store, monkeypatch):
    store.put_rows('prices/TEST.csv', [dict(date='2026-11-27', close='100', high='105', low='95'),
                                     dict(date='2026-11-30', close='110', high='115', low='108')])
    original = store.rows
    reads = []
    def rows(path):
        reads.append(path)
        return original(path)
    monkeypatch.setattr(store, 'rows', rows)
    quote = latest_quote(store, 'TEST')
    assert quote['price'] == '110' and quote['previous_close'] == '100'
    assert quote['ranges']['day']['high'] == '115'
    assert reads.count('prices/TEST.csv') == 1


def test_chart_quote_uses_the_newest_trade_across_intervals_without_changing_daily_bars(store):
    store.put_rows('prices/TEST.csv',[dict(date='2026-11-30',close='17.52')])
    base='prices/cache/yahoo/1h/TEST'
    stamp=int(datetime.fromisoformat('2026-12-01T20:30:00+00:00').timestamp())
    store.put_rows(base+'.csv',[dict(date='2026-12-01T15:30:00-05:00',timestamp=str(stamp),close='19.045')])
    store.put_rows(base+'-source.csv',[dict(source='yahoo',quote_price='19.05',quote_timestamp=str(stamp+1803))])
    result=prices_for_chart(store,'TEST')
    assert result['rows'][-1]['close']=='17.52'
    assert result['quote']['price']=='19.05' and result['quote']['kind']=='Last trade'
    assert latest_quote(store,'TEST')==result['quote']


def test_single_quote_refresh_is_cached_and_does_not_replace_closed_history(store,monkeypatch):
    calls=[]
    store.put_rows('prices/TEST.csv',[dict(date='2026-11-30',close='17.52')])
    original=store.path('prices/TEST.csv').read_bytes()
    def fetch(url,headers):
        calls.append(url)
        return {'chart':{'result':[{'meta':dict(regularMarketPrice=19.05,regularMarketTime=1796158803,currency='USD')} ]}}
    monkeypatch.setattr('holdview.market.fetch_json',fetch)
    result=refresh_quote(store,'test')
    assert result['quote']['price']=='19.05' and not result['cached']
    assert refresh_quote(store,'TEST')['cached'] and len(calls)==1
    assert store.path('prices/TEST.csv').read_bytes()==original
    assert latest_quote(store,'TEST')['timestamp']=='2026-12-01T21:00:03+00:00'
    assert not store.path('prices/cache/active.csv').exists()


@pytest.mark.parametrize('price',[None,-1,float('nan')])
def test_bad_latest_quote_keeps_the_saved_value(store,monkeypatch,price):
    path='prices/quotes/TEST.csv'
    store.put_rows(path,[dict(source='yahoo',quote_price='19.05',quote_timestamp='1796158803',fetched='2020-01-01T00:00:00+00:00')])
    old=store.path(path).read_bytes()
    monkeypatch.setattr('holdview.market.fetch_json',lambda *args:{'chart':{'result':[{'meta':dict(regularMarketPrice=price,regularMarketTime=1796158803)}]}})
    with pytest.raises(ValueError,match='saved price was kept'):refresh_quote(store,'TEST')
    assert store.path(path).read_bytes()==old


def test_older_quote_refresh_cannot_displace_newer_chart_trade(store,monkeypatch):
    base='prices/cache/yahoo/1h/TEST'
    store.put_rows(base+'.csv',[dict(date='2026-12-01',close='19.05',timestamp='1796158803')])
    store.put_rows(base+'-source.csv',[dict(source='yahoo',quote_price='19.05',quote_timestamp='1796158803',fetched=now())])
    monkeypatch.setattr('holdview.market.fetch_json',lambda *args:{'chart':{'result':[{'meta':dict(regularMarketPrice=17.52,regularMarketTime=1796072403)}]}})
    assert refresh_quote(store,'TEST')['quote']['price']=='19.05'


def test_quote_carries_the_previous_daily_close_for_the_days_move(store):
    store.put_rows('prices/TEST.csv',[dict(date='2026-11-27',close='17.00'),dict(date='2026-11-30',close='17.52')])
    stamp=int(datetime.fromisoformat('2026-12-01T20:30:00+00:00').timestamp())
    store.put_rows('prices/quotes/TEST.csv',[dict(quote_price='19.05',quote_timestamp=str(stamp),source='yahoo')])
    q=latest_quote(store,'TEST')
    assert q['price']=='19.05' and q['previous_close']=='17.52' and q['previous_date']=='2026-11-30'
    # When the newest price is a daily close, the move is measured from the close before it.
    store.path('prices/quotes/TEST.csv').unlink()
    q=latest_quote(store,'TEST')
    assert q['as_of']=='2026-11-30' and q['previous_close']=='17.00'


def test_quote_carries_todays_range_and_the_52_week_high_and_low_with_dates(store):
    from datetime import date, timedelta
    start=date(2025,11,1)
    rows=[]
    for n in range(410):
        day=(start+timedelta(days=n)).isoformat()
        rows.append(dict(date=day,open='100',high=str(110+n%7),low=str(90-n%5),close='100',volume='1000'))
    rows[-200]['high']='150'  # The 52-week high, inside the last year.
    rows[5]['low']='10'       # Older than a year, so not the 52-week low.
    rows[-1].update(open='101',high='104',low='97',volume='3000')
    store.put_rows('prices/TEST.csv',rows)
    today=rows[-1]['date']
    stamp=int(datetime.fromisoformat(today+'T20:00:00+00:00').timestamp())
    # The live quote saw a higher high than the saved daily bar.
    store.put_rows('prices/quotes/TEST.csv',[dict(source='yahoo',quote_price='103',quote_timestamp=str(stamp),fetched=now(),day_high='105.5',day_low='97',day_volume='3500')])
    ranges=latest_quote(store,'TEST')['ranges']
    assert ranges['day']=={'date':today,'high':'105.5','low':'97','open':'101','volume':'3500'}
    assert ranges['avg_volume']=='1000'
    assert ranges['year']['high']=='150' and ranges['year']['high_date']==rows[-200]['date']
    assert ranges['year']['low']=='86' and not ranges['year']['partial']
