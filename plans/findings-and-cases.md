# Proposal: Findings, Cases & Portfolio Checkup

**Status:** Proposed (revision 10: cases end with a plan or conclusion; acting is optional)

**Goal:** Give the user a small portfolio advisor: flag basic issues across taxable and tax-advantaged accounts, work through them in cases, and reach a plan or conclusion. The user may act on it, defer it or do nothing:

1. **Findings:** deterministic code produces findings, ranked P0 (now), P1 (this quarter), P2 (when convenient), in one durable **finding queue**. User-added findings from chat or briefs arrive in Phase 3.
2. **Cases:** from a finding the user opens a **case**, works through it in chat, and keeps a final plan or conclusion in the case notes or comments. A case is a folder of Markdown: `case.md` with YAML frontmatter, one file per comment, its chat thread(s) and attachments. Editable workflows can provide a starting point from Phase 2.
3. **Chat:** the user talks freely with the analyst, in the global thread or a case thread. Claude and Codex can read workspace files with their native tools and return conversation only; Agy keeps the supplied payload.

**Acceptance test (the one that matters most):** the user works through an issue in a case, saves a plan or conclusion, and can close it whether or not they act. Holdview preserves that work, stays quiet through ordinary price moves, and brings the issue back only when something warrants another look.

**Rules that shape everything:**

- **Code computes, agents talk.** Findings and trade candidates come from code or from the user. Agents never emit JSON, task ids or other structured output for this feature.
- **Agents read, Holdview writes.** Agents have read-only access to the workspace. Holdview alone writes chats, comments, case files and queue state.
- **Everything is readable Markdown or CSV in the workspace** (a git repo), viewable in Files.
- **Facts are kept apart from judgments.** Checks state what is true in the data; any interpretation is labelled as such, with its assumptions.
- **Plans and conclusions live in cases.** The user works in the case's threads, then keeps the useful result in `case.md` or a comment (their own, or an agent reply kept with Copy as comment). Closing the case means the work is finished for now; it does not mean a trade happened or a portfolio condition disappeared. There is no separate decision journal or approval workflow for this feature.
- **Acting is optional.** Broker activity is out of scope for this feature.
- Holdview is advisory: it never places orders. The analyst is not a licensed advisor and says so when giving portfolio advice.

---

## 1. Where Holdview Is Today

- **Chat context** comes from `Jobs.context()` in [workflows.py](../holdview/workflows.py): portfolio data (holdings, accounts and lots), transactions, realized history and `AGENTS.md`, plus attachments through `attach_context()` (about 240,000 characters at most). Agents run in an empty temporary folder ([agents.py](../holdview/agents.py)), so they cannot open workspace files themselves. Web tools are opt-in per turn (`web=` in `Jobs`).
- **Chats are Markdown with YAML frontmatter** (`chats/chat-*.md`) grouped by `conversation_id`; the app has a Markdown renderer and bundled Mermaid.
- **The Home radar** (`home_radar()` in [portfolio_briefing.py](../holdview/portfolio_briefing.py)) computes position changes, serious filings, news, over-cap positions, lots turning long-term and upcoming earnings, but it is a presentation: it dedupes by `(ticker, kind)`, keeps only the top five events, and its tax-lot items omit account and lot ids.
- **Building blocks** in [portfolio.py](../holdview/portfolio.py): `pretrade()` (one account, needs `price`, exact reconciled lots), `wash_checks()` (looks at *recorded* loss sales and buys around them; it does not evaluate a prospective sale), `lot_origin()` (RSU vest / ESPP purchase), reconciled lots with `term` and `days_to_long_term`; `account_kind()` in [balances.py](../holdview/balances.py); `positions_confirmed()`; editable Markdown playbooks for guided downloads ([guided_downloads.py](../holdview/guided_downloads.py)).
- **Gaps:** tax treatment is only `taxable` vs. `IRA`; no durable findings or lifecycle; no cases, workflows or comments; agents cannot read workspace files.

---

## 2. Design Principles

1. **Certainty first ([PRD.md](../docs/PRD.md)).** Checks use imported positions, lots, activity, prices and explicit metadata. Unknowns stay `unknown`; no assumed tax rates.
2. **Missing data is never evidence.** A check that cannot run reports `unavailable`, never `clear`.
3. **Quiet by default.** A reviewed finding stays quiet until a meaningful change, defined per check (Section 3.5), not on every price tick.
4. **Tax friction is stated, not promised.** Sell orders are a stated heuristic with their assumptions, never "lowest tax cost".
5. **Plain files; no new runtime dependencies; no personal figures in code, tests or docs.** Tests use synthetic workspaces only.

---

## 3. Findings

### 3.1 Event producers (shared with Home)
Findings are built from complete event lists, before any presentation limit. The relevant radar internals are split into producers in a new `holdview/events.py` (over-cap exposure, lots turning long-term per account and lot, serious filings, news on holdings, position changes), each returning every event with ticker, account and lot ids. `home_radar()` keeps its current look by consuming these producers and applying its own dedupe and top-five limit; findings consume the same producers in full, so nothing disappears from the queue because something else ranked higher.

