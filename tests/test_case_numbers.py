from concurrent.futures import ThreadPoolExecutor
import shutil

import pytest

from holdview.cases import create_case, get_case, list_cases, save_case
from holdview.store import Store, markdown_record, read_record


def test_concurrent_new_cases_get_distinct_sequential_numbers(store):
    with ThreadPoolExecutor(max_workers=4) as executor:
        cases = list(executor.map(lambda n: create_case(store, {'title': f'Synthetic case {n}'}), range(8)))
    assert {c['number'] for c in cases} == {f'CS-{n}' for n in range(1001, 1009)}
    reopened = Store(store.root)
    assert {c['id']: c['number'] for c in list_cases(reopened)} == {c['id']: c['number'] for c in cases}


def test_existing_cases_are_numbered_in_creation_order_without_changing_content_or_links(store):
    first = create_case(store, {'title': 'Newer case', 'description': 'Preserve this description.'})
    older = create_case(store, {'title': 'Older case', 'description': 'Preserve this too.'})
    for c, created in [(first, '2026-12-20T10:00:00Z'), (older, '2026-12-19T10:00:00Z')]:
        meta, body = read_record(store.path(c['path']))
        del meta['number']
        meta['created'] = created
        store.write(c['path'], markdown_record(meta, body))
    store.path('cases/sequence.json').unlink()
    # Opening a direct link also upgrades the existing cases.
    assert get_case(store, older['id'])['number'] == 'CS-1001'
    assert get_case(store, first['id'])['number'] == 'CS-1002'
    for c in [first, older]:
        loaded = get_case(store, c['id'])
        assert loaded['id'] == c['id'] and loaded['path'] == c['path']
        assert loaded['body'] == c['body'] and loaded['updated'] == c['updated']
    before = {c['path']: store.path(c['path']).read_bytes() for c in [first, older]}
    list_cases(store)
    assert before == {path: store.path(path).read_bytes() for path in before}


def test_case_numbers_survive_edits_and_are_not_reused_after_removal(store):
    first = create_case(store, {'title': 'First case'})
    last = create_case(store, {'title': 'Removed case'})
    shutil.rmtree(store.path(last['path']).parent)
    assert create_case(store, {'title': 'Next case'})['number'] == 'CS-1003'
    edited = save_case(store, {'id': first['id'], 'hash': first['hash'], 'title': 'Renamed case', 'number': 'CS-9999', 'status': 'closed'})
    assert edited['number'] == 'CS-1001'
    assert next(c for c in list_cases(store) if c['id'] == first['id'])['number'] == 'CS-1001'


def test_case_number_and_legacy_id_resolve_to_the_same_case(store):
    case = create_case(store, {'title': 'Short URL case', 'description': 'Keep the same notes and files.'})
    assert get_case(store, case['number']) == get_case(store, case['id'])
    assert get_case(Store(store.root), case['number'].lower()) == case
    with pytest.raises(ValueError, match='Case not found'):
        get_case(store, 'CS-9999')
