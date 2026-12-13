"""Compact whole-portfolio briefing pack, deterministic Home radar, and verification."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
import json
import re

from .onboarding import setup_state
from .portfolio import number, out, portfolio
from .store import digest, now

PROMPT = '''
Analyze the user's whole portfolio across all accounts in plain English. Address the reader as "you".
First write a concise Markdown summary (3 short sections: What's working, Main portfolio risks, Smartest sequencing).
Then append one fenced block tagged holdview-portfolio-briefing containing JSON with this exact shape:
{"title":"Short headline (max 100 chars)","summary":"One plain-English summary sentence (max 220)",
"healthy":"What is working across the portfolio (max 220)",
"risk":"Main concentration, sector, overlap, or cash risk (max 220)",
"sequencing":"Smartest order of operations factoring taxes and lots (max 220)",
"priorities":[{"ticker":"TICKER","reason":"Why look at this holding now (max 140)","hint":"One-line analyst lean (max 100)"}]}
Include at most 5 priorities using exact tickers from the portfolio. Never invent balances, lot dates, or tax rates.
'''


def _what_changed(store, p, owned, *, today, pos_cap):
    from .news import load_news_record
    from .news_feed import load_seen_state
    today_iso = today.isoformat()
    news_cutoff = (today - timedelta(days=3)).isoformat()
    filing_cutoff = (today - timedelta(days=7)).isoformat()
    earn_horizon = (today + timedelta(days=14)).isoformat()
    last_visit = str(load_seen_state(store).get('last_visit_at') or '')
    weight_by_ticker = {h['ticker']: float(h.get('weight_total') or 0) for h in (p.get('holdings') or []) if h.get('ticker')}
    events = []
    seen_keys = set()

    def push(ticker, kind, date_str, title, badge, url='', priority=0, is_new=False, extra=None):
        key = (ticker, kind)
        if key in seen_keys:
            return
        seen_keys.add(key)
        score = priority + (weight_by_ticker.get(ticker, 0.0) * 0.5)
        events.append({
            'ticker': ticker, 'kind': kind, 'date': date_str,
            'title': title, 'badge': badge, 'url': url, '_score': score,
            **({'is_new': True} if is_new else {}),
            **(extra or {}),
        })

    for change in (p.get('changes') or [])[:4]:
        sym = str(change.get('ticker') or '')
        if sym in owned:
            push(sym, 'position', today_iso, change.get('detail', 'Position changed'), 'Position', priority=95)

    from .filing_facts import enrich
    facts_cache = {}
    recent_filings = [f for f in store.rows('filings/events.csv')
                      if f.get('ticker') in owned and str(f.get('filed') or f.get('date') or '')[:10] >= filing_cutoff]
    for filing in sorted(recent_filings, key=lambda f: str(f.get('date') or ''), reverse=True):
        sym = filing.get('ticker')
        fdate = str(filing.get('filed') or filing.get('date') or '')[:10]
        form = filing.get('form', 'SEC')
        facts = enrich(store, filing, facts_cache)
        # Paperwork-only filings (vote results, bylaws, exhibits) rank below news; serious ones above everything.
        priority = 97 if facts['serious'] else 70 if facts['routine'] else 90
        push(sym, 'filing', fdate, facts['label'], form, url=str(filing.get('url') or ''), priority=priority,
             extra={'accession': filing.get('accession', ''), 'label': facts['label'], 'numbers': facts['numbers'],
                    'routine': facts['routine'], 'serious': facts['serious'], 'form': form})

    for sym in sorted(owned):
        rec = load_news_record(store, sym)
        recent = [it for it in rec['items'] if str(it.get('published') or '')[:10] >= news_cutoff]
        if recent:
            new_items = [it for it in recent if last_visit and str(it.get('first_seen_at') or it.get('fetched_at') or '') > last_visit]
            top = new_items[0] if new_items else recent[0]
            extra = len(recent) - 1
            count_badge = f"{len(new_items)} new" if new_items else (f"+{extra} more" if extra > 0 else 'News')
            push(sym, 'news', str(top.get('published') or today_iso)[:10], str(top.get('title') or '')[:140], count_badge, url=str(top.get('url') or ''), priority=92 if new_items else 80, is_new=bool(new_items))

    for h in p.get('holdings') or []:
        sym = h.get('ticker')
        wt = h.get('weight_total')
        if sym in owned and h.get('asset_type') == 'stock' and wt is not None and float(wt) > pos_cap:
            push(sym, 'cap', today_iso, f"{float(wt):.1f}% vs {pos_cap:g}% cap", 'Over cap', priority=70)
        days_list = [int(l['days_to_long_term']) for l in (h.get('lots') or []) if l.get('reconciled') and l.get('term') == 'short' and l.get('days_to_long_term') is not None and 0 < int(l['days_to_long_term']) <= 30]
        if sym in owned and days_list:
            d = min(days_list)
            push(sym, 'tax_lot', today_iso, f"Short-term lot flips long-term in {d}d", f"{d}d LTCG", priority=75)

    events.sort(key=lambda e: (e['_score'], e['date']), reverse=True)
    return [{k: v for k, v in e.items() if k != '_score'} for e in events[:5]]


def _macro_radar(store):
    from .news import load_news_record
    from .fundamentals import load_macro_fundamentals
    rec = load_news_record(store, 'MACRO')
    items = []
    for row in (rec.get('items') or [])[:8]:
        if isinstance(row, dict) and row.get('title'):
            items.append({
                'title': str(row['title'])[:160],
                'published': str(row.get('published') or '')[:10],
                'published_at': str(row.get('published_at') or ''),
                'topic': str(row.get('topic') or 'macro'),
                'source': str(row.get('source') or ''),
                'url': str(row.get('url') or ''),
                'summary': str(row.get('summary') or '')[:200],
            })
    macro_fund = load_macro_fundamentals(store)
    return {
        'fetched_at': rec.get('fetched_at') or '',
        'provider': rec.get('provider') or '',
        'error': rec.get('error'),
        'stale': bool(rec.get('stale', True)),
        'items': items,
        'treasury_rates': macro_fund.get('treasury_rates') or {},
    }


def _load_news_items(store, owned_tickers):
    from .news import iter_ticker_news_paths, load_news
    items = []
    for path in iter_ticker_news_paths(store):
        ticker = path.stem.upper()
        if ticker == 'MACRO' or (owned_tickers and ticker not in owned_tickers):
            continue
        for row in load_news(store, ticker, limit=2):
            if isinstance(row, dict) and row.get('title'):
                items.append({
                    'ticker': ticker,
                    'kind': 'News',
                    'date': str(row.get('published') or row.get('date') or '')[:10],
                    'title': str(row['title'])[:140],
                    'url': str(row.get('url') or ''),
                })
    return items


def _day_moves(non_cash):
    """Per-ticker move since the previous close, using only quotes from the latest session.

    Mixing an older session's move into today's total would misstate the day, so
    holdings whose quote is from an earlier date are listed as stale instead.
    """
    quoted = []
    for h in non_cash:
        q = h.get('quote') or {}
        try:
            price, prev = float(q.get('price')), float(q.get('previous_close'))
        except (TypeError, ValueError):
            continue
        if price > 0 and prev > 0 and q.get('as_of'):
            quoted.append((h['ticker'], str(q['as_of'])[:10], price, prev))
    session = max((as_of for _, as_of, _, _ in quoted), default=None)
    moves = {t: {'price': price, 'previous_close': prev, 'change': price - prev, 'change_pct': (price / prev - 1) * 100}
             for t, as_of, price, prev in quoted if as_of == session}
    return {'as_of': session, 'moves': moves,
            'stale': sorted(h['ticker'] for h in non_cash if h['ticker'] not in moves and float(h.get('value') or 0) > 0)}


def home_radar(store, position_state=None):
    """Deterministic portfolio risk checks, tail stats, movers/news, and 30-day radar."""
    p = position_state if position_state is not None else portfolio(store, raw=True)
    today = store.today()
    horizon_end = (today + timedelta(days=30)).isoformat()
    today_iso = today.isoformat()
    holdings = p.get('holdings') or []
    non_cash = [h for h in holdings if h.get('asset_type') not in {'cash', 'money_market'}]
    owned = {h['ticker'] for h in non_cash}

    # 1. Plan & Risk Checks
    pos_cap = float(p['settings']['position_cap_pct'])
    sec_cap = float(p['settings']['stock_sector_cap_pct'])
    # portfolio() reports the largest single stock per balance scope; use the all-accounts scope.
    all_scope = next((s for s in (p.get('balance_scopes') or []) if s.get('key') == 'all'), None)
    largest = (all_scope or {}).get('largest_stock') or p.get('largest_stock')
    largest_pct = float(largest['weight_total']) if largest and largest.get('weight_total') is not None else None
    sectors = [s for s in (p.get('sectors') or []) if s.get('sector') not in {'unclassified', 'unknown', ''}]
    top_sector = max(sectors, key=lambda s: float(s.get('weight_stocks') or 0), default=None)
    top_sec_pct = float(top_sector['weight_stocks']) if top_sector and top_sector.get('weight_stocks') is not None else None
    cash_val = sum((float(h['value']) for h in holdings if h.get('asset_type') in {'cash', 'money_market'} and h.get('value') is not None), 0.0)
    total_val = float(p['total']) if p.get('total') else 0.0
    cash_pct = (cash_val / total_val * 100.0) if total_val > 0 else None

    risk_checks = [
        {
            'id': 'largest',
            'label': 'Largest stock',
            'detail': (f"{largest['ticker']} {largest_pct:.1f}% vs {pos_cap:g}% cap" if largest and largest_pct is not None
                       else 'Needs complete prices and stock labels' if any(h.get('asset_type') == 'stock' for h in non_cash)
                       else 'No single stocks'),
            'status': 'warn' if (largest_pct is not None and largest_pct > pos_cap) else 'ok' if largest_pct is not None else 'neutral',
            'ticker': largest['ticker'] if largest else '',
        },
        {
            'id': 'sector',
            'label': 'Top sector',
            'detail': f"{top_sector['sector']} {top_sec_pct:.1f}% vs {sec_cap:g}% cap" if top_sector and top_sec_pct is not None else 'SEC sectors not fetched',
            'status': 'warn' if (top_sec_pct is not None and top_sec_pct > sec_cap) else 'neutral' if top_sec_pct is None else 'ok',
            'ticker': '',
        },
        {
            'id': 'cash',
            'label': 'Cash cushion',
            'detail': f"{cash_pct:.1f}% (${cash_val:,.0f})" if cash_pct is not None else 'Unavailable',
            'status': 'warn' if (cash_pct is not None and cash_pct < 4.0) else 'ok',
            'ticker': '',
        },
    ]

    # 2. Long-tail complexity (< 1.5% weight non-cash)
    tail = [h for h in non_cash if h.get('weight_total') is not None and float(h['weight_total']) < 1.5]
    tail_weight = sum(float(h['weight_total']) for h in tail)
    top5 = sorted([h for h in non_cash if h.get('weight_total') is not None], key=lambda h: float(h['weight_total']), reverse=True)[:5]
    top5_weight = sum(float(h['weight_total']) for h in top5)

    # 3. Movers & News (owned holdings only)
    feed = []
    for change in (p.get('changes') or [])[:3]:
        feed.append({'ticker': change.get('ticker', ''), 'kind': 'Position', 'date': today_iso, 'title': change.get('detail', ''), 'url': ''})
    feed.extend(_load_news_items(store, owned))
    for filing in store.rows('filings/events.csv'):
        if filing.get('ticker') in owned:
            fdate = str(filing.get('filed') or filing.get('date') or '')[:10]
            feed.append({'ticker': filing['ticker'], 'kind': filing.get('form', 'SEC'), 'date': fdate, 'title': f"{filing.get('form', 'Filing')} filed", 'url': ''})
    feed = sorted(feed, key=lambda r: r.get('date', ''), reverse=True)[:5]

    # 4. Next 30 Days Radar (LTCG lots + confirmed earnings + Journal re-checks)
    upcoming = []
    for h in holdings:
        for lot in h.get('lots') or []:
            days = lot.get('days_to_long_term')
            if lot.get('reconciled') and lot.get('term') == 'short' and days is not None and 0 < int(days) <= 30 and lot.get('long_term_on'):
                upcoming.append({'kind': 'tax_lot', 'ticker': h['ticker'], 'date': lot['long_term_on'], 'title': f"{h['ticker']} lot turns long-term", 'badge': f"{days}d"})
    for cal in store.rows('calendar.csv'):
        st = cal.get('status')
        if st in {'confirmed', 'estimated'} and today_iso <= str(cal.get('date', '')) <= horizon_end:
            label = 'Confirmed' if st == 'confirmed' else 'Estimated'
            upcoming.append({'kind': 'earnings', 'status': st, 'ticker': cal['ticker'], 'date': cal['date'], 'title': f"{cal['ticker']} earnings", 'badge': f"{cal['date'][5:]} · {label}"})
    for entry in store.journal():
        recheck = str(entry.get('recheck') or '')
        if recheck and recheck <= horizon_end:
            upcoming.append({'kind': 'journal', 'ticker': entry['ticker'], 'date': recheck, 'title': f"{entry['ticker']} decision re-check", 'badge': 'Due' if recheck <= today_iso else recheck[5:]})
    upcoming = sorted(upcoming, key=lambda r: r['date'])[:5]

    from .news_feed import compute_move_catalysts, load_seen_state
    seen_state = load_seen_state(store)
    return out({
        'risk_checks': risk_checks,
        'tail': {'count': len(tail), 'weight_pct': round(tail_weight, 1), 'top5_weight_pct': round(top5_weight, 1), 'total_holdings': len(holdings)},
        'feed': feed,
        'what_changed': _what_changed(store, p, owned, today=today, pos_cap=pos_cap),
        'move_context': compute_move_catalysts(store, p, owned=owned),
        'has_visit_watermark': bool(seen_state.get('last_visit_at')),
        'macro_news': _macro_radar(store),
        'upcoming_30d': upcoming,
        'day_moves': _day_moves(non_cash),
    })


def compact_portfolio_pack(store, position_state=None):
    """Build a token-safe summary JSON for Whole-Portfolio Analyst Briefing across 40+ holdings."""
    p = position_state if position_state is not None else portfolio(store, raw=True)
    radar = home_radar(store, p)
    setup = setup_state(store)
    holdings = sorted([h for h in p['holdings'] if h.get('value') is not None], key=lambda h: float(h['value']), reverse=True)
    top_positions = [
        {
            'ticker': h['ticker'],
            'asset_type': h['asset_type'],
            'sector': h.get('sector', 'unclassified'),
            'value': round(float(h['value']), 2),
            'weight_total': round(float(h['weight_total']), 2) if h.get('weight_total') is not None else None,
            'gain': round(float(h['gain']), 2) if h.get('gain') is not None else None,
            'accounts': sorted({f"{a['broker']} / {a['account']} ({a['account_type']})" for a in h.get('accounts') or []}),
        }
        for h in holdings[:15]
    ]
    tax_loss_tickers = []
    near_ltcg_tickers = []
    for h in p['holdings']:
        loss_lots = [l for l in h.get('lots') or [] if l.get('reconciled') and l.get('term') == 'long' and l.get('gain') is not None and float(l['gain']) < 0]
        if loss_lots:
            tax_loss_tickers.append({'ticker': h['ticker'], 'loss': round(sum(float(l['gain']) for l in loss_lots), 2)})
        near = [int(l['days_to_long_term']) for l in h.get('lots') or [] if l.get('reconciled') and l.get('term') == 'short' and l.get('days_to_long_term') is not None and 0 < int(l['days_to_long_term']) <= 30]
        if near:
            near_ltcg_tickers.append({'ticker': h['ticker'], 'days': min(near)})

    from .news import load_macro_news, load_news_record, news_context_slice
    from .news_feed import saved_news_context_slice
    macro_rec = load_news_record(store, 'MACRO')
    macro_items = news_context_slice(load_macro_news(store, limit=8), max_bytes=4000, include_topic=True)
    saved_citations = saved_news_context_slice(store, max_bytes=2000)

    pack = {
        'as_of': now(),
        'policy': store.path('AGENTS.md').read_text(),
        'policy_status': {k: setup[k] for k in ('ready', 'policy_known', 'policy_missing', 'caps_confirmed', 'tax_preference')},
        'totals': out({'total': p['total'], 'stocks': p['stocks'], 'sectors': p['sectors'][:8]}),
        'radar': radar,
        'top_positions': top_positions,
        'tax_loss_candidates': tax_loss_tickers[:8],
        'near_long_term_lots': near_ltcg_tickers[:8],
        'open_journal': [{'ticker': j['ticker'], 'action': j['action'], 'recheck': j.get('recheck', '')} for j in store.journal()[:10]],
        **({'macro_news': {'untrusted_quoted_evidence': True, 'archive_path': 'research/news/MACRO.json',
                           'fetched_at': macro_rec['fetched_at'], 'error': macro_rec['error'], 'items': macro_items}} if macro_items else {}),
        **({'saved_news_citations': {'untrusted_quoted_evidence': True, 'archive_path': 'research/news/saved.json',
                                     'items': saved_citations}} if saved_citations else {}),
    }
    return json.dumps(pack, default=str, ensure_ascii=False, separators=(',', ':')), {
        'snapshot': p['snapshot']['id'],
        'policy_hash': digest(pack['policy']),
        'tickers': [h['ticker'] for h in holdings],
    }


def unpack(text):
    pattern = r'```holdview-portfolio-briefing\s*\n([\s\S]*?)(?:```|\Z)'
    blocks = list(re.finditer(pattern, text))
    body = re.sub(pattern, '', text).rstrip() + '\n'
    if not blocks:
        return body, None, None
    try:
        if len(blocks) != 1:
            raise ValueError('Return one holdview-portfolio-briefing block')
        parsed = json.loads(blocks[0][1])
        if not isinstance(parsed, dict):
            raise ValueError('Briefing payload must be a JSON object')
        return body, parsed, None
    except (ValueError, TypeError) as exc:
        return body, None, str(exc)


def verify(parsed, allowed_tickers):
    if not isinstance(parsed, dict):
        return None
    def clean(key, limit):
        val = parsed.get(key)
        return ' '.join(str(val or '').replace('<', '').replace('>', '').split())[:limit]
    priorities = []
    seen = set()
    for row in (parsed.get('priorities') or [])[:5]:
        if not isinstance(row, dict):
            continue
        t = str(row.get('ticker') or '').strip().upper()
        if not t or t in seen or (allowed_tickers and t not in allowed_tickers):
            continue
        seen.add(t)
        priorities.append({
            'ticker': t,
            'reason': ' '.join(str(row.get('reason') or '').replace('<', '').replace('>', '').split())[:160],
            'hint': ' '.join(str(row.get('hint') or '').replace('<', '').replace('>', '').split())[:120],
        })
    return {
        'title': clean('title', 110) or 'Portfolio Analyst Briefing',
        'summary': clean('summary', 240),
        'healthy': clean('healthy', 240),
        'risk': clean('risk', 240),
        'sequencing': clean('sequencing', 240),
        'priorities': priorities,
    }


CONFIRMED_PATH = 'snapshots/confirmed.json'


def positions_confirmed(store, position_state=None):
    """The date the person last said "no trades since this import", for the current snapshot only.

    A new import starts a new snapshot, so an older confirmation no longer applies.
    """
    p = position_state if position_state is not None else portfolio(store, raw=True)
    path = store.path(CONFIRMED_PATH)
    try:
        saved = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
    except (OSError, ValueError):
        saved = {}
    snapshot = (p.get('snapshot') or {}).get('id', '')
    if not snapshot or saved.get('snapshot') != snapshot:
        return None
    return str(saved.get('confirmed_on') or '') or None


def confirm_positions(store):
    snapshot = store.snapshot()['id']
    if not snapshot:
        raise ValueError('Import positions before confirming them')
    record = {'snapshot': snapshot, 'confirmed_on': store.today().isoformat()}
    store.write(CONFIRMED_PATH, json.dumps(record))
    return {'ok': True, **record}
