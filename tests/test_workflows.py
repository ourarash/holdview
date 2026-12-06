import time
from concurrent.futures import ThreadPoolExecutor
import pytest

from holdview.workflows import Jobs


class RecordingRunner:
    def __init__(self):
        self.prompts=[]

    def run(self,agent,prompt,**kwargs):
        self.prompts.append(prompt)
        kwargs['on_event']({'type':'response.delta','text':'Working on supplied evidence'})
        return {'text':'## Decision summary\n\n[Inference] Review concentration before deciding.\n\nUnique response '+str(len(self.prompts)), 'agent':agent,'model':'test-model','thread_id':'test-thread'}


def wait(jobs,ident):
    for _ in range(200):
        job=jobs.get(ident)
        if job['status'] not in {'running','queued'}:
            return job
        time.sleep(.01)
    raise AssertionError('Job did not finish')


def test_independent_passes_share_frozen_evidence_and_synthesis_is_saved(demo):
    runner=RecordingRunner()
    jobs=Jobs(demo,runner)
    job=jobs.submit('review',{'ticker':'NVDA','agent':'codex','roles':{'bull':'codex','bear':'claude','risk':'agy'}})
    result=wait(jobs,job['id'])
    assert result['status']=='completed', result
    assert len(runner.prompts)==4
    prefix=runner.prompts[0].split('# TASK')[0]
    assert all(p.split('# TASK')[0]==prefix for p in runner.prompts)
    assert all('Unique response' not in p for p in runner.prompts[:3])
    assert 'Unique response' in runner.prompts[3]
    assert demo.path(result['path']).exists()
    assert demo.path(result['provenance']['evidence']).exists()
    assert set(result['agent_calls'])=={'bull','bear','risk','synthesis'}
    assert result['agent_calls']['bull']['agent']=='codex'
    assert result['agent_calls']['bear']['agent']=='claude'
    assert result['agent_calls']['risk']['agent']=='agy'
    for call in result['agent_calls'].values():
        assert any(call['task']==prompt.partition('\n\n# TASK\n')[2] for prompt in runner.prompts)
        assert '# FROZEN EVIDENCE' not in call['task']
    saved=next(r for r in demo.records('reviews') if r['path']==result['path'])
    assert saved['agent_calls']==result['agent_calls']
    assert saved['agent_instructions']==result['agent_instructions']
    assert '## 2. Humanize and tighten the draft' in saved['agent_instructions']
    jobs.close()
    reopened=Jobs(demo,runner)
    restored=reopened.get(job['id'])
    assert restored['status']=='completed'
    assert restored['path']==result['path']
    assert restored['text'].rstrip()==result['text'].rstrip()
    assert restored['agent_calls']==result['agent_calls']
    assert len(runner.prompts)==4, 'Reopening a saved run must not call an agent'
    reopened.close()


def test_group_is_bounded_and_preserves_conversation(demo):
    runner=RecordingRunner(); jobs=Jobs(demo,runner)
    result=wait(jobs,jobs.submit('group',{'ticker':'NVDA','question':'Trim or hold?','participants':['codex','claude'],'agent':'codex'})['id'])
    assert result['status']=='completed'
    assert len(runner.prompts)==3
    assert 'Unique response' in runner.prompts[1]
    jobs.close()


