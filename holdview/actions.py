"""Explainable action labels. These record prompts to review, never orders."""
from datetime import timedelta
from decimal import Decimal

from .portfolio import number, planned_acquisitions, recent_replacements
from .store import now


def tax_context(store, holding, *, today=None):
    """Known lots and exact-ticker buys only; no hypothetical sale quantity."""
    today = today or store.today()
    lots = holding.get('lots', [])
    taxable = [a for a in holding.get('accounts', []) if a['account_type'] == 'taxable']
    if not taxable:
        return [{'text': 'No imported taxable position', 'kind': 'context'}] if holding else []
    valid = [l for l in lots if l.get('reconciled') and l.get('term') in {'long', 'short'}]
    chips = []
    soon = sorted((l for l in valid if l['term'] == 'short' and l.get('days_to_long_term') is not None
                   and l['days_to_long_term'] <= int(store.settings().get('tax_long_term_notice_days', 30))),
                  key=lambda l: l['days_to_long_term'])
    if soon:
        first = soon[0]
        shares = sum((l['shares'] for l in soon if l['long_term_on'] == first['long_term_on']), Decimal(0))
        chips.append({'text': f"{shares:f} shares turn long-term in {first['days_to_long_term']} days",
                      'kind': 'tax', 'shares': shares, 'date': first['long_term_on']})
    gains = [l for l in valid if l['term'] == 'short' and l.get('gain') is not None and l['gain'] > 0]
    if gains:
        chips.append({'text': 'Short-term gains present; a sale estimate needs quantity and selected lots', 'kind': 'tax'})
    loss_lots = [l for l in valid if l.get('gain') is not None and l['gain'] < 0]
    buys = recent_replacements(loss_lots, store.rows('transactions.csv'), today)
    if buys:
        latest = max(t['date'] for t in buys)
        chips.append({'text': f'A loss sale could conflict with an imported buy/DRIP on {latest}',
                      'kind': 'wash', 'buy_date': latest})
    soon_buys = [r for r in planned_acquisitions(store, holding['ticker'])
                 if today.isoformat() <= r['date'] <= (today+timedelta(days=30)).isoformat()] if loss_lots else []
    if soon_buys:
        chips.append({'text': f"A loss sale could conflict with the {soon_buys[0]['kind']} on {soon_buys[0]['date']}",
                      'kind': 'wash', 'buy_date': soon_buys[0]['date']})
    if not lots or any(not a.get('lots_match') or not a.get('lots_fresh') for a in taxable):
        chips.append({'text': 'Lot-level tax checks unavailable: this needs current reconciled tax lots', 'kind': 'unavailable'})
    if not chips:
        chips.append({'text': 'Sale tax estimate needs quantity and selected lots', 'kind': 'context'})
    chips.append({'text': 'Wash-sale checks cover exact tickers in imported accounts and upcoming dates you entered; other future buys are unknown', 'kind': 'coverage'})
    return chips


