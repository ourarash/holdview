"""First-session setup, fixed review slices and code-rendered overview facts."""
from __future__ import annotations

import json
import os
import re
from decimal import Decimal

from .store import digest, markdown_record, now, read_record, uid

POLICY_FIELDS = {
    'horizon': 'Investment horizon', 'cash_needs': 'Cash needs',
    'target_allocation': 'Target allocation', 'loss_tolerance': 'Loss tolerance',
}
TAX_PREFERENCES = {
    'avoid_short_term': 'Avoid short-term capital gains; prefer long-term lots or IRA trims',
    'ira_first': 'Trim inside IRA first (zero immediate tax)',
    'weights_first': 'Prioritize position and sector caps fastest regardless of tax',
}
TAGS = {
    'concentration': 'Concentration', 'unrealized_loss': 'Unrealized loss',
    'unrealized_gain': 'Unrealized gain', 'tax_loss': 'Long-term loss lots',
    'near_long_term': 'Short-term lots nearing long-term',
    'policy_fit': 'Policy fit: agent judgment', 'missing_data': 'Missing data',
}


def account_key(accounts):
    return digest(json.dumps(sorted((a['broker'], a['account'], a['account_type']) for a in accounts)))


def sec_contact_ready(store):
    contact = str(store.settings().get('sec_user_agent') or os.environ.get('SEC_USER_AGENT', '')).strip()
    return bool(contact and '@' in contact and '\n' not in contact and '\r' not in contact)


def setup_state(store):
    from .balances import account_name
    policy, _ = read_record(store.path('AGENTS.md'))
    accounts = store.rows('accounts.csv')
    registrations = {(p['broker'], p['account']): p['registration'] for p in store.snapshot()['positions'] if p.get('registration')}
    confirmation = read_record(store.path('setup.md'))[0] if store.path('setup.md').exists() else {}
    policy_missing = [label for key, label in POLICY_FIELDS.items() if not policy.get(key) or str(policy[key]).strip().lower() in {'', 'unknown', 'not specified', "i'm not sure yet"}]
    confirmed = bool(accounts) and confirmation.get('accounts_hash') == account_key(accounts)
    # Preferences and SEC access are optional capabilities, not first-session gates.
    ready = bool(accounts) and all(a.get('account_type') in {'IRA', 'taxable'} for a in accounts)
    missing = [] if ready else ['imported accounts with Taxable or IRA types']
    tax_pref = str(policy.get('tax_preference') or '').strip()
    if tax_pref not in TAX_PREFERENCES:
        tax_pref = ''
    return {'ready': ready, 'policy_known': not policy_missing,
            'missing': missing, 'policy_missing': policy_missing,
            'policy': {k: policy.get(k, '') for k in POLICY_FIELDS},
            'tax_preference': tax_pref,
            'tax_preferences': TAX_PREFERENCES,
            'caps': {k: str(store.settings()[k]) for k in ('position_cap_pct', 'stock_sector_cap_pct')},
            'caps_confirmed': bool(confirmation.get('caps_confirmed')),
            'sec_ready': sec_contact_ready(store),
            'accounts_confirmed': confirmed,
            'accounts': [{**a, 'label': account_name(a, registrations),
                          'masked': '••••' + re.sub(r'^\W+', '', a['account'][-4:])} for a in accounts]}


def market_capabilities(store):
    """Return non-secret boolean flags indicating configured market & filing data providers."""
    return {
        'sec_ready': sec_contact_ready(store),
        'finnhub': bool(str(os.environ.get('FINNHUB_API_KEY', '') or '').strip()),
        'fmp': bool(str(os.environ.get('FMP_API_KEY', '') or '').strip()),
        'tiingo': bool(str(os.environ.get('TIINGO_API_KEY', '') or '').strip()),
    }


