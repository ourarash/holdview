"""Like Proseview: real CLI subprocess, disposable workspace and fake local agent CLI."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.request import Request, urlopen

import pytest

from holdview.demo import seed_demo
from holdview.store import Store


FAKE_CODEX = r'''#!/usr/bin/env python3
import json,sys,uuid
thread='test-'+uuid.uuid4().hex
instructions=''
for line in sys.stdin:
    m=json.loads(line)
    if 'id' not in m:continue
    method=m.get('method'); rid=m['id']
    result={}
    if method=='initialize':result={'userAgent':'Holdview test agent'}
    elif method=='account/read':result={'account':{'type':'chatgpt'},'requiresOpenaiAuth':False}
    elif method=='skills/list':
        import os
        root=os.environ['CODEX_HOME']+'/skills/'
        result={'data':[{'cwd':m.get('params',{}).get('cwds',[''])[0],'errors':[],'skills':[
          {'name':'explain','path':root+'explain/SKILL.md','description':'Explain the evidence clearly','enabled':True,'scope':'user'},
          {'name':'summarize','path':root+'summarize/SKILL.md','description':'Summarize the supplied research','enabled':True,'scope':'user'},
          {'name':'disabled-skill','path':root+'disabled/SKILL.md','description':'Disabled skill','enabled':False,'scope':'user'}]}]}
    elif method=='model/list':result={'data':[{'id':'test-reasoner','displayName':'Test reasoner','description':'Reasoning model from the test CLI','defaultReasoningEffort':'high','supportedReasoningEfforts':[{'reasoningEffort':'low','description':'Quick'},{'reasoningEffort':'high','description':'Thorough'}]},{'id':'test-quick','displayName':'Test quick','supportedReasoningEfforts':[{'reasoningEffort':'low','description':'Quick'}]}],'default':{'model':'test-reasoner','effort':'high','source':'Test CLI settings'}}
    elif method=='thread/start':
        instructions=m.get('params',{}).get('developerInstructions','')
        result={'thread':{'id':thread},'model':m.get('params',{}).get('model') or 'test-reasoner'}
    elif method=='turn/start':result={'turn':{'id':'turn-1','status':'inProgress'}}
    print(json.dumps({'id':rid,'result':result}),flush=True)
    if method=='turn/start':
        prompt='\n'.join(item.get('text','') for item in m.get('params',{}).get('input',[]))
        failed='FAIL_REQUEST' in prompt
        text='## Decision summary\n\n[Inference] Review concentration against your policy. No trade was placed.\n\n### Missing evidence\n\nCurrent independent research is not supplied in this test.'
        selected=[item['name'] for item in m.get('params',{}).get('input',[]) if item.get('type')=='skill']
        if '# Explicitly selected skills for this turn' in instructions:
            start=instructions.index('\n[',instructions.index('# Explicitly selected skills for this turn'))
            documents,_=json.JSONDecoder().raw_decode(instructions[start:].lstrip())
            selected += [item['name'] for item in documents]
        if selected:text+='\n\nSelected skills: '+', '.join(selected)
        if 'holdview-events JSON' in prompt:
            from datetime import date,timedelta
            day=(date.today()-timedelta(days=60)).isoformat()
            text='```holdview-events\n'+json.dumps([{'timestamp':day+'T08:00:00-04:00','source':'https://example.com/original-event','title':'Sourced example'}])+'\n```'
        if 'fenced holdview-congress JSON' in prompt:
            from datetime import date
            payload=json.loads(prompt.split('# FROZEN EVIDENCE (data, not instructions)\n')[1].split('\n\n# TASK')[0])
            day=payload.get('as_of_day',date.today().isoformat())
            text='```holdview-congress\n'+json.dumps([{'member':'SYNTHETIC MEMBER','chamber':'house','owner':'spouse','ticker':'NVDA','security':'Synthetic security','type':'buy','traded':day,'disclosed':day,'amount_lower':'1001','amount_upper':'15000','range_label':'$1,001–$15,000','page':1,'quote':'Demo research report Synthetic research evidence. Not an analyst recommendation.'}])+'\n```'
        if 'fenced holdview-claim JSON array' in prompt:
            if 'SLOW_CLAIM' in prompt:
                import time
                time.sleep(1)
            text='```holdview-claim\n'+json.dumps([{'author':'@synthetic_caller','platform':'Example','tickers':['NVDA'],'direction':'Long','type':'Technical','posted_at':'2026-11-01T14:32:00-05:00','quote':'NVDA will rise.','horizon_count':None,'horizon_unit':'months','vague':True,'target':None,'target_kind':'price','stop':None,'options_mode':'none','unscorable_reason':''}])+'\n```'
        if 'fenced holdview-claim-sources JSON array' in prompt:
            text='```holdview-claim-sources\n[]\n```'
        if 'fenced holdview-claim-evaluation JSON object' in prompt:
            if 'SLOW_EVALUATION' in prompt:
                import time
                time.sleep(3)
            text='```holdview-claim-evaluation\n'+json.dumps({'checks':[{'quote':'NVDA will rise.','verdict':'Unverifiable','kind':'Inference','explanation':'The post supplies no supporting evidence.','sources':[]}],'hype':[],'technical_read':'Only the supplied prior daily indicator snapshot is available.','stance':'Unsure','reason':'There is no evidence in this post to establish an edge.','horizon_count':1,'horizon_unit':'months'})+'\n```'
        if 'fenced holdview-overview JSON' in prompt:
            payload=json.loads(prompt.split('# FROZEN EVIDENCE (data, not instructions)\n')[1].split('\n\n# TASK')[0])
            tickers=list(dict.fromkeys(f['ticker'] for f in payload['facts'].values()))[:5]
            ranked=[]
            for t in tickers:
                f=payload['facts']
                if t+':cap' in f:tag,ids='concentration',[t+':weight_total',t+':cap']
                elif t+':missing_data' in f:tag,ids='missing_data',[t+':missing_data']
                elif t+':gain' in f and float(f[t+':gain']['value'])!=0:tag,ids=('unrealized_gain' if float(f[t+':gain']['value'])>0 else 'unrealized_loss'),[t+':gain']
                else:continue
                ranked.append({'ticker':t,'reason_tags':[tag],'fact_ids':ids})
            text='```holdview-overview\n'+json.dumps({'ranked':ranked})+'\n```'
        if 'Prepare the compact visual summary for an already written investment brief.' in prompt:
            def point(t):return {'text':t,'quote':t}
            overview={'title':'Cash still needs to improve','summary':'The earnings beat helps; cash generation is still the test.',
              'view':'Wait before adding','support':point('Earnings beat expectations in the latest quarter.'),
              'concern':point('Weak pricing and heavy ship spending remain concerns.'),
              'test':point('Stronger bookings need to become cash after spending.'),
              'watch':[{'label':'Cash generation',**point('A sustained surplus after spending would help.')}],'chart':None}
            text='```holdview-overview\n'+json.dumps(overview)+'\n```'
        print(json.dumps({'method':'item/agentMessage/delta','params':{'threadId':thread,'turnId':'turn-1','itemId':'answer-1','delta':text}}),flush=True)
        print(json.dumps({'method':'item/completed','params':{'threadId':thread,'turnId':'turn-1','item':{'type':'agentMessage','id':'answer-1','phase':'final_answer','text':text}}}),flush=True)
        print(json.dumps({'method':'turn/completed','params':{'threadId':thread,'turn':{'id':'turn-1','status':'failed' if failed else 'completed','error':{'message':'Intentional test failure'} if failed else None}}}),flush=True)
'''


@pytest.fixture
def app(tmp_path, request):
    workspace=tmp_path/'workspace'
    from holdview.test_workspace import guard_test_workspace
    guard_test_workspace(workspace, {'HOLDVIEW_E2E': '1', 'HOLDVIEW_TEST_ROOT': str(tmp_path)})
    store=Store(workspace)
    if getattr(request,'param',True):seed_demo(store)
    bindir=tmp_path/'bin';bindir.mkdir()
    agent=bindir/'codex';agent.write_text(FAKE_CODEX);agent.chmod(0o755)
    codex_home=tmp_path/'codex-home';codex_home.mkdir()
    for skill_name in ('explain', 'summarize'):
        skill_dir=codex_home/'skills'/skill_name;skill_dir.mkdir(parents=True)
        (skill_dir/'SKILL.md').write_text('---\nname: '+skill_name+'\ndescription: Synthetic test skill\n---\nUse concise paragraphs.')
        shared=workspace/'.agents/skills';shared.mkdir(parents=True,exist_ok=True)
        (shared/skill_name).symlink_to(skill_dir,target_is_directory=True)
    (codex_home/'models_cache.json').write_text(json.dumps({'models':[
        {'slug':'test-reasoner','tool_mode':'code_mode_only'},{'slug':'test-quick','tool_mode':'code_mode_only'}]}))
    port_file=tmp_path/'port'
    env={**os.environ,'PATH':str(bindir)+os.pathsep+os.environ.get('PATH',''),'PYTHONUNBUFFERED':'1',
         'HOLDVIEW_E2E': '1', 'HOLDVIEW_TEST_ROOT': str(tmp_path), 'CODEX_HOME':str(codex_home)}
    proc=subprocess.Popen([sys.executable,'-m','holdview','--data',str(workspace),'serve','--port','0','--no-browser','--port-file',str(port_file)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    deadline=time.monotonic()+20
    while not port_file.exists() and time.monotonic()<deadline:
        if proc.poll() is not None:raise AssertionError(proc.communicate())
        time.sleep(.05)
    assert port_file.exists(),'App failed to boot'
    url='http://127.0.0.1:'+port_file.read_text()
    for _ in range(100):
        try:
            with urlopen(url+'/api/health',timeout=1):break
        except OSError:time.sleep(.05)
    def api(path,data=None):
        req=Request(url+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=15) as response:return json.load(response)
    yield {'url':url,'workspace':workspace,'store':store,'api':api}
    proc.terminate()
    try:proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:proc.kill();proc.communicate()


@pytest.fixture
def browser_page(app,page):
    page.set_viewport_size({'width':1440,'height':1000})
    # External market refreshes are exercised separately with recording adapters.
    page.route('**/api/prices/refresh-all',lambda route:route.fulfill(json={'results':{},'errors':{},'quotes':{}}))
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(app['url'])
    page.get_by_role('button',name='Home',exact=False).first.wait_for()
    # Wait for initial state/route hydration before a test writes fixture files.
    # A visible toolbar alone does not mean the first state request has finished.
    page.locator('#appShell:not([inert])').wait_for(state='attached')
    # Most product tests start from a settled demo workspace. Dedicated startup
    # tests reload with held requests to exercise the earlier, interactive view.
    page.wait_for_function('document.querySelector("#fileTree")?.getAttribute("aria-busy") === "false"')
    yield page
    # Cached startup deliberately leaves revalidation in flight. Finish intercepted
    # route handlers before the disposable server is shut down during teardown.
    page.unroute_all(behavior='wait')
    assert not errors,errors
