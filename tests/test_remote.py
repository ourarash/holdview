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


def test_alternate_https_port_keeps_existing_443_service_and_identity_gate():
    from holdview.remote import serve_config_in_use, orphaned_serves
    config={'Foreground':{'other':{'TCP':{'443':{'HTTPS':True}},'Web':{'laptop.example.ts.net:443':{}}}}}
    assert serve_config_in_use(config)
    assert not serve_config_in_use(config,8443)
    identity=Identity('laptop.example.ts.net','owner@example.com',8443)
    assert identity.url=='https://laptop.example.ts.net:8443'
    gate=RemoteGate(identity)
    headers={'Host':'laptop.example.ts.net:8443','Origin':'https://laptop.example.ts.net:8443','Tailscale-User-Login':'owner@example.com'}
    assert gate.allows(headers)
    assert not gate.allows({**headers,'Origin':'https://laptop.example.ts.net'})
    assert not gate.allows({**headers,'Host':'laptop.example.ts.net:443'})
    ps='101 1 /Applications/Tailscale.app/Contents/MacOS/Tailscale serve --https=443 http://127.0.0.1:9001\n102 1 /Applications/Tailscale.app/Contents/MacOS/Tailscale serve --https=8443 http://127.0.0.1:9002'
    assert orphaned_serves(ps,lambda port:False,https_port=8443)==[102]
    assert orphaned_serves(ps,lambda port:True,https_port=8443)==[]


def test_invalid_remote_port_stops_before_tailscale_access():
    from holdview.remote import RemoteSession, RemoteError
    with pytest.raises(RemoteError,match='HTTPS port'):
        RemoteSession.prepare(0)


def test_mac_wrapper_cleanup_matches_only_this_session_target():
    from holdview.remote import owned_serve_pids
    rows='101 1 Tailscale serve --https=443 http://127.0.0.1:9001\n102 1 Tailscale serve --https=8443 http://127.0.0.1:9002\n103 1 Tailscale serve --https=8443 http://127.0.0.1:9003\n104 1 unrelated serve --https=8443 http://127.0.0.1:9002'
    assert owned_serve_pids(rows,8443,9002)==[102]