def test_brief_records_agent_identity_prompts_and_full_activity_after_restart(demo):
    import json
    class ResearchRunner(RecordingRunner):
        def run(self, agent, prompt, **kwargs):
            emit = kwargs['on_event']
            emit({'type':'provider.status','phase':'ready','model':'reported-model'})
            for index in range(25):
                emit({'type':'activity.updated','activity':{'id':f'search-{index}','kind':'webSearch','status':'running','query':f'Company result {index}'}})
                emit({'type':'activity.updated','activity':{'id':f'search-{index}','status':'completed',
                      'output':'Provider result ' + ('x' * 13_000)}})
            return super().run(agent, prompt, **kwargs)
    jobs = Jobs(demo, ResearchRunner())
    started = jobs.submit('brief', {'ticker':'NVDA','agent':'codex','depth':'single','web':True})
    result = wait(jobs, started['id'])
    assert result['status'] == 'completed', result['error']
    assert result['roles'] == ['answer']
    thread = result['threads'][0]
    transcript = jobs.thread(result['id'], thread['id'])
    assert transcript['thread_id'] == 'test-thread'
    assert len([i for i in transcript['items'] if i['kind'] == 'tool']) == 25
    assert transcript['items'][-1]['text'].strip() == result['drafts']['answer'].strip()
    assert demo.path(thread['prompt_path']).read_text() == jobs.runner.prompts[0]
    call = result['agent_calls']['answer']
    assert call['agent'] == 'codex' and call['reported_model'] == 'test-model'
    assert call['status'] == 'completed' and call['started_at'] and call['finished_at']
    assert 'Create or update the Markdown investment brief' in call['task']
    assert result['web_research']['used'] is True
    searches = [a for a in result['activities'] if a['kind'] == 'webSearch']
    assert len(searches) == 25, 'The visible record must not discard all but the last 20 steps'
    assert searches[0]['query'] == 'Company result 0' and searches[0]['status'] == 'completed'
    assert searches[0]['output_truncated'] and len(searches[0]['output']) == 12_000
    events = [json.loads(line) for line in jobs.activity_log(result['id']).decode().splitlines()]
    assert len([e for e in events if e.get('id','').startswith('search-')]) == 50
    assert any(len(e.get('output','')) > 12_000 for e in events)
    saved = next(r for r in demo.records('briefs') if r['path'] == result['path'])
    assert saved['agent_calls'] == result['agent_calls']
    jobs.close()
    reopened = Jobs(demo, RecordingRunner())
    restored = reopened.get(result['id'])
    assert restored['activities'] == result['activities']
    assert restored['text'] == result['text']
    assert reopened.thread(result['id'], thread['id']) == transcript
    assert any(row['id'] == result['id'] for row in reopened.research_runs())
    assert reopened.activity_log(result['id']) == jobs.activity_log(result['id'])
    reopened.close()


def test_rerunning_one_pass_keeps_the_other_actual_conversations_and_frozen_inputs(demo):
    jobs = Jobs(demo, RecordingRunner())
    try:
        original = wait(jobs, jobs.submit('review', {'ticker':'NVDA','agent':'codex'})['id'])
        assert original['status'] == 'completed', original['error']
        updated = wait(jobs, jobs.submit('review', {'ticker':'NVDA','agent':'codex',
            'reuse_review':original['path'],'rerun_roles':['bear']})['id'])
        assert updated['status'] == 'completed', updated['error']
        assert len(updated['threads']) == 4
        for role in ('bull', 'risk'):
            before = next(t for t in original['threads'] if t['role'] == role)
            after = next(t for t in updated['threads'] if t['role'] == role)
            assert after == before
            assert jobs.thread(updated['id'], after['id']) == jobs.thread(original['id'], before['id'])
        assert next(t for t in updated['threads'] if t['role'] == 'bear')['id'] != next(t for t in original['threads'] if t['role'] == 'bear')['id']
    finally:
        jobs.close()


@pytest.mark.parametrize('kind', ['brief', 'chat'])
def test_large_brief_sources_reach_agent_intact_without_character_caps_or_excerpts(demo, kind):
    sources = {
        'research/source-one.txt': 'FIRST_REPORT_BEGIN ' + 'first source fact ' * 15_000 + ' FIRST_REPORT_END',
        'research/source-two.txt': 'SECOND_REPORT_BEGIN ' + 'second source fact ' * 15_000 + ' SECOND_REPORT_END',
    }
    for path, text in sources.items():
        demo.write(path, text)
    runner = RecordingRunner()
    jobs = Jobs(demo, runner)
    try:
        job = jobs.submit(kind, {
            'ticker': 'NVDA', 'agent': 'codex', 'depth': 'single',
            'question': 'Update my NVDA brief using all attached reports.',
            'attachments': [{'path': path} for path in sources],
        })
        result = wait(jobs, job['id'])
        assert result['kind'] == 'brief'
        assert result['status'] == 'completed', result['error']
        prompt = runner.prompts[0]
        assert len(prompt) > 350_000
        for path, text in sources.items():
            assert text in prompt, 'Every selected source must reach the agent without excerpts'
            assert demo.path(path).read_text() == text
        assert {a['path'] for a in result['provenance']['attachments']} == set(sources)
    finally:
        jobs.close()


