# Holdview

**A personal, local investment research and decision workspace in plain Markdown and CSV.**

[![Tests](https://github.com/ourarash/holdview/actions/workflows/tests.yml/badge.svg)](https://github.com/ourarash/holdview/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux-lightgrey)
![license](https://img.shields.io/badge/license-MIT-green)

[Website](https://ourarash.github.io/holdview/) ·
[Quick start](#quick-start) ·
[Try the demo](#try-the-demo) ·
[Documentation](#documentation)

Holdview keeps your holdings, research PDFs, investment briefs, AI reviews, and trade decisions in one calm browser workspace on your own machine. Everything lives as plain Markdown and CSV inside a private folder outside the repository—with no database, hosted backend, broker login, or model API key. Optional AI tabs connect to the local `codex`, `claude`, or `agy` CLIs already signed in on your computer and never run until you ask.

![Holdview Today view showing the market outlook, your portfolio value with today's change, top gainers and losers, and the Files sidebar grouped by role](docs/images/home-dashboard-light.png)

---

## Quick start

**One-line installer** (macOS or Linux — installs [uv](https://docs.astral.sh/uv/) if needed, sets up `~/holdview-workspace`, adds a launcher, and starts Holdview):

```sh
curl -LsSf https://ourarash.github.io/holdview/install.sh | sh
```

**Or run from source** (Python 3.11+):

```bash
git clone https://github.com/ourarash/holdview.git
cd holdview
uv sync --extra claude --extra dev
uv run --extra claude holdview serve
```

Holdview prefers **http://127.0.0.1:8788**. If that port is occupied, it tries the following ports and prints and opens the URL it actually uses. Pass `--no-browser` to skip opening a browser or `--port 8790` to prefer another port. Without `uv`, install with `python -m pip install -e '.[claude,dev]'` and run `holdview serve`.

From the source checkout, use these shorter commands:

```bash
make run       # Start Holdview and open the browser; keep this terminal open
make stop      # Stop the running server from another terminal
make restart   # Stop, then start it again
```

`make run` (also `make start`, or just `make`) uses the workspace in the current
folder, otherwise the last one opened, otherwise `~/holdview-workspace`, with
Claude support. `make stop` uses the same choice. Press **Ctrl-C** in its terminal to stop it. `make stop`
automatically finds the actual port of the most recent instance started for
this workspace and preferred port, even after a port conflict. It sends
Ctrl-C's signal and refuses to stop an unrelated process. It also works for a
server started with the longer `uv run ... serve` command. On Linux, stopping
requires `lsof`; macOS includes it.

Override the workspace, port, or additional server options when needed:

```bash
make run WORKSPACE=/path/to/workspace PORT=8790 ARGS="--no-browser"
make stop PORT=8790
```

Use the same `WORKSPACE` and preferred `PORT` for run, stop, and restart.
For example, `make run PORT=8790` followed by `make stop PORT=8790` still works
when Holdview had to choose 8791 instead. Older instances without a saved
record are found directly on the specified port.

### Your private workspace

Broker exports, research PDFs, briefs, and journal entries belong in your private workspace (`~/holdview-workspace` by default, or pass `--data /path/to/workspace`). Holdview refuses a workspace inside the code tree so personal financial files never mix with source code.

Run `holdview open /path/to/workspace` once to open and remember a workspace,
or `holdview new /path/to/empty-folder` to start one. Plain `holdview` and
`holdview serve` prefer the current folder when it contains `accounts.csv` or
`setup.md`, then the last workspace opened, then `~/holdview-workspace`.
If the last workspace opened has been moved or deleted, Holdview stops with an
error naming the missing folder instead of creating an empty one; pass its new
path with `--data`.
`--data PATH` always takes precedence. The last path is kept outside your code
and workspace in `~/.local/state/holdview/workspaces.json` (under
`$XDG_STATE_HOME/holdview` when set). `HOLDVIEW_STATE_HOME` can choose a different
state directory. Holdview prints the workspace path when opening another folder.

Reopening shows saved Today data first and refreshes it in the background. Downloads
and the Files catalog load separately; scans skip `.git`. A disposable, private
startup snapshot is kept under `today/` in the same state directory, outside both
the code and workspace. The first opening builds this cache; broker originals stay unchanged.

> **Upgrading from an older `data/` folder inside the repo?** Stop Holdview and run `mv data ~/holdview-workspace` (if `~/holdview-workspace` does not already exist) instead of merging folders.

### Try the demo

Explore the full portfolio, chart, PDF, and journal workflow with visibly marked synthetic data in an isolated workspace:

```bash
uv run holdview --data /tmp/holdview-demo demo
uv run --extra claude holdview --data /tmp/holdview-demo serve --port 8789
```

---

## Features

### Track & check your portfolio

- **Market outlook on Today:** See cash indices and futures side by side, with a New York clock, trading-day progress, and the next exchange opening. **Ask agent** drafts a question using a frozen snapshot of quotes, available overnight/session news, today’s economic and saved earnings calendars, and your imported holdings. Quote times, delays, and coverage gaps stay visible. [How it works →](docs/market-outlook.md)
- **Account filters:** Include or exclude accounts from the same dropdown on Today and Portfolio. Every selected account stays visible as a removable chip. Assign owner names through **Account names & owners** to filter by person.
- **Import history:** Open **Import history** beside “Positions as of…” or **History** in Files to compare saved positions and open originals. **Review changes** appears after a broker import.
- **Today at a glance:** Your portfolio's value and today's change in dollars and percent, the day's biggest movers with their price and move, and why they moved. Every card says when it was last updated ("2s ago", "10 min ago", then the time), and one **Refresh** updates them all.
- **Guided broker imports:** Open **Home → Get fresh data** to watch Downloads for Merrill's four native CSV exports (Holdings, Unrealized Lots, Activity, Realized Gain/Loss), preview the pack, and import with full provenance. Fidelity (positions, tax lots, activity, closed positions), Schwab (positions and history exports) and Vanguard (Download center file) import the same way, recognized from their columns, with a Taxable or IRA choice per account. Any broker works via documented CSV templates or explicit column mapping ([format guide →](docs/import-formats.md)).
- **Merged cross-account view:** Inspect holdings across Taxable and IRA accounts, unrealized gains, concentration (`% of total` and `% of single stocks`), and SEC EDGAR SIC sectors.
- **Tax lots & wash sales:** View short- vs. long-term lots, days until long-term, and cross-account 30-day wash-sale windows (including DRIP purchases).
- **Pre-trade sanity check:** Test a proposed `trim`, `sell`, or `add` on exact lots to check before/after weights and tax impact before placing an order anywhere. It starts on the account that holds the stock. Holdview never sends orders.
- **Findings:** See data gaps, concentrated positions and recent issues that need attention, with search, status, priority and account filters. Filing alerts cover serious issues on holdings from the last seven days; routine filings and headlines stay in Research/News. Accept, dismiss or snooze an issue; ordinary price moves stay quiet after review. Concentration findings include exact per-account candidates you can test in Pre-trade.
- **Cases:** Work through a finding in its own chat, keep notes or replies as comments, and save a plan or conclusion. Close the case when your work is finished; acting on the plan is optional. Findings and Cases each have one sidebar entry, with their lists and filters in the main pane.
- **Stock pages that skim well:** Each stock's header names the company, shows the latest price and today's move, the day's and 52-week ranges as simple bars, your shares and their value, and Holdview's suggestion in plain words, with how and when it was worked out. The Market tab adds a compact valuation and debt strip, returns over several periods, and recent insider trades.

![Holdview Portfolio view showing merged holdings across Taxable and IRA accounts, unrealized gains, policy cap triggers, and trend dials](docs/images/portfolio-overview-light.png)

### Charts, signals & research library

- **Keyless interactive charts:** Press **⌘K** and type any ticker (like `NVDA`) for a Yahoo Finance chart via TradingView Lightweight Charts v5—supporting `1m` to `1M` intervals, candles or lines, log/percentage scales, SPY/QQQ comparison, and editable SMA, EMA, MACD, RSI, Bollinger, Ichimoku, Stochastic, ADX, ATR, OBV, VWAP, and Sequential studies.
- **Trend & stretch dial:** Scores closed candles only (no backfill or repainting) and pairs with a prospective outcomes scorecard ([signal methodology →](docs/signals.md)).
- **Drop in research files, Holdview files them:** On any stock, **Add files** takes a mix of research PDFs and saved web pages (such as a Merrill Stock Story `.mhtml`). Holdview reads each file's first page to work out the publisher, report type, date and stock, names it ("CFRA Stock Report · Dec 12, 2026") and files it under that stock. Files that name a different stock are held back for you to check. The **Downloads inbox** does the same for whatever you save to Downloads: research is grouped by stock with one **Add all to AAPL research** button, and payslips or receipts stay out of the way.
- **A Files tab per stock:** Every report, saved page, brief and review for the stock, with readable names, sortable columns, and both the publication date and the date you added it. Click a name to read it in a window over the page. Newer copies of the same report or page move older ones under **Older versions**. Remove a file, or all older versions at once, from a small confirm menu: it moves to a `removed/` folder in your workspace and **Undo** brings it back.
- **Built-in PDF reader & Markdown briefs:** Read original broker research reports with full-document search, page jumps, figure clipping, and one-click passage attachment to agent context—or press `E` to edit any brief or `Investment policy` in ProseMirror (`F` toggles focus view).

![NVDA Chart and indicators view showing candlesticks, 50-day SMA, average cost basis legend, Studies & Settings, and the Price trend dial](docs/images/ticker-chart-light.png)

![Holdview built-in PDF viewer displaying a research report with page navigation, whole-PDF search, and buttons to attach a page or clip figures](docs/images/research-pdf-light.png)

### Disclosed activity & claim tracker

- **Following (`Research → Following`):** Tracks delayed SEC Form 4 insider filings, quarterly 13F fund top-ten overlap, and agent-extracted Congress transaction PDFs, scored against SPY with sample-size cautions ([sources & limits →](docs/disclosed-activity.md)).
- **Claim tracker (`Research → Claim tracker`):** Log public stock calls via **+ Claim** or `/claim <url>` (from a link, pasted text, or screenshot), test claims against saved filings and reports, and compare People and Leaderboard records vs. SPY ([methodology →](docs/claims.md)).

![Claim tracker in Holdview Research showing a tracked NVDA prediction with horizon countdown, author, and outcome tracking](docs/images/claims-tracker-light.png)

### Optional AI agents (`Codex`, `Claude`, `Agy`)

Holdview connects directly to your signed-in `codex`, `claude`, and `agy` CLIs—no separate API key, no usage markup, and agents run read-only in a scratch directory with explicitly attached evidence. Nothing runs until you ask.

- **Bull, Bear & Risk reviews:** Three independent passes read the same frozen fact pack without seeing one another, followed by a synthesis separating shared conclusions, disagreements, and missing evidence. Every claim is labeled `[Fact]`, `[Analyst opinion]`, or `[Inference]`.
- **Source-linked briefs & reversible diffs:** Create or update briefs per ticker; updated briefs show **Expand diff**, **Undo update**, and **Looks good** before you keep changes. Use **⋯ → Delete brief…** to remove only the current brief, with Undo and a preserved history copy. To rebuild from sources, use **⋯ → Delete brief & start fresh…**. The previous brief is excluded from the new run and replaced only after success, with history and Undo; source documents and conversations stay saved.
- **Research conversations beside the document:** Keep the PDF or brief centered while replying to each reviewer in Codex, Claude, or Agy. Group keeps the final summary and a shared chat: tag a provider, `@Summary`, or `@all`, or choose recipients from **To**. With everyone invited, the reviewers reply before the summary author reconciles their views. Follow-ups retain the run’s frozen evidence and conversation history, including older runs with saved context. Open **View agent threads** on a brief or **Conversation history → Research runs** to return to a run.
- **See a brief being written:** While a brief runs, each agent's card shows what it is doing ("Reading CFRA Stock Report · 6 of 14 parts done · 20s ago"), long reads show the notes written after each part, and the tab of the agent that writes the final brief says so. Reloading the page never stops a run.
- **Complete brief sources:** Briefs receive the full saved text of your selected sources, including large report bundles. Large Agy requests are delivered in bounded batches within one conversation, with end-of-batch receipts and a final coverage check. Truncated or incomplete reviews are flagged instead of marked Done. Use **Details → Retry this reviewer** to rerun one pass against its original saved evidence; earlier attempts and the saved brief are preserved.
- **Agent Dock & Group debate:** Keep Codex, Claude, and Agy tabs side by side, attach any file, PDF page, or chart window, or send any disagreement to **Group** for a bounded multi-agent debate.
- **Skill mentions in chat:** Codex, Claude, Agy, and Group read the same standard `.agents/skills` folders in your workspace and home directory. Share existing skills with ordinary directory symlinks. Type `$` or click **$ Skills** to search, then use ↑/↓ and Enter or Tab to insert an inline skill chip. Typed skill mentions turn into chips when followed by a space. Each message chooses its own skills; removing a mention removes its selection. Symlinks to the same skill appear once, and refreshing the picker updates the shared list. Skill instructions are delivered explicitly within Holdview’s existing research permissions. Skills requiring provider-specific tools may have limited functionality on another agent.
- **Compose with context:** File and skill mentions stay inline as accent-colored chips. Type `@` to search files while keeping the cursor in your message. Paste PNG or JPEG images into personal, Group, research, or collection chats to preview and remove them before sending; image-only messages are supported. Enter sends, Shift+Enter adds a line, and ↑ in an empty personal or Group composer restores the previous prompt.
- **Event studies, digests & transcripts:** Propose sourced historical event dates, digest broker PDFs, and summarize earnings-call transcripts on demand.

![NVDA holding review showing Decision summary, disagreements with Debate in Group, Log decision action, and Bull, Bear, and Risk perspective cards](docs/images/review-passes-light.png)

### Append-only decision journal & scorecard

- **Record your reasoning:** Log `hold`, `trim`, `add`, `sell`, or `watch` with your rationale, invalidation criteria, and re-check date. Holdview records the ticker price and SPY baseline automatically.
- **Fills, voids & scorecard:** Append actual execution fills later, void mistakes with a required reason while preserving history, and score completed decisions against SPY on total return.

![Holdview Decision journal showing confirmed append-only decisions with invalidation criteria, re-check dates, entry price, and SPY baseline](docs/images/journal-entries-light.png)

### Install it as an app

In Chrome, use **Install Holdview** (the install icon in the address bar) to get Holdview in its own window, with back and reload buttons and a title bar that follows the light or dark theme. With Chrome's tabbed app mode, Holdview opens in real tabs: the **+** opens Home, each tab is named after its page ("AAPL · Market — Holdview"), and **Cmd/Ctrl-click**, middle-click or right-click → **Open link in new tab** opens any stock or view in a new tab.

### On your phone (`--remote`)

Run `holdview serve --remote` to access Holdview privately from your phone over [Tailscale](https://tailscale.com/) (requires MagicDNS and HTTPS certificates enabled on your tailnet):

```bash
uv run --extra claude holdview serve --remote
# Or pick another private HTTPS port if 443 is already in use:
uv run --extra claude holdview serve --remote --remote-https-port 8443
```

Open the printed `https://….ts.net` URL (or scan the QR code in **Settings**) on your phone to read briefs and reviews, chat with agents, and record decisions, fills, or voids. Only your Tailscale login is permitted; broker imports and Finder actions stay desktop-only. Press **Ctrl-C** on your Mac to stop Holdview and its temporary Tailscale mapping.

<img src="docs/images/phone-remote-light.png" width="300" alt="Holdview on a phone showing the Today view with the market outlook and today's portfolio movers">

---

<details>
<summary>More screenshots (Lots & tax, Pre-trade check, Brief & Group debate)</summary>

**Tax lots & cross-account wash-sale checks**

![NVDA Lots and tax tab showing Taxable and Rollover IRA lots, acquisition dates, holding terms, and wash-sale coverage](docs/images/lots-tax-light.png)

**Pre-trade sanity check**

![Pre-trade sanity check dialog showing before and after portfolio weights and lot math for a proposed NVDA sale](docs/images/pretrade-check-light.png)

**Investment brief & Group debate**

![NVDA Brief open beside the Agent Dock on the Group tab with Analyst, Challenger, and Recap cards](docs/images/agents-group-light.png)

</details>

<details>
<summary>Shortcuts, CLI commands, CSV inputs & optional keys</summary>

### Keyboard shortcuts

| Key | Action |
| :--- | :--- |
| `Cmd/Ctrl+K` | Search tickers, local Markdown notes, and PDFs (or open Yahoo charts) |
| `E` | Edit the open brief, policy, or Markdown note |
| `Cmd/Ctrl+S` | Save edits in the ProseMirror editor |
| `F` | Toggle focus view when reading a brief, review, note, or PDF |
| `Esc` | Dismiss the privacy screen overlay or close dialogs |

### CLI commands

| Command | Description |
| :--- | :--- |
| `holdview` / `holdview serve` | Open the current workspace, else the last opened, else `~/holdview-workspace` (`--data PATH` overrides) |
| `holdview open PATH` | Open and remember an existing workspace (`--port`, `--no-browser`, `--remote`; `--no-serve` only remembers) |
| `holdview new PATH` | Create and remember an empty workspace; refuse a folder with files (`--no-serve` only creates) |
| `holdview init` | Initialize an empty private workspace |
| `holdview demo` | Populate an empty workspace with synthetic holdings, lots, prices, PDF, and brief |
| `holdview status` | Print portfolio, diff, and data availability as JSON |
| `holdview import <file>` | Import a CSV (`--kind positions\|lots\|transactions\|prices\|realized`), PDF, or capture |
| `holdview import-merrill <files...>` | Validate and import Merrill's native CSV export pack (`--all-accounts`) |
| `holdview review --ticker NVDA` | Run a Bull / Bear / Risk holding review (`--agent`, `--model`, `--web`, `--attach`) |
| `holdview brief --ticker NVDA` | Create or update a source-linked investment brief |
| `holdview digest --attach <path>` | Digest a stored PDF report from its relative workspace path |
| `holdview group "<question>"` | Run a bounded multi-agent Group discussion (`--participants codex,claude`) |
| `holdview chat / investigation / signal / transcript` | Run single-agent research workflows from the CLI |
| `holdview journal <ticker>` | Log an append-only decision (`--action`, `--reason`, `--invalidation`, `--recheck`) |

### CSV inputs

Templates are downloadable from the **Import** dialog; see [docs/import-formats.md](docs/import-formats.md) for schemas and examples.

- **Positions:** `broker`, `account`, `account_type`, `as_of`, `ticker`, `asset_type`, `shares`, `price`, and **total** `cost_basis`.
- **Lots:** `account`, stable `lot_id`, `acquired`, `shares`, and **total** `cost_basis` (with `as_of` matching positions).
- **Transactions:** explicit `action` (`buy`, `sell`, `dividend`, `drip`, `split`, `transfer`), stable `transaction_id`, `date`, amounts, and covered date interval.
- **Prices:** daily OHLCV plus optional split/dividend-adjusted close.

### Optional environment variables

Set these **before** starting the server (`.env` files are not loaded automatically; keys stay on the server):

```bash
export TIINGO_API_KEY='your-token'
export FMP_API_KEY='your-token'
export SEC_USER_AGENT='Your name your-email@example.com'
```

Yahoo Finance charts and CSV price imports work without any API keys.

</details>

---

## Documentation

- [Import formats & financial calculation references](docs/import-formats.md)
- [Merrill research: one-stock Chrome download and import pilot](docs/merrill-research.md)
- [Signals: calculations and prospective track record](docs/signals.md)
- [Disclosed activity in Following (Insiders, 13F, Congress)](docs/disclosed-activity.md)
- [Public claim tracker & outcome methodology](docs/claims.md)
- [Third-party notices & reused Proseview components](THIRD_PARTY.md)

## Tests

The test suite runs against disposable workspaces and a stand-in `codex` executable over the real JSON-RPC transport—no live AI subscriptions or financial accounts are used.

```bash
uv run --extra dev python -m playwright install chromium
uv run --extra dev pytest -q
uv run --extra dev pytest -m e2e_browser -q --browser chromium --tracing retain-on-failure
```

Licensed under [MIT](LICENSE).
