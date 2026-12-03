# Holdview

A personal, local investment research and decision workspace. Import holdings,
read original research PDFs, ask Codex / Claude / Antigravity, review opposing
cases, check proposed trades, and keep your reasons in an append-only journal.

Python + plain browser JavaScript. No frontend build step, database, hosted
backend, or model API key. Agent connections use your signed-in local CLIs.

## Run

```bash
uv sync --extra claude --extra dev
uv run --extra claude holdview serve
```

The app opens at **http://127.0.0.1:8788**. `--no-browser` leaves it in the
background; `--port 8790` chooses another port. Python 3.11+ is required.
Without uv: `python -m pip install -e '.[claude,dev]'`, then use `holdview`.

Broker exports, research, holdings and decisions belong in your
private workspace, **`~/holdview-workspace`** by default. The repository contains
application code and synthetic test fixtures. The default workspace is the same
regardless of the directory you launch from. Choose another location with
`holdview --data /path/to/private-workspace serve`; the CLI refuses a workspace
inside the code tree or a parent folder containing the code.

For an older install using this repository's `data/`, stop Holdview and move the
entire folder outside the repository. If `~/holdview-workspace` does not already
exist, run `mv data ~/holdview-workspace` from the repository, then start the app
with the command above. Do not merge or overwrite an existing workspace. The CLI
will report the old workspace instead of silently creating a new default while
`data/` is still present. Legacy `data/` and environment files remain excluded
from Git. No cloud backup or encryption is configured automatically.

To try the portfolio flow with visibly marked synthetic data, use a separate,
empty workspace:

```bash
uv run holdview --data /tmp/holdview-demo demo
uv run --extra claude holdview --data /tmp/holdview-demo serve --port 8789
```

## Phone access

Install Tailscale on your Mac and phone, sign both into the same account,
and connect both devices. Enable MagicDNS and HTTPS certificates in Tailscale.
On the Mac, run:

```bash
uv run --extra claude holdview serve --remote
```

Open the printed private HTTPS address on your phone. Only your Tailscale login
can access that listener; another tailnet user's login is refused. Keep the Mac
awake and this command running. This does not publish the app to the internet.

Reading, reviews, chat, decisions, fills and journal voids are available from
the phone. Voids require a reason and preserve the original record. Broker
imports, the Downloads Inbox, PDF uploads and Finder actions stay desktop-only.
Decisions only record your choice; Holdview never places trades.

Press **Ctrl-C** on the Mac to stop Holdview and its temporary Tailscale Serve
mapping. An existing service is left alone. If port 443 is occupied, choose a
separate private HTTPS port:

```bash
uv run --extra claude holdview serve --remote --remote-https-port 8443
```

Use the printed address including `:8443`. For testing, substitute
`--data /tmp/holdview-demo` after creating that demo workspace above.
On November 28, the real Tailscale proxy returned HTTP 200 from a synthetic
workspace on port 8443, preserving the existing port-443 service. A physical
handset was not used in that check; responsive mobile layouts are browser-tested.

## First session

Use **Search (⌘K) → type NVDA → Enter** for a real chart. Yahoo Finance
is the default and needs no account or API key. **Interval** chooses candles:
1m, 5m, 15m, 1H, 1D, 1W or 1M. The adjacent range buttons choose how much history
is visible. Minute data covers recent days/weeks, hourly data the recent year,
and daily/weekly/monthly charts five years where available. Minute caches last
one minute, hourly caches five minutes, and daily caches 15 minutes;
**Refresh prices** checks the ticker and comparison immediately. **Auto refresh**
checks every minute for intraday charts or every five minutes for daily/longer
charts while the chart is visible. Leaving the chart stops its timer. Failed
refreshes preserve cached prices; this is polling, not a streaming quote feed.
Yahoo's public endpoint can be unavailable or
rate-limited; its use here is for this personal research workspace.

Intraday candle history stays separate from daily history used by event studies
and scorecards. The latest available dated quote revalues imported holdings and
lots and supplies journal baselines, including tickers you don't own. Original
broker snapshots remain unchanged. Quote source/time and market status appear on
the chart; older import prices are used when newer market quotes are unavailable.
The header refresh button updates holdings, watchlist and SPY prices together.

