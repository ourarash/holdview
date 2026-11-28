# Holdview — Consolidated Feedback & Backlog

Nov 28, 2026 · Consolidated from code review, real Merrill Edge data imports, and live browser walkthroughs of `http://localhost:8788` (most recently `#view=ticker&ticker=ORCL&tab=review`, `Home`, `Portfolio`, `Research`, `+ Start`, and `Agents` dock).

All **147 backend/HTTP tests** and **58 Chromium E2E tests** pass (`0` JS runtime errors in live browser inspection). Completed items are summarized at the bottom so agents know what is already shipped and do not rebuild or regress it.

---

## UI/UX Guiding Principles (Apply Across All Changes)
1. **3-beat Review rhythm:** Lead with **The Call** (`Takeaway` + open `Where they disagree` + inline decision strip), then **The Perspectives** (`Bull / Bear / Risk`), then **Supporting Evidence** (`Stock Story charts`, `Sources`, `Past decisions`) collapsed/below so charts support the narrative rather than interrupting it.
2. **Quiet visual pills over repeated disclaimer prose:** Keep strict epistemic honesty, but express recurring caveats as compact hover/click badges (like `[Fact (i)]`: `Post-review source`, `Goals unset`, `Sector unknown`) rather than repeating multi-line cautionary paragraphs across cards and rows.
3. **One level of disclosure on the reading canvas:** Avoid nested `<details>` inside `<details>` (`Agent details` → `Task prompt` / `Instructions` / `Context`). Put deep audit metadata behind a single `"Inspect run details"` drawer/modal so the reading surface stays calm and book-like.
4. **Every warning is a 1-click bridge, never a dead end:** Pair every gap with its direct action (`Goals unset` → `Set goals →`, `100% unclassified sectors` → `Fetch SEC sectors`, `Where reviewers disagree` → `Debate in Group`, `Missing evidence` → `Evidence request / Upload PDF`, `Decision saved` → `Next in session →`).
5. **Reclaim vertical density above the fold:** `Home` should lead with today's decisions (*Inbox / Evidence requests → Session queue → Snapshot*) with `Research activity` secondary; `Portfolio` should show the holdings table above the fold without duplicate filter rows; `Research` should use compact sub-tabs instead of stacked empty cards.

---

## Gate 0: Complete One Real End-to-End Weekly Session
- **Continuation accepted (Nov 28):** The owner accepted the first-import
  baseline and authorized work through this backlog without another gate pause.
  Real imports, sourced ORCL reviews and the journal save/reload path are verified.
  Journal reasons remain the owner’s words. A comparison with a later genuine
  broker snapshot remains session validation, not a blocker to the implementation
  authorized here. No decision or comparison baseline is fabricated.
- **Real-data acceptance check:** Run one complete real session (confirm accounts/policy → diff vs. prior snapshot → sourced review → first real confirmed journal entry) and fix anything that blocks real use before adding new P1/P2 features.
- **Stop price refreshes from writing to `data/exports/`:** Provider refreshes (e.g. Yahoo) still write duplicate files into `data/exports/` because float noise in `adjusted_close` defeats hash deduplication. Keep provider caches strictly in `data/prices/cache/` and reserve `data/exports/` for user-supplied broker files.
- **Initial git commit:** Ensure the repository has a clean baseline commit so subsequent agent edits can be diffed and reverted cleanly.

---

## Priority 1: Review → Decision Loop & Real-Session Practicality

### 1. Make `ORCL → Review` flow straight into a decision
- **Collapse `Stock Story charts` by default (especially post-review captures):** Currently `Stock Story charts` expands right between `Takeaway` and `Three perspectives`, pushing Bull/Bear/Risk ~1.5 screens down—even when the banner notes the Stock Story was captured *after* the review and not seen by the reviewers. Keep `Risk in the sources` compact and collapse `Stock Story charts` by default (or place below `Three perspectives`) so `Takeaway → Three perspectives` stays immediately visible.
- **Promote `Where the reviewers disagree`:** In the live ORCL review, this collapsed section caught a **factual discrepancy between an analyst report and an SEC 8-K**—the highest-signal finding in the entire review. Open it by default (or show a badge like `2 items · 1 factual discrepancy`) and add a 1-click **"Debate in Group"** button pre-filled with that disagreement.
- **Inline `"Log decision from this review"` strip:** The ticker header says *"Add thesis invalidation criteria when you log a decision"*, while the review already generated *"What would change this view"* and *"Your decision"*. Add a compact inline decision action at the bottom of Review that pre-fills those invalidation criteria and suggested re-check date (e.g. earnings date).
- **Keep users in the review queue after logging a decision:** Confirming a decision currently calls `navigate("journal")`, kicking the user out of the holding and their session queue. Stay in context, mark the holding `Decided ✓`, and show **`Saved ✓ · Next in session →`**.
- **Make missing-goals callouts actionable:** Both `"Your investing goals aren't set yet..."` and `"Fit with your plans"` (inside *How well can I check this review?*) are currently dead text. Turn them into direct links/buttons to `Investment policy` / Setup.
- **Add `Holding review` / `Run review` to `+ Start`:** The `+ Start` menu lists 12 workflows, yet the app's flagship workflow (running a holding review) is missing from it.

