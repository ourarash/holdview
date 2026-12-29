"""Local threaded web server, following Proseview's small-server approach."""
from __future__ import annotations

import base64
import gzip
import hmac
from html import escape
import json
import mimetypes
import secrets
import threading
import traceback
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .agents import capabilities
from .imports import SCHEMAS, import_csv, inspect_csv
from .market import event_study, refresh_filings, refresh_prices, refresh_many, symbol_search, decision_scorecard, portfolio_what_if, prices_for_chart
from .portfolio import number, portfolio, pretrade, out
from .research import pdf_pages, save_edit, upload_pdf
from .store import csv_text, digest, now, read_record, uid
from .workflows import Jobs
from .remote import LOGIN_HEADER
from .files import create_note, rename_file, reveal_file, capabilities as file_capabilities
from .quotes import latest_quote, watchlist_view
from .search import search_workspace
from .onboarding import market_capabilities, setup_state, save_setup, save_goals, save_settings, session_state, save_sec_contact
from .portfolio_briefing import home_radar, positions_confirmed, confirm_positions
from .weekly import WeeklyReviews, refresh_all, review_defaults, save_defaults, workflow_defaults
from .evidence_requests import requests_view, skip_request, reset_type, rerun_data
from .inbox import Inbox
from .evidence_matches import confirm_saved_source, confirmed_sources
from .brief_changes import changes_view, change_detail, resolve_change, delete_brief, restore_deleted_brief
from .file_catalog import catalog as file_catalog
from .guided_downloads import seed_playbooks, playbooks, checklist, instructions, create_playbook
from .daily_refresh import DailyRefresh
from .merrill_batch import MerrillBatch
from .market_outlook import MarketOutlook, evidence_snapshot as market_outlook_snapshot
from .news import refresh_macro_news, refresh_news
from .startup_cache import StartupCache

STATIC = Path(__file__).parent / "static"
# The installable-app manifest (see static/manifest.webmanifest); browsers want this exact type.
mimetypes.add_type("application/manifest+json", ".webmanifest")


