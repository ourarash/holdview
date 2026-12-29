"""Release 2 feed state: _seen.json, saved.json citations, additive ranking, SEC feed interleaving & snapshot pagination."""
from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha1
import json
import re
import threading
import time
from urllib.parse import urlsplit
import uuid

from .news import (
    SUMMARY_MAX_CHARS,
    _clean_text,
    _news_write_lock,
    _parse_iso_dt,
    all_news_view,
    compute_article_id,
    iter_ticker_news_paths,
    is_news_stale,
    load_news_record,
    sanitize_url,
)
from .portfolio import portfolio
from .store import now

SEEN_PATH = "research/news/_seen.json"
NEWS_SCOPES = {"all", "macro", "holdings", "sec", "focus"}
# "Focus" is the daily-reading default: stories about holdings big enough to act on, no SEC filings.
FOCUS_MIN_WEIGHT_PCT = 2.0


def _in_focus(item) -> bool:
    if item.get("is_sec") or item.get("topic") == "filing" or item.get("provider") == "sec":
        return False
    entries = item.get("tickers") or [{"ticker": item.get("ticker"), "scope": item.get("scope"), "weight_total": item.get("weight_total")}]
    return any(t.get("scope", item.get("scope")) == "holding" and float(t.get("weight_total") or 0) >= FOCUS_MIN_WEIGHT_PCT
               for t in entries)
SAVED_PATH = "research/news/saved.json"
META_PATH = "research/news/_meta.json"

SNAPSHOT_TTL_SECONDS = 20 * 60
SNAPSHOT_MAX_ENTRIES = 64
FEED_CACHE_MAX_ENTRIES = 8

_PRIMARY_QUALITY_SOURCES = {
    "sec edgar",
    "sec filing",
    "federal reserve",
    "federal reserve rss",
    "reuters",
    "bloomberg",
    "benzinga",
    "seekingalpha",
    "seeking alpha",
    "cnbc",
    "cnbc world rss",
    "wsj",
    "financial times",
    "ap",
    "associated press",
}

KNOWN_SUBSCRIBER_DOMAINS = {
    "wsj.com",
    "barrons.com",
    "ft.com",
    "bloomberg.com",
    "seekingalpha.com",
    "economist.com",
    "theinformation.com",
    "investors.com",
    "nytimes.com",
    "washingtonpost.com",
    "businessinsider.com",
    "fortune.com",
    "theatlantic.com",
    "newyorker.com",
    "latimes.com",
    "thetimes.co.uk",
    "telegraph.co.uk",
    "nikkei.com",
    "asia.nikkei.com",
}

GATED_INDEX_PATH = "research/news/articles/_gated.json"


def load_gated_index(store) -> dict:
    """Stories and sites that Holdview's clean read found behind a paywall or login wall."""
    path = store.path(GATED_INDEX_PATH)
    try:
        raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        raw = {}
    ids = raw.get("ids") if isinstance(raw.get("ids"), dict) else {}
    domains = raw.get("domains") if isinstance(raw.get("domains"), dict) else {}
    return {"ids": ids, "domains": domains}

KNOWN_SUBSCRIBER_SOURCES = {
    "wsj",
    "wall street journal",
    "the wall street journal",
    "barron's",
    "barrons",
    "financial times",
    "ft",
    "bloomberg",
    "seekingalpha",
    "seeking alpha",
    "the economist",
    "investor's business daily",
    "ibd",
}

_CLUSTER_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in", "into", "is",
    "its", "new", "of", "on", "or", "over", "says", "that", "the", "this", "to", "up", "with",
}

_snapshot_lock = threading.Lock()
_SNAPSHOTS: OrderedDict[str, dict] = OrderedDict()
_feed_cache_lock = threading.Lock()
_FEED_CACHE: OrderedDict[tuple[str, bool], dict] = OrderedDict()


