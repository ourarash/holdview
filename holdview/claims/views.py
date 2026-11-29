"""Computed read models; no invented performance or fabricated baseline samples."""
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from ..actions import tax_context, action_for
from ..portfolio import portfolio
from ..indicators.core import dec
from .store import records, get_capture, get_claim
from .scoring import score_all, statistics, independent, outcome, History, stance_claims


def portfolio_note(store, ticker, p):
    holding = next((h for h in p['holdings'] if h['ticker'] == ticker), None)
    if not holding:
        return {'text': 'Not in your imported holdings.', 'conflict': False, 'tax': []}
    cap, weight = dec(p['settings']['position_cap_pct']), holding.get('weight_total')
    chips = tax_context(store, holding)
    breach = any(c['kind']=='rule' for c in action_for(store,ticker,p)['chips'])
    text = f'Held at {weight:.2f}% of total.' if weight is not None else 'Holding weight unavailable.'
    if holding.get('asset_type')=='stock':
        text += f' Single-stock position cap {cap:f}%.'
    return {'text': text, 'conflict': breach or any(c['kind'] == 'wash' for c in chips), 'tax': chips}


def all_views(store, *, current=None):
    current = current or datetime.now(timezone.utc)
    rows, scores, groups = score_all(store, current=current)
    people = records(store, 'people')
    evaluations = records(store, 'evaluations')
    active_ids = {r['id'] for r in rows}
    evaluations = [e for e in evaluations if e['claim_id'] in active_ids]
    people_views = []
    for ident in dict.fromkeys(p['person_id'] for p in people):
        handles = [p for p in people if p['person_id'] == ident]
        calls = [r for r in rows if r['person_id'] == ident]
        person_groups = [g for g in groups if g['representative'] in {r['id'] for r in calls}]
        stats = statistics(calls, scores, person_groups)
        since = datetime.fromisoformat(min(h['created'] for h in handles)).astimezone(ZoneInfo(store.settings()['timezone'])).date().isoformat()
        retrospective = any(r['posted_at'] < min(h['created'] for h in handles) for r in calls)
        cumulative = Decimal(0)
        points = []
        reps = {g['representative'] for g in person_groups}
        # Completion chronology, rather than post chronology, keeps later knowledge out of earlier marks.
        for r in sorted(calls, key=lambda r: (scores[r['id']].get('as_of') or r['posted_at'][:10], r['posted_at'])):
            s = scores[r['id']]
            is_scored = s['status'] in {'Hit','Miss'} and r['id'] in reps
            if is_scored:
                cumulative += s['excess_pct']
            points.append({'claim_id':r['root_id'],'date':s.get('as_of') or r['posted_at'][:10], 'ticker':r['ticker'],
                           'status':s['status'], 'value':cumulative if is_scored else cumulative+s['excess_pct'] if s['status']=='Open' and s['excess_pct'] is not None and r['id'] in reps else None,
                           'excess_pct':s['excess_pct'], 'independent':r['id'] in reps, 'scored':is_scored})
        people_views.append({'id':ident,'author':handles[0]['author'],'platform':handles[0]['platform'],'handles':handles,
             'since':min(h['created'] for h in handles), 'from':min((r['posted_at'] for r in calls),default=None),
             'through':max((r['posted_at'] for r in calls),default=None), **stats, 'points':points,
             'by_type':{kind:statistics([r for r in calls if r['type']==kind],scores,
                           [g for g in person_groups if g['representative'] in {r['id'] for r in calls if r['type']==kind}]) for kind in ('Technical','Fundamental','Hype','Event')},
             'coverage':'Forward-tracked since '+since+('. Earlier calls were logged retrospectively.' if retrospective else '')+' Logged by you: may not include all their calls.'})
    agent_views = []
    history = History(store)
    all_stances = stance_claims(store,rows)
    for provider in dict.fromkeys(e['agent'] for e in evaluations):
        stance_rows = [r for r in all_stances if r['person_id']==provider]
        stance_scores = {r['id']:outcome(store,r,current=current,history=history) for r in stance_rows}
        agent_views.append({'name':provider.title(),'agent':provider, **statistics(stance_rows,stance_scores,independent(stance_rows)),
                            'people':{p['id']:statistics([r for r in stance_rows if r['source_person_id']==p['id']],stance_scores,
                                     independent([r for r in stance_rows if r['source_person_id']==p['id']])) for p in people_views},
                            'outcomes':stance_scores, 'note':'Stances begin when evaluated, not at the earlier post time. Same scoring rules; evaluated calls may differ.'})
    for person in people_views:
        person['agents'] = [{'name':a['name'],**a['people'][person['id']]} for a in agent_views if a['people'][person['id']]['total']]
    stance_scores = {ident:value for a in agent_views for ident,value in a['outcomes'].items()}
    return {'claims':[{**r,'score':scores[r['id']], 'evaluations':[{**e,'score':stance_scores[e['id']]} for e in evaluations if e['claim_id']==r['id']],
                       'independent':any(g['representative']==r['id'] for g in groups)} for r in sorted(rows,key=lambda r:r['posted_at'],reverse=True)],
            'people':people_views,'agents':agent_views,'baseline':{'name':'Doing nothing (SPY)','excess_pct':Decimal(0),
            'note':'Relative-return benchmark, not an additional sample or cash return.'},
            'methodology':'Independent calls use the earliest overlapping same-person/ticker/direction claim. Hit rate and averages use completed independent calls. Longs must beat SPY; shorts/avoid calls must lag it. Direction-adjusted excess is a hypothesis score, not executed short profit. Cumulative values sum percentage points; they are not a portfolio equity curve. Open, repeated and unscorable calls never advance the solid line. Fewer than 20 completed independent calls is too few to trust. Deleted/missed posts and what you choose to log create selection bias.'}


def detail(store, ident):
    claim = get_claim(store, ident)
    data = all_views(store)
    row = next(r for r in data['claims'] if r['id']==claim['id'])
    p = portfolio(store,raw=True)
    return {**row, 'person':next(p for p in data['people'] if p['id']==row['person_id']),
            'capture':get_capture(store,row['capture_id']), 'portfolio':portfolio_note(store,row['ticker'],p),
            'revisions':[r for r in records(store,'claims') if r['root_id']==row['root_id']], 'methodology':data['methodology']}