### 2. One-click "Refresh all" & Batch weekly review
- **Batch refresh (`POST /api/refresh-all`):** Add a single action on `Home` / `Portfolio` to refresh daily prices (for all holdings, watchlist tickers, **and `SPY`**) plus SEC EDGAR filings and SIC sectors in one pass, with per-ticker status (updated / skipped / error without wiping cache).
- **Batch review (`Review all flagged`):** Let a weekly session queue 3–5 flagged/`Needs a look` holdings in one click using remembered Bull/Bear/Risk reviewers, running in the background while results appear as each finishes.

### 3. Fix `Lots & tax` usability & ticker scoping (live ORCL audit)
- **Hide/truncate raw 32-char lot hash IDs:** The `Lot` column renders full internal IDs (`merrill-267757...`), which pushes `Long-term on` and `Reconciled` off-screen on narrower or zoomed viewports. Truncate to a short label (full ID in tooltip/detail) and visually highlight short-term lots turning long-term within 30 days (e.g., ORCL's upcoming 14-day transition).
- **Scope `Wash-sale checks` to the active ticker:** On `ORCL → Lots & tax`, the `Wash-sale checks` card currently lists unrelated 2019–2023 historical sales (`NFLX`, `MGM`, `AAPL`, `GEHC`). Filter to the current ticker on ticker pages (keep portfolio-wide list on `Portfolio`).
- **Brief & Journal tab polish:**
  - Change the ticker header button from `Update brief` to **`Create brief`** when no brief exists yet (matching the `Brief` tab's `"No brief yet"` state), and explain briefly how a `Brief` differs from a `Review`.
  - Add a direct **`Log decision`** button inside the `Journal` sub-tab (not only in the top header).

---

## Priority 2: Simplify Remaining Forms & Context Controls

### 4. "1-Click Defaults + `▸ Customize`" for workflow modals
- **Run Review / New Brief:** Show a 1-click default bar (remembered reviewers/models + `[ ] Web research` + primary button), collapsing per-role agent dropdowns, model IDs, reasoning effort, and focus prompt under `▸ Customize` / `▸ Options`.
- **Decision Scorecard:** Move out of a modal into an **`Entries | Scorecard`** sub-tab on the `Journal` view.
- **Event Study:** Replace the raw NDJSON textarea (`app.js`) with a structured 3-step wizard (describe event → confirm/edit `Date/Time` + `Source URL` checklist rows → results table).
- **Future unknown CSV formats (deferred until needed):** Strict native Merrill parsers now cover all 4 real export types cleanly. Only add a saved-recipe / local-agent recipe drafter when a second broker format (e.g., Schwab) or changed header actually appears.

### 5. Fix sticky ticker context in `Agents` dock (live audit)
- Navigating from `ORCL` to `Home` or `Portfolio` leaves `ORCL` pinned in the dock's context strip with no `×` button to dismiss it—and renders `ORCL` twice (once in the context chips, once next to `Send`). Either sync ticker context with the active route or make ticker chips explicitly dismissible/switchable so prompts aren't accidentally scoped to the wrong holding.

---

## Priority 3: Live Visual Bugs, Copy Glitches & Code Health

### 6. Review rendering & metadata bugs (live ORCL audit)
- **Raw unparsed Markdown in review text:**
  - Literal `**` renders verbatim when there is no space after closing bold (e.g. `Merrill's **$107.13 imported price, dated November 27—not a live quote—**equals 13.2 times...`). Handle CommonMark flanking-delimiter edge cases or tighten agent/post-render formatting.
  - Raw footnote tokens (`[^snapshot]`) render literally in `Bull → Read full bull analysis → Position`. Strip/resolve them to the `Saved facts` link.
- **Deduplicate bottom `Sources and review details`:** Unlike the clean grouped `View sources` at the top, the bottom footer lists 10+ repetitive per-page bullets for 2 PDFs. Group by document (or remove the duplicate list).
- **Fix `Agent details` web-research mismatch:** `Bull → Agent details` displays `Web research: Setting not recorded` even when the top `Review basis` explicitly says `Web research used` and Bull cites an external SEC 8-K.
- **Remove duplicate lead paragraph in expanded perspectives:** Clicking `Read full bull analysis` repeats the exact opening paragraph directly beneath the same lead paragraph already shown at the top of the card.
- **Consistent claim-pill placement:** Normalize pill placement across bullets (some render `[Fact]` before the bold lead-in, while *Where the reviewers disagree* puts it after: `Factual discrepancy: [Fact]`).

### 7. `Home`, `Portfolio`, `Research` & responsive polish (live audit)
- **`Home → Research activity`:** Distinguish multiple runs for the same ticker (`ORCL · review / completed · 2026-11-28` currently appears identically twice) by showing time, model/agents, or a 1-line takeaway snippet.
- **`Home → Portfolio overview`:** Replace verbose machine-like labels (`Configured position threshold (% of total):`, `Unrealized loss in reconciled taxable long-term lots ($):`, repeated `Unavailable data: sector` on every row) with concise pills/columns.
- **`Portfolio` density & responsiveness:**
  - Drop redundant `Taxable` / `IRA` filter pills (already in the top `Account` dropdown) so more holdings appear above the fold.
  - Format the raw ISO timestamp on `Watchlist` (`2026-11-27T18:00:00+00:00` → readable date).
  - When `Single-stock sectors` is `100% unclassified`, collapse the bar and offer a 1-click **"Fetch SEC sectors"** action.
  - Guard `Balance by category` cards at ~1000–1200px viewports (when the 420px `Agents` dock is open) using a responsive 2×2 grid or `clamp()` font sizing so large dollar balances never clip the card border.
- **`Research` tab:**
  - Surface saved **`Reviews`** alongside `Saved web research`, `Research library`, `Briefs`, `Digests`, and `Investigations` (or use compact sub-tabs so empty sections don't stack vertically).
  - Prevent mid-word wrapping on long raw PDF filenames (`20260322T140824Z_PdfLoader.pdf`), show visible checkboxes on PDF cards next to `Digest selected reports`, and carry capture dates into prepared Stock Story PDFs so they don't show `Report date not recorded`.
- **Serve a favicon:** Fix `GET /favicon.ico [404]` so browser console has zero network errors.
- **Code maintainability:** Continue splitting long monolithic lines in `holdview/static/app.js` (~71 KB) into focused modules.

---

## Priority 4: Evidence Requests & Guided Downloads
*(Consolidated from [guided-downloads.md](guided-downloads.md); start Evidence Requests + Phase 1 right after Priorities 1–3, Phase 2 later.)*

### 8. Structured Evidence Requests (Core)
Turn passive `"Missing evidence"` prose and deterministic code gaps into concrete, decision-ranked cards showing **NEED / WHY (citing holding & numbers) / GET (exact site steps) / THEN (targeted re-run)**:
- **Sources:**
  - **Agents:** Review synthesis, overview, and brief prompts emit validated structured `evidence_requests` JSON alongside prose `"Missing evidence"` (only for fetchable items mapped to a site playbook, SEC, or a cited public URL; invalid/unfetchable entries dropped with a note).
  - **Code (free, instant):** Missing tax lots, activity coverage gaps (<30d wash-sale window), stale holdings, unconfirmed earnings dates, or held tickers with no research report in 12 months.
- **Rules:**
  - Rank by decision impact (position size × closeness of call / disagreement / cap or lot threshold); cap at **3 per session** (`More (n)` collapsed), or state `"Nothing worth fetching this session"`.
  - When a matching file lands in the inbox, auto-resolve the request, attach it to the holding's evidence pack, and offer a **targeted re-run** of only the affected passes.
  - Remember skipped request types (`Skip: not worth it`); stop suggesting a type by default after 3 skips (re-enable in Settings).
- **Surfaces:** Home (`"Before you decide, N things would help"`), Ticker → Review (pinned under Decision Summary), and the **Get fresh data** panel.

### 9. Phase 1: Downloads Inbox (No Browser Automation)
- **Watched folder:** Default `~/Downloads` (configurable in Settings). Scanned on app open, on **Check for new files**, and every 30s while Import / Get fresh data is open (no background daemon).
- **Exact detection only:** Match `.csv` files modified in the last 14 days by exact header fingerprint (`merrill.detect`: holdings, tax lots, activity, realized); surface `.pdf` files from the last 14 days as optional research (never auto-imported). Unrecognized CSVs are shown as `"Not recognized"` and untouched.
- **Deduplication & superseding:** Skip files whose content hash is already in `exports/imports.csv` or `research/index.csv` regardless of `(1)` browser suffixes. Flag a 1-account Holdings file next to a 2-account file as superseded.
- **Preview & safe copy:** Group into a pack via `merrill_import.preview()` showing as-of date, accounts, row counts, lots-vs-holdings reconciliation, activity coverage/gaps, and actionable fix messages. On **Import**, copy into `data/exports/` with clean names and record provenance (never move/rename/delete files in Downloads).
- **Home nudge:** Show a compact banner only when new files are waiting (`6 new Merrill files in Downloads · All reconcile [Review & import]`) or when Holdings COB date exceeds the session cadence (default 14 days).

### 10. Phase 2: Guided Browsing (Later)
- **Human-in-the-loop safety:** Holdview never logs in, stores credentials/cookies, accepts terms, clicks Download, or visits trade/transfer/bill-pay/settings pages.
- **Site playbooks (`data/sources/<site>.md`):** Editable Markdown/YAML with `allowed_urls`, `blocked_words`, `guided_navigation: allowed | inbox_only` (default `inbox_only` for subscription sites like Bloomberg/WSJ/FT/Barron's), step-by-step instructions, and expected header fingerprints.
- **Flow:** **Get fresh data** opens a live checklist of stale/missing items + **Copy instructions for Claude** (using only allowlisted URLs & missing items). As you click Download in your browser, the inbox auto-ticks each item until ready for 1-click **Import**.

---

## Completion audit (Nov 28, follow-up)

The earlier statement that every detail was complete was too broad. These gaps
were reopened in the audit and have now been implemented and verified:

- [x] **Item 4 — Brief defaults:** Brief agent/model/effort/web choices now persist
  separately from review defaults. The empty Brief tab and setup window explain
  the research note, source choices, start step, saved result and later edits.
- [x] **Item 7 — Overview presentation:** Saved facts are now aligned in holding,
  weight and gain/loss columns with concise reason pills. Repeated missing sector
  warnings become one notice with Fetch SEC sectors. Values stay frozen to the run.
- [x] **Item 8 — Evidence ranking:** Ranking combines Decimal position size,
  losses, cap proximity and lot timing with explicit close-call/disagreement
  assessments from the latest review. Each positive assessment requires a quoted
  passage in the synthesis and has a click-to-explain badge. It is an agent
  judgment, not a confidence score. Old reviews stay unassessed until updated.
- [x] **Item 8 — Request-specific matching:** A ticker/date alone cannot satisfy
  a named document/provider request. Use saved PDF or the Inbox's optional request
  checkboxes to confirm the exact document. URL/date constraints are checked;
  confirmed PDFs are preselected for future briefs/reviews and attached to targeted
  updates. New realized imports resolve only matching ticker/year/date requests,
  with original-export hashes carried into the derived lot records. Missing lots
  stay unavailable; their absence never implies zero realized gains.

Files currently become review evidence after confirmed import, rather than on
arrival alone; arrival updates the download checklist. PDF confirmation remains
required. The later genuine-snapshot comparison and deliberately deferred unknown
CSV recipes are separate from the implementation gaps above.

## Active Verification Checklist
- [x] Price refreshes write only to `data/prices/cache/` and never duplicate files into `data/exports/`.
- [x] `ORCL → Review`: `Stock Story charts` starts collapsed when captured post-review; `Where the reviewers disagree` is open by default (or badged) with a Group debate link; inline decision logging pre-fills invalidation/re-check and keeps user in the session queue; missing-goals banners link to `Investment policy`.
- [x] `ORCL → Review`: no raw `**` or `[^snapshot]` tokens; bottom sources deduplicated; `Agent details` web status matches `Review basis`; no repeated lead paragraph on expand.
- [x] `Lots & tax`: lot hash truncated with tooltip; short-to-long-term lots within 30 days highlighted; `Wash-sale checks` scoped to current ticker.
- [x] `+ Start` includes `Holding review`; `Agents` dock ticker context is dismissible or route-synced (no duplicate `ORCL` label).
- [x] `POST /api/refresh-all` updates prices (`+ SPY`) and SEC filings/sectors in one click; `Review all flagged` batches weekly reviews.
- [x] `Home` activity rows are distinguishable; `Portfolio` Watchlist dates formatted, redundant `Taxable`/`IRA` pills removed, `Balance by category` safe at 1000–1200px with dock open; `favicon.ico` returns 200.
- [x] **Evidence requests (see completion audit above):** Synthesis/overview/brief emit validated structured `evidence_requests` + code generates gap requests; capped at 3 ranked cards per session with explicit close-call/disagreement assessments; confirmed matching imports resolve requests and offer targeted re-run; skips remembered.
- [x] **Downloads Inbox (Phase 1):** Opening Holdview with new Merrill CSVs in watched folder shows banner + reconciliation preview; `(n)` duplicates skipped; 1-account file flagged as superseded; files copied without touching Downloads; unrecognized CSVs ignored and PDFs require confirmation; synthetic fixtures cover all cases.
- [x] **Guided browsing (Phase 2):** Live checklist ticks off as files arrive; copied prompt strictly enforces allowlisted read-only URLs and never logs in or clicks Download; playbooks live in `data/sources/` with `inbox_only` default.
- [x] All unit/HTTP (`pytest -q`) and Chromium browser E2E tests (`pytest -m e2e_browser`) pass.

---

## Completed & Verified (Summary of Shipped Work)
*(Preserved here as implementation reference—do not regress.)*

- **Native Merrill Edge 4-file import pack (strict header-keyed parsers):** Holdings (16 cols, `CMA-Edge`/`IRA-Edge`, `ML DIRECT DEPOSIT PROGRM` cash sweep, delisted CUSIP handling), Tax Lots (16 cols, exact Decimal share reconciliation against Holdings, authoritative cost basis), Settled/Pending Activity (13 cols, explicit `Type`/`Description 1` mapping, deterministic key + duplicate-row flagging, splits handled via positions/lots), and Realized Gain/Loss (14 cols + trailing empty col, `--` preserved as unavailable). Validated on real private pack (44 positions, 92 lots, 396 activity rows, 377 realized lots) with synthetic `SYNTH-` test fixtures committed.
- **First-run onboarding & session pacing:** Account confirmation setup with optional collapsed investing preferences and review defaults; baseline first snapshot; single-turn **Portfolio overview** with code-verified figures; 3–5 holding session picker and `first_review_per_session` unreviewed backlog; on-demand SEC contact onboarding.
- **Per-account Portfolio separation & balances:** Shared account selector (`All`, `Taxable`, `IRA`, individual accounts), `Merged (by ticker)` vs. `By account` view, Decimal-summed category balances (`Stocks`, `ETFs`, `Funds`, `Cash`, `Unresolved`) with Yahoo `instrumentType` lookup, and `pretrade()` checking both `position_cap_pct` and `stock_sector_cap_pct`.
- **Review readability, provenance & diagrams:** Structured review UI (`Takeaway`, 3 side-by-side `Bull`/`Bear`/`Risk` cards that widen on expand, `Based on` top source bar, observed vs. permitted web-tool tracking, shared writing guidelines, saved run URLs surviving reloads), interactive `[Fact]` / `[Analyst opinion]` / `[Inference]` explainer modal, **Merrill Stock Story** archive + sandboxed reading summary capture, **PDF.js exact-quote highlighting** (`#page=N&quote=...` surviving zoom & reload), **Research at a glance** sourced risk/beta/coverage & Stock Story charts, and **Calm single-column decision logging**.
- **Charts & Technicals:** Lightweight Charts v5 with 2-row toolbar, SMA 50/200, Bollinger, average cost-basis line, volume pane, and `Technical facts` strip visible above the fold at 1440×900.

### Implementation log
- Provider refreshes now write only under `prices/cache/`, with an explicit active-history pointer. User CSV imports retain original-export provenance. Existing files are preserved. Validated by 103 backend/HTTP tests, including unchanged failure caches and no new provider exports.
- Review/decision loop: disagreements open before perspectives, source charts collapsed below, suggested criteria copied explicitly, goals link to setup, and saved decisions stay in the session with Next. Group debate is a draft until Send. Dock ticker follows the route. Validated by 103 backend/HTTP and 40 Chromium tests.
- Weekly refresh and bounded background batches shipped. Per-ticker source failures preserve caches; missing SEC contact skips only SEC work. Batches save individual reviews and can be stopped; interrupted batches remain visible after restart. Reviewer/model defaults persist. Validated by 105 backend/HTTP and 41 Chromium tests.
- Lots and holding tabs: short lot labels retain full IDs in tooltips, near-term tax transitions are highlighted, wash-sale rows are ticker-scoped, empty briefs explain their purpose, and Journal has a local logging action. Validation: 105 backend/HTTP and 41 Chromium tests.
- Workflow forms now lead with the remembered defaults, web toggle and Start; model/role/focus controls sit under Customize. Scorecard is a Journal sub-tab. Event studies already used structured sourced rows and now label all three steps. Workflow and scorecard code moved out of app.js. Validated by 105 backend/HTTP tests, the full 41-test Chromium suite and a new focused browser test (42 browser cases total).
- Review metadata/rendering: a single inspection modal holds prompts and source context, role web status uses observed-role records, lead paragraphs appear once, snapshot footnotes resolve to saved facts, bold boundary artifacts are normalized, and source lists are not duplicated. Validated by 105 backend/HTTP tests, the 42-case Chromium suite and a new formatting/status browser case (43 total).

- Home/Portfolio/Research polish: queue before balances, distinct run times/providers, compact overview, Research sub-tabs and PDF selections, readable quote dates, category cards checked at 1100px with dock open, and favicon served. Source timing is a click-to-explain pill. Validated by 105 backend/HTTP and 44 Chromium tests.

- Structured evidence requests now validate synthesis/overview/brief output, add deterministic data gaps, rank with Decimal position figures and show three cards plus More. Skips persist by type. A matching imported source enables a targeted new review, preserving the earlier file and original contexts for retained passes. Invalid suggestions are noted and dropped. Validated by 109 backend/HTTP and 45 Chromium tests; inbox integration and skip settings follow with the download panel.

- Downloads Inbox shipped with exact four-format recognition, content-hash duplicate grouping, superseded subset/older holdings, safe clean copies and per-file provenance. Preview shows account dates, lot reconciliation and activity spans/gaps; unknown CSVs stay untouched and PDFs require explicit ticker/date confirmation. Scans on open/manual check and every 30 seconds while the panel/import is open. Settings changes the folder and re-enables skipped request types. Validated with synthetic data by 113 backend/HTTP and 46 Chromium tests. Matching imported files resolve requests; PDF arrival is offered for confirmation before it becomes evidence.

- Guided downloads shipped: verified Merrill export/Stock Story page allowlists, editable local playbooks, a live receipt checklist and scoped Copy instructions for Claude. New sites default to inbox-only. Guidance never logs in or clicks Download. Original dates and unavailable figures stay explicit; shared account exports are grouped on Home. Agent suggestions are committed only with a successfully saved run. Validation: 126 backend/HTTP and 47 Chromium tests, including timed inbox arrival; real-workspace checks found no console errors and confirmed the 1100px balance layout with Agents open. The local server has been restarted with the updates. The next genuine broker snapshot supplies the first comparison; no synthetic baseline was inserted.

- Brief follow-up: independent remembered defaults survive reload/restart; changing a model updates the visible summary. Create brief opens setup without starting a job; Start brief writes the editable saved research note. Verified by 127 backend/HTTP and 48 Chromium tests.

- Overview follow-up: compact columns and actionable gap pills use saved verified figures, not today’s values. One shared sector notice replaces repeated warnings. Selection controls remain independent of data-fetch actions. Verified by 127 backend/HTTP and 49 Chromium tests.

- Evidence follow-up: explicit, quoted synthesis assessments influence ranking;
  document/provider requests need an explicit source confirmation, with date/URL
  checks and an original-PDF inspection link. Inbox confirmations can fulfill a
  selected request. Realized completion uses ticker/year/date and source hashes.
  Confirmed sources feed future briefs/reviews and bounded batch reviews; explicit
  source selections take precedence. Synthetic browser tests verify wrong-provider
  rejection, matching import, targeted passes, and unchanged original review/PDF
  bytes. Verified by 137 backend/HTTP and 51 Chromium tests. The live Brief/setup,
  overview columns and PDF confirmation screen were checked in Chrome with no
  console errors. No real agent run or journal entry was created during these checks.

- UI polish follow-up completed in [ui-polish-and-files.md](ui-polish-and-files.md):
  compact Home/session navigation, remembered library routes, centered reading,
  guarded brief Undo, company-grouped files, and date/provenance-based freshness.
  Verified by 147 backend/HTTP and 58 Chromium tests; original PDFs, old reviews
  and journal decisions remain preserved.
