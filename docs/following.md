# Following: insider, fund and Congress trades as an idea feed

Nov 28, 2026 · Ari · Status: implemented; methodology and limits are in disclosed-activity.md. Implemented foundations are recorded in [implementation-status.md](implementation-status.md).

## What it is

See what people with an information edge have been buying and selling (company insiders, large funds, members of Congress), next to your own holdings, so you can spot ideas and risks early. A disclosed trade is a **lead to research, not an order to copy**. It feeds your watchlist, briefs and reviews, and you decide as usual.

**Why not "copy trading":** every source is delayed (2 business days for insiders, up to 45 days for Congress and funds). Congress reports dollar ranges, not share counts, and spouses' and advisers' trades are mixed in. A copy button would act on stale, approximate data and break PRD Rule 5 (you confirm anything that moves money). The UI never offers "Copy trade".

## Principles

1. **Plain English first.** Every item reads like a sentence a friend would say: "3 Nvidia executives bought $4.2M of stock in the past 2 weeks." Codes, forms and accession numbers sit behind **Details**.
2. **Lag is always visible.** Every item shows when the trade happened and when it was disclosed: "Traded Jun 20 · disclosed Jul 3 (13 days later)".
3. **Relevant before complete.** By default, show only activity in tickers you hold or watch, plus people or funds you follow. Everything else is opt-in.
4. **Signal over noise.** Open-market buys and sells are shown by default. Option exercises, tax withholding, gifts and pre-planned (10b5-1) sales are collapsed with a count ("+12 routine transactions").
5. **One click to act, never to trade.** Actions are **Watch**, **Start brief**, **Add to review** and **Dismiss**.
6. **Same rules as the rest of Holdview.** Exact parsing of structured sources only. Anything that needs judgment or PDF reading goes through an agent step you confirm, with the original filing one click away.

## Sources

| Source | What you get | Lag | Format | Cost | Phase |
| --- | --- | --- | --- | --- | --- |
| **Company insiders** (SEC Form 4) | Officer/director/10% owner trades: exact shares, price, transaction code, 10b5-1 flag | ≤ 2 business days | Structured XML on EDGAR | Free (uses the existing SEC contact) | 1 |
| **Large funds** (SEC 13F) | Quarter-end long positions of managers over $100M (e.g. Berkshire) | Up to 45 days after quarter end | Structured XML information table | Free | 2 |
| **Congress** (STOCK Act periodic transaction reports) | Member/spouse trades, dollar **ranges**, owner | Up to 45 days after the trade | House: filing index (XML) with transaction details in PDFs. Senate: eFD web pages behind a terms page | Free official sources; optional paid third-party API | 3 |

Implementation notes:
- **Form 4:** `market.refresh_filings()` already downloads each ticker's SEC submissions list and currently keeps only 10-Q/10-K/8-K/20-F/6-K. Form `4` entries are in the same list. Fetch the raw XML from the filing folder (the listed `primaryDocument` is often an XSL-rendered path) and parse `nonDerivativeTable` strictly. Transaction codes: `P` open-market buy, `S` open-market sale (shown); `M`, `F`, `A`, `G` and the rest are routine (collapsed). Use the `aff10b5One` flag where present.
- **13F:** a manager is followed by CIK. Diff the latest information table against the previous quarter to get new / added / trimmed / exited positions. Match to tickers via CUSIP. An unmatched CUSIP is shown as such, never guessed.
- **Congress:** no regex over PDFs (Rule 1). Two acceptable paths: (a) **agent-assisted import**: an agent reads a selected filing and proposes rows (member, owner, ticker, type, date, range); you confirm them in a checklist, and each row links to the original filing (the same pattern as event-study dates); or (b) an **optional third-party API key** (like Tiingo/FMP today), labeled as a third-party source, with the official filing linked when the provider gives it. The Senate site requires accepting its terms in a browser; Holdview never accepts terms for you.

## UX

### Home: one compact card
**Following · 4 new since your last session**
- "Nvidia: 3 insiders bought $4.2M (open market) · you hold 47 shares"
- "Berkshire added to OXY (Q3 13F, filed Nov 14)"
- "Rep. X sold $15K–$50K of MSFT · traded Oct 2, disclosed Nov 10"

