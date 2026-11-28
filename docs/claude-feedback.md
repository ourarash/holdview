# Claude feedback: open items and the signals plan

Nov 28, 2026 · Claude review for Ari. Completed foundations, guided downloads and UI polish are recorded in [implementation-status.md](implementation-status.md). The proposals below remain open; [following.md](following.md) is deferred. Interactive visual mocks: [mock-signals-and-ops.html](mock-signals-and-ops.html) (Signals & ops) and [mock-chart-ux.html](mock-chart-ux.html) (Chart UX).

Rules carried over from the PRD: code does exact work, agents do judgment with sources; unknown input stops with "this needs X"; missing data is unavailable, never zero; nothing moves money without you. **Review cadence is configurable, not assumed.** You may check daily or intraday if the app proves useful, so every interval and trigger in this document is a setting.

**Latest UX preference (Ari):** items with an information icon open their explanation on click and have no hover text. This supersedes the hover-popover requirements below.

## Priority 0: before more features

### 0.1 Run the first real session (gate)
The journal contains only two test entries. Before building anything below, do one real session with real data: Inbox import → portfolio overview → evidence requests → review 3–5 holdings → log real decisions with real reasons. Write down every point of friction and fix those first. This is the only test of whether the app is useful.

### 0.2 Void records for the append-only journal
`data/journal/decisions.csv` has two `ORCL · hold · Testing` rows from development. The journal is append-only and the scorecard counts them.
- Add an append-only **void** record: `{void_of: <decision id>, reason, created, replaced_by?: <decision id>}`. Never edit or delete the original row. Support optional `replaced_by` when voiding a mistake and immediately re-logging the corrected decision.
- Voided decisions are hidden from Journal, Scorecard, "past decisions" in reviews and evidence ranking, with a "Show voided (n)" toggle.
- One-click **Void** on a decision, with a required reason.
- [x] Append-only voids, replacement links, default filtering and Show voided UI (149 backend/HTTP and 59 browser tests pass).
- [x] Voided both existing ORCL Testing entries through the shipped UI. Originals remain unchanged; Journal now shows 0 active decisions and Show voided (2).

### 0.3 Never test in the real workspace — implemented
- [x] E2E CLI guard rejects real paths, symlinks and workspaces outside an explicit temporary sandbox before Store initialization (151 backend/HTTP tests pass).

All development, manual QA and E2E runs use a demo or temporary workspace (`holdview --data /tmp/holdview-demo demo`), never `data/`. Add a guard: when `--data` is the real workspace, the E2E harness refuses to run. The UI shows a persistent **DEMO** badge in demo workspaces. In the real workspace it shows nothing.

## Priority 1: finish what exists

### 1.1 Phone access (FR32)

- [x] Holdview branding, phone instructions and allowed journal/void writes documented.
- [x] Live startup check: Tailscale connected; existing foreground HTTPS service detected and preserved. Added coverage for the current Tailscale Foreground configuration.
- [ ] End-to-end phone connection: blocked by the existing service on port 443; it was not stopped or replaced.
- `holdview/remote.py` was copied from Proseview and still says `proseview` in 9 places (docstring and error messages such as "run proseview --remote again"). Rename them to `holdview`.
- README: add a short **Phone access** section covering prerequisites (Tailscale on the Mac and phone, same account), `uv run --extra claude holdview --data data serve --remote`, what's blocked from the phone (imports, Inbox, PDF upload, Finder actions — and explicitly state whether journal writes/voids are read-only or allowed), and how to stop.
- Run it once for real and record the result. `implementation-status.md` still says a real Tailscale connection was never validated.

### 1.2 Code health — implemented