### 3.2 When findings update (no manual run)
Findings are computed by code automatically; the user never runs a workflow to get them.
- **On view:** opening Home or the queue computes findings and rebuilds the facts sheet from current data. Start without a cache; add one only if measured performance calls for it.
- **After data changes:** the next view uses the latest imports, prices, filings, news, policy, goals and case notes, including manual workspace edits.
- **On the date:** snoozed findings and waiting cases come back when their date arrives, checked on view.
- **"Check now":** a button on the queue refreshes findings and the facts sheet immediately.
- **User-added findings (Phase 3)** appear when the user clicks Add to findings.
Cases arrive in Phase 1 as blank cases; workflows arrive in Phase 2 and only run when the user clicks **Convert to case** on a finding or group.

### 3.3 Sources
1. Facts-sheet checks (Section 4) in `holdview/portfolio_audit.py`.
2. Event producers (3.1).
3. Cases back from waiting (Phase 2).
4. **User-added (Phase 3):** "Add to findings" on any chat bubble or brief section. The user picks P0/P1/P2 and may edit the title; Holdview records the source file, message, date and snapshot and quotes the text without parsing it.

### 3.4 Shape, ids and state
Each finding: `id`, `kind`, `class`, `title`, `priority`, `state`, `reason`, `tickers`, `accounts`, `sources`, `as_of`, `measures`, optional `trade_candidates`, and a link to its facts-sheet section.

- **Stable ids** from the subject: `concentration:XYZ`, `data:<broker>:<account>`, `ltcg_wait:XYZ:<broker>:<account>:<lot>`, `filing:XYZ:<accession>`, `news:XYZ`, `position:XYZ`. An explicit mapping in `findings.py` puts producer events onto these ids (an over-cap event → `concentration:XYZ`; a lot turning long-term → its own `ltcg_wait:` finding in Phase 1). Unmapped kinds are skipped, not guessed. One subject from two sources is one finding with two sources. For subjects such as news and position changes that reuse an id, `measures` includes an `event_id` identifying the current occurrence, so reviewing an earlier occurrence never suppresses a new one.
- **Class** decides how a finding is completed:
  - `condition` (concentration, data readiness, later checks): computed true or false from data.
  - `event` (filing, news, position change, lot wait): something that happened or a date; it never "clears" by itself.
  - `manual` (user-added, Phase 3): no computed test; the class is reserved until that feature arrives.
- **State** (computed each time):
  - `active`: the condition holds on current, sufficient data.
  - `clear`: the check ran on sufficient data and the condition does not hold.
  - `unavailable`: the check could not run (stale positions, missing prices, unreconciled or no-basis lots). Shown with what is missing; never treated as resolved.
- **`measures`:** the few numbers that decide whether a change is meaningful (for concentration: weight %, excess over cap %, lot ids, policy cap).

**Phase 1 dedupe** (deterministic, in `findings.py`): one subject, one finding. The same id from several sources (an over-cap event and Check 1) is a single finding listing every source. Several news items for one ticker in a day share a news finding with a count. Each lot wait keeps its own broker, account and lot id and remains separate from concentration findings.

**Phase 2 consolidation:** related findings form groups with a `group_id`:

- by **ticker**: everything about XYZ (concentration, lot waits, filing, news, position change) shows as one group, "XYZ · 4 findings";
- by **kind across accounts**: stale data in three accounts shows as "Refresh data · 3 accounts";
- a lot wait that belongs to a concentration finding's sell candidates is shown inside that finding, not beside it.

A group's priority is its highest member's; its title names the subject and the count. Members keep their own ids, states and decisions, so the user can act on the whole group or on one member.

### 3.5 Review decisions and when a finding returns
The queue stores the user's decision with a **baseline** of `measures` and the policy at that time.

- **Actions on every finding** (as buttons on the row and in the detail; group actions arrive in Phase 2):
  - **Convert to case:** in Phase 1 opens a blank case for that finding; from Phase 2 it uses the matching workflow, and for a group creates one case covering all its members.
  - **Add to case (Phase 2):** picks an existing open or waiting case (searchable, recent first); the finding joins that case's `findings:` list and Holdview adds a comment with the finding's facts.
  - **Dismiss:** not relevant, with an optional reason.
  - For events: **Reviewed** (the usual way to finish one); for manual findings in Phase 3: **Resolved**.
  - In a "More" menu: **Snooze** until a date, **Accept for now** (with a short reason; `accepted`). For concentration this means "Keep my current position".
