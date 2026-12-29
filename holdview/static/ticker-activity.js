// Who else traded one stock: company insiders (SEC Form 4), funds that hold it (latest 13F) and members of
// Congress (House reports already read). Used on each stock's Market tab and by the ticker filters in
// Insiders, funds & Congress. Data comes from /api/following/ticker.
import { money, fullDate } from "./house-profile-view.js";
import { listCardSkeleton } from "./skeletons.js";
import { personName } from "./following-view.js";

export const ACTIVITY_TABS = [
  ["insiders", "Insiders"],
  ["funds", "Funds"],
  ["congress", "Congress"],
];
const role = (t) => {
  const o = t.owners?.[0] || {};
  return o.officer_title || (o.director ? "Director" : o.ten_percent ? "10% owner" : o.officer ? "Officer" : "");
};
const when = (t) => t.traded || t.disclosed || "";
const quarterName = (d) => {
  const day = new Date(`${d}T12:00:00`);
  return Number.isNaN(day.getTime()) ? d : `Q${Math.floor(day.getMonth() / 3) + 1} ${day.getFullYear()}`;
};
const changeWord = (r) =>
  ({ new: "New this quarter", added: `Added ${Math.abs(Math.round(r.change_pct || 0)) || "<1"}%`, trimmed: `Trimmed ${Math.abs(Math.round(r.change_pct || 0)) || "<1"}%`, sold: "Sold all", unchanged: "Unchanged" })[r.change] || "";

// Two bars from a shared middle: sold to the left, bought to the right.
function flow(bought, sold, esc) {
  const max = Math.max(bought, sold) || 1;
  const w = (v) => `${((v / max) * 100).toFixed(2)}%`;
  return (
    `<div class="ta-flow" role="img" aria-label="${esc(`Last 90 days: insiders bought ${money(bought)} and sold ${money(sold)}`)}">` +
    `<span class="ta-flow-label">Sold ${money(sold)}</span>` +
    `<span class="fp-dtrack"><span class="fp-half sell">${sold ? `<i style="width:${w(sold)}"></i>` : ""}</span><span class="fp-half buy">${bought ? `<i style="width:${w(bought)}"></i>` : ""}</span></span>` +
    `<span class="ta-flow-label">Bought ${money(bought)}</span></div>`
  );
}

