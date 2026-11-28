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
}) {
  const colors = [
    "#cf7772",
    "#69a9c5",
    "#77af95",
    "#a599c8",
    "#c7ac75",
    "#8e9da1",
  ];
  const pill = (type) =>
    `<span class="placement-pill ${type === "IRA" ? "is-ira" : ""}">${type === "IRA" ? "IRA" : "Taxable"}</span>`;
  const allocation = (p) =>
    p.values_complete
      ? `<div class="allocation-line">${p.holdings.map((h, i) => `<span style="flex:${h.weight_total} 1 0;background:${colors[i % colors.length]}" title="${esc(h.ticker)} ${percent(h.weight_total)}"></span>`).join("")}</div><div class="allocation-legend">${p.holdings.map((h, i) => `<span><i style="background:${colors[i % colors.length]}"></i><b>${esc(h.ticker)}</b> ${percent(h.weight_total)}</span>`).join("")}</div>`
      : `<p class="help">Allocation is unavailable until all position prices are supplied.</p>`;
  function freshness(p) {
    return `<div class="account-freshness" aria-label="Account freshness"><span class="eyebrow">Account freshness</span>${p.snapshot.accounts.map((a) => `<span class="freshness-item"><b>${esc(a.broker)}</b> ${esc(a.nickname || a.registration || a.account)}<span class="badge ${a.as_of ? "badge-neutral" : "badge-warn"}">${esc(a.as_of || "Not imported")}</span></span>`).join("") || '<span class="muted">No accounts imported yet</span>'}</div>`;
  }
  function queueRows(rows) {
    return (
      rows
        .map(
          (q) =>
            `<button class="triage-row queue-row ${q.status === "decided" ? "decided-row" : ""}" data-ticker="${esc(q.ticker)}"><div class="triage-left"><span class="ticker-pill">${esc(q.ticker)}</span><div><div class="triage-title">${statusBadge(q.status)}${q.watchlist ? '<span class="badge badge-info">Watchlist</span>' : ""}</div><div class="triage-reasons">${q.triggers.map((t) => `<span class="badge ${/cap|trigger hit|Price moved/.test(t) ? "badge-warn" : "badge-neutral"}">${esc(t)}</span>`).join("") || '<span class="muted">First review · this session</span>'}</div></div></div><span class="triage-right num">${money(q.price, 2)} →</span></button>`,
        )
        .join("") || '<p class="muted">None this session.</p>'
    );
  }
  function home() {
    const p = state.data.portfolio,
      queue = p.queue.filter((q) => q.needs_attention),
      done = queue.filter((q) => q.status === "decided").length;
    if (!p.holdings.length && !state.data.research.length)
      return `<div class="card empty-state"><h2>Your investment workspace</h2><p>Search for a ticker to see a real chart, import your positions, or bring in a research PDF.</p><div class="button-row" style="justify-content:center">${button("Import positions or PDFs", "import", "", true)}${button("Research a ticker", "brief")}${button("Edit investment policy", "policy")}</div><p class="help">No agent runs until you ask.</p></div>`;
    const largest = p.holdings.find((h) => h.asset_type === "stock"),
      open = p.wash_sales.checks.filter((c) => c.open).length;
    return `<div class="wf-strip">${[
      ["Weekly review", "See the decisions waiting for you", "weekly"],
      ["New / update brief", "Research any holding or ticker", "brief"],
      ["Pre-trade check", "Calculate account and lot impact", "pretrade"],
      [
        "Research PDFs",
        `${state.data.research.length} original report${state.data.research.length === 1 ? "" : "s"}`,
        "research",
      ],
    ]
      .map(
        ([a, b, c]) =>
          `<button class="wf-card" data-action="${c}"><span class="wf-card-title">${a}</span><span class="wf-card-sub">${b}</span></button>`,
      )
      .join(
        "",
      )}</div><div class="card snapshot-card"><div class="card-header"><div><h2>Portfolio snapshot</h2><p class="card-subtitle">${p.holdings.length} holdings · ${p.snapshot.accounts.length} accounts</p></div>${button("Import", "import")}</div><div class="hero-value">${p.holdings.length ? money(p.total) : "No holdings imported"}</div><p class="muted">${p.values_complete ? "Value of imported positions" : "Partial value — missing prices"} · Latest cached quotes; import prices used when newer market data is unavailable</p>${allocation(p)}<div class="stat-grid"><div><div class="stat-label">Largest single stock</div><div class="stat-val ${largest?.weight_total > p.settings.position_cap_pct ? "text-danger" : ""}">${esc(largest?.ticker || "—")} · ${percent(largest?.weight_total)}</div><div class="stat-sub">Cap: ${p.settings.position_cap_pct}% of total</div></div><div><div class="stat-label">Research</div><div class="stat-val">${state.data.research.length} PDF${state.data.research.length === 1 ? "" : "s"}</div><div class="stat-sub">Original reports with page citations</div></div><div><div class="stat-label">Wash-sale windows</div><div class="stat-val ${open ? "text-warning" : ""}">${open} open</div><div class="stat-sub">${p.wash_sales.missing_accounts.length ? "Incomplete transaction history" : "Check imported coverage below"}</div></div></div></div>${freshness(p)}${p.warnings.map((w) => `<div class="callout">${esc(w)}</div>`).join("")}<div class="card"><div class="card-header"><div><h2>Needs a look <span class="section-secondary">· Session queue</span></h2><p class="card-subtitle">Triggers remain visible as you review and decide.</p></div>${button("Review next", "weekly")}</div><div class="queue-progress"><span>${done} of ${queue.length} decided</span><div class="queue-track" role="progressbar" aria-label="Decisions completed" aria-valuenow="${done}" aria-valuemin="0" aria-valuemax="${queue.length || 1}"><span style="width:${queue.length ? (done / queue.length) * 100 : 0}%"></span></div></div><h3>Triggered holdings</h3>${queueRows(queue.filter((q) => q.triggers.length))}<h3>Not yet reviewed (${p.session.remaining} left)</h3><p class="help">This session's selection · up to ${p.session.limit} new holdings per session, largest first. Reviewing or logging a decision removes a holding from this backlog.</p>${queueRows(queue.filter((q) => !q.triggers.length && q.never_reviewed))}<h3>Reviewed this session</h3>${queueRows(queue.filter((q) => !q.triggers.length && !q.never_reviewed))}<details class="quiet-holdings"><summary>Quiet holdings</summary>${
      p.queue
        .filter((q) => !q.needs_attention)
        .map((q) =>
          button(
            q.ticker + " · Review anyway",
            "ticker",
            `data-symbol="${esc(q.ticker)}"`,
          ),
        )
        .join("") || "<p>None</p>"
    }</details></div>${accountCards(p)}<div class="card"><h2>What changed</h2><p class="card-subtitle">Compared with the previous distinct positions for each account; share changes aren’t assumed to be trades.</p>${p.changes.length ? `<div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Change</th><th>Account</th></tr></thead><tbody>${p.changes.map((c) => `<tr><td><span class="ticker-pill small">${esc(c.ticker)}</span></td><td>${esc(c.detail)}</td><td>${esc(c.account)}</td></tr>`).join("")}</tbody></table></div>` : `<p class="muted">${p.baseline ? "Baseline, nothing to compare yet." : "No changes since the previous distinct positions."}</p>`}</div>`;
  }
  function portfolio() {
    const p = state.data.portfolio,
      filter = state.portfolioFilter || "all",
      basis = state.weightBasis || "total";
    let holdings = p.holdings.filter((h) =>
      filter === "stock"
        ? h.asset_type === "stock"
        : filter === "other"
          ? h.asset_type !== "stock"
          : ["IRA", "taxable"].includes(filter)
            ? h.accounts.some((a) => a.account_type === filter)
            : true,
    );
    if (["IRA", "taxable"].includes(filter))
      holdings = holdings.map((h) => {
        const accounts = h.accounts.filter((a) => a.account_type === filter),
          value = accounts.every((a) => a.value != null)
            ? accounts.reduce((s, a) => s + a.value, 0)
            : null,
          basisKnown = accounts.every((a) => a.cost_basis != null);
        return {
          ...h,
          accounts,
          shares: accounts.reduce((s, a) => s + a.shares, 0),
          value,
          value_complete: value != null,
          weight_total: value == null ? null : (value / p.total) * 100,
          weight_stocks:
            value == null || h.asset_type !== "stock"
              ? null
              : (value / p.stocks) * 100,
          gain:
            value == null || !basisKnown
              ? null
              : value - accounts.reduce((s, a) => s + a.cost_basis, 0),
        };
      });
    const sort = state.holdingsSort || "value",
      direction = state.holdingsDirection === "asc" ? 1 : -1;
    holdings.sort(
      (a, b) =>
        direction *
        (sort === "ticker"
          ? a.ticker.localeCompare(b.ticker)
          : (a[sort] ?? -Infinity) - (b[sort] ?? -Infinity)),
    );
    const watches = [...state.data.watchlist].sort((a, b) =>
      state.watchSort === "price"
        ? Number(b.quote.price || 0) - Number(a.quote.price || 0)
        : state.watchSort === "trigger"
          ? Number(b.trigger_hit) - Number(a.trigger_hit)
          : a.ticker.localeCompare(b.ticker),
    );
    const watchlist = `<div class="card"><div class="card-header"><h2>Watchlist</h2><div class="button-row">${button("Refresh watchlist", "refresh-market")}${button("+ Add ticker", "watchlist")}</div></div><div class="list-controls"><label>Sort <select name="watchSort" aria-label="Sort watchlist">${[
      ["ticker", "Ticker"],
      ["price", "Price"],
      ["trigger", "Trigger hit"],
    ]
      .map(
        ([v, l]) =>
          `<option value="${v}" ${state.watchSort === v ? "selected" : ""}>${l}</option>`,
      )
      .join(
        "",
      )}</select></label></div><div class="table-wrap"><table class="watchlist-table"><thead><tr><th>Ticker</th><th>Last price</th><th>As of / source</th><th>Trigger</th><th>Actions</th></tr></thead><tbody>${watches.map((w) => `<tr><td><button class="ticker-link ticker-pill" data-ticker="${esc(w.ticker)}">${esc(w.ticker)}</button><small>${esc(w.quote.company_name || "")}</small></td><td class="num">${w.quote.price == null ? "Unavailable" : money(Number(w.quote.price), 2)}</td><td><small>${esc(w.quote.timestamp || w.quote.as_of || "Not fetched")}<br>${esc(w.quote.source)}</small></td><td>${w.trigger_kind ? `${esc(w.trigger_kind === "price_above" ? "Above" : "Below")} ${money(Number(w.trigger_value), 2)}` : "Research only"} ${w.trigger_hit ? '<span class="badge badge-warn">Trigger hit</span>' : ""}</td><td><div class="button-row">${button("Edit", "watchlist", `data-symbol="${esc(w.ticker)}"`)}${button("Remove", "remove-watch", `data-symbol="${esc(w.ticker)}"`)}</div></td></tr>`).join("") || '<tr><td colspan="5">Research tickers before you own them.</td></tr>'}</tbody></table></div></div>`;
    return `<div class="card"><div class="card-header"><div><h2>Portfolio</h2><p class="card-subtitle">Across accounts · weights use the whole portfolio · latest cached quotes</p></div>${button("Import", "import")}</div><div class="list-controls"><label>Sort <select name="holdingsSort" aria-label="Sort holdings">${[
      ["value", "Value"],
      ["ticker", "Ticker"],
      ["weight_total", "Weight"],
      ["gain", "Gain / loss"],
    ]
      .map(
        ([v, l]) =>
          `<option value="${v}" ${sort === v ? "selected" : ""}>${l}</option>`,
      )
      .join(
        "",
      )}</select></label><label>Order <select name="holdingsDirection" aria-label="Holdings sort direction"><option value="desc" ${direction === -1 ? "selected" : ""}>Descending</option><option value="asc" ${direction === 1 ? "selected" : ""}>Ascending</option></select></label></div><div class="portfolio-controls"><div class="filter-pills" aria-label="Filter holdings">${[
      ["all", "All"],
      ["stock", "Single stocks"],
      ["other", "ETFs & Cash"],
      ["taxable", "Taxable"],
      ["IRA", "IRA"],
    ]
      .map(
        ([v, l]) =>
          `<button class="filter-pill ${filter === v ? "active" : ""}" data-holding-filter="${v}" aria-pressed="${filter === v}">${l}</button>`,
      )
      .join(
        "",
      )}</div><div class="weight-switch" aria-label="Weight denominator">${[
      ["total", "% of total"],
      ["stocks", "% of single stocks"],
    ]
      .map(
        ([v, l]) =>
          `<button class="filter-pill ${basis === v ? "active" : ""}" data-weight-basis="${v}" aria-pressed="${basis === v}">${l}</button>`,
      )
      .join(
        "",
      )}</div></div><div class="table-wrap"><table class="holdings-table"><thead><tr><th>Ticker</th><th>Placement</th><th class="num">Shares</th><th class="num">Value</th><th class="exposure-column">${basis === "total" ? "% of total" : "% of single stocks"}</th><th class="num">Unrealized gain</th></tr></thead><tbody>${holdings
      .map((h, i) => {
        const weight = basis === "total" ? h.weight_total : h.weight_stocks,
          cap =
            basis === "total" && h.asset_type === "stock"
              ? p.settings.position_cap_pct
              : null;
        return `<tr><td><button class="ticker-link ticker-pill" data-ticker="${esc(h.ticker)}">${esc(h.ticker)}</button><small class="asset-label">${esc(h.asset_type)}</small></td><td><div class="placement-pills">${[...new Set(h.accounts.map((a) => a.account_type))].map(pill).join("")}</div></td><td class="num">${h.shares.toLocaleString()}</td><td class="num">${h.value_complete ? money(h.value) : "Unknown"}</td><td><div class="exposure-label num ${cap && weight > cap ? "text-warning" : ""}">${weight == null ? "—" : percent(weight)}</div><div class="exposure-track"><span style="width:${Math.max(0, Math.min(100, weight || 0))}%;background:${colors[i % colors.length]}"></span>${cap ? `<i class="cap-marker" style="left:${cap}%" title="${cap}% position cap"></i>` : ""}</div></td><td class="num ${h.gain > 0 ? "text-success" : h.gain < 0 ? "text-danger" : ""}">${money(h.gain)}</td></tr>`;
      })
      .join(
        "",
      )}</tbody></table></div><p class="help">Markers show the ${p.settings.position_cap_pct}% single-stock cap on total portfolio value.${["IRA", "taxable"].includes(filter) ? " Values reflect the selected account type; weights retain the whole-portfolio denominator." : ""}</p></div><div class="card"><div class="card-header"><div><h2>Single-stock sectors</h2><p class="card-subtitle">Share of single stocks · ${p.settings.stock_sector_cap_pct}% policy cap · ETFs are not looked through</p></div></div><div class="sector-bars">${p.sectors.map((s) => `<div class="sector-row"><div><strong>${esc(s.sector)}</strong><span class="num ${s.weight_stocks > p.settings.stock_sector_cap_pct ? "text-warning" : ""}">${percent(s.weight_stocks)}</span></div><div class="exposure-track"><span style="width:${s.weight_stocks}%;background:${s.weight_stocks > p.settings.stock_sector_cap_pct ? "var(--warning)" : "var(--primary)"}"></span><i class="cap-marker" style="left:${p.settings.stock_sector_cap_pct}%" title="${p.settings.stock_sector_cap_pct}% sector cap"></i></div></div>`).join("") || '<p class="muted">No single stocks imported.</p>'}</div></div>${watchlist}${washView()}${accountCards(p)}`;
  }
  function tickerHeader() {
    const p = state.data.portfolio,
      h = p.holdings.find((h) => h.ticker === state.ticker),
      q = p.queue.find((q) => q.ticker === state.ticker),
      journal = state.data.journal.find((j) => j.ticker === state.ticker);
    return `<div class="ticker-workspace-header"><div class="ticker-title-line"><button class="back-button" data-view="home" aria-label="Back to Home">←</button><h1>${esc(state.ticker)}</h1>${q ? statusBadge(q.status) : ""}<span class="ticker-quote num">${h || q?.price != null ? money(h?.price ?? q.price, 2) : "Research ticker"}</span>${h ? `<span class="muted ticker-weight">${percent(h.weight_total)} of total</span>` : ""}</div><div class="ticker-actions">${button("Update brief", "brief", `data-symbol="${esc(state.ticker)}"`)}${button("Pre-trade check", "pretrade", `data-symbol="${esc(state.ticker)}"`)}${button("Log decision", "journal", `data-symbol="${esc(state.ticker)}"`, true)}${button("Refresh SEC filings", "filings", `data-symbol="${esc(state.ticker)}"`)}</div></div><div class="invalidation-bar"><span class="eyebrow">What would change my mind</span><span>${esc(journal?.invalidation || "Add thesis invalidation criteria when you log a decision.")}</span></div><nav class="ws-subtabs" aria-label="Holding views">${[
      ["review", "Review"],
      ["brief", "Brief"],
      ["chart", "Chart & indicators"],
      ["lots", "Lots & tax"],
      ["journal", "Journal"],
    ]
      .map(
        ([k, v]) =>
          `<button class="${state.tab === k ? "active" : ""}" data-tab="${k}">${v}</button>`,
      )
      .join("")}</nav><div id="tickerContent"></div>`;
  }
  return { home, portfolio, tickerHeader };
}