def save_sec_contact(store, data):
    contact = str(data.get('sec_user_agent') or '').strip()
    if '@' not in contact or len(contact.split()) < 2 or '\n' in contact or '\r' in contact:
        raise ValueError('this needs your name and contact email for SEC requests')
    with store.lock:
        settings, body = read_record(store.path('settings.md'))
        settings['sec_user_agent'] = contact
        store.write('settings.md', markdown_record(settings, body))
    return {'sec_ready': True}


def save_setup(store, data):
    from .portfolio import number
    from .store import DEFAULT_POLICY
    policy, body = read_record(store.path('AGENTS.md'))
    for key in POLICY_FIELDS:
        if key in data:
            value = str(data[key] or '').strip()
            policy[key] = 'unknown' if value.lower() in {'', 'unknown', 'not specified', "i'm not sure yet"} else value
    if 'tax_preference' in data:
        tax_pref = str(data.get('tax_preference') or '').strip()
        if tax_pref and tax_pref not in TAX_PREFERENCES:
            raise ValueError('Choose a supported tax preference')
        policy['tax_preference'] = tax_pref or 'unknown'
    for key in ('position_cap_pct', 'stock_sector_cap_pct'):
        try:
            value = number(data.get(key, store.settings()[key]))
            if not 0 < value <= 100:
                raise ValueError()
        except ValueError:
            raise ValueError('this needs a review threshold between 0 and 100 percent') from None
        policy[key] = str(value)
    accounts = store.rows('accounts.csv')
    supplied = data.get('accounts') or []
    if not accounts or not data.get('confirm_accounts') or account_key(accounts) != account_key(supplied):
        raise ValueError('this needs confirmation of the current imported accounts and their types')
    labels = {(a['broker'], a['account']): str(a.get('label') or '').strip() for a in supplied}
    supplied_by_key = {(a['broker'], a['account']): a for a in supplied}
    for a in accounts:
        source = supplied_by_key[a['broker'], a['account']]
        if 'owner' in source:
            a['owner'] = str(source.get('owner') or '').strip()
        if 'owner_group' in source:
            group = str(source.get('owner_group') or '').strip()
            if group not in {'', 'me', 'dependants'}:
                raise ValueError('Choose Me or Dependants for account ownership, or leave it not set')
            a['owner_group'] = group
        a['nickname'] = labels[a['broker'], a['account']] or a.get('nickname') or a.get('registration') or a['account']
    # Keep custom policy text; don't duplicate structured values in an editable body.
    if body == DEFAULT_POLICY.split('---\n', 2)[2].lstrip():
        body = '# Investment policy\n\nPreferences are recorded in the fields above. Unknown preferences remain unavailable; do not infer suitability. Position and sector thresholds are workspace defaults unless explicitly customized. All agent turns are read-only.'
    settings, settings_body = read_record(store.path('settings.md'))
    try:
        count = int(str(data.get('first_review_per_session', store.settings()['first_review_per_session'])))
        if not 1 <= count <= 20:
            raise ValueError()
    except (ValueError, TypeError):
        raise ValueError('this needs between 1 and 20 first reviews per session') from None
    settings['first_review_per_session'] = count
    confirmation = read_record(store.path('setup.md'))[0] if store.path('setup.md').exists() else {}
    caps_confirmed = confirmation.get('caps_confirmed', False) or any(k in data for k in ('position_cap_pct', 'stock_sector_cap_pct'))
    with store.lock:
        store.write('AGENTS.md', markdown_record(policy, body))
        store.write('settings.md', markdown_record(settings, settings_body))
        store.put_rows('accounts.csv', accounts, list(dict.fromkeys(k for a in accounts for k in a)))
        store.write('setup.md', markdown_record({'accounts_hash': account_key(accounts), 'created': now(), 'caps_confirmed': bool(caps_confirmed)}, '# Confirmed account setup'))
    return setup_state(store)