- [x] Extracted journal, data dialogs, ticker panels, PDF viewer and job progress modules; existing Home, portfolio and research modules remain separate. App orchestration is about 40 KB. Reformatted handwritten JavaScript with no lines over 160 characters. No intended behavior changes; all 152 backend/HTTP and 59 existing browser tests pass.
`holdview/static/app.js` is ~74 KB and still growing, with 77 lines over 400 characters across the static JS. The UI polish is implemented; the broader cleanup below remains open:
- Split `app.js` by view (home, portfolio, ticker, research, journal, dialogs) into modules of reasonable size.
- Reformat minified-style one-liners. No line over ~160 characters in hand-written code.
- No behavior change in this pass. Existing E2E tests must pass unchanged.

## Priority 2: product focus

Ranked by value with the real data, most useful first. Use this to decide what to defer when time is tight.
1. **Tax lots and wash-sale checks before trading.** This is the real-dollar value: unrealized losses, lots about to turn long-term, wash-sale windows.
2. **Concentration against your caps.** Cheap, exact, already catching real breaches.
3. **Decision journal + scorecard.** Slow payoff, and only if used.
4. **Bull/bear/risk reviews.** An occasional deep dive on a few holdings, not the core loop.
5. **Running locally on your subscriptions.** A property, not a reason to open the app.

Defer if needed: event studies, portfolio what-ifs, group chat, the Following feed.

## Priority 3: Signals (indicator gauge + action label)

### Goal
One glance per holding (and per watchlist ticker): how the price is behaving, what you might do about it, and why. It should be as easy to read as a dial, but honest about what it knows.

### What's wrong with a plain indicator vote-gauge (and how this design fixes it)
| Problem | Fix |
| --- | --- |
| Counting 10/20/50/100/200-day averages as separate "votes" fakes consensus. They mostly measure one thing. | Four distinct input groups, each shown separately. |
| Simple indicator rules have weak evidence on individual stocks. | Every reading is logged and scored per interval. The app shows its own track record. |
| It can't see your caps, tax lots or wash-sale windows. | A separate action label driven by your rules and events, with the gauge as one input. |
| A "Strong Buy" needle reads as an instruction. | Gauge wording is Weak ↔ Strong trend. Action labels use "Consider …". There is never "Buy now". |
| It can contradict the review. | Disagreements are stated in one line, never silently resolved. |

### Part A: Trend gauge (code only, exact)

- [x] Shared Decimal indicator modules for SMA, RSI, Bollinger, MACD, ROC and trailing-high/drawdown. Split adjustment and weekly/monthly aggregation use Decimal. Tested rising, falling, flat, missing and split-adjusted series (161 backend/HTTP tests pass). Chart and gauge now share this backend implementation; the duplicate browser indicator math was removed.
**Visual:** a semicircular dial, Weak ↔ Neutral ↔ Strong, in the app's calm style (not neon). Below it, four small labeled bars that explain the needle. There's an interval picker: 1m, 5m, 15m, 1H, 1D (default), 1W, 1M, with the last choice remembered per ticker.

**Inputs (each normalized to −1…+1, equal weight unless the scorecard later justifies otherwise):**
1. **Trend:** price vs. 50- and 200-period SMA (above both = +1, below both = −1, mixed = 0), plus the 50-vs-200 cross.
2. **Momentum:** MACD vs. signal line, plus rate of change over two lookbacks scaled to the interval (daily: 3-month and 12-month return).
3. **Stretch:** RSI(14) and position within Bollinger(20, 2). Oversold scores positive and overbought negative (mean-reversion reading). It's shown as its own bar because it often disagrees with trend, and that disagreement is information. **Polarity rule:** do not let a mean-reverting `Stretch` score silently cancel a clean breakout toward Neutral inside a *"Weak ↔ Strong trend"* needle—either keep the semicircular needle purely directional (**Trend + Momentum + Drawdown**) with **Stretch** as a clearly annotated companion bar/pill (`Overbought` / `Oversold`), or label the composite dial *"Technical posture"* and explicitly document Stretch's pull in the click-to-open details.
4. **Drawdown:** % below the trailing high for the window (daily: 52-week high), scored directionally: near the trailing high = `+1`, deep drawdown = `−1`.