def test_provider_context_error_preserves_existing_brief_and_large_sources(demo):
    class ContextLimitedRunner(RecordingRunner):
        def run(self, *args, **kwargs):
            raise RuntimeError('Selected model context window exceeded')
    path = 'research/large-original.txt'
    text = 'Original source information. ' * 18_000
    demo.write(path, text)
    before = demo.path('briefs/NVDA.md').read_bytes()
    jobs = Jobs(demo, ContextLimitedRunner())
    try:
        job = jobs.submit('brief', {'ticker': 'NVDA', 'agent': 'codex', 'attachments': [{'path': path}]})
        result = wait(jobs, job['id'])
        assert result['status'] == 'failed'
        assert 'Selected model context window exceeded' in result['error']
        assert demo.path('briefs/NVDA.md').read_bytes() == before
        assert demo.path(path).read_text() == text
    finally:
        jobs.close()


def test_review_character_limit_is_separate_from_full_source_briefs(demo):
    demo.write('research/large-report.txt', 'A source fact. ' * 20_000)
    runner = RecordingRunner()
    jobs = Jobs(demo, runner)
    try:
        with pytest.raises(ValueError, match='Context exceeds'):
            jobs.submit('review', {'ticker': 'NVDA', 'agent': 'codex',
                                  'attachments': [{'path': 'research/large-report.txt'}]})
        assert runner.prompts == []
    finally:
        jobs.close()


@pytest.mark.parametrize('allowed,report_activity,expected',[(False,False,False),(True,False,None),(True,True,True)])
def test_review_distinguishes_web_permission_from_observed_use_and_persists_it(demo,allowed,report_activity,expected):
    class WebRunner(RecordingRunner):
        def run(self,agent,prompt,**kwargs):
            if report_activity:
                kwargs['on_event']({'type':'activity.updated','activity':{'kind':'webSearch','status':'completed'}})
            return super().run(agent,prompt,**kwargs)
    jobs=Jobs(demo,WebRunner())
    result=wait(jobs,jobs.submit('review',{'ticker':'NVDA','agent':'codex','web':allowed})['id'])
    assert result['status']=='completed',result['error']
    assert result['web_research']['allowed'] is allowed
    assert result['web_research']['used'] is expected
    assert set(result['web_research']['observed_roles'])==({'bull','bear','risk','synthesis'} if report_activity else set())
    assert all(call['web_used'] is expected for call in result['agent_calls'].values())
    saved=next(record for record in demo.records('reviews') if record['path']==result['path'])
    assert saved['web_research']==result['web_research']
    jobs.close()
    restarted=Jobs(demo,RecordingRunner())
    assert restarted.get(result['id'])['web_research']==result['web_research']
    restarted.close()


def test_group_profiles_recipients_and_saved_followup(demo):
    from holdview.server import App

    class ProfileRunner(RecordingRunner):
        def __init__(self):
            super().__init__()
            self.calls = []

        def run(self, agent, prompt, **kwargs):
            self.calls.append((agent, kwargs['model'], kwargs['effort']))
            return super().run(agent, prompt, **kwargs)

    runner = ProfileRunner()
    app = App(demo, runner)
    profiles = [{'name': 'Analyst', 'agent': 'codex', 'model': 'first', 'effort': 'high'},
                {'name': 'Challenger', 'agent': 'claude', 'model': 'second', 'effort': 'low'}]
    source = [{'role': 'user', 'text': 'Source question'}, {'role': 'assistant', 'text': 'Source answer'}]
    request = {'question': 'Second opinion?', 'participants': profiles, 'conversation_id': 'group-one', 'history': source}
    result = wait(app.jobs, app.jobs.submit('group', request)['id'])
    assert result['status'] == 'completed', result
    assert runner.calls == [('codex', 'first', 'high'), ('claude', 'second', 'low'), ('codex', 'first', 'high')]
    assert all('Source answer' in p for p in runner.prompts)
    saved = app.conversations('group')[0]
    assert len(saved['messages']) == 6
    assert saved['participants'] == profiles
    followup = {**request, 'question': 'Explain your disagreement', 'history': saved['messages'], 'recipients': [2]}
    result = wait(app.jobs, app.jobs.submit('group', followup)['id'])
    assert result['status'] == 'completed', result
    assert len(result['turns']) == 1
    assert runner.calls[-1] == ('claude', 'second', 'low')
    conversations = app.conversations('group')
    assert len(conversations) == 1
    assert len(conversations[0]['messages']) == 8
    assert conversations[0]['messages'][-1]['name'] == 'Challenger'
    assert 'Second opinion?' in runner.prompts[-1]
    app.jobs.close()


