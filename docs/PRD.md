# holdview: requirements

Nov 27, 2026 · Ari · Details: [details.md](details.md) · Mock: [mock.html](mock.html)

## What it is

A personal, AI-assisted research and decision workspace for your investments, starting with a weekly or monthly review of what you hold. Each session answers: what changed, does each holding still make sense, and what do I need to decide.

**Weekend test:** one broker, one account: import, diff, one sourced review, one confirmed journal entry, run from the command line. The rest of P0, including the app shell, is v1.

## Rules

1. Code does only exact work: parse known formats, count, compare. Judgment goes to agents.
2. No guessing. Unexpected input stops with "this needs X". A check missing its data turns off with a note.
3. Every agent claim has a source and a label: fact, analyst opinion or inference. Labels distinguish "source attached" from "source checked", with original files one click away.
4. Agents write only briefs, digests and reviews. Exports and snapshots are never edited. Journal entries are append-only: "acted" and fills are added later, the original decision is never changed.
5. You confirm anything that moves money. Agents may use your browser on broker sites while you watch.
6. Runs locally on your Claude, Codex and Agy subscriptions. Data is Markdown and CSV in one folder, kept in git-crypt or outside git.

## Core loop

```
Import → What changed → Review (agents) → You decide → Journal
   ↑                                                      │
   └──────── next session: past decisions vs. what happened
```

## Requirements

### Import

| ID | Requirement | P |
| --- | --- | --- |
| FR1 | Import positions, transactions and lots CSVs from Merrill and Schwab | P0 |
| FR2 | Show each account's type (IRA or taxable), as-of date and transaction coverage | P0 |
| FR3 | Skip files already imported; save a dated snapshot on each import | P0 |
| FR4 | One holdings view across accounts, with lots; lots must match position shares | P0 |
| FR5 | Auto-import from the Schwab API | P1 |
| FR6 | More brokers | P2 |

### What changed

| ID | Requirement | P |
| --- | --- | --- |
| FR7 | Diff against the last snapshot: trades, weight shifts, big moves, new filings | P0 |
| FR8 | "Needs a look" list with queue progress (needs review, review ready, awaiting decision, decided): reported earnings (upcoming earnings once FR33 has a source), 8-K, big move, re-check due, never or long unreviewed, journal trigger hit. The rest stays collapsed, with "review anyway" on any holding | P0 |

### Research

| ID | Requirement | P |
| --- | --- | --- |
| FR9 | Digest broker research PDFs: five lines each, one page per session | P0 |
| FR37 | View original research PDFs in the app (`research/` in sidebar) with search, zoom, page navigation, text selection, focus view and open separately; citations jump to the cited page, and you can attach the PDF, current page or selected passage to agent context | P0 |
| FR10 | Brief for any holding or ticker, from digests, SEC filings and the web | P0 |
| FR11 | Briefs update in place with a dated "What's new" | P0 |
| FR12 | Watchlist of tickers you don't own; they show in "Needs a look" on reported earnings or a price trigger | P0 |
| FR13 | Earnings call transcripts | P1 |
| FR14 | Investigations: compare alternatives, save a thesis | P1 |

### Agents

| ID | Requirement | P |
| --- | --- | --- |
| FR15 | Chat with Codex, Claude or Agy, with your portfolio as context | P0 |
| FR16 | Review: bull, bear and risk write independently from one shared fact pack; you pick the agent for each | P0 |
| FR17 | Review leads with the decision summary (shared conclusions, disagreements, missing evidence, and code-verified before/after math on proposed actions); the three detailed bull, bear and risk passes sit underneath | P0 |
| FR18 | Investment policy (horizon, cash needs, targets, limits, loss tolerance) in the data folder, loaded by every agent (`AGENTS.md`, plus a `CLAUDE.md` pointing to it) | P0 |
| FR19 | Each review records what it was based on: snapshot, brief version (git commit or content hash), agent and model | P0 |
| FR20 | Group chat on one disagreement, on demand | P2 |

