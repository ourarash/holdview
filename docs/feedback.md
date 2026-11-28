# Holdview — Actionable Product, Practicality & UX Feedback

Nov 28, 2026 · Compiled from live UI inspection, real Merrill Edge CSV testing (`Holdings_11272026.csv`), and code review. Every item below reflects the **current** state of the codebase (previously resolved backend fixes such as `positions_baseline`, `agy` web gating, and IPv6 host checks are omitted).

---

## Priority 1: Make Real-World Weekly Use Practical

### 1. Flexible 3-Tier CSV Import Pipeline + 2–3 Step Import Wizard
**Why this matters:** Right now `holdview/imports.py` only auto-imports Holdview's synthetic template and throws `"Unknown CSV format. This needs an explicit column mapping or the Holdview template."` on real broker exports, while `holdview/static/app.js` dumps an intimidating 11-field mapping modal. Even filling out the form manually cannot import a real Merrill Edge export today.

**Observed quirks in a real Merrill Edge Holdings export (`Holdings_11272026.csv`, 43 lines, 16 columns):**
- **Exact headers:** `COB Date`, `Security #`, `Symbol`, `CUSIP #`, `Security Description`, `Account Nickname`, `Account Registration`, `Account #`, `Quantity`, `Price ($)`, `Value ($)`, `Unrealized Gain/Loss ($)`, `Unrealized Gain/Loss (%)`, `Cumulative Investment Return ($)`, `Cumulative Investment Return (%)`, `Accrued Interest ($)` (clean CSV: 0 preamble rows, 0 footer rows).
- **Date format:** `MM/DD/YYYY` (`11/27/2026`), not `YYYY-MM-DD`.
- **No `Cost Basis` column:** Must compute `cost_basis = Value ($) - Unrealized Gain/Loss ($)` when gain/loss is numeric, and leave unavailable when `--`.
- **`"--"` placeholder:** Used for empty numeric cells (e.g., `Unrealized Gain/Loss ($)` on cash sweep) and missing `Symbol` cells.
- **Two legitimate `Symbol == "--"` rows:**
  - `ML DIRECT DEPOSIT PROGRM` → cash sweep (`asset_type: cash`, synthetic symbol e.g. `ML-CASH`).
  - `FISKER INC` → delisted equity with a valid `CUSIP #` / `Security #` (should be retained under its CUSIP/security ID and flagged as delisted/no active ticker, not crash the whole import).
- **Registration vocabulary:** `Account Registration` is `"CMA-Edge"` (taxable), not literal `"taxable"` / `"IRA"`.
- **Mixed asset types with no `Asset Type` column:** One file mixes single stocks (`AMD`, `AAPL`, …), ETFs (`VOO`, `VUG`, `XLE`, `GUSH`), cash sweep, and delisted equities. A single file-level `asset_type` dropdown misclassifies ETFs and cash.
- **Transactions note:** Real Merrill/Schwab activity CSVs typically omit a `transaction_id` column, yet `imports.py` hard-fails without one. Support an explicit deterministic key rule per broker recipe (while still flagging ambiguous identical same-day rows transparently).

**Target architecture (preserves Rule 1 — exact `Decimal` math, zero silent guessing):**
1. **Tier 1 — Exact built-in & saved recipes (0 agent calls, instant):**
   - Hash the CSV header row and match against built-in broker recipes (start with exact **Merrill Edge Holdings** above, plus Holdview templates) and saved user recipes in `data/import-recipes/`.
   - Store user-confirmed per-ticker classifications (`stock` vs. `etf` vs. `fund` vs. `cash`) in `data/asset-types.csv` so you only confirm newly seen tickers once.
2. **Tier 2 — Local-Agent Recipe Drafter (only when headers are new or changed):**
   - Uses Holdview's existing local **Codex / Claude / Agy** `Runner` (`holdview/agents.py`, read-only, `web=False`, zero external API keys).
   - **Hard rule:** The agent **never** transcribes or parses holdings rows/balances. Send **only the header row + 3–5 sample rows** (numeric values may be masked) and ask the agent to return a declarative JSON import recipe (`broker`, `kind`, `skip_rows`, `footer_rule`, `columns`, `date_format`, `null_tokens`, `registration_map`, `cost_basis_rule`, `cash_patterns`, `delisted_id_column`, and suggested `asset_types` for new tickers).
3. **Tier 3 — Deterministic Dry-Run + Preview + Confirm & Save:**
   - Plain Python executes the JSON recipe over all rows with `Decimal` arithmetic, checks invariants (every row accounted for, `shares * price` reconciles with `Value ($)` within rounding, special rows highlighted), and shows a clean preview table.
   - Clicking **Confirm & Save Recipe** imports the data and saves the recipe keyed by the exact header fingerprint so future exports run in Tier 1 with zero agent calls.

**Target UI — Replace the 11-field modal (`app.js:390`) with a 2–3 step Import Wizard:**
- **Step 1 — Drop files:** One clean drag-and-drop zone accepting `.csv` **or** `.pdf`.
  - PDFs finish in 1 click (optional report date).
  - Known/saved CSVs skip Step 2 and go straight to Step 3.
