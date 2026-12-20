"""Complete portfolio events, before Home's presentation limits."""
from datetime import date, timedelta

from .portfolio import out, portfolio
from .store import digest


def portfolio_events(store, position_state=None, *, today=None, kinds=None):
    from .filing_facts import enrich
    from .news import load_news_record
    from .news_feed import load_seen_state

    p = position_state if position_state is not None else portfolio(store, raw=True)
    today = today or store.today()
    owned = {h['ticker']: h for h in p['holdings'] if h.get('asset_type') not in {'cash', 'money_market'}}
    enabled = {'position', 'filing', 'news', 'cap', 'tax_lot'} if kinds is None else set(kinds)
    last_visit = (load_seen_state(store).get('last_visit_at') or '') if 'news' in enabled else ''
    result = []

    def event(ticker, kind, date, title, badge, score, **extra):
        result.append(dict(ticker=ticker, kind=kind, date=date, title=title, badge=badge,
                           _score=score + float(owned[ticker].get('weight_total') or 0) * .5,
                           url='', accounts=[], **extra))

    for change in (p.get('changes') or []) if 'position' in enabled else []:
        ticker = change.get('ticker')
        if ticker in owned:
            identity = digest(str(sorted(change.items())))[:24]
            accounts = p.get('snapshot', {}).get('accounts', [])
            dates = [a['as_of'] for a in accounts if a.get('as_of') and (not change.get('account') or a['account'] == change['account'])]
            changed_on = max(dates, default='') or str(p.get('snapshot', {}).get('created') or today.isoformat())[:10]
            event(ticker, 'position', changed_on, change.get('detail', 'Position changed'), 'Position', 95,
                  event_id=identity)
    cache = {}
    for filing in sorted(store.rows('filings/events.csv'), key=lambda f: str(f.get('filed') or f.get('date') or ''), reverse=True) if 'filing' in enabled else []:
        ticker = filing.get('ticker')
        if ticker not in owned:
            continue
        filed = str(filing.get('filed') or filing.get('date') or '')[:10]
        try:
            filed_on = date.fromisoformat(filed)
        except ValueError:
            continue
        if not today - timedelta(days=7) <= filed_on <= today:
            continue
        facts = enrich(store, filing, cache)
        event(ticker, 'filing', filed, facts['label'], filing.get('form', 'SEC'),
              97 if facts['serious'] else 70 if facts['routine'] else 90,
              accession=filing.get('accession') or digest(str(sorted(filing.items())))[:24],
              label=facts['label'], numbers=facts['numbers'], routine=facts['routine'],
              serious=facts['serious'], form=filing.get('form', 'SEC'), source_url=filing.get('url', ''))
    for ticker, holding in owned.items():
        rec = load_news_record(store, ticker) if 'news' in enabled else {'items': []}
        items = [it for it in rec['items'] if str(it.get('published') or '')[:10] >= (today - timedelta(days=3)).isoformat()]
        if items:
            new = [it for it in items if last_visit and str(it.get('first_seen_at') or it.get('fetched_at') or '') > last_visit]
            top = (new or items)[0]
            day = str(top.get('published') or today.isoformat())[:10]
            event(ticker, 'news', day, str(top.get('title') or '')[:140],
                  f'{len(new)} new' if new else f'+{len(items)-1} more' if len(items) > 1 else 'News',
                  92 if new else 80, is_new=bool(new), count=len(items), event_id=day,
                  source_url=top.get('url', ''))
        weight = holding.get('weight_total')
        cap = p.get('settings', store.settings())['position_cap_pct']
        if 'cap' in enabled and holding.get('asset_type') == 'stock' and weight is not None and float(weight) > float(cap):
            event(ticker, 'cap', today.isoformat(), f'{float(weight):.1f}% vs {float(cap):g}% cap', 'Over cap', 70)
        for lot in sorted(holding.get('lots') or [], key=lambda l: l.get('days_to_long_term') if l.get('days_to_long_term') is not None else 100000) if 'tax_lot' in enabled else []:
            days = lot.get('days_to_long_term')
            if lot.get('reconciled') and lot.get('term') == 'short' and days is not None and 0 < days <= 30:
                event(ticker, 'tax_lot', today.isoformat(), f'Short-term lot flips long-term in {days}d', f'{days}d LTCG', 75,
                      broker=lot['broker'], account=lot['account'], lot_id=lot['lot_id'], long_term_on=lot['long_term_on'])
    return out(result)