### Checks

| ID | Requirement | P |
| --- | --- | --- |
| FR21 | Concentration with explicit percentage bases (% of total portfolio vs. % of single stocks, matched to policy caps); sectors from SEC SIC codes through a fixed mapping file to about 11 sectors; unmapped shows as unclassified | P0 |
| FR22 | Tax lots: gain or loss, short vs. long term, days to long term | P0 |
| FR23 | Wash-sale check across all accounts: exact ticker, DRIP included, open windows shown | P0 |
| FR24 | IRA vs. taxable placement | P0 |
| FR38 | Pre-trade sanity check (exact code): test a proposed trim, sell or add for before/after weights, tax/lot impact, and wash-sale conflicts before placing an order | P0 |

### Decisions

| ID | Requirement | P |
| --- | --- | --- |
| FR25 | Journal: action, reason, what would change your mind, re-check date, acted yes/no; price and SPY recorded | P0 |
| FR26 | Reviews show past decisions next to what happened | P0 |
| FR27 | Link decisions to actual trades (quantity, account) | P1 |

### Backtesting

| ID | Requirement | P |
| --- | --- | --- |
| FR28 | Event study: past dates for a news event (agent finds, you confirm), then moves 1, 5 and 20 days later | P1 |
| FR29 | Decision scorecard against SPY and doing nothing, on total return | P1 |
| FR30 | Portfolio what-if for a past period | P2 |
| FR31 | Agent signals and intraday alerts, logged and scored | P2 |

### Access

| ID | Requirement | P |
| --- | --- | --- |
| FR32 | Phone access through proseview's remote mode | P1 |
| FR33 | Upcoming earnings dates and reminders | P1 |
| FR34 | Charts (TradingView Lightweight Charts v5): price, volume, plain-code indicators (SMA 50/200, RSI, MACD, Bollinger), cost-basis & trigger lines, journal/filing markers, selectable price source, and an expandable "View chart data" table; plus allocation charts | P1 |
| FR35 | TradingView embed, X summaries | P2 |
| FR36 | Privacy screen | P2 |

## Data sources

| Data | Source | Cost |
| --- | --- | --- |
| Positions, lots, transactions | Broker CSV exports | Free |
| Schwab positions | Schwab Trader API | Free |
| Daily prices, dividend and split adjusted | Tiingo free tier (500 symbols/mo), Schwab API, or FMP free tier (selectable, cached locally) | Free |
| Filings, sectors | SEC EDGAR | Free |
| Analyst research | Merrill and Schwab research PDFs | Free with your accounts |
| News | Agent web search | Already paid |
| Earnings dates | FMP paid tier, or an agent step you confirm | Paid or free |
| Fair value, moat | Morningstar Investor (only if Merrill lacks it) | $249/year |

Skip: Seeking Alpha, Motley Fool, X API.

## Decisions

- Standalone app, started by copying proseview's reusable parts: web server and UI shell, Markdown viewer and editor, bundled PDF viewer (`pdf.js`), agent dock (Codex, Claude, Agy clients), skills, history and remote mode. Novel-specific code (scenes, story, export, writing analysis) stays behind.
- App UI follows 4 top-level views (Home, Portfolio, Research, Journal), a focused per-ticker workspace (Review, Brief, Chart, Lots & Tax, Journal), and a `+ Start` workflow launcher (Weekly Check-in, New/Update Brief, Pre-Trade Check, Import/Digest, Event Study). Keep FR IDs, hashes and provenance inside expandable details rather than main cards.
- Charts use TradingView Lightweight Charts v5 (Apache 2.0) with plain-code indicators and selectable data sources, keeping TradingView Embed as an optional P2 fallback (FR35).
- Merrill and Schwab only for P0.
- Reviews run on demand.
- Not reused: `~/github/trading`, FinRobot, arifin.