Each line opens the item. A **See all** link goes to the Following page. If nothing is new, the card collapses to one line: "Following: nothing new."

### Needs a look: only strong signals
A trigger appears in the queue only for **held** tickers and only for strong signals (defaults, editable in Settings):
- Cluster buy: 2+ distinct insiders with open-market buys within 30 days.
- A single insider open-market buy ≥ $250K.
- A followed fund exited, or cut a position by ≥ 50%.

The badge reads "Insider buying" / "Fund exited". Congress trades never trigger the queue by default (too delayed and approximate). They show on Home and the ticker page.

### Ticker workspace: "Who's trading this" strip
A slim strip under the price header on Review, Brief and Chart:
"Insiders: 3 buys, 0 sells (90 days) · Funds you follow: 1 added, 1 trimmed (last quarter) · Congress: 2 sales"
Clicking it expands a table (who, role, buy/sell, shares or range, price, traded, disclosed, link). On **Chart**, open-market insider buys and sells appear as small markers on their trade dates (toggle in the overlay menu, off by default).

These facts go into the review fact pack as sourced items labeled *[Fact] disclosed filing*, so bull/bear/risk can cite them.

### Following page (under Research)
Three tabs: **Insiders · Funds · Congress**.
- **Feed:** newest first, filters for *My tickers* (default) / *Watchlist* / *Everyone I follow*, and buy/sell.
- **People & funds you follow:** add by name search (funds by name → CIK; members by name), remove with one click. A short starter list is offered on first open, never auto-followed.
- **Overlap:** "Berkshire's top 10 vs. your portfolio": shared tickers and their weight in each. Plain table, no score.

### Item card (all sources)
```
[BUY] Jensen Huang · CEO · NVIDIA (NVDA)
Bought 10,000 shares at $150.10 ($1.50M) · open market
Traded Nov 20 · disclosed Nov 21 (1 day later)
You hold 47 NVDA · Watching: no
[ Watch ] [ Start brief ] [ Add to review ] [ Dismiss ]      Details ▸
```
(Example values are illustrative.) Details shows the form, accession number, transaction code, 10b5-1 flag, footnotes and a link to the original filing.

### Settings (one section, defaults in bold)
- Sources on: **Insiders** · Funds · Congress
- Scope: **Held + watchlist** · Everyone I follow
- Queue triggers: cluster buy (**on**, 2 insiders / 30 days), large buy (**on**, $250K), fund exit (**on**)
- Collapse routine transactions: **on**

### Refresh
The proposed refresh integrates with the existing **Refresh all** action. There's no background polling and no push notifications. Results are cached under `data/following/`. A failed source keeps its last results and shows "Insiders: last updated Nov 21 (SEC unavailable)".

## Later: score the people you follow
For each followed person or fund, show how their disclosed buys did **from the disclosure date** (the earliest you could have acted), vs. SPY at 1/3/6 months, with sample size and a "too few to trust" label under 10. Use the same machinery as the decision scorecard. Scoring from the trade date would overstate what copying could have earned, so it isn't offered.

## Privacy
Requests go only to SEC EDGAR (with your existing SEC contact header) or to an optional provider you configure. No holdings or personal data are ever sent to a source. "Following" lists live in `data/following/`, not in git.

## Acceptance checklist
- [x] Phase 1: Form 4 for held + watchlist tickers parsed from XML. Open-market P/S shown, routine codes collapsed, 10b5-1 flagged. Trade and disclosure dates on every item.
- [x] Home card, ticker strip, Needs-a-look triggers (cluster buy / large buy) with editable thresholds. Chart markers off by default.
- [x] Insider facts appear in the review fact pack as sourced facts.
- [x] Phase 2: follow a fund by name; quarter-over-quarter 13F diff; unmatched CUSIPs shown as such; overlap table.
- [x] Phase 3: Congress via agent-assisted confirm step (and optional API key). Ranges shown as ranges, owner shown (self/spouse/dependent), original filing linked.
- [x] No "copy" action anywhere. Tests use synthetic Form 4 / 13F fixtures.
