# holdview: requirement details

The long-form notes behind [PRD.md](PRD.md), kept from the review rounds. FR numbers here are the earlier ones. Where the two differ (for example `policy.md` vs. `AGENTS.md`, or opening the folder in proseview vs. a standalone app), PRD.md wins.

Nov 27, 2026 · Ari · Live doc: [private draft link removed]

## What it is

A personal, AI-assisted investment research and decision workspace, starting with periodic reviews of what you hold. Every time you open it, it answers three questions: what changed, does each holding still make sense, and is there anything you need to decide. You'd use it weekly or a few times a month, not daily.

**Goals**

- Informed decisions on IRA and taxable holdings at Merrill, Schwab and others, with reasons written down.
- Convenience: one place, a few minutes a session, reachable from the phone.
- Discipline: every decision has a journal entry, and later reviews check it against what happened.

**Non-goals**

- No built-in broker login or order placement. Agents may use your browser on a broker site while you watch (download research or positions, prepare an order), the same as in Claude, Codex or Agy today. You confirm anything that moves money.
- Not in the first version: price predictions, trading signals and intraday alerts. They're fine to add later (FR32). Backtests are in, as event studies (FR27).
- No paid API keys for the agents. It uses your Claude, Codex and Agy subscriptions, as proseview does.

## Core loop

A session takes a few minutes. Agents do the reading and you make the call.

```
Import ──▶ What changed ──▶ Review ──▶ You decide ──▶ Journal
(CSV or     (diff vs last,   (briefs, then  (hold, trim, add,  (why, and when
 Schwab,     flag what        bull, bear,    sell or watch)     to re-check)
 snapshot)   moved)           risk)
   ▲                                                              │
   └──── next session: past decisions shown next to what happened ┘
```

Agents run only in Review and in steps you confirm. Import, the diff and the checks are plain code, and nothing places an order.

## Functional requirements

**Weekend acceptance test:** one broker, one account: import, diff, one sourced review, one confirmed journal entry, repeatable. The rest of P0 is v1.

Reliability rule: code only does exact work (parse a known format, count, compare weights, lots and dates). Anything that takes judgment goes to an agent, with sources. No regex scraping, guessing or fallback heuristics: if the input isn't exactly what's expected, stop and say what's needed.

### Import and holdings

| ID | Requirement | P |
| --- | --- | --- |
| FR1 | Import broker CSV exports dropped into `exports/`, Merrill and Schwab only for P0. Each account needs a positions export and a transactions export (buys, sells, dividends, DRIP), plus a lots export where the broker keeps lots separate. Detect the broker, the account type (IRA or taxable) and each holding's asset type (stock, ETF, fund, cash or money market) from the export's own fields. An unknown format or missing file gets a clear "this needs X" message, never a guess. Each account shows its "as of" date and the date range its transactions cover. A file already imported (same content hash) is skipped. A check that lacks the data it needs is turned off with a note, and research stays usable. | P0 |
| FR2 | One merged holdings view across accounts: ticker, account, shares, cost basis, value, weight, unrealized gain or loss, and lots where the export has them. Lots must add up to the position's shares; a mismatch is flagged. | P0 |
| FR3 | Save a dated snapshot on every import. Exports, snapshots and confirmed journal entries are never changed by code or agents. Agents write only briefs, digests and reviews. | P0 |
| FR4 | Read-only auto-import from the Schwab API. Merrill stays CSV. | P1 |
| FR5 | More broker formats, added as you need them. | P2 |

### What changed

| ID | Requirement | P |
| --- | --- | --- |
| FR6 | Diff against the last snapshot: buys and sells, weight shifts, price moves past a threshold you set, and new filings or earnings since the last review. | P0 |
| FR7 | A "needs a look" list: holdings with reported earnings, upcoming earnings (once FR24 has a source), an 8-K, a move past the FR6 threshold, a passed re-check date, never reviewed, last reviewed more than a set age ago (default 90 days), or a structured trigger from the journal (a price or weight level you set). Free-text "what would change my mind" lines are judged by agents in FR12, not here. Everything else stays collapsed. A "review anyway" action works on any holding. | P0 |

### Research briefs