def save_goals(store, data):
    """Update investing preferences and optional review caps in AGENTS.md without re-confirming accounts."""
    from .portfolio import number
    from .store import DEFAULT_POLICY
    policy, body = read_record(store.path('AGENTS.md'))
    for key in POLICY_FIELDS:
        if key in data:
            value = str(data[key] or '').strip()
            policy[key] = 'unknown' if value.lower() in {'', 'unknown', 'not specified', "i'm not sure yet"} else value
    if 'tax_preference' in data:
        tax_pref = str(data.get('tax_preference') or '').strip()
        if tax_pref and tax_pref not in TAX_PREFERENCES:
            raise ValueError('Choose a supported tax preference')
        policy['tax_preference'] = tax_pref or 'unknown'
    confirmation = read_record(store.path('setup.md'))[0] if store.path('setup.md').exists() else {}
    caps_changed = False
    for key in ('position_cap_pct', 'stock_sector_cap_pct'):
        if key in data and str(data[key]).strip() != '':
            try:
                value = number(data[key])
                if not 0 < value <= 100:
                    raise ValueError()
            except ValueError:
                raise ValueError('this needs a review threshold between 0 and 100 percent') from None
            policy[key] = str(value)
            caps_changed = True
    if body == DEFAULT_POLICY.split('---\n', 2)[2].lstrip():
        body = '# Investment policy\n\nPreferences are recorded in the fields above. Unknown preferences remain unavailable; do not infer suitability. Position and sector thresholds are workspace defaults unless explicitly customized. All agent turns are read-only.'
    with store.lock:
        store.write('AGENTS.md', markdown_record(policy, body))
        if caps_changed and store.path('setup.md').exists():
            confirmation['caps_confirmed'] = True
            store.write('setup.md', markdown_record(confirmation, '# Confirmed account setup'))
    return setup_state(store)


