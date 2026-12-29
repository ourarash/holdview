import { reviewBatchControl } from "./weekly-ui.js";
import { reviewReasons } from './review-explanations.js';
import { holdingViewsLine, latestCaptureFigures } from "./brief-stances.js";
import { whoElseSlot } from "./who-else.js";
import { miniSignal } from "./signal-ui.js";
import { rememberQuote, tickerPrice } from './ticker-quotes.js';
import { actionPill, actionContext } from "./action-ui.js";
import { homeDashboard } from "./home-dashboard.js";
import { followingStrip } from "./following-ui.js";
import { tickerCollectionFreshness } from "./merrill-freshness.js";

// Holdview data in the visual components of the supplied mock.
export function workspaceViews({
  state,
  esc,
  money,
  percent,
  button,
  statusBadge,
  accountCards,
  washView,
  balances,
  holdingStepper,
}) {
  const colors = ["#cf7772", "#69a9c5", "#77af95", "#a599c8", "#c7ac75", "#8e9da1"];
  const pill = (type) =>
    `<span class="placement-pill ${type === "IRA" ? "is-ira" : ""}">${type === "IRA" ? "IRA" : "Taxable"}</span>`;
  function readableDate(value) {
    if (!value) return "Not fetched";
    const d = new Date(value.length === 10 ? value + "T12:00:00" : value);
    return Number.isNaN(d.getTime())
      ? "Date unavailable"
      : d.toLocaleString(undefined, {
          dateStyle: "medium",
          ...(value.length > 10
            ? { timeStyle: "short", timeZone: state.data.portfolio.settings.timezone }
            : {}),
        });
  }
  function freshness(p) {
    return (
      `<div class="account-freshness" aria-label="Account freshness"><span class="eyebrow">Account` +
      ` freshness</span>` +
      "".concat(
        p.snapshot.accounts
          .map(
            (a) =>
              `<span class="freshness-item"><b>` +
              "".concat(esc(a.broker)) +
              `</b> ` +
              "".concat(esc(a.nickname || a.registration || a.account)) +
              `<span class="badge ` +
              "".concat(a.as_of ? "badge-neutral" : "badge-warn") +
              `">` +
              "".concat(esc(a.as_of || "Not imported")) +
              `</span></span>`,
          )
          .join("") || '<span class="muted">No accounts imported yet</span>',
      ) +
      `</div>`
    );
  }
  function queueRows(rows) {
    return (
      rows
        .map(
          (q) => {
            const holding = state.data.portfolio.holdings.find((h) => h.ticker === q.ticker);
            return `<button class="triage-row queue-row ` +
            `${q.status === "decided" ? "decided-row" : ""}` +
            `" data-ticker="` +
            `${esc(q.ticker)}` +
            `"><div class="triage-left"><span class="ticker-pill">` +
            `${esc(q.ticker)}` +
            `</span><div><div class="triage-title">` +
            `${q.status === "needs_review" ? "" : statusBadge(q.status)}` +
            `${q.watchlist ? '<span class="badge badge-info">Watchlist</span>' : ""}` +
            `</div><div class="triage-reasons">` +
            `${
              reviewReasons(q, holding, state.data, esc)
            }` +
            `</div>${holdingViewsLine({ signal: state.data.signals?.[q.ticker], capture: latestCaptureFigures(state.data.web_sources, q.ticker), esc })}${whoElseSlot(state, q.ticker, esc, "who-else triage-who-else", { plain: true })}</div></div><span class="triage-right num">` +
            `${holding?.value != null ? `${money(holding.value, 0)} · ` : ""}` +
            `${q.price != null ? `${money(q.price, 2)}/sh` : "Price unavailable"}` +
            ` →</span></button>`;
          },
        )
        .join("") || '<p class="muted">None this session.</p>'
    );
  }
  function home(parts) {
    return homeDashboard({
      state,
      esc,
      button,
      queueRows,
      snapshot: balances.snapshot,
      accountCards,
      ...parts,
    });
  }
  function portfolio() {
    const p = state.data.portfolio,
      filter = state.portfolioFilter || "all",
      basis = state.weightBasis || "total";
    const sort = state.holdingsSort || "value",
      direction = state.holdingsDirection === "asc" ? 1 : -1;
    const watches = [...state.data.watchlist].sort((a, b) =>
      state.watchSort === "price"
        ? Number(b.quote.price || 0) - Number(a.quote.price || 0)
        : state.watchSort === "trigger"
          ? Number(b.trigger_hit) - Number(a.trigger_hit)
          : a.ticker.localeCompare(b.ticker),
    );
    const watchlist =
      `<div class="card"><div class="card-header"><h2>Watchlist</h2><div class="button-row">` +
      `${button("Refresh watchlist", "refresh-market")}` +
      `${button("+ Add ticker", "watchlist")}` +
      `</div></div><div class="list-controls"><label>Sort <select name="watchSort" aria-label="Sort` +
      ` watchlist">` +
      `${[
        ["ticker", "Ticker"],
        ["price", "Price"],
        ["trigger", "Trigger hit"],
      ]
        .map(([v, l]) => `<option value="${v}" ${state.watchSort === v ? "selected" : ""}>${l}</option>`)
        .join("")}` +
      `</select></label></div><div class="table-wrap"><table` +
      ` class="watchlist-table"><thead><tr><th>Ticker</th><th class="num">Last price</th><th>As of /` +
      ` source</th><th>Trigger</th><th>Actions</th></tr></thead><tbody>` +
      "".concat(
        watches
          .map(
            (w) =>
              `<tr><td><button class="ticker-link ticker-pill" data-ticker="` +
              "".concat(esc(w.ticker)) +
              `">` +
              "".concat(esc(w.ticker)) +
              `</button><small>` +
              "".concat(esc(w.quote.company_name || "")) +
              `</small></td><td class="num">` +
              "".concat(w.quote.price == null ? "Unavailable" : money(Number(w.quote.price), 2)) +
              `</td><td><small>` +
              "".concat(esc(readableDate(w.quote.timestamp || w.quote.as_of))) +
              `<br>` +
              "".concat(esc(w.quote.source)) +
              `</small></td><td>` +
              "".concat(
                w.trigger_kind
                  ? `${esc(w.trigger_kind === "price_above" ? "Above" : "Below")} ${money(Number(w.trigger_value), 2)}`
                  : "Research only",
              ) +
              ` ` +
              "".concat(w.trigger_hit ? '<span class="badge badge-warn">Trigger hit</span>' : "") +
              `</td><td><div class="button-row">` +
              "".concat(button("Edit", "watchlist", `data-symbol="${esc(w.ticker)}"`)) +
              "".concat(button("Remove", "remove-watch", `data-symbol="${esc(w.ticker)}"`)) +
              `</div></td></tr>`,
          )
          .join("") || '<tr><td colspan="5">Research tickers before you own them.</td></tr>',
      ) +
      `</tbody></table></div></div>`;
    return (
      `${balances.selector()}` +
      `<div class="card"><div class="card-header"><div><h2>Portfolio</h2><p class="card-subtitle">` +
      `${esc(balances.scope().label)}` +
      ` · weights use the whole portfolio · latest cached quotes</p></div><div class="button-row">` +
      `${reviewBatchControl({ data: state.data, esc, scope: balances.scope() })}` +
      `${button("Import", "import")}` +
      `</div></div><div class="portfolio-grouping filter-pills" aria-label="Portfolio` +
      ` grouping"><button class="filter-pill ` +
      `${state.portfolioGrouping !== "accounts" ? "active" : ""}` +
      `" data-portfolio-grouping="merged">Merged (by ticker)</button><button class="filter-pill ` +
      `${state.portfolioGrouping === "accounts" ? "active" : ""}` +
      `" data-portfolio-grouping="accounts">By account</button></div>` +
      `${balances.categories(balances.scope())}` +
      `<div class="list-controls"><label>Sort <select name="holdingsSort" aria-label="Sort holdings">` +
      `${[
        ["value", "Value"],
        ["ticker", "Ticker"],
        ["shares", "Shares"],
        ["weight_total", "Weight"],
        ["price", "Price"],
        ["cost_basis", "Cost"],
        ["day", "Today ($)"],
        ["day_pct", "Today (%)"],
        ["gain", "Gain / loss ($)"],
        ["gain_pct", "Gain / loss (%)"],
        ["action", "Action"],
        ["trend", "Trend"],
      ]
        .map(([v, l]) => `<option value="${v}" ${sort === v ? "selected" : ""}>${l}</option>`)
        .join("")}` +
      `</select></label><label>Order <select name="holdingsDirection" aria-label="Holdings sort` +
      ` direction"><option value="desc" ` +
      `${direction === -1 ? "selected" : ""}` +
      `>Descending</option><option value="asc" ` +
      `${direction === 1 ? "selected" : ""}` +
      `>Ascending</option></select></label></div><div class="portfolio-controls"><div` +
      ` class="filter-pills" aria-label="Filter holdings">` +
      "".concat(
        [
          ["all", "All"],
          ["flagged", "Flagged"],
          ["tail", "Long-tail (<1.5%)"],
          ["tax_loss", "Tax-loss lots"],
          ["stock", "Single stocks"],
          ["other", "ETFs & Cash"],
          ["etf", "ETFs"],
          ["fund", "Funds"],
          ["cash", "Cash"],
          ["unclassified", "Unclassified"],
        ]
          .map(
            ([v, l]) =>
              `<button class="filter-pill ${filter === v ? "active" : ""}" data-holding-filter="${v}" aria-pressed="${filter === v}"${v === "flagged" ? ' title="Holdings needing review or awaiting your decision (triggers, overdue re-check, changed position/policy, or session backlog)"' : ""}>${l}</button>`,
          )
          .join(""),
      ) +
      `</div><div class="weight-switch" aria-label="Weight denominator">` +
      "".concat(
        [
          ["total", "% of total"],
          ["stocks", "% of single stocks"],
        ]
          .map(
            ([v, l]) =>
              `<button class="filter-pill ${basis === v ? "active" : ""}" data-weight-basis="${v}" aria-pressed="${basis === v}">${l}</button>`,
          )
          .join(""),
      ) +
      `</div></div>` +
      `${balances.positions()}` +
      `<p class="help">% of total and % of single stocks use the whole-portfolio denominator. By` +
      ` account also shows % of each account. Markers show the ` +
      `${p.settings.position_cap_pct}` +
      `% position review threshold.</p></div><div class="card"><div` +
      ` class="card-header"><div><h2>Single-stock sectors</h2><p class="card-subtitle">Across all` +
      ` accounts · share of single stocks · ` +
      `${p.settings.stock_sector_cap_pct}` +
      `% policy cap · ETFs are not looked through</p></div></div><div class="sector-bars">` +
      "".concat(
        !p.classifications_complete
          ? `<div class="button-row"><span class="badge badge-neutral">Sector breakdown unavailable</span>` +
              "".concat(button("Fill missing categories", "classify-assets")) +
              `</div>`
          : p.sectors.length && p.sectors.every((s) => /unclassified|unknown/i.test(s.sector))
            ? `<div class="button-row"><span class="badge badge-neutral" title="SEC sector labels have not` +
              ` been fetched yet.">Sector unknown</span>` +
              `${button("Fetch SEC sectors", "filings")}` +
              `</div>`
            : p.sectors
                .map(
                  (s) =>
                    `<div class="sector-row"><div><strong>` +
                    "".concat(esc(s.sector)) +
                    `</strong><span class="num ` +
                    "".concat(s.weight_stocks > p.settings.stock_sector_cap_pct ? "text-warning" : "") +
                    `">` +
                    "".concat(percent(s.weight_stocks)) +
                    `</span></div><div class="exposure-track"><span style="width:` +
                    "".concat(s.weight_stocks) +
                    `%;background:` +
                    "".concat(
                      s.weight_stocks > p.settings.stock_sector_cap_pct ? "var(--warning)" : "var(--primary)",
                    ) +
                    `"></span><i class="cap-marker" style="left:` +
                    "".concat(p.settings.stock_sector_cap_pct) +
                    `%" title="` +
                    "".concat(p.settings.stock_sector_cap_pct) +
                    `% sector cap"></i></div></div>`,
                )
                .join("") || '<p class="muted">No single stocks imported.</p>',
      ) +
      `</div></div>` +
      `${watchlist}` +
      `${washView()}` +
      `${accountCards(p)}`
    );
  }
  function tickerHeader() {
    const p = state.data.portfolio,
      h = p.holdings.find((h) => h.ticker === state.ticker),
      q = p.queue.find((q) => q.ticker === state.ticker),
      journal = state.data.journal.find((j) => j.ticker === state.ticker);
    // What the symbol is, e.g. ALK → Alaska Air Group, so the page reads without knowing every ticker.
    // Your position in one glance: "100 shares · $3,664 · 2.3% of your portfolio".
    const shareCount = (n) => `${Number(n).toLocaleString(undefined, { maximumFractionDigits: 4 })} share${Number(n) === 1 ? "" : "s"}`;
    const positionLine = (h) =>
      [Number.isFinite(Number(h.shares)) && Number(h.shares) > 0 ? shareCount(h.shares) : "",
       Number.isFinite(Number(h.value)) ? `<strong>${money(Number(h.value), 0)}</strong>` : "",
       `${percent(h.weight_total)} of your portfolio`].filter(Boolean).join(" · ");
    const positionTitle = (h) => {
      const gain = Number(h.gain), basis = Number(h.cost_basis);
      return h.basis_complete && Number.isFinite(gain) && basis > 0
        ? `Cost ${money(basis, 0)} · ${gain >= 0 ? "up" : "down"} ${money(Math.abs(gain), 0)} (${((gain / basis) * 100).toFixed(1)}%) overall`
        : "Cost basis not available";
    };
    const hasBrief = state.data.files.some((f) => f.path === `briefs/${state.ticker}.md`);
    const tickerCompany = () => h?.quote?.company_name || q?.quote?.company_name || state.tickerQuotes?.[state.ticker]?.company_name || h?.description || "";
    return (
      `<div class="ticker-workspace-header"><div class="ticker-title-line"><button class="back-button"` +
      ` data-view="home" aria-label="Back to Home">←</button><div class="ticker-name-block"><h1>` +
      `${esc(state.ticker)}` +
      `</h1>${tickerCompany() ? `<span class="ticker-company">${esc(tickerCompany())}</span>` : ""}</div>` +
      `<span class="ticker-price" aria-label="Latest available price">` +
      `${tickerPrice({quote:rememberQuote(state,state.ticker,q?.quote || h?.quote),esc,money})}` +
      `</span>` +
      `</div><div class="ticker-actions"><div class="ticker-actions-main">` +
      `${holdingStepper(esc)}` +
      `${button("Log decision", "journal", `data-symbol="${esc(state.ticker)}"`, true)}` +
      `</div><div class="ticker-tools" aria-label="Stock actions">` +
      `${button("Get Merrill reports", "fast-collect-merrill", `data-symbol="${esc(state.ticker)}" title="Choose which Merrill research to download for ${esc(state.ticker)}: analyst PDFs and Stock Story"`)}` +
      `${button("Pre-trade check","pretrade",`data-symbol="${esc(state.ticker)}"`)}` +
      // Pick any mix of PDFs and saved pages; Holdview reads each one and files it under this stock.
      `${button("Add files", "ticker-add-files", `title="Add research PDFs or saved Stock Story pages to ${esc(state.ticker)}: Holdview reads what each one is"`)}` +
      `<input type="file" name="ticker-add-files" data-symbol="${esc(state.ticker)}" accept=".pdf,.mhtml,.mht,.html,.htm" multiple hidden aria-hidden="true" tabindex="-1">` +
      `<details class="ticker-more"><summary aria-label="More ticker actions" title="More actions">⋯</summary><div class="ticker-more-menu">` +
        `${button("Refresh SEC filings","filings",`data-symbol="${esc(state.ticker)}"`)}` +
        `${hasBrief ? button("Delete brief & start fresh…","fresh-brief",`data-symbol="${esc(state.ticker)}"`) + button("Delete brief…","delete-brief",`data-symbol="${esc(state.ticker)}"`) : ""}</div></details>` +
      `</div>` +
      `</div>` +
      `<div class="ticker-meta-line">` +
      `${q ? statusBadge(q.status) : ""}` +
      `<span id="holdingAction">${actionPill(state.data.actions?.[state.ticker], esc, { log: false })}</span>` +
      `<span class="header-trend">${miniSignal(state.data.signals?.[state.ticker], state.ticker, esc)}</span>` +
      `${h ? `<span class="muted ticker-weight" title="${esc(positionTitle(h))}">${positionLine(h)}</span>` : ""}` +
      `</div></div>` +
      `<div class="merrill-ticker-freshness" data-merrill-freshness data-ticker="${esc(state.ticker)}">${tickerCollectionFreshness(state, esc)}</div>` +
      actionContext(state.data.actions?.[state.ticker], esc) +
      followingStrip(state,state.ticker,esc) +
      `${journal?.invalidation ? `<div class="invalidation-bar"><span class="eyebrow">What would change my` +
      ` mind</span><span>` +
      `${esc(journal?.invalidation || "Add thesis invalidation criteria when you log a decision.")}` +
      `</span></div>` : ""}<nav class="ws-subtabs" aria-label="Holding views">` +
      `${[
        ["brief", "Brief"],
        ["market", "Market"],
        ["chart", "Chart & indicators"],
        ["lots", "Lots & tax"],
        ["journal", "Journal"],
        ["files", "Files"],
        ["review", "Past reviews"],
      ]
        .map(([k, v]) => `<button class="${state.tab === k ? "active" : ""}" data-tab="${k}">${v}</button>`)
        .join("")}` +
      `</nav><div id="tickerContent"></div>`
    );
  }
  return { home, portfolio, tickerHeader };
}
