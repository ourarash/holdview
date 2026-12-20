# Proposal: Risk-Adjusted Performance Dashboard (Sharpe, Sortino, Max Drawdown & Beta)

**Status:** Proposed

**Goal:** Add deterministic, risk-adjusted performance analytics—annualized return, annualized volatility, Sharpe ratio, Sortino ratio, true peak-to-trough max drawdown, and SPY beta/correlation—for every holding, watchlist ticker, `SPY` benchmark, and account-scoped portfolio in Holdview.

**Scope:** New backend analytics module (`holdview/risk_metrics.py`), keyless risk-free rate fallback (`^IRX` alongside existing `research/macro.json`), read API (`GET /api/risk` + lazy state section), Portfolio comparison table & Stock Market tab risk tiles, and bounded frozen facts for AI reviews/briefings.

---

## 1. Problems Diagnosed in Current Baseline

1. **Performance views show raw price return without risk context:**
   [price-performance.js](file:///Users/ari/github/holdview/holdview/static/price-performance.js) shows High, Low, Best day, Worst day, and total % change vs. `SPY`, and [balances-ui.js](file:///Users/ari/github/holdview/holdview/static/balances-ui.js) sorts holdings by value, today's move, or unrealized gain—but there is no volatility, drawdown, or risk-adjusted comparison across holdings.
2. **Existing drawdown indicator is rolling and single-ticker only:**
   [drawdown.py](file:///Users/ari/github/holdview/holdview/indicators/drawdown.py) computes `100 × (close / trailing_high_252 - 1)` per bar for the chart trend dial. It does not compute true peak-to-trough **Max Drawdown** over a chosen window (1Y, 3Y, 5Y) with peak/trough dates, nor rank tickers side by side.
3. **`portfolio_what_if` measures point-to-point return only:**
   [portfolio_what_if](file:///Users/ari/github/holdview/holdview/market.py#L546) replays today's weights over `[start, end]` for a single total-return number without daily portfolio return series, volatility, Sharpe, Sortino, or drawdown.
4. **Treasury rates require an optional API key:**
   [refresh_macro_fundamentals](file:///Users/ari/github/holdview/holdview/fundamentals.py#L1096) fetches `treasury_rates` (`month3`, `year2`, `year10`, etc.) into `research/macro.json` only when `FMP_API_KEY` is configured, leaving keyless workspaces without a risk-free rate source.

---

## 2. Design Principles (Aligned with Holdview Rules)

1. **Adjusted total-return series only (`adjusted_close`):**
   Daily returns must use `adjusted_close` from [active_rows](file:///Users/ari/github/holdview/holdview/price_cache.py#L15) (which reflects splits and dividends), never unadjusted `close`. If a ticker lacks complete `adjusted_close` across the requested window, mark affected metrics `unavailable` with an explicit reason rather than mixing raw and adjusted bars.
2. **No guessing or silent gap-filling ([PRD.md](file:///Users/ari/github/holdview/docs/PRD.md)):**
   * Exclude `cash`, `money_market`, and `active_ticker == 'false'` positions from ticker risk ratios (cash is modeled at its stated risk-free/zero-vol role only if explicitly included in a portfolio aggregate, with assumptions disclosed).
   * Never zero-pad missing days for recent IPOs or incomplete caches. Compute metrics over the ticker's actual available trading days in the window and require a minimum bar count (e.g., `>= 60` trading days for 1Y, `>= 252` for 3Y/5Y) before reporting annualized ratios; shorter histories display `Insufficient history (N days)`.
3. **Transparent risk-free rate ($R_f$) with provenance:**
   Resolve $R_f$ in a clear precedence order and surface its exact value, date, and source in both the UI and API response.
4. **Explicit survivorship & static-weight caveats for portfolio-level metrics:**
   Mirror `portfolio_what_if`'s warning whenever displaying a historical portfolio-level Sharpe, Sortino, or Max Drawdown: replaying *current* holdings backward has survivorship and selection bias and ignores past trades, fees, and taxes.
5. **Zero new runtime dependencies:**
   `numpy` (`2.5.5` in `.venv`) is already installed transitively via `exchange-calendars>=4.5` in [pyproject.toml](file:///Users/ari/github/holdview/pyproject.toml), or pure-Python `math` / `statistics` can be used cleanly—no new third-party dependencies are needed. Keep `Decimal` at portfolio accounting boundaries (`portfolio.py`, `balances.py`) and use `float64` (`numpy` / `math`) only for time-series return statistics.

---

## 3. Exact Mathematical Definitions

Given sorted daily `adjusted_close` observations $P_0, P_1, \dots, P_n$ within window $W \in \{\text{1Y}, \text{3Y}, \text{5Y}, \text{YTD}\}$ (using $N = 252$ trading days/year):

* **Simple daily returns:**
  $$r_t = \frac{P_t}{P_{t-1}} - 1 \quad (t = 1, \dots, n)$$
* **Annualized return (CAGR over window):**
  $$R_{\text{ann}} = \left(\frac{P_n}{P_0}\right)^{252 / n} - 1$$
  *(Display arithmetic mean annualized return $\bar{r} \cdot 252$ only internally if matching excess-return numerator, or document consistently: use daily excess return $e_t = r_t - r_{f,\text{daily}}$ with $r_{f,\text{daily}} = (1 + R_f)^{1/252} - 1$.)*
* **Annualized volatility ($\sigma_{\text{ann}}$):**
  $$\sigma_{\text{ann}} = \text{std}(r_1, \dots, r_n;\ \text{ddof}=1) \cdot \sqrt{252}$$
* **Annualized Sharpe ratio:**
  $$\text{Sharpe} = \frac{\text{mean}(r_t - r_{f,\text{daily}})}{\text{std}(r_t - r_{f,\text{daily}};\ \text{ddof}=1)} \cdot \sqrt{252}$$
  *(Unavailable if $\sigma = 0$ or $n < \text{min\_bars}$.)*
* **Annualized Sortino ratio:**
  Using daily Minimum Acceptable Return $\text{MAR}_{\text{daily}} = r_{f,\text{daily}}$ (same threshold as Sharpe so excess return is consistent):
  $$\text{DD}_{\text{daily}} = \sqrt{\frac{1}{n} \sum_{t=1}^{n} \min(0,\ r_t - \text{MAR}_{\text{daily}})^2}$$
  $$\text{Sortino} = \frac{\text{mean}(r_t - \text{MAR}_{\text{daily}})}{\text{DD}_{\text{daily}}} \cdot \sqrt{252}$$
  *(Unavailable if $\text{DD}_{\text{daily}} = 0$, e.g. a series with zero down days vs. MAR.)*
* **Peak-to-Trough Max Drawdown:**
  Track running cumulative peak $M_t = \max_{0 \le k \le t} P_k$ and drawdown series $d_t = \frac{P_t}{M_t} - 1$:
  * `max_drawdown_pct`: $\min_{t} d_t \times 100$ (non-positive percentage, e.g. `-30.2%`)
  * `peak_date`, `trough_date`, and `recovery_date` (first date after `trough_date` where $P_t \ge P_{\text{peak}}$, or `null` if still unrecovered)
  * `current_drawdown_pct`: $d_n \times 100$
* **Benchmark Beta & Correlation (vs. `SPY`):**
  Align on exact intersecting trading dates with `SPY` within window $W$:
  $$\beta = \frac{\text{Cov}(r_{\text{asset}}, r_{\text{SPY}})}{\text{Var}(r_{\text{SPY}})}, \qquad \rho = \text{Corr}(r_{\text{asset}}, r_{\text{SPY}})$$
  *(Required minimum overlapping bars: same threshold as ratios.)*
* **Portfolio-level weighted series (for the selected account scope):**
  For a selected account scope from [scopes_for](file:///Users/ari/github/holdview/holdview/balances.py#L36) (e.g. `all`, `taxable`, `IRA`, or a specific account):
  * Use current scope weights $w_i$ across holdings with complete history over the **common intersecting trading calendar** in window $W$ (excluding `cash`/`money_market` or explicitly modeling cash at $r_{f,\text{daily}}$ vs. `0%` — **recommended:** offer a clear toggle or compute invested-portfolio metrics + disclose cash handling explicitly).
  * Rebalance-mode assumption: constant daily weights ($r_{p,t} = \sum_i w_i r_{i,t}$) vs. buy-and-hold drift over the window. Constant daily weights is standard for snapshot risk attribution and matches `portfolio_what_if`'s simplicity; state *"Assumes today's weights rebalanced daily; survivorship bias applies"* in the footer.
  * If any major holding (`> 0%` weight) lacks full window coverage, list it in `excluded_tickers` and show the covered weight % (e.g., `"Covers 94.2% of scope value; ARM excluded (insufficient 5Y history)"`) instead of silently distorting weights.

---

## 4. Risk-Free Rate ($R_f$) Resolution

Precedence order in a small helper `resolve_risk_free_rate(store, override=None)`:

1. **Explicit request override:** Query param `?rf=0.045` (if user tests a custom hurdle rate in the UI).
2. **Workspace setting:** Optional `risk_free_rate_pct` in [DEFAULT_SETTINGS](file:///Users/ari/github/holdview/holdview/store.py#L75) (`settings.csv`) if set by user.
3. **Cached FMP Treasury rate:** `month3` from `research/macro.json` (`load_macro_fundamentals(store)` in [fundamentals.py](file:///Users/ari/github/holdview/holdview/fundamentals.py#L1134)), converted from percentage (`4.32` → `0.0432`), when fresh (`<= 7 days`) or available.
4. **Keyless Yahoo Finance `^IRX` (13-week T-bill yield):**
   Refresh `^IRX` alongside `SPY` in [refresh_many](file:///Users/ari/github/holdview/holdview/market.py#L202) (remembering Yahoo quotes `^IRX` in annualized percentage points, e.g. `4.25` = `4.25%`). Cache in `prices/cache/yahoo/^IRX.csv`.
5. **Fallback if offline & uncached:** `0.0` (excess return over 0%, explicitly labeled `"Rf = 0.00% (no T-bill rate cached)"`) so the dashboard remains usable offline without hiding the assumption.

---

## 5. Backend Design

### New Module: `holdview/risk_metrics.py`

* `compute_series_risk(dates, closes, *, rf_annual=0.0, spy_series=None, min_bars=60) -> dict`:
  Pure function taking validated date-sorted adjusted close floats and returning:
  * `bars`, `start_date`, `end_date`, `sufficient` (`bool`), `reason` (if insufficient)
  * `total_return_pct`, `cagr_pct`, `volatility_pct`
  * `sharpe`, `sortino`, `rf_annual_pct`
  * `max_drawdown_pct`, `peak_date`, `trough_date`, `recovery_date`, `current_drawdown_pct`
  * `beta_spy`, `corr_spy`
  * Optional downsampled `drawdown_series` (for a single ticker detail view, capped/full daily for 1Y–5Y)
* `portfolio_risk_dashboard(store, *, window="1Y", scope_key="all", include_watchlist=False, rf_override=None) -> dict`:
  * Reads `portfolio(store, raw=True)` and `scopes_for(raw)` to support account/taxable/IRA filtering seamlessly.
  * Loads `SPY` adjusted series once and aligns all tickers by date.
  * Computes metrics per holding (and optionally watchlist tickers) + scoped portfolio aggregate + `SPY` benchmark row.
  * Computes cross-ticker ranks (e.g., `rank_sharpe`, `rank_sortino`, `rank_drawdown`).
  * Returns `{ window, scope, rf: { rate_pct, source, as_of }, benchmark: {...}, portfolio: {...}, holdings: [...], warnings: [...] }`.
* `risk_context_slice(store, ticker=None, *, window="1Y") -> dict`:
  Compact, deterministic slice (`<= 2 KB` JSON) for [Jobs.context](file:///Users/ari/github/holdview/holdview/workflows.py#L64) and [compact_portfolio_pack](file:///Users/ari/github/holdview/holdview/portfolio_briefing.py) so Bull/Bear/Risk agents and Portfolio Briefings can cite exact Sharpe, Sortino, Max Drawdown, Volatility, and Beta numbers without computing math themselves.

### Server Endpoints & Caching ([holdview/server.py](file:///Users/ari/github/holdview/holdview/server.py))

* **`GET /api/risk`** with query params:
  * `window` (`1Y` default, `YTD`, `3Y`, `5Y`)
  * `scope` (`all` default, matching `balance_scopes[].key`)
  * `ticker` (optional: when supplied, also returns the daily `drawdown_series` for that ticker's underwater chart)
  * `watchlist` (`1`/`0`)
  * `rf` (optional override %)
* **Lazy loading (no startup regression):**
  Do **not** compute 5-year return matrices inside `App.startup_state()` or `App.state(..., lite=True)`. Fetch `/api/risk` on demand when the user opens the Portfolio risk card / Risk view or a stock's Market tab, with an in-memory cache keyed by `(window, scope, rf, latest_price_stamp)` invalidated on price refresh or broker import.

---

## 6. Frontend UX

### A. Portfolio View ([workspace-views.js](file:///Users/ari/github/holdview/holdview/static/workspace-views.js), [balances-ui.js](file:///Users/ari/github/holdview/holdview/static/balances-ui.js), new `holdview/static/risk-ui.js`)

1. **Risk-Adjusted Summary Card (respects active Account Scope selector):**
   * Compact stat strip comparing **Selected Portfolio** vs. **SPY** over the selected window (`YTD` / `1Y` / `3Y` / `5Y`):
     * **Sharpe** | **Sortino** | **Ann. Volatility** | **Max Drawdown** | **Portfolio Beta**
   * Subtitle transparently shows the risk-free rate and basis: e.g. `1Y · Adjusted total return · Rf = 4.25% (13W T-bill ^IRX) · Constant-weight replay (survivorship caveats apply)`.
2. **Side-by-Side Ticker Risk Ranking Table:**
   * Columns: `Ticker`, `Weight`, `Ann. Return`, `Volatility`, `Sharpe`, `Sortino`, `Max Drawdown` (with peak→trough tooltip/subtext), `Beta (SPY)`.
   * Sortable by any column (default: `Sharpe` descending); `SPY` pinned as a subtle benchmark row for instant visual reference.
   * Tickers with short/missing history show a muted badge (`Needs 60+ days` / `Missing adjusted close`) rather than `0.00`.
   * Clicking any ticker opens that stock's workspace (`data-ticker`).

### B. Stock Market Tab ([price-performance.js](file:///Users/ari/github/holdview/holdview/static/price-performance.js) / [market-panels.js](file:///Users/ari/github/holdview/holdview/static/market-panels.js))

1. **Add risk metrics to the existing Market tab stats strip:**
   * Alongside `High`, `Low`, `Best day`, `Worst day`, display **Sharpe**, **Sortino**, **Max Drawdown** (e.g. `−30.2% · Jul 2024 – Aug 2024`), and **Ann. Volatility / Beta** for the active range (when `>= 60` trading days).
2. **Optional "Underwater / Drawdown" toggle on the SVG chart (`price-performance.js`):**
   * Reuse the existing inline SVG renderer in `price-performance.js` to optionally plot the percentage drawdown curve ($0\%$ peak down to trough) below or as a mode toggle on the price chart—matching the visual clarity of the reference dashboard without adding any JS chart library.

---

## 7. Phased Delivery & Effort Estimate

| Phase | Deliverables | Key Files |
| :--- | :--- | :--- |
| **Phase 1: Core Math & Risk-Free Rate** | Pure `risk_metrics.py` engine, `^IRX` keyless fetch in `market.py` + `macro.json` fallback, comprehensive unit tests | `holdview/risk_metrics.py`, `holdview/market.py`, `tests/test_risk_metrics.py` |
| **Phase 2: API & Portfolio Risk Dashboard** | `GET /api/risk` with scope/window/watchlist filtering, in-memory cache invalidation, Portfolio Risk summary card & sortable ticker ranking table | `holdview/server.py`, `holdview/static/risk-ui.js`, `holdview/static/workspace-views.js` |
| **Phase 3: Stock Market Tab & AI Fact Pack** | Risk stats + optional underwater drawdown SVG mode in `price-performance.js`; wire `risk_context_slice()` into `Jobs.context()` and `portfolio_briefing.py` | `holdview/static/price-performance.js`, `holdview/workflows.py`, `holdview/portfolio_briefing.py` |

---

## 8. Verification Plan

1. **Deterministic Math Unit Tests (`tests/test_risk_metrics.py`):**
   * Hand-verified synthetic daily series checking exact CAGR, volatility (`ddof=1`), Sharpe, Sortino (including all-positive series → `Sortino = None`), Max Drawdown (`peak_date`, `trough_date`, `recovery_date`, unrecovered ongoing drawdown), and `SPY` Beta/Correlation.
   * Edge cases: missing `adjusted_close`, `< min_bars` (short IPO history), zero variance, stale `^IRX` fallback to `0.0%` with explicit disclosure, and cash/money-market exclusion.
2. **Scope & Alignment Tests:**
   * Verify portfolio-weighted metrics respect `taxable` vs. `IRA` vs. single-account scopes from `balances.py`, and properly exclude/report holdings lacking full window history without inflating remaining weights silently.
3. **API & Browser E2E Tests (`tests/e2e/`):**
   * Run `GET /api/risk` against the demo workspace (`fixtures/demo`), verify window switching (`1Y` / `3Y` / `5Y`), sorting, and underwater drawdown rendering in Chromium (`python -m pytest -m e2e_browser -q --browser chromium`).
