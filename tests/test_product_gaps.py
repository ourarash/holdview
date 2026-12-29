import json
import time
from datetime import timedelta

import pytest

from holdview.imports import SCHEMAS, import_csv
from holdview.market import refresh_many, refresh_prices
from holdview.portfolio import portfolio
from holdview.quotes import latest_quote
from holdview.search import search_workspace
from holdview.server import App
from holdview.store import csv_text, markdown_record, now
from holdview.technicals import chart_context, indicators, periods
from holdview.workflows import Jobs


def test_refreshed_quotes_revalue_portfolio_and_journal_without_changing_snapshots(demo, monkeypatch):
    snapshot=demo.path('snapshots/'+demo.snapshot()['id']+'-positions.csv').read_bytes()
    today=demo.today().isoformat()
    row=dict(date=today,open='296',high='300',low='290',close='296',volume='1000',adjusted_close='296')
    monkeypatch.setattr('holdview.market.yahoo_prices',lambda *args:([row],{'interval':'1d','ohlc_basis':'nominal-v1'}))
    before=portfolio(demo)
    refresh_prices(demo,'NVDA','yahoo')
    current=portfolio(demo); holding=next(h for h in current['holdings'] if h['ticker']=='NVDA')
    assert holding['price']==296
    assert holding['value']==160*296
    assert current['total']==before['total']+160*148
    decision=demo.log_decision(dict(ticker='NVDA',action='hold',reason='Reaffirmed',recheck=today),current)
    assert float(decision['price'])==296 and decision['price_as_of']==today
    demo.put_rows('prices/NFLX.csv',[row])
    entry=demo.log_decision(dict(ticker='NFLX',action='watch',reason='Research',recheck=today),portfolio(demo))
    assert float(entry['price'])==296 and entry['price_as_of']==today
    assert demo.path('snapshots/'+demo.snapshot()['id']+'-positions.csv').read_bytes()==snapshot


def test_quote_keeps_real_trade_timestamp_and_prefers_newer_import(store):
    store.put_rows('prices/NVDA.csv',[dict(date='2026-11-27',close='150')])
    store.put_rows('prices/NVDA-source.csv',[dict(source='yahoo',quote_price='151',quote_timestamp='1795802400',regular_start='1795790000',regular_end='1795802400')])
    quote=latest_quote(store,'NVDA')
    assert quote['price']=='151' and quote['kind']=='Last trade' and quote['timestamp']
    assert latest_quote(store,'NVDA',dict(price='152',as_of='2026-11-28'))['price']=='152'


def test_new_event_reopens_decided_queue_and_new_decision_acknowledges_it(demo):
    future=(demo.today()+timedelta(days=90)).isoformat()
    demo.write('reviews/review-NVDA-test.md',markdown_record(dict(kind='review',ticker='NVDA',created='2020-01-01T00:00:00+00:00',snapshot=demo.snapshot()['id']),'Review'))
    demo.log_decision(dict(ticker='NVDA',action='hold',reason='Reviewed',recheck=future),portfolio(demo))
    assert next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')['status']=='decided'

    demo.put_rows('calendar.csv',[dict(ticker='NVDA',date=demo.today().isoformat(),status='reported',source='https://example.com/earnings',confirmed_at=now())])
    assert next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')['status']=='needs_review'
    demo.log_decision(dict(ticker='NVDA',action='hold',reason='Reviewed new earnings',recheck=future),portfolio(demo))
    assert next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')['status']=='decided'


def test_same_day_filing_and_material_price_move_reopen_decisions(demo):
    request=dict(ticker='NVDA',action='hold',reason='Reviewed',recheck=(demo.today()+timedelta(days=90)).isoformat())
    demo.log_decision(request,portfolio(demo))
    demo.put_rows('filings/events.csv',[dict(ticker='NVDA',date=demo.today().isoformat(),form='8-K',accession='new-filing',first_seen=now())])
    q=next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')
    assert q['status']=='needs_review' and any('8-K' in t for t in q['triggers'])
    demo.log_decision(request,portfolio(demo))
    rows=demo.rows('prices/NVDA.csv');rows[-1].update(date=demo.today().isoformat(),close='200',adjusted_close='200');demo.put_rows('prices/NVDA.csv',rows)
    q=next(q for q in portfolio(demo)['queue'] if q['ticker']=='NVDA')
    assert q['status']=='needs_review' and any('since decision' in t for t in q['triggers'])


def test_proposal_is_rechecked_and_saved_in_append_only_journal(demo):
    proposal=dict(ticker='NVDA',action='sell',broker='Schwab',account='Personal taxable',shares='10',price='148',lots=[dict(lot_id='N1',shares='10')])
    demo.log_decision(dict(ticker='NVDA',action='trim',reason='Concentration',recheck='2027-12-01',proposal=proposal),portfolio(demo))
    original=demo.path('journal/decisions.csv').read_bytes()
    saved=demo.journal()[0]['proposal']
    assert saved['lots']==proposal['lots'] and saved['calculation']['realized_gain']==680
    demo.log_decision(dict(ticker='NVDA',action='hold',reason='Wait',recheck='2027-12-01'),portfolio(demo))
    assert demo.path('journal/decisions.csv').read_bytes().startswith(original)
    with pytest.raises(ValueError,match='enough shares'):
        demo.log_decision(dict(ticker='NVDA',action='trim',reason='Invalid',recheck='2027-12-01',proposal={**proposal,'shares':'1000'}),portfolio(demo))


