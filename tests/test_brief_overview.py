"""Invented research passages and figures for source-binding checks."""
import copy
import json

import pytest

from holdview.brief_overview import for_record, unpack, validate

BODY = '''# TEST

## What's new

[Inference] Wait before adding until the recovery produces cash.

[Fact] Earnings beat expectations in the latest quarter.

[Inference] Weak pricing and heavy ship spending remain concerns.

[Inference] Stronger bookings need to become cash after spending.

## Cash generation

Synthetic analyst forecast, October 29, 2026. Figures are USD millions. [Source](https://example.com/report.pdf#page=2).

| Synthetic analyst forecast | 2026E | 2027E | 2028E |
|---|---:|---:|---:|
| Free cash flow | −800 | −250 | +125 |

## What would change the view

- Stronger demand without heavier discounts would help.
- A sustained surplus after spending would help.
- Worse borrowing terms would weaken the case.
'''


def overview():
    def point(text): return dict(text=text, quote=text)
    return dict(title='Progress is encouraging. Cash still needs to improve.',
        summary='The earnings beat helps, but the recovery has not yet produced a sustained cash surplus.',
        view='Wait before adding', support=point('Earnings beat expectations in the latest quarter.'),
        concern=point('Weak pricing and heavy ship spending remain concerns.'),
        test=point('Stronger bookings need to become cash after spending.'),
        watch=[dict(label=label, **point(text)) for label, text in [
            ('Bookings', 'Stronger demand without heavier discounts would help.'),
            ('Cash generation', 'A sustained surplus after spending would help.'),
            ('Financing', 'Worse borrowing terms would weaken the case.')]],
        chart=dict(section='Cash generation',row='Free cash flow',label='Cash after spending',unit='USD millions',
            basis='forecast',date_label='October 29, 2026',source='https://example.com/report.pdf#page=2'))


def test_overview_reads_exact_table_values_and_binds_the_saved_body():
    result=validate(overview(),BODY)
    assert [p['value'] for p in result['chart']['points']]==['-800','-250','125']
    assert {p['kind'] for p in result['chart']['points']}=={'forecast'}
    assert for_record({'brief_overview':result},BODY)==result
    assert for_record({'brief_overview':result},BODY.replace('+125','+1250')) is None
    tampered=copy.deepcopy(result);tampered['chart']['points'][0]['value']='999'
    assert for_record({'brief_overview':tampered},BODY)['chart']['points'][0]['value']=='-800'


def test_summary_block_is_hidden_even_if_invalid_without_losing_the_brief():
    text=BODY+'\n```holdview-overview\n'+json.dumps(overview())+'\n```'
    body,result,note=unpack(text)
    assert body==BODY and result and note is None
    body,result,note=unpack(BODY+'\n```holdview-overview\n{bad json')
    assert body==BODY and result is None and note


@pytest.mark.parametrize('change',[{'support':{'text':'Unsupported bullish view','quote':'The company has no debt whatsoever.'}},
    {'title':'<script>alert(1)</script>'},{'watch':[]}])
def test_unmatched_passages_and_invalid_text_are_rejected(change):
    with pytest.raises(ValueError): validate({**overview(),**change},BODY)


@pytest.mark.parametrize('change',[{'source':'javascript:alert(1)'},{'source':'https://example.com/not-cited'},
    {'unit':'EUR billions'},{'date_label':'December 1, 2026'},{'section':'Missing section'},
    {'basis':'actual'},{'row':'Net debt'}])
def test_ambiguous_or_unsourced_chart_is_omitted_without_losing_explanation(change):
    value=overview();value['chart'].update(change)
    result=validate(value,BODY)
    assert result['chart'] is None and result['chart_note']
    assert result['support']['quote']==value['support']['quote']


def test_chart_rejects_missing_values_and_does_not_treat_them_as_zero():
    result=validate(overview(),BODY.replace('−250','Unavailable'))
    assert result['chart'] is None


def test_mixed_actual_and_forecast_columns_keep_their_meaning():
    value=overview();value['chart']['basis']='mixed'
    result=validate(value,BODY.replace('2026E','2026A'))
    assert [p['kind'] for p in result['chart']['points']]==['actual','forecast','forecast']


def test_chart_is_optional_and_quotes_preserve_typographic_equivalence():
    value=overview();value['chart']=None
    value['support']['quote']='Earnings beat expectations\u00a0in the latest quarter.'
    assert validate(value,BODY)['chart'] is None


def test_workflow_saves_the_overview_without_leaking_its_json_into_the_brief(demo):
    import time
    from holdview.workflows import Jobs
    class Author:
        def run(self,agent,prompt,**kwargs):
            assert 'holdview-overview' in prompt
            return dict(text=BODY+'\n```holdview-overview\n'+json.dumps(overview())+'\n```',agent=agent,model='test-author')
    jobs=Jobs(demo,Author())
    started=jobs.submit('brief',dict(ticker='NVDA',agent='codex',attachments=[]))
    for _ in range(200):
        result=jobs.get(started['id'])
        if result['status'] not in {'queued','running'}:break
        time.sleep(.01)
    assert result['status']=='completed',result['error']
    record=next(r for r in demo.records('briefs') if r['path']==result['path'])
    assert 'holdview-overview' not in record['body']
    assert 'holdview-overview' not in result['drafts']['answer']
    assert for_record(record,record['body'])['chart']['points'][2]['value']=='125'
    jobs.close()