def test_digest_uses_hash_dedup_and_refuses_reprocessing(demo):
    import pytest
    runner=RecordingRunner();jobs=Jobs(demo,runner)
    report=demo.rows('research/index.csv')[0]
    request={'agent':'codex','attachments':[{'path':report['path']}]}
    result=wait(jobs,jobs.submit('digest',request)['id'])
    assert result['status']=='completed'
    with pytest.raises(ValueError,match='No new reports'):
        jobs.submit('digest',request)
    jobs.close()


def test_failed_review_cancels_other_parallel_passes_promptly(demo):
    import threading

    class FailingRunner:
        barrier = threading.Barrier(3)
        cancelled = 0
        lock = threading.Lock()

        def run(self, agent, prompt, **kwargs):
            self.barrier.wait(timeout=2)
            if 'bull perspective' in prompt:
                raise RuntimeError('Reviewer disconnected')
            assert kwargs['cancel'].wait(timeout=2), 'Other review passes were not cancelled'
            with self.lock:self.cancelled += 1
            raise InterruptedError('Stopped peer review')

    runner=FailingRunner();jobs=Jobs(demo,runner)
    started=time.monotonic()
    result=wait(jobs,jobs.submit('review',{'ticker':'NVDA','agent':'codex'})['id'])
    assert result['status']=='failed'
    assert 'Reviewer disconnected' in result['error']
    assert runner.cancelled==2
    assert time.monotonic()-started < 2
    assert result['drafts']=={}
    jobs.close()


def test_structured_proposal_gets_calculated_independently(demo):
    class ProposalRunner(RecordingRunner):
        def run(self,agent,prompt,**kwargs):
            result=super().run(agent,prompt,**kwargs)
            if 'Synthesize these independent reviews' in prompt:
                result['text'] += '\n```holdview-proposal\n{"ticker":"NVDA","action":"sell","broker":"Merrill","account":"Rollover IRA","shares":60,"price":148}\n```\n'
            return result
    jobs=Jobs(demo,ProposalRunner())
    result=wait(jobs,jobs.submit('review',{'ticker':'NVDA','agent':'codex'})['id'])
    assert result['status']=='completed',result
    assert result['proposal']['after_weight'] < result['proposal']['before_weight']
    assert 'Calculated proposal (code)' in result['text']
    jobs.close()


def test_review_carries_focus_source_dates_and_ticker_history_scope(demo):
    import json
    from holdview.store import read_record
    demo.put_rows('realized.csv',[{'ticker':'OTHER','sold':'2026-11-20','realized_gain':'1'}])
    reports=demo.rows('research/index.csv');reports[0]['report_date']='2026-11-20'
    demo.put_rows('research/index.csv',reports)
    runner=RecordingRunner();jobs=Jobs(demo,runner)
    try:
        request={'ticker':'NVDA','question':'Use recent filings and check funding risk','attachments':[{'path':reports[0]['path']}]}
        result=wait(jobs,jobs.submit('review',request)['id'])
        assert result['status']=='completed'
        pack=json.loads(runner.prompts[0].split('# FROZEN EVIDENCE (data, not instructions)\n')[1].split('\n\n# TASK')[0])
        assert pack['realized_history']==[]
        assert pack['history_scope']['imported_realized_lots']==1
        assert pack['history_scope']['realized_through']=='2026-11-20'
        assert pack['attachments'][0]['report_date']=='2026-11-20'
        assert all('Use recent filings and check funding risk' in prompt for prompt in runner.prompts)
        assert read_record(demo.path(result['path']))[0]['focus']==request['question']
    finally:jobs.close()
