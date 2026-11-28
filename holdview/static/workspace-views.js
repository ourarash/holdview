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
  function readableDate(value) {
    if (!value) return "Not fetched";
    const d = new Date(value.length === 10 ? value + "T12:00:00" : value);
    return Number.isNaN(d.getTime()) ? "Date unavailable" : d.toLocaleString(undefined, {dateStyle:"medium", ...(value.length > 10 ? {timeStyle:"short", timeZone:state.data.portfolio.settings.timezone} : {})});
  }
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
      )}</div>${freshness(p)}${p.warnings.map((w) => `<div class="callout">${esc(w)}</div>`).join("")}<div class="card"><div class="card-header"><div><h2>Needs a look <span class="section-secondary">· Session queue</span></h2><p class="card-subtitle">Triggers remain visible as you review and decide.</p></div>${button("Review next", "weekly")}</div><div class="queue-progress"><span>${done} of ${queue.length} decided</span><div class="queue-track" role="progressbar" aria-label="Decisions completed" aria-valuenow="${done}" aria-valuemin="0" aria-valuemax="${queue.length || 1}"><span style="width:${queue.length ? (done / queue.length) * 100 : 0}%"></span></div></div><h3>Triggered holdings</h3>${queueRows(queue.filter((q) => q.triggers.length))}<h3>Not yet reviewed (${p.session.remaining} left)</h3><p class="help">This session's selection · up to ${p.session.limit} new holdings per session, largest first. Reviewing or logging a decision removes a holding from this backlog.</p>${queueRows(queue.filter((q) => !q.triggers.length && q.never_reviewed))}<h3>Reviewed this session</h3>${queueRows(queue.filter((q) => !q.triggers.length && !q.never_reviewed))}<details class="quiet-holdings"><summary>Quiet holdings</summary>${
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
    }</details></div>${balances.snapshot()}${accountCards(p)}<div class="card"><h2>What changed</h2><p class="card-subtitle">Compared with the previous distinct positions for each account; share changes aren’t assumed to be trades.</p>${p.changes.length ? `<div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Change</th><th>Account</th></tr></thead><tbody>${p.changes.map((c) => `<tr><td><span class="ticker-pill small">${esc(c.ticker)}</span></td><td>${esc(c.detail)}</td><td>${esc(c.account)}</td></tr>`).join("")}</tbody></table></div>` : `<p class="muted">${p.baseline ? "Baseline, nothing to compare yet." : "No changes since the previous distinct positions."}</p>`}</div>`;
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
      )}</select></label></div><div class="table-wrap"><table class="watchlist-table"><thead><tr><th>Ticker</th><th>Last price</th><th>As of / source</th><th>Trigger</th><th>Actions</th></tr></thead><tbody>${watches.map((w) => `<tr><td><button class="ticker-link ticker-pill" data-ticker="${esc(w.ticker)}">${esc(w.ticker)}</button><small>${esc(w.quote.company_name || "")}</small></td><td class="num">${w.quote.price == null ? "Unavailable" : money(Number(w.quote.price), 2)}</td><td><small>${esc(readableDate(w.quote.timestamp || w.quote.as_of))}<br>${esc(w.quote.source)}</small></td><td>${w.trigger_kind ? `${esc(w.trigger_kind === "price_above" ? "Above" : "Below")} ${money(Number(w.trigger_value), 2)}` : "Research only"} ${w.trigger_hit ? '<span class="badge badge-warn">Trigger hit</span>' : ""}</td><td><div class="button-row">${button("Edit", "watchlist", `data-symbol="${esc(w.ticker)}"`)}${button("Remove", "remove-watch", `data-symbol="${esc(w.ticker)}"`)}</div></td></tr>`).join("") || '<tr><td colspan="5">Research tickers before you own them.</td></tr>'}</tbody></table></div></div>`;
    return `<div class="card"><div class="card-header"><div><h2>Portfolio</h2><p class="card-subtitle">${esc(balances.scope().label)} · weights use the whole portfolio · latest cached quotes</p></div><div class="button-row">${balances.selector()}${button("Import", "import")}</div></div><div class="portfolio-grouping filter-pills" aria-label="Portfolio grouping"><button class="filter-pill ${state.portfolioGrouping !== "accounts" ? "active" : ""}" data-portfolio-grouping="merged">Merged (by ticker)</button><button class="filter-pill ${state.portfolioGrouping === "accounts" ? "active" : ""}" data-portfolio-grouping="accounts">By account</button></div>${balances.categories(balances.scope())}<div class="list-controls"><label>Sort <select name="holdingsSort" aria-label="Sort holdings">${[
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
      ["etf", "ETFs"],
      ["fund", "Funds"],
      ["cash", "Cash"],
      ["unclassified", "Unclassified"],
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
      )}</div></div>${balances.positions()}<p class="help">% of total and % of single stocks use the whole-portfolio denominator. By account also shows % of each account. Markers show the ${p.settings.position_cap_pct}% position review threshold.</p></div><div class="card"><div class="card-header"><div><h2>Single-stock sectors</h2><p class="card-subtitle">Across all accounts · share of single stocks · ${p.settings.stock_sector_cap_pct}% policy cap · ETFs are not looked through</p></div></div><div class="sector-bars">${!p.classifications_complete ? `<div class="button-row"><span class="badge badge-neutral">Sector breakdown unavailable</span>${button("Fill missing categories", "classify-assets")}</div>` : p.sectors.length && p.sectors.every((s) => /unclassified|unknown/i.test(s.sector)) ? `<div class="button-row"><span class="badge badge-neutral" title="SEC sector labels have not been fetched yet.">Sector unknown</span>${button("Fetch SEC sectors", "filings")}</div>` : p.sectors.map((s) => `<div class="sector-row"><div><strong>${esc(s.sector)}</strong><span class="num ${s.weight_stocks > p.settings.stock_sector_cap_pct ? "text-warning" : ""}">${percent(s.weight_stocks)}</span></div><div class="exposure-track"><span style="width:${s.weight_stocks}%;background:${s.weight_stocks > p.settings.stock_sector_cap_pct ? "var(--warning)" : "var(--primary)"}"></span><i class="cap-marker" style="left:${p.settings.stock_sector_cap_pct}%" title="${p.settings.stock_sector_cap_pct}% sector cap"></i></div></div>`).join("") || '<p class="muted">No single stocks imported.</p>'}</div></div>${watchlist}${washView()}${accountCards(p)}`;
  }
  function tickerHeader() {
    const p = state.data.portfolio,
      h = p.holdings.find((h) => h.ticker === state.ticker),
      q = p.queue.find((q) => q.ticker === state.ticker),
      journal = state.data.journal.find((j) => j.ticker === state.ticker);
    return `<div class="ticker-workspace-header"><div class="ticker-title-line"><button class="back-button" data-view="home" aria-label="Back to Home">←</button><h1>${esc(state.ticker)}</h1>${q ? statusBadge(q.status) : ""}<span class="ticker-quote num">${h || q?.price != null ? money(h?.price ?? q.price, 2) : "Research ticker"}</span>${h ? `<span class="muted ticker-weight">${percent(h.weight_total)} of total</span>` : ""}</div><div class="ticker-actions">${button(state.data.files.some((f) => f.path === `briefs/${state.ticker}.md`) ? "Update brief" : "Create brief", "brief", `data-symbol="${esc(state.ticker)}"`)}${button("Pre-trade check", "pretrade", `data-symbol="${esc(state.ticker)}"`)}${button("Log decision", "journal", `data-symbol="${esc(state.ticker)}"`, true)}${button("Refresh SEC filings", "filings", `data-symbol="${esc(state.ticker)}"`)}</div></div><div class="invalidation-bar"><span class="eyebrow">What would change my mind</span><span>${esc(journal?.invalidation || "Add thesis invalidation criteria when you log a decision.")}</span></div><nav class="ws-subtabs" aria-label="Holding views">${[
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