Weekly/monthly candles aggregate adjusted daily OHLCV. Charts support candles or
lines, linear/logarithmic price scales, percentage performance, and a comparison
ticker such as SPY or QQQ on a shared percentage scale. Indicator periods are
editable; periods count candles in the selected interval. Intraday axes/readouts
use exchange time. Journal/filing markers map to the selected candle interval.
Expand **View chart data** to inspect or download OHLCV and computed indicators.
Chart choices survive reload. Chat/Group and reviews started from a chart receive
its visible candles, indicator settings/values and comparison data in their frozen
evidence. Very large windows explicitly include their last 500 visible candles.

**Studies & Settings** groups overlays, oscillator panes, portfolio levels and
signal markers. Choose Clean, Trend, Mean Reversion or Levels to start. Each curve
has a live legend with click-to-explain details and click-to-mute. Vertical scrolling
moves the page; swipe horizontally to pan, or use Command/Ctrl-scroll, pinch and
the chart's +/−/Fit controls to zoom. The trend gauge uses the same backend values
as the chart; [signal methodology](docs/signals.md) explains its scoring limits.

**Research → Following** shows delayed insider, fund and confirmed Congress
disclosures. Insider retrieval uses your SEC contact; funds and Congress are
opt-in. Refresh disclosures manually or through Refresh all. Cards can add a
ticker to your watchlist or review queue, or start a brief. Funds support reported
top-ten overlap; followed entities have disclosure-date outcomes against SPY.
See [sources, confirmation and coverage](docs/disclosed-activity.md).

**Research → Claim tracker** keeps public stock calls and tests their outcomes.
Use **+ Claim** or `/claim <url>` in the agent dock, then check the proposed fields
before logging. Text and screenshot inputs support posts from your signed-in
Chrome. Codex/Claude can evaluate the captured claim against your facts and saved
reports. **People** shows completed independent calls, open interim marks and
unscorable calls separately; **Leaderboard** keeps small samples out of rankings.
See [capture, scoring and source limits](docs/claims.md).

1. Open **Home → Get fresh data** to check Downloads for Merrill holdings,
   tax lots, activity and realized gain/loss exports. Preview the pack, then
   confirm the import. Originals stay unchanged in Downloads; safe copies and
   provenance stay in your private workspace. **Choose files manually** also works.
2. Confirm imported accounts in **Setup**. Investing preferences are optional;
   unknown preferences stay unknown. **Investment policy** stores your goals
   and review thresholds. **Settings → Edit workspace settings** contains other
   thresholds and the timezone (default: `America/Los_Angeles`).
3. Open **Research** to read original PDFs, search the whole document, jump to
   pages, select a passage, or attach a file/page/quote to the agent dock.
4. Open a ticker and run **Review**, or start a brief on a ticker you do not own.
   You choose each reviewer. Web research is an explicit checkbox. Nothing
   starts automatically. **Brief** is an editable, source-linked research note:
   what the business does, recent results, reasons to own it, risks and what would
   make you reconsider. **Choose sources & create brief** opens setup; only
   **Start brief** runs the agent and saves the note in that tab. Brief settings
   are remembered separately from the Bull/Bear/Risk review settings.
5. Use **Pre-trade check** for exact account/lot math. **Log decision** records
   your choice; **Record actual fill** appends execution later. A checked proposal carries its
   quantity, account, price, exact lots and before/after calculation into the
   decision; fills start with those proposed values. No order is sent.

**Get fresh data** checks for arrivals every 30 seconds while open. It groups
identical downloads, flags superseded holdings, and leaves unrecognized CSVs
untouched. PDFs require ticker/date confirmation. Change the watched folder or
re-enable skipped evidence types in **Settings**. The live checklist and **Copy
instructions for Claude** use editable playbooks in `data/sources/`. You handle
sign-in, site terms and every Download click; new site playbooks start in inbox-only mode.

