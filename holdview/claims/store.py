"""Append-only claim revisions, people, captures and evaluations."""
import base64
import json
import re
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

from ..indicators.core import dec
from ..store import digest, now, uid
from .quotes import contains_quote


def records(store, name):
    return [json.loads(r['json']) for r in store.rows('claims/'+name+'.csv')]


def append(store, name, value):
    store.path('claims/_').parent.mkdir(parents=True, exist_ok=True)
    store.append('claims/'+name+'.csv', {'id': value['id'], 'created': value.get('created', now()),
                                       'json': json.dumps(value, sort_keys=True, default=str)})
    return value


def timestamp(value):
    try:
        text = str(value).strip()
        friendly = re.fullmatch(r'(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?) (ET|PT|EST|EDT|PST|PDT|UTC|GMT)',text)
        if friendly:
            local, zone = datetime.fromisoformat(friendly[1]), friendly[2]
            if zone in {'ET','PT'}:
                tz = ZoneInfo('America/New_York' if zone=='ET' else 'America/Los_Angeles')
                dt = local.replace(tzinfo=tz)
                if dt.utcoffset()!=local.replace(tzinfo=tz,fold=1).utcoffset() or dt.astimezone(timezone.utc).astimezone(tz).replace(tzinfo=None)!=local:
                    raise ValueError()
            else:
                dt = local.replace(tzinfo=timezone(timedelta(hours={'EST':-5,'EDT':-4,'PST':-8,'PDT':-7,'UTC':0,'GMT':0}[zone])))
        else:
            dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            raise ValueError()
        if dt > datetime.now(timezone.utc):
            raise ValueError()
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        raise ValueError('This needs the original post time, including its UTC offset') from None


