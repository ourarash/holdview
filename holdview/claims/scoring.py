"""Decimal post-time outcomes; only cached, adjusted, closed sessions count."""
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo
import warnings

from ..indicators.core import dec, mean
from ..market import prices_for_chart, price_cache_base
from ..price_cache import active_rows
from ..signals import exact_json
from ..store import digest, now, uid
from .store import claims, records, append


@lru_cache(maxsize=1)
def calendar():
    import exchange_calendars as xc
    import pandas as pd
    # exchange_calendars 4.x intentionally converts its UTC schedule to ns
    # arrays via Series.values. Ignore only that upstream pandas 3.1 notice,
    # during calendar construction; keep all other warnings visible.
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore', category=getattr(pd.errors, 'Pandas4Warning', DeprecationWarning),
                                message='Series.values returning an ndarray that drops timezone information for DatetimeTZDtype is deprecated.*',
                                module=r'pandas\.core\.series')
        return xc.get_calendar('XNYS', start='1990-01-01', end='2045-12-31')


@lru_cache(maxsize=8192)
def session(day, next_day=False):
    cal = calendar()
    try:
        key = cal.date_to_session(day, direction='next' if next_day else 'none')
        return cal.session_open(key).to_pydatetime(), cal.session_close(key).to_pydatetime()
    except (ValueError, KeyError):
        return None


def end_date(claim):
    dt = datetime.fromisoformat(claim['posted_at']).astimezone(ZoneInfo('America/New_York'))
    n, unit = claim['horizon_count'], claim['horizon_unit']
    if unit == 'months':
        year, month = divmod(dt.year*12+dt.month-1+n, 12)
        return date(year, month+1, min(dt.day, monthrange(year, month+1)[1]))
    return dt.date()+timedelta(days=n*(7 if unit == 'weeks' else 1))


class History:
    def __init__(self, store):
        self.store, self.cache = store, {}

    def daily(self, symbol):
        if symbol not in self.cache:
            data = prices_for_chart(self.store, symbol)
            self.cache[symbol] = {r['date']: r for r in data['rows']} if data['adjusted'] else {}
        return self.cache[symbol]

    def intraday(self, symbol, interval, day):
        raw_daily = {r['date']: r for r in active_rows(self.store, symbol)}
        daily = self.daily(symbol).get(day)
        raw = raw_daily.get(day)
        if not daily or not raw or dec(raw.get('close')) is None or dec(raw['close']) <= 0:
            return []
        factor = dec(daily['close'])/dec(raw['close'])
        # Yahoo intraday and nominal daily caches can differ across splits.
        # Without separate split/dividend factors, never silently adjust twice.
        if factor != 1:
            return []
        rows = self.store.rows(price_cache_base(symbol, 'yahoo', interval)+'.csv')
        output = []
        for row in rows:
            if not row.get('timestamp'):
                continue
            start = datetime.fromtimestamp(int(row['timestamp']), timezone.utc)
            if start.astimezone(ZoneInfo('America/New_York')).date().isoformat() != day:
                continue
            output.append({**row, 'start': start, 'close_at': start+timedelta(minutes=15 if interval == '15m' else 60),
                           **{k: dec(row[k])*factor for k in ('open', 'high', 'low', 'close')}})
        return output


