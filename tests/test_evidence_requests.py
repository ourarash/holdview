import json
from decimal import Decimal

import pytest

from holdview.evidence_requests import ingest_requests, requests_view, skip_request, reset_type, rerun_data
from holdview.workflows import Jobs
from test_workflows import RecordingRunner, wait


def suggestion(**changes):
    row = {'ticker':'NVDA','source':'merrill_lots','need':'Current tax lots','why':'Check the tax friction before reducing this holding.','affects':['risk']}
    return {**row, **changes}


def emit(rows):
    return '### Missing evidence\n\nA current tax-lot export would help.\n\n```holdview-evidence\n' + json.dumps({'evidence_requests': rows}) + '\n```'


def test_rejects_unfetchable_or_unverified_requests_without_losing_the_answer(demo):
    prose, accepted, notes = ingest_requests(demo, emit([suggestion(), suggestion(source='sentiment'), suggestion(why='This is $9999 of losses.'), suggestion(source='web',url='https://example.com/uncited')]), allowed_tickers={'NVDA'})
    assert 'Missing evidence' in prose and 'holdview-evidence' not in prose
    assert len(accepted) == 1 and len(notes) == 3
    _, accepted, _ = ingest_requests(demo, emit([suggestion(ticker='UNKNOWN')]), allowed_tickers={'NVDA'})
    assert accepted == []


def test_code_gaps_rank_using_decimal_and_skips_can_be_reenabled(demo):
    view = requests_view(demo)
    assert view['requests']
    ranks = [Decimal(r['rank']) for r in view['requests'] if r['rank'] is not None]
    assert ranks == sorted(ranks, reverse=True)
    for i in range(3):
        _, rows, _ = ingest_requests(demo, emit([suggestion(need='Tax lots '+str(i))]), requested_by=str(i))
        skip_request(demo, rows[0]['id'])
        skip_request(demo, rows[0]['id'])  # one click counts once
    assert requests_view(demo)['suppressed']['lots'] == 3
    assert not any(r['type']=='lots' for r in requests_view(demo)['requests'])
    reset_type(demo, 'lots')
    assert 'lots' not in requests_view(demo)['suppressed']


def test_targeted_update_reruns_only_affected_passes_and_preserves_original_facts(demo):
    runner=RecordingRunner(); jobs=Jobs(demo,runner)
    first=wait(jobs,jobs.submit('review',{'ticker':'NVDA','agent':'codex'})['id'])
    assert first['status']=='completed'
    original=demo.path(first['path']).read_bytes()
    _, rows, _=ingest_requests(demo,emit([suggestion()]),requested_by=first['path'])
    card=next(r for r in requests_view(demo)['requests'] if r['id']==rows[0]['id'])
    assert card['status']=='fetched'
    params=rerun_data(demo,card['id'])
    updated=wait(jobs,jobs.submit('review',params)['id'])
    assert updated['status']=='completed', updated
    assert len(runner.prompts)==6  # initial 3 + summary, then risk + summary
    assert updated['retained_contexts']['bull']['evidence']==first['provenance']['evidence']
    assert updated['retained_contexts']['bear']['evidence']==first['provenance']['evidence']
    assert 'risk' not in updated['retained_contexts']
    assert updated['provenance']['evidence']!=first['provenance']['evidence']
    assert demo.path(first['path']).read_bytes()==original
    assert not any(r['id']==card['id'] for r in requests_view(demo)['requests'])
    saved=next(r for r in demo.records('reviews') if r['path']==updated['path'])
    assert saved['reused_from']==first['path']
    assert saved['agent_calls']['bull']==first['agent_calls']['bull']
    assert 'Retained passes were written against their earlier saved facts' in runner.prompts[-1]
    jobs.close()
    reopened=Jobs(demo,RecordingRunner())
    restored=reopened.get(updated['id'])
    assert restored['retained_contexts']==updated['retained_contexts']
    assert restored['reused_from']==first['path']
    reopened.close()


