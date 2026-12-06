# Proposal: Clean Automated News, Macro Context, and Fundamentals for Holdview

**Status:** Proposed

**Goal:** Make Holdview's reviews, briefs, and portfolio briefings well-informed without manual PDF hunting, scraping paywalled sites, or adding new runtime dependencies.

---

## 1. Problem Statement

Today Holdview already excels at portfolio accounting, tax-lot/wash-sale math, closed-bar technicals, and source-cited AI synthesis—but its automated awareness has three blind spots:

1. **News is manual and headline-only:** `refresh_news()` in `holdview/news.py` only fetches Yahoo Finance RSS titles (no summaries) for owned tickers, is not run automatically inside `DailyRefresh` / `refresh_all()` (`holdview/weekly.py`), and `Jobs.context()` (`holdview/workflows.py`) caps context at 5 headlines per ticker.
2. **No general / macro / geopolitical news:** Holdview has no `MACRO` news feed. Major market-moving events (conflicts, tariffs, Fed moves, policy announcements) are invisible to `home_radar()`, `portfolio_briefing`, and holding reviews unless tagged directly to a ticker in Yahoo RSS or discovered via live agent `--web` search.
3. **No structured fundamentals or automated earnings dates without PDFs:** `refresh_filings()` (`holdview/market.py`) records SEC `10-K`/`10-Q`/`8-K` links in `filings/events.csv` without extracting reported financial metrics, and `calendar.csv` (read by `portfolio.py:210`, `evidence_requests.py:138`, and `portfolio_briefing.py:119`) only has manual entries (`POST /api/calendar`). Unless the user manually downloads broker PDFs, Bull/Bear/Risk reviewers lack basic valuation, margin, growth, and balance-sheet context.

---

## 2. Architecture Principles

