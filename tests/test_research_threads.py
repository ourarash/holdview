from holdview.research_threads import start_thread, record_event, read_thread


def test_transcript_keeps_messages_tools_order_full_outputs_and_provider_identity(demo):
    job = {'id': 'conversation-test'}
    thread = start_thread(demo, job, 'bear', 'codex', 'Exact frozen source and role request')
    events = [
        {'type':'provider.status','phase':'working','model':'actual-model','thread_id':'native-thread','turn_id':'native-turn'},
        {'type':'response.delta','item_id':'m1','text':'I will check '},
        {'type':'response.delta','item_id':'m1','text':'the filing.'},
        {'type':'response.completed','item_id':'m1','phase':'commentary','text':'I will check the filing.'},
        {'type':'activity.updated','activity':{'id':'t1','kind':'webSearch','status':'running','query':'Company original filing'}},
        {'type':'activity.updated','activity':{'id':'t1','status':'completed','output':'full result ' * 4000}},
        {'type':'response.delta','item_id':'m2','text':'Final sourced answer.'},
        {'type':'response.completed','item_id':'m2','phase':'final_answer','text':'Final sourced answer.'},
        {'type':'call.completed','text':'Final sourced answer.'},
        {'type':'private.reasoning','text':'Must never be saved'},
    ]
    for event in events:
        record_event(demo, thread, event)
    result = read_thread(demo, thread)
    assert result['thread_id'] == 'native-thread' and result['turn_id'] == 'native-turn'
    assert result['model'] == 'actual-model' and result['status'] == 'completed'
    assert [i['kind'] for i in result['items']] == ['message', 'tool', 'message']
    first, tool, final = result['items']
    assert first['text'] == 'I will check the filing.' and first['phase'] == 'commentary'
    assert tool['activity_kind'] == 'webSearch' and tool['query'] == 'Company original filing'
    assert len(tool['output']) > 12_000 and tool['status'] == 'completed'
    assert final['text'] == 'Final sourced answer.' and final['phase'] == 'final_answer'
    assert demo.path(thread['prompt_path']).read_text() == 'Exact frozen source and role request'
    assert 'Must never be saved' not in demo.path(thread['event_path']).read_text()


def test_calls_using_one_provider_and_role_keep_separate_transcripts_and_tolerate_partial_tail(demo):
    job = {'id': 'multiple-calls'}
    first = start_thread(demo, job, 'figures', 'codex', 'Choose excerpts')
    second = start_thread(demo, job, 'figures', 'codex', 'Check crops')
    record_event(demo, first, {'type':'response.delta','text':'Choosing useful excerpts.'})
    record_event(demo, first, {'type':'response.completed','phase':'commentary','text':'Choosing useful excerpts.'})
    record_event(demo, first, {'type':'call.completed','text':'Selected excerpt one.'})
    record_event(demo, second, {'type':'call.completed','text':'Crop verified.'})
    with demo.path(second['event_path']).open('a') as stream:
        stream.write('{"type":')
    assert len(job['threads']) == 2 and first['id'] != second['id']
    assert [i['text'] for i in read_thread(demo, first)['items']] == ['Choosing useful excerpts.', 'Selected excerpt one.']
    assert [i['text'] for i in read_thread(demo, second)['items']] == ['Crop verified.']
