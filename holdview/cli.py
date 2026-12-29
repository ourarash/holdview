from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .env import load_dotenv
from .store import Store
from .workspace import looks_like_workspace, remember_workspace, resolve_workspace


def _serve_options(parser):
    parser.add_argument('--port', type=int, default=8788, help='Preferred port; try another if occupied (default: 8788)')
    parser.add_argument('--port-file', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--remote', action='store_true', help='Serve privately over Tailscale')
    parser.add_argument('--remote-https-port', type=int, default=443, help='Private tailnet HTTPS port; use 8443 to preserve another service on 443')


def main(argv=None):
    load_dotenv()
    parser = argparse.ArgumentParser(prog="holdview", description="Personal investment research and decisions, locally")
    parser.add_argument("--data", type=Path, help="Workspace folder (overrides current folder, last opened, and ~/holdview-workspace)")
    sub = parser.add_subparsers(dest="command")
    serve = sub.add_parser("serve", help="Open the web app")
    _serve_options(serve)
    for name in ('open', 'new'):
        command = sub.add_parser(name, help='Open and remember a workspace' if name == 'open' else 'Start and remember an empty workspace')
        command.add_argument('path', type=Path)
        command.add_argument('--no-serve', action='store_true', help='Remember the workspace without starting the web app')
        _serve_options(command)
    for command in (serve, sub.choices['open'], sub.choices['new']):
        command.add_argument('--data', type=Path, default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    sub.add_parser("init", help="Initialize an empty private workspace")
    sub.add_parser("demo", help="Create an explicitly synthetic demo in an empty workspace")
    sub.add_parser("status", help="Portfolio, diff and data availability as JSON")
    imp = sub.add_parser("import", help="Import a known CSV or original PDF")
    imp.add_argument("file", type=Path)
    imp.add_argument("--kind", choices=("positions", "lots", "transactions", "prices", "realized"), default="positions")
    for flag in ("broker", "account", "account-type", "as-of", "coverage-start", "coverage-end", "ticker"):
        imp.add_argument("--" + flag, default="")
    imp.add_argument("--mapping", type=Path, help="JSON object: target field -> exact source header")
    imp.add_argument("--skip-rows", type=int, default=0)
    pack = sub.add_parser('import-merrill', help='Validate and import a complete Merrill export pack')
    pack.add_argument('files', nargs='+', type=Path)
    pack.add_argument('--all-accounts', action='store_true', help='Confirm activity exports included every imported Merrill account, including accounts with no rows')
    research = sub.add_parser('merrill-research', help='Collect one stock’s Merrill research through a dedicated Chrome profile')
    research.add_argument('--ticker', required=True)
    research.add_argument('--open', action='store_true', help='Open the research browser for you to sign in; collect with a second run')
    research.add_argument('--capture-story', action='store_true', help='Also save the loaded Stock Story page as an original MHTML archive')
    for name in ("review", "brief", "chat", "group", "digest", "investigation", "signal", "transcript"):
        p = sub.add_parser(name, help=f"Run a user-triggered {name} workflow")
        p.add_argument("question", nargs="?", default="")
        p.add_argument("--ticker", default="")
        p.add_argument("--agent", choices=("codex", "claude", "agy"), default="codex")
        p.add_argument("--model", default="")
        p.add_argument("--web", action="store_true", help="Allow agent web research")
        p.add_argument("--attach", action="append", default=[], help="Relative workspace file to include")
        p.add_argument("--participants", default="codex,claude")
    journal = sub.add_parser("journal", help="Confirm an append-only decision")
    journal.add_argument("ticker")
    journal.add_argument("--action", required=True, choices=("hold", "trim", "add", "sell", "watch"))
    journal.add_argument("--reason", required=True)
    journal.add_argument("--invalidation", default="")
    journal.add_argument("--recheck", required=True)
    ref_cmd = sub.add_parser("refresh", help="Run headless refresh for prices, filings, news, fundamentals, and calendar")
    ref_cmd.add_argument("--tickers", default="", help="Comma-separated tickers (defaults to portfolio holdings)")
    ref_cmd.add_argument("--force", action="store_true", help="Force refresh of cached SEC/fundamentals records")
    args = parser.parse_args(argv)
    try:
        from .test_workspace import guard_test_workspace
        requested = args.data
        if requested is None and args.command in {'open', 'new'}:
            requested = args.path
        if requested is not None:
            guard_test_workspace(requested)
        root = resolve_workspace(requested)
        guard_test_workspace(root)
        if args.command == 'new' and root.exists() and (not root.is_dir() or any(root.iterdir())):
            raise ValueError('A new workspace needs an empty or missing folder; this folder already has files')
        if args.command == 'open' and (not root.is_dir() or not looks_like_workspace(root)):
            raise ValueError('Open an existing workspace containing accounts.csv or setup.md')
        store = Store(root)
        if args.command == 'new':
            from .merrill_import import ACCOUNT_FIELDS
            store.put_rows('accounts.csv', [], ACCOUNT_FIELDS)
        if root != Path.cwd().resolve():
            print(f'Opening workspace: {root}', file=sys.stderr)
        if args.command in {'open', 'new'} and args.no_serve:
            remember_workspace(root)
            print(json.dumps({'workspace': str(root)}))
            return
        if args.command == "init":
            result = {"workspace": str(store.root)}
        elif args.command == "demo":
            from .demo import seed_demo
            result = seed_demo(store)
        elif args.command == "status":
            from .portfolio import portfolio
            result = portfolio(store)
        elif args.command == "refresh":
            from .weekly import refresh_all
            from .fundamentals import refresh_fundamentals, sync_earnings_calendar, refresh_macro_fundamentals
            from .news import refresh_news, refresh_macro_news
            if args.tickers or args.force:
                chosen = [t.strip().upper() for t in args.tickers.split(",") if t.strip()] if args.tickers else None
                result = {
                    "news": refresh_news(store, chosen),
                    "macro_news": refresh_macro_news(store),
                    "fundamentals": refresh_fundamentals(store, chosen, force=args.force),
                    "calendar": sync_earnings_calendar(store, chosen),
                    "macro_fundamentals": refresh_macro_fundamentals(store),
                }
            else:
                result = refresh_all(store)
        elif args.command == 'import-merrill':
            import base64
            from .merrill import parse
            from .merrill_import import import_pack
            files=[{'name': p.name, 'data': base64.b64encode(p.read_bytes()).decode()} for p in args.files]
            accounts=None
            if args.all_accounts:
                accounts={a['account'] for a in store.rows('accounts.csv') if a['broker']=='Merrill'}
                for p in args.files:
                    parsed=parse(p.read_text(encoding='utf-8-sig'))
                    accounts.update(a['account'] for a in parsed['accounts'])
                accounts=sorted(accounts)
            result=import_pack(store,files,accounts)
        elif args.command == 'merrill-research':
            from .merrill_research import browser_closed_command, collect_reports, open_research_browser
            result = (open_research_browser(store, args.ticker) if args.open else
                      collect_reports(store, args.ticker, capture_story=args.capture_story))
            if result.get('browser_closed'):
                # The stored message names the panel's buttons; in a terminal, give the command.
                result['error'] = browser_closed_command(result['ticker'])
        elif args.command == "import":
            suffix = args.file.suffix.lower()
            if suffix == ".pdf":
                from .research import upload_pdf
                result = upload_pdf(store, args.file.name, args.file.read_bytes())
            elif suffix in {".mhtml", ".mht", ".html", ".htm"}:
                from .web_capture import upload_web_capture
                result = upload_web_capture(store, args.file.name, args.file.read_bytes(), ticker=args.ticker)
            else:
                from .imports import import_csv
                metadata = {key: getattr(args, key) for key in ("broker", "account", "account_type", "as_of", "coverage_start", "coverage_end") if getattr(args, key)}
                if suffix == '.xlsx':
                    from .schwab_awards import xlsx_to_csv
                    content = xlsx_to_csv(args.file.read_bytes())
                else:
                    content = args.file.read_text(encoding='utf-8-sig')
                result = import_csv(store, {"kind": args.kind, "content": content, "filename": args.file.name, "metadata": metadata, "mapping": json.loads(args.mapping.read_text()) if args.mapping else None, "skip_rows": args.skip_rows, "ticker": args.ticker})
        elif args.command == "journal":
            from .portfolio import portfolio
            result = store.log_decision(vars(args), portfolio(store))
        elif args.command in {"review", "brief", "chat", "group", "digest", "investigation", "signal", "transcript"}:
            from .workflows import Jobs
            jobs = Jobs(store)
            data = vars(args).copy()
            ticker = args.ticker or (args.question if args.command in {"review", "brief", "signal"} else "")
            data.update(ticker=ticker, attachments=[{"path": a} for a in args.attach], participants=args.participants.split(","))
            job = jobs.submit(args.command, data)
            try:
                while job["status"] in {"queued", "running"}:
                    time.sleep(.25)
                    job = jobs.get(job["id"])
                if job["status"] != "completed":
                    raise ValueError(job["error"])
                print(job["text"])
                print("\nSaved: " + str(store.path(job["path"])), file=sys.stderr)
            finally:
                jobs.close()
            return
        else:
            from .server import App, make_server
            from .remote import RemoteSession
            from .server_runtime import bind_local_server, remember_server, forget_server, restart_argv, restart_process
            remote = RemoteSession.prepare(args.remote_https_port) if getattr(args, "remote", False) else None
            app = App(store, remote=remote)
            preferred_port = getattr(args, "port", 8788)
            server = None
            remote_server = None
            saved_server = None
            restart_requested = threading.Event()
            try:
                server = bind_local_server(app, preferred_port)
                port = server.server_address[1]
                if preferred_port and port != preferred_port:
                    print(f"Port {preferred_port} is in use; using {port} instead.", flush=True)
                def _request_restart():
                    restart_requested.set()
                    threading.Thread(target=server.shutdown, daemon=True).start()
                app.request_restart = _request_restart
                if remote:
                    # Phone requests keep their separate identity-checked listener.
                    remote_server = make_server(app, 0, remote_only=True)
                    threading.Thread(target=remote_server.serve_forever, daemon=True).start()
                    remote.start(remote_server.server_address[1])
                saved_server = remember_server(store, preferred_port, port)
                remember_workspace(store.root)
                url = remote.identity.url if remote else f"http://127.0.0.1:{port}"
                if getattr(args, "port_file", None):
                    args.port_file.write_text(str(port))
                print(f"Holdview: {url}\nWorkspace: {store.root}", flush=True)
                if not getattr(args, "no_browser", False):
                    webbrowser.open(url)
                server.serve_forever(poll_interval=.2)
            except KeyboardInterrupt:
                pass
            finally:
                if saved_server:
                    forget_server(*saved_server)
                if server:
                    server.server_close()
                app.jobs.close()
                if remote:
                    remote.stop()
                if remote_server:
                    remote_server.shutdown()
                    remote_server.server_close()
            if restart_requested.is_set():
                restart_process(restart_argv(
                    store.root,
                    port,
                    remote=bool(remote),
                    remote_https_port=remote.identity.https_port if remote else 443,
                ))
            return
        print(json.dumps(result, indent=2))
        if args.command == 'merrill-research' and result['status'] not in {'completed', 'browser_open'}:
            raise SystemExit(2)
    except (ValueError, OSError, RuntimeError) as exc:
        print(f"Holdview: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
