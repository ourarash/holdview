from types import SimpleNamespace
from urllib.request import Request,urlopen
from urllib.error import HTTPError
import json
import threading

import pytest

from holdview.remote import Identity,RemoteGate
from holdview.server import App,make_server


def test_existing_foreground_tailnet_service_is_never_replaced():
    from holdview.remote import serve_config_in_use
    assert serve_config_in_use({'Foreground': {'session': {'TCP': {'443': {'HTTPS': True}}}}})
    assert not serve_config_in_use({'Foreground': {}})


def test_phone_listener_requires_identity_for_every_request_and_blocks_imports(store):
    remote=SimpleNamespace(gate=RemoteGate(Identity('laptop.example.ts.net','owner@example.com')),status=lambda:{'enabled':True},seen=lambda:None)
    app=App(store,remote=remote)
    server=make_server(app,0,remote_only=True)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    url='http://127.0.0.1:'+str(server.server_address[1])
    try:
        with pytest.raises(HTTPError) as exc:
            urlopen(url+'/api/state')
        assert exc.value.code==403
        headers={'Host':'127.0.0.1','X-Forwarded-Host':'laptop.example.ts.net','Tailscale-User-Login':'owner@example.com','Origin':'https://laptop.example.ts.net'}
        with urlopen(Request(url+'/api/state',headers=headers)) as response:
            assert json.load(response)['remote']['enabled']
        without_identity={k:v for k,v in headers.items() if k not in {'Tailscale-User-Login','Origin'}}
        with pytest.raises(HTTPError) as exc:
            urlopen(Request(url+'/api/state',headers=without_identity))
        assert exc.value.code==403
        with pytest.raises(HTTPError) as exc:
            urlopen(Request(url+'/api/import',data=b'{}',headers={**headers,'Content-Type':'application/json'}))
        assert exc.value.code==403
    finally:
        server.shutdown();server.server_close();app.jobs.close()