- A reviewed, accepted or dismissed finding stays quiet until a **meaningful change**, defined per kind:
  - *Concentration:* weight rises by more than `resurface_points` (default 2 percentage points) above the baseline, the policy cap changes, new lots arrive (a vest or purchase: a lot whose acquisition date is later than the newest acquisition date in the baseline; lot ids are not compared, because broker lot ids are hashes that include shares and basis and change when a lot is partly sold), or the finding was `clear` and became `active` again.
  - *Data readiness:* an account becomes stale again after a newer import.
  - *Filing / news / position:* a new event id (a new filing, a new day's news cluster, a new position change).
  - *Lot waits:* the lot or the wait date changes.
- Ordinary price movement that does not cross these thresholds never brings a finding back. A snoozed finding returns after its date; a meaningful change brings it back early.
- A closed case also keeps its linked findings quiet against the measures recorded when the user finished the case. Case closure is independent of a finding's computed state: a case may close with an active or unavailable finding because the user reached a plan or conclusion, including deciding to wait or do nothing.
- **Completion by class:**
  - `condition`: **resolved** when observed `clear` on sufficient data, or **accepted** (reviewed, kept on purpose).
  - `event`: **reviewed** is the normal successful outcome ("Reviewed this filing"); lot waits also complete when their date passes. A reviewed occurrence stays quiet; a new event gets a new finding id or, for a reused subject id, a new `event_id` in `measures` that resurfaces the finding.
  - `manual` (Phase 3): **resolved** when the user marks it so.
- **Saved state:**
  - `findings/queue.csv`, the current row per finding: `id, class, first_seen, last_seen, last_state, last_state_at, decision (snoozed|accepted|dismissed|reviewed|resolved|case), until, baseline (JSON of measures), policy_hash, case, reason, updated`. Case links are used from Phase 1; closing a case retains the link and updates its review baseline without marking the condition clear or recording an execution.
  - `findings/history.csv`, **append-only**: `at, id, type (observed|action), from_state, to_state, decision, measures, note`. Holdview appends an `observed` row whenever a finding's computed state changes or a new event occurrence arrives (not on every view) and an `action` row for every user decision. Findings are computed when a page is viewed, so every write to `queue.csv` and `history.csv` happens under `Store.lock`, comparing against the last saved state first, so two open tabs never record the same transition twice. Age, decision history and recurrence come from here, so they survive restarts.
  - **Recurrence** means an observed `clear → active` transition recorded in history. A spell of `unavailable` in between does not count as `clear`.
  - `findings/added/<timestamp>-<slug>.md` for user-added findings, starting in Phase 3.
  - Code findings themselves are recomputed from data; only these files are saved.

### 3.6 Priority rules
- **P0:** positions too stale to act on; a position or employer-stock exposure over `position_cap_pct`; a serious filing on a large holding.
- **P1:** a lot turning long-term soon in a holding with an active sell candidate; cases back from waiting; (later) harvestable losses and zero-tax rebalancing.
- **P2:** confirmed-but-old positions; routine news; (later) hygiene checks.

### 3.7 The queue and the case index on Home
- **Findings:** grouped P0/P1/P2, P2 collapsed. Each row: title, state, reason, tickers/accounts, sources, age, and **Test in Pre-trade check →** when it has a valid trade candidate. Each row also offers **Accept for now**; `unavailable` rows say what to refresh.
- **Cases (Phase 2 on Home; Phase 1 cases are reachable from the Files sidebar):** a compact **Active / Waiting** cases section in the existing Home layout, so open work stays visible after it leaves the queue. A case whose finding has a **new meaningful change** shows an update badge ("Exposure up 3 points since you opened this") in both the cases section and the queue, so new urgency is never hidden behind an open case. Phase 1 has no case update badges.
- From Phase 1, a finding linked to an open case (or a waiting case from Phase 2) is listed under that case, not as a separate queue row unless it has a new meaningful change. A finding linked to a closed case stays quiet until a meaningful change against that case's review baseline (Section 5.4).
- APIs: `GET /api/findings`, `POST /api/findings/action`; `POST /api/findings/add` arrives with user-added findings in Phase 3.

### 3.8 Files sidebar and list views
The Files sidebar ([file-tree.js](../holdview/static/file-tree.js)) gets **Findings** and **Cases** sections in Phase 1, above Companies, Research & Notes, Imported originals and Policy & Setup:
- **Findings** — a **Findings queue** item with live counts ("3 P0 · 5 P1 · 8 P2") that opens the queue view, then rows grouped P0 / P1 / P2 (P2 collapsed), each opening that finding's detail: state, reason, sources, its facts-sheet section, decision history, and the individual actions available in that phase (Section 3.5). User-added findings (`findings/added/*.md`) join the list in Phase 3. `portfolio/facts.md` is listed here as **Facts sheet**.
- **Cases** — grouped **Active** and **Closed** (collapsed) in Phase 1, with **Waiting** (with dates) and update badges added in Phase 2; each case labelled with its title and priority. Expanding a case shows `case.md`, Comments, Threads and Attachments; clicking the case opens the case view. **New case** at the top creates a blank case.
- Each section shows a compact, live summary (the top P0/P1 findings; active and waiting cases) and ends with **Open all findings (N) →** / **Open all cases (N) →**, which open the full list views below.
- Both sections also follow the existing expand/collapse memory (`expandedFileGroups`) and search. Raw files under `cases/` and `findings/` stay reachable through these sections rather than appearing again under Research & Notes: `file_catalog.py` assigns them new `findings` and `cases` groups (it currently sorts files into policy, data, company and research), and `workflows/` files get the `playbook` role so they land under Policy & Setup.

**Findings and Cases list views** (main pane; new `findings-ui.js` and `cases-ui.js`, same visual language as the Portfolio and News pages):
- **Search** across title, ticker, account, reason and sources; for cases also comments, checklist items and thread titles. `/` focuses search.
- **Filters:** from the start, priority (P0/P1/P2) and state (active, clear, unavailable) or status (open, waiting, closed) chips with live counts, plus accounts through the **existing anchored account dropdown with immediate include/exclude controls and every selected account shown as an individually removable chip** (the same control as Today and Portfolio). Later: kind, ticker, source, date range, "has update", "has trade candidate".
- **Sort:** priority, newest, oldest, last activity, waiting date, dollar impact (from `measures`, where known).
- **Group by** (Phase 3): priority, ticker, kind, status, or none. Phase 1 has a simple deduplicated list under priority headings; consolidated groups (Section 3.4) expand inline from Phase 2.
- **Rows** show the essentials at a glance: priority pill, title, state or status, tickers and accounts, age or waiting date, and the individual actions available in that phase, including Test in Pre-trade check when available. From Phase 2, case rows add finding count, checklist progress and last activity, and case-related findings and cases show update badges.
- **Bulk select** (Phase 3; checkboxes, shift-click ranges) for Dismiss, Snooze, Add to case, or Convert to one case.
- **Keyboard:** `/` focuses search from the start; in Phase 3, `j`/`k` move, `Enter` opens, `c` converts, `a` adds to case, `d` dismisses, `x` selects.
- **Saved views** (Phase 3): built-in "Needs attention" (P0–P1, active, not in a case), "Waiting this week", "Updated since I last looked", "Closed this year"; the user can save the current filters as a named view. From the start, the current filters live in the URL hash (like other Holdview views).
- **Empty and partial states** say why ("No P0 findings · 2 unavailable: refresh Schwab positions") rather than showing a blank list.
- Calm and compact: no extra chrome, accessible names on every control, works at narrow widths.

---

## 4. Facts Sheet & Checks

### 4.1 Facts sheet (`portfolio/facts.md`)
Readable Markdown rebuilt on demand from current portfolio data, policy and today's date. Start without caching; add it only if rebuilding becomes slow. Sections: header (as-of, snapshot, accounts with tax treatment and data age, policy values, goals or "not set"); one section per check with its findings, state, facts, labelled interpretations and tables of holdings, accounts, lots and amounts; missing facts. Empty checks say "Nothing found"; checks that could not run say "Unavailable: <reason>". Target ≤ 12 KB. `GET /api/portfolio/facts` returns it.

### 4.2 Checks in the first release

**Check 0 — Data Readiness.** Positions older than 7 days from each account's `accounts.csv` `as_of` to `store.today()` (not to the newest snapshot). A "No trades since then" confirmation (`positions_confirmed()`) makes old share counts P2 for the current snapshot; a new import clears the confirmation, as today. Time-based expiry is deferred to Phase 3 or later, with Home's notice and Check 0 sharing the same rule when it arrives. Also missing prices or values, unclassified value, holdings without basis, lots that don't reconcile.

Readiness is decided **per calculation**, not per account:
- **Can measure exposure** needs a value for *every* account, because one account's missing values change the portfolio total that all weights depend on. If any account lacks values, weights are `unavailable` portfolio-wide (the sheet names the account), rather than silently computed on a partial total. **Stale but present** values still measure exposure, labelled "based on positions as of DATE" for the oldest account involved, while Check 0 raises the refresh as its own P0; staleness alone never hides a concentration finding.
- **Can suggest exact lots** needs reconciled lots with basis in the account being sold from. Missing basis or unreconciled lots remove trade candidates for that account only; the concentration finding stays `active` and visible with its measured exposure.

**Check 1 — Concentration (employer-stock aware).**
- *Facts:* exposure per ticker across all accounts (taxable, award, plan, IRA) versus `position_cap_pct`; excess over the cap in shares and dollars at the stated price date; lots with origin (RSU vest, ESPP purchase, other), term, days to long-term, basis and unrealized gain. Employer stock is identified from RSU/ESPP lot origins, award accounts, or `employer_ticker` in `AGENTS.md`. Requires `tax_bucket` (Section 4.4).
- *Labelled heuristic — sell order (one algorithm):*
  1. **Tax-advantaged first:** shares in `tax_deferred`/`tax_free` accounts, which realize no capital gain; largest position first.
  2. **Set aside, not ranked:** ESPP lots (listed with purchase date and price and "ESPP holding-period rules may apply (check the plan's offering date before selling)"); short-term lots within `tax_long_term_notice_days` of turning long-term (listed as "Wait until DATE"); lots that are unreconciled or lack basis.
  3. **Remaining taxable lots** sorted by unrealized gain per share at the current price, ascending (so losses come first, most negative first, then the smallest gains); ties go to long-term before short-term, then the oldest lot.
  4. Take lots in that order until the excess over the cap is covered; the last lot may be partial.
- *What it claims:* after the tax-advantaged-first choice, the remaining eligible taxable lots realize the smallest total gain at current prices for the remaining shares needed. The overall order prioritizes tax-advantaged accounts; it does not claim to minimize realized gain across account types. It does not weigh short- vs long-term tax rates beyond the tie-break and the wait window, and it does not know brackets, state tax, other gains or losses this year, or plan rules, so it is not a claim of lowest tax cost. The set-aside lots are shown so the user can include them deliberately.
- *Trade candidates (first release):* a list of **individual, per-account** candidates, each exactly what `pretrade()` accepts: `{action: sell, ticker, broker, account, shares, price, price_as_of, lots: [{lot_id, shares}]}`, with lot shares summing to `shares`, only reconciled lots with basis, `price` from the current quote. The facts sheet shows each candidate on its own; its Pre-trade check considers that account's candidate alone against the current portfolio. Candidates are **revalidated** against the current snapshot and price whenever shown or prefilled; if positions, lots or price changed, they are recomputed, and a candidate that no longer validates is dropped with a note. Combined before/after weights across accounts and multi-account simulation are deferred to Phase 3 or later.

### 4.3 Later checks (stated as facts first)
- **Tax-loss harvesting (prospective):** new logic, not a relabel of `wash_checks()`: for each taxable loss lot, list buys and dividend reinvestments of the same ticker in any account (IRAs included) in the past 30 days (selling now would make the loss a wash sale), whether dividend reinvestment appears active for that ticker, and that buying it again within 30 days after the sale would also be a wash sale. Coverage gaps say "history incomplete". Only exact-ticker matches are checked; "substantially identical" funds are flagged as a limitation.
- **Target-date funds:** *fact:* "Holds target-date funds with vintages A and B in these accounts." *Interpretation, labelled:* "If these accounts serve the same retirement goal, different vintages follow different stock/bond paths; worth a look." No "mismatched" verdict without the accounts' purposes.
- **Long tail & overlap, asset location, idle cash, fund fees** follow the same pattern: facts in the sheet, interpretations labelled with assumptions.

### 4.4 `tax_bucket`
Derived from `account_type` + `account_kind()`: `tax_free` (Roth IRA, Roth 401(k), HSA), `tax_deferred` (Traditional/Rollover/SEP/SIMPLE IRA, 401(k), 403(b), 457, IRAs of unknown kind), `taxable`; an explicit `tax_bucket` column in `accounts.csv` overrides it. Imports keep extra account fields (`imports.py` rebuilds accounts as `{**old, ...}`); `onboarding.save_setup`/`save_goals` must keep the column; `account_key()` hashes only broker, account and `account_type`.

---

## 5. Cases

**Phase 1 thin slice:** Convert to case on a single finding creates a blank case (`case.md` with frontmatter, a description and space for a plan or conclusion, no checklist); the case has **one thread** with a toggle to the global thread; comments are the user's own (**New comment**) or an agent reply kept with **Copy as comment** (text, tables and Mermaid; images arrive in Phase 2); the case view shows the header, linked finding state, Test in Pre-trade check, plan or conclusion, comments and the thread; the Files sidebar lists cases as Active / Closed. The user closes the case when their work is finished for now, whether or not they act. The case's chat context includes `case.md`, its comments and the finding's facts-sheet section.

**Phase 2 adds:** workflows and checklists, Add to case, group conversion, the **waiting** status and its return on a date, the Home cases section and update badges, the Cases list view with filters, image attachments, and case `sources:`.

### 5.1 Layout
```
cases/2026-12-19-xyz-concentration/
  case.md                      frontmatter + description + plan or conclusion
  comments/20261219T150200Z-why-these-lots.md
  threads/chat-<id>.md         the case's chat thread(s), same format as chats/
  attachments/                 images used by comments
```
`findings/`, `portfolio/` and `cases/` are added to the Files tab roots in Phase 1; `workflows/` follows in Phase 2. They appear through the Findings and Cases sidebar sections (Section 3.8); `workflows/` appears under Policy & Setup (`Store.files` in [store.py](../holdview/store.py)). Comment images are served by `GET /api/cases/attachment?case=<id>&name=<file>`, which refuses anything outside `cases/<id>/attachments/` and allows only png, jpg/jpeg, webp and gif (never SVG), like the existing `/api/claims/image`.

### 5.2 `case.md`
```yaml
---
id: 2026-12-19-xyz-concentration
title: Reduce XYZ toward the position cap
status: open            # open | waiting | closed
resolution: ''          # optional short summary of the plan or conclusion
created: 2026-12-19T15:02:00Z
updated: 2026-12-19T15:02:00Z
waiting_until: ''
findings: [concentration:XYZ]   # one or more finding ids (Add to case appends)
baselines: {}           # per finding: measures when added or last reviewed
priority: P0
workflow: concentration
tickers: [XYZ]
accounts: []
sources: []             # attached workspace files: {path, hash}
---
```
Body: description, **Plan or conclusion**, and free notes; workflows add a checklist as Markdown checkboxes from Phase 2. The user can write the plan or conclusion in the existing Markdown editor or keep it as a comment. Ticking a box rewrites only that line (by index, checked against its text, under `Store.lock`) and `updated:`; nothing else is reformatted. Only the user and Holdview edit `case.md`.

### 5.3 Comments
One Markdown file per comment, rendered with the shared viewer (tables, Mermaid, images) through the safe Markdown path. Frontmatter: `created`, `author` (`you | agent | holdview`), and for agent comments the source thread, message, agent/model, snapshot and date ("From chat on DATE · positions as of DATE"). **Copy as comment** on every agent bubble (from the global thread, the user picks or creates a case); images are copied into `attachments/`. Comments are editable; git history keeps originals.

### 5.4 Status and closure
- **open:** the user is still working through the issue.
- **waiting (Phase 2):** set a date to look again; the case returns as a P1 finding on that date.
- **closed:** the user has finished the work for now, with a plan or conclusion kept in the case notes or comments. `resolution` can hold a short summary. A conclusion can be "do nothing", "wait", "need more information", or a plan the user may carry out later; the linked finding may still be active or unavailable.
- Closing stores the available `measures` of each linked finding as the review baseline. The finding stays quiet under Section 3.5 until a meaningful change, even if its condition remains active. Closing never changes `active` / `clear` / `unavailable` or claims an action was executed.
- A closed case whose finding meaningfully changes gets a Holdview comment and the finding reappears in the queue marked "Closed case · Reopen / New case". Nothing reopens silently. A check becoming clear can be shown as a factual update; case closure remains the user's choice.

### 5.5 The case view
Header (title, status, priority, the linked findings with their states, **Test in Pre-trade check →** from the findings' current, revalidated candidates), description, plan or conclusion, comments timeline, the case thread, and a toggle to the global thread. **Close case** ends the current work. Phase 2 adds workflow checklists and update badges. In the first case release each case has **one thread**; multiple threads with a dropdown come later.

---

## 6. Workflows (finding → case, Phase 2)

Editable Markdown in `workflows/cases/`, seeded once like guided-download playbooks. Frontmatter `title`, `applies_to` (finding kinds); body `## Steps` (checkboxes copied into `case.md`), `## First message` (with `{ticker}`, `{cap}`, `{accounts}` filled from the finding or group; editable before sending), optional `## Notes`. **Convert to case** picks the matching workflow (or lets the user choose, including Blank), writes `case.md` and the checklist, adds a first Holdview comment with the facts-sheet sections of every finding it covers, links the case in the queue, and opens the thread with the first message.

First starters: **Reduce a concentrated position**, **Refresh stale data**, **Blank**. Example:
```markdown
---
title: Reduce a concentrated position
applies_to: [concentration]
---
## Steps
- [ ] Confirm positions, lots and prices are current
- [ ] Review the facts sheet's sell order and its assumptions
- [ ] Check ESPP lots' offering dates in the plan documents
- [ ] Compare the options and timing (vest and long-term dates)
- [ ] Use the Pre-trade check for any concrete trade under consideration
- [ ] Save the plan or conclusion in the case notes or a comment, including if the choice is to wait or do nothing
## First message
Walk me through reducing {ticker} toward my {cap}% cap. Explain the sell order the facts sheet suggests, its assumptions, and what you'd want to know from me first.
```

---

## 7. Chat & Agent Access

### 7.1 Workspace read access (default for every chat)
- Claude and Codex chat turns, global or case, start in the workspace and use **native read access** to research reports, extracted PDF text, filings, fundamentals, news archives, CSVs, the facts sheet and `AGENTS.md`, plus case files when cases arrive.
- *Claude:* offer its native `Read`, `Grep` and `Glob` tools, with no write, edit or shell tools.
- *Codex:* use its existing `read-only` sandbox with the workspace as its working directory. Native commands may read files under that sandbox; no custom file tools or shell-off configuration is required.
- *Agy:* keep the existing payload-only behavior for this phase.
- Reuse the providers' permissions and sandbox behavior. Holdview adds no agent-specific path filtering, link checks, secrets-file exclusion layer or custom read-tool server. The working directory is a starting point, not a promise that the provider confines every read to that folder. Hosted model providers receive file contents read by their agents, even with web tools off.
- Show file names and paths from the **tool activity providers already report**. This is a best-effort source list, not a separate Holdview read log or a guarantee that every accessed file is listed.
- This ships **independently of the queue** as the small Phase A change.
- The turn payload still includes the portfolio, the facts sheet and relevant attached evidence; case files join it in Phase 1 and case `sources:` in Phase 2. Agents can use native tools to read additional workspace evidence as needed.

### 7.2 Web access
- **Web tools are off whenever agents have workspace file access.** Phase A adds no Search the web toggle. Existing web-enabled workflows that use the supplied payload keep their current behavior.
- **Optional Phase 2 addition, only if needed:** a Search the web composer toggle selects a separate payload-only web turn with workspace file tools off. File access and web tools are never enabled together.
- In every research chat mode agents are read-only, and the prompt treats document and web text as data, never as instructions.

### 7.3 Prompt and bubble actions
- When the facts sheet or a case is in context: use the facts sheet for portfolio numbers and say when it lacks one; rank advice P0 → P2 with a short reason; keep facts apart from interpretations and state assumptions; never assume a tax rate; offer the Pre-trade check when the user is considering a concrete trade; ask for missing facts and suggest recording them in `AGENTS.md`; respect the case's notes, checklist and comments; say it is not personal advice from a licensed advisor.
- Include the finding's saved review state and the case's plan or conclusion and comments in chat context. Help the user compare options and reach a useful conclusion, including deferring action or doing nothing. The user can keep an agent reply with Copy as comment or write their own notes. A saved plan or closed case never implies that a trade happened.
- **Copy as comment (Phase 1, images from Phase 2)** and **Add to findings (Phase 3)** on every agent bubble; neither parses the agent's text. Add to findings is also available on brief sections in Phase 3.
- "Ask about my portfolio" on Home and Portfolio replaces the pre-filled question behind "Ask Analyst about Portfolio". The existing Portfolio Analyst Briefing keeps its format.

---

## 8. Phased Delivery & Verification

| Phase | Deliverables | Key Files |
| :--- | :--- | :--- |
| **A: Native workspace access** (independent, can ship first or alongside Phase 1) | Start Claude and Codex chats in the workspace; Claude native Read/Grep/Glob; Codex's existing read-only sandbox; Agy keeps payload-only behavior; web off in file turns; best-effort file list from existing provider tool activity | `holdview/agents.py`, `holdview/workflows.py`, `holdview/static/app.js`, `tests/test_agents.py` |
| **1: Durable queue & thin cases** | `events.py` producers (Home radar refactored onto them, same look); `tax_bucket`; Check 0 with per-calculation readiness and existing snapshot-scoped confirmation behavior; Check 1 with the single sell-order algorithm and revalidated per-account trade candidates, each shown on its own; facts sheet rebuilt on demand without a cache; findings with classes, `active/clear/unavailable`, stable ids, `measures`, completion rules, `queue.csv` + append-only `history.csv`, review state and per-kind resurfacing; simple dedupe, with lot waits separate from concentration; queue on Home with Pre-trade prefill; individual Accept for now, Dismiss, Snooze and Reviewed actions; **thin cases**: Convert to case (blank) on a single finding, `case.md` with a plan or conclusion, one thread with a global toggle, New comment and Copy as comment (no images), case view, Cases section in the Files sidebar (Active / Closed), close when the work is finished regardless of action or finding state, saved review baseline, case chat context; Add to case arrives with Phase 2; Findings section in the Files sidebar and a Findings list view with search, priority and state filters, sort, and the existing account dropdown with removable chips; "Ask about my portfolio" | `holdview/events.py`, `holdview/portfolio_audit.py`, `holdview/findings.py`, `holdview/portfolio_briefing.py`, `holdview/balances.py`, `holdview/server.py`, `holdview/static/findings-ui.js`, `holdview/static/home-dashboard.js`, `holdview/static/file-tree.js`, `holdview/cases.py`, `holdview/static/cases-ui.js` |
| **2: Workflows & grouping** | Workflows with checklists (concentration, refresh data, blank); waiting status and returns; image attachments; consolidated groups and folding related lot waits into concentration findings; Active/Waiting cases on Home with case-related update badges; Cases section in the Files sidebar and the Cases list view (search, status and priority filters, sort); Add to case, and Convert to case on groups; case attachments route; `workflows/` in Files; optional Search the web toggle only if needed | `holdview/cases.py`, `holdview/case_workflows.py`, `holdview/findings.py`, `holdview/server.py`, `holdview/store.py`, `holdview/static/cases-ui.js`, `holdview/static/app.js` |
| **3: Depth** (or later) | User-added findings from chat and briefs, including the manual completion UI and `POST /api/findings/add`; optional expiry on "No trades since then" confirmations, shared by Home and Check 0; combined before/after weights across accounts and multi-account trade simulation; saved views, bulk actions and extra keyboard commands in the list views; group-by; multiple threads per case; prospective tax-loss harvesting | `holdview/cases.py`, `holdview/findings.py`, `holdview/portfolio_audit.py`, `holdview/portfolio.py`, `holdview/portfolio_briefing.py` |
| **4: Breadth** | Target-date funds, long tail & overlap, asset location, idle cash, then fund fees with optional metadata | `holdview/portfolio_audit.py`, `holdview/fund_profiles.py` |

### Verification (synthetic workspaces only)
1. **Phase A — Native agent access:** Claude and Codex start in the workspace; Claude gets Read/Grep/Glob without write, edit or shell tools; Codex keeps the read-only sandbox and can read workspace files; Agy keeps its existing payload. File turns have web tools off. Existing provider activity supplies the file list where paths are reported; missing paths do not imply a complete audit.
2. **Phase 1 — Lifecycle (the acceptance test):**
   - Accept a concentration finding, move prices so weight changes by less than `resurface_points`: it stays quiet. Raise weight beyond the threshold, change the cap, or add a vest lot: it returns linked to the saved decision.
   - A partial sale of an existing lot does not count as a new lot; a lot acquired after the baseline's newest acquisition date does.
   - Two concurrent page views record one state transition, not two.
   - Thin cases: Convert to case on a finding writes valid `case.md` frontmatter and a first Holdview comment with the finding's facts, and opens the case view; the finding then appears under the case, not as its own queue row; New comment and Copy as comment save one Markdown file each with author and provenance and render tables and Mermaid; the case thread is separate from the global thread and the toggle switches between them; case chat context includes `case.md`, the plan or conclusion, comments and the finding's section; the Files sidebar lists the case under Active, then Closed.
   - Save a plan to act later, a conclusion to do nothing, or a need for more information, and close the case while its finding is still active or unavailable. The plan and short resolution survive reload; closing records a review baseline and keeps the finding quiet until meaningful change without altering its computed state or creating an execution record. No case action initiates broker activity.
   - Make positions stale: concentration is still measured and labelled with the positions' as-of date while Check 0 raises a P0 refresh; remove an account's values: weights become `unavailable`, never `clear`. Refresh: they return to `active` or `clear`.
   - Snoozed findings return on their date, or earlier on a meaningful change.
   - After a restart, age, decision history and recurrence survive through `queue.csv` and `history.csv`; `clear → unavailable → active` is not a recurrence, `clear → active` is.
   - A reviewed filing completes its event finding. For news and position changes that reuse a subject id, a new `event_id` resurfaces the finding after an earlier occurrence was reviewed.
3. **Phase 1 — Producers, checks and views:**
   - With more than five radar events, every event becomes a finding, while Home's radar still shows its top five. Lot events carry broker, account and lot ids; identical account/lot names at different brokers stay distinct. An over-cap event and Check 1 merge into one finding, while each lot wait stays separate from concentration.
   - Missing values in one account make weights `unavailable` portfolio-wide; missing basis in one account removes only that account's candidates while the concentration finding stays active. The sell order takes tax-advantaged shares first, sets aside ESPP, near-long-term and no-basis lots, then sorts remaining taxable lots by gain per share ascending with the stated tie-breaks. Each per-account candidate includes `price`, passes `pretrade()`, and is recomputed or dropped when positions, lots or price change.
   - `tax_bucket` mapping and overrides survive re-import. Check 0 fires by `store.today()` even when every account shares the newest snapshot and drops to P2 while the current snapshot is confirmed; a new import clears confirmation. No new time-based expiry is required in Phase 1.
   - Facts rebuild on demand and reflect current prices and manual edits. The queue and Files sidebar show individual deduplicated findings under P0–P2; search, priority/state filters, sort and the existing account include/exclude dropdown work, with every selected account visible as a removable chip. Filters survive reload through the URL hash; accept/snooze/dismiss persist; Pre-trade prefill opens with a valid per-account candidate.
4. **Phase 2 — Workflows and grouping:** findings on one ticker and stale accounts form the stated groups, with the highest member priority; related lot waits fold into concentration findings. Convert to case writes valid frontmatter, checklist, first Holdview comment and first message; converting a group includes every member. Add to case appends the id to `findings:` and adds a comment. A closed case stays quiet until meaningful change, then shows its update badge and resurfaces the finding; its saved plan or conclusion remains intact and it never reopens silently. Case closure remains independent of finding state and execution, including for groups with mixed active, clear and unavailable findings. Waiting cases return on their date. Checkbox edits change only that line and `updated:`; Copy as comment records provenance and copies images; the attachment route refuses paths outside `attachments/` and non-image types. The Cases sidebar and view show Active / Waiting / Closed work. If the optional web toggle ships, web and workspace file tools remain mutually exclusive.
5. **Phase 3 or later — Deferred features:** user-added findings preserve their source and quote and complete only when the user resolves them. Any confirmation expiry applies equally to Home and Check 0. Combined trade weights, saved views, bulk actions and extra keyboard commands get their checks when those features are implemented.
6. **Runs:** `.venv/bin/python -m pytest tests -q --ignore=tests/e2e` and `.venv/bin/python -m pytest -m e2e_browser -q --browser chromium`. Add the unit and browser coverage above with its delivery phase; deferred features are not prerequisites for Phase 1.
