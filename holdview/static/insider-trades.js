// Insider trades at your holdings (SEC Form 4): who is buying or selling, with filters, a per-holding money flow,
// pattern call-outs (several insiders buying together, heavy selling) and the price then versus now.
import { formatHumanDate, safeExternalUrl } from "./market-panels.js";

const SHOWN = 8;
const DAY = 86_400_000;
export const INSIDER_DEFAULTS = { type: "all", who: "anyone", ticker: "", days: "90", big: false, unplanned: false };

const TYPES = [["all", "All"], ["buy", "Buys"], ["sell", "Sells"]];
const WHO = [["anyone", "Anyone"], ["top", "Top executives"], ["director", "Directors"], ["owner", "10% owners"]];
const PERIODS = [["30", "Last 30 days"], ["90", "Last 90 days"], ["365", "Last year"], ["all", "All time"]];
const TOP_TITLE = /chief|\bceo\b|\bcfo\b|\bcoo\b|\bcto\b|president|chair/i;

const when = (i) => String(i.traded || i.disclosed || "");
const owner = (i) => i.owners?.[0] || {};
export function insiderRole(i) {
  const o = owner(i);
  return o.officer_title || (o.director ? "Director" : o.ten_percent ? "10% owner" : o.officer ? "Officer" : "");
}
const isWho = (i, who) =>
  who === "anyone" ||
  (who === "top" && TOP_TITLE.test(owner(i).officer_title || "")) ||
  (who === "director" && owner(i).director) ||
  (who === "owner" && owner(i).ten_percent);
const dollars = (n) => {
  const v = Math.abs(Number(n) || 0);
  return "$" + (v >= 1e9 ? (v / 1e9).toFixed(1) + "B" : v >= 1e6 ? (v / 1e6).toFixed(1) + "M" : v >= 1e3 ? Math.round(v / 1e3) + "K" : Math.round(v));
};
const daysAgo = (date, today) => (today - new Date(date + "T12:00:00").getTime()) / DAY;

// Patterns worth a look: two or more people buying the same stock within 30 days is the classic signal;
// three or more sellers at once is worth knowing too.
function patterns(trades, today) {
  const recent = trades.filter((i) => daysAgo(when(i), today) <= 30);
  const by = (type) => {
    const map = new Map();
    for (const i of recent.filter((t) => t.type === type)) {
      const entry = map.get(i.ticker) || { people: new Set(), amount: 0 };
      entry.people.add(i.person);
      entry.amount += Number(i.amount) || 0;
      map.set(i.ticker, entry);
    }
    return [...map].map(([ticker, e]) => ({ ticker, people: e.people.size, amount: e.amount }));
  };
  return [
    ...by("buy").filter((p) => p.people >= 2).map((p) => ({ ...p, kind: "buy", text: `${p.people} insiders bought in the last 30 days (${dollars(p.amount)})` })),
    ...by("sell").filter((p) => p.people >= 3).sort((a, b) => b.amount - a.amount).slice(0, 3)
      .map((p) => ({ ...p, kind: "sell", text: `${p.people} insiders sold in the last 30 days (${dollars(p.amount)})` })),
  ];
}

// Net money flow per holding: buys to the right, sells to the left, scaled to the largest.
function flowRows(trades, weights, esc) {
  const map = new Map();
  for (const i of trades) {
    const e = map.get(i.ticker) || { buy: 0, sell: 0, people: new Set() };
    e[i.type] += Number(i.amount) || 0;
    e.people.add(i.person);
    map.set(i.ticker, e);
  }
  const rows = [...map].map(([ticker, e]) => ({ ticker, ...e })).sort((a, b) => b.buy + b.sell - (a.buy + a.sell)).slice(0, 6);
  if (!rows.length) return "";
  const max = Math.max(...rows.map((r) => Math.max(r.buy, r.sell))) || 1;
  const bar = (v, kind) => `<span class="flow-bar" data-type="${kind}" style="width:${Math.max(v ? 2 : 0, (v / max) * 100).toFixed(1)}%"></span>`;
  return (
    `<div class="insider-flow" role="table" aria-label="Insider money flow by holding">` +
    `<div class="insider-flow-head" role="row"><span role="columnheader">Holding</span><span role="columnheader">Sold</span><span role="columnheader">Bought</span><span role="columnheader">People</span></div>` +
    rows.map((r) =>
      `<div class="insider-flow-row" role="row"><span role="cell"><button type="button" class="link-btn" data-action="insider-filter" data-key="ticker" data-value="${esc(r.ticker)}" title="Show only ${esc(r.ticker)}">${esc(r.ticker)}</button>` +
      (weights[r.ticker] ? ` <small class="help">${weights[r.ticker].toFixed(1)}% of you</small>` : "") + `</span>` +
      `<span role="cell" class="flow-side flow-sell">${r.sell ? `<small>${dollars(r.sell)}</small>` : ""}${bar(r.sell, "sell")}</span>` +
      `<span role="cell" class="flow-side flow-buy">${bar(r.buy, "buy")}${r.buy ? `<small>${dollars(r.buy)}</small>` : ""}</span>` +
      `<span role="cell" class="help">${r.people.size}</span></div>`).join("") +
    `</div>`
  );
}