| ID | Requirement | P |
| --- | --- | --- |
| FR31 | Research digest: you drop broker research PDFs (Merrill's BofA, CFRA or Morningstar reports, Schwab ratings) into `research/`. For each one, the agent writes five lines: rating, price objective, what changed since the last report, the main risk, and what would change the analyst's view. One digest page covers all new PDFs since the last session. A PDF counts as new by its content hash, so a renamed or re-downloaded report isn't processed twice. Citations point to the page. | P0 |
| FR8 | A Markdown brief per holding: what the company does, the latest quarter, guidance, key risks and your thesis, with every source linked. It starts from the FR31 digests, then checks them against SEC filings and web search. | P0 |
| FR9 | Briefs update in place, with a short dated "What's new" list at the top. No full rewrite each time; git keeps the full history. | P0 |
| FR10 | Pull earnings call transcripts from company IR pages when they're posted. | P1 |

### Agents

| ID | Requirement | P |
| --- | --- | --- |
| FR11 | Chat with Codex, Claude or Agy (tabs, as in proseview, on your own subscriptions) about one holding or the whole portfolio, with holdings, briefs and journal as context, the same way proseview gives the book as context. | P0 |
| FR12 | One review command on the "needs a look" holdings. Bull, bear and risk each write on their own, without seeing the others, and you choose which agent runs each one (for example Claude as bull, Codex as bear, Agy as risk), to fixed headings with sources. All three start from the same fact pack: holdings, lots, gains and holding periods (FR16), IRA vs. taxable (FR18), the brief, digests, your journal including each "what would change my mind" line, and your investment policy (FR34). They may search the web, but anything from outside the pack is cited and marked as such. A final pass ends with shared conclusions, disagreements (factual discrepancies split from judgment calls), missing evidence, and decisions with a reason, including for holds. Output goes to `review-YYYY-MM-DD.md` and ends with the decisions you need to make. | P0 |
| FR13 | Every number or claim an agent makes links to its source. Anything unsourced is marked as such by the agent. Each claim is labeled as a reported fact, an analyst opinion or the agent's own inference. The synthesis pass checks sources; there is no automatic scanning of text for numbers. | P0 |
| FR34 | Investment policy: a short editable `policy.md` with your horizon, cash needs, target allocation, position limits and loss tolerance. Every review reads it. | P0 |
| FR35 | Provenance: each review and journal entry starts with the snapshot it used, the brief's version (git commit, or a saved revision or content hash when data is outside git), source dates, and the agent and model that ran. | P0 |
| FR14 | Group chat, on demand only: you pull two agents into a thread to argue one specific disagreement. No open-ended agent-to-agent chat. | P2 |

### Portfolio checks (counts, no judgment)

| ID | Requirement | P |
| --- | --- | --- |
| FR15 | Concentration across all accounts, shown two ways: all holdings, and single stocks only. Cash and money market are left out. ETFs are their own bucket (look-through to their holdings is P2). Sector exposure covers single stocks, using the SIC industry code from SEC EDGAR. A stock with no code shows as "unclassified", never a guess. | P0 |
| FR16 | Taxable-account tax view: unrealized gain or loss per lot, short- vs long-term, and days until each lot turns long-term. | P0 |
| FR17 | Wash-sale warning across every account, IRA included: a loss sale and a buy of the same ticker within 30 days before or after, counting dividend reinvestments. Exact ticker only. Whether two different tickers are "substantially identical" is a judgment, so an agent may add it as a note. A recent loss sale shows "window open until <date>", not clear. "No match in the available history" is shown as such, separate from a complete check. | P0 |
| FR18 | Show which holdings sit in the IRA and which in taxable, so placement is visible when you decide. | P0 |

### Decisions

| ID | Requirement | P |
| --- | --- | --- |
| FR19 | Decision journal per holding: date, action (hold, trim, add, sell, watch), reason, what would change your mind, and a re-check date. Optional structured triggers (price above or below a level, weight above a level) feed FR7. Each entry records the holding's price and SPY's level at that moment. An explicit hold (reviewed and reaffirmed) is kept apart from holdings that stayed collapsed and were never reviewed. Each entry has an "acted: yes/no" field. | P0 |
| FR36 | Proposed trade and fill: optional quantity, account and target weight on a decision, later linked to the actual transactions. This is the extension point for research, proposal, approval, execution and reconciliation; no autotrading is designed now. | P1 |
| FR20 | Each review puts past decisions next to what happened since. | P0 |
| FR21 | Watchlist and research on any ticker: the same briefs and reviews for tickers you don't own. | P0 |
| FR37 | Investigations: compare alternatives side by side and save a thesis before buying. | P1 |

### Backtesting

These answer "what happened last time", not "what to buy". The agent finds the dates, code does the math, and every result shows its sample size.

| ID | Requirement | P |
| --- | --- | --- |
| FR27 | Event study: you describe a news event ("Fed surprise hike", "oil spikes 10% in a week", "this company misses earnings"). The agent finds past dates for it with sources, and you confirm the list. Code then shows how each holding and SPY moved 1, 5 and 20 trading days later, as a median and a range. | P1 |
| FR28 | Event study guards: entry is the first regular-session open after the news timestamp (news before 9:30 ET uses that morning's open; intraday and after-hours news use the next day's open). Overlapping return windows are flagged, and the count of non-overlapping episodes is shown next to the total. Under 10 past events gets a "too few to trust" label. Dates the agent couldn't source are left out. | P1 |
| FR29 | Decision scorecard: each explicit journal decision marked acted (plus holds) scored against SPY and against doing nothing, at 3, 6 and 12 months, from the decision date recorded in FR19, using total return (dividends and splits included). Decisions not acted on are listed separately, not scored as trades. | P1 |
| FR30 | Portfolio what-if: how today's holdings would have done in a past period (such as 2022), as is or with a cap on the largest position, on total return and next to SPY. It's labeled with its survivorship bias: it tests today's holdings backward. | P2 |
| FR32 | Signals and alerts: an agent's view on price direction or a setup for a holding or watchlist ticker, with its reasoning and sources, plus alerts on intraday moves past a level you set. Each signal is logged and later scored, the same way as FR29. | P2 |

Reuse the event CSV and lookahead-safe timing from the Iran-news experiment in `~/github/lumibot`. Daily prices from the free sources below are enough. lumibot itself is only needed if a test grows into a full strategy.

### Access and UI

| ID | Requirement | P |
| --- | --- | --- |
| FR22 | Runs locally. All data lives in one folder of Markdown and CSV, with git as the backup. | P0 |
| FR23 | Phone access through proseview's remote mode over Tailscale: read briefs and reviews, add journal notes, chat. Imports and browser-assisted broker actions stay desktop-only. | P1 |
| FR24 | Upcoming earnings dates and reminders, from a paid source or an agent step you confirm. | P1 |
| FR25 | Charts: price against cost basis per holding, plus allocation by account and sector. | P1 |
| FR26 | TradingView embed and summaries of X accounts you pick. | P2 |
| FR33 | Quick-hide privacy screen, reused from proseview if it comes for free. | P2 |

## Data sources

Everything in P0 runs on free data. The only paid option worth trying is a Morningstar month, and your brokers' free research covers much of the same ground. Prices checked Nov 2026.

| Data | Source | Cost | Reliability | Feeds |
| --- | --- | --- | --- | --- |
| Positions, lots, transactions | Broker CSV exports | Free | Exact, but you export by hand | FR1–3, FR16–17 |
| Positions (Schwab) | Schwab Trader API, read-only | Free | Official. OAuth login to redo about weekly | FR4 |
| End-of-day prices | Schwab API, or [FMP](https://site.financialmodelingprep.com/api/pricing-md) free tier (250 calls/day) | Free | Good. yfinance works but is unofficial and breaks | FR6, FR25 |
| Filings, financials | SEC EDGAR | Free | Official, the most reliable source here. Only after the fact | FR6, FR8, FR15 (SIC codes) |
| Upcoming earnings dates | FMP paid tier ([its free tier limits the calendar](https://site.financialmodelingprep.com/pricing-plans)), or an agent step you confirm | Paid, or free with your check | Good. Dates can move | FR24 (P1) |
| Analyst research | Schwab and Merrill client research PDFs | Free with your accounts | High. You download them | FR31, FR8 |
| Transcripts | Company IR pages | Free | Patchy. FMP has them only on its ~$99/month plan | FR10 |
| News | Claude and Codex web search | Already paid | Fine. Needs source links | FR8, FR13 |
| Fair value, moat | [Morningstar Investor](https://www.wallstreetsurvivor.com/morningstar-subscription-cost/) | $34.95/month or $249/year, 7-day trial | Good fit for holders. Check whether Merrill already includes Morningstar reports | Optional |
| Quant ratings, articles | [Seeking Alpha Premium](https://about.seekingalpha.com/premium-subscription-price-update) | $299/year, no trial | Articles vary. Leans toward trading | Skip |
| Stock picks | Motley Fool | Paid | Newsletter for new picks, not for judging what you own | Skip |
| X/Twitter | X API | Paid and pricey | Low signal for a holder | FR26 only |

## Reuse and decisions

Most of the UI already exists in proseview. The new work is import, the checks and the review workflow.

- **From proseview:** the Markdown viewer and editor, agent chat with Claude, Codex and Agy plus context, agent skills, the change card, remote mode, and git history.
- **From `~/github/trading`:** only the Merrill CSV column layout and the concentration math, as reference. Don't copy `portfolio_reader.py`: it guesses on malformed rows (majority column count), parses PDFs with regex, and fills in missing values. Write one strict parser per broker, keyed on exact headers. Leave out CrewAI, the OpenAI key and `recommendation_engine.py`.
- **From FinRobot:** use its research reports as a checklist for what a brief covers. No code.
- **From `~/github/arifin`:** not used (different stack, OpenAI and FMP keys, RAG). Its `docs/initial_plan.md` principles match this PRD: help decide when doing nothing is right, flag concentration creep and overtrading.
- **Privacy:** holdings, journal, exports and research PDFs are sensitive. Keep them in a git-crypt folder (as in `my-work`) or outside git. Accepted risk: data passed to the Claude, Codex and Agy CLIs also lands in their local session histories on your Mac.

**Decisions (from the PRD review, Nov 27, 2026)**

- Separate app, not a proseview mode. For the weekend version, just open the folder in proseview. If it grows, reuse proseview's building blocks (agent tabs, remote access, Markdown review).
- Merrill and Schwab only for P0. Every later broker (FR5) states whether its exports include lots and transactions, so the app knows which checks (FR16, FR17) work for that account.
- Reviews run on demand for P0. Once data pulls are automatic (FR4, filings, prices), a scheduled non-agent refresh can update the "needs a look" list. Agent reviews stay user-triggered.
- Group chat (FR14) stays P2, or gets dropped if the independent passes are enough.
