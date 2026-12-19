"""Explicit CSV schemas and user-selected mappings. No broker-format guessing."""
from __future__ import annotations

import csv
import io
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from .store import csv_text, digest, now, uid
from .merrill import detect as merrill_kind, EXTRA_POSITION_FIELDS, EXTRA_LOT_FIELDS, EXTRA_ACTIVITY_FIELDS, REALIZED_FIELDS

SCHEMAS = {
    "positions": ["broker", "account", "account_type", "as_of", "ticker", "asset_type", "shares", "price", "cost_basis"],
    "lots": ["broker", "account", "ticker", "lot_id", "acquired", "shares", "cost_basis"],
    "transactions": ["broker", "account", "date", "ticker", "action", "shares", "price", "amount", "realized_gain", "transaction_id"],
    "prices": ["date", "open", "high", "low", "close", "volume", "adjusted_close"],
}
SCHEMAS['positions'] += EXTRA_POSITION_FIELDS
SCHEMAS['lots'] += EXTRA_LOT_FIELDS + ['award_id', 'award_date', 'award_shares']
SCHEMAS['transactions'] += EXTRA_ACTIVITY_FIELDS
SCHEMAS['realized'] = REALIZED_FIELDS
REQUIRED = {"positions": {"ticker", "shares", "asset_type"}, "lots": {"ticker", "lot_id", "acquired", "shares", "cost_basis"}, "transactions": {"date", "ticker", "action", "shares", "transaction_id"}, "prices": {"date", "open", "high", "low", "close", "volume"}}


def required_date(value, label):
    if not value:
        raise ValueError(f"This needs {label} in YYYY-MM-DD format")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError(f"This needs a valid {label} in YYYY-MM-DD format") from None


def dec(value, label, optional=False):
    if (value is None or str(value).strip() == "") and optional:
        return ""
    try:
        # Currency symbols and grouping separators are presentation, never imputed values.
        raw = str(value).strip().replace(",", "").removeprefix("$")
        if raw.startswith("(") and raw.endswith(")"):
            raw = "-" + raw[1:-1]
        result = Decimal(raw)
        if not result.is_finite():
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        raise ValueError(f"{label}: this needs a numeric value; got {value!r}") from None
    return str(result)


def broker_reader(text, part="positions"):
    """The broker module that reads this download (Fidelity, Schwab, Vanguard), for its positions or its activity."""
    from . import fidelity, hsbc, schwab, schwab_awards, vanguard
    for module in (fidelity, schwab_awards, schwab, vanguard, hsbc):
        if (module.detect_text if part == "positions" else module.detect_activity)(text):
            return module
    return None


def saved_account_types(accounts, broker):
    """The tax treatment Holdview already holds for each of a broker's accounts."""
    return {a["account"]: a["account_type"] for a in accounts or [] if a.get("broker") == broker and a.get("account_type") in {"IRA", "taxable"}}