def action_for(store, ticker, p, technical=None):
    """Rules > sourced events > explicit review > directional trend tiebreaker.

    Within rules, a cap breach takes precedence; due triggers remain visible.
    A technical reading alone may only switch Hold and Watch.
    """
    h = next((h for h in p['holdings'] if h['ticker'] == ticker), {})
    queue = next((q for q in p['queue'] if q['ticker'] == ticker), {})
    settings = p['settings']
    chips, unavailable = [], []
    cap = number(settings['position_cap_pct'])
    if h.get('asset_type') == 'stock' and h.get('weight_total') is not None:
        if h['weight_total'] > cap:
            chips.append({'kind': 'rule', 'text': f"Position {h['weight_total']:.2f}% exceeds your {cap:f}% cap",
                          'value': h['weight_total'], 'cap': cap, 'basis': '% of total portfolio'})
    elif h:
        if h.get('asset_type') == 'unclassified' or h.get('weight_total') is None:
            unavailable.append('Position check needs a sourced asset category and complete position values')
    sector = next((s for s in p['sectors'] if s['sector'] == h.get('sector')), None)
    sector_cap = number(settings['stock_sector_cap_pct'])
    if h.get('asset_type') == 'stock':
        sectors_complete = p['classifications_complete'] and all(s['sector'] not in {'unknown', 'unclassified'} for s in p['sectors'])
        if sectors_complete and sector and sector['weight_stocks'] is not None:
            if sector['weight_stocks'] > sector_cap:
                chips.append({'kind': 'rule', 'text': f"{sector['sector']} {sector['weight_stocks']:.2f}% exceeds your {sector_cap:f}% sector cap",
                              'value': sector['weight_stocks'], 'cap': sector_cap, 'basis': '% of single stocks'})
        else:
            unavailable.append('Sector check needs sourced sectors and complete stock classifications')
    breaches = bool(chips)
    due = [t for t in queue.get('triggers', []) if t in {'Re-check due', 'Journal/watchlist trigger hit', 'Review age exceeded'}]
    chips.extend({'kind': 'rule', 'text': t} for t in due)
    label = 'Consider trim' if breaches else 'Review now' if due else 'Hold' if h else 'Watch'
    layer = 'rules' if breaches or due else 'baseline'
    tax = tax_context(store, h) if h else []
    from .review_actions import latest_review
    review = latest_review(store, ticker)
    review_view = {'verdict': None, 'stale': None, 'agreement': None, 'path': review['path'] if review else None,
                   'created': review.get('created') if review else None}
    review_status = 'No saved review'
    if review:
        review_status = f"Saved {str(review.get('created') or 'date unavailable')[:10]} · verdict not recorded"
        review_view['freshness_reason'] = 'This saved review has no structured action verdict. Open it to read the analysis; a new review can record an explicit verdict.'
    if review and review.get('action_assessment'):
        from .review_actions import freshness
        assessment = review['action_assessment']
        stale, reason = freshness(store, review)
        review_view.update(verdict=assessment['verdict'], agreement=assessment['agreement'],
                           stale=stale, freshness_reason=reason)
        review_status = assessment['verdict']
        if layer == 'baseline' and not review_view['stale']:
            label, layer = assessment['verdict'], 'review'
            chips.append({'kind': 'inference', 'text': assessment['reason'], 'source': review['path']})
    events = []
    if review:
        from .review_actions import pending_events
        events = pending_events(store, review, next(iter(store.journal(ticker)), None))
        if events:
            event_chips = [{'kind': event['kind'], 'text': event['reason'], 'source': event['source']} for event in events]
            if layer != 'rules':
                label, layer, chips = 'Review now', 'events', event_chips
            else:
                chips.extend(event_chips)
    if queue.get('following_events'):
        if layer != 'rules':
            label, layer = 'Review now', 'events'
        chips.extend({'kind': 'fact', 'text': e['text'], 'source': e['source']} for e in queue['following_events'])
    score = technical.get('score') if technical else None
    trend = technical.get('label', 'Unavailable') if technical else 'Unavailable'
    if score is not None and layer == 'baseline':
        weak = (technical.get('params') or {}).get('thresholds', {}).get('weak', '-0.5')
        label = 'Watch' if number(score) <= number(weak) else label
        layer = 'trend' if label == 'Watch' and h else layer
        if layer == 'trend':
            chips.append({'kind': 'context', 'text': f"Weak {technical.get('interval', 'selected-interval')} trend: score {number(score):.4f}"})
    if not chips:
        chips.append({'kind': 'context', 'text': 'No rule-triggered action in the available data' if h else 'Not in your imported holdings'})
    return {'ticker': ticker, 'label': label, 'layer': layer, 'chips': chips[:4], 'all_chips': chips,
            'tax': tax, 'unavailable': unavailable, 'review': review_view, 'created': now(),
            'conflict': f"Trend: {trend} · Review: {review_status}"
                        f"{' (stale)' if review_view['stale'] else ''} · Rules: {'; '.join(c['text'] for c in chips if c['kind']=='rule') or 'none triggered in available data'}"
                        f" · Tax: {tax[0]['text'] if tax else 'unavailable'}",
            'explanation': 'Cap breaches take precedence over due rechecks and triggers. Sourced events can require a review; '
                           'a fresh explicit reviewer view comes next. Trend alone only changes Hold to Watch. '
                           'Terracotta means attention, graphite means context and sage means a stronger trend; none is a trade instruction.'}