1. **Keep Holdview lean—no new runtime dependencies:** Use Python stdlib `urllib.request` JSON/RSS calls (`fetch_json` pattern in `holdview/market.py`). Do **not** add `fastapi` or third-party data SDKs to `pyproject.toml` (note `pandas`/`numpy` are already present transitively via `exchange-calendars`, so the rule is strictly *no new runtime dependencies*).
2. **Low-maintenance single-provider progression:** Support a clean keyless baseline (`SEC` + `Yahoo` + official RSS) and allow **one** optional API key (`FINNHUB_API_KEY` at `$0` or `FMP_API_KEY` Starter) to supply news, macro wires, ratios/estimates, and calendar sync—instead of juggling 3–4 commercial signups.
3. **Per-value provenance & explicit accounting semantics:** Never put one coarse `period_type` or `accounting_basis` on a mixed snapshot. Attach `fetched_at`, `provider`, `source_url`, `currency`, `units`, `period_type`, `period_end`, `basis` (`reported`, `estimate`, or `derived`), and `accounting_basis` (`gaap`, `adjusted`, or `unknown`) at the **metric/series level** (or record-group level where uniform). A recent `fetched_at` never implies last quarter's numbers are current.
4. **Keep secrets out of workspace settings, disk caches, and error messages:** `store.settings()` flows into `/api/session` (`holdview/server.py`) and agent fact packs (`holdview/portfolio.py` → `holdview/workflows.py`).
   - Never store `FINNHUB_API_KEY` or `FMP_API_KEY` in `settings.csv`; read them from process environment variables or a local `.env` file loaded at CLI/server startup via a small stdlib parser (`os.environ.setdefault`, keeping `.gitignore`'s existing `.env` / `!.env.example` rules and never copying `.env` values into workspace files or `/api/session`), and expose only non-secret capability status.
   - Strip query-string credentials (`token=`, `apikey=`) from every stored `source_url`, log, and exception string (and prefer header auth such as `X-Finnhub-Token` / `apikey` headers where supported).
5. **Untrusted third-party text, bounded feed size & full-source safeguards:** Wrap fetched news titles/summaries and external RSS text as quoted third-party evidence (never instructions). Keep full archives locally; send only bounded summaries (`<= 8 KB` for news in Phase 1, `<= 12 KB` total once fundamentals land in Phase 3) as a small fixed share of the fact pack. Because `fit_reports(..., limit=180_000)` (`holdview/workflows.py:73`) only applies to `compact_reports` paths and `full_sources` briefs bypass the `350_000`-char check (`workflows.py:131`), explicitly preserve provider-aware lossless batching (`holdview/agy_batches.py`) and incomplete-response detection (`holdview/review_completion.py`).
6. **Official feeds & APIs only (with existing Yahoo RSS exception):** Do not automate scraping of paywalled sites (WSJ, Bloomberg.com, USC Library portals), X (Twitter), Truth Social, or unofficial HTML scrapers. Existing **Yahoo Finance RSS** (`holdview/news.py`) is the single allowed unofficial exception for keyless fallback; keep `holdview/web_capture.py` (`.mhtml`/`.html`) for occasional user-saved articles.
7. **Pacing, timeouts & atomic cache preservation:** Every network fetch must enforce explicit HTTP timeouts (15–25s), provider-appropriate request pacing (SEC `>= 0.13s` between requests; Finnhub `<= 60 req/min` with immediate stop on HTTP 429), and payload validation before writing—always preserving the last valid local cache on network errors, timeouts, or malformed responses.

---

## 3. Provider Strategy

| Capability | Keyless Baseline (`$0`, no signup) | **1-Key Free (`FINNHUB_API_KEY`, `$0`)** *(Recommended Start)* | **1-Key Minimal Paid (`FMP_API_KEY` Starter, `$19/mo` annual)** |
| :--- | :--- | :--- | :--- |
| **Company News** | Yahoo Finance RSS (titles) | Finnhub `/company-news` (headline + summary + URL) | FMP `/stable/news/stock` (headline + summary/text + URL) |
| **Macro & Policy News** | Official central-bank/agency RSS (Fed, ECB, Treasury) + Yahoo general RSS | Finnhub `/news?category=general` + official RSS | FMP general market news + economic calendar + official RSS |
| **Fundamentals & Ratios** | **SEC EDGAR `companyfacts` (`SEC_USER_AGENT`)**: normalized core GAAP facts (revenue, net income, diluted EPS, cash, debt components, diluted shares) | SEC `companyfacts` (core GAAP facts) + Finnhub `/stock/metric?metric=all` (per-metric TTM/annual/52W provenance) | SEC `companyfacts` + FMP statements & ratios *(verify annual vs quarterly Starter tier coverage at integration time)* |
| **Earnings & Estimates** | Manual `calendar.csv` | Finnhub `/stock/earnings` surprises + `/calendar/earnings` (`estimated`) | FMP earnings calendar + analyst estimates *(conditional on tier)* |
| **Daily EOD Prices** | Yahoo Finance (existing) | Yahoo Finance (existing) | Yahoo Finance or FMP (`holdview/market.py` already wired) |

---

## 4. Proposed Design & Code Changes

### A. Automated Ticker + Macro News (`holdview/news.py`)
1. **Upgrade `fetch_ticker_news(ticker)`:**
   - Prefer `FMP` (when `FMP_API_KEY` is configured and news endpoint is accessible) → `FINNHUB_API_KEY` (`X-Finnhub-Token` header on `/api/v1/company-news` over trailing 14 days, keeping `summary` up to ~400 chars) → Yahoo Finance RSS fallback.
   - Normalize records with explicit provenance and sanitized URLs inside `{ "fetched_at": "...", "provider": "...", "error": null, "items": [...] }` (preserving prior `items` and recording `error` when a fetch fails or returns malformed data, enforcing timeouts/pacing, while keeping `load_news()` backward-compatible with legacy list-only files):
     ```json
     {
       "title": "...",
       "summary": "...",
       "published": "YYYY-MM-DD",
       "published_at": "ISO-8601 UTC",
       "fetched_at": "ISO-8601 UTC",
       "url": "https://...",
       "source": "Reuters",
       "provider": "finnhub",
       "source_url": "https://finnhub.io/api/v1/company-news?symbol=NVDA"
     }
     ```
2. **Add `refresh_macro_news(store, *, limit=20)`** caching to `research/news/MACRO.json` (using the same `{fetched_at, provider, error, items}` envelope so Phase 2 UI can display staleness/errors immediately):
   - Merge Finnhub `/news?category=general` (or FMP general news when enabled) with **official** keyless RSS feeds (e.g., Federal Reserve press releases, Treasury/macro releases) and existing Yahoo Finance general market RSS via `parse_rss()`.
   - Deduplicate by normalized title/URL, tag `topic` (`macro`, `policy`, `rates`, `market`), and sort newest-first.
3. **Add `load_macro_news(store, *, limit=8)`** and update `load_news(store, ticker, limit=10)` (and `_load_news_items()` at `holdview/portfolio_briefing.py:35`, which currently accepts only bare JSON `list` payloads) so both ticker feeds and Home's existing reader support the `{fetched_at, provider, error, items}` envelope as well as legacy list files.

### B. Compact Cached Fundamentals & Earnings Calendar (`holdview/fundamentals.py` — new module)
1. **Per-ticker snapshot (`research/fundamentals/<TICKER>.json`)** with a 24h TTL cache and **per-metric provenance**:
   - Because Finnhub's `/stock/metric?metric=all` mixes TTM, annual, quarterly, and 52-week price stats in one payload, store facts as structured entries rather than a single snapshot-wide `period_type` *(illustrative schema example only)*:
     ```json
     {
       "ticker": "EXAMPLE",
       "fetched_at": "2026-12-06T10:00:00+00:00",
       "metrics": {
         "revenue_latest": {
           "value": 1000000000,
           "currency": "USD",
           "units": "dollars",
           "period_type": "quarterly",
           "period_start": "2026-07-01",
           "period_end": "2026-09-30",
           "basis": "reported",
           "accounting_basis": "gaap",
           "xbrl_tag": "RevenueFromContractWithCustomerExcludingAssessedTax",
           "accession": "0000000000-26-000001",
           "provider": "sec_edgar",
           "source_url": "https://data.sec.gov/api/xbrl/companyfacts/CIK0000000000.json"
         },
         "pe_ttm": {
           "value": 25.0,
           "currency": null,
           "units": "ratio",
           "period_type": "ttm",
           "period_start": null,
           "period_end": null,
           "basis": "derived",
           "accounting_basis": "unknown",
           "provider": "finnhub",
           "source_url": "https://finnhub.io/api/v1/stock/metric?symbol=EXAMPLE&metric=all"
         }
       }
     }
     ```
   - **Keyless SEC EDGAR `companyfacts` baseline (`SEC_USER_AGENT`) — substantive XBRL normalization in Phase 3:** Extract core reported GAAP metrics (`revenue`, `net_income`, `diluted_eps`, `cash`, `long_term_debt`, `debt_current`, `diluted_shares`):
     - **Duration vs. instantaneous facts:** Distinguish duration flows and period-weighted counts (`revenue`, `net_income`, `diluted_eps`, `diluted_shares` via `WeightedAverageNumberOfDilutedSharesOutstanding`—requiring both `period_start` and `period_end`) from instantaneous point-in-time balances (`cash`, `long_term_debt`, `debt_current`—requiring `period_end` with `period_start: null`).
     - **Ordered tag selection:** Maintain an explicit, ordered US-GAAP tag fallback list per metric (e.g., `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `SalesRevenueNet`; separate `LongTermDebtNoncurrent`/`LongTermDebt` and `DebtCurrent` rather than inventing an unverified `total_debt` sum) and record the exact matched `xbrl_tag` in provenance.
     - **Quarter vs. YTD/annual filtering:** For quarterly duration metrics, keep **only ~3-month periods** (~75–105 days between `start` and `end`) so 6-/9-/12-month YTD totals inside 10-Qs are never mistaken for a single quarter.
     - **Amendments, restatements & missing values:** When the same period appears across multiple filings or `10-K/A`/`10-Q/A` amendments, select the **most recently filed** value (`filed` date) and retain its `accession` number. Missing tags/periods stay `null` / omitted (never fabricated as zero).
     - **Pacing & caching:** Respect SEC fair-access pacing (`>= 0.13s` between requests, 25s timeout), only re-fetching `companyfacts` when a new `10-Q`/`10-K` appears in `filings/events.csv`, and preserving the last valid JSON cache if parsing/validation fails.
   - **`FINNHUB_API_KEY` enrichment (`$0`):** Add `/stock/metric?symbol={ticker}&metric=all` (labeled TTM/ratio/52W per field) and `/stock/earnings` (last 4 reported vs. estimated EPS surprises).
   - **`FMP_API_KEY` Starter enrichment (conditional):** Probe endpoint availability cleanly (handling HTTP 402/403 gracefully, distinguishing quarterly statements from annual-only Starter ratios/estimates—and re-verifying FMP's current plan matrix before relying on specific endpoints).
2. **Automated Earnings Calendar sync (`calendar.csv`) compatible with existing code:**
   - **Existing code constraints verified:**
     - `evidence_requests.py:138-143` creates an open `"Confirm the earnings date"` request (`id = digest('earnings' + ticker + date)[:20]`) for every future `status == 'estimated'` row in `calendar.csv`, copying `row['source']` into `request['url']`.
     - `evidence_requests.py:175` closes that open request when a `status == 'confirmed'` row is saved with `confirmed_at >= request['created']`.
     - `server.py:349-356` requires `source` to be an `https://` URL.
     - `portfolio.py:248-252` flags upcoming earnings within 7 days for **any** status, using `event_key = "earnings:" + date + ":" + status + ":" + confirmed_at`.
   - **Calendar sync rules:**
     - Write provider rows with `status='estimated'` and `source` set to an **`https://` provider URL with all API keys/tokens stripped** (e.g., `https://finnhub.io/api/v1/calendar/earnings?symbol=NVDA`), never a bare name like `'finnhub'`.
     - Store sync freshness in a separate `fetched_at` column and **keep `confirmed_at` empty (`""`) on `status == 'estimated'` rows—even when a provider reschedules the estimated date**. (`portfolio.py:252` already includes `event['date']` in `event_key`, so a rescheduled date naturally creates a distinct key while `confirmed_at` remains strictly reserved for actual confirmation.)
     - Never overwrite or delete a manual `status == 'confirmed'` or `'reported'` row.
     - When a provider reschedules an `estimated` date for a ticker, **replace** the old `estimated` provider row in `calendar.csv` (preventing duplicates) **and** expire/close the superseded open `earnings` request in `evidence/requests.json` so stale confirmation prompts don't accumulate.
     - Update `home_radar()` (`holdview/portfolio_briefing.py:119`) to show both `confirmed` and `estimated` upcoming earnings in Next 30 Days, explicitly badged `Confirmed` vs `Estimated`.

### C. Refresh Lifecycle & Status Isolation (`holdview/daily_refresh.py`, `holdview/weekly.py`, `holdview/cli.py`)
1. **Keep core `complete` semantics reliable & wire UI status:**
   - Extend `refresh_all()` and `DailyRefresh._run()` (`holdview/daily_refresh.py:64`) to track independent `status`, `fetched_at`, and `error` per optional feed (`news`, `macro_news`, `fundamentals`, `calendar`) in `current.summary`.
   - **Only `prices` and `filings` decide `complete` vs `partial`** so transient errors or rate limits on optional feeds don't make `partial` the permanent normal state. Because `holdview/static/daily-refresh.js:18` generates its own terminal banner from `current.summary` (ignoring Python's `stage` once `finished_at` is set), update `daily-refresh.js:18` and `details()` (`:41`) to display `"· News unavailable"` (and optional-feed staleness) from `current.summary`.
2. **Scheduling decision:**
   - Keep `DailyRefresh.start()` on app-open / manual click as the zero-setup default.
   - Add `holdview refresh` CLI command (`holdview/cli.py`) running `refresh_all()` headless against `--data` for users who optionally want unattended pre-market runs via `launchd`/cron.

### D. Bounded Context Budget & Untrusted Text Framing (`holdview/workflows.py`, `holdview/portfolio_briefing.py`)
1. **Context budget alongside `fit_reports` and lossless batching (`holdview/workflows.py`, `holdview/agy_batches.py`, `holdview/review_completion.py`):**
   - `holdview/workflows.py:73` runs `fit_reports(..., limit=180_000)` only on `compact_reports` paths, and `workflows.py:131` skips the `350_000`-char check when `full_sources` is enabled (leaving the provider's model token window as the ceiling).
   - Keep the new feeds to a **small fixed share of the fact pack**: **`~4 KB`** for `macro_news` + **`~4 KB`** per ticker for `recent_news` (`8 KB` combined per ticker review in Phase 1), rising to **`12 KB` total** per ticker review once `~4 KB` of `fundamentals` lands in Phase 3—while leaving full archives on disk (`research/news/*.json`, `research/fundamentals/*.json`) referenced by path and sanitized `source_url`.
   - Do **not** rely on those character caps as a complete prompt guarantee; explicitly preserve provider-aware lossless batching (`holdview/agy_batches.py`) and incomplete-response detection (`holdview/review_completion.py`) across large brief/review runs.
2. **Untrusted text framing:**
   - Place external news headlines/summaries and RSS snippets under a clearly labeled `third_party_news` / `macro_news` structure with an explicit `untrusted_quoted_evidence: true` marker and prompt reminder (consistent with `INSTRUCTIONS` in `holdview/agents.py:27`) so third-party text is always treated as quoted data, never instructions.
3. **Prioritized "What Changed" Radar (`holdview/portfolio_briefing.py`):**
   - Surface actionable per-holding catalyst deltas (`new SEC filing`, `updated earnings date / surprise`, `material news count`, `>5% move since decision`, `lot nearing LTCG`) inside Home's existing radar/queue rather than adding a large secondary news widget.

---

## 5. Phased Implementation Plan

### Phase 1: Smallest High-Value Win (News + Macro Context + Basic Status in Refresh & Reviews)
*Deliberately small scope—5 Python files + 1 small frontend status update + tests:*
- **Files:** `holdview/news.py`, `holdview/weekly.py`, `holdview/daily_refresh.py`, `holdview/workflows.py`, `holdview/portfolio_briefing.py`, `holdview/cli.py`, `holdview/static/daily-refresh.js`, `.env.example`
- **Deliverables:**
  1. Add a small stdlib `.env` loader at CLI/server startup (`holdview/cli.py`, using `os.environ.setdefault` so shell env vars win) plus a committed `.env.example` documenting `FINNHUB_API_KEY`, `FMP_API_KEY`, `TIINGO_API_KEY`, and `SEC_USER_AGENT` (`.gitignore` already excludes `.env`).
  2. Upgrade `holdview/news.py` to fetch summaries (`FINNHUB_API_KEY` via `X-Finnhub-Token` header with Yahoo RSS fallback) and add `refresh_macro_news()` (`research/news/MACRO.json`, merging Finnhub `general` + official central-bank/market RSS + Yahoo general RSS). Enforce timeouts/pacing, validate payloads before writing (preserving last valid cache on error/malformed response), persist `fetched_at` and `error` inside each news file, keep `load_news()` backward-compatible with legacy list files, and strip any URL tokens from saved metadata and error strings.
  3. Update `_load_news_items()` (`holdview/portfolio_briefing.py:35`) to read via `load_news()` (supporting both `{fetched_at, provider, error, items}` and legacy lists, while skipping `MACRO.json` in owned-ticker feed items).
  4. Call `refresh_news()` + `refresh_macro_news()` from `refresh_all()` (`holdview/weekly.py`), report news/macro status & errors in `DailyRefresh.summary` (`holdview/daily_refresh.py`), and update `holdview/static/daily-refresh.js:18,41` so the rendered completion strip shows `"· News unavailable"` when news fails while keeping `complete` vs `partial` governed by `prices` and `filings`.
  5. Pass bounded `recent_news` (`~4 KB` per ticker) + `macro_news` (`~4 KB`, `<= 8 KB` combined in Phase 1, tagged as quoted third-party evidence) into `Jobs.context()` (`holdview/workflows.py`) and `compact_portfolio_pack()` (`holdview/portfolio_briefing.py`), preserving `agy_batches.py` batching and `review_completion.py` checks.
- **Tests:** Mocked `fetcher` unit tests verifying Finnhub normalization, RSS fallback, deduplication, last-valid-cache preservation on HTTP 429/500 or malformed payloads, `_load_news_items()` reading `{items, ...}` envelopes, context budget cap, untrusted-evidence framing, `DailyRefresh` summary reporting when news fails, **secret non-leakage** (API key never written to disk, error strings, or `/api/session`), **plus a Playwright browser check (`e2e_browser`)** confirming the `daily-refresh.js` strip displays `"News unavailable"` when news refresh fails.

### Phase 2: Per-Stock News UI & "What Changed" Radar
- **Files:** `holdview/server.py`, `holdview/portfolio_briefing.py`, `holdview/static/ticker-view.js`, `holdview/static/home-dashboard.js`
- **Deliverables:**
  - `GET /api/news?ticker=...` + **Latest news** card on each ticker's page (`ticker-view.js`) with `fetched_at` staleness indicator and 1-click "Ask agent".
  - Prioritized **"What changed"** catalyst summary in `home_radar()` + compact collapsible macro strip on Home (`home-dashboard.js`).

### Phase 3: Per-Metric Fundamentals, `calendar.csv` Sync & CLI Refresh
- **Files:** `holdview/fundamentals.py`, `holdview/evidence_requests.py`, `holdview/portfolio.py`, `holdview/portfolio_briefing.py`, `holdview/daily_refresh.py`, `holdview/cli.py`, `holdview/onboarding.py`
- **Deliverables:**
  - `SEC companyfacts` XBRL normalization (duration vs. instantaneous facts with `period_start`, `period_end`, and `accession`; ordered US-GAAP tag fallbacks recording `xbrl_tag`; ~75–105 day quarter filtering to exclude 10-Q YTD totals; separate `long_term_debt` and `debt_current` components; latest `filed` per period for amendments/restatements; explicit `null` on missing values) + Finnhub `/stock/metric` & `/stock/earnings` with **per-metric** provenance.
  - `calendar.csv` sync (`status='estimated'`, empty `confirmed_at` even when rescheduled, stripped `https://` `source`, separate `fetched_at`, superseding old open `evidence_requests` when an estimated date moves, and showing `Estimated` badges in `home_radar()`).
  - Full per-feed staleness/retry tracking (`fundamentals`, `calendar`) in `DailyRefresh` + `holdview refresh` CLI command + non-secret capability flags in `/api/session`.

### Phase 4: Conditional FMP Starter Path
- **Files:** `holdview/fundamentals.py`, `holdview/news.py`, `holdview/onboarding.py`
- **Deliverables:**
  - Re-verify live FMP Starter endpoint matrix (quarterly statements vs. annual-only ratios/estimates), add `FMP_API_KEY` header/stripped-URL support, and probe HTTP 402/403 gating gracefully.

---

## 6. Non-Goals (Explicitly Out of Scope)

- **No new runtime dependencies** (`fastapi` or third-party data SDKs) in `pyproject.toml`.
- **No direct X (Twitter) API or Truth Social scraping/polling** (and no unofficial Google News HTML/RSS scraping).
- **No automated scraping** of WSJ, Bloomberg.com, Capital IQ, or FactSet.
- **No unverified live tool mutation** during formal reviews (`Claim` tracker stays strictly `tool_less=True` / `web=False`).
- **No transcript scraping** (keep existing IR-search `transcript` workflow or manual `.mhtml`/PDF capture).

---

## 7. Expected Outcome

- **Phase 1 (`$0`, `FINNHUB_API_KEY` or keyless RSS):** Holdview refreshes company news summaries + official macro/policy headlines automatically on `DailyRefresh` and feeds bounded, provenance-tagged summaries into reviews and portfolio briefings—without touching 8 files or bloating Home.
- **Phases 2–3 (`$0`, SEC + Finnhub):** Each stock view gets its own live-cached news feed, Home prioritizes actionable "What changed" catalysts, and reviews gain 6 reported GAAP SEC facts + Finnhub ratios + clean non-duplicating earnings calendar sync.
- **Phase 4 (`$19/mo` annual, `FMP_API_KEY` Starter):** Optional single-key upgrade adds FMP statements, annual estimates/ratios, and richer stock news through the same bounded adapter.
