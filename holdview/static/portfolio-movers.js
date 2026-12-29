import { heatmapCompany } from './heatmap-details.js';
// Today's gainers and losers among the stocks and funds you hold, with what each move did to your dollars.
import { when, closeLabel, dayLabel, delayText, updatedLine } from "./card-updated.js";
// Live quotes come from the market outlook refresh; until they arrive, the saved daily moves are used.
const TOP = 5;
const ET_DAY = (iso) => new Date(iso).toLocaleDateString("en-CA", { timeZone: "America/New_York" });

// One row per held ticker, all from the same (latest) session, so an old quote never mixes into today.
// With a scope (a set of accounts), shares and weights are that scope's own.
export function portfolioMoves(state, scope = null) {
  const all = state.data?.portfolio?.holdings || [];
  const info = Object.fromEntries(all.map((h) => [h.ticker, h]));
  const source = scope && scope.key !== "all"
    ? scope.holdings.map((h) => ({ ...info[h.ticker], ...h, weight_total: h.weight_scope }))
    : all;
  const holdings = source.filter(
    (h) => !["cash", "money_market"].includes(h.asset_type) && Number(h.value) > 0 && Number(h.shares) > 0,
  );
  const live = state.data?.market_outlook?.holdings || {};
  const saved = state.data?.home_radar?.day_moves || {};
  const quoted = [];
  for (const h of holdings) {
    const l = live[h.ticker];
    const s = saved.moves?.[h.ticker];
    const q = l?.change != null && l?.previous_close
      ? { price: l.price, prev: l.previous_close, at: l.as_of, day: ET_DAY(l.as_of), live: true }
      : s
        ? { price: s.price, prev: s.previous_close, at: "", day: saved.as_of, live: false }
        : null;
    if (!q || !(Number(q.price) > 0) || !(Number(q.prev) > 0) || !q.day) continue;
    const shares = Number(h.shares), price = Number(q.price), prev = Number(q.prev);
    quoted.push({
      ...q,
      ticker: h.ticker, value: Number(h.value), name: h.quote?.company_name || h.description || "", weight: h.weight_total == null ? null : Number(h.weight_total),
      price, prev, change: price - prev, pct: (price / prev - 1) * 100, usd: shares * (price - prev), prior: shares * prev,
    });
  }
  const day = quoted.reduce((d, r) => (r.day > d ? r.day : d), "");
  const rows = quoted.filter((r) => r.day === day);
  const fresh = new Set(rows.map((r) => r.ticker));
  const missing = holdings.filter((h) => !fresh.has(h.ticker)).map((h) => h.ticker);
  const at = rows.filter((r) => r.at).map((r) => r.at).sort().pop() || "";
  return { day, at, rows, missing, live: rows.some((r) => r.live) };
}

const sign = (v) => (v > 0.000001 ? "+" : v < -0.000001 ? "−" : "");
const tone = (v) => (v > 0.000001 ? "is-up" : v < -0.000001 ? "is-down" : "is-flat");
const usd = (v, d = 0) =>
  sign(v) + Math.abs(v).toLocaleString(undefined, { style: "currency", currency: "USD", minimumFractionDigits: d, maximumFractionDigits: d });
