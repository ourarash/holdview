# Public claim tracker

Open **Research → Claim tracker**. Claims, People and Leaderboard share one
**+ Claim** action. `/claim <url>` in the agent dock opens the same capture flow.
This is a record of public hypotheses, not an execution tool.

Confirmation shows a readable quote and summary. Edit only the part that needs
correction; missing required facts open as inputs. Optional targets, stops and
other details appear individually. Saving the claim leads to a visible Evaluate
action; saving alone does not generate an AI verdict.

Before evaluation, Holdview shows the selected reports and warns when only the
post and available saved facts are included. Choose reports, upload a PDF or use
**Research in chat** to prepare an editable research request. The request is not
sent automatically. Chat supports Codex, Claude and Agy, with ordinary web
research and follow-up questions. Bring the supporting original documents back
when you want a new structured claim evaluation. Model/report options stay
collapsed. Agy's unavailable choice has an explanation in this tool-free flow.

While an evaluation runs, its panel shows real job state, elapsed time, the
requested agent/model, incoming-response activity and Stop. It reports no
estimated completion percentage. Closed runs remain accessible from Home.

The result separates **AI assessment**, **Performance so far** and a clickable
evidence-count diagram. **Tracking** replaces the ambiguous Open badge; its
explanation gives the end date and distinguishes price scoring from the AI's
stance. Relative returns use percentage points, without presenting them as
confidence. Supported/Contradicted/Needs evidence filters reveal the matching
checks. Missing evidence does not mean a claim was proved false.

Original-post citations open the exact passage highlighted in the immutable
saved text, plus a text-fragment link to the live article. Other source links can
highlight a short supporting quotation only when it was saved and matched
against that specific frozen source. PDF links retain their page and quote.
Older links without a recorded supporting passage say so instead of inventing one.

People and Leaderboard distinguish **No completed calls yet**, **Waiting for
price data** and **No testable predictions yet**. A pending record shows the next
tracking-window end date; price gaps include their reason and a refresh action.
An empty history is never displayed as a zero return or a `0/0` success rate.
**Average result vs SPY** replaces “Average excess.” Help dialogs explain the
selected concept with examples, rather than repeating the whole methodology.

Paste a link, original text or a PNG/JPEG screenshot. Link capture opens one
public page in an isolated, anonymous browser. It never uses your Chrome cookies,
clicks page controls, follows navigation, accepts terms or signs in. Non-GET/HEAD
requests and additional document navigations are blocked. If the post needs your
existing login, paste its text or screenshot from Chrome instead. Capture needs
Playwright plus Chromium (`uv sync --extra dev` and `uv run playwright install
chromium`); text and screenshot inputs work without browser capture support.

Captures retain bounded visible text (up to 80,000 characters), page metadata,
a viewport screenshot, source URL and capture time. A truncated-text flag is
retained when needed. Files and screenshot hashes are checked before reuse.
A screenshot-only quote requires your explicit transcription confirmation.
**Home → Recent runs → Research activity → View progress / View run** reopens
a saved proposal or an active claim run. Closing a progress dialog leaves later
forms alone; nothing is logged without confirmation.

Codex or Claude proposes fields from the capture; you confirm them before a
claim is logged. These turns disable web, shell/write tools, MCP and unrelated
integrations. Claude uses an empty SDK tool list; Codex disables native tool
features and configured MCP/plugin tools. Its remaining JavaScript wrapper has an empty nested-tool catalog. Only verified code-mode-only model catalogs are accepted; unknown/direct-tool models stop with an actionable error. Parent desktop tool/permission environment variables are not inherited. Unexpected tool activity stops a turn.
Agy is unavailable here because its transport cannot disable native tools.
Screenshots are image inputs, without a file-reading tool. Captured text and
image instructions remain evidence. The structured result cannot choose file
paths, overwrite provenance or invoke an action.

A post time requires an explicit offset or ET/PT/UTC timezone. Ambiguous or
nonexistent daylight-saving times require an explicit offset. Tickers must
already resolve to imported holdings, sourced SEC symbols or cached price
history; opening the chart verifies an otherwise unknown symbol. No missing
price is converted to zero. A missing horizon defaults to one month for Technical
calls and six months otherwise, with a visible vague label. Neutral, untestable
and options claims remain in the record with an unscorable reason; an explicit
underlying-only option is available. Multi-ticker posts create linked child rows.