function pills(key, options, current, esc) {
  return `<span class="insider-pills" role="group" aria-label="${esc(key === "type" ? "Trade type" : "Who traded")}">` +
    options.map(([value, label]) =>
      `<button type="button" class="filter-pill${current === value ? " active" : ""}" aria-pressed="${current === value}" data-action="insider-filter" data-key="${key}" data-value="${value}">${esc(label)}</button>`).join("") +
    `</span>`;
}

export function insiderTradesCard(state, esc) {
  const feed = state.data.following;
  if (!feed)
    return state.data?.deferred?.includes("following")
      ? `<section class="card home-insiders" aria-busy="true"><h3>Insider trades at your holdings</h3><p class="help">Loading…</p></section>`
      : "";
  const all = (feed.items || []).filter((i) => i.source_kind === "insiders");
  if (!all.length) return "";
  const f = { ...INSIDER_DEFAULTS, ...(state.insiderFilter || {}) };
  const today = Date.now();
  const holdings = state.data.portfolio?.holdings || [];
  const price = Object.fromEntries(holdings.filter((h) => h.price).map((h) => [h.ticker, Number(h.price)]));
  const weights = Object.fromEntries(holdings.map((h) => [h.ticker, Number(h.weight_total) || 0]));

  const notable = all.filter((i) => !i.routine && (i.type === "buy" || i.type === "sell"));
  const inPeriod = notable.filter((i) => f.days === "all" || daysAgo(when(i), today) <= Number(f.days));
  const shown = inPeriod
    .filter((i) => (f.type === "all" || i.type === f.type) && isWho(i, f.who) && (!f.ticker || i.ticker === f.ticker) &&
      (!f.big || Number(i.amount) >= 1e6) && (!f.unplanned || !i.planned))
    .sort((a, b) => (a.type === b.type ? 0 : a.type === "buy" ? -1 : 1) || when(b).localeCompare(when(a)));
  const buys = notable.filter((i) => i.type === "buy").length;
  const sells = notable.length - buys;
  const routine = all.length - notable.length;
  const tickers = [...new Set(notable.map((i) => i.ticker))].sort();
  const changed = JSON.stringify(f) !== JSON.stringify(INSIDER_DEFAULTS);

  const sinceTrade = (i) => {
    const then = Number(i.price), now = price[i.ticker];
    if (!(then > 0) || !(now > 0)) return "";
    const pct = ((now - then) / then) * 100;
    return ` <small class="insider-since" title="The price they traded at, and how the stock has moved since">at $${then.toFixed(2)} · now ${pct >= 0 ? "+" : ""}${pct.toFixed(0)}%</small>`;
  };
  const row = (i) => {
    const href = safeExternalUrl(i.source_url);
    const date = esc(formatHumanDate(when(i)));
    return `<li><span><button class="ticker-link" data-ticker="${esc(i.ticker)}">${esc(i.ticker)}</button> ` +
      `<span class="insider-type" data-type="${esc(i.type)}">${i.type === "buy" ? "Bought" : "Sold"}</span> ` +
      `${esc(Number(i.shares).toLocaleString())} shares${Number(i.amount) > 0 ? " · " + esc(dollars(i.amount)) : ""}${sinceTrade(i)} ` +
      `<small><button type="button" class="link-btn" data-follow-open data-follow-item-id="${esc(i.id)}" title="Open in Insiders, funds &amp; Congress">${esc(i.person || "")}</button>` +
      `${insiderRole(i) ? ", " + esc(insiderRole(i)) : ""}${i.planned ? ` · <span title="Set up in advance under a 10b5-1 trading plan, so it says less about their view">pre-planned</span>` : ""}</small></span>` +
      `<small class="news-date-nowrap">${href ? `<a href="${esc(href)}" target="_blank" rel="noopener" title="Open the SEC filing">${date} ↗</a>` : date}</small></li>`;
  };
  const found = patterns(inPeriod, today);
  const counts = [buys && `${buys} ${buys === 1 ? "buy" : "buys"}`, sells && `${sells} ${sells === 1 ? "sell" : "sells"}`].filter(Boolean).join(" · ");

  return `<section class="card home-insiders" aria-label="Insider trades at your holdings"><div class="radar-card-head"><h3>Insider trades at your holdings${counts ? ` <span class="help">· ${counts}</span>` : ""}</h3>` +
    `<button type="button" class="link-btn" data-follow-open>See all →</button></div>` +
    `<p class="help home-feed-help">Executives, directors and large owners buying or selling their own company’s stock, from SEC Form 4 filings. ` +
    `Buys are listed first because they are rarer; several insiders buying together is the strongest signal.</p>` +
    (found.length
      ? `<ul class="insider-patterns">${found.map((p) =>
          `<li data-type="${p.kind}"><span class="insider-type" data-type="${p.kind}">${p.kind === "buy" ? "Buying together" : "Heavy selling"}</span> ` +
          `<button type="button" class="link-btn" data-action="insider-filter" data-key="ticker" data-value="${esc(p.ticker)}">${esc(p.ticker)}</button> ${esc(p.text)}</li>`).join("")}</ul>`
      : "") +
    flowRows(inPeriod, weights, esc) +
    `<div class="insider-filters">` +
    pills("type", TYPES, f.type, esc) +
    pills("who", WHO, f.who, esc) +
    `<select name="insiderTicker" aria-label="Holding"><option value="">All holdings</option>${tickers.map((t) => `<option value="${esc(t)}"${t === f.ticker ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>` +
    `<select name="insiderDays" aria-label="Period">${PERIODS.map(([v, l]) => `<option value="${v}"${v === f.days ? " selected" : ""}>${l}</option>`).join("")}</select>` +
    `<label class="insider-check"><input type="checkbox" name="insiderBig"${f.big ? " checked" : ""}> $1M+ only</label>` +
    `<label class="insider-check" title="Hide trades set up in advance under a 10b5-1 plan"><input type="checkbox" name="insiderUnplanned"${f.unplanned ? " checked" : ""}> Hide pre-planned</label>` +
    (changed ? `<button type="button" class="link-btn" data-action="insider-filter" data-key="reset">Clear filters</button>` : "") +
    `</div>` +
    `<p class="help insider-count" aria-live="polite">Showing ${shown.length} of ${inPeriod.length} trades${f.days === "all" ? "" : ` from the ${PERIODS.find(([v]) => v === f.days)[1].toLowerCase()}`}.</p>` +
    (shown.length
      ? `<ul class="home-radar-list">${shown.slice(0, SHOWN).map(row).join("")}</ul>` +
        (shown.length > SHOWN
          ? `<details class="home-more-rows"><summary>Show ${shown.length - SHOWN} more</summary><ul class="home-radar-list">${shown.slice(SHOWN).map(row).join("")}</ul></details>`
          : "")
      : `<p class="help">No trades match these filters.</p>`) +
    (routine
      ? `<p class="help home-routine-note">${routine} routine ${routine === 1 ? "trade is" : "trades are"} not listed: pre-planned sales, option exercises, shares withheld for tax, grants and gifts.</p>`
      : "") +
    `</section>`;
}

// Applies one filter change and redraws the card in place (keeps scroll position and the open tab).
export function applyInsiderFilter(state, esc, key, value) {
  const current = { ...INSIDER_DEFAULTS, ...(state.insiderFilter || {}) };
  // Clicking the holding that is already picked shows all holdings again.
  if (key === "ticker" && current.ticker === value) value = "";
  state.insiderFilter = key === "reset" ? { ...INSIDER_DEFAULTS } : { ...current, [key]: value };
  const card = document.querySelector(".home-insiders");
  if (card) card.outerHTML = insiderTradesCard(state, esc);
}
