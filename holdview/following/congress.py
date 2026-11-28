"""Agent-proposed PDF rows, checked against source text and confirmed by the owner."""
import json
import re
from collections import Counter
from urllib.parse import urlsplit

from .parsers import day, numeric
from .service import load, save, retain
from ..research import pdf_pages
from ..store import digest, now

TASK = '''Read the ONE selected official Congressional transaction PDF. Return one fenced holdview-congress JSON array.
Each row needs member (exact name), chamber (house/senate), owner (self/spouse/dependent/joint/unavailable),
ticker (explicit reported symbol or null, never infer from a company name), security (reported name),
type (buy/sell/exchange), traded and disclosed dates (YYYY-MM-DD), amount_lower and amount_upper
(decimal dollar strings; upper may be null for a source's open-ended range), page (physical page number),
quote (an exact short source passage from that page), and range_label (the original reported amount range).
Preserve ranges; never substitute a midpoint or share count. If a required date/range is not given, explain
what is needed instead of guessing. Rows are proposals only; the user confirms them before they enter Following.
No web browsing, trade instructions or PDF regex extraction. The source URL is supplied separately by the user.
'''


def official_url(value):
    parsed = urlsplit(str(value))
    if (parsed.scheme != 'https' or parsed.hostname not in {'disclosures-clerk.house.gov', 'efdsearch.senate.gov'}
            or parsed.username or parsed.password or parsed.port not in {None, 443} or parsed.path in {'', '/', '/search/'}):
        raise ValueError('This needs the specific official House or Senate filing URL')
    return str(value)


def candidates(store, answer, attachment, source):
    source = official_url(source)
    path = attachment['path']
    original = store.path(path)
    checksum = digest(original.read_bytes())
    if attachment.get('hash') and attachment['hash'] != checksum:
        raise ValueError('This needs the unchanged original PDF')
    marker = '```holdview-congress\n'
    try:
        raw = answer.split(marker, 1)[1].lstrip()
        rows, end = json.JSONDecoder().raw_decode(raw)
        if not raw[end:].lstrip().startswith('```') or not isinstance(rows, list) or not 1 <= len(rows) <= 300:
            raise ValueError()
    except (ValueError, IndexError, TypeError):
        raise ValueError('This needs one to 300 sourced transaction rows from the selected PDF') from None
    pages = {p['page']: ' '.join(p['text'].split()) for p in pdf_pages(store, path)}
    result, occurrences = [], Counter()
    for row in rows:
        try:
            member, security = row['member'].strip(), row['security'].strip()
            if not member or not security or len(member) > 200 or len(security) > 500:
                raise ValueError('This needs the reported member and security name')
            if row['chamber'] not in {'house', 'senate'} or row['owner'] not in {'self', 'spouse', 'dependent', 'joint', 'unavailable'}:
                raise ValueError('This needs a chamber and reported owner (or explicit unavailable)')
            if row['type'] not in {'buy', 'sell', 'exchange'}:
                raise ValueError('This needs a reported purchase, sale or exchange')
            traded, disclosed = day(row['traded']), day(row['disclosed'])
            if not traded <= disclosed <= store.today().isoformat():
                raise ValueError('This needs trade/disclosure dates in their reported order, not future dates')
            lower = numeric(row['amount_lower'])
            upper = numeric(row['amount_upper'], optional=True)
            if upper is not None and upper < lower:
                raise ValueError('This needs an ordered reported dollar range')
            symbol = row['ticker']
            if symbol is not None and not re.fullmatch(r'[A-Z0-9^][A-Z0-9.^-]{0,24}', symbol):
                raise ValueError('This needs the explicit reported ticker or null')
            quote = ' '.join(row['quote'].split())
            if type(row['page']) is not int or not 8 <= len(quote) <= 1600 or quote not in pages.get(row['page'], ''):
                raise ValueError('This needs an exact quote on the cited physical PDF page')
            label = row['range_label'].strip()
            if not label:
                raise ValueError('This needs the original amount-range label')
            if row['chamber'] == 'house' and urlsplit(source).hostname != 'disclosures-clerk.house.gov' or row['chamber'] == 'senate' and urlsplit(source).hostname != 'efdsearch.senate.gov':
                raise ValueError('This needs a filing URL for the stated chamber')
            item = {'source_kind': 'congress', 'person': member, 'person_id': digest(row['chamber']+member.casefold()),
                    'chamber': row['chamber'], 'owner': row['owner'], 'ticker': symbol, 'security': security,
                    'type': row['type'], 'traded': traded, 'disclosed': disclosed, 'amount_lower': str(lower),
                    'amount_upper': str(upper) if upper is not None else None, 'range_label': label,
                    'page': row['page'], 'quote': quote, 'pdf_path': path, 'pdf_hash': checksum,
                    'source_url': source, 'routine': False,
                    'verification': 'An agent proposed these fields. Source quote identity was checked; the owner must confirm the interpretation.'}
            fingerprint = digest(json.dumps(item, sort_keys=True))
            occurrence = occurrences[fingerprint]
            occurrences[fingerprint] += 1
            item['id'] = digest(fingerprint+':'+str(occurrence))
            result.append(item)
        except (KeyError, TypeError, AttributeError) as exc:
            raise ValueError('This needs every required sourced Congress field: '+str(exc)) from None
    return result


def propose(store, ident, rows):
    text = json.dumps({'id': ident, 'created': now(), 'rows': rows}, ensure_ascii=False, indent=2)
    path = 'following/congress-proposal-'+ident+'.json'
    store.write(path, text, immutable=True)
    index = load(store, 'congress-proposals', [])
    index.append({'id': ident, 'path': path, 'hash': digest(text), 'created': now(), 'rows': len(rows)})
    save(store, 'congress-proposals', index)


def confirm(store, ident, selected):
    item = next((p for p in load(store, 'congress-proposals', []) if p['id'] == ident), None)
    if not item or not isinstance(selected, list) or not selected or len(set(selected)) != len(selected):
        raise ValueError('This needs selected rows from an existing Congress proposal')
    raw = store.path(item['path']).read_bytes()
    if digest(raw) != item['hash']:
        raise ValueError('This needs the unchanged saved proposal')
    rows = json.loads(raw)['rows']
    if set(selected)-{r['id'] for r in rows}:
        raise ValueError('This needs row IDs from this proposal')
    accepted = [r for r in rows if r['id'] in selected]
    for row in accepted:
        if digest(store.path(row['pdf_path']).read_bytes()) != row['pdf_hash']:
            raise ValueError('This needs the unchanged cited original PDF')
    retain(store, [{**r, 'confirmed': now()} for r in accepted])
    cfg = load(store, 'settings', {})
    from .service import settings, save_settings
    cfg = settings(store)
    cfg['sources']['congress'] = True
    save_settings(store, cfg)
    return {'imported': len(accepted), 'message': 'Confirmed disclosed ranges saved; no trade was placed.'}
