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
        with pytest.raises(HTTPError) as exc:
            urlopen(Request(url+'/api/research/web/upload',data=b'{}',headers={**headers,'Content-Type':'application/json'}))
        assert exc.value.code==403
        with pytest.raises(HTTPError) as exc:
            urlopen(Request(url+'/api/jobs',data=json.dumps({'kind':'chat','ticker':'NVDA','question':'Update the brief from /tmp/private.pdf'}).encode(),headers={**headers,'Content-Type':'application/json'}))
        assert exc.value.code==403
        assert not app.jobs.jobs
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


def test_qr_encoder_generates_svg_for_tailnet_url():
    from holdview.qr import svg
    markup = svg('https://laptop.tail1234.ts.net:8443', label='QR code for remote')
    assert markup.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert 'aria-label="QR code for remote"' in markup
    assert '<path d="M' in markup


def test_remote_endpoint_returns_qr_when_enabled_and_404_when_off(store):
    app_off = App(store)
    srv_off = make_server(app_off, 0)
    t_off = threading.Thread(target=srv_off.serve_forever, daemon=True)
    t_off.start()
    try:
        with pytest.raises(HTTPError) as exc:
            urlopen(f'http://127.0.0.1:{srv_off.server_address[1]}/api/remote')
        assert exc.value.code == 404
    finally:
        srv_off.shutdown()
        srv_off.server_close()
        app_off.jobs.close()

    ident = Identity('laptop.example.ts.net', 'owner@example.com', 8443)
    remote = SimpleNamespace(
        identity=ident,
        gate=RemoteGate(ident),
        status=lambda: {'enabled': True, 'url': ident.url, 'phones': 1, 'last_seen': 1795971200.0},
        seen=lambda: None,
    )
    app_on = App(store, remote=remote)
    desktop_srv = make_server(app_on, 0, remote_only=False)
    phone_srv = make_server(app_on, 0, remote_only=True)
    threading.Thread(target=desktop_srv.serve_forever, daemon=True).start()
    threading.Thread(target=phone_srv.serve_forever, daemon=True).start()
    try:
        with urlopen(f'http://127.0.0.1:{desktop_srv.server_address[1]}/api/state') as resp:
            desktop_state = json.load(resp)
            assert desktop_state['remote']['enabled'] is True
            assert desktop_state['remote']['phone'] is False
            assert desktop_state['remote']['url'] == 'https://laptop.example.ts.net:8443'

        with urlopen(f'http://127.0.0.1:{desktop_srv.server_address[1]}/api/remote') as resp:
            payload = json.load(resp)
            assert payload['ok'] is True
            assert payload['url'] == 'https://laptop.example.ts.net:8443'
            assert payload['phones'] == 1
            assert payload['qr'].startswith('<svg')

        headers = {
            'Host': '127.0.0.1',
            'X-Forwarded-Host': 'laptop.example.ts.net:8443',
            'Tailscale-User-Login': 'owner@example.com',
            'Origin': 'https://laptop.example.ts.net:8443',
        }
        with urlopen(Request(f'http://127.0.0.1:{phone_srv.server_address[1]}/api/state', headers=headers)) as resp:
            assert json.load(resp)['remote']['phone'] is True
    finally:
        desktop_srv.shutdown()
        desktop_srv.server_close()
        phone_srv.shutdown()
        phone_srv.server_close()
        app_on.jobs.close()
