"""Code-verified decision Option Cards extracted from briefs and reviews."""
from __future__ import annotations

import json
import re

from .brief_overview import plain
from .portfolio import pretrade

ACTIONS = {'hold', 'trim', 'add', 'sell', 'watch'}
PROMPT = '''
If the evidence supports concrete choices for the reader, append one fenced block tagged holdview-options
containing a JSON array of 2 to 4 distinct options (e.g., Option A, Option B, Option C):
[{"id":"A","title":"Short action title (max 100 chars)","action":"hold|trim|add|sell|watch",
"why":"One short sentence on why this option fits (max 220)","invalidation":"What would change your mind (max 220)",
"recheck_days":45,"recommended":true,"source_label":"e.g. BofA p. 2 or Saved brief",
"source_quote":"Optional verbatim 12-400 char quote from your answer or attached sources",
"trade":{"action":"sell|buy","broker":"Exact supplied broker","account":"Exact supplied account","shares":15,"price":235.82}}]
Omit "trade" unless proposing a concrete share count in an exact supplied account with an explicitly sourced price.
Never invent numbers, quotes, or lot IDs: the application verifies quotes and calculates exact weights/taxes in code.
'''


def _text(value, limit):
    if not isinstance(value, str):
        return ''
    cleaned = ' '.join(value.replace('<', '').replace('>', '').split())
    return cleaned[:limit]


def unpack(text):
    """Strip any holdview-options block from prose and parse its JSON payload."""
    pattern = r'```holdview-options\s*\n([\s\S]*?)(?:```|\Z)'
    blocks = list(re.finditer(pattern, text))
    body = re.sub(pattern, '', text).rstrip() + '\n'
    if not blocks:
        return body, [], None
    try:
        if len(blocks) != 1:
            raise ValueError('Use one holdview-options block')
        parsed = json.loads(blocks[0][1])
        if not isinstance(parsed, list):
            raise ValueError('holdview-options must be a JSON array')
        return body, parsed[:4], None
    except (ValueError, TypeError) as exc:
        return body, [], str(exc)


def _quote_verified(quote, body, fact_pack):
    needle = plain(quote)
    if len(needle) < 12:
        return False
    if needle in plain(body):
        return True
    for attachment in (fact_pack or {}).get('attachments') or []:
        if needle in plain(str(attachment.get('text') or '')):
            return True
    return False


def verify(store, raw_options, body, fact_pack, snapshot_id, ticker):
    """Verify option quotes against saved evidence and run code pretrade() math."""
    if not raw_options or not ticker:
        return [], []
    verified, notes = [], []
    seen_ids = set()
    for index, raw in enumerate(raw_options[:4]):
        if not isinstance(raw, dict):
            continue
        ident = _text(raw.get('id') or chr(65 + index), 8).upper()
        if not ident or ident in seen_ids:
            ident = chr(65 + index)
        seen_ids.add(ident)
        title = _text(raw.get('title'), 110)
        raw_action = str(raw.get('action') or '').strip().lower()
        action = 'add' if raw_action == 'buy' else raw_action
        why = _text(raw.get('why'), 240)
        if not title or action not in ACTIONS or not why:
            notes.append(f'Option {ident} skipped: needs title, valid action, and reason.')
            continue
        invalidation = _text(raw.get('invalidation'), 240)
        try:
            recheck_days = max(1, min(365, int(raw.get('recheck_days') or 45)))
        except (ValueError, TypeError):
            recheck_days = 45
        card = {
            'id': ident,
            'title': title,
            'action': action,
            'why': why,
            'invalidation': invalidation,
            'recheck_days': recheck_days,
            'recommended': bool(raw.get('recommended')),
            'source_label': _text(raw.get('source_label'), 60),
            'source_quote': '',
            'source_verified': False,
        }
        quote = str(raw.get('source_quote') or '').strip()
        if quote:
            if _quote_verified(quote, body, fact_pack):
                card['source_quote'] = quote[:400]
                card['source_verified'] = True
            else:
                notes.append(f'Option {ident}: source quote could not be matched verbatim.')
        trade = raw.get('trade')
        if isinstance(trade, dict):
            try:
                if store.snapshot()['id'] != snapshot_id:
                    raise ValueError('Portfolio changed during this run; re-check before acting')
                checked = pretrade(store, {**trade, 'ticker': ticker})
                card['trade'] = {k: trade[k] for k in ('action', 'broker', 'account', 'shares', 'price', 'lots') if k in trade}
                card['trade']['ticker'] = ticker
                card['pretrade'] = checked
            except (ValueError, TypeError, KeyError) as exc:
                card['trade_error'] = str(exc)
        verified.append(card)
    return verified, notes


def for_record(meta):
    options = (meta or {}).get('options')
    return options if isinstance(options, list) else []
