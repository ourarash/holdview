from decimal import Decimal as D

from holdview.chart_details import fibonacci, cost_lines, distances, technical_events


def test_visible_fibonacci_uses_observed_swings_and_unknown_is_unavailable():
    rows=[{'date':'2026-01-01','high':'110','low':'100'}, {'date':'2026-01-02','high':'120','low':'105'}]
    value=fibonacci(rows)
    assert value['direction']=='upward'
    assert [r['price'] for r in value['levels']]==[D('115.280'),D('112.360'),D('110.000'),D('107.640')]
    assert fibonacci(list(reversed(rows)))['direction']=='downward'
    assert not fibonacci([rows[0]])['levels']
    assert 'needs' in fibonacci([{'high':None,'low':'0'}])['unavailable']
    assert distances([{'close':'100','sma50':'99.99'}])[0]['sma50']==D('-.0100')
    assert distances([{'close':None,'sma50':'100'}])[0]['sma50'] is None


def test_cost_lines_require_current_share_and_basis_reconciliation():
    lot={'lot_id':'synthetic-a','shares':D('1.25'),'cost_basis':D('100.01'),'reconciled':True,
         'account_label':'Synthetic','term':'short','acquired':'2026-01-01'}
    holding={'ticker':'TEST','shares':D('1.25'),'cost_basis':D('100.01'),'basis_complete':True,
             'accounts':[{'lots_match':True,'lots_fresh':True}],'lots':[lot]}
    value=cost_lines({'holdings':[holding]},'TEST')
    assert value['average']==D('80.008') and value['lots'][0]['price']==D('80.008')
    holding['cost_basis']=D('100.02')
    assert cost_lines({'holdings':[holding]},'TEST')['average'] is None
    holding['accounts'][0]['lots_fresh']=False
    assert cost_lines({'holdings':[holding]},'TEST')['lots']==[]


def test_technical_markers_have_exact_values_and_readable_names():
    rows=[{'date':'2026-01-01','macd_hist':'-.01','rsi':'25','sma50':'99','sma200':'100','seq_setup':8,'seq_direction':-1},
          {'date':'2026-01-02','macd_hist':'.01','rsi':'35','sma50':'101','sma200':'100','seq_setup':9,'seq_direction':-1,'seq_perfected':True}]
    events=technical_events(rows,{'rsi_low':'30','rsi_high':'70'})
    assert {e['study'] for e in events}=={'MACD','RSI','SMA cross','Seq 9'}
    assert events[0]['metrics']['current']==D('.01')
    assert all('not a prospectively' in e['coverage'] for e in events)