**Rules:**
- Use the existing `technicals.indicators()` math and extend it where needed (rate of change, drawdown). One implementation feeds both the chart and the gauge.
- If there's not enough history for an input on the chosen interval, that bar shows **unavailable** and the needle uses the remaining inputs, with "3 of 4 inputs" shown. If fewer than 2 inputs are available, the gauge shows "Not enough history".
- **Intraday feed & freshness honesty:** Show the data timestamp, feed, and market status (`Yahoo · 1D · last bar Nov 27 close`; intraday shows exchange time plus `market closed` outside regular hours). Account for free-feed history caps (Yahoo limits `1m` to ~7 days and `5m`/`15m` to ~60 days, so 200-bar SMAs cleanly degrade to `unavailable`), keep intraday refresh manual or opt-in (no aggressive background polling), and label volume-source caveats if free IEX volume is used for VWAP or OBV.
- **Explain every number and color (`i` button):** Every gauge score, arc color band, input bar, mini-gauge, and action pill must expose a calm Proseview-style **`i`** info button that opens an explanation stating **Color meaning** (terracotta / neutral graphite / sage), **Why** (raw values, formula, timestamp), and **How to read it** (plain-English interpretation).
- **Breakdown & click-to-plot on chart:** Click the gauge to see a breakdown table of each input's raw value, its score, and the formula in one line. Clicking any input bar, breakdown row (`Trend`, `Momentum`, `Stretch`, `Drawdown`), or enabled Part E module pill jumps to **`Chart & Indicators`** and plots/highlights that exact overlay or sub-pane (`SMA 50/200`, `MACD`, `RSI + Bollinger`, `52w High`, `Ichimoku`, `Sequential (9/13)`, `ADX`, `ATR`, `VWAP`).

### Part B: Action label (rules + events + review, with the gauge as a tiebreaker)

- [x] Layers 1–2: exact position/sector cap checks, journal triggers and rechecks; header/table labels with click-to-explain details, tax-lot and wash-sale context. Cap breaches take precedence within the rules layer. 156 backend/HTTP and 60 browser tests pass.
**Labels:** Hold · Watch · Consider trim · Consider adding · Review now. Each comes with 1–4 "because" chips.

**Layers, in precedence order:**
1. **Your rules (code):** position or sector cap breach → Consider trim. A journal trigger hit (price or weight) → Review now. A recheck date passed → Review now. These can't be overridden by lower layers.
2. **Tax and execution context (code, never a direction by itself, always shown when a trim or sell is suggested):** "15 shares turn long-term in 14 days", "a sale at a loss inside the wash-sale window of a buy on Nov 3", "selling realizes a short-term gain of ~$X".
3. **Events (agent, sourced):** earnings miss or guidance change, analyst rating or price-objective change in a saved research PDF, a material 8-K, insider open-market selling (later, via following.md). Each chip is labeled fact, analyst opinion or inference, with a link. An event can raise a label to Review now. It never produces Consider adding/trim alone.
4. **Latest review:** the synthesis verdict and whether the passes agree. A stale review (older than its inputs) is shown as stale.
5. **Trend gauge:** a tiebreaker only. It can move Hold ↔ Watch, never to trim or adding.

**Conflicts are written out,** e.g. "Trend: weak (1D) · Review: hold · Rules: none · Tax: short-term gain if sold now."

**Where it shows:**
- **`Chart & Indicators` tab (primary home for the full gauge):** Full semicircular dial + 4 input bars docked right beside the candlestick chart, sharing the exact same interval picker and `technicals.indicators()` math, with click-to-plot breakdown rows underneath.
- **Ticker header (calm):** Action label pill + compact clickable mini-dial (clicking opens `Chart & Indicators` or details), keeping the top header uncluttered in Proseview's calm style.
- **Portfolio table:** Label pill + mini gauge per row (both with click-to-explain `i` buttons), sortable.
- **Home "Needs a look":** Only `Review now` and rule-driven labels (not trend-only changes).
- Optional, off by default: an in-app notice when a label changes. No push notifications.

