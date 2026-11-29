import pytest

from holdview.portfolio import portfolio


def test_undo_void_preserves_original_and_rejects_stale_reversals(demo):
    entry=demo.log_decision({'ticker':'NVDA','action':'hold','reason':'Reviewed the evidence','recheck':'2027-12-01'},portfolio(demo))
    original=demo.path('journal/decisions.csv').read_bytes()
    first=demo.void_decision({'void_of':entry['id'],'reason':'Undo saved decision'})
    assert not demo.journal()
    reversal={'void_of':entry['id'],'void_created':first['created']}
    demo.restore_decision(reversal)
    assert demo.journal()[0]['created']==entry['created']
    assert demo.path('journal/decisions.csv').read_bytes()==original
    assert len(demo.rows('journal/voids.csv'))==1
    with pytest.raises(ValueError,match='current void'):demo.restore_decision(reversal)
    second=demo.void_decision({'void_of':entry['id'],'reason':'Different correction'})
    with pytest.raises(ValueError,match='current void'):demo.restore_decision(reversal)
    demo.restore_decision({'void_of':entry['id'],'void_created':second['created']})
    assert len(demo.rows('journal/voids.csv'))==2
    assert len(demo.rows('journal/void-reversals.csv'))==2