def current_generation_id(store) -> str:
    """Return a workspace feed generation token advancing on cached news or filings updates."""
    meta_path = store.path(META_PATH)
    seq = 0
    if meta_path.is_file():
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            seq = int(raw.get("generation_seq") or 0)
        except (OSError, ValueError, TypeError):
            seq = 0

    sig_parts: list[str] = [f"seq:{seq}"]
    for p in iter_ticker_news_paths(store):
        try:
            st = p.stat()
            sig_parts.append(f"{p.name}:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            pass
    filings_path = store.path("filings/events.csv")
    if filings_path.is_file():
        try:
            st = filings_path.stat()
            sig_parts.append(f"filings:{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            pass
    return sha1("|".join(sig_parts).encode("utf-8")).hexdigest()[:12]


def bump_news_generation(store) -> int:
    """Atomically increment the workspace feed generation counter inside _news_write_lock."""
    with _news_write_lock(store):
        path = store.path(META_PATH)
        seq = 0
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                seq = int(raw.get("generation_seq") or 0)
            except (OSError, ValueError, TypeError):
                seq = 0
        seq += 1
        store.write(META_PATH, json.dumps({"generation_seq": seq, "updated_at": now()}, indent=2))
        return seq


def clear_snapshot_cache(store=None) -> None:
    """Clear in-memory snapshots and merged feeds, optionally for one workspace."""
    ws_key = str(store.root) if store is not None else None
    with _snapshot_lock:
        if ws_key is None:
            _SNAPSHOTS.clear()
        else:
            for sid in [k for k, v in _SNAPSHOTS.items() if v.get("workspace_key") == ws_key]:
                _SNAPSHOTS.pop(sid, None)
    with _feed_cache_lock:
        for key in list(_FEED_CACHE):
            if ws_key is None or key[0] == ws_key:
                _FEED_CACHE.pop(key, None)


def _load_seen_unlocked(store) -> dict:
    path = store.path(SEEN_PATH)
    if not path.is_file():
        return {"last_visit_at": "", "seen_ids": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"last_visit_at": "", "seen_ids": {}}
    if not isinstance(raw, dict):
        return {"last_visit_at": "", "seen_ids": {}}
    seen_ids = raw.get("seen_ids")
    return {
        "last_visit_at": str(raw.get("last_visit_at") or ""),
        "seen_ids": {str(k): str(v) for k, v in seen_ids.items() if k} if isinstance(seen_ids, dict) else {},
    }


def _save_seen_unlocked(store, state: dict) -> None:
    store.write(SEEN_PATH, json.dumps(state, indent=2, ensure_ascii=False))


def load_seen_state(store) -> dict:
    """Load persisted last_visit_at and read article_id map."""
    with _news_write_lock(store):
        return _load_seen_unlocked(store)


def mark_news_visit(store, *, visit_at: str | None = None) -> dict:
    """Advance the News page visit watermark used to highlight 'New since last visit' items."""
    stamp = str(visit_at or now())
    with _news_write_lock(store):
        state = _load_seen_unlocked(store)
        prev = state.get("last_visit_at") or ""
        if not prev or stamp >= prev or visit_at is not None:
            state["last_visit_at"] = stamp
            _save_seen_unlocked(store, state)
        return {"last_visit_at": state["last_visit_at"], "previous_visit_at": prev}


def _resolve_canonical_map(store) -> dict[str, str]:
    alias_to_canon: dict[str, str] = {}
    for p in iter_ticker_news_paths(store):
        sym = p.stem.upper()
        rec = load_news_record(store, sym)
        for row in rec.get("items") or []:
            aid = str(row.get("article_id") or "")
            if not aid:
                continue
            alias_to_canon[aid] = aid
            for alias in row.get("aliases") or []:
                if alias:
                    alias_to_canon[str(alias)] = aid
    return alias_to_canon


def mark_news_seen(store, article_ids: list[str], *, seen: bool = True, seen_at: str | None = None) -> dict:
    """Persist read/unread article IDs in _seen.json resolving any absorbed aliases."""
    stamp = str(seen_at or now())
    ids = [str(a).strip() for a in (article_ids or []) if str(a).strip()]
    with _news_write_lock(store):
        alias_map = _resolve_canonical_map(store)
        state = _load_seen_unlocked(store)
        seen_map = state["seen_ids"]
        for raw_id in ids:
            canon = alias_map.get(raw_id, raw_id)
            if seen:
                seen_map.setdefault(canon, stamp)
            else:
                seen_map.pop(raw_id, None)
                seen_map.pop(canon, None)
        _save_seen_unlocked(store, state)
        return {"count": len(ids), "seen_total": len(seen_map)}


def prune_seen_ids(store, *, active_ids: set[str] | None = None) -> int:
    """Remove read IDs from _seen.json once their underlying articles drop out of cache (unless saved)."""
    with _news_write_lock(store):
        state = _load_seen_unlocked(store)
        seen_map = state["seen_ids"]
        if not seen_map:
            return 0
        if active_ids is None:
            keep_ids: set[str] = set()
            for p in iter_ticker_news_paths(store):
                rec = load_news_record(store, p.stem.upper())
                for row in rec.get("items") or []:
                    aid = str(row.get("article_id") or "")
                    if aid:
                        keep_ids.add(aid)
                    for alias in row.get("aliases") or []:
                        if alias:
                            keep_ids.add(str(alias))
            for filing in store.rows("filings/events.csv"):
                acc = str(filing.get("accession") or "").strip()
                if acc:
                    keep_ids.add(f"sec:{acc}")
        else:
            keep_ids = set(active_ids)

        for saved_row in _load_saved_unlocked(store)["items"]:
            aid = str(saved_row.get("article_id") or "")
            if aid:
                keep_ids.add(aid)
            for alias in saved_row.get("aliases") or []:
                if alias:
                    keep_ids.add(str(alias))

        to_drop = [aid for aid in seen_map if aid not in keep_ids]
        for aid in to_drop:
            seen_map.pop(aid, None)
        if to_drop:
            _save_seen_unlocked(store, state)
        return len(to_drop)


def _load_saved_unlocked(store) -> dict:
    path = store.path(SAVED_PATH)
    if not path.is_file():
        return {"items": []}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"items": []}
    rows = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        return {"items": []}
    return {"items": [dict(r) for r in rows if isinstance(r, dict) and r.get("title")]}


def _save_saved_unlocked(store, data: dict) -> None:
    store.write(SAVED_PATH, json.dumps(data, indent=2, ensure_ascii=False))


def saved_news_citations(store, *, ticker: str | None = None) -> list[dict]:
    """Return lightweight saved news citations sorted newest saved_at first."""
    sym = str(ticker or "").strip().upper()
    with _news_write_lock(store):
        items = _load_saved_unlocked(store)["items"]
    if sym:
        items = [
            it
            for it in items
            if it.get("ticker") == sym or sym in (it.get("tickers") or [])
        ]
    return sorted(items, key=lambda r: str(r.get("saved_at") or ""), reverse=True)


def saved_news_context_slice(store, *, ticker: str | None = None, max_bytes: int = 3500) -> list[dict]:
    """Return bounded, untrusted-quoted saved news citations with explicit evidence_kind for AI context."""
    items = saved_news_citations(store, ticker=ticker)
    selected: list[dict] = []
    for row in items:
        ev_kind = str(row.get("evidence_kind") or "headline_excerpt")
        full_txt = str(row.get("full_text") or "")
        entry = {
            "article_id": str(row.get("article_id") or ""),
            "title": _clean_text(row.get("title"), 180),
            "published": str(row.get("published_at") or "")[:10],
            "source": _clean_text(row.get("source"), 60),
            "url": sanitize_url(row.get("url")),
            "evidence_kind": ev_kind,
            **({"excerpt": _clean_text(row.get("excerpt"), 400)} if row.get("excerpt") else {}),
            **({"full_text": _clean_text(full_txt, 1400)} if ev_kind == "full_text" and full_txt else {}),
        }
        cand = selected + [entry]
        if len(json.dumps(cand, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > max_bytes:
            break
        selected = cand
    return selected


def save_news_citation(store, item_or_id) -> dict:
    """Save a lightweight news reference to research/news/saved.json (independent of web_sources.py)."""
    if isinstance(item_or_id, str):
        req_id = item_or_id.strip()
        payload = {}
    elif isinstance(item_or_id, dict):
        payload = dict(item_or_id)
        req_id = str(payload.get("article_id") or payload.get("id") or "").strip()
    else:
        raise ValueError("This needs a valid article citation")

    lookup_item = None
    if req_id:
        all_cards = _merged_feed_cards(store, include_filings=True, cluster=False)["items"]
        for card in all_cards:
            ids = {card.get("article_id"), *(card.get("aliases") or [])}
            if req_id in ids:
                lookup_item = card
                break

    src = lookup_item or payload
    title = _clean_text(src.get("title"), 220)
    url = sanitize_url(src.get("final_url") or src.get("url"))
    if not title:
        raise ValueError("Unknown article or missing headline")

    aid = str(src.get("article_id") or req_id or compute_article_id(
        str(src.get("provider") or ""),
        url=url,
        title=title,
        published=str(src.get("published_at") or src.get("published") or ""),
        source=str(src.get("source") or ""),
    ))
    raw_tickers = src.get("tickers") or []
    ticker_syms: list[str] = []
    for t in raw_tickers:
        sym = str(t.get("ticker") if isinstance(t, dict) else t or "").strip().upper()
        if sym and sym not in ticker_syms:
            ticker_syms.append(sym)
    primary_ticker = str(src.get("ticker") or (ticker_syms[0] if ticker_syms else "")).strip().upper()
    if primary_ticker and primary_ticker not in ticker_syms:
        ticker_syms.insert(0, primary_ticker)

    evidence_kind = str(payload.get("evidence_kind") or src.get("evidence_kind") or "headline_excerpt")
    if evidence_kind not in {"headline_excerpt", "full_text"}:
        evidence_kind = "headline_excerpt"

    full_text_val = ""
    if evidence_kind == "full_text":
        from .news_reader import read_cached_article
        reader_rec = read_cached_article(store, aid)
        if isinstance(reader_rec, dict) and reader_rec.get("ok") and reader_rec.get("text"):
            full_text_val = str(reader_rec["text"])[:8000]
        elif payload.get("full_text"):
            full_text_val = str(payload["full_text"])[:8000]
        else:
            evidence_kind = "headline_excerpt"

    excerpt_raw = full_text_val or src.get("excerpt") or src.get("summary") or ""
    record = {
        "article_id": aid,
        **({"aliases": sorted(set(src.get("aliases") or []))} if src.get("aliases") else {}),
        "ticker": primary_ticker or "MACRO",
        "tickers": ticker_syms or ([primary_ticker] if primary_ticker else ["MACRO"]),
        "title": title,
        "excerpt": _clean_text(excerpt_raw, SUMMARY_MAX_CHARS),
        **({"full_text": full_text_val} if full_text_val else {}),
        "url": url,
        "source": _clean_text(src.get("source") or "News", 60),
        "published_at": str(src.get("published_at") or src.get("published") or ""),
        "saved_at": now(),
        "evidence_kind": evidence_kind,
    }

    with _news_write_lock(store):
        saved = _load_saved_unlocked(store)
        known_ids = {aid, *(record.get("aliases") or [])}
        items = [
            it
            for it in saved["items"]
            if not ({it.get("article_id"), *(it.get("aliases") or [])} & known_ids)
        ]
        items.insert(0, record)
        saved["items"] = items
        _save_saved_unlocked(store, saved)
    return {"saved": True, "item": record, "total": len(items)}


def unsave_news_citation(store, article_id: str) -> dict:
    """Remove a saved news citation by canonical article_id or alias."""
    req = str(article_id or "").strip()
    if not req:
        raise ValueError("This needs an article_id")
    with _news_write_lock(store):
        alias_map = _resolve_canonical_map(store)
        canon = alias_map.get(req, req)
        saved = _load_saved_unlocked(store)
        before = len(saved["items"])
        kept = [
            it
            for it in saved["items"]
            if req not in {it.get("article_id"), *(it.get("aliases") or [])}
            and canon not in {it.get("article_id"), *(it.get("aliases") or [])}
        ]
        if len(kept) != before:
            saved["items"] = kept
            _save_saved_unlocked(store, saved)
        return {"saved": False, "removed": before - len(kept), "total": len(kept)}


def _sec_filing_items(store, weights: dict[str, float]) -> list[dict]:
    """Convert filings/events.csv rows into uniform feed cards marked topic='filing'."""
    from .filing_facts import enrich
    out: list[dict] = []
    facts_cache: dict = {}
    for row in store.rows("filings/events.csv"):
        sym = str(row.get("ticker") or "").strip().upper()
        acc = str(row.get("accession") or "").strip()
        form = str(row.get("form") or "SEC").strip()
        fdate = str(row.get("filed") or row.get("date") or "")[:10]
        if not sym or not acc or not fdate:
            continue
        url = sanitize_url(row.get("url"))
        weight = float(weights.get(sym, 0.0))
        scope = "holding" if sym in weights else "other"
        first_seen = str(row.get("first_seen") or fdate)
        first_seen_iso = first_seen if "T" in first_seen else f"{first_seen[:10]}T00:00:00+00:00"
        pub_iso = f"{fdate}T21:00:00+00:00"
        aid = compute_article_id("sec", native_id=acc)
        facts = enrich(store, row, facts_cache) if scope == "holding" else {"label": "", "numbers": "", "routine": False, "serious": False}
        title = f"{sym} · {facts['label']} (Form {form})" if facts["label"] else f"{sym} filed Form {form} with the SEC"
        out.append(
            {
                "article_id": aid,
                "ticker": sym,
                "scope": scope,
                "weight_total": weight,
                "relevance": "direct",
                "tickers": [{"ticker": sym, "scope": scope, "weight_total": weight, "relevance": "direct"}],
                "title": title,
                "summary": facts["numbers"] or f"Official SEC {form} filing (accession {acc}).",
                "accession": acc,
                "form": form,
                "filing_label": facts["label"],
                "filing_routine": facts["routine"],
                "filing_serious": facts["serious"],
                "published": fdate,
                "published_at": pub_iso,
                "fetched_at": first_seen_iso,
                "first_seen_at": first_seen_iso,
                "source": "SEC EDGAR",
                "provider": "sec",
                "topic": "filing",
                "is_sec": True,
                "url": url,
            }
        )
    return out


def _extract_host(url: str) -> str:
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


PAYWALLED_SITE_MIN_HITS = 2


def classify_access(card: dict, url_cache_entries: dict | None = None, gated: dict | None = None) -> tuple[str, str]:
    """Classify article access as ('known_subscriber' | 'unknown', resolved_or_source_domain)."""
    if gated:
        ids = {str(card.get("article_id") or ""), *(str(a) for a in (card.get("aliases") or []))}
        if ids & set(gated.get("ids") or {}):
            return "known_subscriber", str(card.get("domain") or "")
    domain = str(card.get("domain") or "").strip().lower()
    raw_url = str(card.get("url") or "").strip()
    final_url = str(card.get("final_url") or "").strip()
    if not domain and final_url:
        domain = _extract_host(final_url)
    if not domain and raw_url and url_cache_entries:
        cached = url_cache_entries.get(raw_url)
        if isinstance(cached, dict) and cached.get("domain"):
            domain = str(cached["domain"]).strip().lower()
    if not domain and raw_url:
        host = _extract_host(raw_url)
        if host and host not in {"finnhub.io", "news.google.com"}:
            domain = host

    if domain and any(domain == d or domain.endswith(f".{d}") for d in KNOWN_SUBSCRIBER_DOMAINS):
        return "known_subscriber", domain
    # Sites where clean reads keep hitting a paywall are treated as paywalled for every story.
    if domain and gated and int((gated.get("domains") or {}).get(domain) or 0) >= PAYWALLED_SITE_MIN_HITS:
        return "known_subscriber", domain

    src_l = " ".join(str(card.get("source") or "").lower().split())
    if src_l in KNOWN_SUBSCRIBER_SOURCES:
        return "known_subscriber", domain
    return "unknown", domain


def _title_tokens(title: str) -> set[str]:
    words = re.sub(r"[^a-z0-9\s]", " ", str(title or "").lower()).split()
    return {w for w in words if (w.isdigit() or len(w) >= 2) and w not in _CLUSTER_STOPWORDS}


def _cluster_rep_score(card: dict) -> tuple:
    """Rank cluster candidates: source quality and summary completeness strictly before thumbnail quality."""
    src_l = str(card.get("source") or "").strip().lower()
    is_quality = src_l in _PRIMARY_QUALITY_SOURCES
    is_open = card.get("access") != "known_subscriber"
    quality_tier = 3 if (is_quality and is_open) else (2 if is_quality else (1 if is_open else 0))
    summary = str(card.get("summary") or "").strip()
    has_rich_summary = 1 if len(summary) >= 80 else 0
    is_direct = 1 if card.get("relevance") == "direct" else 0
    has_thumb = 1 if card.get("image") else 0
    ts = str(card.get("published_at") or card.get("published") or "")
    return (quality_tier, has_rich_summary, len(summary), is_direct, has_thumb, ts)


def cluster_news_cards(
    cards: list[dict],
    *,
    window_hours: float = 4.0,
    similarity_threshold: float = 0.70,
) -> list[dict]:
    """Group sibling wire pickups in sliding time windows picking quality & completeness first."""
    if not cards:
        return []
    ordered = sorted(cards, key=lambda r: (str(r.get("published_at") or r.get("published") or ""), float(r.get("weight_total") or 0.0)), reverse=True)
    tokenized = [_title_tokens(c.get("title") or "") for c in ordered]
    timestamps = [_parse_iso_dt(c.get("published_at") or c.get("published")) for c in ordered]

    used = [False] * len(ordered)
    clusters: list[dict] = []
    window_sec = window_hours * 3600.0

    for i, base_card in enumerate(ordered):
        if used[i]:
            continue
        used[i] = True
        members = [base_card]
        base_tokens = tokenized[i]
        base_dt = timestamps[i]
        is_sec = bool(base_card.get("is_sec") or base_card.get("provider") == "sec")

        if not is_sec and len(base_tokens) >= 3:
            for j in range(i + 1, len(ordered)):
                if used[j]:
                    continue
                cand = ordered[j]
                if cand.get("is_sec") or cand.get("provider") == "sec":
                    continue
                cand_dt = timestamps[j]
                if base_dt is not None and cand_dt is not None:
                    delta = abs((base_dt - cand_dt).total_seconds())
                    if delta > window_sec:
                        # Ordered newest-first; once gap exceeds window_sec cleanly break.
                        break
                cand_tokens = tokenized[j]
                if len(cand_tokens) < 3:
                    continue
                union = base_tokens | cand_tokens
                if not union:
                    continue
                sim = len(base_tokens & cand_tokens) / len(union)
                if sim >= similarity_threshold:
                    used[j] = True
                    members.append(cand)

        if len(members) == 1:
            rep = dict(base_card)
            rep["cluster_id"] = f"cluster:{rep.get('article_id') or i}"
            rep["cluster_size"] = 1
            clusters.append(rep)
            continue

        winner = dict(max(members, key=_cluster_rep_score))
        others = [m for m in members if m.get("article_id") != winner.get("article_id")]
        winner["cluster_id"] = f"cluster:{winner.get('article_id') or i}"
        winner["cluster_size"] = len(members)
        winner["cluster_others"] = [
            {
                "article_id": str(m.get("article_id") or ""),
                "title": str(m.get("title") or ""),
                "source": str(m.get("source") or "News"),
                "published": str(m.get("published") or ""),
                "published_at": str(m.get("published_at") or ""),
                "url": str(m.get("url") or ""),
                "access": str(m.get("access") or "unknown"),
            }
            for m in others
        ]
        # Union tickers, freshness flags & missing media gracefully across the cluster.
        ticker_map = {t["ticker"]: dict(t) for t in (winner.get("tickers") or []) if t.get("ticker")}
        for m in others:
            if not winner.get("summary") and m.get("summary"):
                winner["summary"] = m["summary"]
            if not winner.get("image") and m.get("image"):
                winner["image"] = m["image"]
            for t in m.get("tickers") or []:
                sym = t.get("ticker")
                if not sym:
                    continue
                if sym not in ticker_map:
                    ticker_map[sym] = dict(t)
                elif t.get("relevance") == "direct" and ticker_map[sym].get("relevance") != "direct":
                    ticker_map[sym]["relevance"] = "direct"
            if m.get("is_new"):
                winner["is_new"] = True
            if m.get("is_saved"):
                winner["is_saved"] = True
        winner["tickers"] = sorted(
            ticker_map.values(),
            key=lambda t: (1 if t["ticker"] != "MACRO" else 0, 1 if t.get("relevance") == "direct" else 0, float(t.get("weight_total") or 0)),
            reverse=True,
        )
        clusters.append(winner)

    return clusters


def _annotate_freshness(
    cards: list[dict],
    seen_state: dict,
    saved_ids: set[str],
    url_cache_entries: dict | None = None,
    *,
    last_visit_override: str | None = None,
    gated: dict | None = None,
    access_already_classified: bool = False,
) -> list[dict]:
    seen_ids = set((seen_state.get("seen_ids") or {}).keys())
    last_visit = str(seen_state.get("last_visit_at") or "") if last_visit_override is None else str(last_visit_override)
    out: list[dict] = []
    for card in cards:
        c = dict(card)
        all_ids = {str(c.get("article_id") or ""), *(str(a) for a in (c.get("aliases") or []))}
        all_ids.discard("")
        is_read = bool(all_ids & seen_ids)
        first_seen = str(c.get("first_seen_at") or c.get("fetched_at") or "")
        is_new = bool(last_visit and first_seen and first_seen > last_visit)
        if not access_already_classified:
            access, domain = classify_access(c, url_cache_entries, gated)
            c["access"] = access
            if domain and not c.get("domain"):
                c["domain"] = domain
        c["is_unread"] = not is_read
        c["is_new"] = is_new
        c["is_saved"] = bool(all_ids & saved_ids)
        out.append(c)
    return out


def _feed_signature(store, position_state, include_filings):
    # Only portfolio fields used for news relevance and holding weights belong here.
    holdings = tuple(
        (str(h.get("ticker") or ""), str(h.get("asset_type") or ""),
         str(h.get("weight_total")), str(h.get("description") or ""))
        for h in position_state.get("holdings") or []
    )
    paths = ["research/news/_aliases.json", "filings/tickers.csv", "watchlist.csv",
             "research/news/_url_cache.json", GATED_INDEX_PATH]
    if include_filings:
        paths.extend(f"research/fundamentals/{str(h.get('ticker') or '').upper()}.json"
                     for h in position_state.get("holdings") or [] if h.get("ticker"))
    files = []
    for relative in paths:
        path = store.path(relative)
        try:
            stat = path.stat()
            files.append((str(path), stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size))
        except OSError:
            files.append((str(path), None))
    return current_generation_id(store), holdings, tuple(files)


def _cached_feed_cards(store, position_state, *, include_filings, cluster):
    """Cache archive merging and grouping; visit/read/saved flags stay request-local."""
    key = (str(store.root), include_filings)
    signature = _feed_signature(store, position_state, include_filings)
    # Coalesce simultaneous cold requests. Building the feed only reads files and
    # never acquires Store.lock, so writers do not wait on clustering or vice versa.
    with _feed_cache_lock:
        entry = _FEED_CACHE.get(key)
        if entry is None or entry["signature"] != signature:
            weights = {
                str(h["ticker"]).upper(): round(float(h.get("weight_total") or 0), 2)
                for h in position_state.get("holdings") or []
                if h.get("ticker") and h.get("asset_type") not in {"cash", "money_market"}
            }
            base = all_news_view(store, position_state)
            cards = list(base["items"])
            if include_filings:
                seen_ids = {c.get("article_id") for c in cards}
                for row in _sec_filing_items(store, weights):
                    if row["article_id"] not in seen_ids:
                        cards.append(row)
                        seen_ids.add(row["article_id"])
            url_cache_entries = {}
            path = store.path("research/news/_url_cache.json")
            try:
                raw = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
                if isinstance(raw, dict) and isinstance(raw.get("entries"), dict):
                    url_cache_entries = raw["entries"]
            except (OSError, ValueError):
                pass
            cards = _annotate_freshness(cards, {}, set(), url_cache_entries, gated=load_gated_index(store))
            cards.sort(key=lambda r: (r["published_at"] or r["published"], r["weight_total"]), reverse=True)
            entry = {"signature": signature, "unclustered": cards,
                     "macro_meta": base["macro_meta"], "weights": weights}
            _FEED_CACHE[key] = entry
        if cluster and "clustered" not in entry:
            entry["clustered"] = cluster_news_cards(entry["unclustered"])
            entry["clustered"].sort(key=lambda r: (r["published_at"] or r["published"], r["weight_total"]), reverse=True)
        _FEED_CACHE.move_to_end(key)
        while len(_FEED_CACHE) > FEED_CACHE_MAX_ENTRIES:
            _FEED_CACHE.popitem(last=False)
        # Readers, image enrichment and pagination must not mutate shared cards.
        return deepcopy({"items": entry["clustered"] if cluster else entry["unclustered"],
                         "unclustered": entry["unclustered"],
                         "macro_meta": entry["macro_meta"], "weights": entry["weights"]})


def _merged_feed_cards(
    store,
    *,
    position_state=None,
    include_filings: bool = True,
    cluster: bool = True,
    last_visit_override: str | None = None,
) -> dict:
    p = position_state if position_state is not None else portfolio(store, raw=True)
    base = _cached_feed_cards(store, p, include_filings=include_filings, cluster=cluster)
    with _news_write_lock(store):
        seen_state = _load_seen_unlocked(store)
        saved_rows = _load_saved_unlocked(store)["items"]
    saved_ids = {
        str(ident)
        for row in saved_rows
        for ident in [row.get("article_id"), *(row.get("aliases") or [])]
        if ident
    }
    annotated = _annotate_freshness(
        base["unclustered"], seen_state, saved_ids,
        last_visit_override=last_visit_override, access_already_classified=True,
    )
    clustered = annotated
    if cluster:
        clustered = _annotate_freshness(
            base["items"], seen_state, saved_ids,
            last_visit_override=last_visit_override, access_already_classified=True,
        )
        by_id = {c["article_id"]: c for c in annotated}
        for card in clustered:
            # Match cluster_news_cards: new/saved flags include all wire pickups,
            # while unread refers to the representative article and its aliases.
            siblings = [by_id[s["article_id"]] for s in card.get("cluster_others") or []]
            card["is_new"] = card["is_new"] or any(s["is_new"] for s in siblings)
            card["is_saved"] = card["is_saved"] or any(s["is_saved"] for s in siblings)
    effective_visit = str(seen_state.get("last_visit_at") or "") if last_visit_override is None else str(last_visit_override)
    return {
        "items": clustered,
        "unclustered": annotated,
        "macro_meta": {**base["macro_meta"], "stale": is_news_stale(base["macro_meta"].get("fetched_at"))},
        "weights": base["weights"],
        "last_visit_at": effective_visit,
    }


def compute_relevance_score(card: dict, *, ref_dt: datetime) -> float:
    """Compute bounded additive relevance score so MACRO (weight=0) and read items keep non-zero ranks."""
    pub_dt = _parse_iso_dt(card.get("published_at") or card.get("published"))
    if pub_dt is not None:
        age_hours = max(0.0, (ref_dt - pub_dt).total_seconds() / 3600.0)
        recency = max(2.0, 40.0 - age_hours * 0.25)
    else:
        recency = 4.0

    rel = card.get("relevance")
    if rel == "direct":
        direct_bonus = 20.0
    elif card.get("topic") == "filing" or card.get("ticker") == "MACRO":
        direct_bonus = 6.0
    else:
        direct_bonus = 0.0

    capped_weight = min(10.0, max(0.0, float(card.get("weight_total") or 0.0))) * 1.5
    src_l = str(card.get("source") or "").strip().lower()
    source_bonus = 6.0 if src_l in _PRIMARY_QUALITY_SOURCES else 2.0
    read_penalty = 0.0 if card.get("is_unread", True) else 8.0
    score = recency + direct_bonus + capped_weight + source_bonus - read_penalty
    return round(max(1.0, score), 4)


def _item_matches_filters(
    item: dict,
    *,
    q: str = "",
    scope: str = "all",
    sources: set[str] | frozenset[str] = frozenset(),
    topic: str = "all",
    direct_only: bool = False,
    max_age_days: int | None = None,
    unread_only: bool = False,
    new_only: bool = False,
    hide_subscriber: bool = False,
    ref_dt: datetime,
    skip_dims: set[str] | frozenset[str] = frozenset(),
) -> bool:
    if "scope" not in skip_dims:
        if scope == "macro" and item.get("ticker") != "MACRO":
            return False
        elif scope == "holdings" and item.get("scope") != "holding":
            return False
        elif scope == "sec" and not (item.get("is_sec") or item.get("topic") == "filing" or item.get("provider") == "sec"):
            return False
        elif scope == "focus" and not _in_focus(item):
            return False
        elif scope not in NEWS_SCOPES:
            t_list = item.get("tickers") or [{"ticker": item.get("ticker")}]
            if item.get("ticker") != scope and not any(t.get("ticker") == scope for t in t_list):
                return False

    if "source" not in skip_dims and sources:
        src = str(item.get("source") or "").strip().lower()
        if src not in sources:
            return False

    if "topic" not in skip_dims and topic != "all":
        if str(item.get("topic") or "") != topic:
            return False

    if direct_only:
        if scope not in NEWS_SCOPES and "scope" not in skip_dims:
            t_list = item.get("tickers") or [{"ticker": item.get("ticker"), "relevance": item.get("relevance")}]
            t_entry = next((t for t in t_list if str(t.get("ticker") or "").upper() == scope), None)
            rel_for_scope = t_entry.get("relevance") if t_entry is not None else None
            if rel_for_scope != "direct":
                return False
        elif item.get("relevance") != "direct":
            return False

    if unread_only and not item.get("is_unread", True):
        return False

    if new_only and not item.get("is_new", False):
        return False

    if hide_subscriber and item.get("access") == "known_subscriber":
        return False

    if max_age_days is not None:
        pub_dt = _parse_iso_dt(item.get("published_at") or item.get("published"))
        if pub_dt is not None and (ref_dt - pub_dt).total_seconds() > max_age_days * 86400:
            return False

    if q:
        tickers_txt = " ".join(str(t.get("ticker") or "") for t in (item.get("tickers") or []))
        hay = f"{item.get('ticker', '')} {tickers_txt} {item.get('title', '')} {item.get('summary', '')} {item.get('source', '')} {item.get('topic', '')}".lower()
        if q not in hay:
            return False

    return True


def _build_facets(
    all_cards: list[dict],
    weights: dict[str, float],
    *,
    q: str,
    scope: str,
    sources: set[str],
    topic: str,
    direct_only: bool,
    max_age_days: int | None,
    unread_only: bool,
    new_only: bool,
    hide_subscriber: bool = False,
    ref_dt: datetime,
    source_cards: list[dict] | None = None,
) -> dict:
    """Compute facet counts excluding each facet's own dimension so selecting one pill keeps sibling counts visible."""
    aid_to_cluster: dict[str, str] = {}
    for card in all_cards:
        cid = str(card.get("cluster_id") or card.get("article_id") or "")
        aid = str(card.get("article_id") or "")
        if cid and aid:
            aid_to_cluster[aid] = cid
        for sib in card.get("cluster_others") or []:
            if isinstance(sib, dict) and sib.get("article_id") and cid:
                aid_to_cluster[str(sib["article_id"])] = cid

    src_counts: dict[str, tuple[str, int]] = {}
    seen_src_cluster: set[tuple[str, str]] = set()
    for card in (source_cards if source_cards is not None else all_cards):
        if not _item_matches_filters(
            card,
            q=q,
            scope=scope,
            sources=sources,
            topic=topic,
            direct_only=direct_only,
            max_age_days=max_age_days,
            unread_only=unread_only,
            new_only=new_only,
            hide_subscriber=hide_subscriber,
            ref_dt=ref_dt,
            skip_dims={"source"},
        ):
            continue
        raw_src = str(card.get("source") or "News").strip() or "News"
        k = raw_src.lower()
        cid = aid_to_cluster.get(str(card.get("article_id") or ""), str(card.get("article_id") or ""))
        if cid:
            key_pair = (k, cid)
            if key_pair in seen_src_cluster:
                continue
            seen_src_cluster.add(key_pair)
        prev_label, prev_n = src_counts.get(k, (raw_src, 0))
        src_counts[k] = (prev_label, prev_n + 1)

    topic_counts: dict[str, int] = {}
    for card in all_cards:
        if not _item_matches_filters(
            card,
            q=q,
            scope=scope,
            sources=sources,
            topic=topic,
            direct_only=direct_only,
            max_age_days=max_age_days,
            unread_only=unread_only,
            new_only=new_only,
            hide_subscriber=hide_subscriber,
            ref_dt=ref_dt,
            skip_dims={"topic"},
        ):
            continue
        t = str(card.get("topic") or "company")
        topic_counts[t] = topic_counts.get(t, 0) + 1

    ticker_counts: dict[str, int] = {}
    for card in all_cards:
        if not _item_matches_filters(
            card,
            q=q,
            scope=scope,
            sources=sources,
            topic=topic,
            direct_only=direct_only,
            max_age_days=max_age_days,
            unread_only=unread_only,
            new_only=new_only,
            hide_subscriber=hide_subscriber,
            ref_dt=ref_dt,
            skip_dims={"scope"},
        ):
            continue
        seen_t = set()
        for t_entry in card.get("tickers") or [{"ticker": card.get("ticker"), "relevance": card.get("relevance")}]:
            sym = str(t_entry.get("ticker") or "").upper()
            if direct_only and sym != "MACRO" and t_entry.get("relevance") != "direct":
                continue
            if sym and sym not in seen_t:
                seen_t.add(sym)
                ticker_counts[sym] = ticker_counts.get(sym, 0) + 1

    return {
        "sources": [
            {"source": label, "count": cnt}
            for _, (label, cnt) in sorted(src_counts.items(), key=lambda kv: (-kv[1][1], kv[1][0].lower()))
        ],
        "topics": [
            {"topic": t, "count": cnt}
            for t, cnt in sorted(topic_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "tickers": [
            {"ticker": sym, "count": ticker_counts[sym], "weight_total": weights.get(sym, 0.0)}
            for sym in sorted(ticker_counts.keys(), key=lambda s: (0 if s == "MACRO" else 1, -weights.get(s, 0.0), s))
        ],
    }


def _sort_cards(cards: list[dict], sort_mode: str, *, ref_dt: datetime) -> list[dict]:
    enriched = []
    for c in cards:
        item = dict(c)
        item["relevance_score"] = compute_relevance_score(item, ref_dt=ref_dt)
        enriched.append(item)

    if sort_mode == "relevant":
        enriched.sort(
            key=lambda r: (float(r.get("relevance_score") or 0.0), str(r.get("published_at") or r.get("published") or "")),
            reverse=True,
        )
    elif sort_mode == "weight":
        enriched.sort(
            key=lambda r: (float(r.get("weight_total") or 0.0), str(r.get("published_at") or r.get("published") or "")),
            reverse=True,
        )
    elif sort_mode == "ticker":
        enriched.sort(
            key=lambda r: (str(r.get("ticker") or ""), -_sort_ts_rank(r)),
        )
    elif sort_mode == "source":
        enriched.sort(
            key=lambda r: (str(r.get("source") or "").lower(), -_sort_ts_rank(r)),
        )
    else:
        enriched.sort(
            key=lambda r: (str(r.get("published_at") or r.get("published") or ""), float(r.get("weight_total") or 0.0)),
            reverse=True,
        )
    return enriched


def _sort_ts_rank(card: dict) -> float:
    dt = _parse_iso_dt(card.get("published_at") or card.get("published"))
    return dt.timestamp() if dt is not None else 0.0


def _filter_fingerprint(
    *,
    ticker_scope: str | None,
    q: str,
    scope: str,
    sources: set[str],
    topic: str,
    direct_only: bool,
    days: str,
    unread_only: bool,
    new_only: bool,
    hide_subscriber: bool,
    sort_mode: str,
    since: str | None = None,
) -> str:
    basis = json.dumps(
        {
            "ticker_scope": ticker_scope or "",
            "q": q,
            "scope": scope,
            "sources": sorted(sources),
            "topic": topic,
            "direct_only": direct_only,
            "days": days,
            "unread_only": unread_only,
            "new_only": new_only,
            "hide_subscriber": hide_subscriber,
            "sort": sort_mode,
            **({"since": since} if since is not None else {}),
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha1(basis.encode("utf-8")).hexdigest()[:12]


def _parse_cursor(raw_cursor: str) -> tuple[str, int] | None:
    raw = str(raw_cursor or "").strip()
    if not raw or "~" not in raw:
        return None
    sid, off_str = raw.rsplit("~", 1)
    try:
        offset = int(off_str)
    except ValueError:
        return None
    if not sid or offset < 0:
        return None
    return sid, offset


def compute_move_catalysts(
    store,
    position_state=None,
    *,
    news_cards: list[dict] | None = None,
    owned: set[str] | frozenset[str] | None = None,
    now_dt: datetime | None = None,
    max_holdings: int = 3,
) -> list[dict]:
    """Pair unusual cached daily price moves (>2x 20-day baseline volatility) with session-window direct news."""
    from .price_cache import active_rows
    from .quotes import latest_quote
    import math

    p = position_state if position_state is not None else portfolio(store, raw=True)
    holdings = [
        h
        for h in (p.get("holdings") or [])
        if h.get("asset_type") not in {"cash", "money_market"}
        and h.get("ticker")
        and (owned is None or str(h["ticker"]).upper() in owned)
    ]
    if not holdings:
        return []

    cards = news_cards if news_cards is not None else _merged_feed_cards(store, position_state=p, include_filings=False)["items"]
    if not cards:
        return []

    unusual: list[dict] = []
    for h in holdings:
        sym = str(h["ticker"]).upper()
        raw_bars = [r for r in active_rows(store, sym) if r.get("date") and r.get("close")]
        bars: list[dict] = []
        for r in sorted(raw_bars, key=lambda x: str(x["date"])[:10]):
            try:
                close_val = float(r["close"])
            except (TypeError, ValueError):
                continue
            if close_val > 0:
                bars.append({"date": str(r["date"])[:10], "close": close_val})
        if len(bars) < 3:
            continue

        latest_q = latest_quote(store, sym)
        curr_price = None
        curr_date = ""
        if latest_q and latest_q.get("price") not in (None, "") and str(latest_q.get("as_of") or "") > bars[-1]["date"]:
            try:
                q_val = float(latest_q["price"])
                if q_val > 0:
                    curr_price = q_val
                    curr_date = str(latest_q["as_of"])[:10]
            except (TypeError, ValueError):
                pass
        if curr_price is not None:
            prev_close = bars[-1]["close"]
            prev_date = bars[-1]["date"]
            hist = bars[-21:]
        else:
            curr_price = bars[-1]["close"]
            curr_date = bars[-1]["date"]
            prev_close = bars[-2]["close"]
            prev_date = bars[-2]["date"]
            hist = bars[-22:-1]

        if prev_close <= 0:
            continue
        move_pct = (curr_price - prev_close) / prev_close * 100.0
        rets = [((hist[i]["close"] - hist[i - 1]["close"]) / hist[i - 1]["close"]) * 100.0 for i in range(1, len(hist)) if hist[i - 1]["close"] > 0]
        if len(rets) >= 3:
            mean_r = sum(rets) / len(rets)
            var = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
            vol_pct = math.sqrt(var)
        elif rets:
            vol_pct = sum(abs(r) for r in rets) / len(rets)
        else:
            vol_pct = 1.0
        vol_baseline = max(1.0, vol_pct)
        if abs(move_pct) < 2.0 * vol_baseline:
            continue

        # Collect direct news (or ETF headlines) from prior close session through current session date.
        is_etf = str(h.get("asset_type") or "").lower() in {"etf", "bond_fund"}
        matched_items: list[dict] = []
        for c in cards:
            t_list = c.get("tickers") or [{"ticker": c.get("ticker"), "relevance": c.get("relevance")}]
            t_entry = next((t for t in t_list if t.get("ticker") == sym), None)
            if t_entry is None:
                continue
            if not is_etf and t_entry.get("relevance") != "direct":
                continue
            pub_day = str(c.get("published") or c.get("published_at") or "")[:10]
            if not pub_day or pub_day < prev_date or pub_day > curr_date:
                continue
            matched_items.append(
                {
                    "article_id": c.get("article_id") or "",
                    "title": c.get("title") or "",
                    "source": c.get("source") or "",
                    "published": c.get("published") or "",
                    "published_at": c.get("published_at") or "",
                    "url": c.get("url") or "",
                }
            )
            if len(matched_items) >= 3:
                break

        if not matched_items:
            continue

        sign = "+" if move_pct >= 0 else "\u2212"
        unusual.append(
            {
                "ticker": sym,
                "move_pct": round(move_pct, 2),
                "vol_baseline_pct": round(vol_baseline, 2),
                "move_ratio": round(abs(move_pct) / vol_baseline, 2),
                "prev_date": prev_date,
                "date": curr_date,
                "label": f"{sym} {sign}{abs(move_pct):.1f}% today \u2014 News around this move:",
                "items": matched_items,
            }
        )

    unusual.sort(key=lambda r: (float(r.get("move_ratio") or 0.0), abs(float(r.get("move_pct") or 0.0))), reverse=True)
    return unusual[:max_holdings]


def query_news_feed(
    store,
    *,
    position_state=None,
    ticker_scope: str | None = None,
    q: str = "",
    scope: str = "all",
    source: str = "",
    topic: str = "all",
    direct_only: bool = False,
    days: str = "all",
    unread_only: bool = False,
    new_only: bool = False,
    hide_subscriber: bool = False,
    sort: str = "newest",
    cursor: str = "",
    limit: int = 25,
    since: str | None = None,
    now_dt: datetime | None = None,
) -> dict:
    """Execute materialized snapshot-stabilized query + self-excluding facets for /api/news/all or /api/news."""
    cur_dt = (now_dt or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clean_q = str(q or "").strip().lower()
    clean_scope = str(ticker_scope or scope or "all").strip()
    if clean_scope not in NEWS_SCOPES:
        clean_scope = clean_scope.upper()
    clean_sources = {s.strip().lower() for s in str(source or "").split(",") if s.strip()}
    clean_topic = str(topic or "all").strip().lower() or "all"
    clean_days = str(days or "all").strip().lower() or "all"
    try:
        max_age_days = None if clean_days == "all" else max(1, int(clean_days))
    except ValueError:
        max_age_days = None
        clean_days = "all"
    clean_sort = str(sort or "newest").strip().lower()
    if clean_sort not in {"newest", "relevant", "weight", "ticker", "source"}:
        clean_sort = "newest"
    clean_limit = max(1, min(100, int(limit or 25)))
    clean_since = None if since is None else str(since).strip()
    effective_visit = clean_since if clean_since is not None else str(load_seen_state(store).get("last_visit_at") or "")

    fingerprint = _filter_fingerprint(
        ticker_scope=ticker_scope,
        q=clean_q,
        scope=clean_scope,
        sources=clean_sources,
        topic=clean_topic,
        direct_only=bool(direct_only),
        days=clean_days,
        unread_only=bool(unread_only),
        new_only=bool(new_only),
        hide_subscriber=bool(hide_subscriber),
        sort_mode=clean_sort,
        since=effective_visit,
    )
    gen_now = current_generation_id(store)
    ws_key = str(store.root)
    parsed_cursor = _parse_cursor(cursor)
    expired = False

    if parsed_cursor is not None:
        req_sid, offset = parsed_cursor
        now_mono = time.monotonic()
        with _snapshot_lock:
            snap = _SNAPSHOTS.get(req_sid)
            if (
                snap is not None
                and snap["workspace_key"] == ws_key
                and snap["filter_fingerprint"] == fingerprint
                and now_mono < snap["expires_at"]
            ):
                _SNAPSHOTS.move_to_end(req_sid)
                cards = snap["cards"]
                page = cards[offset : offset + clean_limit]
                next_off = offset + len(page)
                has_more = next_off < len(cards)
                return {
                    "items": page,
                    "total": snap["total"],
                    "total_matching": len(cards),
                    "limit": clean_limit,
                    "has_more": has_more,
                    "next_cursor": f"{req_sid}~{next_off}" if has_more else "",
                    "snapshot_id": req_sid,
                    "filter_fingerprint": fingerprint,
                    "generation_id": snap["generation_id"],
                    "current_generation_id": gen_now,
                    "stale_generation": snap["generation_id"] != gen_now,
                    "expired": False,
                    "facets": snap["facets"],
                    "tickers": snap["facets"]["tickers"],
                    "macro_meta": snap["macro_meta"],
                    "last_visit_at": snap["last_visit_at"],
                }
        expired = True

    feed = _merged_feed_cards(store, position_state=position_state, include_filings=True, last_visit_override=effective_visit)
    all_cards = feed["items"]
    unclustered_cards = feed["unclustered"]
    weights = feed["weights"]

    filter_source_pool = unclustered_cards if clean_sources else all_cards
    matched = [
        c
        for c in filter_source_pool
        if _item_matches_filters(
            c,
            q=clean_q,
            scope=clean_scope,
            sources=clean_sources,
            topic=clean_topic,
            direct_only=bool(direct_only),
            max_age_days=max_age_days,
            unread_only=bool(unread_only),
            new_only=bool(new_only),
            hide_subscriber=bool(hide_subscriber),
            ref_dt=cur_dt,
        )
    ]
    if clean_sources:
        matched = cluster_news_cards(matched)
    ordered = _sort_cards(matched, clean_sort, ref_dt=cur_dt)
    facets = _build_facets(
        all_cards,
        weights,
        q=clean_q,
        scope=clean_scope,
        sources=clean_sources,
        topic=clean_topic,
        direct_only=bool(direct_only),
        max_age_days=max_age_days,
        unread_only=bool(unread_only),
        new_only=bool(new_only),
        hide_subscriber=bool(hide_subscriber),
        ref_dt=cur_dt,
        source_cards=unclustered_cards,
    )

    sid = f"{fingerprint}-{uuid.uuid4().hex[:8]}"
    now_mono = time.monotonic()
    snapshot = {
        "snapshot_id": sid,
        "workspace_key": ws_key,
        "filter_fingerprint": fingerprint,
        "generation_id": gen_now,
        "cards": ordered,
        "facets": facets,
        "total": len(all_cards),
        "macro_meta": feed["macro_meta"],
        "last_visit_at": feed["last_visit_at"],
        "expires_at": now_mono + SNAPSHOT_TTL_SECONDS,
    }
    with _snapshot_lock:
        # Evict expired entries first, then enforce LRU ceiling.
        for old_k in [k for k, v in _SNAPSHOTS.items() if now_mono >= v["expires_at"]]:
            _SNAPSHOTS.pop(old_k, None)
        _SNAPSHOTS[sid] = snapshot
        while len(_SNAPSHOTS) > SNAPSHOT_MAX_ENTRIES:
            _SNAPSHOTS.popitem(last=False)

    page = ordered[:clean_limit]
    next_off = len(page)
    has_more = next_off < len(ordered)
    return {
        "items": page,
        "total": len(all_cards),
        "total_matching": len(ordered),
        "limit": clean_limit,
        "has_more": has_more,
        "next_cursor": f"{sid}~{next_off}" if has_more else "",
        "snapshot_id": sid,
        "filter_fingerprint": fingerprint,
        "generation_id": gen_now,
        "current_generation_id": gen_now,
        "stale_generation": False,
        "expired": expired,
        "facets": facets,
        "tickers": facets["tickers"],
        "macro_meta": feed["macro_meta"],
        "last_visit_at": feed["last_visit_at"],
    }
