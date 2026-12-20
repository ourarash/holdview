"""Account slices and category balances, calculated before JSON conversion."""
import re
from decimal import Decimal

from .store import digest

CATEGORIES = {'stock':'Stocks', 'etf':'ETFs', 'fund':'Funds', 'cash':'Cash & money market', 'unclassified':'Unclassified'}


def total_if_known(rows, field):
    return sum((r[field] for r in rows), Decimal(0)) if all(r[field] is not None for r in rows) else None


# What an account is, from the broker's own account name; the first match wins.
KINDS = [
    (r'\bROTH\b', 'Roth IRA'), (r'\bROLLOVER\b', 'Rollover IRA'), (r'\bSEP\b', 'SEP IRA'), (r'\bSIMPLE\b', 'SIMPLE IRA'),
    (r'\bHSA\b|HEALTH SAVINGS', 'Health savings account'), (r'401\s*\(?A\)?', '401(a) plan'), (r'401\s*\(?K\)?', '401(k) plan'),
    (r'403\s*\(?B\)?', '403(b) plan'), (r'\b457\b', '457 plan'), (r'\bIRA\b', 'IRA'), (r'\bCMA\b', 'Cash management account'),
    (r'\bJOINT\b|\bJTWROS\b', 'Joint brokerage'), (r'\bTRUST\b', 'Trust'), (r'\bCUSTODIAL\b|\bUTMA\b|\bUGMA\b', 'Custodial'),
    (r'\bINDIVIDUAL\b', 'Individual brokerage'), (r'EQUITY AWARD', 'Stock awards (RSUs)'),
]


def account_name(account, registrations=None):
    return account.get('nickname') or account.get('registration') or (registrations or {}).get((account['broker'], account['account'])) or account['account']


def account_kind(account, name=''):
    text = ' '.join([name, account.get('registration', '')]).upper()
    kind = next((label for pattern, label in KINDS if re.search(pattern, text)), '')
    if not kind and account['broker'] == 'Fidelity' and account['account'].isdigit() and len(account['account']) <= 6:
        kind = 'Workplace plan'  # Fidelity's NetBenefits plans use short plan numbers and the employer's name.
    kind = kind or ('Taxable brokerage' if account['account_type'] == 'taxable' else 'Retirement account')
    # TOD: transfer on death, passed to named beneficiaries without probate. Taxed like any individual account.
    # Schwab calls the same thing "Designated Beneficiary".
    return kind + ', transfer on death' if re.search(r'\bTOD\b|DESIGNATED BENE', text) else kind


def tax_bucket(account):
    """Tax treatment for internal trades; an explicit account override wins."""
    override = account.get('tax_bucket') or ''
    if override:
        if override not in {'taxable', 'tax_free', 'tax_deferred'}:
            raise ValueError('Choose taxable, tax_free or tax_deferred for tax_bucket')
        return override
    kind = account_kind(account, account.get('registration') or account.get('account', '')).lower()
    if 'roth' in kind or 'health savings' in kind:
        return 'tax_free'
    if account.get('account_type') == 'IRA' or any(s in kind for s in ('ira', '401(', '403(', '457', 'workplace', 'retirement')):
        return 'tax_deferred'
    return 'taxable'


def scopes_for(portfolio):
    from .portfolio import pct
    accounts = portfolio['snapshot']['accounts']
    # Older imports kept the account's name only on its holdings; use it so the picker never shows a bare number.
    registrations = {(r['broker'], r['account']): r['registration'] for h in portfolio['holdings'] for r in h['accounts'] if r.get('registration')}
    brokers = list(dict.fromkeys(a['broker'] for a in accounts))
    definitions = [('all', 'All accounts', accounts, {'group': 'all'})]
    definitions += [(kind, label, [a for a in accounts if a['account_type']==kind], {'group': 'type'}) for kind, label in [('taxable','Taxable accounts'), ('IRA','Retirement accounts')]]
    if len(brokers) > 1:
        definitions += [('broker-'+digest(b)[:12], b, [a for a in accounts if a['broker'] == b], {'group': 'broker'}) for b in brokers]
    for a in accounts:
        name = account_name(a, registrations)
        definitions.append(('account-'+digest(a['broker']+'\0'+a['account'])[:16], a['broker']+' · '+name, [a],
                            {'group': 'account', 'name': name, 'broker': a['broker'], 'kind': account_kind(a, name),
                             'account_type': a['account_type'],
                             # An account kept under its name (not a number) has nothing to mask.
                             'masked': '••' + re.sub(r'^\W+', '', a['account'][-4:]) if any(c.isdigit() for c in a['account']) and a['account'] != name else ''}))
    scopes = []
    full_total = portfolio['total'] if portfolio['values_complete'] else None
    for key, label, selected, extra in definitions:
        included = {(a['broker'],a['account']) for a in selected}
        holdings = []
        for h in portfolio['holdings']:
            rows = [a for a in h['accounts'] if (a['broker'],a['account']) in included]
            if not rows:
                continue
            # Sum the broker/lot-derived gain directly: missing reported gains stay unavailable.
            row = {k:h[k] for k in ('ticker','asset_type','description','price','sector')}
            row.update(shares=total_if_known(rows,'shares'), value=total_if_known(rows,'value'),
                       known_value=sum((a['value'] for a in rows if a['value'] is not None),Decimal(0)),
                       gain=total_if_known(rows,'gain'), cost_basis=total_if_known(rows,'cost_basis'),
                       accounts=[{k:a[k] for k in ('broker','account','account_type')} for a in rows])
            row['value_complete'] = row['value'] is not None
            row['weight_total'] = pct(row['value'],full_total)
            row['weight_stocks'] = pct(row['value'],portfolio['stocks']) if row['asset_type']=='stock' else None
            holdings.append(row)
        complete = bool(holdings) and all(h['value_complete'] for h in holdings)
        total = total_if_known(holdings,'value') if complete else None
        known = sum((h['known_value'] for h in holdings),Decimal(0))
        holdings.sort(key=lambda h:h['value'] if h['value'] is not None else Decimal('-Infinity'),reverse=True)
        classified = all(h['asset_type'] in {'stock','etf','fund','cash','money_market'} for h in holdings)
        for h in holdings:
            h['weight_scope'] = pct(h['value'],total)
        categories = []
        for kind, name in CATEGORIES.items():
            rows = [h for h in holdings if ('cash' if h['asset_type']=='money_market' else h['asset_type'] if h['asset_type'] in CATEGORIES else 'unclassified')==kind]
            value = total_if_known(rows,'value')
            # Known category buckets plus Unclassified reconcile to the scope total.
            # Empty unresolved categories must not masquerade as a known zero balance.
            available = bool(holdings) and (bool(rows) or classified)
            categories.append({'kind':kind,'label':name,'value':value if available else None,
                'weight_scope':pct(value,total) if available else None,'count':len(rows),
                'partial':not classified and kind!='unclassified'})
        candidates = [h for h in holdings if h['asset_type']=='stock']
        largest = max(candidates,key=lambda h:h['value'],default=None) if classified and complete else None
        scopes.append({**extra,'key':key,'label':label,'accounts':selected,'holdings':holdings,
            'total':total,'known_value':known,'values_complete':complete,'classifications_complete':classified,
            'categories':categories,'largest_stock':largest,'weight_total':pct(total,full_total)})
    return scopes