def test_watchlist_edit_remove_and_partial_refresh(demo,monkeypatch):
    app=App(demo)
    app.post('/api/watchlist',dict(ticker='NFLX',trigger_kind='price_below',trigger_value='120'))
    app.post('/api/watchlist',dict(ticker='NFLX',trigger_kind='price_above',trigger_value='130'))
    assert len(demo.rows('watchlist.csv'))==1
    assert app.state()['watchlist'][0]['trigger_kind']=='price_above'
    def refresh(store,ticker,source,**kwargs):
        if ticker=='BAD':raise ValueError('Provider unavailable')
        return {'ticker':ticker,'cached':True}
    monkeypatch.setattr('holdview.market.refresh_prices',refresh)
    result=refresh_many(demo,['NVDA','BAD'])
    assert 'NVDA' in result['results'] and 'BAD' in result['errors']
    app.post('/api/watchlist',dict(ticker='NFLX',operation='remove'))
    assert not demo.rows('watchlist.csv')
    app.jobs.close()


def test_workspace_searches_note_and_original_pdf_contents(demo):
    demo.write('notes/plain-title.md','# Note\n\nRevenue durability matters.')
    assert search_workspace(demo,'durability',{})[0]['path']=='notes/plain-title.md'
    hits=search_workspace(demo,'sustained margin decline',{})
    assert hits and hits[0]['page']==2 and hits[0]['type']=='pdf'


def test_workspace_search_snippets_use_saved_research_prose(demo):
    path = 'briefs/NVDA.md'
    demo.write(path, markdown_record(
        {'kind': 'brief', 'internal': 'Hidden search metadata'},
        '# NVDA\n\nIntro paragraph.\n\n## Liquidity improvement\n\n'
        'Look for **liquidity** improvement in the next quarter.\n\n'
        '## Stress case\n\n'
        '> Confirm liquidity improvement before relying on liquidity improvement.\n\n'
        '## Sizing check\n\n'
        '- Confirm liquidity improvement before relying on liquidity improvement.',
    ))
    cache = {}
    hits = search_workspace(demo, 'liquidity improvement', cache)
    assert hits[0]['path'] == path
    assert hits[0]['snippet'] == 'Look for liquidity improvement in the next quarter.'
    passages = hits[0]['passages']
    assert [hit['section'] for hit in passages] == ['Liquidity improvement', 'Stress case', 'Sizing check']
    assert [hit['occurrence'] for hit in passages] == [0, 0, 1]
    assert passages[1]['snippet'] == passages[2]['snippet']
    assert not search_workspace(demo, 'Hidden search metadata', cache)
    title = next(hit for hit in search_workspace(demo, 'NVDA.md', cache) if hit['path'] == path)
    assert 'passages' not in title


def test_chart_context_freezes_visible_prices_indicator_settings_and_comparison(demo):
    rows=demo.rows('prices/NVDA.csv')
    spec=dict(ticker='NVDA',interval='1d',source='',from_=rows[-20]['date'])
    spec['from']=spec.pop('from_');spec['to']=rows[-1]['date'];spec['periods']={'sma50':10};spec['display']={'comparison':'SPY','baseline_time':rows[-20]['date']}
    jobs=Jobs(demo)
    text, provenance=jobs.context('NVDA',chart=spec)
    chart=json.loads(text)['chart']
    assert len(chart['bars'])==20 and chart['visible_count']==20
    assert chart['periods']['sma50']==10
    assert chart['latest_technicals']['sma50']==round(sum(float(r['close']) for r in rows[-10:])/10,2)
    assert chart['comparison']['ticker']=='SPY' and len(chart['comparison']['bars'])==20
    assert chart['performance']['ticker_return_pct']==pytest.approx((float(rows[-1]['close'])/float(rows[-20]['close'])-1)*100)
    assert chart['performance']['comparison_return_pct'] is not None
    assert provenance['chart_hash']
    jobs.close()


def test_indicators_have_known_values_and_validate_settings():
    rows=[dict(date=str(i),close='100') for i in range(100)]
    value=indicators(rows)[-1]
    assert value['sma50']==100 and value['rsi']==50
    assert value['bb_upper']==100 and value['macd']==0 and value['macd_signal']==0
    for invalid in ({'sma50':1},{'rsi':2.5},{'macd_fast':30},{'bb_mult':float('nan')}):
        with pytest.raises(ValueError):periods(invalid)


def test_transcript_and_event_discovery_are_distinct_sourced_workflows(store):
    calls=[]
    class Runner:
        def run(self,agent,prompt,**kwargs):
            calls.append(prompt)
            text='```holdview-events\n[{"timestamp":"2025-01-15T08:00:00-05:00","source":"https://example.com/original","title":"Example"}]\n```' if 'holdview-events JSON' in prompt else 'Original transcript unavailable.'
            return dict(text=text,agent=agent,model='test')
    jobs=Jobs(store,Runner())
    def run(kind):
        job=jobs.submit(kind,dict(ticker='NVDA',question='Guidance reduction',agent='codex',web=True))
        for _ in range(200):
            result=jobs.get(job['id'])
            if result['status'] not in {'running','queued'}:break
            time.sleep(.01)
        assert result['status']=='completed',result
        return result
    run('transcript')
    assert 'official investor-relations' in calls[-1] and 'do not substitute a press release' in calls[-1]
    assert run('event_discovery')['events'][0]['title']=='Example'
    jobs.close()
