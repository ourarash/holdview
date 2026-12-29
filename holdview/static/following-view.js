import { fundsHtml } from "./fund-profile-view.js";
import { listCardSkeleton } from "./skeletons.js";
import { tickerFilterBlock } from "./ticker-activity.js";
import { houseProfileHtml, PROFILE_TABS } from "./house-profile-view.js";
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
const titleCase = (s) => String(s || "").toLowerCase().replace(/(^|[\s'-])([a-z])/g, (m, a, b) => a + b.toUpperCase());
const shortMoney = (v) => {
  const n = Number(v);
  if (v == null || v === "" || !Number.isFinite(n)) return "";
  const a = Math.abs(n);
  return a >= 1e9 ? `$${(n / 1e9).toFixed(1)}B` : a >= 1e6 ? `$${(n / 1e6).toFixed(1)}M` : a >= 1e3 ? `$${Math.round(n / 1e3)}K` : money(n);
};
const shortDate = (d) => {
  const t = new Date(`${d}T12:00:00`);
  if (!d || Number.isNaN(t.getTime())) return d || "";
  const sameYear = t.getFullYear() === new Date().getFullYear();
  return t.toLocaleDateString(undefined, sameYear ? { month: "short", day: "numeric" } : { month: "short", day: "numeric", year: "numeric" });
};
// SEC Form 4 lists people as "LAST FIRST MIDDLE". Show "First Middle Last"; leave company names alone.
export const personName = (raw) => {
  const name = titleCase(raw).trim();
  const parts = name.split(/\s+/);
  if (parts.length < 2 || parts.length > 4 || /\b(inc|llc|lp|l\.p|trust|capital|fund|corp|co|holdings|management|partners|group|ltd|plc|bank|foundation)\b\.?/i.test(name)) return name;
  return [...parts.slice(1), parts[0]].join(" ");
};
const verbs = { buy: "Bought", sell: "Sold" };
function role(row) {
  const o = row.owners?.[0];
  return o ? o.officer_title || (o.director ? "Director" : o.ten_percent ? "10% owner" : "") : "";
}
// One scannable line: what happened and how big. The person, price and timing go on the quieter line below.
function headline(row, esc) {
  if (row.source_kind !== "insiders") return sentence(row, esc);
  const verb = verbs[row.type] || titleCase(row.type);
  const shares = Number(row.shares);
  const size = row.shares !== "" && Number.isFinite(shares) ? `${shares.toLocaleString()} shares` : "Shares unavailable";
  const value = shortMoney(row.amount);
  return `<span class="follow-type" data-type="${esc(row.type)}">${esc(verb)}</span> <strong>${esc(size)}</strong>` +
    (value ? ` · ${esc(value)}` : "");
}
function meta(row, esc) {
  if (row.source_kind !== "insiders") return dates(row, esc);
  const lag = row.lag_days == null ? "report date unavailable" : `reported ${row.lag_days} day${row.lag_days === 1 ? "" : "s"} later`;
  return [
    esc(personName(row.person)) + (role(row) ? `, ${esc(role(row))}` : ""),
    row.price == null || row.price === "" ? "price unavailable" : `at ${money(row.price)}`,
    lag,
  ].join(" · ");
}
function card(row, esc, compact = false, followed = new Set()) {
  const source = /^https:\/\//.test(row.source_url || "")
    ? `<a href="${esc(row.source_url)}" target="_blank" rel="noopener">Original filing</a>`
    : "Source unavailable";
  const when = row.traded || row.disclosed;
  const tags = [
    row.new ? `<span class="badge badge-info">New</span>` : "",
    row.held ? `<span class="follow-tag">In your portfolio</span>` : "",
    row.watching ? `<span class="follow-tag">On your watchlist</span>` : "",
    !row.held && !row.watching ? `<span class="follow-tag">Not in your portfolio</span>` : "",
  ].join("");
  const op = (name, label) =>
    `<button class="text-button" data-follow-operation="${name}" data-id="${esc(row.id)}"${row.ticker ? "" : " disabled"}>${label}</button>`;
  return (
    `<article class="following-item" data-follow-item="${esc(row.id)}" data-kind="${esc(row.source_kind)}">` +
    (row.ticker
      ? `<button class="ticker-pill following-ticker" data-ticker="${esc(row.ticker)}">${esc(row.ticker)}</button>`
      : `<span class="ticker-pill following-ticker">${esc(row.cusip || "Unmapped")}</span>`) +
    `<p class="following-headline">${headline(row, esc)}</p>` +
    `<small class="following-when" title="Traded ${esc(row.traded || "unavailable")} · disclosed ${esc(row.disclosed || "unavailable")}">${esc(shortDate(when))}</small>` +
    `<p class="following-meta">${meta(row, esc)}</p>` +
    `<div class="following-tags">${tags}</div>` +
    (compact
      ? ""
      : `<div class="following-actions">${op("watch", "Watch")}${op("brief", "Start brief")}${op("review", "Add to review")}` +
        `<button class="text-button" data-follow-operation="dismiss" data-id="${esc(row.id)}">Dismiss</button>` +
        (row.source_kind === "insiders" && row.owners?.[0]?.cik && !followed.has(String(row.owners[0].cik).replace(/^0+/, ""))
          ? `<button class="text-button" data-follow-add="${esc(row.owners[0].cik)}" data-kind="insiders"` +
            ` title="See this person’s trades at any company">Follow ${esc(personName(row.owners[0].name).split(" ")[0])}</button>`
          : "") +
        (row.source_kind === "funds" && !row.ticker
          ? `<button class="text-button" data-follow-map="${esc(row.cusip)}">Identify this CUSIP</button>`
          : "") +
        `</div>`) +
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
        `<div class="card-header"><h2>Insiders, funds &amp; Congress</h2></div>` +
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
                : "No cached disclosures yet. Use Refresh all stocks at the top to check enabled sources.",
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
    <button class="text-button" data-follow-open>See all insider, fund &amp; Congress trades</button></details>`;
}
// The House member picker. Members load once from /api/following/house/members; typing only filters them.
export function houseMembersHtml(state, esc) {
  const data = state.houseMembers;
  if (!data) return listCardSkeleton({ statusText: "Loading House members…", rows: 4 });
  if (data.error) return `<p class="help">Couldn’t load the House index: ${esc(data.error)}</p>`;
  const words = String(state.houseFilter || "").toLowerCase().split(/\s+/).filter(Boolean);
  const matches = data.members.filter((m) => {
    const hay = `${m.name} ${m.district}`.toLowerCase();
    return words.every((w) => hay.includes(w));
  });
  // Members you follow are pinned in their own group; the rest list below them.
  const mine = matches.filter((m) => m.followed);
  const others = matches.filter((m) => !m.followed);
  const shown = others.slice(0, words.length ? 20 : 8);
  const day = (d) => new Date(`${d}T12:00:00`);
  const fmt = (d, opts) => (Number.isNaN(day(d).getTime()) ? d || "date unavailable" : day(d).toLocaleDateString(undefined, opts));
  const full = (d) => fmt(d, { month: "short", day: "numeric", year: "numeric" });
  const short = (d) => fmt(d, { month: "short", day: "numeric" });
  // Reports already saved to Sources (matched by their official URL), so you can see what you have read.
  const saved = new Set((state.data?.research || []).map((r) => r.source_url).filter(Boolean));
  const initials = (name) =>
    name
      .split(/\s+/)
      .filter((w) => /^[A-Za-z]/.test(w) && !/\.$/.test(w))
      .map((w) => w[0])
      .filter((_, i, a) => i === 0 || i === a.length - 1)
      .join("")
      .toUpperCase();
  const tickerBlock = tickerFilterBlock(state, esc, "congress");
  if (tickerBlock && !shown.length && !mine.length) return tickerBlock;
  if (!shown.length && !mine.length) return `<p class="help">No House member matches “${esc(state.houseFilter)}” in this year’s or last year’s trade reports.</p>`;
  const panel = (m) => {
    const pick = m.reports.find((r) => r.doc_id === state.houseReport) || m.reports[0];
    const years = [...new Set(m.reports.map((r) => r.year))].sort((a, b) => b - a);
    const isSaved = saved.has(pick.url);
    const key = `${pick.year}-${pick.doc_id}`;
    // Trades read from the report itself: plain rows, nothing tracked until you add them.
    const label = { buy: "Bought", sell: "Sold", "partial sale": "Sold part", exchange: "Exchanged" };
    const filedTrades = (got) => {
      if (!got) return `<p class="help">Reading the filed report…</p>`;
      if (got.error) return `<p class="help">Couldn’t read this report: ${esc(got.error)}. Use View PDF.</p>`;
      if (!got.trades.length)
        return `<p class="help">This report isn’t machine-readable (likely a scanned paper filing). Use View PDF, or Read with AI.</p>`;
      const all = state.houseTradesAll === key;
      const rows = all ? got.trades : got.trades.slice(0, 10);
      return (
        `<p class="following-suggest-label">${got.trades.length} trade${got.trades.length === 1 ? "" : "s"} in this report</p>` +
        `<ul class="house-trades">` +
        rows
          .map(
            (r) =>
              `<li${r.description ? ` title="${esc(r.description)}"` : ""}>` +
              `<span class="follow-type" data-type="${r.type === "partial sale" ? "sell" : esc(r.type)}">${esc(label[r.type] || r.type)}</span>` +
              `<span class="house-trade-what">${r.ticker ? `<button class="ticker-pill house-ticker" data-ticker="${esc(r.ticker)}" title="Open ${esc(r.ticker)}">${esc(r.ticker)}</button> ` : ""}${esc(r.asset)}</span>` +
              `<span class="help">${esc(r.amount)} · ${esc(short(r.traded))}${r.owner !== "self" ? ` · ${esc(r.owner)}` : ""}` +
              `${r.subholding ? ` · ${esc(r.subholding)}` : ""}</span></li>`,
          )
          .join("") +
        `</ul>` +
        (got.trades.length > rows.length
          ? `<button class="text-button" data-house-all="${esc(key)}">Show all ${got.trades.length} trades</button>`
          : "") +
        `<p class="help house-trades-note">Read from the filed report. These aren’t in your Following feed until you add them with Read with AI.</p>`
      );
    };
    // What the selected report says: confirmed trades first, then an agent's proposal waiting for you,
    // otherwise the trades read straight from the filed report's text (fetched by the page, kept in state.houseTrades).
    const confirmed = pick.trades || [];
    const proposal = (state.houseProposals || []).find((p) => (p.rows || []).some((r) => r.source_url === pick.url));
    const range = (r) => r.range_label || [r.amount_lower, r.amount_upper].filter(Boolean).join("–");
    const verb = { buy: "Bought", sell: "Sold", exchange: "Exchanged" };
    const owner = (o) => (o && !["self", "unavailable"].includes(o) ? ` · ${o}` : "");
    const reported = confirmed.length
      ? `<p class="following-suggest-label">Trades in this report</p><ul class="house-trades">` +
        confirmed
          .map(
            (r) =>
              `<li><span class="follow-type" data-type="${esc(r.type)}">${esc(verb[r.type] || r.type)}</span>` +
              `<span class="house-trade-what">${r.ticker ? `<button class="ticker-pill house-ticker" data-ticker="${esc(r.ticker)}" title="Open ${esc(r.ticker)}">${esc(r.ticker)}</button> ` : ""}${esc(r.security)}</span>` +
              `<span class="help">${esc(range(r))} · ${esc(short(r.traded))}${esc(owner(r.owner))}</span></li>`,
          )
          .join("") +
        `</ul>`
      : proposal
        ? `<p class="house-proposed">An agent found ${proposal.rows.filter((r) => r.source_url === pick.url).length} trade(s) in this report. ` +
          `They aren’t tracked until you confirm them. <button class="text-button" data-house-proposal="${esc(proposal.id)}">Review and confirm</button></p>`
        : `<div class="house-reported" data-house-trades="${esc(key)}"` +
          ` data-src="/api/following/house/trades?year=${encodeURIComponent(pick.year)}&amp;doc=${encodeURIComponent(pick.doc_id)}">` +
          filedTrades(state.houseTrades?.[key]) +
          `</div>`;
    // Profile tabs first; "Reports" keeps the per-report view (dates, trades, Read with AI).
    const tab = state.houseTab || "overview";
    const tabs =
      `<div class="hp-tabs" role="tablist" aria-label="${esc(m.name)}">` +
      PROFILE_TABS.map(
        ([id, name]) => `<button role="tab" class="hp-tab${tab === id ? " on" : ""}" aria-selected="${tab === id}" data-house-tab="${id}">${name}</button>`,
      ).join("") +
      `</div>`;
    if (tab !== "reports")
      return `<div class="house-detail">${tabs}<div class="hp-body" role="tabpanel">${houseProfileHtml(state.houseProfiles?.[m.id], tab, esc)}</div></div>`;
    return (
      `<div class="house-detail">` +
      tabs +
      years
        .map(
          (y) =>
            `<div class="house-year"><span class="house-year-label">${esc(y)}</span><div class="house-chips" role="group" aria-label="${esc(y)} reports">` +
            m.reports
              .filter((r) => r.year === y)
              .map(
                (r) =>
                  `<button class="house-chip${r.doc_id === pick.doc_id ? " selected" : ""}${saved.has(r.url) ? " saved" : ""}"` +
                  ` data-house-pick="${esc(r.doc_id)}" aria-pressed="${r.doc_id === pick.doc_id}"` +
                  ` title="Filed ${esc(full(r.filed))}${saved.has(r.url) ? " · already in your Sources" : ""}">${esc(short(r.filed))}</button>`,
              )
              .join("") +
            `</div></div>`,
        )
        .join("") +
      reported +
      `<div class="house-action"><div><strong>Report filed ${esc(full(pick.filed))}</strong>` +
      `<span class="help">${pick.doc_id === m.reports[0].doc_id ? "Latest report" : "Earlier report"}` +
      `${isSaved ? " · already in your Sources" : " · lists trades made in the weeks before"}</span></div>` +
      `<a class="text-button" href="${esc(pick.url)}" target="_blank" rel="noopener">View PDF ↗</a>` +
      `<button class="${confirmed.length ? "pill-btn" : "primary-pill"}" data-house-read="${esc(pick.doc_id)}" data-year="${esc(pick.year)}" data-filed="${esc(pick.filed)}"` +
      ` data-name="${esc(m.name)}">${confirmed.length ? "Read again" : "Read with AI"}</button></div></div>`
    );
  };
  const row = (m) => {
    const open = state.houseOpen === m.id;
    return (
      `<li class="${open ? "open" : ""}"><div class="house-row"><button class="house-member" data-house-member="${esc(m.id)}" aria-expanded="${open}">` +
      `<span class="house-avatar" aria-hidden="true">${esc(initials(m.name))}</span>` +
      `<span class="house-who"><strong>${esc(m.name)}${m.new ? ` <span class="house-new">${m.new} new</span>` : ""}</strong>` +
      `<span class="help">${esc(m.district)} · ${m.count} report${m.count === 1 ? "" : "s"} · latest ${esc(full(m.latest))}</span></span>` +
      `<span class="house-chevron" aria-hidden="true">${open ? "▾" : "▸"}</span></button>` +
      `<button class="pill-btn house-follow${m.followed ? " on" : ""}" data-house-follow="${esc(m.id)}" aria-pressed="${m.followed}"` +
      ` aria-label="${m.followed ? "Unfollow" : "Follow"} ${esc(m.name)}">${m.followed ? "Following" : "Follow"}</button></div>` +
      (open ? panel(m) : "") +
      `</li>`
    );
  };
  return (
    tickerBlock +
    (mine.length
      ? `<p class="following-suggest-label">Following</p><ul class="house-list house-following">${mine.map(row).join("")}</ul>`
      : words.length
        ? ""
        : `<p class="help house-follow-hint">Follow members to keep them here, with new reports marked.</p>`) +
    (shown.length
      ? (words.length ? "" : `<p class="following-suggest-label">Most reports filed</p>`) +
        `<ul class="house-list">${shown.map(row).join("")}</ul>`
      : "") +
    (others.length > shown.length ? `<p class="help">${others.length - shown.length} more; type a name or state to narrow.</p>` : "")
  );
}
export function followingPage({ state, esc }) {
  const feed = state.data.following,
    tab = state.followingTab || "insiders";
  if (!feed) {
    if (state.data?.deferred?.includes("following")) {
      return (
        `<section class="card following-page skeleton-card" aria-busy="true">` +
        `<div class="card-header"><div><h2>Insiders, funds &amp; Congress</h2></div></div>` +
        `<span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line"></span><span class="skeleton-line short"></span>` +
        `</section>`
      );
    }
    return "";
  }
  const scope = state.followingScope || "relevant",
    type = state.followingType || "all",
    stock = state.followingTicker || "";
  const all = feed.items.filter(
    (r) =>
      r.source_kind === tab &&
      (scope !== "watch" || r.watching) &&
      (scope !== "followed" || r.followed) &&
      (type === "all" || r.type === type) &&
      (!stock || r.ticker === stock),
  );
  const main = all.filter((r) => !r.routine),
    routine = all.filter((r) => r.routine);
  const filtered = scope !== "relevant" || type !== "all" || !!stock;
  const stocks = [...new Set(feed.items.filter((r) => r.source_kind === tab && r.ticker).map((r) => r.ticker))].sort();
  const followed = new Set(feed.people.map((p) => String(p.id).replace(/^0+/, "")));
  const sourceOn = !!feed.settings.sources[tab];
  const contact = state.data.portfolio.sec_ready
    ? ""
    : `<p class="following-source-note">SEC downloads need your name and contact email.
    <button class="text-button" data-follow-contact>Set SEC contact</button></p>`;
  const about = {
    insiders: "Executives, directors and big shareholders buying or selling shares of companies you own or watch. From SEC Form 4 filings, usually reported within 2 business days.",
    funds: "What big investors own and what they changed last quarter. Funds managing over $100M file a 13F report with the SEC within 45 days of each quarter’s end. Open a fund to see its latest report.",
    congress: "Stock trades reported by members of Congress you add here. Members report up to 45 days after a trade.",
  }[tab];
  const off = !sourceOn
    ? tab === "congress"
      ? `<p class="following-source-note">Congress trades are hidden. Holdview has no automatic Congress feed: ` +
        `a trade appears only after you add a member’s filing (steps below) and confirm what an agent read from it. ` +
        `<button class="text-button" data-follow-enable="${tab}">Show Congress trades</button></p>`
      : `<p class="following-source-note">${titles[tab]} is off, so Holdview doesn’t download ` +
        `${tab === "funds" ? "the quarterly 13F reports of funds you follow" : "Form 4 insider filings for your holdings"}. ` +
        `<button class="text-button" data-follow-enable="${tab}">Enable ${titles[tab]}</button></p>`
    : "";
  const congressSteps =
    tab === "congress"
      ? `<div class="following-congress-steps"><p><strong>Pick a House member</strong> ` +
        `<span class="help">Everyone who reported stock trades this year or last, from the House Clerk’s public index. ` +
        `Open a member, then have an agent read one of their reports; you confirm the trades it finds.</span></p>` +
        `<input type="search" id="houseMemberFilter" class="house-filter" placeholder="Filter by name, state or ticker, e.g. Pelosi, CA or NVDA"` +
        ` aria-label="Filter House members" value="${esc(state.houseFilter || "")}" autocomplete="off">` +
        `<div id="houseMembers" class="house-members" aria-live="polite">${houseMembersHtml(state, esc)}</div>` +
        `<details class="house-other"><summary>Senate members, or a filing you already have</summary><ol>` +
        `<li>Find the report on the <a href="https://efdsearch.senate.gov/search/" target="_blank" rel="noopener">Senate</a> ` +
        `(accept its terms in your browser) or <a href="https://disclosures-clerk.house.gov/FinancialDisclosure" target="_blank" rel="noopener">House</a> site.</li>` +
        `<li>Save the PDF and upload it in Sources &amp; PDFs.</li>` +
        `<li>Have an agent read it, then confirm the trades it found.</li></ol></details>` +
        `<div class="button-row house-actions"><button class="pill-btn"` +
        ` data-follow-congress>Read a selected filing with AI</button><button class="text-button"` +
        ` data-follow-proposals>Review saved proposals</button></div></div>`
      : "";
  // Filters only help once there is something to filter (or a filter is hiding everything).
  const filters =
    all.length || filtered
      ? `<div class="button-row following-filters"><label>Show <select aria-label="Whose trades"` +
        ` data-follow-filter="scope"><option value="relevant">Held, watched &amp;` +
        ` followed</option><option value="watch">Watchlist</option><option value="followed">People I` +
        ` follow</option></select></label>
      <label>Activity <select aria-label="Activity type"` +
        ` data-follow-filter="type"><option value="all">All</option><option` +
        ` value="buy">Buys</option><option value="sell">Sales</option></select></label>` +
        `<label>Stock <select aria-label="Stock" data-follow-filter="ticker"><option value="">All stocks</option>` +
        stocks.map((t) => `<option value="${esc(t)}"${t === stock ? " selected" : ""}>${esc(t)}</option>`).join("") +
        `</select></label>` +
        (stock ? `<button class="ticker-pill house-ticker" data-ticker="${esc(stock)}" title="Open ${esc(stock)}">${esc(stock)} page</button>` : "") +
        `<span class="following-count">${main.length} trade${main.length === 1 ? "" : "s"}` +
        `${routine.length ? ` · ${routine.length} routine` : ""}</span></div>`
      : "";
  const empty = filtered
    ? "No matching activity for these filters."
    : !sourceOn
      ? ""
      : tab === "congress"
        ? "No Congress trades added yet."
        : tab === "funds"
          ? "No fund activity yet. Follow a fund below, then refresh."
          : "No insider trades found in the cached filings. Refresh to check again.";
  const feedHtml =
    main
      .slice(0, 100)
      .map((r) => card(r, esc, false, followed))
      .join("") || (empty ? `<p class="muted following-empty">${empty}</p>` : "");
  const routineHtml = routine.length
    ? `<details class="following-routine" ${feed.settings.collapse_routine ? "" : "open"}><summary>+` +
      `${routine.length} routine, planned or amended transactions</summary>` +
      `<p class="help">Pre-planned (10b5-1) sales, option exercises, shares withheld for tax, grants and amendments. Rarely a signal on their own.</p>` +
      routine
        .slice(0, 100)
        .map((r) => card(r, esc, false, followed))
        .join("") +
      `</details>`
    : "";
  const followHelp = {
    insiders: "Follow a specific executive or investor to see their trades at any company, not only ones you own.",
    funds: "Follow a fund to see its quarterly buys and sells.",
    congress: "Follow a member you’ve already added a filing for.",
  }[tab];
  // Suggest people from trades Holdview already has, biggest dollar activity first, so following is a tap.
  const suggested = new Map();
  if (tab === "insiders")
    for (const r of feed.items.filter((i) => i.source_kind === "insiders" && !i.routine)) {
      const o = r.owners?.[0];
      if (!o?.cik || followed.has(String(o.cik).replace(/^0+/, ""))) continue;
      const cur = suggested.get(o.cik) || { cik: o.cik, name: personName(o.name), role: role(r), tickers: new Set(), total: 0, count: 0 };
      cur.tickers.add(r.ticker);
      cur.total += Math.abs(Number(r.amount) || 0);
      cur.count += 1;
      suggested.set(o.cik, cur);
    }
  if (tab === "congress")
    for (const r of feed.items.filter((i) => i.source_kind === "congress")) {
      if (!r.person_id || followed.has(String(r.person_id)) || suggested.has(r.person_id)) continue;
      suggested.set(r.person_id, { cik: r.person_id, name: r.person, role: "Member of Congress", tickers: new Set([r.ticker]), total: 0, count: 1 });
    }
  const picks = [...suggested.values()].sort((a, b) => b.total - a.total || b.count - a.count).slice(0, 6);
  const suggestions =
    tab === "funds"
      ? `<p class="following-suggest-label">Well-known funds</p><div class="following-chips">` +
        feed.starter_searches
          .map((q) => `<button class="pill-btn" data-follow-search="${esc(q)}">${esc(q)}</button>`)
          .join("") +
        `</div><p class="help">Tap one to find it, then choose Follow. Nothing is followed until you do.</p>`
      : picks.length
        ? `<p class="following-suggest-label">${tab === "congress" ? "Members in filings you added" : "Active in your stocks"}</p><ul class="following-suggest">` +
          picks
            .map(
              (p) =>
                `<li><span><strong>${esc(p.name)}</strong> <span class="help">${esc(p.role || "")}` +
                `${p.role ? " at " : ""}${esc([...p.tickers].filter(Boolean).join(", "))}` +
                `${p.total ? ` · ${p.count} trade${p.count === 1 ? "" : "s"}, ${esc(shortMoney(p.total))}` : ""}</span></span>` +
                `<button class="pill-btn" data-follow-add="${esc(p.cik)}" data-kind="${tab}">Follow</button></li>`,
            )
            .join("") +
          `</ul>`
        : "";
  const people =
    `<details class="following-people"${feed.people.length ? "" : " open"}><summary>Follow a person or fund` +
    (feed.people.length ? ` · ${feed.people.length} followed` : "") +
    `</summary><p class="help">${followHelp}</p>` +
    (feed.people.length ? `<p class="following-suggest-label">You follow</p>` : "") +
    feed.people
      .map(
        (p) => `<div class="button-row"><span>${esc(p.name)} · ${titles[p.kind]}</span>
        ${p.kind === "funds" ? `<button class="text-button" data-follow-overlap="${esc(p.id)}">Top 10 overlap</button>` : ""}
        <button class="text-button" data-follow-score="${esc(p.id)}" data-kind="${p.kind}">Disclosure outcomes</button>
        <button class="text-button" data-follow-remove="${esc(p.id)}" data-kind="${p.kind}">Remove</button></div>`,
      )
      .join("") +
    suggestions +
    // Congress search only looks through filings you have confirmed, so with none it can only come back empty.
    (tab === "congress" && !feed.items.some((i) => i.source_kind === "congress")
      ? `<p class="help">To follow a member, first read one of their reports from the list above and confirm its trades.</p>`
      : "") +
    `<form id="followingSearch" class="following-search"${tab === "congress" && !feed.items.some((i) => i.source_kind === "congress") ? " hidden" : ""}><label class="form-field">` +
    (tab === "congress" ? "Or search for a member" : "Or search by name or SEC CIK number") +
    `<input name="query" aria-label="Person or fund name" required placeholder="${tab === "funds" ? "e.g. Berkshire Hathaway" : tab === "congress" ? "e.g. a member in a filing you added" : "e.g. a CEO’s name"}"></label>` +
    `<button class="pill-btn">Search names</button></form><div id="followingSearchResults"></div>` +
    `</details>`;
  // Coverage: one plain sentence, with the per-company problems listed only when you open it.
  const statuses = Object.entries(feed.statuses).filter(([name]) => name.split(":")[0] === tab || (tab === "funds" && name.startsWith("funds")));
  const scoped = statuses.filter(([name]) => name.includes(":"));
  const newest = statuses.map(([, s]) => s.updated).filter(Boolean).sort().pop();
  // ETFs, funds and cash have no company insiders: Form 4 lookups skip them by design, so they are not problems.
  const noInsiders = (s) => /may have no Form 4 coverage/.test(s.error || "");
  const skipped = statuses.filter(([name, s]) => name.includes(":") && noInsiders(s));
  const problems = statuses.filter(([name, s]) => {
    if (!s.error || noInsiders(s)) return false;
    // A source-wide error that a later per-company refresh got past is history, not a current problem.
    return name.includes(":") || !scoped.some(([, t]) => t.updated && (!s.checked || t.updated > s.checked));
  });
  const label = (name) => (name.includes(":") ? name.split(":").slice(1).join(":") : `All ${titles[tab] || name}`);
  const coverage =
    tab === "congress"
      ? ""
      : `<details class="following-coverage"><summary>` +
        (statuses.length
          ? `Checked ${(scoped.length - skipped.length) || statuses.length} ${tab === "funds" ? "fund" : "compan"}${tab === "funds" ? (scoped.length === 1 ? "" : "s") : scoped.length === 1 ? "y" : "ies"}` +
            (newest ? ` · last updated ${esc(new Date(newest).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}` : " · no successful refresh yet") +
            (problems.length ? ` · ${problems.length} couldn’t be checked` : "") +
            (skipped.length ? ` · ${skipped.length} ETFs or funds skipped` : "")
          : "Not checked yet") +
        `</summary>` +
        (skipped.length
          ? `<p class="help">Skipped because ETFs, funds and cash have no company insiders: ${skipped.map(([name]) => esc(label(name))).join(", ")}.</p>`
          : "") +
        (problems.length
          ? `<ul class="following-problems">` +
            problems
              .map(([name, s]) => `<li><strong>${esc(label(name))}</strong> <span class="help">${esc(s.error)}</span></li>`)
              .join("") +
            `</ul>`
          : statuses.length
            ? `<p class="help">Every ${tab === "funds" ? "fund" : "company"} was checked without errors.</p>`
            : `<p class="help">Use Refresh disclosures to check enabled sources.</p>`) +
        `<p class="help">Coverage is limited to the most recent filings per company; missing data is never filled in by guessing.</p></details>`;
  const head =
    `<section class="card following-page"><div class="card-header"><div><h2>Insiders, funds &amp; Congress</h2><p` +
    ` class="card-subtitle">Who else is trading the stocks you own: company insiders, funds and Congress, from public filings that arrive days to weeks after the trade.</p></div>` +
    `<div class="button-row"><button class="pill-btn" data-follow-refresh>Refresh disclosures</button>` +
    `<button class="text-button" data-follow-settings>Settings</button></div></div>` +
    contact +
    `<nav class="ws-subtabs" aria-label="Trade sources">` +
    Object.entries(titles)
      .map(([key, label]) => `<button class="${key === tab ? "active" : ""}" data-follow-tab="${key}">${label}</button>`)
      .join("") +
    `</nav>` +
    `<p class="following-about">${about}</p>`;
  // Funds: a list of filers to open and follow, each with its own profile, instead of a combined feed.
  if (tab === "funds")
    return (
      head +
      `<div class="following-congress-steps"><input type="search" id="fundFilter" class="house-filter" placeholder="Find a fund, investor or ticker, e.g. Buffett or ORCL"` +
      ` aria-label="Find a fund" value="${esc(state.fundFilter || "")}" autocomplete="off">` +
      `<div id="fundList" class="house-members" aria-live="polite">${fundsHtml(state, esc)}</div></div></section>`
    );
  return (
    head +
    off +
    congressSteps +
    filters +
    `<div class="following-feed">${feedHtml}</div>` +
    routineHtml +
    (main.length > 100 || routine.length > 100
      ? '<p class="help">Showing the latest 100 entries in each section. Original cached filings remain available.</p>'
      : "") +
    people +
    coverage +
    `</section>`
  );
}

export { titles };