def entry(claim, history, current):
    posted = datetime.fromisoformat(claim['posted_at'])
    day = posted.astimezone(ZoneInfo('America/New_York')).date().isoformat()
    same = session(day)
    benchmark = 'SPY'
    symbols = [claim['ticker'], benchmark]
    if same and same[0] <= posted < same[1]:
        for interval in ('15m', '1h'):
            pairs = [{r['close_at']: r for r in history.intraday(s, interval, day)
                      if r['start'] <= posted < r['close_at'] and r['close_at'] <= min(current, same[1])} for s in symbols]
            common = sorted(set(pairs[0]) & set(pairs[1]))
            if common:
                at = common[0]
                return {'at': at, 'day': day, 'price': pairs[0][at]['close'], 'spy': pairs[1][at]['close'],
                        'basis': interval+' bar close after post', 'intraday': True}
        if same[1] > current:
            raise ValueError('This needs a closed 15-minute/hourly bar or the same-day close')
        at, field, basis = same[1], 'close', 'Same-day close; intraday entry unavailable'
    else:
        start_day = day if not same or posted < same[0] else (date.fromisoformat(day)+timedelta(days=1)).isoformat()
        following = session(start_day, True)
        if not following or following[0] > current:
            raise ValueError('This needs the next regular-session opening price')
        at, field, basis = following[0], 'open', 'Next regular-session open after post'
        day = at.astimezone(ZoneInfo('America/New_York')).date().isoformat()
    pair = [history.daily(s).get(day) for s in symbols]
    if any(not r or dec(r.get(field)) is None or dec(r[field]) <= 0 for r in pair):
        raise ValueError('This needs exact adjusted stock/benchmark prices for '+day)
    return {'at': at, 'day': day, 'price': dec(pair[0][field]), 'spy': dec(pair[1][field]), 'basis': basis, 'intraday': False}


