from copy import deepcopy
import json

import pytest

from holdview.demo import sample_pdf
from holdview.research import attach_context, upload_pdf
from holdview.research_figures import prepared_figures
from holdview.workflows import Jobs
from test_web_sources import save_source


def add_figures(store, source):
    pdf = upload_pdf(store, 'synthetic-risk-reference.pdf', sample_pdf())
    figures = {
        'risks': [{'provider': 'Synthetic analyst', 'label': 'Valuation uncertainty', 'value': 'High',
                   'date': '2026-11-20', 'scale': ['Low', 'Medium', 'High'], 'path': pdf['path'],
                   'hash': pdf['hash'], 'page': 1, 'explanation': 'Synthetic uncertainty definition.'}],
        'beta': {'value': '1.20', 'benchmark': '1.00', 'period': 'Five-year', 'date': '2026-11-27'},
        'valuations': {'price': '100.00', 'date': '2026-11-27', 'items': [
            {'provider': 'Synthetic analyst', 'rating': 'Hold', 'value': '125.00',
             'measure': 'Fair value estimate', 'date_note': 'Dated November 20, 2026'}]},
        'earnings': {'estimate': '1.20', 'reported': '1.50', 'date': '2026-11-20', 'definition': 'Synthetic adjusted EPS'},
        'revenue_mix': {'date': '2026-05-31', 'items': [{'label': 'Services', 'value': '60.25'}, {'label': 'Products', 'value': '39.75'}]},
        'technical': {'provider': 'Synthetic price study', 'date': '2026-11-27', 'items': [{'period': '1–6 weeks', 'view': 'Neutral'}]},
    }
    path = store.path(source['context'].replace('-context.md', '-metadata.json'))
    path.write_text(json.dumps({**source, 'figures': figures}))
    return figures


def test_source_figures_keep_exact_inputs_and_freeze_with_the_review_note(store):
    source = save_source(store)
    figures = add_figures(store, source)
    rendered = prepared_figures(store, figures)
    assert rendered['valuations']['price_width'] == '80.0'
    assert rendered['earnings']['estimate_height'] == '80.0'
    assert rendered['risks'][0]['available']
    evidence, = attach_context(store, [{'path': source['context']}])
    assert evidence['figures'] == rendered
    assert evidence['figures']['revenue_mix']['items'][0]['value'] == '60.25'
    jobs = Jobs(store)
    context, provenance = jobs.context('NVDA', [{'path': source['context']}])
    jobs.close()
    facts = json.loads(context)['attachments'][0]['figures']
    assert 'price_width' not in facts['valuations']
    assert facts['valuations']['items'][0]['value'] == '125.00'
    assert 'width' not in facts['valuations']['items'][0]
    assert provenance['attachments'][0]['figures']['valuations']['price_width'] == '80.0'
    store.path(figures['risks'][0]['path']).unlink()
    assert not prepared_figures(store, figures)['risks'][0]['available']


def test_missing_and_invalid_figures_do_not_become_zero_or_normalized_weights(store):
    source = save_source(store)
    figures = add_figures(store, source)
    assert prepared_figures(store, {}) == {}
    for field, value in [('reported', None), ('reported', 1.5), ('estimate', 'NaN')]:
        bad = deepcopy(figures); bad['earnings'][field] = value
        with pytest.raises(ValueError, match='this needs'):
            prepared_figures(store, bad)
    bad = deepcopy(figures); bad['revenue_mix']['items'][0]['value'] = '60.24'
    with pytest.raises(ValueError, match='totaling exactly 100'):
        prepared_figures(store, bad)
    loss = deepcopy(figures); loss['earnings']['reported'] = '-0.25'
    result = prepared_figures(store, loss)['earnings']
    assert result['reported'] == '-0.25' and result['reported_height'] is None