def capture(store, data):
    from .capture import public_url
    url = public_url(data['url']) if data.get('url') else ''
    text = str(data.get('text') or '').strip()
    if len(text) > 80_000:
        raise ValueError('This needs a post shorter than 80,000 characters')
    picture = data.get('image') or ''
    if not text and not picture:
        raise ValueError('This needs the post text or a screenshot')
    ident = uid()
    image_path = ''
    if picture:
        try:
            header, encoded = picture.split(',', 1)
            raw = base64.b64decode(encoded, validate=True)
            png = header == 'data:image/png;base64' and raw.startswith(b'\x89PNG\r\n\x1a\n')
            jpg = header in {'data:image/jpeg;base64', 'data:image/jpg;base64'} and raw.startswith(b'\xff\xd8\xff')
            if not (png or jpg) or len(raw) > 8_000_000:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('This needs a PNG or JPEG screenshot smaller than 8 MB') from None
        image_path = f'claims/captures/{ident}.'+('png' if png else 'jpg')
        target = store.path(image_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as f:
            f.write(raw)
    value = {'id': ident, 'created': now(), 'url': url, 'text': text, 'image': image_path,
             'image_hash': digest(raw) if picture else '', 'method': data.get('method', 'pasted'),
             'metadata': data.get('metadata', {}), 'coverage': 'Logged by you: may not include all their calls'}
    store.write(f'claims/captures/{ident}.json', json.dumps(value, sort_keys=True), immutable=True)
    return append(store, 'captures', {**value, 'hash': digest(json.dumps(value, sort_keys=True))})


def get_capture(store, ident):
    value = next((r for r in records(store, 'captures') if r['id'] == ident), None)
    if not value:
        raise ValueError('This needs a saved post capture')
    raw = store.path(f'claims/captures/{ident}.json').read_text()
    if digest(raw) != value['hash'] or (value['image'] and digest(store.path(value['image']).read_bytes()) != value['image_hash']):
        raise ValueError('This needs the unchanged original post capture')
    return value


def claims(store):
    latest = {}
    for row in records(store, 'claims'):
        latest[row['root_id']] = row
    return list(latest.values())


def get_claim(store, ident):
    value = next((r for r in claims(store) if r['root_id'] == ident or r['id'] == ident), None)
    if not value:
        raise ValueError('This needs a saved claim')
    get_capture(store, value['capture_id'])
    return value


def known_ticker(store, ticker):
    if not re.fullmatch(r'[A-Z^][A-Z0-9.^-]{0,24}', ticker):
        return False
    from ..price_cache import active_rows
    return bool(active_rows(store, ticker) or any(r['ticker'] == ticker for r in store.rows('filings/tickers.csv')) or
                any(r['ticker'] == ticker and r.get('active_ticker', 'true') != 'false' for r in store.snapshot()['positions']))


def confirm(store, data):
    with store.lock:
        cap = get_capture(store, data.get('capture_id'))
        quote = str(data.get('quote') or '').strip()
        # A screenshot-only quote is explicitly owner-transcribed, never code-certified OCR.
        if not quote or len(quote)>4000 or (cap['text'] and not contains_quote(cap['text'], quote)):
            raise ValueError('This needs an exact quote from the saved post text')
        if not cap['text'] and not data.get('transcription_confirmed'):
            raise ValueError('This needs confirmation of the screenshot transcription')
        posted = timestamp(data.get('posted_at')).isoformat()
        author, platform = (str(data.get(k) or '').strip() for k in ('author', 'platform'))
        if not author or not platform or max(len(author),len(platform))>100:
            raise ValueError('This needs the author and platform')
        direction, kind = data.get('direction'), data.get('type')
        if direction not in {'Long', 'Short', 'Avoid', 'Neutral'} or kind not in {'Fundamental', 'Technical', 'Hype', 'Event'}:
            raise ValueError('This needs a direction and claim type')
        symbols = data.get('tickers') or []
        if isinstance(symbols, str):
            symbols = [s.upper().strip() for s in symbols.split(',') if s.strip()]
        if not isinstance(symbols, list) or len(symbols) > 10:
            raise ValueError('This needs at most ten explicit tickers')
        symbols = list(dict.fromkeys(str(s).upper().strip() for s in symbols))
        reason = str(data.get('unscorable_reason') or '').strip()[:500]
        options = data.get('options_mode', 'none')
        if options not in {'none', 'unscorable', 'underlying'}:
            raise ValueError('This needs an explicit options treatment')
        if options == 'unscorable':
            reason = reason or 'Options/leverage payoff is not measured by stock prices'
        if direction == 'Neutral':
            reason = reason or 'No testable direction'
        if not symbols and not reason:
            raise ValueError('This needs a ticker, or an explicit unscorable reason')
        for symbol in symbols:
            if not known_ticker(store, symbol):
                raise ValueError('This needs a verified ticker: '+symbol+'. Open its chart to load price history first.')
        benchmark = str(data.get('benchmark') or 'SPY').upper().strip()
        if benchmark != 'SPY' and not known_ticker(store, benchmark):
            raise ValueError('This needs a verified stated benchmark: '+benchmark)
        vague = not data.get('horizon_count') or bool(data.get('vague'))
        count, unit = data.get('horizon_count') or (1 if kind == 'Technical' else 6), data.get('horizon_unit') or 'months'
        try:
            if int(count) != dec(count) or not 1 <= int(count) <= 365 or unit not in {'days', 'weeks', 'months'}:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('This needs a horizon of 1–365 days, weeks or months') from None
        target, stop = dec(data.get('target')), dec(data.get('stop'))
        target_kind = data.get('target_kind', 'price')
        chart_interval = data.get('chart_interval') or None
        if chart_interval not in {None,'1m','5m','15m','1h','1d','1wk','1mo'}:
            raise ValueError('This needs a supported stated chart interval')
        if target_kind not in {'price', 'percent'} or (target is not None and (target <= 0 if target_kind == 'price' else target <= -100)) or (stop is not None and stop <= 0):
            raise ValueError('This needs a positive stop/price target, or a percent target above −100%')
        old = get_claim(store, data['correction_of']) if data.get('correction_of') else None
        if old and data.get('expected_revision') != old['id']:
            raise ValueError('This needs the latest claim revision before saving a correction')
        if old and (len(symbols) > 1 or not data.get('correction_reason')):
            raise ValueError('This needs one corrected claim and a correction reason')
        people = records(store, 'people')
        person_id = data.get('person_id') or next((p['person_id'] for p in reversed(people)
                        if p['author'].casefold() == author.casefold() and p['platform'].casefold() == platform.casefold()), uid())
        if data.get('person_id') and not any(p['person_id'] == person_id for p in people):
            raise ValueError('This needs an existing person to link this handle')
        if any(p['person_id'] != person_id and p['author'].casefold()==author.casefold() and p['platform'].casefold()==platform.casefold() for p in people):
            raise ValueError('This handle is already tracked under another person; this needs an explicit person merge')
        if not any(p['person_id'] == person_id and p['author'] == author and p['platform'] == platform for p in people):
            append(store, 'people', {'id': uid(), 'person_id': person_id, 'author': author, 'platform': platform,
                                     'created': now(), 'coverage': cap['coverage']})
        group, output = old['claim_group_id'] if old else cap['id'], []
        for symbol in symbols or ['']:
            ident = uid()
            value = {'id': ident, 'root_id': old['root_id'] if old else ident, 'replaces': old['id'] if old else '',
                     'correction_reason': str(data.get('correction_reason') or ''), 'created': now(), 'capture_id': cap['id'],
                     'claim_group_id': group, 'person_id': person_id, 'author': author, 'platform': platform, 'ticker': symbol,
                     'direction': direction, 'type': kind, 'posted_at': posted, 'quote': quote, 'url': cap['url'],
                     'horizon_count': int(count), 'horizon_unit': unit, 'vague': vague, 'target': str(target) if target is not None else None,
                     'target_kind': target_kind, 'stop': str(stop) if stop is not None else None, 'options_mode': options,
                     'unscorable_reason': reason, 'benchmark': benchmark, 'chart_interval':chart_interval}
            fields = [k for k in value if k not in {'id','root_id','created','replaces','correction_reason'}]
            duplicate = next((r for r in claims(store) if not old and all(r.get(k)==value[k] for k in fields)), None)
            output.append(duplicate or append(store, 'claims', value))
        return {'claims': output}


def facts(store, ticker=None):
    rows = sorted([r for r in claims(store) if not ticker or r['ticker']==ticker],key=lambda r:r['posted_at'],reverse=True)
    return {'label':'User-logged public claims, not verified facts or trading instructions',
            'items':[{**r,'capture_hash':get_capture(store,r['capture_id'])['hash']} for r in rows[:10]],
            'omitted_older_claims':max(0,len(rows)-10),
            'coverage':'Selected by the owner; not a complete record. Assess the original claim against independent dated evidence.'}


def signature(store, ticker):
    return digest(json.dumps(facts(store,ticker),sort_keys=True))
