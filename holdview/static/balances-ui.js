import { queueReason } from "./weekly-ui.js";
import { homeOverview } from "./home-overview.js";
import { miniSignal } from "./signal-ui.js";
import { actionPill } from "./action-ui.js";
import { scopeDayChange } from "./portfolio-movers.js";
import { accountScopeBar, currentScope } from "./account-scope.js";
// All amounts and weights come from Decimal calculations in balances.py.
export function balanceViews({ state, esc, money, percent, button }) {
  const colors = ["#cf7772", "#69a9c5", "#77af95", "#a599c8", "#c7ac75", "#8e9da1"];
  function scope() {
    return currentScope(state);
  }
  // The account picker; with a single account there is nothing to choose.
  function selector() {
    return accountScopeBar(state, esc);
  }
  function allocation(s) {
    if (!s.values_complete)
      return '<p class="help">Allocation is unavailable until the selected accounts have prices for every position.</p>';
    const positive = s.holdings.filter((h) => h.value > 0);
    const title = (h) =>
      `${h.ticker} · ${money(h.value, 2)} · ${percent(h.weight_scope)} of ${s.key === "all" ? "portfolio" : "selected accounts"}`;
    return (
      `<div class="allocation-line" aria-label="Holding allocation">` +
      "".concat(
        positive
          .map(
            (h, i) =>
              `<button class="allocation-segment" data-ticker="` +
              "".concat(esc(h.ticker)) +
              `" style="flex:` +
              "".concat(h.weight_scope) +
              ` 1 0;background:` +
              "".concat(colors[i % colors.length]) +
              `" aria-label="Open ` +
              "".concat(esc(title(h))) +
              `" title="` +
              "".concat(esc(title(h))) +
              `"></button>`,
          )
          .join(""),
      ) +
      `</div><div class="allocation-legend">` +
      "".concat(
        s.holdings
          .map(
            (h, i) =>
              `<button class="allocation-link" data-ticker="` +
              "".concat(esc(h.ticker)) +
              `" title="` +
              "".concat(esc(title(h))) +
              `"><i style="background:` +
              "".concat(
                colors[
                  s.holdings.filter((p) => p.value > 0).findIndex((p) => p.ticker === h.ticker) %
                    colors.length
                ] || "#8e9da1",
              ) +
              `"></i><b>` +
              "".concat(esc(h.ticker)) +
              `</b> ` +
              "".concat(percent(h.weight_scope)) +
              `</button>`,
          )
          .join(""),
      ) +
      `</div>`
    );
  }
  function categories(s) {
    const rows = s.categories.filter((c) => c.count > 0);
    return (
      `<section class="balance-categories" aria-label="Balances by category"><div` +
      ` class="card-header"><h3>Balance by category</h3>` +
      `${!s.classifications_complete ? button("Fill missing categories", "classify-assets") : ""}` +
      `</div><div class="category-grid">` +
      "".concat(
        rows
          .map(
            (c, i) =>
              `<button class="category-card" data-balance-category="` +
              "".concat(c.kind) +
              `"><span><i style="background:` +
              "".concat(colors[i % colors.length]) +
              `"></i>` +
              "".concat(esc(c.label)) +
              `</span><strong class="num">` +
              "".concat(money(c.value, 2)) +
              `</strong><small>` +
              "".concat(c.partial ? "Known portion · " : "") +
              "".concat(
                c.weight_scope == null
                  ? "Share unavailable"
                  : percent(c.weight_scope) + " of selected balance",
              ) +
              `</small></button>`,
          )
          .join(""),
      ) +
      `</div>` +
      `${
        !s.classifications_complete
          ? '<p class="help">Some holdings still need a stock/fund classification. Their values are included' +
            " under Unclassified. Fill missing categories uses Yahoo Finance’s stock/fund labels.</p>"
          : ""
      }` +
      `<p class="help">Position values include cash sweeps. Margin balances and other account` +
      ` liabilities are not included.</p></section>`
    );
  }
  // Today's move for one holding, from quotes in the latest session only (see home_radar.day_moves).
  function dayOf(h) {
    const move = state.data.home_radar?.day_moves?.moves?.[h.ticker], shares = Number(h.shares);
    if (!move || !Number.isFinite(shares) || ["cash", "money_market"].includes(h.asset_type)) return null;
    return { change: shares * move.change, prior: shares * move.previous_close, pct: move.change_pct, perShare: move.change };
  }
  // The merged holding carries the quote (company name, quote time); account rows look it up by ticker.
  const merged = (h) => state.data.portfolio.holdings.find((x) => x.ticker === h.ticker) || h;
  const gainPct = (h) => (Number(h.cost_basis) > 0 && Number.isFinite(Number(h.gain)) ? (Number(h.gain) / Number(h.cost_basis)) * 100 : null);
  const titleCase = (t) => String(t || "").toLowerCase().replace(/\b([a-z])/g, (c) => c.toUpperCase());
  function companyName(h) {
    if (["cash", "money_market"].includes(h.asset_type)) return h.asset_type === "cash" ? "Cash" : "Money market";
    const m = merged(h);
    return m.quote?.company_name || h.quote?.company_name || titleCase(h.description || m.description) || h.asset_type;
  }
  // "4:00 PM" for a quote from today's session, otherwise the quote's date.
  function quoteWhen(h) {
    const q = merged(h).quote || h.quote;
    const stamp = q?.timestamp ? new Date(q.timestamp) : null;
    const day = q?.as_of || h.price_as_of || merged(h).price_as_of;
    if (stamp && !Number.isNaN(stamp.getTime()) && stamp.toDateString() === new Date().toDateString())
      return stamp.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
    if (!day) return "";
    const d = new Date(`${String(day).slice(0, 10)}T12:00:00`);
    return Number.isNaN(d.getTime()) ? String(day) : d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }
  const signed = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const tone = (v) => (v > 0 ? "day-up" : v < 0 ? "day-down" : "");
  // Holdings without the number (cash has no day change, some have no cost) go last in either direction.
  // The caller multiplies by direction, so "last" is returned as direction itself.
  function numberOrder(a, b, sort, direction) {
    const x = sortNumber(a, sort), y = sortNumber(b, sort);
    const nx = x === -Infinity, ny = y === -Infinity;
    if (nx || ny) return nx && ny ? 0 : nx ? direction : -direction;
    return x - y;
  }
  function sortNumber(h, sort) {
    if (sort === "day") return dayOf(h)?.change ?? -Infinity;
    if (sort === "day_pct") return dayOf(h)?.pct ?? -Infinity;
    if (sort === "gain_pct") return gainPct(h) ?? -Infinity;
    const v = Number(h[sort]);
    return Number.isFinite(v) ? v : -Infinity;
  }
  // Broker positions only change on import; say so once they are old enough to mislead.
  const STALE_HOLDINGS_DAYS = 5;
  function staleHoldings(s) {
    const dates = s.accounts.map((a) => a.as_of).filter(Boolean).sort();
    if (!dates.length) return "";
    const oldest = dates[0];
    const since = (d) => Math.floor((Date.now() - new Date(d + "T12:00:00").getTime()) / 86400000);
    const days = since(oldest);
    // "No trades since" quiets the banner until another STALE_HOLDINGS_DAYS pass.
    const confirmed = state.data.positions_confirmed;
    if (!(days > STALE_HOLDINGS_DAYS) || (confirmed && !(since(confirmed) > STALE_HOLDINGS_DAYS))) return "";
    return `<div class="stale-holdings" role="status"><span><strong>Positions are ${days} days old</strong> (broker data from ${esc(oldest)}).` +
      ` Share counts, lots and cash won't reflect trades since then.</span><span class="button-row">` +
      `${button("No trades since then", "confirm-positions", 'title="Hide this until positions are 5 more days old; import when you trade"')}` +
      `${button("Get fresh data", "fresh-data")}</span></div>`;
  }
  function snapshot(footer = "", {compact=false} = {}) {
    const p = state.data.portfolio,
      s = scope(),
      largest = s.largest_stock,
      radar = state.data.home_radar;
    if(!s.accounts.length)return `<section class="card snapshot-card hv-empty-overview"><div class="card-header"><div><h2>Portfolio snapshot</h2></div></div><p class="hv-empty-title">No accounts selected</p><p class="help">Include accounts above to see their holdings and balances.</p><button type="button" class="pill-btn" data-hv-all>Include all accounts</button></section>`;
    const riskBar = compact && radar?.risk_checks?.length
      ? `<div class="home-risk-strip" aria-label="Plan and risk checks">${radar.risk_checks
          .map((c) => {
            const cls = `risk-pill risk-${esc(c.status || "neutral")}`;
            const inner = `<span>${esc(c.label)}</span><strong>${esc(c.detail)}</strong>`;
            return c.ticker
              ? `<button class="${cls}" data-ticker="${esc(c.ticker)}">${inner}</button>`
              : `<span class="${cls}">${inner}</span>`;
          })
          .join("")}</div>`
      : "";
    return (
      `<div class="card snapshot-card"><div class="card-header"><div><h2>Portfolio snapshot</h2><p` +
      ` class="card-subtitle">` +
      `${esc(s.label)}` +
      ` · ` +
      `${s.holdings.length}` +
      ` holdings · ` +
      `${s.accounts.length}` +
      ` account` +
      `${s.accounts.length === 1 ? "" : "s"}` +
      `</p></div><div class="button-row">` +
      `${compact ? '<button class="pill-btn" data-view="portfolio">View portfolio</button>' : '<button class="pill-btn" data-action="ask-portfolio">Review my portfolio</button>'}${button("Import", "import")}` +
      `</div></div><div class="hero-line"><div class="hero-value">` +
      `${s.holdings.length ? money(s.total, 2) : "No holdings imported"}</div>` +
      `${s.holdings.length ? `<span data-hero-day="${esc(s.key)}">${scopeDayChange(state, s, esc)}</span>` : ""}</div>${compact ? staleHoldings(s) : ""}${riskBar}${compact ? "" : `<p class="muted">${s.values_complete ? "Value of imported positions" : "Total unavailable — some prices are missing"} · Broker close-of-business values; newer cached quotes used when available</p>`}` +
      `${compact ? homeOverview({scope:s,esc,money,percent,colors,checked:state.data.market_outlook?.updated_at,pricedOn:state.data.portfolio.holdings.filter(h=>s.holdings.some(x=>x.ticker===h.ticker)).map(h=>h.price_as_of)}) : allocation(s)+categories(s)}` +
      `<div class="stat-grid" ${compact?'hidden':''}><div><div class="stat-label">Largest single stock</div><div` +
      ` class="stat-val">` +
      `${largest ? `${esc(largest.ticker)} · ${percent(largest.weight_scope)}` : "Unavailable"}` +
      `</div><div class="stat-sub">` +
      `${
        !s.classifications_complete
          ? "Needs complete stock/fund labels"
          : largest
            ? `${percent(largest.weight_total)} of total portfolio · ${p.settings.position_cap_pct}% review threshold`
            : "No single stocks in this selection"
      }` +
      `</div></div><div><div class="stat-label">Research</div><div class="stat-val">` +
      `${state.data.research.length}` +
      ` PDF` +
      `${state.data.research.length === 1 ? "" : "s"}` +
      `</div><div class="stat-sub">Original reports with page citations</div></div><div><div` +
      ` class="stat-label">Wash-sale windows</div><div class="stat-val">` +
      `${p.wash_sales.checks.filter((c) => c.open).length}` +
      ` open</div><div class="stat-sub">Across all accounts · check imported coverage` +
      ` below</div></div></div>` +
      `${footer}` +
      `</div>`
    );
  }
  function holdingsTable(holdings, { byAccount = false } = {}) {
    const basis = state.weightBasis || "total",
      p = state.data.portfolio;
    const rows = [...holdings];
    const sort = state.holdingsSort || "value",
      direction = state.holdingsDirection === "asc" ? 1 : -1;
    rows.sort(
      (a, b) =>
        direction *
        (sort === "trend"
          ? Number(state.data.signals?.[a.ticker]?.score ?? -Infinity) -
            Number(state.data.signals?.[b.ticker]?.score ?? -Infinity)
          : sort === "action"
            ? (state.data.actions?.[a.ticker]?.label || "").localeCompare(
                state.data.actions?.[b.ticker]?.label || "",
              )
            : sort === "ticker"
              ? a.ticker.localeCompare(b.ticker)
              : numberOrder(a, b, sort, direction)),
    );
    // Click a header to sort by it; click again to flip the order (the Sort menu above stays in step).
    const head = (key, label, cls = "") => {
      const on = sort === key;
      const arrow = on ? (direction === 1 ? "↑" : "↓") : "";
      return `<th class="${cls}"${on ? ` aria-sort="${direction === 1 ? "ascending" : "descending"}"` : ""}><button type="button" class="th-sort${on ? " is-on" : ""}" data-holdings-sort="${key}" title="Sort by ${esc(label.replace(/<[^>]+>/g, ""))}">${label}<span class="th-arrow" aria-hidden="true">${arrow}</span></button></th>`;
    };
    const cell = (main, sub = "") => `${main}${sub ? `<small>${sub}</small>` : ""}`;
    const dollars = (v) => `${signed(v)}${money(Math.abs(v), 2)}`;
    return (
      `<div class="table-wrap"><table class="holdings-table"><thead><tr>` +
      head("ticker", "Ticker") +
      `<th>Placement</th>` +
      head("shares", "Shares", "num") +
      head("value", "Value", "num") +
      `${byAccount ? head("weight_scope", "% of account", "num") : ""}` +
      head(basis === "total" ? "weight_total" : "weight_stocks", basis === "total" ? "% of total" : "% of single stocks") +
      head("price", "Price", "num") +
      head("cost_basis", "Cost", "num") +
      head("day", "Today", "num") +
      head("gain", "Unrealized gain", "num") +
      head("action", "Action / trend") +
      `</tr></thead><tbody>` +
      "".concat(
        rows
          .map((h, i) => {
            const weight = basis === "total" ? h.weight_total : h.weight_stocks;
            const cap = basis === "total" && h.asset_type === "stock" ? p.settings.position_cap_pct : null;
            const isCash = ["cash", "money_market"].includes(h.asset_type);
            const price = Number(h.price ?? merged(h).price);
            const cost = Number(h.cost_basis);
            const shares = Number(h.shares);
            const gp = gainPct(h);
            const d = dayOf(h);
            const flagItem = state.portfolioFilter === "flagged"
              ? (p.queue || []).find((q) => q.ticker === h.ticker && q.needs_attention && q.status !== "decided")
              : null;
            const flagStatus = flagItem?.status === "awaiting_decision" ? "Awaiting decision" : flagItem?.status === "review_ready" ? "Review ready" : "Needs review";
            return (
              `<tr><td class="h-ticker"><button class="ticker-link ticker-pill" data-ticker="${esc(h.ticker)}">${esc(h.ticker)}</button>` +
              `<small class="asset-label h-name" title="${esc(companyName(h))}">${esc(companyName(h))}</small>` +
              `${flagItem ? `<small class="holding-flag-reason" title="${esc(queueReason(flagItem))}">${esc(flagStatus)} · ${esc(queueReason(flagItem))}</small>` : ""}</td>` +
              `<td class="h-placement" data-label="Account"><div class="placement-pills">` +
              [...new Set(h.accounts.map((a) => a.account_type))]
                .map((type) => `<span class="placement-pill ${type === "IRA" ? "is-ira" : ""}">${type === "IRA" ? "IRA" : "Taxable"}</span>`)
                .join("") +
              `</div></td>` +
              `<td class="num h-shares" data-label="Shares">${h.shares.toLocaleString()}</td>` +
              `<td class="num h-value">${money(h.value, 2)}</td>` +
              `${byAccount ? `<td class="num h-scope" data-label="Of account">${percent(h.weight_scope)}</td>` : ""}` +
              `<td class="h-weight"><div class="exposure-label num">${percent(weight)}</div><div class="exposure-track"><span style="width:${Math.max(0, Math.min(100, weight || 0))}%;background:${colors[i % colors.length]}"></span>` +
              `${cap ? `<i class="cap-marker" style="left:${cap}%" title="${cap}% position threshold"></i>` : ""}</div></td>` +
              `<td class="num h-price" data-label="Price">${isCash || !Number.isFinite(price) ? "—" : cell(money(price, 2), esc(quoteWhen(h)))}</td>` +
              `<td class="num h-cost" data-label="Cost">${Number.isFinite(cost) && cost > 0 ? cell(money(cost, 2), shares > 0 ? `${money(cost / shares, 2)}/sh` : "") : "—"}</td>` +
              (d
                ? `<td data-label="Today" class="num h-day ${tone(d.change)}">${cell(dollars(d.change), `${dollars(d.perShare)}/sh · ${signed(d.pct)}${Math.abs(d.pct).toFixed(2)}%`)}</td>`
                : `<td data-label="Today" class="num h-day muted" title="No quote from today's session">—</td>`) +
              `<td data-label="Gain" class="num h-gain ${h.gain > 0 ? "text-success" : h.gain < 0 ? "text-danger" : ""}">` +
              `${h.gain == null ? "—" : cell(money(h.gain, 2), gp == null ? "" : `${signed(gp)}${Math.abs(gp).toFixed(2)}%`)}</td>` +
              `<td class="h-action">${actionPill(state.data.actions?.[h.ticker], esc)}${isCash ? "" : miniSignal(state.data.signals?.[h.ticker], h.ticker, esc)}</td></tr>`
            );
          })
          .join("") || `<tr><td colspan="${byAccount ? 11 : 10}">No holdings match this selection.</td></tr>`,
      ) +
      `</tbody></table></div>`
    );
  }
  // The account header: value, today's change and unrealized gain, like the broker's account card.
  function accountTotals(a) {
    const days = a.holdings.map(dayOf).filter(Boolean);
    const day = days.reduce((t, d) => t + d.change, 0), prior = days.reduce((t, d) => t + d.prior, 0);
    const known = a.holdings.filter((h) => h.gain != null && Number(h.cost_basis) > 0);
    const gain = known.reduce((t, h) => t + Number(h.gain), 0), basis = known.reduce((t, h) => t + Number(h.cost_basis), 0);
    const pct = (v, b) => (b ? ` ${signed(v)}${Math.abs((v / b) * 100).toFixed(2)}%` : "");
    return (
      `<div class="account-totals">` +
      `<div><span>Account value</span><strong>${money(a.total, 2)}</strong><small>${percent(a.weight_total)} of total portfolio</small></div>` +
      `${days.length ? `<div class="${tone(day)}"><span>Today</span><strong>${signed(day)}${money(Math.abs(day), 2)}</strong><small>${pct(day, prior).trim()}</small></div>` : ""}` +
      `${known.length ? `<div class="${gain > 0 ? "text-success" : gain < 0 ? "text-danger" : ""}"><span>Unrealized gain</span><strong>${signed(gain)}${money(Math.abs(gain), 2)}</strong><small>${pct(gain, basis).trim()}${known.length < a.holdings.length ? " · priced lots only" : ""}</small></div>` : ""}` +
      `</div>`
    );
  }
  function matches(h) {
    const f = state.portfolioFilter || "all";
    if (f === "flagged") {
      return (state.data.portfolio.queue || []).some(
        (q) => q.ticker === h.ticker && q.needs_attention && q.status !== "decided",
      );
    }
    if (f === "tail") {
      return !["cash", "money_market"].includes(h.asset_type) && h.weight_total != null && Number(h.weight_total) < 1.5;
    }
    if (f === "tax_loss") {
      const lots = h.lots || state.data.portfolio.holdings.find((x) => x.ticker === h.ticker)?.lots || [];
      return lots.some((l) => l.reconciled && l.term === "long" && l.gain != null && Number(l.gain) < 0);
    }
    return f === "stock"
      ? h.asset_type === "stock"
      : f === "other"
        ? ["etf", "fund", "cash", "money_market"].includes(h.asset_type)
        : f === "cash"
          ? ["cash", "money_market"].includes(h.asset_type)
          : ["etf", "fund", "unclassified"].includes(f)
            ? h.asset_type === f
            : true;
  }
  function positions() {
    const s = scope();
    if (state.portfolioGrouping !== "accounts") return holdingsTable(s.holdings.filter(matches));
    const included = new Set(s.accounts.map((a) => JSON.stringify([a.broker, a.account])));
    return state.data.portfolio.balance_scopes
      .filter(
        (a) =>
          a.key.startsWith("account-") &&
          a.accounts.some((a) => included.has(JSON.stringify([a.broker, a.account]))),
      )
      .map(
        (a) =>
          `<section class="account-balance-card"><div class="card-header"><div><h3>` +
          `${esc(a.label)}` +
          `</h3><p class="help">` +
          `${esc(a.accounts[0].account_type === "IRA" ? "IRA" : "Taxable")}` +
          ` · Positions as of ` +
          `${esc(a.accounts[0].as_of)}` +
          `</p></div>${accountTotals(a)}</div>` +
          `${holdingsTable(a.holdings.filter(matches), { byAccount: true })}` +
          `</section>`,
      )
      .join("");
  }
  function navigationTickers() {
    const sort = state.holdingsSort || "value",
      direction = state.holdingsDirection === "asc" ? 1 : -1;
    return [...scope().holdings]
      .filter(matches)
      .sort(
        (a, b) =>
          direction *
          (sort === "trend"
            ? Number(state.data.signals?.[a.ticker]?.score ?? -Infinity) -
              Number(state.data.signals?.[b.ticker]?.score ?? -Infinity)
            : sort === "action"
              ? (state.data.actions?.[a.ticker]?.label || "").localeCompare(
                  state.data.actions?.[b.ticker]?.label || "",
                )
              : sort === "ticker"
                ? a.ticker.localeCompare(b.ticker)
                : numberOrder(a, b, sort, direction)),
      )
      .map((h) => h.ticker);
  }
  return { scope, selector, snapshot, categories, positions, navigationTickers };
}
