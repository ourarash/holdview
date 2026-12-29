from holdview.cases import add_comment, context, create_case, edit_comment


def test_case_context_contains_all_saved_case_details(demo):
    case = create_case(demo, {'finding': 'concentration:NVDA'})
    supplied = context(demo, case['id'])['case']
    for key in ('id', 'number', 'title', 'status', 'priority', 'resolution', 'body', 'findings', 'tickers', 'accounts', 'updated', 'path'):
        assert supplied[key] == case[key]
    assert supplied['tickers'] == ['NVDA']


def test_case_context_prioritizes_recent_edits_and_reports_partial_history(demo):
    case = create_case(demo, {'title': 'Comment freshness'})
    original = add_comment(demo, {'id': case['id'], 'text': 'Original note'})['comments'][0]
    add_comment(demo, {'id': case['id'], 'text': 'Later long comment ' + 'x' * 24_000})
    edit_comment(demo, {'id': case['id'], 'path': original['path'], 'text': 'Recently corrected note'})
    supplied = context(demo, case['id'])
    assert supplied['comments_recent_first'][0]['text'].strip() == 'Recently corrected note'
    assert supplied['comments_recent_first'][0]['path'] == original['path']
    assert supplied['comments_recent_first'][0]['number'] == original['number']
    assert supplied['comments_recent_first'][0]['updated']
    assert supplied['comments_recent_first'][1]['truncated']
    assert supplied['comments_truncated']
    assert sum(len(c['text']) for c in supplied['comments_recent_first']) == 24_000


def test_case_context_marks_omitted_comments(demo):
    case = create_case(demo, {'title': 'Bounded context'})
    add_comment(demo, {'id': case['id'], 'text': 'Older note'})
    add_comment(demo, {'id': case['id'], 'text': 'x' * 24_000})
    supplied = context(demo, case['id'])
    assert supplied['comments_total'] == 2
    assert supplied['comments_omitted'] == 1
    assert supplied['comments_truncated']