class App:
    def __init__(self, store, runner=None, remote=None, session_token=None):
        self.store = store
        self.jobs = Jobs(store, runner)
        self.remote = remote
        self.session_token = session_token or secrets.token_urlsafe(32)
        self.request_restart = None
        self.model_catalogs = {}
        self.skill_catalogs = {}
        self.search_cache = {}
        self.signals_cache = None
        self.signals_cache_lock = threading.Lock()
        self.weekly = WeeklyReviews(store, self.jobs)
        self.market_refresh = DailyRefresh(store)
        self.merrill_batch = MerrillBatch(store)
        self.market_outlook = MarketOutlook(store)
        self.inbox = Inbox(store)
        self.startup_cache = StartupCache(store.root)
        seed_playbooks(store)

    def conversations(self, mode, case=""):
        """Latest saved turn in each conversation; transcripts remain Markdown."""
        conversations = {}
        if case:
            from .cases import get_case
            get_case(self.store, case)
        for record in self.store.records(f"cases/{case}/threads" if case else "chats"):
            if record.get("kind") != mode:
                continue
            key = record.get("conversation_id") or record["path"]
            if key in conversations:
                continue
            question = record.get("question", "")
            body = record["body"]
            if record.get("chat_schema") != 1 and mode == "chat":
                body = body.split("\n\n# Agent answer\n\n", 1)[-1]
            messages = list(record.get("history") or [])
            if question:
                messages.append({"role": "user", "text": question, "images": record.get('images', []), "context_paths":record.get("context_paths",{})})
            messages += record.get("group_turns") or [{"role": "assistant", "agent": record.get("agent", "codex"), "text": body}]
            conversations[key] = {"id": key, "kind": mode, "agent": record.get("agent", "codex"),
                                  "title": record.get("title") or question[:90] or record["path"],
                                  "created": record.get("created", ""), "messages": messages,
                                  "participants": record.get("participants", []), "model": record.get("model", ""),
                                  "effort": record.get("effort", ""), "path": record["path"],
                                  "discussion_origin": record.get("discussion_origin"), "ticker":record.get("ticker"),
                                  "context_paths":record.get("context_paths",{}),
                                  "attachments":record.get("attachments",[]),'updated_brief':record.get('updated_brief'),'update_id':record.get('update_id')}
        return list(conversations.values())

    def delete_conversation(self, mode, ident, case=""):
        """Move every saved turn for a conversation into archive/, keeping files intact."""
        if mode not in {"chat", "group"}:
            raise ValueError("Choose chat or group")
        ident = str(ident or "").strip()
        if not ident:
            raise ValueError("Choose a conversation to delete")
        with self.store.lock:
            if case:
                from .cases import get_case
                case = get_case(self.store, str(case))["id"]
            src_folder = f"cases/{case}/threads" if case else "chats"
            dst_folder = f"archive/cases/{case}/threads" if case else "archive/chats"
            matches = [
                r for r in self.store.records(src_folder)
                if r.get("kind") == mode and (r.get("conversation_id") or r["path"]) == ident
            ]
            if not matches:
                raise ValueError("Conversation not found")
            dst_dir = self.store.root / dst_folder
            dst_dir.mkdir(parents=True, exist_ok=True)
            moved = 0
            for record in matches:
                src = self.store.root / record["location"]
                if not src.is_file():
                    continue
                target = dst_dir / src.name
                if target.exists():
                    target = dst_dir / f"{src.stem}-{uid()[-6:]}{src.suffix}"
                src.rename(target)
                moved += 1
                for ctx_path in (record.get("context_paths") or {}).values():
                    if not isinstance(ctx_path, str) or not ctx_path.startswith("chats/context-"):
                        continue
                    ctx_src = self.store.root / ctx_path
                    if ctx_src.is_file():
                        ctx_dst = dst_dir / ctx_src.name
                        if not ctx_dst.exists():
                            ctx_src.rename(ctx_dst)
            return {"archived": moved, "folder": dst_folder}

    def inbox_state(self, use_cache=True, evidence=None, position_state=None):
        inbox = self.inbox.scan(use_cache=use_cache)
        return {**inbox, 'guidance': {'items':checklist(self.store, inbox, evidence, position_state), 'playbooks':playbooks(self.store)}}

    def remote_info(self, *, is_phone: bool = False):
        if not self.remote:
            return None
        status = dict(self.remote.status() or {})
        ident = getattr(self.remote, "identity", None) or getattr(getattr(self.remote, "gate", None), "identity", None)
        url = status.get("url") or (ident.url if ident else "")
        return {**status, "enabled": True, "phone": is_phone, **({"url": url} if url else {})}

    def _signals_stamp(self, raw):
        price_dir = self.store.root / "prices"
        max_price_mtime = max((f.stat().st_mtime_ns for f in price_dir.glob("*.csv")), default=0) if price_dir.is_dir() else 0
        settings_path = self.store.path("settings.md")
        settings_mtime = settings_path.stat().st_mtime_ns if settings_path.is_file() else 0
        return (
            self.store.today().isoformat(),
            (raw.get("snapshot") or {}).get("id", ""),
            tuple(row.get("ticker") for row in raw.get("queue") or []),
            max_price_mtime,
            settings_mtime,
            len(self.store.journal()),
        )

    def cached_signals(self, raw=None, *, peek_only=False):
        from .signals import summaries, exact_json
        if raw is None:
            raw = portfolio(self.store, raw=True)
        stamp = self._signals_stamp(raw)
        with self.signals_cache_lock:
            if self.signals_cache and self.signals_cache[0] == stamp:
                return self.signals_cache[1], self.signals_cache[2]
        if peek_only:
            return None, None
        computed = json.loads(exact_json(summaries(self.store, raw)))
        actions_patch = {ticker: out(sig["action"]) for ticker, sig in computed.items() if sig.get("action")}
        with self.signals_cache_lock:
            self.signals_cache = (stamp, computed, actions_patch)
        return computed, actions_patch

    def state_section(self, name, *, path=""):
        generation = self.startup_cache.generation
        result = self._state_section(name, path=path)
        if name in StartupCache.SECTIONS:
            self.startup_cache.section(result, generation)
        return result

    def research_rows(self):
        rows = []
        for row in self.store.rows('research/index.csv'):
            target = self.store.root / row['path']
            rows.append({**row, 'size_bytes': target.stat().st_size if target.is_file() else None})
        return rows

    def _state_section(self, name, *, path=""):
        if name == 'research':
            return {'research': self.research_rows()}
        if name == 'files':
            return {'files': file_catalog(self.store)}
        if name == 'inbox':
            return {'inbox': self.inbox_state()}
        if name == "signals":
            raw = portfolio(self.store, raw=True)
            from .actions import action_for
            actions = {row["ticker"]: out(action_for(self.store, row["ticker"], raw)) for row in raw["queue"]}
            signals, sig_actions = self.cached_signals(raw)
            actions.update(sig_actions)
            return {"signals": signals, "actions": actions}
        if name == "following":
            from .following.service import view as following_view
            raw = portfolio(self.store, raw=True)
            return {"following": following_view(self.store, raw)}
        if name == "home_radar":
            return {"home_radar": home_radar(self.store, portfolio(self.store, raw=True))}
        if name == "filings":
            return {"filings": self.store.rows("filings/events.csv")}
        if name == "review_body":
            target_path = str(path or "").strip()
            for rec in self.store.records("reviews"):
                if rec.get("path") == target_path or rec.get("location") == target_path:
                    return {"path": target_path, "body": rec.get("body", "")}
            raise ValueError("Review not found")
        raise ValueError("Unknown state section")

    def startup_state(self, *, is_phone=False):
        cached = self.startup_cache.read()
        if cached is None:
            return self.state(is_phone=is_phone, lite=True)
        # Running jobs and sharing permissions always come from this server instance.
        cached.update(remote=self.remote_info(is_phone=is_phone),
                      jobs=[self.jobs.get(i) for i in list(self.jobs.jobs)],
                      market_refresh=self.market_refresh.status(), merrill_batch=self.merrill_batch.status(include_history=False),
                      startup_cache={'saved_at': self.startup_cache.saved_at})
        return cached

    def state(self, *, is_phone: bool = False, lite: bool = False):
        from .web_sources import saved_web_sources
        generation = self.startup_cache.begin()
        saved = self.startup_cache.read() or {}
        raw = portfolio(self.store, raw=True)
        p = out(raw)
        evidence = requests_view(self.store, raw)
        from .actions import action_for
        actions = {row['ticker']: out(action_for(self.store, row['ticker'], raw)) for row in raw['queue']}
        signals, sig_actions = self.cached_signals(raw, peek_only=lite)
        deferred = []
        if signals is None:
            signals = {}
            deferred.append('signals')
        else:
            actions.update(sig_actions)

        research_rows = self.research_rows()

        reviews = self.store.records("reviews")
        if lite:
            reviews = [{k: v for k, v in r.items() if k != "body"} for r in reviews]
            following_val = None
            filings_val = []
            # Today's radar (news, movers and why they moved) takes seconds; load it after the page draws.
            deferred.extend(['following', 'filings', 'home_radar', 'files', 'inbox'])
        else:
            from .following.service import view as following_view
            following_val = following_view(self.store, raw)
            filings_val = self.store.rows("filings/events.csv")

        result = {'setup': setup_state(self.store), "portfolio": p, "files": saved.get('files', []) if lite else file_catalog(self.store), "brief_changes": changes_view(self.store), "research": research_rows,
                'following': following_val,
                'actions': actions,
                'signals': signals,
                "journal": self.store.journal(), "voided_journal": [e for e in self.store.journal(include_voided=True) if e["void"]], 'realized': self.store.rows('realized.csv'), "reviews": reviews, "watchlist": watchlist_view(self.store, p["queue"]), 'web_sources': saved_web_sources(self.store),
                "calendar": self.store.rows("calendar.csv"), "planned": self.store.rows("planned-acquisitions.csv"), "filings": filings_val, "agents": capabilities(), "workspace": str(self.store.root), "demo": self.store.path("DEMO.md").exists(),
                'inbox': saved.get('inbox') if lite else self.inbox_state(evidence=evidence, position_state=raw), 'evidence_requests': evidence, 'evidence_sources':confirmed_sources(self.store), 'batches': self.weekly.list(), 'review_defaults': review_defaults(self.store), 'brief_defaults':workflow_defaults(self.store, 'brief'),
                "jobs": [self.jobs.get(i) for i in list(self.jobs.jobs)], "research_runs": self.jobs.research_runs(), "remote": self.remote_info(is_phone=is_phone),
                'home_radar': None if lite else home_radar(self.store, raw),
                'positions_confirmed': positions_confirmed(self.store, raw),
                'capabilities': market_capabilities(self.store),
                'merrill_batch': self.merrill_batch.status(),
                'market_refresh': self.market_refresh.status(),
                **({'deferred': deferred, 'reviews_bodies_deferred': True} if lite else {})}
        self.startup_cache.save(result, generation)
        return result

    def post(self, route, data):
        s = self.store
        if route == '/api/conversations/delete':
            return self.delete_conversation(data.get('kind', 'chat'), data.get('id', ''), data.get('case', ''))
        if route == '/api/findings/add':
            from .findings import add_finding
            return add_finding(s, data)
        if route == '/api/findings/action':
            from .findings import action
            return action(s, data)
        if route == '/api/cases/create':
            from .cases import create_case
            return create_case(s, data)
        if route == '/api/cases/save':
            from .cases import save_case
            return save_case(s, data)
        if route == '/api/cases/comment':
            from .cases import add_comment
            return add_comment(s, data)
        if route == '/api/cases/comment/save':
            from .cases import edit_comment
            return edit_comment(s, data)
        if route == '/api/cases/comment/delete':
            from .cases import delete_comment
            return delete_comment(s, data)
        if route == '/api/market/outlook/refresh':
            return self.market_outlook.start(force=bool(data.get('force')))
        if route == '/api/market/outlook/snapshot':
            return market_outlook_snapshot(s)
        if route.startswith('/api/claims/'):
            from .claims.store import capture, confirm
            if route == '/api/claims/capture':
                if data.get('read_url'):
                    from .claims.capture import capture_page
                    return capture_page(s, data.get('url'))
                return capture(s, data)
            if route == '/api/claims/confirm':
                return confirm(s, data)
            if route == '/api/claims/refresh':
                from .claims.store import claims
                from .claims.scoring import score_all
                tickers = sorted({r['ticker'] for r in claims(s) if r['ticker']} | {r.get('benchmark','SPY') for r in claims(s)} | {'SPY'})
                prices = refresh_many(s, tickers, use_cache=False)
                score_all(s, persist=True)
                return prices
        if route.startswith('/api/following/'):
            from .following import service as following
            if route == '/api/following/settings':
                return following.save_settings(s, data)
            if route == '/api/following/refresh':
                return following.refresh(s)
            if route == '/api/following/follow':
                row = following.follow(s, data.get('kind'), data.get('id'), remove=data.get('remove', False))
                if data.get('kind') == 'funds' and not data.get('remove'):
                    from .following.funds import profile
                    try:
                        profile(s, row['id'])  # records its latest changes in the feed right away
                    except ValueError:
                        pass  # the next Refresh disclosures tries again
                return row
            if route == '/api/following/ticker/insiders':
                from .following.by_ticker import refresh_insiders
                return refresh_insiders(s, data.get('ticker', ''))
            if route == '/api/following/action':
                return following.action(s, data.get('id'), data.get('operation'))
            if route == '/api/following/mapping':
                return following.map_cusip(s, data)
            if route == '/api/following/seen':
                following.save(s, 'seen', {'at': now()})
                return {'saved': True}
            if route == '/api/following/house/follow':
                from .following.house import follow
                return follow(s, str(data.get('id', '')), remove=bool(data.get('remove', False)))
            if route == '/api/following/house/seen':
                from .following.house import mark_seen
                return mark_seen(s, str(data.get('id', '')), data.get('latest', ''))
            if route == '/api/following/house/save':
                from .following.house import save_report
                return save_report(s, data.get('year'), data.get('doc_id'), data.get('name', ''), data.get('filed', ''))
            if route == '/api/following/congress/confirm':
                from .following.congress import confirm
                return confirm(s, data.get('id'), data.get('selected'))
        if route == '/api/chart/levels':
            from .chart_details import fibonacci
            from .market import prices_for_chart
            from .signals import exact_json
            rows = prices_for_chart(s, data.get('ticker', ''), data.get('source', ''), data.get('interval', '1d'))['rows']
            def key(row):
                return int(row['timestamp']) if row.get('timestamp') else row['date']
            rows = [r for r in rows if (data.get('from') is None or key(r) >= data['from'])
                    and (data.get('to') is None or key(r) <= data['to'])]
            return json.loads(exact_json(fibonacci(rows)))
        if route == '/api/signals/capture':
            from .signal_evidence import capture
            return capture(s, str(data.get('ticker', '')).upper(), data.get('expected'))
        if route in {'/api/signals/read', '/api/signals/settings'}:
            from .signal_config import save_config
            from .signals import reading, exact_json
            from .signal_scorecard import scorecard
            ticker = str(data.get('ticker', '')).upper()
            settings = dict(data.get('settings') or {})
            if route.endswith('/read'):
                settings.update({k: data[k] for k in ('interval', 'source') if k in data})
                if data.get('periods'):
                    from .technicals import indicator_parameters
                    settings['parameters'] = indicator_parameters(data['periods'])
            choice = save_config(s, ticker, settings)
            if route.endswith('/settings'):
                return choice
            result = reading(s, ticker)
            result['track_record'] = scorecard(s, ticker, result['interval'], result['config_hash'])
            return json.loads(exact_json(result))
        if route == '/api/downloads/instructions':
            return instructions(s, data['site'], self.inbox.scan(use_cache=True))
        if route == '/api/downloads/playbooks/new':
            return create_playbook(s, data.get('site'), data.get('title'))
        if route == '/api/inbox/scan':
            return self.inbox_state(use_cache=False)
        if route == '/api/inbox/settings':
            return self.inbox.configure(data.get('folder',''))
        if route == '/api/inbox/preview':
            return self.inbox.preview(data.get('selected'))
        if route == '/api/inbox/import':
            result = self.inbox.import_selected(data.get('selected'))
            return {**result, 'evidence_requests':requests_view(s)}
        if route == '/api/inbox/pdf':
            return self.inbox.import_pdf(data)
        if route == '/api/inbox/research':
            return self.inbox.import_research(data)
        if route == '/api/research/remove':
            from .research_removal import remove_research
            return remove_research(s, data)
        if route == '/api/research/restore':
            from .research_removal import restore_research
            return restore_research(s, data.get('id'))
        if route == '/api/research/files':
            from .inbox import add_files_to_stock
            return add_files_to_stock(s, data.get('ticker'), data.get('files'))
        if route == '/api/evidence/confirm-source':
            return confirm_saved_source(s, data)
        if route == '/api/evidence/skip':
            return skip_request(s, data['id'])
        if route == '/api/evidence/reset':
            return reset_type(s, data['type'])
        if route == '/api/evidence/rerun':
            params = rerun_data(s, data['id'])
            if any(j.get('evidence_request') == data['id'] and j['status'] in {'running','queued'} for j in self.jobs.jobs.values()):
                raise ValueError('This evidence update is already running')
            result = self.jobs.submit('review', params)
            self.jobs.jobs[result['id']]['evidence_request'] = data['id']
            return result
        if route == '/api/refresh-all':
            return self.market_refresh.run_sync()
        if route == '/api/refresh/start':
            if 'force' in data and type(data['force']) is not bool:
                raise ValueError('Refresh force must be true or false')
            return self.market_refresh.start(force=data.get('force', False))
        if route == '/api/collect/news':
            tickers = data.get('tickers') or []
            include_macro = bool(data.get('include_macro')) or any(str(t).upper() == 'MACRO' for t in tickers)
            non_macro = [t for t in tickers if str(t).upper() != 'MACRO']
            # Only a request that names MACRO alone is macro-only; no tickers means every holding plus macro.
            macro_only = bool(tickers) and not non_macro
            res = {'updated': 0, 'items': 0, 'tickers': [], 'errors': []} if macro_only else refresh_news(s, non_macro or None)
            if include_macro:
                res['macro'] = refresh_macro_news(s)
            return res
        if route == '/api/news/images':
            from .news_images import fetch_preview_images
            ids = data.get('article_ids') if isinstance(data.get('article_ids'), list) else []
            return fetch_preview_images(s, [str(i) for i in ids])
        if route == '/api/news/save':
            from .news_feed import save_news_citation
            return save_news_citation(s, data)
        if route == '/api/news/unsave':
            from .news_feed import unsave_news_citation
            return unsave_news_citation(s, data.get('article_id') or data.get('id') or '')
        if route == '/api/news/seen':
            from .news_feed import mark_news_seen
            ids = data.get('article_ids') if isinstance(data.get('article_ids'), list) else ([data['article_id']] if data.get('article_id') else [])
            return mark_news_seen(s, ids, seen=bool(data.get('seen', True)))
        if route == '/api/news/visit':
            from .news_feed import mark_news_visit
            return mark_news_visit(s, visit_at=data.get('visit_at'))
        if route == '/api/collect/fundamentals':
            from .fundamentals import refresh_fundamentals, refresh_macro_fundamentals, sync_earnings_calendar
            tickers = data.get('tickers')
            force = bool(data.get('force', True))
            res = refresh_fundamentals(s, tickers, force=force)
            cal = sync_earnings_calendar(s, tickers)
            res['calendar'] = cal
            if not tickers:
                res['macro'] = refresh_macro_fundamentals(s)
            return res
        if route == '/api/collect/merrill':
            return self.merrill_batch.start(data.get('tickers'), capture_story=data.get('capture_story', True), prompt=data.get('prompt', ''))
        if route == '/api/collect/merrill/stop':
            return self.merrill_batch.stop(data.get('id'))
        if route == '/api/collect/merrill/resume':
            return self.merrill_batch.resume(data.get('id'))
        if route == '/api/collect/merrill/review':
            return self.merrill_batch.review(data.get('review_id'), data.get('decision'))
        if route == '/api/collect/merrill/browser':
            from .merrill_research import open_research_browser
            ticker = str(data.get('ticker') or '').strip().upper()
            if not ticker:
                from .news import default_tickers
                tickers = default_tickers(s, max_count=1)
                ticker = tickers[0] if tickers else 'NVDA'
            return open_research_browser(s, ticker)
        if route == '/api/reviews/batch':
            return self.weekly.start(data)
        if route == '/api/reviews/batch/stop':
            return self.weekly.stop(data['id'])
        if route == '/api/positions/confirm':
            return confirm_positions(s)
        if route == '/api/setup':
            return save_setup(s, data)
        if route == '/api/goals':
            return save_goals(s, data)
        if route == '/api/settings':
            return save_settings(s, data)
        if route == '/api/assets/classify':
            from .classifications import refresh_asset_types, save_asset_types
            return save_asset_types(s, data['classifications']) if 'classifications' in data else refresh_asset_types(s)
        if route == '/api/sec/contact':
            return save_sec_contact(s, data)
        if route == '/api/session':
            p = portfolio(s, raw=True)
            return session_state(s, p['queue'], p['holdings'], restart=bool(data.get('restart')), selection=data.get('selection'))
        if route in {'/api/import/merrill/preview','/api/import/merrill'}:
            from .merrill_import import preview, import_pack
            return (preview if route.endswith('/preview') else import_pack)(s, data.get('files', []), data.get('activity_accounts'))
        if route == "/api/import/xlsx":
            # Spreadsheet downloads (Schwab's Equity Award Center) become CSV text, then import like any other.
            from .schwab_awards import xlsx_to_csv
            return {"content": xlsx_to_csv(base64.b64decode(data.get("data", "")))}
        if route == "/api/import/inspect":
            return inspect_csv(data["content"], int(data.get("skip_rows", 0)), data.get("filename", ""),
                               {r["ticker"]: r["asset_type"] for r in s.rows("asset-types.csv")}, s.rows("accounts.csv"))
        if route == "/api/import":
            return import_csv(s, data)
        if route == "/api/research/details":
            from .report_details import update_report
            return update_report(s,data)
        if route in {'/api/files/organize/preview','/api/files/organize/apply','/api/files/organize/rollback'}:
            from .file_organization import preview,apply,rollback
            with s.lock:
                if any(j['status'] in {'queued','running'} for j in self.jobs.jobs.values()):raise ValueError('this needs agent jobs to finish before organizing files')
                if route.endswith('/preview'):return preview(s)
                if route.endswith('/rollback'):return rollback(s,data.get('manifest',''))
                return apply(s,data.get('signature',''))
        if route == '/api/research/prepare':
            from .pdf_identity import prepare_pdf
            return prepare_pdf(s,data['name'],base64.b64decode(data['data'],validate=True))
        if route == "/api/research/upload":
            try:
                content = base64.b64decode(data["data"], validate=True)
            except ValueError:
                raise ValueError("Invalid PDF upload") from None
            return upload_pdf(s, data["name"], content, data.get("report_date", ""), tickers=data.get("tickers"), source_url=data.get("source_url", ""), captured=data.get("captured", ""), details=data.get('details'))
        if route == '/api/chat/images':
            from .chat_images import upload
            return upload(s, data)
        if route == "/api/research/web/upload":
            from .web_capture import upload_web_capture
            try:
                content = base64.b64decode(data["data"], validate=True)
            except ValueError:
                raise ValueError("Invalid web archive upload") from None
            return upload_web_capture(s, data.get("name", ""), content, ticker=data.get("ticker", ""), source_url=data.get("source_url", ""), captured=data.get("captured", ""))
        if route == '/api/review/presentation':
            from .review_presentation import presentation
            return presentation(s, data['path'])
        if route in {'/api/research/clip/preview', '/api/research/clip/save', '/api/research/clip/undo'}:
            from . import pdf_clips
            return getattr(pdf_clips, route.rsplit('/', 1)[1])(s, data)
        if route == '/api/discussion/context':
            from .chat_context import describe, preview_context, saved_turn
            if data.get('context_path'):
                return saved_turn(s, data['context_path'])
            if data.get('preview'):
                return preview_context(s, data)
            origin = data.get('discussion_origin')
            if origin:
                from .discussions import discussion_context
                text, _ = discussion_context(s, data)
            elif data.get('agent', 'codex') in {'codex', 'claude', 'agy'}:
                text, _ = self.jobs.lean_chat_context(data.get('ticker', ''), data.get('attachments') or [], data.get('chart'))
            else:
                text, _ = self.jobs.context(data.get('ticker', ''), data.get('attachments') or [], data.get('chart'))
            return describe(s, json.loads(text), origin, saved=False)
        if route == "/api/discussion/save":
            if data.get('kind') == 'brief':
                return self.jobs.submit_saved_brief(data)
            from .discussions import save_answer
            return save_answer(s,data)
        if route == "/api/brief/change/resolve":
            return resolve_change(s,data)
        if route == "/api/brief/delete":
            return delete_brief(s, data)
        if route == "/api/brief/restore":
            return restore_deleted_brief(s, data)
        if route == "/api/files/save":
            return save_edit(s, data["path"], data["content"], data["hash"])
        if route == "/api/files/new":
            return create_note(s, data["name"], data.get("content", ""))
        if route == "/api/files/rename":
            return rename_file(s, data["path"], data["name"], data["hash"])
        if route == "/api/files/reveal":
            return reveal_file(s, data["path"])
        if route == "/api/pretrade":
            return pretrade(s, data)
        if route == "/api/journal":
            return s.log_decision(data, portfolio(s), data.get("provenance"))
        if route == "/api/journal/restore":
            return s.restore_decision(data)
        if route == "/api/journal/void":
            return s.void_decision(data)
        if route == "/api/journal/fill":
            if not any(e["id"] == data.get("decision_id") for e in s.journal()):
                raise ValueError("Unknown journal decision")
            quantity, price = number(data.get("shares")), number(data.get("price"))
            if quantity <= 0 or price <= 0 or not data.get("account"):
                raise ValueError("A fill needs positive quantity, price and account")
            from datetime import date
            date.fromisoformat(data["date"])
            row = {"id": uid(), "decision_id": data["decision_id"], "type": "fill", "created": now(), "date": data["date"],
                   "shares": str(quantity), "price": str(price), "account": str(data["account"]), "transaction_id": str(data.get("transaction_id", ""))}
            s.append("journal/events.csv", row)
            return row
        if route == "/api/calendar":
            from datetime import date
            ticker = str(data.get("ticker", "")).strip().upper()
            if not ticker or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in ticker):
                raise ValueError("Invalid ticker")
            event_date = str(data.get("date", ""))
            date.fromisoformat(event_date)
            source = str(data.get("source", ""))
            if not source.startswith("https://"):
                raise ValueError("An earnings date needs its original HTTPS source")
            status = str(data.get("status", "confirmed"))
            if status not in {"confirmed", "estimated", "reported"}:
                raise ValueError("Choose confirmed, estimated or reported")
            from .fundamentals import CALENDAR_FIELDS
            with s.lock:
                rows = [
                    {
                        "ticker": str(r.get("ticker") or "").upper(),
                        "date": str(r.get("date") or ""),
                        "status": str(r.get("status") or ""),
                        "source": str(r.get("source") or ""),
                        "confirmed_at": str(r.get("confirmed_at") or ""),
                        "fetched_at": str(r.get("fetched_at") or ""),
                    }
                    for r in s.rows("calendar.csv")
                    if not (r.get("ticker") == ticker and r.get("date") == event_date)
                ]
                rows.append({"ticker": ticker, "date": event_date, "status": status, "source": source, "confirmed_at": now(), "fetched_at": ""})
                s.put_rows("calendar.csv", sorted(rows, key=lambda r: r["date"]), CALENDAR_FIELDS)
            return {"message": "Sourced earnings date saved"}
        if route == "/api/planned-acquisitions":
            from .portfolio import save_planned
            return save_planned(s, data)
        if route == "/api/watchlist":
            ticker = str(data.get("ticker", "")).strip().upper()
            if not ticker or any(c not in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-^" for c in ticker):
                raise ValueError("Invalid ticker")
            if data.get("operation") == "remove":
                with s.lock:
                    s.put_rows("watchlist.csv", [r for r in s.rows("watchlist.csv") if r["ticker"] != ticker], ["ticker", "trigger_kind", "trigger_value", "added"])
                return {"ticker": ticker, "removed": True}
            trigger = str(data.get("trigger_kind", ""))
            value = str(data.get("trigger_value", ""))
            if trigger not in {"", "price_above", "price_below"}:
                raise ValueError("Choose a price trigger")
            if trigger:
                if number(value) <= 0:
                    raise ValueError("A price trigger must be positive")
            with s.lock:
                rows = [r for r in s.rows("watchlist.csv") if r["ticker"] != ticker]
                rows.append({"ticker": ticker, "trigger_kind": trigger, "trigger_value": value, "added": now()})
                s.put_rows("watchlist.csv", rows)
            return {"ticker": ticker}
        if route == "/api/jobs":
            kind = data.pop('kind')
            result = self.jobs.submit(kind, data)
            if kind in {'review','brief'}:
                save_defaults(s, data, kind)
            return result
        if route == "/api/jobs/stop":
            return self.jobs.stop(data["id"])
        if route == '/api/job/thread/reply':
            return self.jobs.reply(data)
        if route == '/api/job/rerun-role':
            return self.jobs.rerun_role(data)
        if route == "/api/prices/refresh":
            return refresh_prices(s, data["ticker"], data.get("source", "yahoo"), use_cache=bool(data.get("use_cache", False)), interval=data.get("interval", "1d"))
        if route == '/api/quotes/refresh':
            from .quotes import refresh_quote
            return refresh_quote(s, data['ticker'])
        if route == "/api/prices/refresh-all":
            return refresh_many(s, data.get("tickers"), bool(data.get("use_cache", False)))
        if route == "/api/filings/refresh":
            return refresh_filings(s, data["ticker"])
        if route == "/api/what-if":
            return portfolio_what_if(s, data["start"], data["end"], data.get("cap_largest_pct"))
        if route == "/api/events":
            result = event_study(s, data["ticker"], data["events"])
            from .store import markdown_record
            s.write("investigations/event-study-" + uid() + ".md", markdown_record({"kind": "event_study", "created": now(), "ticker": data["ticker"]}, "# Event study\n\n```json\n" + json.dumps(result, indent=2) + "\n```"), immutable=True)
            return result
        raise ValueError("Unknown action")


def make_server(app, port=0, *, remote_only=False):
    class Handler(BaseHTTPRequestHandler):
        server_version = "Holdview/0.1"

        def log_message(self, fmt, *args):
            pass

        def trusted(self):
            if remote_only:
                allowed = bool(app.remote and app.remote.gate.allows(self.headers))
                if allowed:
                    app.remote.seen()
                return allowed
            try:
                host = urlparse("http://" + self.headers.get("Host", "")).hostname
            except ValueError:
                return False
            if host in {"127.0.0.1", "localhost", "::1"}:
                origin = self.headers.get("Origin")
                return not origin or urlparse(origin).netloc == self.headers.get("Host")
            return bool(app.remote and app.remote.gate.allows(self.headers))

        def send(self, data, status=200, content_type="application/json", headers=None):
            if content_type == "application/json":
                data = json.dumps(data, ensure_ascii=False).encode()
            elif isinstance(data, str):
                data = data.encode()
            use_gzip = (
                len(data) >= 4096
                and "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
                and not (headers and "Content-Encoding" in headers)
            )
            if use_gzip:
                data = gzip.compress(data, compresslevel=5)
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            if use_gzip:
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Vary", "Accept-Encoding")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.send_header("Cache-Control", "no-store" if not self.path.startswith("/static/vendor/") else "private, max-age=3600")
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            if not self.trusted():
                return self.send({"error": "This workspace is local/private"}, 403)
            path = urlparse(self.path)
            q = parse_qs(path.query)
            try:
                if path.path == "/api/state":
                    if self.headers.get('X-Holdview-Startup') == '1':
                        return self.send(app.startup_state(is_phone=remote_only))
                    lite = q.get("lite", [""])[0] in {"1", "true"} or self.headers.get("X-Holdview-Lite") == "1"
                    return self.send(app.state(is_phone=remote_only, lite=lite))
                if path.path == '/api/import-history':
                    from .import_history import history, comparison
                    identity = q.get('id', [''])[0]
                    with app.store.lock:
                        return self.send(comparison(app.store, identity) if identity else history(app.store))
                if path.path == "/api/state/section":
                    return self.send(app.state_section(q.get("name", [""])[0], path=q.get("path", [""])[0]))
                if path.path == '/api/refresh/status':
                    return self.send(app.market_refresh.status())
                if path.path == '/api/broker-refresh/plan':
                    from .broker_refresh import refresh_plan
                    return self.send(refresh_plan(app.store))
                if path.path == '/api/collect/merrill/status':
                    return self.send(app.merrill_batch.status())
                if path.path == '/api/market/outlook':
                    return self.send(app.market_outlook.view())
                if path.path == "/api/remote":
                    info = app.remote_info(is_phone=remote_only)
                    if not info or not info.get("url"):
                        return self.send({"ok": False, "enabled": False, "error": "Remote mode is off"}, 404)
                    from .qr import svg as qr_svg
                    url = info["url"]
                    return self.send({
                        "ok": True,
                        **info,
                        "qr": qr_svg(url, label=f"QR code for {url}"),
                    })
                if path.path == '/api/claims':
                    from .claims.views import all_views
                    from .signals import exact_json
                    return self.send(json.loads(exact_json(all_views(app.store))))
                if path.path == '/api/claims/detail':
                    from .claims.views import detail
                    from .signals import exact_json
                    return self.send(json.loads(exact_json(detail(app.store, q.get('id',[''])[0]))))
                if path.path == '/api/claims/capture':
                    from .claims.store import get_capture
                    return self.send(get_capture(app.store,q.get('id',[''])[0]))
                if path.path == '/api/claims/image':
                    from .claims.store import get_capture
                    captured = get_capture(app.store,q.get('id',[''])[0])
                    if not captured['image']:
                        raise ValueError('Screenshot unavailable for this capture')
                    target = app.store.path(captured['image'])
                    return self.send(target.read_bytes(),content_type='image/png' if target.suffix=='.png' else 'image/jpeg')
                if path.path == '/api/following/search':
                    from .following.sec import SEC
                    from .following.service import people, items
                    query = q.get('q', [''])[0]
                    if q.get('kind') == ['congress']:
                        members = {r['person_id']: {'id': r['person_id'], 'name': r['person']} for r in items(app.store)
                                   if r['source_kind'] == 'congress' and query.casefold() in r['person'].casefold()}
                        return self.send({'results': list(members.values())})
                    return self.send({'results': SEC(app.store).search_managers(query, '4' if q.get('kind') == ['insiders'] else '13F-HR')})
                if path.path == '/api/following/house/trades':
                    from .following.house import report_trades
                    return self.send(report_trades(app.store, q.get('year', [''])[0], q.get('doc', [''])[0]))
                if path.path == '/api/following/house/profile':
                    from .following.house_profile import profile
                    held = [h['ticker'] for h in portfolio(app.store, raw=True).get('holdings', [])]
                    return self.send(profile(app.store, q.get('id', [''])[0], held=held))
                if path.path == '/api/following/funds':
                    from .following.funds import funds
                    return self.send(funds(app.store))
                if path.path == '/api/following/funds/search':
                    from .following.funds import search
                    return self.send({'results': search(app.store, q.get('q', [''])[0])})
                if path.path == '/api/following/funds/profile':
                    from .following.funds import profile
                    held = [h['ticker'] for h in portfolio(app.store, raw=True).get('holdings', [])]
                    return self.send(profile(app.store, q.get('id', [''])[0], held=held))
                if path.path == '/api/following/ticker':
                    from .following.by_ticker import activity
                    return self.send(activity(app.store, q.get('ticker', [''])[0], build=q.get('build', ['0'])[0] == '1'))
                if path.path == '/api/following/house/members':
                    from .following.house import members
                    return self.send(members(app.store))
                if path.path == '/api/following/overlap':
                    from .following.service import overlap
                    from .signals import exact_json
                    return self.send(json.loads(exact_json(overlap(app.store, q.get('id', [''])[0], portfolio(app.store, raw=True)))))
                if path.path == '/api/following/score':
                    from .following.scorecard import scorecard
                    from .signals import exact_json
                    return self.send(json.loads(exact_json(scorecard(app.store, q.get('kind', [''])[0], q.get('id', [''])[0]))))
                if path.path == '/api/following/proposals':
                    from .following.service import load
                    index = load(app.store, 'congress-proposals', [])
                    return self.send({'proposals': [json.loads(app.store.path(r['path']).read_text()) for r in index[-10:]]})
                if path.path == "/api/health":
                    return self.send({"ok": True})
                if path.path == "/api/session":
                    values = parse_qs(path.query).get("token", [])
                    supplied = values[0] if len(values) == 1 else ""
                    current = bool(app.session_token) and hmac.compare_digest(supplied, app.session_token)
                    return self.send({"ok": True, "current": current})
                if path.path == '/api/chat/image':
                    from .chat_images import image_file
                    target = image_file(app.store, q.get('path', [''])[0])
                    return self.send(target.read_bytes(), content_type='image/png' if target.suffix == '.png' else 'image/jpeg')
                if path.path == "/api/scorecard":
                    return self.send(decision_scorecard(app.store))
                if path.path == '/api/signals/settings':
                    from .signal_config import config, defaults
                    if q.get('defaults') == ['1']:
                        return self.send(defaults(q.get('interval', ['1d'])[0]))
                    return self.send(config(app.store, q.get('ticker', [''])[0], q.get('interval', [None])[0]))
                if path.path == '/api/signals/scorecard':
                    from .signal_scorecard import scorecard
                    return self.send(out(scorecard(app.store, q.get('ticker', [None])[0],
                                                   q.get('interval', [None])[0], q.get('config', [None])[0])))
                if path.path == "/api/search":
                    return self.send({"results": search_workspace(app.store, q.get("q", [""])[0], app.search_cache)})
                if path.path == "/api/symbols":
                    return self.send({"results": symbol_search(q.get("q", [""])[0])})
                if path.path == "/api/quotes":
                    ticker = q.get("ticker", [""])[0].upper()
                    from .market import price_cache_base
                    price_cache_base(ticker)
                    return self.send({"quote": latest_quote(app.store, ticker), "spy": latest_quote(app.store, "SPY")})
                if path.path == "/api/news":
                    from .market import price_cache_base
                    from .news import load_news_record
                    from .news_feed import query_news_feed
                    ticker = (q.get("ticker", ["MACRO"])[0] or "MACRO").upper()
                    if ticker != "MACRO":
                        price_cache_base(ticker)
                    rec = load_news_record(app.store, ticker)
                    paginated = any(k in q for k in ("limit", "cursor", "sort", "q", "source", "topic", "direct_only", "days", "unread_only", "new_only", "hide_subscriber"))
                    if paginated:
                        since_vals = parse_qs(path.query, keep_blank_values=True).get("since")
                        feed_res = query_news_feed(
                            app.store,
                            position_state=portfolio(app.store, raw=True),
                            ticker_scope=ticker,
                            q=q.get("q", [""])[0],
                            source=q.get("source", [""])[0],
                            topic=q.get("topic", ["all"])[0],
                            direct_only=q.get("direct_only", ["0"])[0] in {"1", "true"},
                            days=q.get("days", ["all"])[0],
                            unread_only=q.get("unread_only", ["0"])[0] in {"1", "true"},
                            new_only=q.get("new_only", ["0"])[0] in {"1", "true"},
                            hide_subscriber=q.get("hide_subscriber", ["0"])[0] in {"1", "true"},
                            sort=q.get("sort", ["newest"])[0],
                            cursor=q.get("cursor", [""])[0],
                            limit=int(q.get("limit", ["10"])[0] or 10),
                            since=since_vals[0] if since_vals is not None else None,
                        )
                        from .news_reader import attach_leads
                        feed_res["items"] = attach_leads(app.store, feed_res.get("items"))
                        return self.send(out({"ticker": ticker, **{k: v for k, v in rec.items() if k != "items"}, **feed_res}))
                    return self.send({"ticker": ticker, **rec})
                if path.path == "/api/news/all":
                    from .news import all_news_view
                    from .news_feed import current_generation_id, query_news_feed
                    paginated = any(k in q for k in ("limit", "cursor", "q", "scope", "source", "topic", "direct_only", "days", "unread_only", "new_only", "hide_subscriber", "sort", "paginated"))
                    p_raw = portfolio(app.store, raw=True)
                    if paginated:
                        since_vals = parse_qs(path.query, keep_blank_values=True).get("since")
                        from .news_reader import attach_leads
                        return self.send(
                            out(
                                (lambda res: {**res, "items": attach_leads(app.store, res.get("items"))})(query_news_feed(
                                    app.store,
                                    position_state=p_raw,
                                    q=q.get("q", [""])[0],
                                    scope=q.get("scope", ["all"])[0],
                                    source=q.get("source", [""])[0],
                                    topic=q.get("topic", ["all"])[0],
                                    direct_only=q.get("direct_only", ["0"])[0] in {"1", "true"},
                                    days=q.get("days", ["all"])[0],
                                    unread_only=q.get("unread_only", ["0"])[0] in {"1", "true"},
                                    new_only=q.get("new_only", ["0"])[0] in {"1", "true"},
                                    hide_subscriber=q.get("hide_subscriber", ["0"])[0] in {"1", "true"},
                                    sort=q.get("sort", ["newest"])[0],
                                    cursor=q.get("cursor", [""])[0],
                                    limit=int(q.get("limit", ["25"])[0] or 25),
                                    since=since_vals[0] if since_vals is not None else None,
                                ))
                            )
                        )
                    return self.send(out({**all_news_view(app.store, p_raw), "generation_id": current_generation_id(app.store)}))
                if path.path == "/api/news/saved":
                    from .news_feed import saved_news_citations
                    sym = q.get("ticker", [""])[0] or None
                    return self.send(out({"items": saved_news_citations(app.store, ticker=sym)}))
                if path.path == "/api/news/reader":
                    from .news_reader import read_article_content
                    aid = q.get("id", [""])[0]
                    if not aid:
                        raise ValueError("This needs an article id")
                    force = q.get("force", ["0"])[0] in {"1", "true"}
                    result = read_article_content(app.store, aid, force=force)
                    if not result.get("ok") and not result.get("lead"):
                        # No clean copy: still give the feed's own summary instead of a dead end.
                        from .news_reader import _find_cached_article
                        from .news import useful_summary
                        item = _find_cached_article(app.store, aid) or {}
                        summary = useful_summary(item.get("summary"), item.get("title"), item.get("source"))
                        if summary:
                            result = {**result, "lead": summary, "lead_source": "feed"}
                    return self.send(out(result))
                if path.path == "/api/filing/reader":
                    import os
                    from .filing_facts import find_filing, read_filing
                    row = find_filing(app.store, q.get("accession", [""])[0])
                    if not row:
                        raise ValueError("This filing is not in your saved SEC filings")
                    agent = app.store.settings().get("sec_user_agent", "") or os.environ.get("SEC_USER_AGENT", "")
                    return self.send(read_filing(app.store, row, user_agent=agent))
                if path.path == "/api/fundamentals":
                    from .market import price_cache_base
                    from .fundamentals import load_fundamentals_record
                    ticker = q.get("ticker", [""])[0].upper()
                    price_cache_base(ticker)
                    from .price_expectations import expectations
                    record = load_fundamentals_record(app.store, ticker)
                    return self.send({**record, "price_expectations": expectations(app.store, ticker, record=record)})
                if path.path == '/api/action':
                    from .actions import action_for
                    ticker = q.get('ticker', [''])[0].upper()
                    from .market import price_cache_base
                    price_cache_base(ticker)
                    return self.send(out(action_for(app.store, ticker, portfolio(app.store, raw=True))))
                if path.path == "/api/chart/context":
                    ticker = q.get('ticker', [''])[0].upper()
                    return self.send({'journal': [r for r in app.store.journal() if r['ticker'] == ticker],
                                      'filings': [r for r in app.store.rows('filings/events.csv') if r['ticker'] == ticker]})
                if path.path == '/api/findings':
                    from .findings import view
                    return self.send(view(app.store))
                if path.path == '/api/portfolio/facts':
                    from .portfolio_audit import facts
                    return self.send({'content': facts(app.store), 'path': 'portfolio/facts.md'})
                if path.path == '/api/cases':
                    from .cases import list_cases, get_case
                    return self.send(get_case(app.store, q['id'][0]) if q.get('id') else {'cases': list_cases(app.store)})
                if path.path == "/api/conversations":
                    return self.send({"conversations": app.conversations(q.get("kind", ["chat"])[0], q.get('case', [''])[0])})
                if path.path == "/api/agents/models":
                    agent = q.get("agent", ["codex"])[0]
                    cached = app.model_catalogs.get(agent)
                    if not cached or time.monotonic() - cached[0] > 180:
                        catalog = app.jobs.runner.models(agent)
                        app.model_catalogs[agent] = (time.monotonic(), catalog)
                    return self.send({"catalog": app.model_catalogs[agent][1]})
                if path.path == '/api/agents/skills':
                    agent = q.get('agent', ['codex'])[0]
                    if agent not in {'codex', 'claude', 'agy', 'group'}:
                        raise ValueError('Unknown agent')
                    cached = app.skill_catalogs.get('shared')
                    if not cached or time.monotonic() - cached[0] > 180 or q.get('refresh') == ['1']:
                        catalog = app.jobs.runner.skills('group', app.store.root)
                        app.skill_catalogs['shared'] = (time.monotonic(), catalog)
                    return self.send({'catalog': {**app.skill_catalogs['shared'][1], 'agent': agent}})
                if path.path == "/api/job":
                    return self.send(app.jobs.get(q["id"][0]))
                if path.path == '/api/job/thread':
                    return self.send(app.jobs.thread(q['id'][0], q['call'][0]))
                if path.path == '/api/job/runs':
                    return self.send({'runs': app.jobs.research_runs()})
                if path.path == '/api/job/activity':
                    return self.send(app.jobs.activity_log(q['id'][0]), content_type='application/x-ndjson; charset=utf-8',
                                     headers={'Content-Disposition': 'attachment; filename="holdview-activity.jsonl"'})
                if path.path == "/api/brief/change":
                    return self.send(change_detail(app.store,q["id"][0]))
                if path.path == "/api/file":
                    relative = q["path"][0]
                    target = app.store.path(relative)
                    if target.suffix not in {".md", ".txt", ".csv", ".pdf"}:
                        raise ValueError("Unsupported workspace file")
                    if target.suffix == ".pdf":
                        content = target.read_bytes()
                        if q.get('expected_hash') and digest(content) != q['expected_hash'][0]:
                            raise ValueError('The original PDF version changed. Reopen it from your library.')
                        return self.send(content, content_type="application/pdf")
                    source = target.read_bytes()
                    text = source.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
                    metadata = {}
                    if relative.startswith(('reviews/', 'filings/text/')) and target.suffix == '.md':
                        metadata = read_record(target)[0]
                    if relative.startswith('briefs/') and target.suffix == '.md':
                        saved, brief_body = read_record(target)
                        metadata = {key: saved[key] for key in ('kind', 'ticker', 'created', 'updated', 'evidence', 'job_id', 'source_figures', 'options', 'option_notes', 'depth', 'agents') if key in saved}
                        from .brief_overview import for_record
                        metadata['brief_overview'] = for_record(saved, brief_body)
                        # The price the brief was written against, so the reader can label it beside today's quote.
                        snap = str(saved.get('snapshot') or '')
                        if snap and all(c.isalnum() or c in '-_' for c in snap):
                            try:
                                row = next((r for r in app.store.rows(f'snapshots/{snap}-positions.csv') if r.get('ticker') == saved.get('ticker') and r.get('price')), None)
                            except (OSError, ValueError):
                                row = None
                            if row:
                                metadata['brief_price'] = {'price': row['price'], 'as_of': row.get('as_of', '')}
                    return self.send({"path": relative, "content": text, "hash": digest(text), "source_hash": digest(source),
                                      'metadata': metadata, **file_capabilities(relative)})
                if path.path == '/api/research/document':
                    target = app.store.path(q['path'][0])
                    document = next((row for row in app.store.rows('research/index.csv')
                                     if app.store.path(row['path']) == target), None)
                    if document is None:
                        raise ValueError('Original PDF is not in the research library')
                    return self.send({'document': document})
                if path.path in {'/api/research/original', '/api/research/original/page', '/api/research/original/part'}:
                    from .web_sources import saved_web_sources
                    from . import web_original
                    source = web_original.find_source(saved_web_sources(app.store), q['path'][0])
                    archive = source['archive']
                    if path.path == '/api/research/original':
                        info = next((f for f in file_catalog(app.store) if f['path'] == source['context']), None)
                        notice = f'<aside>{escape(info["freshness_reason"])}</aside>' if info and info['freshness_label'] else ''
                        return self.send(web_original.wrapper(source, archive, notice, timezone=app.store.settings()['timezone']), content_type='text/html; charset=utf-8',
                                         headers={'Content-Security-Policy': web_original.WRAPPER_CSP})
                    capture = web_original.load(app.store.path(archive))
                    if path.path.endswith('/page'):
                        return self.send(web_original.page(capture, archive), content_type='text/html; charset=utf-8',
                                         headers={'Content-Security-Policy': web_original.PAGE_CSP})
                    body, kind = web_original.part(capture, archive, int(q['id'][0]))
                    return self.send(body, content_type=kind, headers={'Content-Security-Policy': web_original.PART_CSP})
                if path.path in {'/api/research/reader', '/api/research/archive'}:
                    from .web_sources import saved_web_sources
                    from urllib.parse import quote
                    relative = q['path'][0]
                    key = 'reader' if path.path.endswith('/reader') else 'archive'
                    source = next((s for s in saved_web_sources(app.store) if s[key] == relative), None)
                    if not source or not source['available']:
                        raise ValueError('this needs an available, registered web-source capture')
                    target = app.store.path(relative)
                    if key == 'archive':
                        return self.send(target.read_bytes(), content_type='application/octet-stream', headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(target.name)})
                    from urllib.parse import urlencode
                    info=next((f for f in file_catalog(app.store) if f['path']==source['context']),None)
                    notice=''
                    if info and info['freshness_label']:
                        link='/#'+urlencode({'view':'file','path':source['context']})
                        notice=f'<aside style="padding:12px;margin:12px auto;max-width:65ch;border:1px solid #aaa;border-radius:8px;font:14px/1.6 system-ui">{escape(info["freshness_reason"])} <a href="{escape(link,quote=True)}" target="_blank" rel="noopener">Open source details →</a></aside>'
                    document=target.read_text()
                    if source.get('identity_note'):
                        old_label=escape(source['ticker'] + ' · Merrill Stock Story')
                        label=escape(source['name'])
                        document=document.replace(f'<title>{old_label}</title>', f'<title>{label}</title>', 1)
                        document=document.replace(f'<header><h1>{old_label}</h1>', f'<header><h1>{label}</h1>', 1)
                        notice+=f'<aside style="padding:12px;margin:12px auto;max-width:65ch;font:14px/1.6 system-ui">Label corrected: {label}. An earlier import called this page Stock Story. The saved original is unchanged.</aside>'
                    # Add display-only notice/reading measure; never rewrite the saved capture.
                    style='<style>body p{max-width:65ch;margin-inline:auto;line-height:1.75}body li{max-width:65ch;line-height:1.75}body table{display:block;max-width:100%;overflow-x:auto}</style>'
                    document=document.replace('<body>','<body>'+notice+style,1) if '<body>' in document else notice+style+document
                    return self.send(document.encode(), content_type='text/html; charset=utf-8', headers={
                        'Content-Security-Policy': "sandbox allow-popups allow-popups-to-escape-sandbox allow-downloads; default-src 'none'; style-src 'unsafe-inline'; img-src data:"})
                if path.path == "/api/files/info":
                    relative = q["path"][0]
                    target = app.store.path(relative)
                    if not target.is_file():
                        raise ValueError("File not found")
                    return self.send({"path": relative, "absolute_path": str(target), "hash": digest(target.read_bytes()), **file_capabilities(relative)})
                if path.path == "/api/files/raw":
                    target = app.store.path(q["path"][0])
                    if target.suffix.lower() not in {".md", ".txt", ".csv", ".pdf"}:
                        raise ValueError("Unsupported workspace file")
                    return self.send(target.read_bytes(), content_type="application/pdf" if target.suffix.lower() == ".pdf" else "text/plain; charset=utf-8")
                if path.path == "/api/pdf/pages":
                    return self.send({"pages": pdf_pages(app.store, q["path"][0])})
                if path.path in {'/api/research/clip', '/api/research/clip.png'}:
                    from .pdf_clips import get
                    image = path.path.endswith('.png')
                    result = get(app.store, q.get('id', [''])[0], image=image)
                    return self.send(result, content_type='image/png') if image else self.send(result)
                if path.path == "/api/prices":
                    ticker = q.get("ticker", [""])[0]
                    source = q.get("source", [""])[0]
                    return self.send(prices_for_chart(app.store, ticker, source, q.get("interval", ["1d"])[0]))
                if path.path == "/api/template":
                    kind = q.get("kind", ["positions"])[0]
                    return self.send(csv_text([], SCHEMAS[kind]), content_type="text/csv; charset=utf-8")
                if path.path == "/favicon.ico":
                    return self.send((STATIC / "favicon.svg").read_bytes(), content_type="image/svg+xml")
                if path.path == "/":
                    html = (STATIC / "index.html").read_text(encoding="utf-8")
                    meta = f'<meta name="holdview-session" content="{escape(app.session_token, quote=True)}" />\n  </head>'
                    if "</head>" in html:
                        html = html.replace("</head>", meta, 1)
                    return self.send(html, content_type="text/html; charset=utf-8")
                if path.path.startswith("/static/"):
                    target = (STATIC / unquote(path.path[8:])).resolve()
                    if not target.is_relative_to(STATIC.resolve()) or not target.is_file():
                        return self.send({"error": "Not found"}, 404)
                    mime = "text/javascript" if target.suffix in {".js", ".mjs"} else mimetypes.guess_type(target)[0] or "application/octet-stream"
                    return self.send(target.read_bytes(), content_type=mime)
                return self.send({"error": "Not found"}, 404)
            except FileNotFoundError:
                self.send({"error": "File not found"}, 404)
            except (ValueError, KeyError, TypeError) as exc:
                self.send({"error": str(exc)}, 400)
            except Exception as exc:
                traceback.print_exc()
                self.send({"error": "The operation failed: " + str(exc)}, 500)

        def do_POST(self):
            if not self.trusted():
                return self.send({"error": "This workspace is local/private"}, 403)
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 42 * 1024 * 1024:
                    return self.send({"error": "Request must be under 42 MB"}, 413)
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Request must be an object")
                route = urlparse(self.path).path
                if route == "/api/restart":
                    supplied = self.headers.get("X-Holdview-Session", "")
                    if not app.session_token or not hmac.compare_digest(supplied, app.session_token):
                        return self.send({"ok": False, "error": "Holdview was restarted since this page was opened. Reload the page to continue."}, 403)
                    restart = app.request_restart
                    if restart is None:
                        return self.send({"ok": False, "error": "Restarting is not available here."}, 404)
                    if app.jobs.any_busy():
                        return self.send({"ok": False, "error": "An agent is still working. Wait for it to finish or stop it, then restart."}, 409)
                    self.send({"ok": True})
                    restart()
                    return
                if remote_only and (route.startswith(('/api/import', '/api/inbox')) or route in {"/api/research/upload", "/api/research/web/upload", "/api/research/files", "/api/research/remove", "/api/research/restore", "/api/files/reveal", '/api/following/congress/confirm', '/api/following/house/save'}):
                    return self.send({"error": "Imports stay desktop-only"}, 403)
                if remote_only and route=='/api/jobs' and data.get('kind')=='chat':
                    from .chat_files import named_pdfs
                    if named_pdfs(str(data.get('question',''))):
                        return self.send({'error':'Local file paths are available on the Holdview desktop. Import this PDF there, then use its saved source from your phone.'},403)
                self.send(app.post(route, data))
            except (ValueError, KeyError, TypeError) as exc:
                self.send({"error": str(exc)}, 400)
            except Exception as exc:
                traceback.print_exc()
                self.send({"error": str(exc)}, 500)
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)