def inspect_csv(text, skip_rows=0, filename="", asset_types=None, accounts=None):
    from . import fidelity, schwab
    positions = broker_reader(text) if skip_rows == 0 else None
    if positions:
        info = positions.preview(text, filename, asset_types)
        # An account already in Holdview keeps the tax treatment saved for it, since some downloads don't say.
        saved = saved_account_types(accounts, positions.BROKER)
        for account in info.get("accounts", []):
            account["account_type"] = saved.get(account["account"], account["account_type"])
        return {"broker": positions.BROKER, **info, "headers": []}
    activity = broker_reader(text, "activity") if skip_rows == 0 else None
    if activity:
        act = activity.parse_activity(text, filename)
        name = activity.BROKER.lower()
        return {"format": f"{name}-activity", "broker": activity.BROKER, "headers": [], "rows": len(act["rows"]), "start": act["start"], "end": act["end"],
                "downloaded": act["downloaded"], "accounts": len(act["accounts"]), "actions": act["actions"],
                # Schwab history names one account (or none: the dialog then asks); Fidelity's covers every account.
                "account": (act.get("covers") or [""])[0] if activity.BROKER == "Schwab" else "",
                "identical": sum(bool(r["identical_group"]) for r in act["rows"]), "sales": sum(r["action"] == "sell" for r in act["rows"])}
    if skip_rows == 0 and fidelity.detect_closed(text):
        closed = fidelity.parse_closed(text)
        return {"format": "fidelity-closed", "broker": "Fidelity", "headers": [], "year": closed["year"],
                "rows": [{k: str(v) if v is not None else "" for k, v in r.items()} for r in closed["rows"]]}
    from . import hsbc
    if skip_rows == 0 and hsbc.detect_lots(text):
        lots = hsbc.parse_lots(text, filename)
        return {"format": "hsbc-lots", "broker": "HSBC", "headers": [], "account": lots["account"], "as_of": lots["as_of"],
                "warnings": lots["warnings"], "lots": [{k: l[k] for k in ("ticker", "acquired", "shares", "cost_basis", "reported_term")} for l in lots["lots"]]}
    if skip_rows == 0 and hsbc.detect_realized(text):
        realized = hsbc.parse_realized(text)
        return {"format": "hsbc-realized", "broker": "HSBC", "headers": [], "sales": len(realized["sales"])}
    if skip_rows == 0 and schwab.detect_lots(text):
        lots = schwab.parse_lots(text, [a["account"] for a in accounts or [] if a["broker"] == "Schwab"])
        return {"format": "schwab-lots", "broker": "Schwab", "headers": [], **{k: lots[k] for k in ("ticker", "account", "account_name", "as_of")},
                "lots": [{k: l[k] for k in ("acquired", "shares", "cost_basis", "reported_term")} for l in lots["lots"]]}
    if skip_rows == 0 and fidelity.detect_lots(text):
        lots = fidelity.parse_lots(text, filename)
        return {"format": "fidelity-lots", "broker": "Fidelity", "headers": [], **{k: lots[k] for k in ("ticker", "account", "account_name", "as_of")},
                "lots": [{k: l[k] for k in ("acquired", "shares", "cost_basis", "reported_term")} for l in lots["lots"]]}
    rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
    if skip_rows < 0 or skip_rows >= len(rows):
        raise ValueError("This needs a CSV header row")
    headers = rows[skip_rows]
    detected = merrill_kind(headers) if skip_rows == 0 else None
    if detected:
        return {'headers': headers, 'row_count': len(rows)-1, 'format': 'merrill', 'kind': detected}
    if not headers or len(set(headers)) != len(headers):
        raise ValueError("CSV needs unique, non-empty column headers")
    return {"headers": headers, "row_count": len(rows) - skip_rows - 1}


