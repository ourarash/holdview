import csv
from datetime import date
from decimal import Decimal
import io
from pathlib import Path

import pytest

from holdview.merrill import HEADERS, parse
from holdview.merrill_import import import_pack, preview
from holdview.portfolio import portfolio, pretrade, wash_checks

FIXTURES=Path(__file__).parent/'fixtures'/'merrill'


def files(*names):
    return [{'name':name,'content':(FIXTURES/name).read_text(encoding='utf-8')} for name in names]


def change(name,transform):
    rows=list(csv.reader(io.StringIO(files(name)[0]['content'].lstrip('\ufeff'))))
    transform(rows)
    target=io.StringIO();writer=csv.writer(target);writer.writerows(rows)
    return [{'name':name,'content':'\ufeff'+target.getvalue()}]


def test_pack_uses_tax_lot_basis_keeps_cash_and_delisted_and_never_rebuilds_shares(store):
    result=import_pack(store,files('holdings.csv','lots.csv','activity.csv','activity-overlap.csv','realized.csv'),['SYNTH-TAX-001','SYNTH-IRA-002'])
    summary=result['summary']
    assert (summary['positions'],summary['lots'],summary['activity_rows'],summary['realized_lots'])==(6,7,16,3)
    assert summary['identical_activity_groups']==1 and summary['identical_activity_rows']==2
    assert summary['unavailable_realized_gains']==1 and not summary['reconciliation_failures']
    positions=store.snapshot()['positions']
    stock=next(r for r in positions if r['ticker']=='TEST-A')
    assert Decimal(stock['cost_basis'])==Decimal('30.50')
    assert stock['basis_source']=='tax_lots' and stock['shares']=='3.5'
    assert next(r for r in positions if r['ticker']=='ML-CASH')['cost_basis']==''
    assert next(r for r in positions if r['ticker']=='33813J106')['active_ticker']=='false'
    assert next(r for r in positions if r['ticker']=='IIAXX')['asset_type']=='cash'
    assert all(a['transactions_from']=='2026-08-03' for a in store.rows('accounts.csv'))
    assert next(r for r in store.rows('realized.csv') if r['security_id']=='SYNTH-HIST')['realized_gain']==''
    original=store.snapshot()['id']
    assert import_pack(store,files('holdings.csv','lots.csv','activity.csv','realized.csv'))['duplicate']
    assert store.snapshot()['id']==original


def test_missing_lots_leave_basis_and_stock_checks_unavailable(store):
    import_pack(store,files('holdings.csv'))
    p=portfolio(store)
    assert all(h['cost_basis'] is None and not h['basis_complete'] for h in p['holdings'])
    assert p['stocks'] is None and not p['classifications_complete']
    assert next(h for h in p['holdings'] if h['ticker']=='TEST-A')['gain'] is None


def test_native_lot_gains_and_pretrade_math_use_decimal_source_values(store):
    store.put_rows('asset-types.csv',[{'ticker':'TEST-A','asset_type':'stock'},{'ticker':'TEST-ETF','asset_type':'etf'}])
    import_pack(store,files('holdings.csv','lots.csv'))
    p=portfolio(store,raw=True)
    h=next(h for h in p['holdings'] if h['ticker']=='TEST-A')
    assert h['value']==Decimal('43.19') and h['gain']==Decimal('12.69')
    assert isinstance(p['total'],Decimal)
    assert next(h for h in p['holdings'] if h['ticker']=='IIAXX')['gain'] is None
    lot=h['lots'][0]
    result=pretrade(store,dict(ticker='TEST-A',action='sell',broker='Merrill',account='SYNTH-TAX-001',shares='0.5',price='12.34',lots=[{'lot_id':lot['lot_id'],'shares':'0.5'}]))
    assert result['realized_gain']==2.17


@pytest.mark.parametrize('name,mutate,match',[
    ('holdings.csv',lambda r:r[1].__setitem__(6,'UNKNOWN-REG'),'registration mapping.*UNKNOWN-REG'),
    ('activity.csv',lambda r:r[1].__setitem__(7,'Unknown action '),'activity mapping.*Unknown action'),
    ('holdings.csv',lambda r:r[0].__setitem__(0,'Changed COB Date'),'exact Merrill header'),
    ('realized.csv',lambda r:r[1].__setitem__(-1,'unexpected'),'empty trailing column'),
    ('holdings.csv',lambda r:r[1].__setitem__(10,'99.00'),'reconcile.*one cent'),
])
def test_unknown_input_and_failed_value_reconciliation_stop_before_any_write(store,name,mutate,match):
    with pytest.raises(ValueError,match='this needs.*'+match):
        import_pack(store,change(name,mutate))
    assert not store.rows('snapshots/index.csv') and not list(store.path('exports/x').parent.iterdir())


def test_bad_lot_quantities_reject_the_entire_pack(store):
    bad=change('lots.csv',lambda rows:rows[1].__setitem__(9,'2'))
    with pytest.raises(ValueError,match='this needs matching tax-lot'):
        import_pack(store,files('holdings.csv')+bad)
    assert not store.rows('snapshots/index.csv')


def test_realized_internal_id_is_not_a_ticker_and_unknown_gains_remain_unavailable(store):
    result=parse(files('realized.csv')[0]['content'])
    assert result['kind']=='realized' and result['rows'][0]['ticker']==''
    assert result['rows'][1]['realized_gain']=='' and result['rows'][2]['price']=='0.00'
    import_pack(store,files('holdings.csv','lots.csv','activity.csv','realized.csv'))
    check=wash_checks(store,date(2026,11,28))
    assert check['unknown_loss_sales']==1 and check['unresolved_realized_symbols']==1
    assert any(c['ticker']=='TEST-A' and c['matches'] for c in check['checks'])


def test_realized_signed_source_quantity_is_preserved(store):
    source=change('realized.csv',lambda rows:rows[2].__setitem__(7,'(1)'))
    parsed=parse(source[0]['content'])
    assert parsed['rows'][1]['shares']=='-1' and parsed['rows'][1]['realized_gain']==''


def test_preview_is_read_only_and_exact_original_bytes_are_preserved(store):
    import base64
    original=(FIXTURES/'holdings.csv').read_bytes()
    selected=[{'name':'holdings.csv','data':base64.b64encode(original).decode()}]
    result=preview(store,selected)
    assert result['summary']['positions']==6 and not store.rows('snapshots/index.csv')
    import_pack(store,selected)
    archived=[path for path in store.path('exports/x').parent.glob('*.csv') if path.name!='imports.csv']
    assert len(archived)==1
    assert archived[0].read_bytes()==original
