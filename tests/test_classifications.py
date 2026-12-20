import pytest

from holdview.classifications import save_asset_types
from holdview.findings import view
from holdview.portfolio import portfolio


def test_user_can_classify_missing_holdings_without_changing_imports(demo):
    demo.put_rows('asset-types.csv', [{'ticker':'NVDA', 'asset_type':'unclassified', 'source':'Earlier metadata', 'as_of':'', 'note':'Keep me'},
                                    {'ticker':'MSFT', 'asset_type':'unclassified', 'source':'Earlier metadata', 'as_of':'', 'note':''}])
    snap = demo.snapshot()['id']
    original = demo.path(f'snapshots/{snap}-positions.csv').read_bytes()
    task = next(i for i in view(demo)['findings'] if i['kind'] == 'classify')
    assert task['priority'] == 'P2'
    assert [h['ticker'] for h in task['affected_holdings']] == ['MSFT', 'NVDA']
    assert all(h['accounts'] and h['accounts'][0]['label'] for h in task['affected_holdings'])
    assert 'stock/sector checks are incomplete' in task['reason']
    assert save_asset_types(demo, [{'ticker':'nvda', 'asset_type':'stock'}]) == {'updated':1}
    partial = next(i for i in view(demo)['findings'] if i['kind'] == 'classify')
    assert partial['state'] == 'active' and partial['tickers'] == ['MSFT']
    assert save_asset_types(demo, [{'ticker':'MSFT', 'asset_type':'stock'}]) == {'updated':1}
    resolved = next(i for i in view(demo)['findings'] if i['kind'] == 'classify')
    assert resolved['state'] == 'clear' and not resolved['visible']
    assert portfolio(demo)['classifications_complete']
    assert demo.path(f'snapshots/{snap}-positions.csv').read_bytes() == original
    saved = {r['ticker']:r for r in demo.rows('asset-types.csv')}
    assert saved['NVDA']['note'] == 'Keep me' and saved['NVDA']['source'] == 'User classification'


@pytest.mark.parametrize('updates', [[], [{'ticker':'NOTHELD','asset_type':'stock'}], [{'ticker':'NVDA','asset_type':'guess'}],
                                     [{'ticker':'NVDA','asset_type':'stock'},{'ticker':'NVDA','asset_type':'etf'}]])
def test_invalid_categories_do_not_partially_write(demo, updates):
    demo.put_rows('asset-types.csv', [{'ticker':'NVDA','asset_type':'unclassified','source':'Synthetic','as_of':''}])
    before = demo.path('asset-types.csv').read_bytes()
    with pytest.raises(ValueError):save_asset_types(demo, updates)
    assert demo.path('asset-types.csv').read_bytes() == before
