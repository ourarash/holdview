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

![Holdview Home view showing Portfolio snapshot across Taxable and IRA accounts, asset mix, largest holdings, and the Files sidebar grouped by role](docs/images/home-dashboard-light.png)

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

Holdview opens at **http://127.0.0.1:8788**. Pass `--no-browser` to run in the background or `--port 8790` to pick another port. Without `uv`, install with `python -m pip install -e '.[claude,dev]'` and run `holdview serve`.

### Your private workspace

Broker exports, research PDFs, briefs, and journal entries belong in your private workspace (`~/holdview-workspace` by default, or pass `--data /path/to/workspace`). Holdview refuses a workspace inside the code tree so personal financial files never mix with source code.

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

- **Guided broker imports:** Open **Home → Get fresh data** to watch Downloads for Merrill's four native CSV exports (Holdings, Unrealized Lots, Activity, Realized Gain/Loss), preview the pack, and import with full provenance. Any broker works via documented CSV templates or explicit column mapping ([format guide →](docs/import-formats.md)).
- **Merged cross-account view:** Inspect holdings across Taxable and IRA accounts, unrealized gains, concentration (`% of total` and `% of single stocks`), and SEC EDGAR SIC sectors.
- **Tax lots & wash sales:** View short- vs. long-term lots, days until long-term, and cross-account 30-day wash-sale windows (including DRIP purchases).
- **Pre-trade sanity check:** Test a proposed `trim`, `sell`, or `add` on exact lots to check before/after weights and tax impact before placing an order anywhere. Holdview never sends orders.

![Holdview Portfolio view showing merged holdings across Taxable and IRA accounts, unrealized gains, policy cap triggers, and trend dials](docs/images/portfolio-overview-light.png)

### Charts, signals & research library

- **Keyless interactive charts:** Press **⌘K** and type any ticker (like `NVDA`) for a Yahoo Finance chart via TradingView Lightweight Charts v5—supporting `1m` to `1M` intervals, candles or lines, log/percentage scales, SPY/QQQ comparison, and editable SMA, EMA, MACD, RSI, Bollinger, Ichimoku, Stochastic, ADX, ATR, OBV, VWAP, and Sequential studies.
- **Trend & stretch dial:** Scores closed candles only (no backfill or repainting) and pairs with a prospective outcomes scorecard ([signal methodology →](docs/signals.md)).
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
- **Complete brief sources:** Briefs receive the full saved text of your selected sources, including large report bundles. Large Agy requests are delivered in bounded batches within one conversation, with end-of-batch receipts and a final coverage check. Truncated or incomplete reviews are flagged instead of marked Done. Use **Details → Retry this reviewer** to rerun one pass against its original saved evidence; earlier attempts and the saved brief are preserved.
- **Agent Dock & Group debate:** Keep Codex, Claude, and Agy tabs side by side, attach any file, PDF page, or chart window, or send any disagreement to **Group** for a bounded multi-agent debate.
- **Event studies, digests & transcripts:** Propose sourced historical event dates, digest broker PDFs, and summarize earnings-call transcripts on demand.

![NVDA holding review showing Decision summary, disagreements with Debate in Group, Log decision action, and Bull, Bear, and Risk perspective cards](docs/images/review-passes-light.png)

### Append-only decision journal & scorecard

- **Record your reasoning:** Log `hold`, `trim`, `add`, `sell`, or `watch` with your rationale, invalidation criteria, and re-check date. Holdview records the ticker price and SPY baseline automatically.
- **Fills, voids & scorecard:** Append actual execution fills later, void mistakes with a required reason while preserving history, and score completed decisions against SPY on total return.

![Holdview Decision journal showing confirmed append-only decisions with invalidation criteria, re-check dates, entry price, and SPY baseline](docs/images/journal-entries-light.png)

### On your phone (`--remote`)

Run `holdview serve --remote` to access Holdview privately from your phone over [Tailscale](https://tailscale.com/) (requires MagicDNS and HTTPS certificates enabled on your tailnet):

```bash
uv run --extra claude holdview serve --remote
# Or pick another private HTTPS port if 443 is already in use:
uv run --extra claude holdview serve --remote --remote-https-port 8443
```

Open the printed `https://….ts.net` URL (or scan the QR code in **Settings**) on your phone to read briefs and reviews, chat with agents, and record decisions, fills, or voids. Only your Tailscale login is permitted; broker imports and Finder actions stay desktop-only. Press **Ctrl-C** on your Mac to stop Holdview and its temporary Tailscale mapping.

<img src="docs/images/phone-remote-light.png" width="300" alt="Holdview mobile layout showing the Portfolio snapshot, asset mix, and top navigation tabs on a smartphone">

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
| `holdview serve` | Start the local web app (`--port`, `--no-browser`, `--remote`, `--remote-https-port`) |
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
