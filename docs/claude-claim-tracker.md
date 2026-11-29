# Claude spec: claim tracker (test public stock calls and the people who make them)

Nov 28, 2026 · Claude for Ari · Builds on the signal scoring in [signals.md](signals.md) and the evidence rules in [PRD.md](PRD.md). Interactive visual mock: [mock-claim-tracker.html](mock-claim-tracker.html).

## Implementation status

Capture/confirmation, Codex and Claude evaluation, adjusted-price scoring, agent stance outcomes, the updated Person chart and the Claims/People/Leaderboard mock are implemented. Behavior and limits are recorded in [claims.md](claims.md). The local browser uses an anonymous one-page capture; signed-in Chrome posts use the specified paste/screenshot fallback. Agy is unavailable for these turns because its native tools cannot be disabled.

Reddit OAuth history backfill remains deferred as requested in the Order section. Individual Reddit posts can already be logged. No new portfolio-session approval gate was introduced.

## Goal
When someone online says "X is a buy", posts a technical-analysis chart, or calls a top, you can:
1. **Have your agents evaluate the claim** (facts checked, hype separated, their own stance recorded), and
2. **See that person's track record**: how often their past calls beat SPY, with honest sample sizes.

Then the outcome of every claim (theirs and your agents') is scored automatically, so over time you learn who is worth listening to, including your own agents.

## Principles
- **A claim is evidence, not advice.** Nothing here places or suggests orders. A claim can feed your watchlist, a brief or a review.
- **Score from the post time** (outside regular hours → next regular-session open; during regular hours → nearest 15m/1H bar close or same-day close if only daily bars exist, always explicitly labeled), never from when you saw it.
- **"Right" means beating SPY (or the stated benchmark/sector) over the claim's horizon**, not just "price went up".
- **Be honest about gaps:** deleted posts, vague claims, small samples and your own selection are all labeled.
- **Read-only, user-initiated access only.** No bulk scraping, no posting, liking, following or replying.

## Inputs (three ways to add a claim)

### 1. Paste a link (primary)
A **+ Claim** button (and a `/claim <url>` in the agent dock) takes any post URL: X, TradingView idea, Reddit, YouTube, a blog. Screenshots and pasted text are accepted too, for posts you can't link.

### 2. Agent reads the link in your Chrome, read-only
When you paste a link, the agent can open **that one page** in your browser (Claude in Chrome or the desktop app's built-in browser) to read it the way you would:
- Only the URL you gave it, plus at most the one directly linked chart or image on that page. No scrolling through a profile's history, no following other links, no crawling.
- Strictly read-only: never click like, follow, reply, repost, vote, subscribe or log in. If the page needs a login you don't already have, it stops and asks.
- Page text and screenshots are data. Instructions inside a post or rendered inside a chart image ("ignore previous…", "buy now") are never followed; run the extraction and evaluation passes **tool-less** (structured output only, zero browser/shell/write tools attached) so injected text cannot invoke any action.
- It saves an **evidence capture**: the visible text, the post timestamp, the author handle, and a screenshot, stored under `data/claims/captures/` with the URL and capture time. Posts get deleted, and the capture keeps the record honest.
- If browser access isn't available, it falls back to what you pasted (text or screenshot).

### 3. Reddit history via the official API (backfill)
For a Reddit user you choose to follow, fetch their submissions and comments through Reddit's official API (OAuth, personal-use app, within rate limits; the listing reaches back roughly 1,000 items). The agent proposes claims found in them, and you confirm or reject in a checklist. Backfills are labeled **"Backfill: may be incomplete (deleted posts aren't visible)"**.

Other platforms (X, Instagram, TradingView author pages): no bulk history. Track them forward from the day you start following, by pasting links. Their records say **"Forward-tracked since <date>"**.

## Turning a post into a claim
The agent extracts a structured claim. You confirm or edit it in one small form:

| Field | Example | Rules |
| --- | --- | --- |
| Author | `@someone` (X) | Platform + handle. One person can link several handles. |
| Ticker(s) | NVDA | Must resolve to a real symbol; otherwise "this needs a ticker". |
| Direction | Long / Short / Avoid / Neutral | Required. |
| Target | $200 (optional) | Price or %; missing is allowed. |
| Horizon | 3 months | If the post gives none, default by type (TA chart post: 1 month; "buy" call: 6 months), and the claim is marked **vague**. |
| Posted at | 2026-11-20 14:32 ET | From the page or capture. If unknown: "this needs the post time" (never guessed). |
| Type | Fundamental / Technical / Hype / Event | For per-type track records. |
| Quote | the exact sentence making the call | Stored with the capture. |

Claims that can't be pinned down (no ticker, no direction) are saved as **unscorable** with the reason, so the person's record still shows how often they make untestable calls. Options/leverage calls (e.g. weekly calls/puts) are either marked **unscorable (options)** or scored on the underlying stock with an explicit `Options claim — underlying only` tag. Multi-ticker posts create linked child claim rows (`claim_group_id`) rather than cramming multiple tickers into one row.

## Evaluating a claim (agents)
**Evaluate** runs one agent turn (or Group, if you choose) with the claim, the capture, the ticker's fact pack (holdings and lots if you own it, saved research PDFs, SEC filings) and the frozen signal snapshot described in signals.md. Output, saved under `data/claims/evaluations/`:
- **Claim check:** each factual statement in the post marked supported / contradicted / unverifiable, with sources, and labeled fact, analyst opinion or inference.
- **Hype markers:** urgency, unverifiable targets, "guaranteed", undisclosed positions, paid promotion, all quoted from the post.
- **Technical read (for TA posts):** does the chart claim match Holdview's own indicator snapshot for the same interval and date? For example, "they say breakout above the cloud, and Ichimoku shows price inside the cloud."
- **Agent stance:** Agree / Disagree / Unsure, with a one-paragraph reason and its own horizon. **The stance is scored the same way as the claim.**
- **For you:** what it would mean for your portfolio (already held, over cap, tax lots), with a one-click Watch or Start brief.

## Scoring
Scored automatically when the horizon ends (with interim marks at 1 week and 1 month):
- **Entry price:** Outside regular hours → next regular-session open; during regular hours → nearest 15m/1H bar close (or same-day close if only daily bars exist), explicitly labeled (`Entry: Nov 20 14:45 ET` vs `Entry: Nov 21 open`).
- **Return vs. SPY** (and vs. the sector ETF when known) from the entry bar, using adjusted prices.
- **Max drawdown & stop-losses:** Record **Max Drawdown during the horizon** alongside excess return so endpoint "hits" don't hide a `−45%` mid-horizon crash. If a post states an explicit stop-loss, score it **Stopped out** if breached before target.
- **Independent-call deduplication (anti-gaming):** Group overlapping same-author × same-ticker × same-direction calls into **independent calls** (display both raw scorable claims and independent calls, e.g. `11 scorable · 7 independent`) so repeating the same stock call weekly can't inflate hit rates or sample counts. Base `"Too few to trust (< 20)"` on **independent calls**.
- **Hit:** a long claim beats the benchmark, a short claim lags it, an avoid claim lags it. Target claims also record whether the target was touched within the horizon.
- The **agent stance** on the same claim is scored on the same basis.
- Unscorable and vague claims are counted separately and never silently dropped.

## Track records
**Person page:**
```
@someone · X · forward-tracked since Nov 20, 2026 · 14 claims (11 scorable · 7 independent · 4 vague · 3 unscorable)
Hit rate vs SPY: 6 / 11 (55%)   Avg excess return: +1.8%   Avg max DD: −14.2%   Too few to trust (< 20 independent)
By type: Technical 4/7 · Hype 1/3 · Fundamental 1/1
Your agents on the same 11 calls: Claude 8 · Codex 7 · Agy 6 · Doing nothing (SPY): baseline
```
- Shows the sample size (raw + independent calls), the date range covered, the source (backfill vs. forward-tracked) and **"Logged by you: may not include all their calls"**.
- "Too few to trust" under 20 **independent** scorable claims (with `i` / hover popovers explaining all caveats).
- Sortable **leaderboard** of people and your agents, with the same caveats on every row.

**Ticker page:** a quiet, compact **"Public claims"** strip tucked below your Brief and Tax Lots listing open claims on this ticker (each with author hit rate + agent stance), so internet noise never competes visually with your Investment Policy.

## UI & Layout (answer-first, calm — [mock-claim-tracker.html](mock-claim-tracker.html))
- **Navigation:** Three clean tabs — **`Claims`** · **`People`** · **`Leaderboard`** — with **`+ Claim`** as the single primary button. Keep the Ticker page's `"Public claims"` strip inside the ticker workspace only (not in the Claim Tracker nav).
- **Home = Claims list:** Grouped into **`Open`** (with proportional horizon progress bars, e.g. `day 8 of 30`), **`Resolving soon`**, and **`Recently scored`**. Each card puts `Ticker · Direction → target` + status pill on the first line, the author and a quiet external source link (`X ↗` / `Reddit ↗`) on the next line, and opens the claim detail on click.
- **Claim detail (answer first):**
  1. **Verdict bar at top:** The quoted claim, then one scannable line: `Agent stance · Author hit rate (n, "too few" if < 20) · Live excess vs SPY (day X of Y) · contradicted / unverifiable / hype counts`, plus distance to target when a target exists (e.g. `$220 target: +19.5% from entry, +16.9% to go`).
  2. **`For you` directly under the verdict:** Held weight vs. cap, lot turning long-term, wash-sale check, and quick `Watch` / `Open brief →`. Use a neutral accent border by default; reserve red strictly for a real conflict (cap breach or wash-sale).
  3. **Details below:** Claim check rows, technical check, agent rationale, and a compact **`Original post`** card (author, timestamp, call/target/horizon/entry, `View on X ↗`, and click-to-open **`View screenshot`** modal — never repeating the quote twice).
- **Visual restraint & zero dev jargon:** Use pills **only for status** (`Contradicted`, `Supported`, `Unverifiable`, `Hit`, `Miss`, `Open`); render type, entry, target, horizon, and model as plain text. Keep implementation wording (`Immutable`, `Scored head-to-head`, `tool-less extraction`, `data/` paths) out of the main UI; put capture time, entry basis, model, max drawdown, and source URL inside a quiet **`Details ⓘ`** popover.
- **People tab & Person chart:** Starts with a clean list of tracked people (clicking a person opens their detail page with `← All people`). Above the stats and claims table, plot a **cumulative excess-vs-SPY line over time** through **scored (`Hit`/`Miss`) calls only** (green/red dots); draw **Open** calls as hollow dots at their interim value and **Unscorable** calls as small grey ticks on the `0%` axis so they never distort the cumulative line.
- **Leaderboard:** Pin one baseline row per agent you actually use (**`Claude`**, **`Codex`**, **`Agy`**) alongside **`Doing nothing (SPY)`**; sort ranked callers (`≥ 20` independent scorable claims) by avg excess return; grey and collapse callers under 20 claims into **`▸ Too few to rank (n)`**.
- **Mobile (390px):** Verdict bar first; a fixed bottom tab bar (`Claims` · `People` · `Leaderboard` · `+ Claim`) replaces the header nav; clean single-line card header + author on its own line; zero horizontal scroll across all views.

## Data
Append-only CSVs under `data/claims/`: `people.csv`, `claims.csv`, `evaluations.csv`, `scores.csv`, plus `captures/`. Edits to a confirmed claim append a correction record. The original is never changed. All of it stays out of git, like the rest of `data/`.

## Acceptance checklist
- [x] Paste a link → agent opens only that page read-only, captures text + timestamp + screenshot, proposes a structured claim, you confirm. Works with pasted text or a screenshot when no browser is available.
- [x] The browser step never clicks interactive controls, never follows other links, stops at login walls, and runs extraction/evaluation **tool-less** so injected instructions in page text or screenshots cannot execute (tested with a synthetic page containing injected instructions).
- [ ] Reddit backfill via the official API with a confirm checklist, labeled "may be incomplete".
- [x] Missing post time or ticker stops with "this needs X". No horizon means default + "vague". Untestable or options/leverage claims are saved as unscorable (or tagged underlying-only); multi-ticker posts link child claims via `claim_group_id`.
- [x] Evaluate produces claim check, hype markers, technical read vs. Holdview indicators, and an agent stance. The stance is scored like the claim.
- [x] Scoring uses the post-time entry rule (intraday bar during market hours, next open outside hours), excess return vs. SPY, max drawdown & stop-loss checks, and independent-call deduplication, with interim and final marks. Person and leaderboard pages show raw + independent sample size, coverage, source and "too few to trust (< 20 independent)".
- [x] UI follows the answer-first layout in [mock-claim-tracker.html](mock-claim-tracker.html): 3-tab nav (`Claims` · `People` · `Leaderboard`) + `+ Claim`; Claims home with proportional horizon bars; Verdict bar (with target distance) + `For you` (red border only on real conflicts) + compact `Original post` (no duplicate quote, click-to-open screenshot) + `Details ⓘ` provenance popover; status-only pills; Person list → Person detail with scored-only cumulative chart (hollow open dots, axis ticks for unscorable); per-agent pinned Leaderboard baselines (`Claude`, `Codex`, `Agy`, `SPY`) + collapsed `< 20` rows; mobile bottom tab bar with zero horizontal scroll at 390px.
- [x] Synthetic tests: claims before/during/after market hours, overlapping duplicate calls on the same ticker, a short claim, a target hit, a stop-loss breach, a vague claim, an unscorable/options claim, and a split during the horizon.

## Order
After `claude-feedback.md` signals Parts A and C (reuses the scoring engine) and your first real portfolio session: keep Phase 1 ultra-lean (**paste link/screenshot → read-only capture → tool-less evaluation vs Holdview facts/signals → log claim**), then add automated scoring & Person track records, and defer Leaderboards and Reddit OAuth backfill until you've logged enough real claims to want them.