Home shows two compact prioritized evidence requests, with the rest under **More**.
Session refresh/review actions sit above balances; the overview picker, account
coverage and **What changed** remain expandable in context.
New reviews can flag a close call or material disagreement, with a quoted passage
you can inspect; those judgments also affect priority. For a specific research
request, use **Use saved PDF** or check the matching item when confirming a PDF
in the Inbox. Check its provider, document and date; another report on the same
ticker does not satisfy the request. Confirmed PDFs are preselected for future
briefs/reviews, and you can change the selection. Realized requests match new
imports by ticker and any requested tax year/date range; absent rows stay unavailable.
Matching imports enable **Re-run affected passes**, saving a new review while
retaining the original context for unchanged analyses. **Refresh all** updates
holding/watchlist/SPY prices and available SEC data; **Review all flagged** runs
up to five holding reviews using remembered defaults. Journal has **Entries |
Scorecard** tabs.

The Files sidebar defaults to **By role**: Companies, Research & Notes, and
Policy & Setup. **Folders** shows the available files by disk folder. Older
versions stay under **Older**; the footer exposes data files and archived versions.
Use **Report details** on a PDF to assign its tickers/date and, when known, publisher
and report series. Original bytes and citation paths stay unchanged. Age, relevant
input changes, new evidence and superseding versions have separate quiet badges;
hover or click for the reason and exact dates. Unknown publication dates stay unknown.

Ticker headers have **Previous/Next holding** controls using the session or the
Portfolio filter you came from. **E** edits an open brief/policy document; **F**
toggles reading focus. Shortcuts respect typing and browser modifiers. Existing
briefs updated by an agent show **Expand diff**, **Undo update**, and **Looks good**.
Undo refuses to overwrite later edits and preserves the agent version too.

Watchlist rows show dated quotes and trigger status, with edit/remove, sorting
and bulk refresh. Holdings sort by ticker, value, weight or gain; the journal
filters by ticker, action and date. Workspace URLs support browser Back/Forward
and restoring tickers, tabs, documents and PDF pages after reload. Search finds
text inside local Markdown, notes and PDFs. **Symbols & companies** separately
searches Yahoo; workspace search terms stay local.

**+ Start → Event study** accepts an event description. An agent proposes sourced,
timezone-aware dates; review/edit/select those rows before confirming calculation.
Manual sourced rows also work. Ticker and SPY history are loaded when calculating.
**Research transcript** explicitly requests an original company-IR transcript,
its call date/fiscal period, and a sourced summary; unavailable transcripts are
reported as missing. Review/brief/research dialogs use the same provider-reported
model picker as chat, with separate model and effort choices for each reviewer.

The agent dock follows Proseview: Codex, Claude, Agy and Group tabs, a compact
model/effort picker, **+** for source files, and new/history conversation actions.
Chat and Group can use read-only web research. Each Group participant has a
provider and model choice; address everyone or one participant. **Send → Send to
Group** carries a completed chat into a new discussion. Saved conversations can
be reopened from the history icon. Nothing runs until you send a message.

Missing prices, lots, realized-sale data or transaction coverage are displayed
as unavailable. A "source attached" label is not a verification guarantee.

## CSV inputs

Templates are downloadable from the Import dialog. Details and examples:
[docs/import-formats.md](docs/import-formats.md).

- Positions: broker, account, IRA/taxable, as-of date, ticker, asset type, shares,
  price and **total** cost basis.
- Lots: account, stable lot ID, acquisition date, shares and **total** lot basis.
  Each lots import replaces the included account's full lot list. Provide its
  as-of date so code can check freshness and share reconciliation.
- Transactions: explicit action, stable transaction ID, date and amounts.
  Record the complete covered date interval. Overlapping history is deduplicated
  by transaction ID; gaps and conflicting IDs stop the import.
- Prices: daily OHLCV and optional split/dividend-adjusted close. Nominal OHLC
  stays on disk for execution-price baselines. Yahoo’s split-adjusted history is
  first converted back using its reported splits. Charts normalize OHLC to adjusted
  close when the whole series has adjustment data; otherwise they explicitly
  label it unadjusted. Event-study endpoints and scorecards require adjustment
  data so splits do not appear as investment losses.