def outcome(store, claim, *, current=None, history=None):
    current = current or datetime.now(timezone.utc)
    result = {'claim_id': claim['id'], 'status': 'Unscorable' if claim['unscorable_reason'] else 'Open',
              'reason': claim['unscorable_reason'], 'excess_pct': None, 'return_pct': None, 'max_drawdown_pct': None,
              'target_touched': None, 'stop_status': 'Not stated', 'due': end_date(claim).isoformat(),
              'entry': None, 'as_of': None, 'interim': []}
    if result['reason']:
        return result
    history = history or History(store)
    try:
        start = entry(claim, history, current)
    except ValueError as exc:
        return {**result, 'reason': str(exc)}
    symbol, benchmark = claim['ticker'], 'SPY'
    stock, spy = history.daily(symbol), history.daily(benchmark)
    result['entry'] = {**start, 'at': start['at'].isoformat()}
    target_session = session(result['due'], True)
    if not target_session:
        return {**result, 'reason': 'This needs a supported US session calendar date'}
    finish_day = target_session[1].date().isoformat()
    dates = sorted(d for d in spy if start['day'] <= d <= finish_day and session(d) and session(d)[1] <= current)
    if dates:
        expected = [d.date().isoformat() for d in calendar().sessions_in_range(start['day'], dates[-1])]
        if any(d not in spy or d not in stock for d in expected):
            return {**result, 'reason': 'This needs complete matching adjusted stock/benchmark sessions through '+dates[-1]}
    # Daily OHLC before an intraday/close entry contains unknowable earlier highs/lows.
    path_days = [d for d in dates if d > start['day'] or start['basis'].startswith('Next')]
    matched = [d for d in dates if d in stock]
    if not matched:
        return {**result, 'reason': 'This needs a closed adjusted stock/benchmark session after entry'}
    missing = [d for d in dates if d not in stock]
    if missing:
        return {**result, 'reason': 'This needs matching adjusted stock/benchmark sessions; missing '+missing[0]}
    last = matched[-1]
    price, base = start['price'], start['spy']
    sign = dec(1 if claim['direction'] == 'Long' else -1)
    raw_return = (dec(stock[last]['close'])/price-1)*100
    bench_return = (dec(spy[last]['close'])/base-1)*100
    result.update(return_pct=raw_return, benchmark_pct=bench_return,
                  raw_excess_pct=raw_return-bench_return, excess_pct=sign*(raw_return-bench_return), as_of=last)
    stated = claim.get('benchmark', 'SPY')
    result.update(stated_benchmark=stated, stated_excess_pct=result['excess_pct'] if stated=='SPY' else None,
                  stated_hit=result['excess_pct']>0 if stated=='SPY' else None)
    if stated != 'SPY':
        other = history.daily(stated)
        baseline = (next((r['close'] for r in history.intraday(stated,'15m' if start['basis'].startswith('15m') else '1h',start['day'])
                          if r['close_at']==start['at']), None) if start['intraday'] else
                    dec(other.get(start['day'],{}).get('open' if start['basis'].startswith('Next') else 'close')))
        if baseline is not None and baseline>0 and last in other:
            excess = sign*(raw_return-(dec(other[last]['close'])/baseline-1)*100)
            result.update(stated_excess_pct=excess, stated_hit=excess>0)
    # Directional unlevered close-to-close equity path, not an executable short P&L.
    peak, max_dd = dec(1), dec(0)
    for d in matched:
        equity = 1+sign*(dec(stock[d]['close'])/price-1)
        if equity > peak:
            peak = equity
        max_dd = min(max_dd, (equity/peak-1)*100)
    result['max_drawdown_pct'] = max_dd
    result['drawdown_basis'] = 'Adjusted daily closes, from entry; intraday excursions unavailable'
    raw_entry = next((dec(r['open' if start['basis'].startswith('Next') else 'close']) for r in active_rows(store, symbol) if r['date'] == start['day']), None)
    if start['intraday']:
        raw_daily = next((r for r in active_rows(store, symbol) if r['date'] == start['day']), None)
        raw_entry = price/(dec(stock[start['day']]['close'])/dec(raw_daily['close'])) if raw_daily else None
    target = dec(claim['target'])
    if target is not None:
        target = price*(1+target/100) if claim['target_kind'] == 'percent' else price*target/raw_entry if raw_entry else None
    stop = price*dec(claim['stop'])/raw_entry if claim['stop'] is not None and raw_entry else None
    result['target_from_entry_pct'] = (target/price-1)*100 if target is not None else None
    result['target_to_go_pct'] = (target/dec(stock[last]['close'])-1)*100 if target is not None else None
    result['target_touched'] = False if target is not None else None
    result['stop_status'] = 'Not breached in available daily bars' if stop is not None else 'Not stated'
    first_target, first_stop = None, None
    for d in path_days:
        r = stock[d]
        if target is not None and first_target is None and (dec(r['high']) >= target if target >= price else dec(r['low']) <= target):
            first_target = d
        if stop is not None and first_stop is None and (dec(r['low']) <= stop if sign > 0 else dec(r['high']) >= stop):
            first_stop = d
    result['target_touched'] = first_target is not None if target is not None else None
    if first_stop:
        result['stop_status'] = 'Order unavailable: stop and target touched in the same daily bar' if first_target == first_stop else 'Stopped out' if not first_target or first_stop < first_target else 'Target touched before stop'
    if start['intraday']:
        if target is not None and not first_target:
            result['target_touched'] = None
        if stop is not None:
            result['stop_status'] = ('Stop touched in later bars; entry-day order unavailable' if first_stop else
                                     'Entry-day stop coverage unavailable; no later breach observed')
    if not start['basis'].startswith('Next') and (target is not None or stop is not None):
        result['event_coverage'] = 'Entry-day daily highs/lows excluded because they include time before the post'
    if current >= target_session[1] and last == finish_day:
        result['status'] = 'Hit' if result['excess_pct'] > 0 else 'Miss'
    elif current >= target_session[1]:
        result['reason'] = 'This needs the exact closed horizon session '+finish_day
    for days, label in ((7, '1 week'), (None, '1 month')):
        test = {**claim, 'horizon_count': days or 1, 'horizon_unit': 'days' if days else 'months'}
        interim_session = session(end_date(test).isoformat(), True)
        d = interim_session[1].date().isoformat() if interim_session else ''
        if d in matched:
            excess = sign*((dec(stock[d]['close'])/price-1)-(dec(spy[d]['close'])/base-1))*100
            result['interim'].append({'label': label, 'date': d, 'excess_pct': excess})
    return result