def parse_csv(kind, text, metadata=None, mapping=None, skip_rows=0):
    headers = next(csv.reader(io.StringIO(text.lstrip('\ufeff'))), [])
    detected = merrill_kind(headers) if skip_rows == 0 else None
    if detected:
        from .merrill import parse
        return parse(text, detected)['rows']
    if kind == 'realized':
        raise ValueError('this needs the exact Merrill realized tax-lots headers')
    if kind not in SCHEMAS:
        raise ValueError("Choose positions, lots, transactions or prices")
    metadata, mapping = dict(metadata or {}), dict(mapping or {})
    headers = inspect_csv(text, skip_rows)["headers"]
    if not mapping:
        if not REQUIRED[kind].issubset(headers):
            raise ValueError("Unknown CSV format. This needs an explicit column mapping or the Holdview template.")
        mapping = {field: field for field in SCHEMAS[kind] if field in headers}
    if not REQUIRED[kind].issubset(set(mapping) | {k for k, v in metadata.items() if v != ""}):
        raise ValueError("This needs mappings for: " + ", ".join(sorted(REQUIRED[kind] - (set(mapping) | set(metadata)))))
    if any(key not in SCHEMAS[kind] or val not in headers for key, val in mapping.items()):
        raise ValueError("Column mapping does not match the CSV headers")
    reader = csv.DictReader(io.StringIO("\n".join(text.lstrip("\ufeff").splitlines()[skip_rows:])))
    parsed = []
    seen = set()
    for line, raw in enumerate(reader, skip_rows + 2):
        if None in raw or any(v is None for v in raw.values()):
            raise ValueError(f"Line {line}: column count does not match the header")
        row = {field: str(raw[mapping[field]] if field in mapping else metadata.get(field, "")).strip() for field in SCHEMAS[kind]}
        try:
            if kind != "prices":
                if row["broker"] not in {"Merrill", "Schwab", "Fidelity", "Vanguard"} or not row["account"]:
                    raise ValueError("this needs an explicit Merrill, Schwab, Fidelity or Vanguard broker and account name")
                row["ticker"] = row["ticker"].upper()
                if not row["ticker"] or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in row["ticker"]):
                    raise ValueError("this needs a valid ticker")
            if kind == "positions":
                if row["account_type"] not in {"IRA", "taxable"}:
                    raise ValueError("this needs account_type IRA or taxable")
                row["as_of"] = required_date(row["as_of"], "positions as-of date")
                if row["asset_type"] not in {"stock", "etf", "fund", "cash", "money_market"}:
                    raise ValueError("this needs asset_type stock, etf, fund, cash or money_market")
                key = (row["broker"], row["account"], row["ticker"])
                if key in seen:
                    raise ValueError("duplicate position for this account and ticker")
                seen.add(key)
                for field in ("shares", "price", "cost_basis"):
                    row[field] = dec(row[field], field, optional=field != "shares")
                if Decimal(row["shares"]) < 0:
                    raise ValueError("short positions are not supported")
                if row["price"] and Decimal(row["price"]) < 0:
                    raise ValueError("position price must be non-negative")
                if row["cost_basis"] and Decimal(row["cost_basis"]) < 0:
                    raise ValueError("position cost basis must be non-negative")
            elif kind == "lots":
                row["acquired"] = date.fromisoformat(row["acquired"]).isoformat()
                for field in ("shares", "cost_basis"):
                    row[field] = dec(row[field], field)
                if Decimal(row["shares"]) <= 0:
                    raise ValueError("lot shares must be positive")
                key = (row["broker"], row["account"], row["ticker"], row["lot_id"])
                if key in seen:
                    raise ValueError("duplicate lot ID")
                seen.add(key)
            elif kind == "transactions":
                row["date"] = date.fromisoformat(row["date"]).isoformat()
                if not row["transaction_id"]:
                    raise ValueError("this needs a stable transaction_id; identical same-day trades cannot be guessed apart")
                tx_key = (row["broker"], row["account"], row["transaction_id"])
                if tx_key in seen:
                    raise ValueError("duplicate transaction ID in this file")
                seen.add(tx_key)
                if row["action"] not in {"buy", "sell", "dividend", "drip", "split", "transfer"}:
                    raise ValueError("this needs action buy, sell, dividend, drip, split or transfer")
                for field in ("shares", "price", "amount", "realized_gain"):
                    row[field] = dec(row[field], field, optional=field != "shares")
                if Decimal(row["shares"]) < 0:
                    raise ValueError("use positive shares and an explicit action")
            else:
                row["date"] = date.fromisoformat(row["date"]).isoformat()
                if row["date"] in seen:
                    raise ValueError("duplicate price date")
                seen.add(row["date"])
                for field in ("open", "high", "low", "close", "volume", "adjusted_close"):
                    row[field] = dec(row[field], field, optional=field == "adjusted_close")
                if any(Decimal(row[f]) <= 0 for f in ("open", "high", "low", "close")) or Decimal(row["volume"]) < 0:
                    raise ValueError("prices must be positive and volume non-negative")
                if Decimal(row["high"]) < max(Decimal(row[f]) for f in ("open", "low", "close")) or Decimal(row["low"]) > min(Decimal(row[f]) for f in ("open", "high", "close")):
                    raise ValueError("OHLC prices are inconsistent")
        except (ValueError, InvalidOperation) as exc:
            raise ValueError(f"Line {line}: {exc}") from None
        parsed.append(row)
    if not parsed:
        raise ValueError("This needs at least one data row")
    return parsed