Right-click a sidebar file, or use **…**, for Open, Edit where supported, Mention
in chat, Download, Copy path/relative path, Reveal in Finder, duplication and
applicable rename actions. PDF renaming changes the display title while keeping
original paths and page citations stable. Fixed workspace files keep their roles.
**Show data files** reveals the normally hidden caches and bookkeeping CSVs.

**+ → New note**, or **+ Start → New note**, creates Markdown or plain-text notes.
The editor reuses Proseview's ProseMirror stack and Markdown-preserving save
logic, with formatting, lists, links, undo/redo, find/replace, word count and
⌘/Ctrl-S. Use **Source** for YAML frontmatter. Saves preserve dated revisions,
check for concurrent edits, and keep your draft visible when a save conflicts.

## Agents and data providers

Sign in using your normal `codex`, `claude`, and `agy` CLIs before starting.
Claude also needs the optional `claude-agent-sdk` dependency (`--extra claude`).
All three connections reuse Proseview's transports. Turns run read-only in a
scratch directory with the selected evidence supplied explicitly. The app saves
briefs, digests, reviews and chat transcripts; agents do not edit workspace files.
User-specified model IDs are passed through; when a CLI does not report its
resolved model, provenance says so rather than inventing a model name.

Agent reviews run three independent passes and a synthesis. Group chat is
bounded to one turn per selected participant plus a recap on a specific question.
Results, partial progress and errors are visible, and active turns can be stopped.
Saved results survive restarting the server; an interrupted job is not resumed.

Optional environment variables (set them **before** starting the server):

```bash
export TIINGO_API_KEY='your-token'
export FMP_API_KEY='your-token'
export SEC_USER_AGENT='Your name your-email@example.com'
```

Keys are read on the server and never sent to the browser. `.env` files are not
loaded automatically. Yahoo charts and CSV price imports work without provider keys. Provider
plan coverage, credentials and availability can still reject a refresh; existing
cached data is preserved. SEC filings use the official submissions API and a
visible fixed SIC-to-sector mapping in `sic-sectors.csv`.

Upcoming earnings dates are entered with an original source URL and a
confirmed/estimated/reported label. Dates within seven days appear in the queue.
No paid calendar subscription is required for this manual path.

## Command line

```bash
holdview init
holdview import positions.csv --kind positions
holdview import report.pdf
holdview status
holdview brief --ticker NFLX --agent codex --web
holdview review --ticker NFLX --agent claude --web
holdview digest --agent codex --attach research/report.pdf
holdview group 'Does this evidence invalidate the thesis?' \
  --ticker NFLX --participants codex,claude --agent codex
holdview journal NFLX --action hold --reason 'Thesis reaffirmed' \
  --invalidation 'Persistent margin deterioration' --recheck 2027-02-27
```

Use the actual stored relative PDF path from the sidebar for `--attach`.
For explicitly mapped CSVs, use `--mapping mapping.json`, plus `--broker`,
`--account`, `--account-type`, `--as-of`, `--coverage-start` and `--coverage-end`
as appropriate. `--skip-rows` explicitly skips a broker preamble.

## Tests

Like Proseview, E2E tests start the actual CLI in a subprocess with a disposable
workspace. A stand-in `codex` executable exercises the real JSON-RPC transport;
no live subscriptions or financial accounts are used by automated tests.

```bash
uv run --extra dev python -m playwright install chromium
uv run --extra dev pytest -q
uv run --extra dev pytest -m e2e_browser -q --browser chromium \
  --tracing retain-on-failure
```

The browser suite covers import/mapping, portfolio and lots, pre-trade math,
journal persistence, original PDF rendering/search/quotes, agent errors, review
and group flows, keyless charts and cache fallback, file menus, rich/plain-text
editing, save conflicts, portfolio filters, policy edits and phone navigation.
GitHub Actions runs both test tiers and retains failure traces.

See [implementation status](docs/implementation-status.md) for requirement
coverage and remaining dependencies, and [third-party notices](THIRD_PARTY.md)
for the reused Proseview code and bundled browser libraries.
