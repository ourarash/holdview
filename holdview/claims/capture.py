"""One-page, anonymous, read-only capture; never an agent browser tool."""
import base64
import ipaddress
import socket
from urllib.parse import urljoin, urlparse, urlunparse

REDIRECTS = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 3


def public_url(value, *, check_dns=False, allow_loopback=False):
    p = urlparse(str(value))
    if p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password or p.port not in {None, 80, 443} and not allow_loopback:
        raise ValueError('This needs a public HTTP(S) post URL without credentials')
    host = p.hostname.casefold().rstrip('.')
    if not allow_loopback:
        if host in {'localhost'} or host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('This needs a public post URL, not a local service')
        try:
            addresses = [ipaddress.ip_address(host)]
        except ValueError:
            try:
                addresses = [ipaddress.ip_address(r[4][0]) for r in socket.getaddrinfo(host, p.port or 443)] if check_dns else []
            except OSError:
                raise ValueError('This needs a reachable public post address; paste its text or screenshot instead') from None
        if any(not addr.is_global for addr in addresses):
            raise ValueError('This needs a public post URL, not a private network address')
    return urlunparse(p._replace(fragment=''))


def capture_page(store, url, *, allow_loopback=False):
    url = public_url(url, check_dns=True, allow_loopback=allow_loopback)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ValueError('This needs browser capture support; paste the post text or screenshot instead') from None
    from .store import capture
    try:
        with sync_playwright() as driver:
            browser = driver.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1280, 'height': 960}, accept_downloads=False, service_workers='block')
            page = context.new_page()
            navigation = {'url': url, 'next': None, 'error': None}
            redirects = []
            def route(request_route):
                request = request_route.request
                try:
                    public_url(request.url, check_dns=True, allow_loopback=allow_loopback)
                    main = request.is_navigation_request()
                    if request.method not in {'GET', 'HEAD'} or main and (request.frame != page.main_frame or request.url.split('#')[0] != navigation['url']):
                        return request_route.abort()
                    # Browser redirect chains bypass subsequent route callbacks. Fetch
                    # one hop at a time so a public URL cannot redirect to a local one.
                    response = request_route.fetch(max_redirects=0, timeout=15_000)
                    address = request.url
                    for hop in range(MAX_REDIRECTS + 1):
                        if response.status not in REDIRECTS:
                            return request_route.fulfill(response=response)
                        location = response.headers.get('location')
                        if not location:
                            raise ValueError('This needs a redirect with a destination URL; paste the post instead')
                        target = public_url(urljoin(address, location), check_dns=True, allow_loopback=allow_loopback)
                        if main:
                            if len(redirects) >= MAX_REDIRECTS or target in [url, *redirects]:
                                raise ValueError('This needs a direct post URL: the link has too many redirects')
                            navigation['next'] = target
                            # Finish this navigation without rendering the redirect;
                            # the outer loop opens only the validated destination.
                            return request_route.fulfill(status=200, content_type='text/html', body='')
                        if hop == MAX_REDIRECTS:
                            return request_route.abort()
                        address = target
                        response = request_route.fetch(url=address, max_redirects=0, timeout=15_000)
                except Exception as exc:
                    if request.is_navigation_request() and isinstance(exc, ValueError):
                        navigation['error'] = str(exc)
                        return request_route.fulfill(status=400, content_type='text/html', body='')
                    return request_route.abort()
            context.route('**/*', route)
            page.on('dialog', lambda dialog: dialog.dismiss())
            while True:
                response = page.goto(navigation['url'], wait_until='domcontentloaded', timeout=25_000)
                if navigation['error']:
                    raise ValueError(navigation['error'])
                if not navigation['next']:
                    break
                navigation['url'] = navigation['next']
                navigation['next'] = None
                redirects.append(navigation['url'])
            page.wait_for_timeout(1200)
            text = page.locator('body').inner_text(timeout=5000)
            wall = page.locator('input[type=password]').count() or response and response.status in {401, 403, 429}
            if wall or not text.strip():
                raise ValueError('This needs the post text or a screenshot from your signed-in browser. No sign-in was attempted.')
            metadata = page.locator('meta[property],meta[name],time[datetime]').evaluate_all(
                '(nodes)=>nodes.map(n=>({name:n.getAttribute("property")||n.getAttribute("name")||"time",value:n.content||n.dateTime})).slice(0,80)')
            metadata.append({'name':'capture_text_truncated','value':len(text)>80_000})
            if redirects and not allow_loopback:
                metadata.extend([{'name':'resolved_url','value':navigation['url']}, {'name':'redirects','value':redirects}])
            image = 'data:image/png;base64,'+base64.b64encode(page.screenshot(full_page=False)).decode()
            browser.close()
        # URL validation already happened above; local fixture captures use no source URL.
        return capture(store, {'url': '' if allow_loopback else url, 'text': text[:80_000], 'image': image,
                               'method': 'one-page browser capture', 'metadata': metadata})
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('This needs pasted post text or a screenshot; the one-page browser capture was unavailable') from exc