### Part C: Logging and scoring (the part that makes it trustworthy)

- [x] Backend: immutable closed-candle readings; per-ticker/interval configuration; Refresh all daily batch readings; adjusted-price outcomes; separate interval/config series, module outcomes, sample/overlap/no-edge checks. Methodology is in [signals.md](signals.md). 167 backend/HTTP tests pass. The chart, input breakdown, per-ticker settings and track-record UI are connected (167 backend/HTTP and 61 browser tests pass).
- **Log every reading (without attention bias):** for each ticker × interval, store the gauge score, its inputs, the action label, its chips, `source` (`"batch"` vs `"on_demand"`), `config_hash` / `params_json`, and the timestamp whenever computed (deduped: at most one row per ticker × interval × bar × config). Log daily closes during `Refresh all` (`source: "batch"`) so the track record isn't skewed toward volatile days when you open the app. Append-only under `data/signals/readings.csv`.
- **Score per interval** against SPY and against doing nothing, with horizons scaled to the interval (15m → next 1/4 trading days; 1D → 5/20/60 days; 1W → 4/13/26 weeks). Use adjusted prices. Exclude readings without adjustment data.
- **Report honestly:** for each label and each gauge bucket (strong/weak), show the average forward return vs. SPY, the hit rate, the sample size, and a "too few to trust" label under 30 readings. Overlapping windows are flagged.
- **Show the track record next to the signal:** e.g. "Consider trim (rules) · followed by underperformance vs SPY in 7 of 11 cases over 60 days". Gauge buckets with no edge after enough samples are dimmed, with a note explaining why.
- **Weights only change by your choice:** the app may suggest "1H stretch has had no edge over 120 readings; reduce weight?" You confirm. No silent self-tuning.

### Part D: Agents see the signals, and you can ask about them
`technicals.chart_context()` already freezes chart indicators as agent evidence. Extend that to the full signal:
- **Signal snapshot in every fact pack.** Reviews, briefs, the overview and chat get a frozen snapshot for the ticker: gauge score per interval shown, the four input values and scores, the action label with its chips, the conflict line, and the signal's own track record (hit rate, sample size, "too few to trust"). Timestamped and labeled *[Fact] computed by Holdview*.
- **"Ask about this" on the gauge and the label.** It opens the agent dock with the snapshot attached as context (like attaching a PDF page). Suggested prompts: "Do you agree with this signal?", "What would change it?", "Is the trend consistent with the news and reports?", "Compare 1H vs 1D." Works with any agent and with Group to get several opinions.
- **Agents must reason from the snapshot, not recompute.** Any number an agent cites (RSI, % off high, SMA levels) must match the snapshot. The synthesis check flags mismatches the same way proposals are code-verified today. Agent views on the signal are labeled *[Inference]*.
- **Reviews get a short "Signals" section.** The bull, bear and risk passes each state in one line whether the trend supports or contradicts their case. The synthesis lists signal-vs-thesis disagreements alongside the others.
- **Agent opinions get scored too (optional).** When you ask "agree or disagree?", the agent's stance (agree / disagree / unsure + one reason) can be logged next to the reading and scored like the label. Over time you'll see whether an agent's read on the signals adds anything.

### Part E: Indicator library (TD Sequential, Ichimoku and more)
Make indicators pluggable so new ones are cheap to add and can't quietly skew the gauge.
- **One module per indicator** (`holdview/indicators/<name>.py`) declaring: inputs and parameters with defaults, the compute function (pure, tested on synthetic series), chart rendering (overlay or separate pane, markers), a plain-English one-liner for the breakdown and for agents, and an optional **gauge group** (trend, momentum, stretch or drawdown), or none.
- **No double counting.** Each gauge group keeps equal total weight. Indicators inside a group share that group's weight. Adding Ichimoku to Trend refines the trend bar instead of adding another vote. Indicators with no group (e.g. ATR volatility, volume) are shown and given to agents but never move the needle.
- **Every indicator gets its own track record** in the Part C scorecard, so you can see which ones actually help on your tickers and intervals, and switch any of them on or off per ticker.
- **Agents see whichever indicators are enabled** (Part D snapshot), each with its one-liner, so you can ask "what does the Ichimoku cloud say here, and do you agree?"

