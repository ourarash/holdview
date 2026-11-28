# Holdview — UI/UX Polish Wave & Role-Based File Explorer Plan

Nov 28, 2026 · Follow-up to [feedback.md](feedback.md) after the live walkthrough of `http://localhost:8788` (original baseline: 126 backend/HTTP tests and 47 Chromium E2E tests; completed pass: 147 backend/HTTP and 58 Chromium tests). Interactive visual reference: [mock-ui-polish.html](mock-ui-polish.html).

Goal: bring Holdview's everyday feel up to **Proseview's** standard—calm, book-like, keyboard-friendly, and immediately scannable—while fixing the file explorer's structure and calmly flagging outdated/superseded files.

---

## Accepted implementation adjustments
- Keep the session queue and its actions before the portfolio snapshot. Preserve What changed and the overview/session picker in the consolidated Home.
- Use Companies in the sidebar, including research-only tickers. Group by recorded metadata; unassigned/multi-company documents remain General PDFs.
- New evidence available is distinct from age, changed portfolio inputs, and superseded versions. Compare relevant saved inputs rather than raw snapshot IDs. A newly uploaded old report does not make a review outdated.
- Supersede PDFs only within a known ticker/publisher/report series; unknown report dates stay unknown. Preserve original and retained reviewer dates.
- Caught up applies to the selected session, without hiding unresolved evidence, new triggers or import problems.
- Use centered serif typography for long prose, keep summaries/tables/charts wide, and protect editors/browser shortcuts. Brief Undo checks for later edits.

## Part 1: Quick Fixes From Latest Live Walkthrough