def save_settings(store, data):
    """Unified Settings modal save: updates settings.md, AGENTS.md, and accounts.csv."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    from .portfolio import number
    from .store import DEFAULT_POLICY

    current_settings = store.settings()
    settings, settings_body = read_record(store.path('settings.md'))
    settings_changed = False

    int_ranges = {
        'first_review_per_session': (1, 20, 'first reviews per session'),
        'max_review_days': (1, 3650, 'max review days'),
        'tax_long_term_notice_days': (1, 365, 'long-term tax notice days'),
    }
    for key, (low, high, label) in int_ranges.items():
        if key not in data:
            continue
        try:
            raw_val = data[key]
            if isinstance(raw_val, bool):
                raise ValueError()
            value = int(str(raw_val).strip())
            if not low <= value <= high:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError(f'this needs {label} between {low} and {high}') from None
        settings[key] = value
        settings_changed = True

    if 'minor_position_pct' in data:
        try:
            value = number(data['minor_position_pct'])
            if not 0 <= value <= 50:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('this needs a minor position threshold between 0 and 50 percent') from None
        settings['minor_position_pct'] = float(value)
        settings_changed = True

    if 'price_move_pct' in data:
        try:
            value = number(data['price_move_pct'])
            if not 0 < value <= 100:
                raise ValueError()
        except (ValueError, TypeError):
            raise ValueError('this needs a price move alert between 0 and 100 percent') from None
        settings['price_move_pct'] = float(value)
        settings_changed = True

    if 'default_agent' in data:
        agent = str(data.get('default_agent') or '').strip().lower()
        if agent not in {'codex', 'claude', 'agy'}:
            raise ValueError('Choose Codex, Claude, or Agy as the default agent')
        settings['default_agent'] = agent
        settings_changed = True

    if 'price_source' in data:
        source = str(data.get('price_source') or '').strip().lower()
        if source not in {'local', 'yahoo', 'tiingo', 'fmp'}:
            raise ValueError('Choose a supported default price source')
        settings['price_source'] = source
        settings_changed = True

    if 'timezone' in data:
        tz = str(data.get('timezone') or '').strip()
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError('Choose a valid IANA time zone (for example, America/Los_Angeles)') from None
        settings['timezone'] = tz
        settings_changed = True

    if 'sec_user_agent' in data:
        contact = str(data.get('sec_user_agent') or '').strip()
        if contact and ('@' not in contact or len(contact.split()) < 2 or '\n' in contact or '\r' in contact):
            raise ValueError('this needs your name and contact email for SEC requests, or leave it blank')
        settings['sec_user_agent'] = contact
        settings_changed = True

    policy_keys = (*POLICY_FIELDS, 'tax_preference', 'position_cap_pct', 'stock_sector_cap_pct')
    policy_touched = any(k in data for k in policy_keys)
    policy = body = None
    caps_changed = False
    if policy_touched:
        policy, body = read_record(store.path('AGENTS.md'))
        for key in POLICY_FIELDS:
            if key in data:
                value = str(data[key] or '').strip()
                policy[key] = 'unknown' if value.lower() in {'', 'unknown', 'not specified', "i'm not sure yet"} else value
        if 'tax_preference' in data:
            tax_pref = str(data.get('tax_preference') or '').strip()
            if tax_pref and tax_pref not in TAX_PREFERENCES:
                raise ValueError('Choose a supported tax preference')
            policy['tax_preference'] = tax_pref or 'unknown'
        for key in ('position_cap_pct', 'stock_sector_cap_pct'):
            if key in data and str(data[key]).strip() != '':
                try:
                    value = number(data[key])
                    if not 0 < value <= 100:
                        raise ValueError()
                except (ValueError, TypeError):
                    raise ValueError('this needs a review threshold between 0 and 100 percent') from None
                if str(value) != str(current_settings.get(key)):
                    caps_changed = True
                policy[key] = str(value)
        if body == DEFAULT_POLICY.split('---\n', 2)[2].lstrip():
            body = '# Investment policy\n\nPreferences are recorded in the fields above. Unknown preferences remain unavailable; do not infer suitability. Position and sector thresholds are workspace defaults unless explicitly customized. All agent turns are read-only.'

    updated_accounts = None
    if 'accounts' in data:
        accounts = store.rows('accounts.csv')
        supplied = data.get('accounts') or []
        if not accounts or account_key(accounts) != account_key(supplied):
            raise ValueError('Imported accounts changed; reopen Settings and try again')
        supplied_by_key = {(a['broker'], a['account']): a for a in supplied}
        for a in accounts:
            source = supplied_by_key[a['broker'], a['account']]
            if 'owner' in source:
                a['owner'] = str(source.get('owner') or '').strip()
            if 'owner_group' in source:
                group = str(source.get('owner_group') or '').strip()
                if group not in {'', 'me', 'dependants'}:
                    raise ValueError('Choose Me or Dependants for account ownership, or leave it not set')
                a['owner_group'] = group
            label = str(source.get('label') or '').strip()
            a['nickname'] = label or a.get('nickname') or a.get('registration') or a['account']
        updated_accounts = accounts

    with store.lock:
        if settings_changed:
            store.write('settings.md', markdown_record(settings, settings_body))
        if policy_touched:
            store.write('AGENTS.md', markdown_record(policy, body))
        if updated_accounts is not None:
            store.put_rows('accounts.csv', updated_accounts, list(dict.fromkeys(k for a in updated_accounts for k in a)))
            confirmation = read_record(store.path('setup.md'))[0] if store.path('setup.md').exists() else {}
            store.write('setup.md', markdown_record({
                'accounts_hash': account_key(updated_accounts),
                'created': now(),
                'caps_confirmed': bool(confirmation.get('caps_confirmed', False) or caps_changed),
            }, '# Confirmed account setup'))
        elif caps_changed and store.path('setup.md').exists():
            confirmation = read_record(store.path('setup.md'))[0]
            confirmation['caps_confirmed'] = True
            store.write('setup.md', markdown_record(confirmation, '# Confirmed account setup'))

    return {'ok': True, 'setup': setup_state(store), 'settings': store.settings()}


def session_state(store, queue, holdings, *, restart=False, selection=None):
    path = store.path('session.md')
    saved = read_record(path)[0] if path.exists() else {}
    never = {q['ticker'] for q in queue if q['never_reviewed']}
    count = int(store.settings()['first_review_per_session'])
    if restart or not saved or saved.get('date') != store.today().isoformat() or (never and not saved.get('initialized')):
        saved = {'id': uid(), 'date': store.today().isoformat(), 'created': now(),
                 'initialized': bool(holdings),
                 'selected': [h['ticker'] for h in sorted(holdings, key=lambda h: h['value'], reverse=True) if h['ticker'] in never][:count]}
        store.write('session.md', markdown_record(saved, '# Weekly review session'))
    if selection is not None:
        eligible = {q['ticker'] for q in queue if not q['watchlist']}
        if not isinstance(selection, list) or not 1 <= len(selection) <= 5 or len(set(selection)) != len(selection) or not set(selection) <= eligible:
            raise ValueError('this needs 1–5 distinct imported holdings for this session')
        saved['selected'] = selection
        saved['picked'] = True
        store.write('session.md', markdown_record(saved, '# Weekly review session'))
    return {**saved, 'remaining': len(never), 'limit': count}


def overview_pack(store, position_state=None):
    from .portfolio import portfolio
    p = position_state if position_state is not None else portfolio(store, raw=True)
    facts = {}
    def fact(ticker, field, value, label):
        if value is not None:
            display = f'{Decimal(str(value)):,.2f}' if field in {'weight_total', 'weight_stocks', 'gain', 'value', 'cap', 'tax_loss'} else str(value)
            facts[f'{ticker}:{field}'] = {'ticker': ticker, 'field': field, 'value': str(value), 'display': display, 'label': label}
    for h in p['holdings']:
        if h['asset_type'] in {'cash', 'money_market'}:
            continue
        t = h['ticker']
        fact(t, 'weight_total', h['weight_total'], '% of total portfolio')
        fact(t, 'weight_stocks', h['weight_stocks'], '% of single stocks')
        fact(t, 'gain', h['gain'], 'Unrealized gain/loss ($)')
        fact(t, 'value', h['value'] if h['value_complete'] else None, 'Position value ($)')
        if h['asset_type'] == 'stock' and h['weight_total'] is not None and h['weight_total'] > Decimal(str(p['settings']['position_cap_pct'])):
            fact(t, 'cap', p['settings']['position_cap_pct'], 'Configured position threshold (% of total)')
        tax_lots = [l for l in h['lots'] if l['term'] == 'long' and l['gain'] is not None and l['gain'] < 0 and l['reconciled']]
        if tax_lots:
            fact(t, 'tax_loss', sum((l['gain'] for l in tax_lots), Decimal(0)), 'Unrealized loss in reconciled taxable long-term lots ($)')
        near = [l['days_to_long_term'] for l in h['lots'] if l['term'] == 'short' and l['days_to_long_term'] is not None and 0 < l['days_to_long_term'] <= 30 and l['reconciled']]
        if near:
            fact(t, 'near_long_term', min(near), 'Days until next reconciled short-term lot turns long-term')
        missing = []
        for field, known in [('cost basis', h['basis_complete']), ('price', h['value_complete']), ('unrealized gain/loss', h['gain'] is not None), ('asset classification', h['asset_type'] != 'unclassified'), ('sector', h['asset_type'] != 'stock' or h['sector'] != 'unclassified')]:
            if not known:
                missing.append(field)
        if missing:
            fact(t, 'missing_data', ', '.join(missing), 'Unavailable data')
    # Decimal strings throughout; compact arrays preserve the whole imported history.
    def compact(rows, columns):
        return {'columns': columns, 'rows': [[r.get(k, '') for k in columns] for r in rows]}
    payload = {'as_of': now(), 'policy': store.path('AGENTS.md').read_text(),
               'policy_status': setup_state(store), 'facts': facts,
               'positions': compact(p['holdings'], ['ticker', 'asset_type', 'shares', 'value', 'gain', 'weight_total', 'weight_stocks', 'sector']),
               'lots': compact([l for h in p['holdings'] for l in h['lots']], ['ticker', 'account', 'lot_id', 'shares', 'cost_basis', 'gain', 'term', 'days_to_long_term', 'reconciled']),
               'realized_history': compact(store.rows('realized.csv'), ['ticker', 'security_id', 'account', 'acquired', 'sold', 'shares', 'realized_gain', 'term']),
               'realized_history_status': {k: p['wash_sales'][k] for k in ('unknown_loss_sales', 'unresolved_realized_symbols')},
               'warnings': p['warnings']}
    # Account IDs are needed for per-account facts but avoid duplicating setup tables.
    payload['policy_status'] = {k: payload['policy_status'][k] for k in ('ready', 'policy_known', 'policy_missing', 'caps_confirmed', 'sec_ready')}
    from .signal_evidence import pack
    payload['signals'] = pack(store, p)
    from .following.service import facts as following_facts
    payload['following'] = following_facts(store)
    text = json.dumps(payload, default=str, ensure_ascii=False, separators=(',', ':'))
    from .file_catalog import input_signature
    return text, {'inputs_signature':input_signature(store), 'snapshot': p['snapshot']['id'], 'policy_hash': digest(payload['policy']), 'facts': facts}


def verify_overview(answer, facts, *, allow_policy_fit=True):
    try:
        raw = answer.split('```holdview-overview\n', 1)[1].split('```', 1)[0]
        rows = json.loads(raw)['ranked']
        if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
            raise ValueError()
        seen = set()
        for row in rows:
            ticker = row['ticker']
            if ticker in seen or not row['fact_ids'] or not row['reason_tags']:
                raise ValueError()
            seen.add(ticker)
            for key in row['fact_ids']:
                if facts[key]['ticker'] != ticker:
                    raise ValueError()
            for tag in row['reason_tags']:
                if tag not in TAGS or (tag == 'policy_fit' and not allow_policy_fit):
                    raise ValueError()
                needed = {'concentration': 'cap', 'tax_loss': 'tax_loss', 'near_long_term': 'near_long_term', 'missing_data': 'missing_data'}.get(tag)
                if needed and f'{ticker}:{needed}' not in row['fact_ids']:
                    raise ValueError()
                if tag in {'unrealized_gain', 'unrealized_loss'}:
                    gain = Decimal(facts[f'{ticker}:gain']['value'])
                    if f'{ticker}:gain' not in row['fact_ids'] or (gain <= 0 if tag == 'unrealized_gain' else gain >= 0):
                        raise ValueError()
        # Ignore all free text and extra model fields: every displayed number comes from code.
        return [{'ticker': r['ticker'], 'reason_tags': r['reason_tags'], 'facts': [facts[k] for k in dict.fromkeys(r['fact_ids'])]} for r in rows]
    except (IndexError, KeyError, TypeError, ValueError, ArithmeticError):
        raise ValueError('this needs an overview citing valid code-calculated fact IDs; no unverified numeric claims were saved') from None


def overview_markdown(ranked):
    lines = ['# Portfolio overview', '', 'Ranking is agent judgment. All displayed figures are rendered by code from frozen source data. Missing data stays unavailable.', '']
    for i, row in enumerate(ranked, 1):
        lines += [f"## {i}. {row['ticker']}", '', ' · '.join(TAGS[t] for t in row['reason_tags']), '']
        for f in row['facts']:
            lines.append(f"- {f['label']}: {f['display']}")
        lines.append('')
    return '\n'.join(lines)