**First batch:**
| Indicator | What it shows | Chart | Gauge group |
| --- | --- | --- | --- |
| Ichimoku Cloud (9/26/52) | Tenkan, Kijun, cloud (Senkou A/B), Chikou. Price above/below/inside the cloud, cloud color, TK cross | Overlay + shaded cloud | Trend |
| TD Sequential-style counts | Setup count 1–9 and countdown 1–13 from the publicly described counting rules, with perfected 9s flagged | Small numbers above/below bars | Stretch (exhaustion) |
| Stochastic (14,3,3) | Overbought/oversold, %K/%D cross | Pane | Stretch |
| ADX / DMI (14) | Trend strength and direction | Pane | Trend (scales the trend bar's confidence) |
| ATR (14) | Volatility, for sizing context and stop distance | Pane | none |
| OBV / volume trend | Whether volume confirms price | Pane | none |
| VWAP (intraday only) | Price vs. session VWAP | Overlay | Trend (intraday intervals only) |

Notes:
- "TD Sequential" is a DeMark trademark. Label it "Sequential count (9/13)" in the UI unless licensing is confirmed, and document the exact counting rules implemented.
- Each indicator states its minimum history. Below that, it shows unavailable rather than a partial value.
- Default parameters are the conventional ones above and are editable per indicator. Changing parameters starts a new track record series (old readings keep their parameters).

### Part F: Chart & Indicators UX ([mock-chart-ux.html](mock-chart-ux.html))
Make the `Chart & Indicators` canvas calm, self-explanatory, and laptop-friendly:
- **Stop hijacking vertical laptop scrolling (while keeping left/right pan):** Disable bare vertical mouse-wheel zoom (`handleScroll.mouseWheel = false`, `handleScale.mouseWheel = false`, keep `pinch: true`) so scrolling up/down flows smoothly through the page. Intercept horizontal trackpad swipes (`|deltaX| > |deltaY|`) to pan left/right along the timeline (in addition to drag-to-pan), zoom only when holding **`⌘` (or `Ctrl`) + scroll**, via trackpad pinch, or via subtle corner **`+` / `−` / `Fit`** buttons, and show a quiet 1.5s fade hint (`Hold ⌘ + scroll to zoom · Swipe left/right to pan`) on vertical scroll.
- **Live OHLCV & interactive curve legend (zero mystery lines):** Pin a translucent top-left legend on the price pane and inside each sub-pane (`MACD`, `RSI`, etc.) with color dots/dashes and live numbers at the crosshair date. An `i` beside each curve opens a calm explanation of what that line is, its value, and `%` distance from price; clicking a chip mutes/unmutes that line immediately without opening settings.
- **Replace the ambiguous `Indicators` button with `Studies & Settings (n) ▾`:** Replace the bare 8-input parameter dump and harsh default focus ring with a grouped, Proseview-styled popover (*Trend & Volatility*, *Levels & Portfolio Context*, *Oscillators*, *Chart Signal Triangles*). Each study has an on/off toggle, color dot, **`i`** explanation icon, and collapsible **`Tune`** inputs; include **`Reset to defaults`**, **`✕`**, click-outside, and **`Esc` to close**.
- **Auto Fibonacci, Portfolio overlays, Presets & Benchmark compare:**
  - **Auto Fibonacci Retracement** (`23.6% / 38.2% / 50.0% / 61.8%`) computed in code from the visible range's swing high/low.
  - **Portfolio-native overlays:** reconciled **Average Cost Basis / Tax-Lot lines** and **Journal Decision markers** on the timeline.
  - **1-click Chart Presets** (`Clean`, `Trend`, `Mean Reversion`, `Levels`) and a normalized **`+ SPY %`** benchmark comparison toggle (plus optional `Shift + drag` measure tool for `$ / % / trading days`).
- **Toggleable signal triangles (`▲` / `▼`) — never cryptic 1-letter codes:** Add a toolbar **`▲▼ Signals`** master toggle plus per-indicator switches inside `Studies & Settings` (`MACD`, `RSI`, `SMA cross`, `Seq 9`). Always use **plain readable marker labels** (`MACD`, `RSI`, `Journal` — never cryptic `M` / `R` / `J`), and automatically display a calm event card in the legend whenever the crosshair hovers a marked bar (showing exact math, journal rationale, or hit-rate honesty).

### Acceptance checklist (signals & chart UX)
- [x] Full gauge + 4 input bars render synced beside the chart in **`Chart & Indicators`** (sharing the same interval picker), a calm **Action pill + clickable mini-dial** appears in the Ticker header, and mini-gauges appear in the Portfolio table. Missing inputs show as unavailable, intraday timestamps show `market closed` when applicable, and "Not enough history" appears when fewer than 2 inputs are available.
- [x] Every gauge score, arc color, input bar, mini-gauge, and Action pill has a calm **`i`** button opening details that explain its color meaning, exact reason/values, and plain-English interpretation.
- [x] Gauge breakdown shows raw values, scores and formulas, and clicking any input bar, breakdown row, or Part E module chip plots/highlights that indicator directly on the chart. The same indicator code feeds the chart and the gauge.
- [x] Chart never hijacks vertical laptop page scrolling (up/down scrolls the page freely; left/right trackpad swipe and drag pan the timeline; zoom triggers only on `⌘`/`Ctrl` + scroll, pinch, or `+ / − / Fit`); every visible curve and sub-pane has a live color-coded legend chip with a click-to-explain `i` and click-to-mute.
- [x] `Studies & Settings (n) ▾` popover groups studies with on/off switches, `i` explanations, collapsible `Tune` inputs, `Reset to defaults`, and `Esc` / click-outside close; supports Auto Fibonacci, Cost Basis, Presets, `+ SPY %`, and toggleable readable signal markers (`MACD`, `RSI`, `Journal` — no bare 1-letter codes) with automatic crosshair hover cards.
- [x] The action label follows the layer precedence. Cap breaches and triggers can't be overridden by trend. Tax chips appear whenever trim or sell is suggested. Conflicts are written as one line.
- [x] No UI string says "Buy now", "Strong Buy" or "Strong Sell".
- [x] Readings and labels are logged append-only with `source` (`batch`/`on_demand`) and `config_hash` and deduped per bar. The scorecard reports per interval with sample sizes, overlap flags and "too few to trust".
- [x] The signal snapshot is in every review/brief/overview/chat fact pack. "Ask about this" attaches it to the dock. Agent-declared numeric claims are checked against the snapshot; undeclared prose is explicitly unverified.
- [x] Indicator modules (first batch above) render on the chart, appear in the agent snapshot, have per-indicator track records, and only move the gauge through their assigned group's shared weight. Each has synthetic-series tests, including the Sequential count edge cases (setup interrupted, countdown completed, perfected 9).
- [x] Tests use synthetic price series with known outcomes (uptrend, downtrend, sideways, split-adjusted) and verify each input score and the final label.

## Summary of order
1. Priority 0 (first real session, void records, demo-only testing). The completed test verification is recorded in implementation-status.md.
2. Priority 1 (phone access cleanup, code split) alongside the UI polish wave.
3. **Part B Layers 1 & 2 (Rules + Tax action chips)** first for immediate real-dollar value, then **Signals Part A + C together** (synced with **`Chart & Indicators`**; the gauge without scoring isn't trustworthy), then **Part D** (agents see and discuss it), then **Part E** (indicator library), then the rest of **Part B** (events/review/tiebreaker layers).
4. [following.md](following.md) phase 1 (insider Form 4) only if the signals scorecard shows events are useful.
