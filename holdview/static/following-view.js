const money = (v) =>
  v == null
    ? "Unavailable"
    : Number(v).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 2 });
const titles = { insiders: "Insiders", funds: "Funds", congress: "Congress" };
function dates(row, esc) {
  return row.source_kind === "funds"
    ? `Quarter ended ` +
        "".concat(esc(row.quarter)) +
        ` · Disclosed ` +
        "".concat(esc(row.disclosed)) +
        ` (` +
        "".concat(row.lag_days ?? "unknown") +
        ` days after quarter-end). Trade date unavailable.`
    : `Traded ${esc(row.traded)} · Disclosed ${esc(row.disclosed)} (${row.lag_days ?? "unknown"} days later)`;
}
function sentence(row, esc) {
  const who = esc(row.person),
    symbol = esc(row.ticker || row.security || "CUSIP " + row.cusip);
  if (row.source_kind === "funds")
    return `${who} · ${esc(row.change)} ${symbol}${row.put_call ? " · " + esc(row.put_call) + " option" : ""}`;
  if (row.source_kind === "congress")
    return `${who} (${esc(row.owner)}) · ${esc(row.type)} ${symbol} · ${esc(row.range_label)}`;
  return `${who} · ${esc(row.type)} ${esc(row.shares)} ${symbol} shares${row.price == null ? " · price unavailable" : " at " + money(row.price)}`;
}
function card(row, esc, compact = false) {
  const source = /^https:\/\//.test(row.source_url || "")
    ? `<a href="${esc(row.source_url)}" target="_blank" rel="noopener">Original filing</a>`
    : "Source unavailable";
  return (
    `<article class="following-item" data-follow-item="` +
    "".concat(esc(row.id)) +
    `"><div class="following-item-heading">
    ` +
    "".concat(
      row.ticker
        ? `<button class="ticker-pill" data-ticker="${esc(row.ticker)}">${esc(row.ticker)}</button>`
        : `<span class="ticker-pill">${esc(row.cusip || "Unmapped")}</span>`,
    ) +
    `
    <small>` +
    "".concat(titles[row.source_kind]) +
    "".concat(row.new ? " · New" : "") +
    `</small></div><p>` +
    "".concat(sentence(row, esc)) +
    `</p>
    <p class="help">` +
    "".concat(dates(row, esc)) +
    `</p><p class="help">${row.held ? "In your portfolio" : "Not in your portfolio"} · ` +
    `${row.watching ? "On your watchlist" : "Not on your watchlist"}</p>` +
    "".concat(
      compact
        ? ""
        : `<div class="button-row following-actions">
      <button class="pill-btn"` +
            ` data-follow-operation="watch" data-id="` +
            "".concat(esc(row.id)) +
            `" ` +
            "".concat(row.ticker ? "" : "disabled") +
            `>Watch</button>
      <button class="pill-btn" data-follow-operation="brief" data-id="` +
            "".concat(esc(row.id)) +
            `" ` +
            "".concat(row.ticker ? "" : "disabled") +
            `>Start brief</button>
      <button class="pill-btn" data-follow-operation="review" data-id="` +
            "".concat(esc(row.id)) +
            `" ` +
            "".concat(row.ticker ? "" : "disabled") +
            `>Add to review</button>
      <button class="text-button" data-follow-operation="dismiss"` +
            ` data-id="` +
            "".concat(esc(row.id)) +
            `">Dismiss</button>
      ` +
            "".concat(
              row.source_kind === "funds" && !row.ticker
                ? `<button class="text-button" data-follow-map="${esc(row.cusip)}">Identify this CUSIP</button>`
                : "",
            ) +
            `</div>`,
    ) +
    `
    <details><summary>Details</summary><p>` +
    "".concat(source) +
    `</p>
      ` +
    "".concat(
      row.source_kind === "insiders"
        ? `<p>` +
            "".concat(row.amount == null ? "Value unavailable" : "Reported value " + money(row.amount)) +
            ` · 10b5-1 flag: ` +
            "".concat(row.planned == null ? "unavailable" : row.planned ? "Yes" : "No") +
            "".concat(row.amendment ? " · Amendment" : "") +
            `</p>
        <p>` +
            "".concat(
              esc(
                row.owners
                  .map(
                    (o) =>
                      o.name +
                      (o.officer_title
                        ? " · " + o.officer_title
                        : o.director
                          ? " · Director"
                          : o.ten_percent
                            ? " · 10% owner"
                            : " · role unavailable"),
                  )
                  .join("; "),
              ),
            ) +
            `</p>
        ` +
            "".concat(
              Object.entries(row.footnotes || {})
                .map(([id, text]) => `<p class="help">${esc(id)}: ${esc(text)}</p>`)
                .join(""),
            )
        : "",
    ) +
    `
      ` +
    "".concat(
      row.source_kind === "funds"
        ? `<p>Prior shares: ` +
            "".concat(esc(row.previous_shares ?? "Not reported / unavailable")) +
            ` · Current shares: ` +
            "".concat(esc(row.current_shares ?? "Not reported / unavailable")) +
            ` · Class ` +
            "".concat(esc(row.class)) +
            ` · ` +
            "".concat(esc(row.share_type)) +
            ` ` +
            "".concat(esc(row.put_call)) +
            `</p><p class="help">CUSIP ` +
            "".concat(esc(row.cusip)) +
            "".concat(
              row.mapping_source
                ? " · mapping has a saved source"
                : " · ticker mapping unavailable; no company-name guess was used",
            ) +
            `.</p>`
        : "",
    ) +
    `
      ` +
    "".concat(
      row.pdf_path
        ? `<button class="text-button" data-follow-pdf="` +
            "".concat(esc(row.id)) +
            `">Open PDF · p. ` +
            "".concat(row.page) +
            `</button><blockquote>` +
            "".concat(esc(row.quote)) +
            `</blockquote><p class="help">Agent-proposed fields, confirmed by you; the range is not a` +
            ` precise trade value.</p>`
        : "",
    ) +
    `
      <p class="help">` +
    "".concat(esc(row.accession || "")) +
    ` · Disclosed filing facts, not a recommendation to repeat a trade.</p>
    </details></article>`
  );
}
export function followingHome(state, esc) {
  const feed = state.data.following;
  if (!feed) {
    if (state.data?.deferred?.includes("following")) {
      return (
        `<section class="card following-home skeleton-card" aria-busy="true">` +
        `<div class="card-header"><h2>Following</h2></div>` +
        `<span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line short"></span>` +
        `</section>`
      );
    }
    return "";
  }
  const fresh = feed.items.filter((r) => r.new && !r.routine).slice(0, 3);
  return (
    `<section class="card following-home"><div class="card-header"><h2>Following` +
    "".concat(feed.new ? " · " + feed.new + " new" : "") +
    `</h2>
    <button class="text-button" data-follow-open>See all</button></div>` +
    "".concat(
      fresh.length
        ? fresh
            .map((r) =>
              `<p><button class="text-button" data-follow-open data-follow-item-id="${esc(r.id)}">` +
              `${sentence(r, esc)}</button><small class="asset-label">${dates(r, esc)}</small></p>`,
            )
            .join("")
        : `<p class="muted">` +
            "".concat(
              feed.items.length
                ? "Nothing new in the cached disclosures."
                : "No cached disclosures yet. Use Refresh data at the top to check enabled sources.",
            ) +
            `</p>`,
    ) +
    `</section>`
  );
}
export function followingStrip(state, ticker, esc) {
  if (!["review", "brief", "chart"].includes(state.tab)) return "";
  const rows = (state.data.following?.items || []).filter((r) => r.ticker === ticker);
  if(!rows.length)return "";
  const summary = rows.length
    ? Object.entries(titles)
        .flatMap(([kind, label]) => {
          const disclosed = rows.filter((r) => r.source_kind === kind && !r.routine);
          if (!disclosed.length) return [];
          const buys = disclosed.filter((r) => r.type === "buy").length;
          const sales = disclosed.filter((r) => r.type === "sell").length;
          const buyLabel = kind === "funds" ? "addition" : "buy";
          const saleLabel = kind === "funds" ? "reduction" : "sale";
          return [`${label}: ${buys} ${buyLabel}${buys === 1 ? "" : "s"}, ` +
            `${sales} ${saleLabel}${sales === 1 ? "" : "s"} in cached filings`];
        })
        .join(" · ")
    : "Disclosed activity not loaded for this ticker";
  return `<details class="following-strip"><summary>Who’s trading this · ${esc(summary || "Routine disclosures only")}</summary>
    ${
      rows
        .slice(0, 12)
        .map((r) => card(r, esc, true))
        .join("") ||
      '<p class="help">Refresh enabled sources from Following. No activity is inferred from missing data.</p>'
    }
    <button class="text-button" data-follow-open>Open Following</button></details>`;
}
export function followingPage({ state, esc }) {
  const feed = state.data.following,
    tab = state.followingTab || "insiders";
  if (!feed) {
    if (state.data?.deferred?.includes("following")) {
      return (
        `<section class="card following-page skeleton-card" aria-busy="true">` +
        `<div class="card-header"><div><h2>Following</h2></div></div>` +
        `<span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line"></span><span class="skeleton-line short"></span>` +
        `</section>`
      );
    }
    return "";
  }
  const scope = state.followingScope || "relevant",
    type = state.followingType || "all";
  const all = feed.items.filter(
    (r) =>
      r.source_kind === tab &&
      (scope !== "watch" || r.watching) &&
      (scope !== "followed" || r.followed) &&
      (type === "all" || r.type === type),
  );
  const main = all.filter((r) => !r.routine),
    routine = all.filter((r) => r.routine);
  const contact = state.data.portfolio.sec_ready
    ? ""
    : `<p class="help">SEC downloads need your name and contact email.
    <button class="text-button" data-follow-contact>Set SEC contact</button></p>`;
  return (
    `<section class="card following-page"><div class="card-header"><div><h2>Following</h2><p` +
    ` class="card-subtitle">Delayed disclosures to research alongside your holdings.</p></div>
   ` +
    ` <div class="button-row"><button class="pill-btn" data-follow-refresh>Refresh` +
    ` disclosures</button><button class="text-button"` +
    ` data-follow-settings>Settings</button></div></div>
    ${contact}<nav class="ws-subtabs"` +
    ` aria-label="Following sources">` +
    "".concat(
      Object.entries(titles)
        .map(
          ([key, label]) =>
            `<button class="${key === tab ? "active" : ""}" data-follow-tab="${key}">${label}</button>`,
        )
        .join(""),
    ) +
    `</nav>
    ` +
    "".concat(
      !feed.settings.sources[tab]
        ? `<p class="callout">${titles[tab]} is off. <button class="text-button" data-follow-enable="${tab}">Enable ${titles[tab]}</button></p>`
        : "",
    ) +
    `
    <div class="button-row following-filters"><label>Show <select aria-label="Following scope"` +
    ` data-follow-filter="scope"><option value="relevant">Held, watched &amp;` +
    ` followed</option><option value="watch">Watchlist</option><option value="followed">People I` +
    ` follow</option></select></label>
      <label>Activity <select aria-label="Following activity"` +
    ` data-follow-filter="type"><option value="all">All</option><option` +
    ` value="buy">Buys</option><option value="sell">Sales</option></select></label></div>
    ` +
    "".concat(
      tab === "congress"
        ? `<p><a href="https://disclosures-clerk.house.gov/FinancialDisclosure" target="_blank"` +
            ` rel="noopener">Find a House filing</a> · <a href="https://efdsearch.senate.gov/search/"` +
            ` target="_blank" rel="noopener">Find a Senate filing</a></p>
      <p class="help">Save a` +
            ` selected transaction PDF and upload it in Sources &amp; PDFs. Senate terms must be accepted by` +
            ` you in your browser.</p>
      <div class="button-row"><button class="pill-btn"` +
            ` data-follow-congress>Read a selected filing with AI</button><button class="text-button"` +
            ` data-follow-proposals>Review saved proposals</button></div>`
        : "",
    ) +
    `
    <div class="following-feed">` +
    "".concat(
      main
        .slice(0, 100)
        .map((r) => card(r, esc))
        .join("") || '<p class="muted">No matching activity in the cached coverage.</p>',
    ) +
    `</div>
    ` +
    "".concat(
      routine.length
        ? `<details class="following-routine" ` +
            "".concat(feed.settings.collapse_routine ? "" : "open") +
            `><summary>+` +
            "".concat(routine.length) +
            ` routine, planned or amended transactions</summary>` +
            "".concat(
              routine
                .slice(0, 100)
                .map((r) => card(r, esc))
                .join(""),
            ) +
            `</details>`
        : "",
    ) +
    `
    ` +
    "".concat(
      all.length > 100
        ? '<p class="help">Showing the latest 100 entries in each section. Original cached filings remain available.</p>'
        : "",
    ) +
    `
    <details class="following-people"><summary>People &amp; funds you follow (` +
    "".concat(feed.people.length) +
    `)</summary>
      ` +
    "".concat(
      feed.people
        .map(
          (p) => `<div class="button-row"><span>${esc(p.name)} · ${titles[p.kind]}</span>
        ${p.kind === "funds" ? `<button class="text-button" data-follow-overlap="${esc(p.id)}">Top 10 overlap</button>` : ""}
        <button class="text-button" data-follow-score="${esc(p.id)}" data-kind="${p.kind}">Disclosure outcomes</button>
        <button class="text-button" data-follow-remove="${esc(p.id)}" data-kind="${p.kind}">Remove</button></div>`,
        )
        .join("") || "<p>No automatic follows.</p>",
    ) +
    `
      <form id="followingSearch"><label class="form-field">` +
    "".concat(
      tab === "congress" ? "Find a member in confirmed filings" : "Search public SEC entities by name or CIK",
    ) +
    `<input name="query" aria-label="Person or fund name" required></label>
      <button` +
    ` class="pill-btn">Search names</button></form><div id="followingSearchResults"></div>
      ` +
    "".concat(
      tab === "funds"
        ? `<p class="help">Try ` +
            "".concat(
              feed.starter_searches
                .map((q) => `<button class="text-button" data-follow-search="${esc(q)}">${esc(q)}</button>`)
                .join(" · "),
            ) +
            `. Nothing is followed until you select it.</p>`
        : "",
    ) +
    `</details>
    <details><summary>Source status and coverage</summary>` +
    "".concat(
      Object.entries(feed.statuses)
        .map(
          ([name, s]) =>
            `<p><strong>` +
            "".concat(esc(name.replace(":", " · "))) +
            `</strong> · ` +
            "".concat(
              s.updated ? "Updated " + esc(new Date(s.updated).toLocaleString()) : "No successful refresh",
            ) +
            `
      ` +
            "".concat(s.error ? `<span class="help">${esc(s.error)}</span>` : "") +
            "".concat(
              s.limited
                ? '<span class="help">Coverage is limited to the configured number of recent filings.</span>'
                : "",
            ) +
            `<small class="asset-label">` +
            "".concat(esc(s.coverage || "")) +
            `</small></p>`,
        )
        .join("") || '<p class="help">No source refresh yet.</p>',
    ) +
    `</details></section>`
  );
}

export { titles };