def import_csv(store, data):
    kind, text = data.get("kind", "positions"), data.get("content", "")
    headers = next(csv.reader(io.StringIO(text.lstrip('\ufeff'))), [])
    if merrill_kind(headers) or any(h in headers for h in ('Account Registration', 'Account #', 'COB Date', 'Symbol/CUSIP #')):
        from .merrill_import import import_pack
        return import_pack(store, [{'name': data.get('filename', 'Merrill export.csv'), 'content': text}])
    metadata = data.get("metadata") or {}
    from .import_history import record_import
    activity_broker = ''
    from . import fidelity
    # A Vanguard download holds both tables; the dialog imports its holdings, then its activity (part "activity").
    from . import hsbc, schwab, schwab_awards
    reader = broker_reader(text) if metadata.get("part") not in {"activity", "lots"} else None
    activity_reader = broker_reader(text, "activity")
    if reader:
        # A broker's positions download: recognized by its columns, so no mapping is needed.
        kind = "positions"
        types = {r["ticker"]: r["asset_type"] for r in store.rows("asset-types.csv")}
        extra = {"cash": metadata.get("cash", "")} if reader is schwab_awards else {}
        account_types = {**saved_account_types(store.rows("accounts.csv"), reader.BROKER), **(metadata.get("account_types") or {})}
        rows = reader.parse(text, metadata.get("as_of", ""), account_types, types, data.get("filename", ""), **extra)[0]
    elif hsbc.detect_realized(text):
        return _import_realized(store, data, hsbc)
    elif hsbc.detect_lots(text):
        # HSBC's Unrealized Gain/Loss covers the whole account, so it replaces that account's earlier lots.
        kind = "lots"
        parsed = hsbc.parse_lots(text, data.get("filename", ""), metadata.get("as_of", ""))
        rows, metadata = parsed["lots"], {**metadata, "as_of": parsed["as_of"]}
    elif fidelity.detect_closed(text):
        return _import_realized(store, data, fidelity)
    elif activity_reader and not fidelity.detect_lots(text):
        # The stated coverage applies to every account the download covers, including ones with no activity.
        kind = "transactions"
        broker = activity_reader.BROKER
        extra = {"account": metadata["account"]} if broker == "Schwab" and metadata.get("account") else {}
        parsed = activity_reader.parse_activity(text, data.get("filename", ""), **extra)
        rows = parsed["rows"]
        covers = parsed.get("covers")
        if broker == "Schwab" and not covers:
            raise ValueError("this needs the Schwab account this history belongs to")
        stated = bool(metadata.get("coverage_start") and metadata.get("coverage_end"))
        metadata = {"coverage_start": parsed["start"], "coverage_end": parsed["end"], **{k: v for k, v in metadata.items() if v and k not in {"account", "part"}}}
        if "coverage_accounts" not in metadata:
            metadata["coverage_accounts"] = covers or [a["account"] for a in store.rows("accounts.csv") if a["broker"] == broker]
        if not rows and not stated:
            raise ValueError(f"this {broker} activity file has no rows")
        # A period with no activity still counts as covered once its dates are stated.
        activity_broker = broker
    elif metadata.get("part") == "lots" and schwab_awards.detect_text(text):
        # Schwab's Equity Details: every vest still held is a lot; replaces that account's earlier lots.
        kind = "lots"
        parsed = schwab_awards.parse_lots(text, data.get("filename", ""), metadata.get("as_of", ""))
        rows, metadata = parsed["lots"], {**metadata, "as_of": parsed["as_of"]}
    elif schwab.detect_lots(text):
        # Schwab's Lot Details: one holding in one account, named by its last digits.
        kind = "lots"
        parsed = schwab.parse_lots(text, [a["account"] for a in store.rows("accounts.csv") if a["broker"] == "Schwab"])
        rows, metadata = parsed["lots"], {**metadata, "as_of": parsed["as_of"]}
    elif fidelity.detect_lots(text):
        # One holding's lots in one account; dated by the download line, like Fidelity's positions file.
        kind = "lots"
        parsed = fidelity.parse_lots(text, data.get("filename", ""))
        rows, metadata = parsed["lots"], {**metadata, "as_of": parsed["as_of"]}
    else:
        rows = parse_csv(kind, text, metadata, data.get("mapping"), int(data.get("skip_rows", 0)))
    # An entered cash balance is part of what was imported: a new amount for the same file is a new import.
    if kind == "transactions" and not rows:
        # An empty download is the same text for every period: the period itself is what was imported.
        metadata["empty_period"] = [metadata.get("coverage_start", ""), metadata.get("coverage_end", "")]
    # A new tax treatment for an account already in Holdview is a new import of the same file.
    saved_types = {(a["broker"], a["account"]): a["account_type"] for a in store.rows("accounts.csv")} if kind == "positions" else {}
    retyped = sorted({(r["broker"], r["account"], r["account_type"]) for r in rows if saved_types.get((r["broker"], r["account"]), r["account_type"]) != r["account_type"]}) if kind == "positions" else []
    identity = digest(json.dumps({"content": text, "kind": kind, **({"account_types": retyped} if retyped else {}), **({"period": metadata["empty_period"]} if metadata.get("empty_period") else {}), **({"cash": str(metadata["cash"])} if kind == "positions" and metadata.get("cash") else {}), "accounts": sorted({(r["broker"], r["account"]) for r in rows}) if kind != "prices" else [data.get("ticker", ""), data.get("source", "Imported CSV")]}, sort_keys=True))
    with store.lock:
        if any(x["hash"] == identity for x in store.rows("exports/imports.csv")):
            return {"duplicate": True, "message": "Already imported; original and snapshot preserved"}
        if kind == "prices":
            ticker = str(data.get("ticker", "")).upper().strip()
            if not ticker or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in ticker):
                raise ValueError("Choose a ticker for this price history")
            source_name = data.get("source", "Imported CSV")
            source_id = source_name if source_name in {"yahoo", "tiingo", "fmp"} else "local"
            cache = f"prices/cache/{source_id}/{ticker}"
            existing = {} if data.get("replace_history") else {r["date"]: r for r in store.rows(cache + ".csv")}
            existing.update({r["date"]: r for r in rows})
            merged = [existing[d] for d in sorted(existing)]
            source_meta = [{"source": source_name, "fetched": now(), "adjustment": data.get("adjustment", "unspecified"),
                            **{k: str(v) for k, v in (data.get("source_details") or {}).items() if k in {"currency", "timezone", "url", "interval", "ohlc_basis", "history_range", "cache_seconds", "quote_price", "quote_timestamp", "regular_start", "regular_end", "company_name"}}}]
            store.put_rows(cache + ".csv", merged, SCHEMAS["prices"])
            store.put_rows(cache + "-source.csv", source_meta)
            store.put_rows(f"prices/{ticker}.csv", merged, SCHEMAS["prices"])
            store.put_rows(f"prices/{ticker}-source.csv", source_meta)
            from .price_cache import activate
            activate(store, ticker, "")
            snapshot_id = ""
        else:
            snap = store.snapshot()
            positions, lots = snap["positions"], snap["lots"]
            accounts = {(a["broker"], a["account"]): a for a in store.rows("accounts.csv")}
            scopes = {(r["broker"], r["account"]) for r in rows}
            if kind == "transactions" and metadata.get("coverage_accounts"):
                # An all-accounts download also covers accounts that had no activity in that period.
                scopes |= {(activity_broker, account) for account in metadata["coverage_accounts"]}
            if kind != "positions" and not scopes.issubset(accounts):
                raise ValueError("Import positions for these accounts first")
            if kind == "positions":
                positions = [r for r in positions if (r["broker"], r["account"]) not in scopes] + rows
                for row in rows:
                    key = row["broker"], row["account"]
                    old = accounts.get(key, {})
                    accounts[key] = {**old, "broker": key[0], "account": key[1], "account_type": row["account_type"], "as_of": row["as_of"], "transactions_from": old.get("transactions_from", ""), "transactions_through": old.get("transactions_through", ""), "lots_as_of": old.get("lots_as_of", "")}
                    if row.get("registration"):  # Fidelity's account name, so the account shows by name, not number.
                        accounts[key]["registration"] = row["registration"]
                for key in scopes:
                    if len({r["as_of"] for r in rows if (r["broker"], r["account"]) == key}) != 1 or len({r["account_type"] for r in rows if (r["broker"], r["account"]) == key}) != 1:
                        raise ValueError("Each account needs one as-of date and account type")
            elif kind == "lots":
                # Fidelity and Schwab download lots one holding at a time, so its file replaces only that holding's lots.
                held = {(r["broker"], r["account"], r["ticker"]) for r in rows} if rows[0].get("source_format") in {"fidelity", "schwab-lots"} else None
                lots = [r for r in lots if ((r["broker"], r["account"], r["ticker"]) not in held if held is not None else (r["broker"], r["account"]) not in scopes)] + rows
                as_of = metadata.get("as_of", "")
                as_of = required_date(as_of, "lots as-of date")
                for key in scopes:
                    accounts[key]["lots_as_of"] = as_of
            else:
                start, end = metadata.get("coverage_start", ""), metadata.get("coverage_end", "")
                start = required_date(start, "transaction coverage start")
                end = required_date(end, "transaction coverage end")
                if start > end or any(not start <= r["date"] <= end for r in rows):
                    raise ValueError("Transaction dates must fall inside the stated coverage")
                for key in scopes:
                    a = accounts[key]
                    old_start, old_end = a["transactions_from"], a["transactions_through"]
                    if old_end and (date.fromisoformat(start) - date.fromisoformat(old_end)).days > 1:
                        raise ValueError("Transaction history has a gap; import the missing date range first")
                    if old_start and (date.fromisoformat(old_start) - date.fromisoformat(end)).days > 1:
                        raise ValueError("Transaction history has a gap; import the missing date range first")
                    a["transactions_from"] = min(start, old_start) if old_start else start
                    a["transactions_through"] = max(end, old_end)
                old_rows = store.rows("transactions.csv")
                by_id = {r["_id"]: r for r in old_rows}
                for row in rows:
                    key_data = {k: v for k, v in row.items() if k not in {"transaction_id"}}
                    txn_id = digest(json.dumps([row["broker"], row["account"], row["transaction_id"]], sort_keys=True)) if row["transaction_id"] else digest(json.dumps(key_data, sort_keys=True))
                    prior = by_id.get(txn_id)
                    if prior and row.get("source_format") == "fidelity" and not row["realized_gain"] and prior.get("realized_gain"):
                        # A later download of the same period: keep the gain Closed positions supplied.
                        row = {**row, "realized_gain": prior["realized_gain"], "description2": prior.get("description2", row["description2"])}
                    if txn_id in by_id and any(by_id[txn_id].get(k) != v for k, v in row.items()):
                        raise ValueError("A transaction ID conflicts with an earlier import")
                    by_id[txn_id] = {**row, "_id": txn_id}
                store.put_rows("transactions.csv", sorted(by_id.values(), key=lambda r: r["date"]), SCHEMAS["transactions"] + ["_id"])
            snapshot_id = uid()
            base = "snapshots/" + snapshot_id
            store.write(base + "-positions.csv", csv_text(positions, SCHEMAS["positions"]), immutable=True)
            store.write(base + "-lots.csv", csv_text(lots, SCHEMAS["lots"]), immutable=True)
            account_fields = list(dict.fromkeys(k for a in accounts.values() for k in a))
            store.write(base + "-accounts.csv", csv_text(list(accounts.values()), account_fields), immutable=True)
            store.put_rows("accounts.csv", list(accounts.values()), account_fields)
            store.append("snapshots/index.csv", {"id": snapshot_id, "created": now(), "import_hash": identity})
        store.write("exports/" + identity + ".csv", text, immutable=True)
        brokers = sorted({r['broker'] for r in rows}) if kind != 'prices' else []
        import_accounts = {r['account'] for r in rows} if kind != 'prices' else set()
        if kind == 'transactions':
            import_accounts.update(metadata.get('coverage_accounts') or [])
        record_import(store, identity, kind, len(rows), snapshot_id, filename=data.get('filename', ''),
                      broker=', '.join(brokers) or activity_broker or metadata.get('broker', ''),
                      accounts=import_accounts, part=kind)
        return {"duplicate": False, "import_ids": [identity], "rows": len(rows), "snapshot": snapshot_id, "message": f"Imported {len(rows)} {kind} rows"}


