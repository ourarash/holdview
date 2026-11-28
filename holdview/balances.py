"""Account slices and category balances, calculated before JSON conversion."""
from decimal import Decimal

from .store import digest

CATEGORIES = {'stock':'Stocks', 'etf':'ETFs', 'fund':'Funds', 'cash':'Cash & money market', 'unclassified':'Unclassified'}


def total_if_known(rows, field):
    return sum((r[field] for r in rows), Decimal(0)) if all(r[field] is not None for r in rows) else None


def scopes_for(portfolio):
    from .portfolio import pct
    accounts = portfolio['snapshot']['accounts']
    definitions = [('all', 'All accounts', accounts)]
    definitions += [(kind, label, [a for a in accounts if a['account_type']==kind]) for kind, label in [('taxable','Taxable accounts'), ('IRA','IRA accounts')]]
    definitions += [('account-'+digest(a['broker']+'\0'+a['account'])[:16], a['broker']+' · '+(a.get('nickname') or a.get('registration') or a['account']), [a]) for a in accounts]
    scopes = []
    full_total = portfolio['total'] if portfolio['values_complete'] else None
    for key, label, selected in definitions:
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
        scopes.append({'key':key,'label':label,'accounts':selected,'holdings':holdings,
            'total':total,'known_value':known,'values_complete':complete,'classifications_complete':classified,
            'categories':categories,'largest_stock':largest,'weight_total':pct(total,full_total)})
    return scopes