Corrections append revisions and require the current revision plus a reason.
Old evaluations never transfer to a corrected claim. Repeating the same confirm
request is idempotent. A person can have explicitly linked handles; merging two
already tracked people is not inferred. All records stay under ignored `data/claims/`.

## Evaluation

Evaluate compares the capture against a frozen ticker fact pack, selected saved
reports, policy, lots and signals. Historical indicator snapshots include only
candles closed before the post. A direct chart comparison needs the stated
interval and matching parameters; otherwise it is unavailable. Absolute adjusted
historical prices may differ from nominal chart labels after corporate actions.

Checks are agent judgments, labeled Supported / Contradicted / Unverifiable and
Fact / Analyst opinion / Inference. Code checks quoted text and source identity;
it does not certify the interpretation. Unsupported source-less assertions become
Unverifiable. Hype markers must quote the post; missing disclosures are not invented.
One or two independent Codex/Claude reads record Agree / Disagree / Unsure and a
horizon. Stance time is when the answer arrives, never the original post time.
Agree follows the direction, Disagree tests the opposite stock-vs-benchmark
hypothesis, and Unsure is unscored. Every dated stance receives an outcome; overlapping repeated stances form independent groups just like public calls. An Unsure result does not block a later testable stance.

Logged public claims also appear as unverified leads in ticker fact packs. New
or corrected claims make an older review action stale. They never override policy
caps or cause a trade. Brief and Lots tabs have a quiet Public claims strip.

## Outcome methodology

Price arithmetic uses Decimal. The XNYS calendar from
[exchange_calendars](https://github.com/gerrymanoim/exchange_calendars) supplies US
sessions, holidays and half-days. This version is for US regular-session claims.

- Outside regular hours: the next regular-session open, including the same day's
  open for a premarket post. During regular hours: the first closed containing
  15-minute/hourly bar, or the same day's close with an explicit fallback label.
- Intraday and daily adjustment bases must agree. Without separate corporate-action
  factors, an adjusted/nominal mismatch falls back to daily entry instead of
  silently applying a split twice.
- Horizons are calendar days/weeks/months from the post; the endpoint is the first
  session close on or after the anniversary. Interim marks use one week and one
  month. Exact adjusted stock/SPY sessions must match, including interior sessions.
- Long excess is stock return minus SPY return. Short/Avoid reverse that difference;
  these are directional hypothesis scores, not executed short profits. A stated
  alternative benchmark is reported separately on matching entry/end dates. The
  main Person and Leaderboard record consistently uses SPY. Sector benchmarks are
  unavailable unless separately supplied; no sector-to-ETF mapping is guessed.
- Max drawdown uses the directional, unlevered **daily-close** path, and says so.
  Intraday drawdowns are unavailable. Adjusted daily highs/lows check stated
  targets and stops. Same-bar target/stop order is unavailable. The unobserved
  remainder of an intraday entry day cannot establish “not touched.” A stop flag
  does not invent a fill or replace the separately labeled endpoint return.
- Overlapping same-person/ticker/direction calls form one independent group;
  only its earliest call contributes to hit rates and averages. The UI also shows
  raw, vague, open and unscorable counts. Under 20 **completed independent** calls
  is too few to trust or rank. This denominator avoids rewarding repeated calls.
- The Person line sums completed independent excess-return percentage points in
  outcome-date order. It is not a portfolio equity curve. Open hollow dots show
  interim values without extending the line; unscorable, repeated or unavailable
  calls use zero-axis ticks. Marks link back to the call. Agent comparisons show
  their different start times and sample sets explicitly.

Outcomes recompute from cached data when viewed. **Refresh prices & outcomes**
and **Refresh all** update relevant histories and append changed score snapshots.
There is no background scraper, continuous market monitor, execution, or assumed
fees, taxes, borrowing costs or slippage. Missed/deleted posts and what you choose
to log create selection bias; the record is never described as complete.

## Deferred source integration

The plan explicitly defers Reddit OAuth history backfill until real claim usage
justifies it. Individual Reddit links/text/screenshots work through the capture
flow. No profile crawler or unauthenticated bulk Reddit endpoint is used. An
approved API integration would also need to reconcile retention/deletion with
Reddit's current [Data API rules](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki).
