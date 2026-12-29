import { marketVix } from "./market-vix.js";
import { marketClock, setupMarketClock } from "./market-clock.js";
import { portfolioMoversCard, scopeDayChange, scopeDayText } from "./portfolio-movers.js";
import { currentScope } from "./account-scope.js";
import { when, closeLabel, delayText, updatedLine } from "./card-updated.js";
const question = phase => ({premarket:"What could shape the day ahead?", open:"What’s the outlook for the rest of today?",
  after_hours:"What drove today’s session, and what comes next?", closed:"What could shape the next trading session?"})[phase] || "What does the available market context suggest?";
const number = value => value == null || !Number.isFinite(Number(value)) ? "—" : Number(value).toLocaleString(undefined, {maximumFractionDigits:2});
const signed = value => value == null ? "—" : (value > 0 ? "+" : value < 0 ? "−" : "") + number(Math.abs(value));
const clock = value => new Date(value).toLocaleTimeString(undefined, {hour:"numeric",minute:"2-digit"});
const time = value => value && Number.isFinite(Date.parse(value)) ? new Date(value).toLocaleString(undefined,
  {month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"}) : "Time unavailable";

// Cash indices and futures share one card, each in its own aligned column.
const COLUMNS = [["^GSPC", "ES=F", "S&P 500"], ["^NDX", "NQ=F", "Nasdaq-100"], ["^DJI", "YM=F", "Dow"]];
// "Futures 9:46 PM (10 min delay) · Indexes Wed close · Checked 9:56 PM"
function outlookUpdated(data, rows, esc) {
  const futures = rows.filter((r) => r.kind === "futures" && r.as_of);
  const indexes = rows.filter((r) => r.kind === "index" && r.as_of);
  const newest = (list) => list.map((r) => r.as_of).sort().pop();
  const parts = [
    futures.length ? `Futures ${when(newest(futures))}${esc(delayText(futures))}` : "",
    indexes.length
      ? indexes.every((r) => r.at_close) ? `Indices at ${esc(closeLabel(newest(indexes)))}` : `Indices ${when(newest(indexes))}${esc(delayText(indexes))}`
      : "",
    data?.updated_at ? `Updated ${when(data.updated_at)}` : "",
  ];
  return updatedLine(parts, {
    esc, busy: data?.running, cls: "outlook-source",
    title: "Prices from Yahoo Finance; quotes may be delayed by the exchange, as shown. Times are when each price was set, then when Holdview last asked. Updates every minute while Today is open, and with Refresh all stocks.",
  });
}

export function marketOutlookCard(data, esc, {preparing=false, error=""}={}) {
  const phase = data?.session?.phase;
  const cash = ["open", "after_hours"].includes(phase);
  const rows = data?.quotes || [];
  const bySymbol = Object.fromEntries(rows.map(row => [row.symbol, row]));
  const cell = row => {
    if (!row || row.price == null) return `<span class="outlook-cell is-empty">${row?.error ? "Not refreshed" : "—"}</span>`;
    const tone = row.change == null ? "" : row.change > 0 ? "is-up" : row.change < 0 ? "is-down" : "";
    const pct = row.change_pct == null ? "—" : `${signed(row.change_pct)}%`;
    const url = `https://finance.yahoo.com/quote/${encodeURIComponent(row.symbol)}/`;
    const detail = `${row.label}: ${number(row.price)} · ${row.change == null ? "Change unavailable" : `${signed(row.change)} (${signed(row.change_pct)}%)`}` +
      ` · ${row.as_of ? `As of ${time(row.as_of)}` : "Quote unavailable"}${row.at_close ? " · Last regular-session close" : ""}` +
      `${row.stale && row.as_of ? " · Stale" : ""}${row.error ? " · " + row.error : ""}`;
    return `<a class="outlook-cell outlook-quote" role="cell" href="${url}" target="_blank" rel="noopener" title="${esc(detail)}">` +
      `<strong>${number(row.price)}</strong><span class="outlook-change ${tone}">` +
      `<span aria-hidden="true">${tone === "is-up" ? "▲" : tone === "is-down" ? "▼" : ""}</span> ${pct}</span>` +
      `${row.error || (row.stale && row.as_of) ? `<small class="outlook-issue">${row.error ? "Not refreshed" : "Stale"}</small>` : ""}</a>`;
  };
  const indexes = COLUMNS.map(([symbol]) => bySymbol[symbol]).filter(Boolean);
  // Outside regular hours the index row is the last close; the row label says so once.
  const atClose = indexes.length > 0 && indexes.every(row => row.at_close && !row.error && !row.stale);
  const columnHeading = (kind, label, badge = "") => {
    if (kind === "futures") return `<span class="outlook-col-pill is-futures">${esc(label)}</span>`;
    return `<span>${esc(label)}</span>${badge ? ` <span class="badge outlook-col-pill is-close">${esc(badge)}</span>` : ""}`;
  };
  const column = (kind, label, headingHtml) => `<section class="outlook-column" role="table" data-kind="${kind}" aria-label="${esc(label)}"><h3>${headingHtml}</h3><div role="rowgroup">` +
    COLUMNS.map(([index, future, name]) => `<div class="outlook-row" role="row"><span class="outlook-row-label" role="rowheader">${name}</span>${cell(bySymbol[kind === "index" ? index : future])}</div>`).join("") + `</div></section>`;
  const indexColumn = column("index", atClose ? "Cash indices · At close" : "Cash indices", columnHeading("index", "Cash indices", atClose ? "At close" : ""));
  const futuresColumn = column("futures", "Futures", columnHeading("futures", "Futures"));
  const quotes = `<div class="outlook-grid" role="group" aria-label="Index and futures quotes">${cash ? indexColumn : futuresColumn}${cash ? futuresColumn : indexColumn}${marketClock(data, esc)}</div>`;
  const newest = rows.map(row => row.as_of).filter(Boolean).sort().pop();
  const agenda = data?.calendar;
  const events = agenda?.events || [];
  const upcoming = events.filter(event => !event.elapsed);
  const shown = (upcoming.length ? upcoming : events).slice(0,3);
  const calendar = `<details class="outlook-calendar"><summary>Economic calendar${upcoming.length ? ` · ${upcoming.length} ahead` : ""}</summary>` +
    `${shown.length ? `<ul>${shown.map(event => `<li><span>${esc(event.title)}</span><small>${esc(time(event.at))}${event.elapsed ? " · Scheduled time passed; result not supplied" : ""}</small></li>`).join("")}</ul>` : `<p class="help">${agenda?.stale || agenda?.error ? "Current economic calendar unavailable." : "No USD events listed for today in this feed."}</p>`}` +
    `<p class="help">${agenda?.stale ? "Calendar may be stale. " : ""}${esc(agenda?.coverage || "Calendar coverage is not available yet.")}` +
    ` <a href="https://www.forexfactory.com/calendar" target="_blank" rel="noopener">Forex Factory ↗</a></p></details>`;
  return `<section class="card market-outlook" aria-label="Market outlook">` +
    `<div class="outlook-heading"><h2>Market outlook</h2>` +
    `<span class="badge badge-neutral" title="U.S. regular stock-market hours">${esc(data?.session?.label || "Checking session…")}</span>` +
    `${data?.demo ? '<span class="badge badge-neutral">Demo · saved data</span>' : ""}</div>` +
    quotes + marketVix(data, esc) +
    `<div class="outlook-actions">` +
    `<button class="primary-pill" data-action="market-outlook-ask" ${!data || preparing ? "disabled" : ""}` +
    ` title="${esc(question(phase))} Attaches market data, available news, today’s calendar, and your imported holdings to a draft in chat">${preparing ? "Preparing snapshot…" : "Ask agent"}</button></div>` +
    `<div class="outlook-meta">${calendar}` +
    outlookUpdated(data, rows, esc) + `</div>` +
    `${data?.news_error ? `<p class="help outlook-note">${esc(data.news_error)}</p>` : ""}` +
    `${error || data?.error ? `<p class="form-error outlook-note" role="alert">${esc(error || data.error)}</p>` : ""}</section>`;
}

export function setupMarketOutlook({state, api, esc, attach, agentUI, toast}) {
  setupMarketClock({esc});
  let inFlight = false, preparing = false, error = "", timer = null, lastCheck = 0;
  const visible = () => state.view === "home" && (!state.homeTab || state.homeTab === "today") && !document.hidden;
  function paint() {
    const slot = document.querySelector('[data-market-outlook]');
    if (slot) {
      // Repainting must not snap open futures/calendar panels shut every minute.
      const open = [...slot.querySelectorAll('details[open]')].map(d => d.className);
      slot.innerHTML = marketOutlookCard(state.data?.market_outlook, esc, {preparing,error});
      open.forEach(name => slot.querySelector(`details.${name.split(' ')[0]}`)?.setAttribute('open', ''));
    }
    const movers = document.querySelector('[data-portfolio-movers]');
    if (movers) movers.innerHTML = portfolioMoversCard(state, esc, currentScope(state));
    // The snapshot total's day change uses the same quotes, so refresh it in place too.
    for (const slot of document.querySelectorAll('[data-hero-day]')) {
      const scope = (state.data?.portfolio?.balance_scopes || []).find(s => s.key === slot.dataset.heroDay);
      if (scope) slot.innerHTML = scopeDayChange(state, scope, esc);
    }
    for (const slot of document.querySelectorAll('[data-scope-day]')) {
      const scope = (state.data?.portfolio?.balance_scopes || []).find(s => s.key === slot.dataset.scopeDay);
      if (scope) slot.innerHTML = scopeDayText(state, scope, esc);
    }
    const checked = state.data?.market_outlook?.updated_at;
    for (const slot of document.querySelectorAll('[data-snapshot-checked]'))
      slot.innerHTML = checked ? ` · Today’s change checked ${when(checked)}` : "";
  }
  async function load(force=false, poll=false) {
    if (!visible() || inFlight) return;
    if (!force && !poll && Date.now()-lastCheck < 60_000) {paint(); return;}
    inFlight = true; clearTimeout(timer);
    try {
      const data = poll ? await api('/api/market/outlook') : await api('/api/market/outlook/refresh', {force});
      if (state.data) state.data.market_outlook = data;
      error = ""; lastCheck = Date.now(); paint();
      if (data.running && visible()) timer = setTimeout(() => load(false,true),1000);
    } catch (reason) {error = reason.message; paint();}
    finally {inFlight = false;}
  }
  async function ask() {
    if (preparing) return;
    preparing = true; paint();
    try {
      const snapshot = await api('/api/market/outlook/snapshot', {});
      state.data.market_outlook = snapshot.market;
      attach({path:snapshot.path, hash:snapshot.hash, label:"Market outlook snapshot"});
      agentUI.compose(snapshot.prompt);
      toast("Market snapshot attached. Review your question, then Send.");
    } finally {preparing = false; paint();}
  }
  setInterval(() => {if (visible()) load().catch(() => {});},60_000);
  document.addEventListener('visibilitychange', () => {if (visible()) load().catch(() => {});});
  return {paint, mount() {paint(); load(false,Boolean(state.data?.market_outlook?.running)).catch(() => {});}, refresh() {return load(true);}, ask};
}