def independent(rows):
    """Overlapping repetitions count once; use the earliest call as representative."""
    groups, output = {}, []
    for r in sorted(rows, key=lambda r: (r['posted_at'], r['created'], r['id'])):
        if r['unscorable_reason']:
            continue
        key = (r['person_id'], r['ticker'], r['direction'])
        posted = datetime.fromisoformat(r['posted_at']).astimezone(ZoneInfo('America/New_York')).date()
        active = groups.get(key)
        if active and posted <= active['end']:
            active['end'] = max(active['end'], end_date(r))
            active['members'].append(r['id'])
        else:
            active = {'representative': r['id'], 'end': end_date(r), 'members': [r['id']]}
            groups[key] = active
            output.append(active)
    return output


def stance_claims(store, rows):
    indexed = {r['id']:r for r in rows}
    stances = []
    for e in records(store,'evaluations'):
        r = indexed.get(e['claim_id'])
        if not r:
            continue
        stance = {**r,'id':e['id'],'root_id':e['id'],'person_id':e['agent'], 'source_person_id':r['person_id'],
                  'source_claim_id':r['id'],'created':e['created'],'posted_at':e['created'],
                  'horizon_count':e['horizon_count'],'horizon_unit':e['horizon_unit'],'target':None,'stop':None,'vague':False,
                  'unscorable_reason':'Unsure stance is not scored' if e['stance']=='Unsure' else r['unscorable_reason']}
        if e['stance']=='Disagree':
            stance['direction'] = 'Short' if r['direction']=='Long' else 'Long'
        stances.append(stance)
    return stances


def score_all(store, *, current=None, persist=False):
    current = current or datetime.now(timezone.utc)
    rows, history = claims(store), History(store)
    result = {r['id']: outcome(store, r, current=current, history=history) for r in rows}
    if persist:
        values = [{**value,'subject_type':'public_claim'} for value in result.values()]
        values.extend({**outcome(store,r,current=current,history=history),'subject_type':'agent_stance',
                       'agent':r['person_id'],'source_claim_id':r['source_claim_id']} for r in stance_claims(store,rows))
        with store.lock:
            keys = {r['signature'] for r in records(store, 'scores')}
            for value in values:
                signature = digest(exact_json(value))
                if signature not in keys:
                    append(store, 'scores', {'id': uid(), 'created': now(), 'signature': signature, 'outcome': value})
                    keys.add(signature)
    return rows, result, independent(rows)


def statistics(rows, scores, groups):
    reps = {g['representative'] for g in groups}
    completed = [scores[r['id']] for r in rows if r['id'] in reps and scores[r['id']]['status'] in {'Hit', 'Miss'}]
    pending = [scores[r['id']] for r in rows if r['id'] in reps and scores[r['id']]['status'] == 'Open']
    return {'total': len(rows), 'scorable': sum(not r['unscorable_reason'] for r in rows), 'independent': len(groups),
            'tracking': len(pending), 'next_due': min((r['due'] for r in pending), default=None),
            'pending_reasons': list(dict.fromkeys(r['reason'] for r in pending if r.get('reason'))),
            'unscorable_reasons': list(dict.fromkeys(r['unscorable_reason'] for r in rows if r['unscorable_reason'])),
            'scored_independent': len(completed), 'vague': sum(r['vague'] for r in rows),
            'unscorable': sum(bool(r['unscorable_reason']) for r in rows), 'hits': sum(r['status'] == 'Hit' for r in completed),
            'hit_rate_pct': sum(r['status'] == 'Hit' for r in completed)*dec(100)/len(completed) if completed else None,
            'average_excess_pct': mean([r['excess_pct'] for r in completed]),
            'average_drawdown_pct': mean([r['max_drawdown_pct'] for r in completed]), 'too_few': len(completed) < 20}