def test_activity_gap_does_not_disappear_from_wide_min_max_dates(demo):
    from datetime import timedelta
    today=demo.today()
    accounts=demo.rows('accounts.csv')
    for row in accounts:
        row['transactions_from']=(today-timedelta(days=60)).isoformat()
        row['transactions_through']=today.isoformat()
    demo.put_rows('accounts.csv',accounts)
    demo.put_rows('activity-coverage.csv',[{'broker':a['broker'],'account':a['account'],'start':(today-timedelta(days=60)).isoformat(),'end':(today-timedelta(days=20)).isoformat(),'source_hash':'synthetic'} for a in accounts]+[{'broker':a['broker'],'account':a['account'],'start':(today-timedelta(days=5)).isoformat(),'end':today.isoformat(),'source_hash':'synthetic-2'} for a in accounts])
    assert any(r['type']=='transactions' and r['status']=='open' for r in requests_view(demo)['requests'])


def test_unknown_position_value_never_becomes_zero_in_a_request(demo):
    from holdview.portfolio import portfolio
    p=portfolio(demo,raw=True)
    h=next(h for h in p['holdings'] if h['ticker']=='NVDA')
    h.update(value=Decimal(0),value_complete=False,weight_total=None)
    cards=[r for r in requests_view(demo,p)['requests'] if r['ticker']=='NVDA']
    assert cards and all(r['value'] is None and r['weight'] is None for r in cards)


@pytest.mark.parametrize('kind',['review','overview','brief'])
def test_workflows_emit_and_save_valid_evidence_requests_with_the_saved_run(demo,kind):
    class SuggestingRunner(RecordingRunner):
        def run(self,agent,prompt,**kwargs):
            result=super().run(agent,prompt,**kwargs)
            if 'fenced holdview-overview JSON' in prompt:
                result['text']='```holdview-overview\n'+json.dumps({'ranked':[{'ticker':'NVDA','reason_tags':['concentration'],'fact_ids':['NVDA:weight_total','NVDA:cap']}]})+'\n```'
            if 'fenced holdview-evidence JSON' in prompt:
                result['text']+='\n'+emit([suggestion()])
            return result
    jobs=Jobs(demo,SuggestingRunner())
    result=wait(jobs,jobs.submit(kind,{'ticker':'NVDA','agent':'codex'})['id'])
    assert result['status']=='completed',result
    from holdview.store import read_record
    assert 'holdview-evidence' not in read_record(demo.path(result['path']))[1]
    saved=json.loads(demo.path('evidence/requests.json').read_text())
    assert any(r['requested_by']==result['path'] for r in saved.values())
    jobs.close()


def _saved(store):
    return json.loads(store.path('evidence/requests.json').read_text())


def test_activity_requests_do_not_multiply_day_after_day(demo, monkeypatch):
    from datetime import timedelta
    test_activity_gap_does_not_disappear_from_wide_min_max_dates(demo)
    first = demo.today()
    open_activity = lambda: [r for r in _saved(demo).values() if r['type'] == 'transactions' and r['status'] == 'open']
    count = len(open_activity())
    assert count
    for offset in (1, 2, 3):
        monkeypatch.setattr(demo, 'today', lambda offset=offset: first + timedelta(days=offset))
        requests_view(demo)
    assert len(open_activity()) == count
    # The account export covers every holding, so it is shown as one card.
    assert len([r for r in requests_view(demo)['requests'] if r['type'] == 'transactions']) == 1


def test_open_requests_expire_after_two_weeks(demo):
    from datetime import timedelta
    from holdview.evidence_requests import REQUEST_TTL_DAYS
    requests_view(demo)
    saved = _saved(demo)
    old = (demo.today() - timedelta(days=REQUEST_TTL_DAYS + 1)).isoformat() + 'T00:00:00+00:00'
    target = next(r for r in saved.values() if r['status'] == 'open')
    target['created'] = old
    demo.write('evidence/requests.json', json.dumps(saved))
    view = requests_view(demo)
    assert _saved(demo)[target['id']]['status'] == 'expired'
    assert target['id'] not in {r['id'] for r in view['requests']}


def test_routine_requests_hide_for_minor_positions(demo):
    demo.write('settings.md', '---\nminor_position_pct: 101\n---\n')
    assert not [r for r in requests_view(demo)['requests'] if r['requested_by'] == 'code']
