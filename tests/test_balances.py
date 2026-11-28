from decimal import Decimal

import pytest

from holdview.classifications import refresh_asset_types
from holdview.imports import import_csv
from holdview.portfolio import portfolio
from holdview.store import csv_text


def test_account_slices_are_exact_and_do_not_include_the_other_account(demo):
    p=portfolio(demo,raw=True)
    all_accounts=next(s for s in p['balance_scopes'] if s['key']=='all')
    ira=next(s for s in p['balance_scopes'] if s['key']=='IRA')
    taxable=next(s for s in p['balance_scopes'] if s['key']=='taxable')
    assert ira['total']==Decimal('21840')
    assert taxable['total']==Decimal('54400')
    assert all_accounts['total']==ira['total']+taxable['total']==p['total']
    nvda=next(h for h in ira['holdings'] if h['ticker']=='NVDA')
    assert nvda['shares']==60 and nvda['value']==8880 and nvda['gain']==4880
    assert nvda['weight_scope']==Decimal(8880)/Decimal(21840)*100
    assert nvda['weight_total']==Decimal(8880)/p['total']*100
    assert next(s for s in p['balance_scopes'] if s['key'].startswith('account-') and s['accounts'][0]['account_type']=='IRA')['total']==ira['total']
    categories={c['kind']:c for c in all_accounts['categories']}
    assert categories['stock']['value']==36640
    assert categories['etf']['value']==23600
    assert categories['cash']['value']==16000
    assert sum(c['value'] for c in categories.values())==p['total']


def test_native_gain_and_missing_classifications_are_not_inferred(store):
    from pathlib import Path
    from holdview.merrill_import import import_pack
    fixtures=Path(__file__).parent/'fixtures'/'merrill'
    import_pack(store,[{'name':name,'content':(fixtures/name).read_text(encoding='utf-8-sig')} for name in ('holdings.csv','lots.csv')])
    p=portfolio(store,raw=True)
    all_accounts=p['balance_scopes'][0]
    assert not all_accounts['classifications_complete']
    assert all_accounts['largest_stock'] is None # delisted zero-value stock is not shown as the largest
    categories={c['kind']:c for c in all_accounts['categories']}
    assert categories['etf']['value'] is None  # no classification is not a known zero
    assert categories['cash']['value'] is not None
    assert categories['unclassified']['count']>0
    assert sum(c['value'] for c in categories.values() if c['value'] is not None)==all_accounts['total']
    for scope in p['balance_scopes']:
        for h in scope['holdings']:
            originals=[a for original in p['holdings'] if original['ticker']==h['ticker'] for a in original['accounts'] if (a['broker'],a['account']) in {(a['broker'],a['account']) for a in scope['accounts']}]
            if any(a['gain'] is None for a in originals):assert h['gain'] is None


def test_missing_price_makes_scope_total_unavailable(store):
    text='broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nMerrill,Test,taxable,2026-11-27,TEST,stock,1,,8\n'
    import_csv(store,{'kind':'positions','content':text})
    scope=portfolio(store,raw=True)['balance_scopes'][0]
    assert scope['total'] is None and scope['categories'][0]['value'] is None
    assert scope['holdings'][0]['weight_scope'] is None


def test_category_lookup_uses_explicit_provider_types_and_preserves_confirmations(store,monkeypatch):
    text='broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nMerrill,Test,taxable,2026-11-27,TEST,stock,1,10,8\n'
    import_csv(store,{'kind':'positions','content':text})
    # Native imports start with unknown type; mimic that exact registry state.
    store.put_rows('asset-types.csv',[{'ticker':'TEST','asset_type':'unclassified'}])
    monkeypatch.setattr('holdview.market.fetch_json',lambda *args:{'chart':{'result':[{'meta':{'symbol':'TEST','instrumentType':'ETF'}}]}})
    result=refresh_asset_types(store)
    assert result['updated']==1
    saved=store.rows('asset-types.csv')[0]
    assert saved['asset_type']=='etf' and saved['source'].startswith('Yahoo Finance')
    assert refresh_asset_types(store)['updated']==0
    scope=portfolio(store)['balance_scopes'][0]
    assert scope['classifications_complete']
    assert next(c for c in scope['categories'] if c['kind']=='etf')['value']==10
    store.put_rows('asset-types.csv',[{'ticker':'TEST','asset_type':'fund','source':'User confirmed'}])
    assert refresh_asset_types(store)['updated']==0
    assert store.rows('asset-types.csv')[0]['asset_type']=='fund'


@pytest.mark.parametrize('meta',[{'symbol':'OTHER','instrumentType':'EQUITY'},{'symbol':'TEST','instrumentType':'UNKNOWN'}])
def test_unsupported_or_wrong_symbol_stays_unclassified(store,monkeypatch,meta):
    import_csv(store,{'kind':'positions','content':'broker,account,account_type,as_of,ticker,asset_type,shares,price,cost_basis\nMerrill,Test,taxable,2026-11-27,TEST,stock,1,10,8\n'})
    store.put_rows('asset-types.csv',[{'ticker':'TEST','asset_type':'unclassified'}])
    before=store.path('asset-types.csv').read_bytes()
    monkeypatch.setattr('holdview.market.fetch_json',lambda *args:{'chart':{'result':[{'meta':meta}]}})
    result=refresh_asset_types(store)
    assert result['unavailable']==1
    assert store.path('asset-types.csv').read_bytes()==before