const price = (v) => v.toLocaleString(undefined, { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (v, d = 2) => sign(v) + Math.abs(v).toFixed(d) + "%";

function whenLabel({ day, at }) {
  const today = ET_DAY(new Date().toISOString());
  if (day === today)
    return at ? "Today · " + new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }) : "Today";
  return "Last session · " + new Date(day + "T12:00:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

// Today's change for a set of accounts (a balance scope), from the same session quotes as the movers card, so the two agree.
// The percent is of the scope's whole value, cash included.
export function scopeDay(state, scope) {
  const quotes = Object.fromEntries(portfolioMoves(state).rows.map((r) => [r.ticker, r]));
  let change = 0, base = 0, priced = 0;
  for (const h of scope?.holdings || []) {
    const q = quotes[h.ticker], shares = Number(h.shares);
    if (q && Number.isFinite(shares) && !["cash", "money_market"].includes(h.asset_type)) {
      change += shares * (q.price - q.prev); base += shares * q.prev; priced += 1;
    } else base += Number(h.value) || 0;
  }
  return priced && base > 0 ? { change, share: (change / base) * 100, priced } : null;
}

// "+$412 +0.25%" for an account tile, toned like the movers.
export function scopeDayText(state, scope, esc) {
  const d = scopeDay(state, scope);
  return d ? `<span class="${tone(d.change)}">${esc(usd(d.change))} <small>${esc(pct(d.share))}</small></span>` : "";
}

export function scopeDayChange(state, scope, esc) {
  const d = scopeDay(state, scope);
  if (!d) return "";
  const { change, share, priced } = d;
  const cls = change > 0.000001 ? "day-up" : change < -0.000001 ? "day-down" : "";
  return `<span class="hero-day ${cls}" title="${esc(`Today’s change on ${priced} priced holding${priced === 1 ? "" : "s"} in ${scope.label}, versus the previous close; the percent is of the whole value including cash`)}">` +
    `${esc(usd(change, 2))} <small>${esc(pct(share))} today</small></span>`;
}

// One compact line per mover: ticker and name on the left; current price, dollar impact and percent move on the right.
function moverRow(r, esc) {
  return `<li><button type="button" class="mover-row ${tone(r.pct)}" data-ticker="${esc(r.ticker)}" ` +
    `title="${esc(`${r.ticker}${r.name ? " · " + r.name : ""}: ${pct(r.pct)} at $${r.price.toFixed(2)}; your position ${usd(r.usd, 2)} today`)}">` +
    `<strong class="mover-ticker">${esc(r.ticker)}</strong><small class="mover-name">${esc(r.name)}</small>` +
    `<span class="mover-nums"><span class="mover-price">${esc(price(r.price))}</span><strong>${esc(usd(r.usd))}</strong><small>${esc(pct(r.pct))}</small></span></button></li>`;
}

function moverList(title, rows, esc, empty) {
  return `<div class="movers-col"><h3>${title}</h3>` +
    (rows.length ? `<ol class="movers-list">${rows.map((r) => moverRow(r, esc)).join("")}</ol>` : `<p class="help movers-empty">${empty}</p>`) +
    `</div>`;
}

// Tiles sized by portfolio weight and shaded by the day's move, so a big red block means a big position fell.
function heatmap(rows, esc, of = "portfolio") {
  const tiles = [...rows].sort((a, b) => b.weight - a.weight).map((r) => {
    const strength = Math.round(14 + Math.min(Math.abs(r.pct) / 3, 1) * 62);
    const color = r.pct > 0.000001 ? "var(--success)" : r.pct < -0.000001 ? "var(--danger)" : "var(--text-muted)";
    const company=heatmapCompany(r.ticker,r.name),value=r.value ?? (r.prior+r.usd);
    return `<button type="button" class="heat-tile" data-ticker="${esc(r.ticker)}" data-heat-company="${esc(company)}" data-heat-price="${r.price}" data-heat-change="${r.change}" data-heat-value="${value}" data-heat-weight="${r.weight ?? ''}" data-heat-percent="${r.pct}" data-heat-impact="${r.usd}" data-heat-scope="${esc(of)}" aria-label="${esc(`${r.ticker} — ${company}. ${price(r.price)}, ${usd(r.change, 2)} (${pct(r.pct)}) today. Open holding.`)}" ` +
      `style="--basis:${Math.round(70 + r.weight * 12)}px;flex:${Math.max(r.weight, 0.3).toFixed(2)} 1 var(--basis);--heat:color-mix(in srgb, ${color} ${r.pct ? strength : 10}%, var(--surface-note))">` +
      `<span class="hv-heat-head"><strong class="hv-heat-ticker">${esc(r.ticker)}</strong><small class="hv-heat-price">${esc(price(r.price))}</small></span><span class="hv-heat-readings"><strong class="hv-heat-percent">${esc(pct(r.pct,1))}</strong><small class="hv-heat-impact">${esc(usd(r.usd))}</small></span></button>`;
  }).join("");
  return `<div class="movers-heatmap"><h3>${rows.length === 1 ? "1 holding" : `All ${rows.length} holdings`}</h3><p class="hv-heat-legend"><span>${rows.every(r=>r.weight!=null)?"Size = portfolio weight":"Size unavailable · incomplete portfolio values"}</span><span class="hv-heat-color-key" aria-hidden="true"></span><span>Color = today’s % move</span></p>` +
    `<div class="heat-grid">${tiles}<span class="heat-fill" aria-hidden="true"></span></div></div>`;
}

// "Prices Wed close · Checked 9:56 PM", or "Prices 10:31 AM · Checked 10:32 AM" during the session.
function moversUpdated(state, moves, esc) {
  const live = moves.rows.filter((r) => r.live && r.at);
  const newest = live.map((r) => r.at).sort().pop();
  const quotes = live.map((r) => state.data?.market_outlook?.holdings?.[r.ticker]).filter(Boolean);
  const atClose = quotes.length && quotes.every((q) => q.at_close);
  const prices = newest
    ? atClose
      ? `Prices at ${esc(closeLabel(newest))}${["after_hours", "premarket", "closed"].includes(state.data?.market_outlook?.session?.phase) ? " · after-hours trades not included" : ""}`
      : `Prices ${when(newest)}${esc(delayText(quotes))}`
    : moves.day ? `Saved prices from ${esc(dayLabel(moves.day))}` : "";
  const checked = state.data?.market_outlook?.updated_at;
  return updatedLine([prices, newest && checked ? `Checked ${when(checked)}` : ""], {
    esc, busy: state.data?.market_outlook?.running, cls: "movers-source",
    title: `${moves.live ? "Yahoo Finance" : "Saved daily prices"}. Change versus the previous close; dollars are your shares × the day’s change.`,
  });
}

export function portfolioMoversCard(state, esc, scope = null) {
  if(scope && !scope.accounts.length)return `<section class="card portfolio-movers hv-empty-overview" aria-label="Portfolio movers"><div class="movers-head"><h2>Your movers</h2></div><p class="hv-empty-title">No accounts selected</p><p class="help">Include accounts above to see your movers and heatmap.</p><button type="button" class="pill-btn" data-hv-all>Include all accounts</button></section>`;
  const moves = portfolioMoves(state, scope);
  const scoped = scope && scope.key !== "all";
  const scopeBadge = scoped ? `<span class="badge badge-neutral movers-scope" title="${esc(`Only ${scope.label}`)}">${esc(scope.name || scope.label)}</span>` : "";
  if (!moves.rows.length) {
    if (!(state.data?.portfolio?.holdings || []).length) return "";
    const onlyCash = scoped && !moves.missing.length;
    return `<section class="card portfolio-movers" aria-label="Portfolio movers"><div class="movers-head"><h2>Your movers</h2>${scopeBadge}</div>` +
      `<p class="help">${onlyCash ? "These accounts hold only cash or money market funds, so nothing moves with the market." : state.data?.market_outlook?.running || !state.data?.market_outlook ? "Checking today’s prices for your holdings…" : "No same-day prices for your holdings yet. Refresh market outlook to try again."}</p></section>`;
  }
  // Ranked by what the move did to your dollars; the percent sits beside it, so no ranking switch is needed.
  const gainers = moves.rows.filter((r) => r.pct > 0.000001).sort((a, b) => b.usd - a.usd).slice(0, TOP);
  const losers = moves.rows.filter((r) => r.pct < -0.000001).sort((a, b) => a.usd - b.usd).slice(0, TOP);
  const total = moves.rows.reduce((s, r) => s + r.usd, 0);
  // The value and percent are of the whole portfolio, cash included, so they match Portfolio snapshot:
  // cash and holdings without a same-day price count at their saved value and add nothing to the change.
  const whole = scope || (state.data?.portfolio?.balance_scopes || []).find((x) => x.key === "all");
  const byTicker = Object.fromEntries(moves.rows.map((r) => [r.ticker, r]));
  let base = 0;
  for (const h of whole?.holdings || []) {
    const r = byTicker[h.ticker], shares = Number(h.shares);
    base += r && Number.isFinite(shares) && !["cash", "money_market"].includes(h.asset_type) ? shares * r.prev : Number(h.value) || 0;
  }
  const value = whole ? Number(whole.total) : moves.rows.reduce((s, r) => s + r.prior + r.usd, 0);
  const others = whole ? Math.max(0, whole.holdings.length - moves.rows.length) : 0;
  const up = moves.rows.filter((r) => r.pct > 0.000001).length;
  const down = moves.rows.filter((r) => r.pct < -0.000001).length;
  const flat = moves.rows.length - up - down;
  const n = moves.rows.length;
  const missing = moves.missing.length
    ? ` · <span title="${esc(moves.missing.join(", "))}">${moves.missing.length} without a same-day price</span>` : "";
  return `<section class="card portfolio-movers" aria-label="Portfolio movers">` +
    `<div class="movers-summary">` +
      `<div class="movers-title"><h2>Your movers</h2>${scopeBadge}<span class="badge badge-neutral">${esc(whenLabel(moves))}</span></div>` +
      `<div class="movers-total ${tone(total)}">` +
      `<b class="movers-value" title="${esc(scoped ? `${scope.label}, cash included — the same total as Portfolio snapshot` : `Whole portfolio, cash included — the same total as Portfolio snapshot`)}">${esc(price(value))}</b>` +
      `<strong>${esc(usd(total, 2))}</strong><span title="${scoped ? "Today’s change as a share of these accounts, cash included" : "Today’s change as a share of the whole portfolio, cash included"}">${base > 0 ? esc(pct((total / base) * 100)) : ""}</span>` +
      `<small title="${esc(others ? `${others} holding${others === 1 ? "" : "s"} (cash, or without a same-day price) count at their saved value and add nothing to today’s change` : "")}">from ${n} holding${n === 1 ? "" : "s"} with a same-day price${missing}</small></div>` +
      `<div class="movers-breadth" aria-label="${up} up, ${down} down, ${flat} unchanged">` +
        `<div class="breadth-bar" aria-hidden="true"><span class="is-up" style="flex-grow:${up}"></span><span class="is-flat" style="flex-grow:${flat}"></span><span class="is-down" style="flex-grow:${down}"></span></div>` +
        `<div class="breadth-legend"><span class="is-up">▲ ${up} up</span>${flat ? `<span class="is-flat">■ ${flat} flat</span>` : ""}<span class="is-down">▼ ${down} down</span></div>` +
      `</div></div>` +
    `<div class="movers-cols">` +
      moverList("Top gainers", gainers, esc, "Nothing you hold is up.") +
      moverList("Top losers", losers, esc, "Nothing you hold is down.") +
    `</div>` +
    heatmap(moves.rows, esc, scoped ? "these accounts" : "portfolio") +
    moversUpdated(state, moves, esc) +
    `</section>`;
}