- **Step 2 — Format setup (only for unrecognized CSVs):**
  - Primary CTA: **"Detect format with Codex / Claude / Agy"** (runs Tier 2).
  - Secondary option: **"Map columns manually"** — **conditionally** show only fields relevant to the chosen `kind` (never show `coverage_start`/`coverage_end` for `positions`, never show `asset_type` for `transactions`, never show `ticker` for non-price files).
- **Step 3 — Preview & Confirm:** Summary counts (account, registration, as-of date, total value, row count), flagged special rows (cash sweep / delisted CUSIP), quick stock-vs-ETF toggles for newly seen tickers, and **Confirm & Import** (+ *"Save recipe"* checked by default).

---

### 2. One-Click "Refresh All Portfolio Data"
**Why this matters:** Currently prices (`Refresh prices`) and SEC filings/sectors (`Refresh SEC filings`) must be triggered one ticker at a time, and `SPY` must be refreshed manually for scorecards and event studies.
- Add a backend endpoint (e.g., `POST /api/refresh-all`) and a single button on **Home / Portfolio** that refreshes:
  1. Cached daily prices for all held + watchlist tickers **plus `SPY`** (using the workspace's configured price provider).
  2. SEC EDGAR filings + SIC sector mapping for all single stocks.
- Report a concise per-ticker status summary (updated / skipped / provider error without wiping cached data).
- Remove per-ticker plumbing buttons like **`Refresh SEC filings`** from the primary Ticker Workspace header bar (move manual per-ticker refresh into a secondary/overflow action or inside the Filings/Chart section).

---

### 3. Add Sector Cap Check to Pre-Trade Calculator
- `holdview/portfolio.py:pretrade()` currently checks `position_cap_pct` (% of total portfolio) but omits `stock_sector_cap_pct` (% of single stocks) and secondary `% of single stocks`.
- Return before/after `% of single stocks` and before/after sector weight vs. `stock_sector_cap_pct` so proposed trades check **both** policy caps from `AGENTS.md`.

### 4. Per-Account Portfolio Separation & Fix `Taxable` / `IRA` Slice Bug
**Current bug (`holdview/static/workspace-views.js:66-78`):** Filtering Portfolio by `Taxable` or `IRA` matches `h.accounts.some(...)` but still displays the **merged cross-account shares, value, and gain** (e.g., clicking `IRA` on a ticker held in both Schwab Taxable and Merrill IRA still shows the combined total instead of the IRA slice). There is also no way to view or filter individual accounts.
- **View toggle on Portfolio:** `Merged (by ticker)` vs. **`By account`** — renders separate cards per imported broker account (e.g., *Merrill · CMA-Edge*, *Schwab · Personal taxable*, *Merrill · Rollover IRA*) with account subtotal, account type, as-of date, and exact per-account shares, value, unrealized gain, `% of account`, and `% of total portfolio` (all data is already returned in `h.accounts` and `portfolio.snapshot.accounts`).
- **Account selector & accurate filtering:** Allow filtering to any individual account (plus `All`, `Taxable`, `IRA`) and recompute displayed shares, value, gain, and weights strictly from the matching account rows.

---

## Priority 2: Eliminate Scary Forms & Fix Workflow Friction

Currently `holdview/static/app.js` uses **15 modal dialogs**, many exposing 8–12 fields at equal visual weight. Use **three targeted patterns** instead of a giant modal for everything:

### 5. "1-Click Defaults + `▸ Customize`" for Agent Workflows (Replaces `app.js:321`)
Follow Proseview's Scene Review pattern—90% of runs should take 1 click:
- **Run Review:** Show one compact summary line (`Bull: Claude · Bear: Codex · Risk: Agy`) + `[ ] Web research` + **`Run review`**. Collapse per-role agent dropdowns, model IDs, and reasoning effort behind **`▸ Customize reviewers & models`** (remembering last-used settings).
- **New / Update Brief:** Show **just 1 input** (`Ticker`, pre-filled when inside a holding) + `[ ] Web research` + **`Run brief`**. Collapse agent, model, effort, focus prompt, and PDF attachments behind **`▸ Options`**.
- **Digest PDFs:** No modal—keep inline checkboxes beside undigested PDFs on **Research** + **`Digest selected`**.

### 6. Inline Decision Flow & Keep Users in the Review Queue (Replaces `app.js:534` & fixes `app.js:565`)
- Add a compact inline decision strip right below the Review Decision Summary:
  - 5 action pills (**Hold · Trim · Add · Sell · Watch**) → reveals just **`Reason`** and **`What would change my mind`** (with `Re-check` defaulted to `+90 days` and optional price/weight trigger collapsed under `▸ Optional trigger`).
- **Fix navigation dead-end (`app.js:565`):** Confirming a decision currently calls `navigate("journal")`, kicking the user out of the holding and out of their weekly review queue. Instead, stay in place, mark the holding `Decided ✓`, and show **`Saved ✓ · Next open holding →`**.

### 7. Inline Progressive Pre-Trade Simulator (`app.js:615`) & Non-Modal Scorecard (`app.js:1642`)
- **Pre-Trade Check:** Make it a compact 4-input live bar (`Buy/Sell`, `Account`, `Shares`, `Price`) that updates Before → After cards live. Only reveal the tax-lot selector when `action == sell` in a **taxable** account.
- **Decision Scorecard:** Move out of a modal into an **`Entries | Scorecard`** sub-tab on the **Journal** view.

### 8. Replace Raw NDJSON Textarea in Event Study (`app.js:1369`)
- Currently asks users to hand-type JSON lines (`{"timestamp":"...","source":"https://..."}`) into a textarea.
- Convert into a 3-step wizard:
  1. **Describe event** in plain text (optionally let a local agent propose sourced past timestamps).
  2. **Confirm & edit checklist** using structured `Date / Time` + `Source URL` inputs and checkboxes (zero raw JSON).
  3. **Results table** (1 / 5 / 20-day median & range, sample size, overlap count, `<10` warning).

---

## Priority 3: Visual Hierarchy & Live UI Bug Fixes

### 9. Render Reviews as Structured Decision Cards (Instead of One Monochrome Markdown Wall)
Currently `holdview/static/app.js:351` dumps the entire review (synthesis + calculated proposal + Bull + Bear + Risk) as one long vertical Markdown block. Match the scannability of `docs/mock.html`:
- **Top Decision Summary card:** Distinct visual containers for **Shared conclusions**, **Disagreements** (factual vs. judgment), and **Missing evidence**, with honest trust badge (`Sources attached · inspect originals`).
- **Code-Verified Proposal card:** High-contrast Before → After metric strip (`% of total` vs. cap, `% of single stocks`, sector cap, tax/lots, wash-sale status) + 1-click `Adjust in Pre-trade check` / inline `Log decision`.
- **Independent Bull / Bear / Risk passes underneath:** 3 side-by-side color-accented columns (green / red / amber top borders) on desktop, stacking cleanly on smaller viewports.
- **Styled claim pills & PDF page links:** Render `[Fact]`, `[Analyst opinion]`, `[Inference]` as distinct inline pills, and ensure `research/file.pdf#page=N` links jump directly into the in-app PDF.js viewer at page `N`.

### 10. Fix Specific Layout Glitches Seen in the Live App
- **Top banner `DEMO · synthetic data` badge overflow:** In `index.html` / `app.css`, the yellow `DEMO` badge currently breaks out and floats above the top border of `.app-header`. Keep it cleanly aligned inline inside `.brand-row`.
- **Home clutter:** Consolidate competing entry points (`+ Start`, 4 workflow cards, `Import`, `Review next`, sidebar `+`) so the weekly flow reads cleanly: *Import/Refresh → Snapshot & Freshness → Needs a look queue*.
- **Research tab empty-state sprawl:** Replace the 4 vertically stacked mostly-empty boxes (`Research library`, `Briefs`, `Digests`, `Investigations`) with compact sub-tabs (`Reports & Digests | Briefs | Investigations | Policy`).
- **Chart tab polish:**
  - Vertically align the chart toolbar (use compact inline labels rather than stacked labels floating above `Price source` and `Indicator pane`).
  - Default `Indicator pane` to `RSI (14)` (or persist last choice) instead of `None`.
  - Add a computed **Technical Facts strip** below the chart (`Last Close`, `vs. SMA 50`, `vs. SMA 200`, `RSI 14`, `MACD`, `vs. 52w High`).
  - Fix the demo price mismatch where the Ticker Workspace header shows `$148.00` on the Review tab and `$147.21` on the Chart tab (have `demo.py`'s synthetic price series end on each holding's exact snapshot price, and distinguish `Snapshot price` vs. `Latest bar` when they genuinely differ).

---

## Verification Checklist for Implementation
- [ ] Dropping a real 16-column Merrill Edge Holdings CSV (`MM/DD/YYYY`, `CMA-Edge`, `--` placeholders, `ML DIRECT DEPOSIT PROGRM`, delisted CUSIP row, mixed stocks/ETFs) imports cleanly in ≤2 clicks with zero column mapping and exact `Decimal` cost basis.
- [ ] Dropping an unrecognized/modified CSV invokes the local-agent recipe drafter (exercised with the mock CLI transport in tests), dry-runs deterministically, previews totals/special rows, saves the recipe to `data/import-recipes/`, and re-imports future matching files with zero agent calls.
- [ ] `POST /api/refresh-all` updates prices (including `SPY`) and SEC filings/sectors across all holdings/watchlist in one action.
- [ ] `pretrade()` checks both `position_cap_pct` and `stock_sector_cap_pct`.
- [x] Portfolio supports **Merged** vs. **By account** grouping and individual account filtering, and filtering by `Taxable` / `IRA` / specific account shows exact per-account shares, value, and gain (not merged cross-account totals).
- [ ] Confirming a journal decision from a holding review keeps the user in the review queue with a **"Next open holding"** button.
- [ ] Review view renders Decision Summary + Before/After Proposal + 3-column Bull/Bear/Risk cards + styled claim pills.
- [ ] `DEMO` badge sits cleanly inline in the top header; Chart toolbar is aligned and shows the Technical Facts strip; Event Study requires no raw JSON input.
- [ ] All unit/HTTP tests (`pytest -q`) and Chromium browser E2E tests (`pytest -m e2e_browser`) pass, with new tests covering Merrill import, agent recipe drafting/saving, batch refresh, and inline decision/queue navigation.

---

## Addendum: Practicality Review (Nov 28, 2026)

Added after reading the PRD against the current implementation and workspace state.

### Corrections to items above
- **Item 3 is already implemented.** `portfolio.py:pretrade()` returns before/after sector weight against `stock_sector_cap_pct` with warnings. Remove it from the backlog.
- **Item 10's Technical Facts strip** is listed as done in `implementation-status.md`. Verify before rebuilding it.
- **Item 1, Merrill details are superseded by item 11.** In particular, do not compute `cost_basis = Value − Unrealized Gain/Loss`; take cost basis from the tax-lots export. Transactions use the deterministic key in item 11, not a per-broker guess.
- **Item 1, Tier 2 (agent recipe drafter): defer.** A strict, header-keyed Merrill Holdings parser covers the only broker in use today without putting agent judgment into import (Rule 1). Revisit when a second unknown format actually appears.

### Gate 0 (above Priority 1): Pass the weekend test with real data
The PRD's weekend acceptance test (one broker, one account: import → diff → one sourced review → one confirmed journal entry) has not been run. The real workspace `data/` currently has 0 positions, 0 snapshots, 0 briefs, 0 reviews and 0 journal entries; the policy is unfilled. Freeze new feature work until one real weekly session completes end to end, then fix whatever that session exposes first.

### 11. Real Merrill export pack: four strict parsers (validated against real files, Nov 28)
The real exports are now in the private workspace at `data/exports/` (git-ignored). Build one strict, header-keyed parser per file type below and test against these files locally; commit only synthetic fixtures that mirror the exact headers and quirks (never real account numbers or balances). All four are produced from Merrill's **Download/Export** page with "Spreadsheets and text" and both accounts selected.

| File (Merrill option) | Holdview kind | Rows in real set |
| --- | --- | --- |
| `Holdings_MMDDYYYY.csv` (Holdings, Close of business) | positions | 44 (42 taxable `CMA-Edge`, 2 `IRA-Edge`) |
| `UnrealizedGainLossTaxLots_MMDDYYYY.csv` (Security → **Tax lots only**) | lots | 92 |
| `SettledActivity_MMYYYY_MMYYYY.csv` (Activity; one file per quarter, named by start month) + `PendingAndSettledActivity_…csv` | transactions | 396 across 9 files, continuous 2024-11-29 → 2026-11-25 |
| `RealizedGainLossTaxLots*.csv` (Realized gain/loss, one file per tax year; saved as `RealizedGainLoss_YYYY.csv`) | realized lots (new kind) | 377 lots, 2019–2026 |

The Portfolio/Account Summary export (`ExportData_*.csv`) is a free-form balance report, not a table. Do not parse it; optionally use its account totals as a manual cross-check.

**Exact headers**
- Holdings (16): `COB Date, Security #, Symbol, CUSIP #, Security Description, Account Nickname, Account Registration, Account #, Quantity, Price ($), Value ($), Unrealized Gain/Loss ($), Unrealized Gain/Loss (%), Cumulative Investment Return ($), Cumulative Investment Return (%), Accrued Interest ($)`
- Tax lots (16): `COB Date, Security #, Symbol, CUSIP #, Security Description, Account Nickname, Account Registration, Account #, Acquisition Date, Quantity, Unit Cost ($), Cost Basis ($), Value ($), Unrealized Gain/Loss ($), Unrealized Gain/Loss (%), Short/Long`
- Activity (13): `Trade Date, Settlement Date, Pending/Settled, Account Nickname, Account Registration, Account #, Type, Description 1 , Description 2, Symbol/CUSIP #, Quantity, Price ($), Amount ($)` (note the trailing space in `Description 1 `)
- Realized (14 + trailing empty column): `Security, Security Description, Account Nickname, Account Registration, Account #, Acquisition Date, Liquidation Date, Quantity, Acquisition Price ($), Acquisition Cost ($), Liquidation Price ($), Liquidation Amount ($), Gain/Loss ($), Short/Long` (`Security` is Merrill's internal security number, not a ticker)

**Value vocabulary and quirks (all observed)**
- Files start with a UTF-8 BOM. Dates are `M/D/YYYY` without zero padding (`5/19/2025`).
- Numbers use thousands separators (`3,958`), negatives in parentheses (`(1,234.56)`), and `--` for "not available". `--` must become *unavailable*, never zero.
- `Account Registration`: `CMA-Edge` → taxable, `IRA-Edge` → IRA. Unknown values stop the import ("this needs a registration mapping for X").
- `Account Nickname` is always `--`; use `Account #` as the stable account ID and show the registration as the label.
- `Short/Long`: `(Long Term)`, `(Short Term)`, or `--` (money-market lot).
- Holdings rows with `Symbol` = `--`: the cash sweep (`ML DIRECT DEPOSIT PROGRM`, CUSIP `990156937`, price 1.00, gain `--`) → `asset_type: cash`; and a delisted stock (`FISKER INC`, CUSIP `33813J106`) → keep under its CUSIP, flag "no active ticker". `IIAXX` (`BANK OF AMERICA, NA RASP`) in the IRA is a money-market sweep → cash.
- Holdings has no cost-basis column. Take cost basis from the tax-lots file (sum of `Cost Basis ($)` per account+security). If the lots file is absent, cost basis is unavailable. Do not derive it as value minus gain.
- Activity `Description 1` values carry trailing spaces (`Purchase `, `Sale `). Observed `Type`/`Description 1` pairs: DividendAndInterest/Dividend, Foreign Dividend, Bank Interest, Miscellaneous Dividend; Other/Deposit, Withdrawal, Cash In Lieu of Shares, Depository Bank (ADR) Fee; SecurityTransactions/Purchase, Sale, Dividend, Exchange, Stock Dividend Due Bill. Map these explicitly. Any unmapped pair stops the import with the exact pair named.
- `Symbol/CUSIP #` holds a ticker or a CUSIP (cash sweep, a cash merger `Exchange`). Sell quantities are negative; purchase amounts are negative.
- 137 of the 396 activity rows are tiny cash-sweep `Deposit` rows. Keep them, but collapse them in the UI.
- **Splits are not visible as share credits in activity.** They appear as paired `Stock Dividend Due Bill` rows (+N then −N a day later, amount 0.00; seen for VUG, XLE, SOXX), and the post-split shares only show in holdings and lots. So **positions and lots are the source of truth for shares**. Activity cannot reconcile share counts, and must not be used to rebuild lots.
- **No transaction ID.** Key each activity row deterministically on (account #, trade date, settlement date, type, description 1 trimmed, symbol/CUSIP, quantity, price, amount) plus an occurrence index for exact duplicates. One exact duplicate exists in the real set (a Ford dividend on 3/3/2025). Keep both rows and flag them as "identical rows, verify". Quarterly files may abut or overlap; overlapping rows dedupe by that key.
- Realized-file rows with `Gain/Loss ($)` = `--` (17 lots, mostly 2019–2020, often wash-sale adjusted or same-price) are unavailable gains, not zero. Corporate-action liquidations show `Liquidation Price ($)` 0.00.

**Invariants to check on import (all hold on the real set)**
- For every account+security, the tax lots' `Quantity` sums exactly (Decimal) to Holdings `Quantity`. The only allowed exception is the cash sweep, which has no lots.
- The sum of Holdings `Value ($)` per account equals the account value on Merrill's summary, minus the margin balance (the real set differs by the separately reported private margin balance).
- Activity coverage is the union of file date ranges. A gap between consecutive files longer than the statement period is reported, not silently accepted.

**What this unlocks:** positions with real cost basis, short/long-term lots and days-to-long-term (FR22), lot-specific pre-trade math (FR38), wash-sale matching from realized losses plus activity purchases (FR23), trades in the diff (FR7) and decision fills (FR27).

### 12. First-run flow (empty workspace → first useful session)
The normal loop assumes a previous snapshot and a reviewed portfolio. On the first run neither exists: the diff is empty, and every holding is "never reviewed", so all ~44 land in Needs a look. At 3 passes + synthesis each that is ~176 agent turns, which nobody will run. Give the first run its own path:

1. **Setup:** confirm the imported accounts and their IRA/taxable types to begin. Investing preferences (`AGENTS.md`: horizon, cash needs, target allocation, loss tolerance) can be added later; unanswered preferences remain unknown and the affected policy judgments are unavailable. Position/sector review thresholds and the first-review count live under collapsed Options. Ask for SEC contact (`sec_user_agent`) when enabling filing refresh; missing contact disables SEC-dependent features, not other research.
2. **Baseline import:** import the Merrill pack (item 11). Save the first snapshot and label "What changed" as **Baseline, nothing to compare yet** instead of showing an empty diff.
3. **One portfolio overview instead of N reviews:** a single read-only agent turn over the whole fact pack (positions, lots, realized history, policy). It returns a short ranked list: concentration vs. caps, largest unrealized losers and winners, tax-loss candidates (long-term lots far below basis), short-term lots close to turning long-term, holdings that look off-policy, and holdings with missing data. Code verifies every number it cites (weights, gains, days to long-term). Save it as `reviews/overview-YYYY-MM-DD.md`.
4. **Pick a few:** you choose 3–5 holdings from the overview for full bull/bear/risk reviews (pre-checked: the overview's top items). Everything else goes into the backlog below.
5. **Never-reviewed backlog:** unreviewed holdings are worked through a few per session (setting: `first_review_per_session`, default 5), largest position first, and appear in Needs a look under their own "Not yet reviewed (n left)" group, separate from real triggers. A holding leaves the backlog when it gets a review or an explicit "Reviewed: no action" journal entry. `max_review_days` applies only after a holding's first review.

**First-session UX follow-up (implemented):**
- [x] Simplify setup before the real weekly-session test. Explain policy questions in everyday language with examples; make uncertainty explicit rather than forcing invented preferences. Missing preferences must remain unknown in agent output and disable the affected policy judgments.
- [x] Put position/sector caps and the default five reviews per session under collapsed **Options**. Label caps as configurable defaults, not confirmed personal preferences.
- [x] Ask for SEC contact when enabling filing refresh, with a short explanation of its purpose. Missing contact should disable SEC-dependent features rather than block unrelated research.
- [x] Show imported account labels/types for simple confirmation; make renaming optional. Do not present all policy, provider and session settings as one large required grid.

The weekly/regular session then runs as designed: import → diff vs. last snapshot → triggered holdings + this session's backlog slice → decide → journal.

### 13. Batch weekly review of the needs-a-look list
A review is 3 agent passes + synthesis, configured per holding in a modal. At ~40 positions that will not happen weekly. Make the weekly flow: **Refresh all → Needs a look (typically 3–5 tickers) → Review all flagged** in one click with remembered reviewers, running in the background while you read results as they land.

### 14. Price refreshes duplicate "immutable exports"
Every Yahoo refresh is stored in `data/exports/` as a new original export. Float noise in `adjusted_close` defeats the content-hash dedupe; the workspace already holds 4 copies of NVDA's 5-year history. Keep provider caches in `data/prices/cache/` only, and reserve `exports/` for user-supplied broker files.

### 15. Code health before more agent edits
- The repository has zero commits. Make an initial commit now so agent edits can be reviewed and reverted.
- `holdview/static/app.js` is 62 KB with 22 lines over 400 characters (minified-style one-liners). Split by view and format normally so humans and agents can maintain it.

### Suggested order
1. Initial commit + strict Merrill Holdings import (Gate 0).
2. Merrill holdings, tax-lots, activity and realized parsers per item 11 (replaces Tier 1 of item 1 for Merrill).
3. First-run flow (item 12): this is what the first real session runs on.
4. Refresh all + batch review + inline decisions (items 2, 5, 6, 13).
5. Items 14 and 4, then UI polish (items 7–10).

### Addendum verification checklist
- [x] The four real Merrill files in `data/exports/` import with zero column mapping. Results: 44 positions, 92 lots, 396 activity rows (1 flagged identical pair), 377 realized lots (17 with unavailable gain).
- [x] The lots-vs-holdings share reconciliation passes for every account+security except the cash sweep. A deliberately broken fixture stops with a "this needs X" message.
- [x] Unknown `Account Registration` values, unknown activity `Type`/`Description 1` pairs and unknown headers each stop the import with the exact value named.
- [x] Cost basis, gain and holding period on Portfolio and Lots & Tax come from the tax-lots file. `--` values render as unavailable.
- [x] Synthetic fixtures with the exact headers and quirks are committed under `tests/`. No real account numbers or balances are committed.
- [x] On an empty workspace: setup is required, the first import shows "Baseline", one portfolio overview runs instead of per-holding reviews, and unreviewed holdings drain at `first_review_per_session` per session.
- [ ] Price refreshes no longer write to `data/exports/` (item 14).


### Item 11 implementation notes
- Strict header dispatch covers all four native tables, including BOM and the
  realized file's empty trailing column. Preview validates the entire pack before
  import. The generic mapper remains a secondary path; agent recipe drafting is
  deferred as directed above.
- Locally imported and reconciled: 44 position rows, 92 open lots, 396 activity
  rows and 377 realized lots. One identical activity pair is retained and flagged;
  17 realized gains remain unavailable. No share/value reconciliation failures.
- Historical realized quantities can be signed; those source quantities are
  preserved and never used to reconstruct today's positions or lots.
- 302 historical realized rows have internal security IDs without an active
  symbol mapping in the current export pack. They remain stored; exact-ticker
  checks cannot resolve those rows. 41 active-position asset classifications are
  unavailable until a sourced or user-confirmed classification is supplied.
- Original broker account IDs and financial values remain only in ignored
  `data/`. Committed fixtures use invented `SYNTH-` accounts and amounts.

### Item 12 implementation notes
- Home requires only confirmation of imported accounts. Investing preferences,
  account renaming and review defaults are collapsed optional sections. Missing
  preferences stay unknown in saved reviews; overview policy-fit judgments are
  disabled until preferences are known. Account labels survive later imports; a
  new account requires confirmation again. SEC contact is requested on filing
  refresh, separately from setup; sector checks remain unavailable without it.
- The first snapshot is a baseline. Never-reviewed holdings have a separate,
  largest-first session slice (default five); watchlist research does not create
  a never-reviewed trigger. Reviews and explicit journal decisions drain the
  backlog without automatically refilling it within the same session.
- One overview turn sees all positions, lots and realized history. It returns
  ranked references to frozen calculated facts; code validates the references
  and renders every displayed figure. Arbitrary agent numbers are not saved
  as overview claims. The user chooses up to five full-review candidates.
- The real workspace's compact overview and per-ticker fact packs fit the
  context limit. Goals may be added later; owner confirmation of imported
  accounts and a real journal decision are never fabricated.
- Validation: 82 backend/HTTP tests and 25 Chromium browser tests passed. The
  browser suite covers empty setup → Merrill baseline → one overview → explicit
  session selection, optional goals, and filing-contact enable/cancel/retry.
  Item 14 and the real-data Gate 0 remain open.

### Account balances and categories (item 4)
- Home and Portfolio share an account selector: all accounts, taxable, IRA,
  or an individual account. Snapshot allocation and category balances follow
  that selection. By-account tables show account totals and both percentage
  bases; shares, values and reported gains are summed with Decimal in Python.
- Categories distinguish stocks, ETFs, funds, cash/money market and unresolved
  holdings. Missing values remain unavailable; incomplete category amounts are
  explicitly labeled as the known portion. Missing labels can be filled from
  Yahoo's exact instrumentType field; unknown/provider errors preserve data.
- Allocation bars and ticker legends open the holding workspace. Category cards
  open Portfolio with the selected category filter. Largest single stock stays
  unavailable when the relevant classification or value data is incomplete.
- The real account totals were manually checked against the supplied Merrill
  summary, including its separately reported margin balance. Holdings value is
  labeled as position value, not an account balance including liabilities.

### Real-session evidence fixes
- Reviews carry the requested focus into all three passes and synthesis, record
  it with the result, and include explicit PDF report dates in the frozen pack.
- Ticker-specific transaction/realized lists are labeled as filtered. The fact
  pack also reports full-workspace row counts, realized date coverage and
  unresolved symbols, so a ticker with no recent sale is not mistaken for an
  account with no recent tax history.
- Public PDFs with an empty open password are readable while preserving their
  original bytes. PDFs requiring an actual password still stop the import.
- Validation: 90 backend/HTTP tests passed; the preceding account-view change
  passed all 26 Chromium tests.

### Import preview wording
- A repeat-only selection now says Already imported and offers no import action;
  it does not display an empty file table or imply that holdings will be added.
- Identical source activity is labeled Possible duplicate activity and explicitly
  distinguished from importing the same file twice. Unclassified holdings use
  plain stock/fund-label wording with the category lookup action identified.
- Validation: 90 backend/HTTP and 26 Chromium tests passed, including a repeat
  native-pack preview that leaves snapshot count unchanged.

### Review progress visibility
- [x] Home lists recent research runs with a View progress / View run action.
  A run has a direct URL that survives page reloads while the server is running,
  with separate bull, bear, risk and summary stages and an Open saved result action.
- Validation: 90 backend/HTTP and 28 Chromium tests passed, including opening a
  running review directly, leaving it, reopening from Home and reloading the result.

### Review readability during the real session (item 9)
- [x] Replace the unbroken review with a takeaway, three reviewer cards and
  expandable evidence, disagreements and missing information. Use reading-width
  paragraphs, interface typography and claim labels. Keep the saved report intact.
- [x] PDF citations retain their page links. Saved-fact citations open the frozen
  evidence instead of pointing at a nonexistent heading in the review.
- The existing calculated trade check is still available when a review proposes
  a trade. A richer before/after presentation and inline decisions remain open.

### Shared agent writing guidelines
- [x] All providers receive a self-contained writing guide adapted from
  plain-english-with-context, then humanize-and-tighten. Agents draft with enough
  context and edit before returning the answer, within the same turn.
- [x] Reviews lead with a short explanation of the view, its reason and what
  could change it. Detailed research stays in the reviewer sections. Preserve
  citations, financial figures, unknowns and the strength of each conclusion.
- Validation: 93 backend/HTTP and 29 Chromium tests passed. All three provider
  adapters receive the guide; the built wheel includes it without depending on
  locally installed skills.
- Agy servers without native system-instruction support receive the same guide
  in the research turn, rather than silently omitting it.

### Calm reviewer details
- [x] Running and saved reviews show the agent/model for each reviewer, with
  collapsed Agent details for its role, task, writing/safety instructions and
  shared context. Source documents show their dates and selected page ranges.
- [x] New reviews save the exact task and shared instructions. Older runs label
  missing information as not recorded. The saved context remains accessible.
- [x] Opening a run selects that exact review, including after a page reload.
  Completed reviews remain accessible from Home and direct links after restart.

### Useful research progress
- [x] Hide raw webSearch events under Technical activity. Show compact reviewer
  status cards; responses and their citations are available on demand. Do not
  imply that an event name establishes what was searched or found.
- [x] Keep expanded details open during polling, and open the structured review
  when the run finishes instead of dropping the user into the full report.
- Validation: 95 backend/HTTP and 29 Chromium tests passed. The real ORCL source
  link opened the original PDF at page 36; the completed run reopened after a
  server restart. No owner decision or trade was recorded.

### Review source summary
- [x] Show a compact Based on summary above the takeaway: unique attached
  documents, saved portfolio context and web-research status. View sources lists
  document dates/page ranges and deduplicated external pages cited in the review.
- [x] Save observed web-tool use separately from permission to use the web.
  Allowed without an observed event stays unknown; older runs remain unknown
  unless supported by recorded evidence. Cited links do not establish tool use.
- The ORCL run's web-use note was added from live activity observed during the
  session, with that origin stated explicitly. Its original file was backed up
  privately and its review text is unchanged. Exact searches were not retained.
- Validation: 98 backend/HTTP and 33 Chromium tests passed, including all four
  web-status cases and a mobile source list. The real ORCL review displays four
  attached documents and web research used.

### Explain claim badges
- [x] Fact, Analyst opinion and Inference badges have brief hover descriptions
  and an info icon. Clicking or using the keyboard opens a plain-English
  explanation, a clearly hypothetical example and advice on reading the label.
- [x] Explain that a source claim is not automatically independently verified,
  an analyst's estimate is not a guaranteed outcome, and an inference is the
  reviewer's conclusion rather than a fact established by its source figures.
- Validation: 98 backend/HTTP and 34 Chromium tests passed. Browser coverage
  exercises all three explanations, keyboard open/Escape close and mobile use.
  The Inference explanation was also checked in the real ORCL review.

### Merrill Stock Story before reviews
- [x] Preserve a browser single-file archive and a separately labeled, dated
  reading summary. Research lists saved captures; the review form selects the
  latest prepared source for its ticker, with an explicit checkbox and preview.
- [x] Freeze the prepared note, original archive hash, capture date and source
  URL with the next review. Pass only the prepared text to agents. Section dates
  and unresolved definitions remain explicit; older reviews keep their sources.
- [x] Serve reading copies separately from original archive downloads. The
  reading page is sandboxed; original browser archives download unchanged.
- The desktop assistant currently prepares these captures. Automatic inbox
  discovery and general guided browsing remain separate, unfinished work.
- Validation: 101 backend/HTTP and 35 Chromium tests passed. The actual ORCL
  reading summary was checked in Chrome and saved as a searchable four-page PDF;
  the original archive and broker exports remain private and unchanged.

### Review diagram design previews
- [x] Research existing approaches and show working mocks before changing the
  actual review: `static/review-visual-mocks.html` compares a compact evidence
  and risk view with a fuller Stock Story view. Source definitions and dates
  stay visible; analyst uncertainty, analyst risk and beta remain separate.
- The mocks use sourced security research, without personal account data or
  an invented confidence percentage. The owner selected A first, with B's
  charts below. Validation: 101 backend/HTTP and 35 Chromium tests pass;
  both previews and expandable explanations were checked in the browser.

### Calm decision logging
- [x] Replace the large grid with a compact, single-column note: explicit action,
  reason, optional change-of-mind condition and an editable re-check date.
  Hide repeated ticker entry in a holding; put optional reminders, checked trade
  details and human-readable price baselines under expandable sections.
- [x] Require an explicit action rather than silently defaulting to Hold. Keep
  checked proposals and append-only journal behavior. When viewing an older
  review, link the decision to that selected version.
- Validation: 101 backend/HTTP and 36 Chromium tests passed, including the
  narrow-screen form, required action, optional price reminder, selected review,
  reload persistence and checked-lot proposal. The real ORCL form was inspected
  and closed without adding a journal entry.

### PDF citation annotations
- [x] PDF links can include an exact quoted passage. Highlight exact text on
  the cited page, including passages across text items/lines and common PDF
  ligatures. Recompute the overlay on zoom; retain the quote across reloads.
- [x] Show explicit page-only and unmatched-quote notices. Never select a
  guessed passage from a paraphrase; original PDF bytes remain unchanged.
  Clear annotations on demand or when moving to another page. Back returns to
  the selected review version. Future agent instructions request exact anchors.
- Fixed PDF.js 6 text-layer font sizing and transforms, exposed by the zoom
  test, so text selection and annotation geometry follow the rendered page.
- Validation: 101 backend/HTTP and 38 Chromium tests passed. Coverage includes
  zoom, reload, older page-only links, missing text, duplicate exact matches,
  line wrapping and unchanged source bytes. A real ORCL filing passage matched
  and highlighted on page 36. Older reviews keep their original page-only links.

### Chosen diagram layout in the review
- [x] Put sourced risk ratings, beta and the review's evidence coverage first,
  followed by collapsible Stock Story charts for analyst valuations, reported
  versus estimated EPS, revenue composition and technical outlook by horizon.
- [x] Retain independent source methods, dates and definitions. Explain ratings
  on demand and link PDF ratings to their exact source passages. No combined
  risk score or unsupported AI confidence percentage is generated.
- [x] Freeze prepared source figures with new reviews. Older reviews label
  subsequently gathered research as additional context; their original sources
  and text remain unchanged. Display geometry is calculated with Decimal and
  excluded from the evidence sent to agents.
- Source figures are prepared with the desktop assistant, not automatically
  inferred from arbitrary webpages. Missing figures remain unavailable; revenue
  percentages must reconcile to 100 rather than being silently rescaled. Signed
  earnings remain signed and use text when positive-only bars would mislead.
- Validation: 103 backend/HTTP and 39 Chromium tests pass, including source
  identity, unknown inputs, exact chart calculations, review freezing, additional
  context labeling and mobile layout. The real ORCL diagram view and its
  Morningstar quote highlight were checked in the browser.
