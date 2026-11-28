import pytest

from holdview.agents import Runner


def test_provider_catalog_preserves_model_efforts_and_config_default():
    class Client:
        closed = False

        def start(self):
            pass

        def request(self, method, params):
            if method == 'model/list':
                return {'data': [{'id': 'reasoner', 'displayName': 'Reasoner',
                                  'supportedReasoningEfforts': ['low', {'reasoningEffort': 'high', 'description': 'Thorough'}],
                                  'defaultReasoningEffort': 'high'}]}
            assert method == 'config/read'
            return {'config': {'model': 'reasoner', 'model_reasoning_effort': 'low'}}

        def close(self):
            self.closed = True

    client = Client()
    result = Runner(lambda *args: client).models('codex')
    assert result['default'] == {'model': 'reasoner', 'label': 'Reasoner', 'effort': 'low', 'source': 'Codex CLI settings'}
    assert result['models'][0]['efforts'] == [{'id': 'low', 'description': ''}, {'id': 'high', 'description': 'Thorough'}]
    assert client.closed


def test_model_catalog_closes_transport_on_failure():
    class Client:
        closed = False

        def start(self):
            raise RuntimeError('CLI unavailable')

        def close(self):
            self.closed = True

    client = Client()
    with pytest.raises(RuntimeError, match='CLI unavailable'):
        Runner(lambda *args: client).models('claude')
    assert client.closed


@pytest.mark.parametrize('web',[False,True])
def test_agy_web_allowlist_does_not_enable_commands_or_writes(monkeypatch,web):
    from holdview.transports.agy_acp_client import WEB_TOOLS
    calls=[]
    class Client:
        def __init__(self,receive):self.receive=receive
        def start(self):pass
        def close(self):pass
        def request(self,method,params,**kwargs):
            calls.append((method,params))
            if method=='thread/start':return {'thread':{'id':'test'}}
            if method=='turn/start':
                self.receive({'events':[{'type':'response.completed','text':'Answer'},{'type':'turn.completed','status':'completed'}]})
                return {'turn':{'id':'turn'}}
            return {}
    monkeypatch.setattr('holdview.agents.sanitize_agy_message',lambda m:m['events'])
    Runner(lambda agent,cwd,receive:Client(receive)).run('agy','Use supplied evidence',web=web)
    turn=next(p for m,p in calls if m=='turn/start')
    assert set(turn['autoApproveTools'])==(WEB_TOOLS if web else set())
    assert turn['mayWrite'] is False
    assert turn['sandboxPolicy']['networkAccess'] is False