1. **`Research → Reviews` shows `"Agent not recorded"`:** Saved review rows in `Research → Reviews` display `Agent not recorded` even though the review metadata records the actual reviewers/models (already shown inside each review's perspective cards). Read the same `reviewerIdentity` / `agents` metadata used by `review-ui.js`.
2. **Missing space before `Saved facts` link:** Replacing `[^snapshot]` inside *Read full bull analysis* leaves the link flush against the period (`quote.Saved facts`, `limits.Saved facts`). Ensure a single space precedes the inserted link when the preceding character is punctuation/word text.
3. **Sub-tab URL hash sync:** Switching to `Journal → Scorecard` or `Research → Reviews` (or any Research/Journal sub-tab) leaves the URL hash stuck on the prior `&tab=review`, so reloading or pressing Back loses the sub-tab. Sync sub-tab state cleanly into `routing.js`.
4. **`Home` above-the-fold density when Inbox + 3 Evidence Requests are active:** Together they consume the full 900px viewport and push `This session` (`Refresh all` / `Review all flagged`) below the fold. Use more compact request rows (or show top 1–2 by default with `More (n)` collapsed) so the session actions stay visible on load.
5. **Three small visual nits:**
   - On `Research → Sources & PDFs`, place each PDF's selection checkbox *inside* the card header rather than floating outside the left border.
   - In `Home → Portfolio overview`, shorten `Days until next reconciled short-term lot turns long-term: 14` → `Next LT flip: 14d`.
   - On `Journal → Scorecard`, collapse the 5-line methodology note into a `Methodology ⓘ` disclosure so scorecards sit higher on the page.

---

## Part 2: Proseview-Level UI/UX Craft

### 1. Calm Home: Consolidate ~9 stacked boxes into 4 anchors
Proseview's Overview feels serene because it has 3 clear blocks (*Progress*, *Pick up where you left off*, *Scenes*). Holdview's Home currently stacks ~9 bordered cards (`Downloads inbox`, `Evidence requests`, `This session`, `Portfolio overview`, `4 quick tiles`, `Session queue`, `Portfolio snapshot`, `Account coverage`, `Research activity`).
- **Merge `This session` (`Refresh all` / `Review all flagged`) into the `Session queue` card header.**
- **Fold `Downloads inbox` and `Account coverage` into a quiet status bar on `Portfolio snapshot`** (expanding cleanly only when new files wait in Downloads or an account is stale).
- **Remove the 4 redundant quick tiles on Home**—they duplicate `+ Start` and the top nav directly above them.
- **Target Home flow (4 blocks max):** `Before you decide` *(only with pending requests)* → `Session queue` → `Portfolio snapshot` → collapsed `Recent runs`.

### 2. Proseview `<` / `>` Holding Stepper & Reading Shortcuts
- Add **`‹` / `›` Prev / Next holding arrows** in the Ticker Workspace header (stepping through the active session queue or current Portfolio filter, just like Proseview's scene stepper) so you can move through 3–5 holdings without bouncing back to `Home`.
- Add familiar keyboard shortcuts:
  - **`E`** to edit the open Brief or `AGENTS.md` in place (`⌘S` save).
  - **`F`** to toggle Focus view (collapsing sidebar & dock) when reading a long PDF, full review, or brief.

### 3. Visual Restraint on Badges (Reserve Color for Action)
Proseview's Graphite palette feels refined because color is scarce—almost everything is neutral ink/graphite, so colored accents immediately mean *"look here."*
- Keep routine/informational tags (`Taxable`, `Inference`, `Post-review`, `MD`/`PDF`) as quiet monochrome outlines.
- Reserve saturated amber/red/green strictly for **decision-relevant signals**: policy cap breaches, open wash-sale windows, short-to-long-term lots within 30 days, factual discrepancies, and the single primary CTA.

### 4. Book-Like Reading Sheet for Long Prose
Apply Proseview's centered ~65ch reading measure and serif reading typography (`--font-reading`, generous line-height, quiet metadata header) to long-form views: **Briefs**, **Full review reports**, **Stock Story summaries**, **Investigations**, and **`AGENTS.md`**.

### 5. Reversible Change Card After Updating a Brief
Borrow Proseview's signature **Change Card** (*"Updated by Codex · Expand diff · Undo · Looks good"*) whenever `Update brief` modifies an existing `briefs/<TICKER>.md`—making in-place updates transparent and immediately reversible (backed by the existing immutable `brief-history` snapshot).

### 6. Calm "Caught Up" State on Home
Once all holdings in the current session are `Decided ✓`, collapse the finished queue into a quiet **"Caught up for this session"** summary showing only the next upcoming milestone (e.g., *"Next up: ORCL Lot 2 turns long-term in 14 days · Earnings Dec 14"*).

---

## Part 3: Role-Based File Explorer & Calm Staleness Indicators

### Why the current file explorer feels messy (`holdview/static/files-ui.js`)
- `Object.entries(groups)` renders up to **12 flat, unordered groups** (`Policy`, `Notes`, `Research`, `Briefs`, `Reviews`, `Digests`, `Conversations`, `Journal`, `Investigations`, `Signals`, `Site playbooks`, `Workspace data`) in arbitrary `rglob` order.
- Files for the same company are scattered across 4 different folders (`ORCL.md` in Briefs, `review-ORCL-…md` in Reviews, `BofA ORCL.pdf` in Research, `Stock Story` in Research).
- Raw timestamp filenames (`review-ORCL-20261128T152739Z-a1b2c3d4.md`) clutter the list, `AGENTS.md` appears both in `Policy` and in the sidebar footer, and `Conversations` duplicates the Agents dock's History picker.
- There is **no visual signal** when a review is superseded, a brief predates a new 10-Q/10-K, or a broker PDF is a year old.

### Proposed Role-Based Sidebar Structure (Modeled on Proseview's `manuscript / plans / story-bible`)

Provide a compact view switcher at the top of the `Files` sidebar: **`By role`** *(default)* | **`Folders`** *(raw disk tree for power users)*.

In **`By role`** mode, always render **4 fixed sections in predictable order**:

1. **Companies** *(includes research-only tickers; Proseview `manuscript/` equivalent — your active subjects)*
   - One collapsible folder per ticker that has documents (active session holdings sorted first, then alphabetical):
     - `ORCL`
       - `Brief` *(if present)*
       - `Review · Nov 28` *(latest only; older reviews auto-folded under `▸ Older (2)`)*
       - `BofA Research · Nov 20` *(PDF)*
       - `Merrill Stock Story · Nov 28` *(Summary / PDF)*
   - Clicking a ticker folder header opens its Holding Workspace; clicking a child opens that exact document (or PDF viewer).
2. **Research & Notes** *(Proseview `plans/` equivalent — cross-holding work)*
   - `Portfolio overview · Nov 28` *(older overviews auto-folded under `▸ Older`)*
   - `Session digests` *(latest shown, older auto-folded)*
   - `Investigations` & user `Notes` *(created via `+`)*
   - `General PDFs` *(reports not assigned to a single ticker)*
3. **Policy & Setup** *(Proseview `story-bible/` equivalent — standing rules)*
   - `Investment policy` (`AGENTS.md`)
   - `Site playbooks` (`Merrill`, etc.)
   - `Settings` (`settings.md`)
   - *(Remove duplicate `Investment policy` / `Settings` links from the sidebar footer so each lives in one place.)*
4. **Hidden by default behind quiet footer toggles (like Proseview's `+ Show more`):**
   - `Show older (n)` — reveals superseded/archived items inline or in a collapsed `Older` group.
   - `Show data files` — reveals `exports/`, `snapshots/`, `prices/`, `filings/`, `journal/*.csv`, and raw `chats/` (since chat history already lives in the Agents dock's History picker, matching Proseview).

### Human-Readable Display Names
Keep immutable disk filenames unchanged so links and citations never break, but display clean labels in the sidebar (with the relative path in the hover tooltip):
- `review-ORCL-20261128T152739Z-…md` → **`ORCL review · Nov 28`** (or **`Review · Nov 28`** when nested under `ORCL`)
- `digest-20261128T…md` → **`Digest · Nov 28`**
- `overview-20261128T…md` → **`Overview · Nov 28`**
- Research PDFs → stored clean `name` + short report date (`BofA ORCL · Nov 20`), never raw hash prefixes.

### Calm Staleness & Outdated-File Indicators (Deterministic Rules, Zero Guessing)

Compute each file's freshness state deterministically on the backend (returning `freshness: "current" | "unknown" | "aging" | "stale" | "changed" | "new_evidence" | "superseded"` + a short plain-English `freshness_reason` string):

| File role | Marked `superseded` | Marked `stale` / `aging` |
| --- | --- | --- |
| **Holding Review** | A newer review with the same purpose exists, or an explicit targeted update replaces it | Changed relevant broker/policy inputs; age > `max_review_days`. Newer published reports/filings/captures are a separate `new_evidence` flag, preserving retained pass dates. |
| **Portfolio Overview** | A newer overview exists | Relevant saved input signatures differ; snapshot ID changes alone do not count |
| **Holding Brief** | — | Older than `max_review_days` (90d), OR a newer SEC 10-Q/10-K/8-K or newer PDF for that ticker arrived after the brief's last update |
| **Research PDF / Web Capture** | A newer report from the same known ticker/publisher/report series exists (or a newer capture of the same source/kind) | Report date > 180d (`aging`) or > 365d (`stale`); if report date is unknown, show `Date unknown` quietly (never guess age from upload date!) |
| **Digest** | A newer digest of the same source set exists | Age > 30d (collapsed under `Older`) |

**Calm UI treatment (never loud red alarms):**
- **In the sidebar & list badges:**
  - `current`: normal ink text, no extra badge.
  - `superseded`: automatically tucked under `▸ Older (n)` (muted opacity `0.68`, tiny monochrome `Older` tag on hover/open).
  - `aging` / `stale`: slightly muted text + a single quiet pill (`6m old`, `Outdated`, or `New filing`). Never delete or hide files permanently—immutable originals stay one click away.
  - **Hover tooltip requirement (every outdated/older/unknown badge):** hovering the badge (or its row) must clearly explain **why** it is flagged and include the exact **dates** involved—e.g. document/report date, last-updated date, and the newer snapshot, SEC filing, or review date that triggered the flag (e.g., *"Brief last updated Jul 18, 2026; newer 10-Q filed Nov 19, 2026"*, *"Review used Nov 10, 2026 snapshot; superseded by Nov 28, 2026 review"*, *"Report dated Feb 2025 (21 months old)"*, or *"Report date not recorded — not inferred from upload date"*). Apply the same hover tooltip on outdated pills in `Research → Sources & PDFs`, `Research → Reviews`, and Holding `Files` tables.
- **At the top of an opened outdated file (Banner):**
  - Show a single calm one-line notice with a 1-click bridge, e.g.:
    - *"This ORCL brief was last updated 4 months ago (a newer 10-Q was filed Nov 19)."* **`Update brief →`**
    - *"Superseded by your Nov 28 review of ORCL."* **`Open latest →`**
    - *"This BofA PDF is dated Feb 2025 (21 months old)."* **`Find newer report →`** *(links to Guided Downloads / Evidence request)*

---

## Implementation log
- Quick fixes: recorded reviewer/model labels, citation spacing, URL restoration for Research/Journal tabs, PDF selection inside cards, and collapsed scorecard methodology. Long-term countdown already uses plain English. Verified by 137 backend/HTTP tests and 52 Chromium tests.

- Home and reading/navigation: 137 backend/HTTP and 54 Chromium tests pass, including first-session setup/selection, contextual stepper reload, focus restoration, editor shortcut isolation, and caught-up state with pending evidence.

- Brief Change Card: exact original restoration, later-edit/hash guards, preserved agent revisions, explicit acceptance, and a separate proposal on concurrent edits. Verified by 140 backend/HTTP and 55 Chromium tests.

- Role-based files and freshness: Companies / Research & Notes / Policy & Setup,
  persistent Folders mode, original context-menu actions, older-version folds,
  holding Files tables, and optional explicit PDF details. Freshness compares
  Decimal-normalized relevant inputs, publication dates, and exact capture
  instants; legacy retained passes keep their original provenance. Unknown report
  dates stay unknown, and different publishers/report series do not supersede
  each other. Displays have quiet summaries with exact dated explanations on
  hover/click and direct update/latest-version actions. All originals/citation
  paths remain unchanged. Verified by 147 backend/HTTP and 58 Chromium tests.
  Live Chrome inspection confirmed session actions above the fold, no file-table
  overflow, and no JS console errors. Settings still opens watched-folder controls.

## Verification Checklist
- [x] `Research → Reviews` shows actual reviewer agents/models (not `"Agent not recorded"`).
- [x] `Saved facts` links in review prose have a leading space; Journal/Research sub-tabs sync with the URL hash.
- [x] Home uses four anchors with session actions before balances, two compact evidence rows, preserved overview/What changed, and a session-scoped caught-up state. Pending evidence and new triggers remain visible.
- [x] Ticker Workspace has a filter/session holding stepper surviving reload, guarded E/F shortcuts, centered long-form reading and quiet routine badges.
- [x] Brief updates show a diff, guarded Undo and Looks good/Dismiss card surviving reload. Concurrent edits save an independent proposal; Undo preserves both versions.
- [x] Sidebar defaults to fixed 3+1 **By role** hierarchy (`Companies` grouped by recorded ticker → `Research & Notes` → `Policy & Setup`, plus `Folders` toggle and footer drawers); raw `chats/` no longer clutter the file tree; filenames render as clean human titles.
- [x] Backend computes deterministic `freshness` (`current` / `unknown` / `aging` / `stale` / `changed` / `new_evidence` / `superseded`) + `freshness_reason` without guessing unknown PDF report dates; superseded reviews/overviews auto-fold under `▸ Older (n)`; stale files show a calm muted tag in the sidebar, hovering any outdated/older/unknown badge explains why with exact dates, and opening an outdated file shows a 1-click refresh/latest-version notice.
- [x] All unit/HTTP (`pytest -q`) and Chromium browser E2E tests (`pytest -m e2e_browser`) pass.
