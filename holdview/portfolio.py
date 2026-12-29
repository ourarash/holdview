"""Deterministic portfolio math. Unknown data stays unknown."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import json
import re

from .quotes import latest_quote
from .store import digest
from .onboarding import sec_contact_ready
from .balances import tax_bucket


def number(value, default=None):
    if value in (None, ""):
        if default is not None:
            return Decimal(str(default))
        raise ValueError("This needs a numeric value")
    try:
        result = Decimal(str(value))
        if not result.is_finite():
            raise InvalidOperation
        return result
    except InvalidOperation:
        raise ValueError("Invalid numeric value") from None


def out(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: out(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [out(v) for v in value]
    return value


def pct(value, total):
    if value is None or total is None:
        return None
    return value / total * 100 if total else Decimal(0)


# Equity-award deliveries, named in the broker's activity text ("YOU BOUGHT RSU####", "ESPP### AS OF 09-30-26").
PLAN_KINDS = [(r'\bRSU', 'RSU vest'), (r'\bE?SPP', 'ESPP purchase')]


def _money(value):
    return f"${number(value):,.2f}"


def lot_origin(lot, transactions):
    """Where a lot came from, when the activity shows an RSU vest or ESPP purchase for it; {} otherwise."""
    import re
    if lot.get('source_format') == 'schwab-awards':
        granted = date.fromisoformat(lot['award_date']) if lot.get('award_date') else None
        detail = f"Award {lot.get('award_id') or ''}" + (f" granted {granted:%b} {granted.day}, {granted.year}" if granted else '')
        if lot.get('award_shares') and number(lot['award_shares']) != number(lot['shares']):
            detail += f"; {number(lot['shares']):,} of {number(lot['award_shares']):,} vested shares held"
        return {'origin': 'RSU vest', 'origin_detail': detail.strip()}
    acquired = date.fromisoformat(lot['acquired'])
    same = [t for t in transactions if (t['broker'], t['account'], t['ticker']) == (lot['broker'], lot['account'], lot['ticker'])]
    for t in same:
        text = t.get('description', '').upper()
        kind = next((label for pattern, label in PLAN_KINDS if re.search(pattern, text)), None)
        if t['action'] != 'buy' or not kind:
            continue
        posted = date.fromisoformat(t['date'])
        stated = re.search(r'AS OF (\d\d)-(\d\d)-(\d\d)', text)
        on = date(2000 + int(stated.group(3)), int(stated.group(1)), int(stated.group(2))) if stated else posted
        if on != acquired and not 0 <= (posted - acquired).days <= 5:
            continue
        if kind == 'ESPP purchase':
            detail = f"Bought at {_money(t['price'])} a share through the stock purchase plan" if t.get('price') else 'Bought through the stock purchase plan'
            return {'origin': kind, 'origin_detail': detail}
        detail = f"{number(t['shares']):,} shares vested"
        sales = [s for s in same if s['action'] == 'sell' and 0 <= (date.fromisoformat(s['date']) - posted).days <= 3]
        if sales:
            sold = sum((number(s['shares']) for s in sales), Decimal(0))
            when = date.fromisoformat(sales[0]['date'])
            detail += f"; {sold:,} sold {when:%b} {when.day} for {_money(sum((number(s['amount']) for s in sales), Decimal(0)))}"
            withheld = [j for j in transactions if (j['broker'], j['account']) == (lot['broker'], lot['account']) and j['action'] == 'journal'
                        and 'RSU' in j.get('description', '').upper() and 0 <= (date.fromisoformat(j['date']) - when).days <= 7 and j.get('amount')]
            if withheld:
                detail += f" to cover {_money(-sum((number(j['amount']) for j in withheld), Decimal(0)))} of tax withholding"
        return {'origin': kind, 'origin_detail': detail}
    return {}


def long_term_date(acquired):
    acquired = date.fromisoformat(acquired)
    try:
        anniversary = acquired.replace(year=acquired.year + 1)
    except ValueError:
        anniversary = acquired.replace(year=acquired.year + 1, day=28)
    return anniversary + timedelta(days=1)


PLANNED_FIELDS = ['ticker', 'date', 'kind']
PLANNED_KINDS = ('RSU vest', 'ESPP purchase', 'Other purchase')


def planned_acquisitions(store, ticker=None):
    """Upcoming vests and purchases you entered; imports only know the past."""
    return sorted((r for r in store.rows('planned-acquisitions.csv') if ticker is None or r['ticker'] == ticker), key=lambda r: r['date'])


def save_planned(store, data):
    ticker, when, kind = str(data.get('ticker', '')).strip().upper(), str(data.get('date', '')), str(data.get('kind') or PLANNED_KINDS[0])
    if not re.fullmatch(r'[A-Z0-9.\-^]+', ticker):
        raise ValueError('Invalid ticker')
    when = date.fromisoformat(when).isoformat()
    if kind not in PLANNED_KINDS:
        raise ValueError('Choose RSU vest, ESPP purchase or Other purchase')
    remove = data.get('operation') == 'remove'
    if not remove and when < store.today().isoformat():
        raise ValueError('Enter a date from today onward; past purchases come from imported activity')
    row = {'ticker': ticker, 'date': when, 'kind': kind}
    with store.lock:
        rows = [r for r in planned_acquisitions(store) if {k: r[k] for k in PLANNED_FIELDS} != row]
        store.put_rows('planned-acquisitions.csv', sorted(rows + ([] if remove else [row]), key=lambda r: r['date']), PLANNED_FIELDS)
    return {'planned': planned_acquisitions(store)}


def lot_from_purchase(lot, buy, transactions):
    """True when this open lot is what that purchase or vest bought, and no other purchase that day could be."""
    def key(r):
        return r['broker'], r['account'], r['ticker']
    if key(lot) != key(buy) or not lot.get('acquired'):
        return False
    # Plan purchases can post a few days after the acquisition date.
    if not 0 <= (date.fromisoformat(buy['date']) - date.fromisoformat(lot['acquired'])).days <= 5:
        return False
    return sum(key(t) == key(buy) and t['date'] == buy['date'] and t['action'] in {'buy', 'drip'} for t in transactions) == 1


def recent_replacements(loss_lots, transactions, today):
    """Buys in the past 30 days that could replace shares sold from these lots; a lot never replaces itself."""
    if not loss_lots:
        return []
    ticker, cutoff = loss_lots[0]['ticker'], (today - timedelta(days=30)).isoformat()
    return [t for t in transactions if t['ticker'] == ticker and t['action'] in {'buy', 'drip'} and cutoff <= t['date'] <= today.isoformat()
            and not all(lot_from_purchase(lot, t, transactions) for lot in loss_lots)]


def wash_clear_date(dates, planned):
    """First sale date more than 30 days after these acquisitions and clear of every planned one."""
    clear = max(dates) + timedelta(days=31)
    for when in sorted(planned):
        if abs((when - clear).days) <= 30:
            clear = when + timedelta(days=31)
    return clear


def same_lot_purchase(sale, buy, transactions, lots):
    """True when the imported basis shows the sold shares came out of this very purchase.

    Selling part of a single lot (an RSU sell-to-cover, say) does not make the rest of that lot
    a replacement purchase (Rev. Rul. 56-602). Anything ambiguous returns False and stays flagged.
    """
    def key(r):
        return r['broker'], r['account'], r['ticker']
    if key(buy) != key(sale) or buy['date'] > sale['date'] or not buy.get('shares') or not sale.get('shares'):
        return False
    if sum(key(t) == key(buy) and t['date'] == buy['date'] and t['action'] in {'buy', 'drip'} for t in transactions) != 1:
        return False
    sold, bought = number(sale['shares']), number(buy['shares'])
    if sold > bought:
        return False
    if sale.get('acquired'):
        return sale['acquired'] == buy['date']
    if not sold or not sale.get('amount'):
        return False
    basis = number(sale['amount']) - number(sale['realized_gain'])
    for lot in lots:
        if not lot_from_purchase(lot, buy, transactions) or not lot.get('cost_basis') or not number(lot['shares']):
            continue
        held = number(lot['shares'])
        if sold + held <= bought and abs(number(lot['cost_basis']) / held * sold - basis) <= Decimal('0.05'):
            return True
    return False


def wash_checks(store, today=None):
    today = today or store.today()
    transactions = store.rows("transactions.csv")
    accounts = store.rows("accounts.csv")
    missing = [a["account"] for a in accounts if not a["transactions_from"] or not a["transactions_through"]]
    realized = store.rows('realized.csv')
    def matched(t):
        return [r for r in realized if r['broker']==t['broker'] and r['account']==t['account'] and r['sold']==t['date'] and ((r.get('ticker') and r['ticker']==t['ticker']) or (r.get('security_id') and r['security_id']==t.get('security_id')))]
    unknown_loss = [t for t in transactions if t['action']=='sell' and t['realized_gain']=='' and (not matched(t) or any(r['realized_gain']=='' for r in matched(t)))]
    unknown_loss += [r for r in realized if r['realized_gain']=='']
    sales = [t for t in transactions if t.get('source_format') != 'merrill']
    sales += [{**r,'action':'sell','date':r['sold']} for r in realized if r.get('ticker')]
    lots = store.snapshot()['lots']
    checks = []
    for sale in sales:
        if sale["action"] != "sell" or sale["realized_gain"] == "" or number(sale["realized_gain"]) >= 0:
            continue
        # IRA purchases matter; loss-sale tax treatment starts with a taxable sale.
        acct = next((a for a in accounts if a["account"] == sale["account"] and a["broker"] == sale["broker"]), {})
        if acct.get("account_type") != "taxable":
            continue
        sold = date.fromisoformat(sale["date"])
        start, end = sold - timedelta(days=30), sold + timedelta(days=30)
        matches = [t for t in transactions if t["ticker"] == sale["ticker"] and t["action"] in {"buy", "drip"} and start.isoformat() <= t["date"] <= end.isoformat()]
        same_lot = [t for t in matches if same_lot_purchase(sale, t, transactions, lots)]
        matches = [t for t in matches if t not in same_lot]
        complete = bool(accounts) and all(a["transactions_from"] and a["transactions_from"] <= start.isoformat() and a["transactions_through"] >= min(today, end).isoformat() for a in accounts)
        checks.append({"ticker": sale["ticker"], "sale": sale, "through": end.isoformat(), "open": today <= end,
                       "matches": matches, "same_lot": same_lot, "coverage_complete": complete,
                       "status": "Potential wash sale" if matches else "Window open" if today <= end else "No exact-ticker match in complete imported window" if complete else "No match in available history"})
    return {"checks": checks, "missing_accounts": missing, "unknown_loss_sales": len(unknown_loss), 'unresolved_realized_symbols':sum(not r.get('ticker') for r in realized),
            "scope": "Exact ticker only; substantially identical securities and unimported accounts are not checked."}


def portfolio(store, today=None, *, raw=False):
    today = today or store.today()
    snap = store.snapshot()
    labels = {(a['broker'], a['account']): a for a in store.rows('accounts.csv')}
    activity = store.rows('transactions.csv')
    snap['accounts'] = [{**a, **labels.get((a['broker'], a['account']), {})} for a in snap['accounts']]
    previous = {"positions": store.positions_baseline(snap["positions"])}
    settings = store.settings()
    sectors = {r["ticker"]: r for r in store.rows("sectors.csv")}
    sec_ready = sec_contact_ready(store)
    if not sec_ready:
        sectors = {}
    asset_types = {r['ticker']:r['asset_type'] for r in store.rows('asset-types.csv')}
    grouped = {}
    warnings = []
    quotes = {}
    for original in snap["positions"]:
        row={**original,'asset_type':asset_types.get(original['ticker'],original['asset_type'])}
        ticker = row["ticker"]
        quote = latest_quote(store, ticker, {"price": row["price"], "as_of": row["as_of"]}) if row["asset_type"] not in {"cash", "money_market"} and row.get('active_ticker') != 'false' else None
        if row.get('source_format')=='merrill' and quote and quote.get('as_of','') <= row['as_of']:
            quote={**quote,'price':row['price'] or None,'as_of':row['as_of'],'timestamp':'','source':'Merrill close of business','kind':'Imported price'}
        if quote:
            quotes[ticker] = quote
        price = number(quote["price"]) if quote and quote["price"] is not None else number(row["price"]) if row["price"] else None
        shares = number(row["shares"])
        value = shares * price if price is not None else None
        using_import = not quote or quote.get('kind') == 'Imported price'
        if row.get('source_format') == 'merrill' and using_import:
            value = number(row['market_value']) if row.get('market_value') != '' else None
        basis = number(row["cost_basis"]) if row["cost_basis"] else None
        as_of = quote["as_of"] if quote else row["as_of"]
        g = grouped.setdefault(ticker, {"ticker": ticker, "asset_type": row["asset_type"], 'active_ticker':row.get('active_ticker','true'), 'description':row.get('description',''), "shares": Decimal(0), "value": Decimal(0), "cost_basis": Decimal(0), "basis_complete": True, "value_complete": True, "accounts": [], "lots": [], "sector": sectors.get(ticker, {}).get("sector", "unclassified"), "price": price, "price_as_of": as_of, "quote": quote})
        if g["asset_type"] != row["asset_type"]:
            warnings.append(f"{ticker}: inconsistent asset type between accounts")
        g["shares"] += shares
        if value is None:
            g["value_complete"] = False
            warnings.append(f"{ticker} / {row['account']}: price missing; portfolio weights are incomplete")
        else:
            g["value"] += value
        if basis is None:
            g["basis_complete"] = False
        else:
            g["cost_basis"] += basis
        if price is not None and (g["price"] is None or as_of > g["price_as_of"]):
            g["price"], g["price_as_of"], g["quote"] = price, as_of, quote
        account_lots = [dict(l) for l in snap["lots"] if (l["broker"], l["account"], l["ticker"]) == (row["broker"], row["account"], ticker)]
        account = next((a for a in snap["accounts"] if (a["broker"], a["account"]) == (row["broker"], row["account"])), {})
        match = sum((number(l["shares"]) for l in account_lots), Decimal(0)) == shares if account_lots else None
        lot_fresh = bool(account.get("lots_as_of")) and account.get("lots_as_of") == row["as_of"]
        if match is False:
            warnings.append(f"{ticker} / {row['account']}: lots do not match position shares")
        if account_lots and not lot_fresh:
            warnings.append(f"{ticker} / {row['account']}: lot date differs from positions date")
        for lot in account_lots:
            lt = long_term_date(lot["acquired"])
            lot_basis=number(lot['cost_basis']) if lot['cost_basis']!='' else None
            gain=number(lot['shares'])*price-lot_basis if price is not None and lot_basis is not None else None
            if lot.get('source_format') == 'merrill' and (using_import or lot.get('reported_gain')==''):
                gain=number(lot['reported_gain']) if lot.get('reported_gain') else None
            lot.update(shares=number(lot["shares"]), cost_basis=lot_basis,
                       account_label=account.get('nickname') or account.get('registration') or row.get('registration') or row['account'],
                       **lot_origin(lot, activity),
                       gain=gain,
                       term="IRA" if tax_bucket(account) != "taxable" else "long" if today >= lt else "short",
                       long_term_on=lt.isoformat(), days_to_long_term=max(0, (lt - today).days),
                       reconciled=match is True and lot_fresh)
            if lot.get('source_format')=='merrill' and lot.get('reported_term')=='' and row['account_type']!='IRA':
                lot.update(term=None,long_term_on=None,days_to_long_term=None)
            g["lots"].append(lot)
        account_gain=value-basis if value is not None and basis is not None else None
        if row.get('source_format')=='merrill':
            account_gain=sum((l['gain'] for l in account_lots),Decimal(0)) if account_lots and all(l['gain'] is not None for l in account_lots) else None
        g["accounts"].append({**row, "shares": shares, "value": value, 'gain':account_gain, "price": price, "price_as_of": as_of, "imported_price": row["price"], "cost_basis": basis, "lots_match": match, "lots_fresh": lot_fresh})
    holdings = list(grouped.values())
    total = sum((h["value"] for h in holdings), Decimal(0))
    stocks = sum((h["value"] for h in holdings if h["asset_type"] == "stock"), Decimal(0))
    classifications_complete = all(h['asset_type'] != 'unclassified' for h in holdings)
    if not classifications_complete:
        stocks=None
        warnings.append('Some holdings still need a stock/fund classification. Their values are included; the category breakdown is incomplete.')
    invested = sum((h["value"] for h in holdings if h["asset_type"] not in {"cash", "money_market"}), Decimal(0))
    values_complete = bool(holdings) and all(h["value_complete"] for h in holdings)
    sector_values = defaultdict(Decimal)
    for h in holdings:
        h["weight_total"] = pct(h["value"], total) if values_complete else None
        h["weight_stocks"] = pct(h["value"], stocks) if h["asset_type"] == "stock" and values_complete else None
        h["weight_invested"] = pct(h["value"], invested) if h["asset_type"] not in {"cash", "money_market"} and values_complete else None
        h["gain"] = h["value"] - h["cost_basis"] if h["basis_complete"] and h["value_complete"] else None
        if not h['basis_complete']:
            h['cost_basis']=None
        if any(a.get('source_format')=='merrill' for a in h['accounts']):
            h['gain']=sum((a['gain'] for a in h['accounts']),Decimal(0)) if all(a['gain'] is not None for a in h['accounts']) else None
        if h["asset_type"] == "stock":
            sector_values[h["sector"]] += h["value"]
    old_by_scope = {(r["broker"], r["account"], r["ticker"]): r for r in previous["positions"]}
    changes = []
    for row in snap["positions"]:
        old = old_by_scope.pop((row["broker"], row["account"], row["ticker"]), None)
        if old is None:
            changes.append({"ticker": row["ticker"], "kind": "new_position", "detail": f"New in {row['account']}", "account": row["account"]})
        else:
            delta = number(row["shares"]) - number(old["shares"])
            if delta:
                changes.append({"ticker": row["ticker"], "kind": "shares", "detail": f"Shares changed by {delta:+}; confirm against transactions/corporate actions", "account": row["account"]})
            if row["price"] and old["price"] and number(old["price"]):
                move = (number(row["price"]) / number(old["price"]) - 1) * 100
                if abs(move) >= number(settings["price_move_pct"]):
                    changes.append({"ticker": row["ticker"], "kind": "price", "detail": f"Price moved {move:+.2f}% since prior snapshot", "account": row["account"]})
    changes += [{"ticker": r["ticker"], "kind": "removed_position", "detail": f"No longer in {r['account']}; check transactions", "account": r["account"]} for r in old_by_scope.values()]
    baseline = not previous['positions']
    if baseline:
        changes = []
    if previous["positions"] and values_complete and all(r["price"] for r in previous["positions"]):
        old_values = defaultdict(Decimal)
        for row in previous["positions"]:
            old_values[row["ticker"]] += number(row["shares"]) * number(row["price"])
        old_total = sum(old_values.values(), Decimal(0))
        for h in holdings:
            if h["ticker"] in old_values and old_total:
                shift = pct(h["value"], total) - pct(old_values[h["ticker"]], old_total)
                if abs(shift) >= Decimal("0.01"):
                    changes.append({"ticker": h["ticker"], "kind": "weight", "detail": f"Weight shifted {shift:+.2f} percentage points of total portfolio", "account": "All accounts"})
    journals = store.journal()
    reviews = store.records("reviews")
    watchlist = store.rows("watchlist.csv")
    filings = store.rows("filings/events.csv")
    calendar = store.rows("calendar.csv")
    queue = []
    from .following.service import trigger_context, triggers as following_triggers
    following_context = None
    for ticker in sorted(set(grouped) | {w["ticker"] for w in watchlist}):
        h = grouped.get(ticker, {})
        if h.get("asset_type") in {"cash", "money_market"}:
            continue
        journal = next((j for j in journals if j["ticker"] == ticker), None)
        review = next((r for r in reviews if r.get("ticker") == ticker and r.get("kind") == "review"), None)
        triggers = []
        event_keys = []
        # Routine context (filings, earnings, disclosures, review age, sector) flags a
        # holding only when it is big enough to matter; rule breaches always flag.
        info, info_keys = [], []
        on_watchlist = any(w["ticker"] == ticker for w in watchlist)
        minor = (bool(h) and not on_watchlist and h.get("weight_total") is not None
                 and h["weight_total"] < number(settings.get("minor_position_pct", 1.5)))
        if h and following_context is None:
            following_context = trigger_context(store)
        following_events = following_triggers(store, ticker, h, journal, context=following_context)
        info.extend(e['text'] for e in following_events)
        info_keys.extend(e['key'] for e in following_events)
        from .review_actions import pending_events
        for event in pending_events(store, review, journal):
            info.append('Sourced event: '+event['reason'])
            info_keys.append('review-event:'+digest(event['date']+event['source']+event['reason']))
        reviewed_on = max(journal['date'] if journal else '', str(review.get('created', ''))[:10] if review else '')
        never_reviewed = bool(h) and not reviewed_on
        if reviewed_on and (today - date.fromisoformat(reviewed_on)).days > int(settings["max_review_days"]):
            info.append("Review age exceeded")
        if journal and journal["recheck"] <= today.isoformat():
            triggers.append("Re-check due")
        triggers += [c["detail"] for c in changes if c["ticker"] == ticker and c["kind"] == "price"]
        if h.get("asset_type") == "stock" and h.get("weight_total") is not None and h["weight_total"] > number(settings["position_cap_pct"]):
            triggers.append("Above position cap")
        if (h.get('asset_type') == 'stock' and values_complete and stocks
                and all(s not in {'unclassified', 'unknown'} for s in sector_values)
                and pct(sector_values[h['sector']], stocks) > number(settings['stock_sector_cap_pct'])):
            info.append('Above sector cap')
        for event in filings:
            cutoff = journal['date'] if journal else reviewed_on or (snap.get('created', '')[:10])
            if event["ticker"] == ticker and event["date"] >= cutoff and (not journal or event["date"] > journal["date"] or event.get("first_seen", "") > journal["created"]):
                info.append(event["form"] + " filed " + event["date"])
                info_keys.append("filing:" + (event.get("accession") or event.get("url") or event["form"]+event["date"]))
        for event in calendar:
            if event["ticker"] != ticker:
                continue
            days = (date.fromisoformat(event["date"]) - today).days
            if 0 <= days <= 7:
                info.append("Earnings " + event["date"] + " (" + event["status"] + ")")
                info_keys.append("earnings:" + event["date"] + ":" + event["status"] + ":" + event.get("confirmed_at", ""))
            elif days < 0 and event["status"] == "reported" and (not journal or event["date"] > journal["date"] or event.get("confirmed_at", "") > journal["created"]):
                info.append("Reported earnings " + event["date"])
                info_keys.append("earnings:" + event["date"] + ":reported:" + event.get("confirmed_at", ""))
        current_price = h.get("price")
        quote = h.get("quote") or latest_quote(store, ticker)
        if quote.get("price") is not None:
            current_price = number(quote["price"])
        if journal and journal.get("price") and current_price:
            from .price_cache import active_rows
            history = active_rows(store, ticker)
            start = next((r for r in history if r["date"] == journal.get("price_as_of")), None)
            finish = next((r for r in reversed(history) if r["date"] <= quote.get("as_of", "")), None)
            if start and finish and start.get("adjusted_close") and finish.get("adjusted_close"):
                initial = number(journal["price"])*number(start["adjusted_close"])/number(start["close"])
                latest = current_price*number(finish["adjusted_close"])/number(finish["close"])
                move = (latest/initial-1)*100 if initial else Decimal(0)
                if abs(move) >= number(settings["price_move_pct"]):
                    triggers.append(f"Price moved {move:+.2f}% since decision")
        for trigger in ([journal] if journal else []) + [w for w in watchlist if w["ticker"] == ticker]:
            kind, level = trigger.get("trigger_kind"), trigger.get("trigger_value")
            if kind and level:
                value = h.get("weight_total") if kind == "weight_above" else current_price
                if value is not None and ((kind in {"price_above", "weight_above"} and value > number(level)) or (kind == "price_below" and value < number(level))):
                    triggers.append("Journal/watchlist trigger hit")
        quiet_triggers = []
        if minor:
            quiet_triggers = list(dict.fromkeys(info))
        else:
            triggers = info + triggers
            event_keys = info_keys + event_keys
        status = "needs_review"
        if review:
            status = "awaiting_decision" if review.get("snapshot") == snap["id"] else "review_ready"
        if journal and review and journal["created"] >= review.get("created", ""):
            status = "decided"
        if journal and not review and journal["date"] == today.isoformat():
            status = "decided"
        trigger_keys = list(event_keys)
        for trigger in triggers:
            if trigger == "Re-check due":
                trigger_keys.append("recheck:" + today.isoformat())
            elif trigger == "Review age exceeded":
                trigger_keys.append("age:" + today.isoformat())
            elif trigger.endswith("since decision"):
                trigger_keys.append("decision-price:" + journal["id"])
            else:
                trigger_keys.append(trigger)
        # Position changes are relevant even when a previous breach was acknowledged.
        positions_key = digest(json.dumps([{k: v for k, v in r.items() if k not in {"as_of", "price"}}
                                          for r in snap["positions"] if r["ticker"] == ticker], sort_keys=True))
        queue_state = {"triggers": sorted(set(trigger_keys)), "positions": positions_key, "policy": digest(store.path("AGENTS.md").read_bytes())}
        if journal:
            acknowledged = journal.get("queue_state")
            if acknowledged is not None:
                changed = bool(set(trigger_keys) - set(acknowledged.get("triggers", []))) or positions_key != acknowledged.get("positions")
                changed = changed or (acknowledged.get("policy") is not None and acknowledged["policy"] != queue_state["policy"])
            else:
                # Legacy entries lack an explicit trigger acknowledgement.
                changed = any(e["ticker"] == ticker and (e["date"] > journal["date"] or e.get("confirmed_at", e.get("first_seen", "")) > journal["created"])
                              for e in filings + calendar)
                changed = changed or (journal["recheck"] <= today.isoformat() and journal["date"] < today.isoformat())
                changed = changed or (today-date.fromisoformat(journal["date"])).days > int(settings["max_review_days"])
            if changed:
                status = "awaiting_decision" if review and review.get("created", "") > journal["created"] and review.get("queue_state") == queue_state else "needs_review"
        queue.append({"ticker": ticker, "triggers": list(dict.fromkeys(triggers)), "status": status,
                      "quiet_triggers": quiet_triggers, "minor_position": minor,
                      'following_events': following_events,
                      "never_reviewed": never_reviewed,
                      "watchlist": ticker not in grouped, "price": current_price, "quote": quote, "review": review.get("path", "") if review else "",
                      "queue_state": queue_state})
    from .onboarding import session_state
    session = session_state(store, queue, holdings)
    for q in queue:
        q['backlog_selected'] = q['never_reviewed'] and q['ticker'] in session['selected']
        q['needs_attention'] = bool(q['triggers']) or q['backlog_selected'] or (q['ticker'] in session['selected'] and q['status'] in {'awaiting_decision', 'review_ready', 'decided'})
    result = {"snapshot": {k: v for k, v in snap.items() if k not in {"positions", "lots"}}, "holdings": sorted(holdings, key=lambda h: h["value"], reverse=True),
                'baseline': baseline, 'session': session,
                "total": total, "stocks": stocks, "invested": invested, "values_complete": values_complete,
                "sectors": [{"sector": s, "value": v, "weight_stocks": pct(v, stocks)} for s, v in sector_values.items()],
                'sec_ready':sec_ready, 'classifications_complete':classifications_complete, "changes": changes, "queue": queue, "warnings": warnings, "wash_sales": wash_checks(store, today), "settings": settings}
    from .balances import scopes_for
    result['balance_scopes'] = scopes_for(result)
    return result if raw else out(result)


def pretrade(store, data, *, position_state=None):
    p = position_state if position_state is not None else portfolio(store,raw=True)
    if not p["values_complete"] or not p["total"]:
        raise ValueError("Pre-trade weights need complete position prices and a non-empty portfolio")
    ticker = str(data.get("ticker", "")).upper()
    action = str(data.get("action", "sell"))
    if action not in {"buy", "sell"}:
        raise ValueError("Choose buy or sell")
    shares, price = number(data.get("shares")), number(data.get("price"))
    if shares <= 0 or price <= 0:
        raise ValueError("Shares and price must be positive")
    broker, account = str(data.get("broker", "")), str(data.get("account", ""))
    account_info = next((a for a in p["snapshot"]["accounts"] if a["broker"] == broker and a["account"] == account), None)
    if not account_info:
        raise ValueError("Choose an imported broker account")
    holding = next((h for h in p["holdings"] if h["ticker"] == ticker), {"value": 0, "shares": 0, "accounts": [], "lots": []})
    position = next((a for a in holding["accounts"] if a["broker"] == broker and a["account"] == account), None)
    if action == "sell" and (not position or shares > number(position["shares"])):
        raise ValueError("Not enough shares in the selected account")
    cash_positions = [a for h in p["holdings"] if h["asset_type"] in {"cash", "money_market"} for a in h["accounts"] if a["broker"] == broker and a["account"] == account]
    cash = sum((number(a["value"]) for a in cash_positions), Decimal(0)) if cash_positions else None
    amount = shares * price
    warnings = ["Uses the entered execution price; fees and slippage are excluded. Proceeds stay as cash in this account."]
    if action == "buy" and cash is not None and amount > cash:
        raise ValueError("The proposed purchase exceeds imported cash/money-market value")
    if action == "buy" and cash is None:
        warnings.append("Cash availability is unknown; no cash position was imported for this account")
    gain = None
    allocations, loss_lots = [], []
    if action == "sell" and tax_bucket(account_info) == "taxable":
        selected = data.get("lots") or []
        if not selected:
            warnings.append("Select exact lots to calculate realized gain; no disposal method has been assumed")
        else:
            total_selected = Decimal(0)
            gain = Decimal(0)
            seen_lots = set()
            for requested in selected:
                key = requested.get("lot_id")
                if key in seen_lots:
                    raise ValueError("Choose each lot only once")
                seen_lots.add(key)
                lot = next((l for l in holding["lots"] if l["broker"] == broker and l["account"] == account and l["lot_id"] == key), None)
                qty = number(requested.get("shares"))
                if not lot or not lot["reconciled"] or qty <= 0 or qty > number(lot["shares"]):
                    raise ValueError("Selected lots must be reconciled, current and contain enough shares")
                if lot['cost_basis'] is None:
                    raise ValueError('this needs available cost basis for every selected tax lot')
                lot_gain = qty * price - qty / number(lot["shares"]) * number(lot["cost_basis"])
                gain += lot_gain
                total_selected += qty
                if lot_gain < 0:
                    loss_lots.append(lot)
                allocations.append({"lot_id": key, "shares": float(qty), "gain": float(lot_gain), "term": lot["term"]})
            if total_selected != shares:
                raise ValueError("Selected lot shares must equal the proposed sale shares")
    if tax_bucket(account_info) != "taxable":
        warnings.append("No taxable capital gain on this internal IRA trade; distributions are outside this calculation")
    # Mark all current positions in this ticker to the entered quote, then simulate the trade.
    old_value = number(holding["value"])
    repriced_value = number(holding["shares"]) * price
    total = number(p["total"]) - old_value + repriced_value
    after = repriced_value + (amount if action == "buy" else -amount)
    before_weight, after_weight = pct(repriced_value, total), pct(after, total)
    cap = number(p["settings"]["position_cap_pct"])
    asset_type = holding.get("asset_type") or data.get("asset_type")
    stock_before = number(p["stocks"]) - (old_value if asset_type == "stock" else 0) + (repriced_value if asset_type == "stock" else 0) if p['stocks'] is not None else None
    stock_after = stock_before + (amount if action == "buy" else -amount) if asset_type == "stock" and stock_before is not None else stock_before
    before_stock_weight = pct(repriced_value, stock_before) if asset_type == "stock" else None
    after_stock_weight = pct(after, stock_after) if asset_type == "stock" else None
    sector = (holding.get("sector") or next((r["sector"] for r in store.rows("sectors.csv") if r["ticker"] == ticker), "unclassified")) if p['sec_ready'] else 'unclassified'
    sector_cap = number(p["settings"]["stock_sector_cap_pct"])
    before_sector_weight = after_sector_weight = within_sector_cap = None
    sector_complete = p['classifications_complete'] and all(h["sector"] != "unclassified" for h in p["holdings"] if h["asset_type"] == "stock")
    if not p['sec_ready']:
        sector_complete = False
        warnings.append('Sector checks are unavailable until an SEC contact is configured for filing refresh')
    if asset_type == "stock" and sector != "unclassified" and stock_before is not None:
        sector_value = sum((number(h["value"]) for h in p["holdings"] if h["asset_type"] == "stock" and h["sector"] == sector), Decimal(0)) - old_value + repriced_value
        sector_after = sector_value + (amount if action == "buy" else -amount)
        before_sector_weight, after_sector_weight = pct(sector_value, stock_before), pct(sector_after, stock_after)
        within_sector_cap = after_sector_weight <= sector_cap if sector_complete or after_sector_weight > sector_cap else None
        if after_sector_weight > sector_cap:
            warnings.append(f"{sector} would be {after_sector_weight:.2f}% of single stocks, above the {sector_cap}% sector cap")
    elif asset_type == "stock":
        warnings.append("Sector cap cannot be checked: this stock has no sector classification")
    elif not asset_type:
        warnings.append("Single-stock and sector weights need the asset type for this new ticker")
    if not sector_complete:
        warnings.append("Some single stocks have no sector classification; sector exposure may be incomplete")
    wash = p['wash_sales']
    conflicts = [c for c in wash["checks"] if c["ticker"] == ticker and c["open"]] if action == "buy" else []
    wash_note = None
    if loss_lots:
        today = store.today()
        recent = recent_replacements(loss_lots, store.rows("transactions.csv"), today)
        planned = [r for r in planned_acquisitions(store, ticker) if r['date'] >= today.isoformat()]
        soon = [r for r in planned if r['date'] <= (today + timedelta(days=30)).isoformat()]
        conflicts += [{"status": "Recent replacement purchase before proposed loss sale", "matches": recent}] if recent else []
        conflicts += [{"status": "Upcoming vest or purchase after proposed loss sale", "matches": soon}] if soon else []
        if recent or soon:
            clear = wash_clear_date([date.fromisoformat(r['date']) for r in recent + soon], [date.fromisoformat(r['date']) for r in planned])
            what = [f"{number(t['shares']):,f} shares acquired {t['date']} in {t['broker']} {t['account']}" for t in recent] + [f"{r['kind']} on {r['date']}" for r in soon]
            wash_note = (f"Selling at a loss today could be a wash sale because of: {'; '.join(what)}. The loss is disallowed for up to as many shares as you acquire. "
                         f"Selling on or after {clear} avoids these, if nothing else is bought within 30 days before or after.")
            if clear.year > today.year:
                wash_note += f" That is after December 31, so the loss would count for {clear.year}, not {today.year}."
        if not planned and any(l.get('origin') for l in holding['lots']):
            warnings.append(f"You receive {ticker} through a stock plan, but no upcoming vest or purchase date is entered. One within 30 days after a loss sale can disallow the loss.")
        warnings.append("Any loss lot opens a 30-day forward wash-sale window, even if other lots have gains")
    if wash["missing_accounts"] or wash["unknown_loss_sales"]:
        warnings.append("Wash-sale history is incomplete; a clear result cannot be established")
    return out({"ticker": ticker, "action": action, "account": account, "broker": broker, "shares": shares, "price": price, "amount": amount,
                "before_weight": before_weight, "after_weight": after_weight, "cap": cap, "within_cap": after_weight <= cap,
                "before_stock_weight": before_stock_weight, "after_stock_weight": after_stock_weight,
                "sector": sector, "sector_cap": sector_cap, "sector_complete": sector_complete,
                "before_sector_weight": before_sector_weight, "after_sector_weight": after_sector_weight, "within_sector_cap": within_sector_cap,
                "realized_gain": gain, "tax": "No taxable capital gain (IRA)" if tax_bucket(account_info) != "taxable" else "Tax rate not assumed",
                "allocations": allocations, "wash_conflicts": conflicts, "wash_note": wash_note, "warnings": warnings, "snapshot": p["snapshot"]["id"]})
