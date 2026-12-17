// The ticker's quote at a glance: open and previous close, today's and the 52-week low–high as lines with today's
// price marked, and volume against its usual level. Repainted whenever the header price updates.
const compact = (n) => {
  const v = Number(n);
  if (!(v > 0)) return "—";
  for (const [size, unit] of [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "K"]]) if (v >= size) return (v / size).toFixed(1).replace(/\.0$/, "") + unit;
  return String(Math.round(v));
};
const shortDate = (d) => (d ? new Date(d + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "");

function rangeLine({ label, low, high, price, lowNote = "", highNote = "", money, esc, hint }) {
  const lo = Number(low), hi = Number(high), p = Number(price);
  if (!(lo > 0) || !(hi > 0)) return "";
  const pos = hi > lo && p > 0 ? Math.min(Math.max(((p - lo) / (hi - lo)) * 100, 0), 100) : null;
  const below = hi > 0 && p > 0 ? ((hi - p) / hi) * 100 : null;
  const above = lo > 0 && p > 0 ? ((p - lo) / lo) * 100 : null;
  const tip = `${label}: ${money(lo, 2)} – ${money(hi, 2)}` +
    (p > 0 ? ` · now ${money(p, 2)}, ${below.toFixed(1)}% below the high and ${above.toFixed(1)}% above the low` : "") + (hint ? ` · ${hint}` : "");
  return `<div class="qs-range" title="${esc(tip)}"><span class="qs-label">${esc(label)}</span>` +
    `<div class="qs-line"><span class="qs-end">${esc(money(lo, 2))}${lowNote ? `<small>${esc(lowNote)}</small>` : ""}</span>` +
    `<span class="qs-track" aria-hidden="true">${pos == null ? "" : `<span class="qs-fill" style="width:${pos.toFixed(1)}%"></span><span class="qs-dot" style="left:${pos.toFixed(1)}%"></span>`}</span>` +
    `<span class="qs-end is-high">${esc(money(hi, 2))}${highNote ? `<small>${esc(highNote)}</small>` : ""}</span></div></div>`;
}

export function quoteStripHtml({ ticker, quote, esc, money }) {
  const r = quote?.ranges || {};
  const day = r.day, year = r.year, price = Number(quote?.price);
  const stats = [];
  if (day?.open) stats.push(["Open", money(Number(day.open), 2)]);
  if (Number(quote?.previous_close) > 0) stats.push(["Prev close", money(Number(quote.previous_close), 2)]);
  if (day?.volume) {
    const ratio = r.avg_volume ? Number(day.volume) / Number(r.avg_volume) : null;
    stats.push(["Volume", compact(day.volume) + (ratio ? ` · ${ratio.toFixed(1)}× avg` : ""),
      r.avg_volume ? `Average over the previous 50 sessions: ${compact(r.avg_volume)} shares a day` : ""]);
  }
  const ranges =
    (day ? rangeLine({ label: day.date === quote?.as_of ? "Day range" : "Last session", low: day.low, high: day.high, price, money, esc,
      hint: "includes the latest quote" }) : "") +
    (year ? rangeLine({ label: year.partial ? "Range since " + shortDate(year.from) : "52-week range", low: year.low, high: year.high, price,
      lowNote: shortDate(year.low_date), highNote: shortDate(year.high_date), money, esc, hint: "daily lows and highs" }) : "");
  return `<div class="qs-body"><div class="qs-stats">${stats.map(([k, v, t]) => `<span${t ? ` title="${esc(t)}"` : ""}><small>${esc(k)}</small><strong>${esc(v)}</strong></span>`).join("")}</div>` +
    (ranges ? `<div class="qs-ranges">${ranges}</div>` : '<div class="qs-ranges"></div>') +
    `<div class="qs-actions"><button class="pill-btn" data-action="refresh-ticker-all" data-symbol="${esc(ticker)}"` +
    ` title="${esc(`Refresh ${ticker}’s price, key numbers and news. The price also updates every minute while this page is open.`)}">` +
    `<span aria-hidden="true">↻</span> Refresh ${esc(ticker)}</button></div></div>`;
}

export function quoteStripCard(args) {
  return `<section class="card ticker-quote-strip" data-quote-strip="${args.esc(args.ticker)}" aria-label="${args.esc(`${args.ticker} quote ranges`)}">${quoteStripHtml(args)}</section>`;
}