def _import_realized(store, data, reader):
    from . import fidelity
    from .import_history import record_import
    text = data['content']
    closed = reader is fidelity
    parsed = reader.parse_closed(text) if closed else reader.parse_realized(text)
    accounts = {r['account'] for r in parsed['rows']} if closed else {key[0] for key in (*parsed['sales'], *parsed['totals'])}
    part = 'closed' if closed else 'realized'
    identity = digest(json.dumps({'content': text, 'broker': reader.BROKER, 'part': part}, sort_keys=True))
    with store.lock:
        if any(r['hash'] == identity for r in store.rows('exports/imports.csv')):
            return {'duplicate': True, 'rows': 0, 'message': 'Already imported; original and record preserved'}
        path = f'exports/{identity}.csv'
        if store.path(path).exists() and store.path(path).read_bytes() != text.encode('utf-8'):
            raise ValueError('Stored original differs from this import')
        result = reader.apply_closed(store, text) if closed else reader.apply_realized(store, text)
        if not store.path(path).exists():
            store.write(path, text, immutable=True)
        count = len(parsed['rows']) if closed else len(parsed['sales'])
        record_import(store, identity, 'realized', count, filename=data.get('filename', ''),
                      broker=reader.BROKER, accounts=accounts, part=part)
    filled = len(result['filled'])
    return {'duplicate': False, 'import_ids': [identity], 'rows': filled, 'unresolved': result['unresolved'],
            'message': f"Realized gains added to {filled} sale{'' if filled == 1 else 's'}" +
                       (f"; {len(result['unresolved'])} need sale-level detail" if result['unresolved'] else '')}