export function insidersPanel(a, esc, { refreshing = false } = {}) {
  const i = a.insiders;
  const check =
    `<div class="ta-actions"><span class="help">${i.checked ? `SEC filings checked ${esc(new Date(i.checked).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}` : "Not checked with the SEC yet"}</span>` +
    `<button class="pill-btn" data-ta-refresh="${esc(a.ticker)}"${refreshing ? " disabled" : ""}>${refreshing ? "Checking the SEC…" : "Check for new filings"}</button></div>`;
  if (!i.trades.length)
    return `<p class="help">No insider buys or sales of ${esc(a.ticker)} in the filings Holdview has${i.routine ? ` (${i.routine} routine ones like option exercises and tax withholding are left out)` : ""}.</p>` + check;
  // One line per person and direction, so nine sales by one director read as one line with the total.
  const groups = [];
  const byKey = new Map();
  for (const t of i.trades) {
    const key = `${t.person || ""}|${t.type}`;
    let g = byKey.get(key);
    if (!g) {
      g = { first: t, trades: [], amount: 0, shares: 0, planned: false };
      byKey.set(key, g);
      groups.push(g);
    }
    g.trades.push(t);
    g.amount += Number(t.amount) > 0 ? Number(t.amount) : 0;
    g.shares += Number(t.shares) || 0;
    g.planned = g.planned || Boolean(t.planned);
  }
  const span = (g) => {
    const days = g.trades.map(when).filter(Boolean).sort();
    if (!days.length) return "";
    return days[0] === days[days.length - 1] ? fullDate(days[0]) : `${fullDate(days[0])} – ${fullDate(days[days.length - 1])}`;
  };
  const rows = groups.slice(0, 12).map((g) => {
    const t = g.first, r = role(t), n = g.trades.length;
    const href = /^https:\/\//.test(t.source_url || "") ? t.source_url : "";
    const avg = g.shares > 0 && g.amount > 0 ? g.amount / g.shares : Number(t.price);
    return (
      `<li class="ta-row"><span class="insider-type" data-type="${esc(t.type)}">${t.type === "buy" ? "Bought" : "Sold"}</span>` +
      `<span class="ta-who"><strong>${esc(personName(t.person || ""))}</strong><span class="help">${esc(r)}${g.planned ? ` · <span title="Set up in advance under a 10b5-1 plan, so it says less about their view">pre-planned</span>` : ""}</span></span>` +
      `<span class="ta-amt">${g.amount > 0 ? money(g.amount) : "—"}<span class="help">${n > 1 ? `${n} trades · ` : ""}${g.shares.toLocaleString()} sh${avg > 0 ? ` at ${n > 1 ? "avg " : ""}$${avg.toFixed(2)}` : ""}</span></span>` +
      `<span class="ta-date help">${href ? `<a href="${esc(href)}" target="_blank" rel="noopener" title="Open the latest SEC filing">${esc(span(g))} ↗</a>` : esc(span(g))}</span></li>`
    );
  });
  return (
    `<div class="hp-chart-head"><h4>Last 90 days</h4><span class="help">${i.buyers_90d} buyer${i.buyers_90d === 1 ? "" : "s"} · ${i.sellers_90d} seller${i.sellers_90d === 1 ? "" : "s"}</span></div>` +
    flow(i.bought_90d, i.sold_90d, esc) +
    `<ul class="ta-list">${rows.join("")}</ul>` +
    (groups.length > 12 ? `<p class="help">${groups.length - 12} more people not shown.</p>` : "") +
    `<p class="help hp-note">Executives, directors and 10% owners must report trades in their own company’s stock within 2 business days (SEC Form 4).` +
    `${i.routine ? ` ${i.routine} routine filings (option exercises, tax withholding, grants, gifts) are left out.` : ""}</p>` +
    check
  );
}

export function fundsPanel(a, esc, { head = true } = {}) {
  const rows = a.funds;
  const progress = a.funds_pending
    ? `<p class="help ta-progress" aria-live="polite">Checking fund reports… ${a.funds_checked} of ${a.funds_checked + a.funds_pending}</p>`
    : "";
  if (!rows.length)
    return progress + (a.funds_pending ? "" : `<p class="help">None of the ${a.funds_checked} well-known or followed funds reported ${esc(a.ticker)} in their latest 13F.</p>`);
  const max = Math.max(...rows.map((r) => r.weight)) || 1;
  const list = rows
    .map((r) => {
      const tip = `${r.fund}: ${r.change === "sold" ? `sold all of it in ${quarterName(r.quarter)}` : `${money(r.value)}, ${r.weight.toFixed(1)}% of its reported portfolio`}${r.option ? ` (${r.option === "call" ? "calls" : "puts"})` : ""}`;
      return (
        `<li class="ta-fund${r.change === "sold" ? " gone" : ""}" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}">` +
        `<span class="ta-who"><button class="link-btn" data-ta-fund="${esc(r.fund_id)}">${esc(r.fund)}</button>` +
        `<span class="help">${esc(r.manager || "")}${r.option ? ` · ${r.option === "call" ? "calls" : "puts"}` : ""}${r.followed ? " · following" : ""}</span></span>` +
        `<span class="hp-htrack"><i style="width:${((r.weight / max) * 100).toFixed(2)}%"></i></span>` +
        `<span class="hp-hvalue">${r.change === "sold" ? "—" : `${r.weight < 0.1 ? "<0.1" : r.weight.toFixed(1)}%`}</span>` +
        `<span class="ta-change" data-status="${esc(r.change)}">${esc(changeWord(r))}</span></li>`
      );
    })
    .join("");
  return (
    progress +
    (head ? `<div class="hp-chart-head"><h4>Funds holding ${esc(a.ticker)}</h4><span class="help">bar = share of each fund’s portfolio</span></div>` : "") +
    `<ul class="ta-funds">${list}</ul>` +
    `<p class="help hp-note">From each fund’s latest 13F report (quarter-end holdings, filed up to 45 days later), among ${a.funds_checked} well-known and followed funds. Open a fund to see everything it owns.</p>`
  );
}

// "$1,000,001 - $5,000,000" reads as "$1M–$5M"; the full range stays in the hover title.
const shortRange = (text) => {
  const nums = String(text || "").match(/\$[\d,]+/g) || [];
  const v = nums.map((n) => Number(n.replace(/[$,]/g, "")));
  if (!v.length) return text || "";
  const round = (n) => money(n % 1000 === 1 ? n - 1 : n);
  return /over/i.test(text) ? `over ${round(v[0])}` : v.length > 1 ? `${round(v[0])}–${round(v[1])}` : round(v[0]);
};

export function congressPanel(a, esc) {
  const c = a.congress;
  if (!c.trades.length)
    return `<p class="help">No House trades in ${esc(a.ticker)} in the ${c.reports_read} reports Holdview has read. Open a member under Congress to read their reports.</p>`;
  const rows = c.trades.slice(0, 15).map((t) => {
    const label = { buy: "Bought", sell: "Sold", "partial sale": "Sold part", exchange: "Exchanged" }[t.type] || t.type;
    return (
      `<li class="ta-row"><span class="insider-type" data-type="${t.type === "buy" ? "buy" : "sell"}">${esc(label)}</span>` +
      `<span class="ta-who"><button class="link-btn" data-ta-member="${esc(t.member_id)}" data-ta-name="${esc(t.member)}">${esc(t.member)}</button><span class="help">${esc(t.district)}${t.owner ? ` · ${esc(t.owner)}` : ""}${t.asset_code === "OP" ? " · options" : ""}</span></span>` +
      `<span class="ta-amt" title="${esc(t.amount)}">${esc(shortRange(t.amount))}</span>` +
      `<span class="ta-date help">${t.url ? `<a href="${esc(t.url)}" target="_blank" rel="noopener" title="Open the report">${esc(fullDate(t.traded))} ↗</a>` : esc(fullDate(t.traded))}</span></li>`
    );
  });
  return (
    `<ul class="ta-list">${rows.join("")}</ul>` +
    (c.trades.length > 15 ? `<p class="help">${c.trades.length - 15} earlier trades not shown.</p>` : "") +
    `<p class="help hp-note">From the ${c.reports_read} House trade reports Holdview has read so far. Members report up to 45 days after a trade, as a value range.</p>`
  );
}

export function tickerActivityCard(ticker, state, esc) {
  const a = state.tickerActivity?.[ticker];
  const tab = state.tickerActivityTab || "insiders";
  const count = (id) =>
    !a || a.error ? "" : id === "insiders" ? a.insiders.count : id === "funds" ? a.funds.filter((r) => r.change !== "sold").length : a.congress.count;
  const body = !a
    ? listCardSkeleton({ statusText: `Loading who else trades ${esc(ticker)}…`, rows: 3 })
    : a.error
      ? `<p class="help">Couldn’t load this: ${esc(a.error)}</p>`
      : tab === "funds"
        ? fundsPanel(a, esc)
        : tab === "congress"
          ? congressPanel(a, esc)
          : insidersPanel(a, esc, { refreshing: state.tickerActivityRefreshing === ticker });
  return (
    `<div class="card-header"><div><h3>Insiders, funds &amp; Congress</h3><p class="help">Who else is buying or selling ${esc(ticker)}, from public filings.</p></div></div>` +
    `<div class="hp-tabs" role="tablist" aria-label="${esc(`Who trades ${ticker}`)}">` +
    ACTIVITY_TABS.map(([id, label]) => {
      const n = count(id);
      return `<button role="tab" class="hp-tab${tab === id ? " on" : ""}" aria-selected="${tab === id}" data-ta-tab="${id}">${label}${n !== "" ? ` <span class="ta-count">${n}</span>` : ""}</button>`;
    }).join("") +
    `</div><div class="hp-body ta-body" role="tabpanel">${body}</div>`
  );
}

// Ticker filters in Insiders, funds & Congress: a typed word counts as a ticker when it is written in capitals
// or is one of your holdings, watchlist or feed symbols.
export function tickerQuery(state, text) {
  const raw = String(text || "").trim();
  if (!/^[A-Za-z]{1,5}([.-][A-Za-z])?$/.test(raw)) return "";
  const symbol = raw.toUpperCase();
  const known = new Set([
    ...(state.data?.portfolio?.holdings || []).map((h) => h.ticker),
    ...(state.data?.watchlist || []).map((w) => w.ticker),
    ...(state.data?.following?.items || []).map((r) => r.ticker),
  ]);
  // Capitals alone are not enough for one or two letters: "CA" in the member filter is a state.
  return known.has(symbol) || (raw === symbol && symbol.length >= 3) ? symbol : "";
}

export function tickerFilterBlock(state, esc, kind) {
  const ticker = state.tickerFilterFor;
  if (!ticker) return "";
  const a = state.tickerActivity?.[ticker];
  const body = !a ? `<p class="help">Looking up ${esc(ticker)}…</p>` : a.error ? `<p class="help">${esc(a.error)}</p>` : kind === "funds" ? fundsPanel(a, esc, { head: false }) : congressPanel(a, esc);
  return (
    `<div class="ta-filter-block" aria-live="polite"><div class="ta-filter-head"><strong>${kind === "funds" ? "Funds holding" : "Congress trades in"} ${esc(ticker)}</strong>` +
    `<button class="ticker-pill house-ticker" data-ticker="${esc(ticker)}" title="Open ${esc(ticker)}">${esc(ticker)} page</button></div>${body}</div>`
  );
}
