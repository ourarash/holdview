import { homeOverview } from "./home-overview.js";
import { miniSignal } from "./signal-ui.js";
import { actionPill } from "./action-ui.js";
// All amounts and weights come from Decimal calculations in balances.py.
export function balanceViews({ state, esc, money, percent, button }) {
  const colors = ["#cf7772", "#69a9c5", "#77af95", "#a599c8", "#c7ac75", "#8e9da1"];
  function scope() {
    const scopes = state.data.portfolio.balance_scopes;
    return scopes.find((s) => s.key === state.accountScope) || scopes[0];
  }
  function selector() {
    return (
      `<label class="balance-selector">Account <select name="accountScope" aria-label="Balance` +
      ` account">` +
      `${state.data.portfolio.balance_scopes
        .map(
          (s) =>
            `<option value="${esc(s.key)}" ${s.key === scope().key ? "selected" : ""}>${esc(s.label)}</option>`,
        )
        .join("")}` +
      `</select></label>`
    );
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
    return { change: shares * move.change, prior: shares * move.previous_close, pct: move.change_pct };
  }
  const signed = (v) => (v > 0 ? "+" : v < 0 ? "−" : "");
  const tone = (v) => (v > 0 ? "day-up" : v < 0 ? "day-down" : "");
  function sortNumber(h, sort) {
    if (sort === "day") return dayOf(h)?.change ?? -Infinity;
    return h[sort] ?? -Infinity;
  }
  // Today's gain/loss for the selected accounts plus the three biggest dollar moves.
  function dayChange(s) {
    const day = state.data.home_radar?.day_moves;
    if (!day?.as_of || !s.holdings.length) return "";
    let change = 0, prior = 0, stale = 0;
    const moved = [];
    for (const h of s.holdings) {
      if (["cash", "money_market"].includes(h.asset_type) || !(Number(h.value) > 0)) continue;
      const d = dayOf(h);
      if (!d) { stale += 1; continue; }
      change += d.change; prior += d.prior; moved.push({ ticker: h.ticker, ...d });
    }
    if (!moved.length) return "";
    const pct = prior > 0 ? (change / prior) * 100 : null;
    const when = new Date(day.as_of + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
    const staleNote = stale
      ? ` · <span class="day-stale" title="${esc((day.stale || []).join(", "))}">${stale} holding${stale === 1 ? "" : "s"} not priced today; excluded</span>`
      : "";
    const movers = moved
      .filter((m) => m.change !== 0)
      .sort((a, b) => Math.abs(b.change) - Math.abs(a.change))
      .slice(0, 3)
      .map((m) => `<button class="day-mover ${tone(m.change)}" data-ticker="${esc(m.ticker)}"><strong>${esc(m.ticker)}</strong>` +
        ` ${signed(m.change)}${money(Math.abs(m.change), 0)} (${signed(m.change)}${Math.abs(m.pct).toFixed(1)}%)</button>`)
      .join("");
    return `<div class="day-change"><p><span class="${tone(change)}"><strong>${signed(change)}${money(Math.abs(change), 2)}</strong>` +
      `${pct == null ? "" : ` (${signed(change)}${Math.abs(pct).toFixed(2)}%)`}</span> <span class="muted">today · ${esc(when)}${staleNote}</span></p>` +
      (movers ? `<div class="day-movers" aria-label="Biggest moves today"><span class="muted">Biggest moves</span>${movers}</div>` : "") +
      `</div>`;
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
      `${selector()}` +
      `${compact ? '<button class="pill-btn" data-action="ask-portfolio">Ask Analyst about Portfolio →</button><button class="pill-btn" data-view="portfolio">View portfolio</button>' : ""}${button("Import", "import")}` +
      `</div></div><div class="hero-value">` +
      `${s.holdings.length ? money(s.total, 2) : "No holdings imported"}` +
      `</div>${compact ? dayChange(s) + staleHoldings(s) : ""}${riskBar}${compact ? "" : `<p class="muted">${s.values_complete ? "Value of imported positions" : "Total unavailable — some prices are missing"} · Broker close-of-business values; newer cached quotes used when available</p>`}` +
      `${compact ? homeOverview({scope:s,esc,money,percent,colors}) : allocation(s)+categories(s)}` +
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
              : sortNumber(a, sort) - sortNumber(b, sort)),
    );
    return (
      `<div class="table-wrap"><table` +
      ` class="holdings-table"><thead><tr><th>Ticker</th><th>Placement</th><th` +
      ` class="num">Shares</th><th class="num">Value</th>` +
      `${byAccount ? '<th class="num">% of account</th>' : ""}` +
      `<th>` +
      `${basis === "total" ? "% of total" : "% of single stocks"}` +
      `</th><th class="num">Today</th><th class="num">Unrealized gain</th><th>Action / trend</th></tr></thead><tbody>` +
      "".concat(
        rows
          .map((h, i) => {
            const weight = basis === "total" ? h.weight_total : h.weight_stocks;
            const cap = basis === "total" && h.asset_type === "stock" ? p.settings.position_cap_pct : null;
            return (
              `<tr><td class="h-ticker"><button class="ticker-link ticker-pill" data-ticker="` +
              "".concat(esc(h.ticker)) +
              `">` +
              "".concat(esc(h.ticker)) +
              `</button><small class="asset-label">` +
              "".concat(esc(h.asset_type)) +
              `</small></td><td class="h-placement" data-label="Account"><div class="placement-pills">` +
              "".concat(
                [...new Set(h.accounts.map((a) => a.account_type))]
                  .map(
                    (type) =>
                      `<span class="placement-pill ${type === "IRA" ? "is-ira" : ""}">${type === "IRA" ? "IRA" : "Taxable"}</span>`,
                  )
                  .join(""),
              ) +
              `</div></td><td class="num h-shares" data-label="Shares">` +
              "".concat(h.shares.toLocaleString()) +
              `</td><td class="num h-value">` +
              "".concat(money(h.value, 2)) +
              `</td>` +
              "".concat(byAccount ? `<td class="num h-scope" data-label="Of account">${percent(h.weight_scope)}</td>` : "") +
              `<td class="h-weight"><div class="exposure-label num">` +
              "".concat(percent(weight)) +
              `</div><div class="exposure-track"><span style="width:` +
              "".concat(Math.max(0, Math.min(100, weight || 0))) +
              `%;background:` +
              "".concat(colors[i % colors.length]) +
              `"></span>` +
              "".concat(
                cap
                  ? `<i class="cap-marker" style="left:${cap}%" title="${cap}% position threshold"></i>`
                  : "",
              ) +
              `</div></td>` +
              (() => {
                const d = dayOf(h);
                return d
                  ? `<td data-label="Today" class="num h-day ${tone(d.change)}">${signed(d.change)}${money(Math.abs(d.change), 2)}<small>${signed(d.change)}${Math.abs(d.pct).toFixed(2)}%</small></td>`
                  : `<td data-label="Today" class="num h-day muted" title="No quote from today's session">—</td>`;
              })() +
              `<td data-label="Gain" class="num h-gain ` +
              "".concat(h.gain > 0 ? "text-success" : h.gain < 0 ? "text-danger" : "") +
              `">` +
              "".concat(money(h.gain, 2)) +
              `</td><td class="h-action">` +
              actionPill(state.data.actions?.[h.ticker], esc) +
              (["cash", "money_market"].includes(h.asset_type)
                ? ""
                : miniSignal(state.data.signals?.[h.ticker], h.ticker, esc)) +
              `</td></tr>`
            );
          })
          .join("") || '<tr><td colspan="8">No holdings match this selection.</td></tr>',
      ) +
      `</tbody></table></div>`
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
          `</p></div><div class="num"><strong>` +
          `${money(a.total, 2)}` +
          `</strong><small>` +
          `${percent(a.weight_total)}` +
          ` of total portfolio</small></div></div>` +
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
                : sortNumber(a, sort) - sortNumber(b, sort)),
      )
      .map((h) => h.ticker);
  }
  return { scope, selector, snapshot, categories, positions, navigationTickers };
}
