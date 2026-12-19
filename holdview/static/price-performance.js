// Price performance card for a stock's Market tab: how the price moved over a chosen range and by how much,
// with hover (price on a day and the change since the range began), drag to measure between two days,
// an optional S&P 500 comparison (both drawn as % change on one axis) and your average cost when you hold it.

export const RANGES = [
  ["1W", "past week", 7],
  ["1M", "past month", 31],
  ["3M", "past 3 months", 92],
  ["6M", "past 6 months", 183],
  ["YTD", "this year", 0],
  ["1Y", "past year", 366],
  ["5Y", "past 5 years", 1827],
];
const STORE_KEY = "holdview.pricePerfRange";

const usd = (v, d = 2) =>
  v == null || !Number.isFinite(v) ? "—" : `$${Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}`;
const signed = (v, d = 2) => (v >= 0 ? "+" : "−") + usd(v, d);
const pct = (v, d = 2) => (v >= 0 ? "+" : "−") + `${Math.abs(v).toFixed(d)}%`;
const dayLabel = (iso, opts = { month: "short", day: "numeric", year: "numeric" }) =>
  new Date(`${iso}T12:00:00`).toLocaleDateString("en-US", opts);

export function pricePerformanceSlot(ticker, esc) {
  return `<section class="card market-card price-perf" data-price-perf="${esc(ticker)}" aria-label="${esc(`${ticker} price performance`)}">` +
    `<div class="pp-loading" aria-busy="true"><span class="skeleton-line" style="width:30%"></span><span class="skeleton-line" style="height:220px;margin-top:14px"></span></div></section>`;
}

/** Daily closes (split/dividend adjusted when available), plus today's quote if it is newer than the last bar. */
export function seriesFrom(data) {
  const rows = (data?.rows || [])
    .map((r) => ({ date: r.date, close: Number(r.adjusted_close || r.close) }))
    .filter((r) => r.date && Number.isFinite(r.close) && r.close > 0)
    .sort((a, b) => (a.date < b.date ? -1 : 1));
  const q = data?.quote;
  const qp = Number(q?.price);
  if (q?.as_of && Number.isFinite(qp) && qp > 0 && (!rows.length || q.as_of > rows[rows.length - 1].date)) {
    rows.push({ date: q.as_of, close: qp, live: true });
  } else if (q?.as_of && Number.isFinite(qp) && qp > 0 && rows[rows.length - 1].date === q.as_of) {
    // Today's bar may have been saved mid-session; the newer quote is the same day's price, so the chart and header agree.
    rows[rows.length - 1] = { ...rows[rows.length - 1], close: qp, live: true };
  }
  return rows;
}

/** Points in the range: the last close on or before the range start is the baseline, so "1M" means change since a month ago. */
export function sliceRange(series, key, today = series[series.length - 1]?.date) {
  if (!series.length) return [];
  const [, , days] = RANGES.find(([k]) => k === key) || RANGES[5];
  let start;
  if (key === "YTD") start = `${today.slice(0, 4)}-01-01`;
  else {
    const d = new Date(`${today}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() - days);
    start = d.toISOString().slice(0, 10);
  }
  let i = series.findIndex((r) => r.date >= start);
  if (i < 0) return series.slice(-1);
  if (i > 0 && series[i].date > start) i -= 1; // baseline: last close before the range began
  return series.slice(i);
}

export function change(points) {
  if (points.length < 2) return null;
  const a = points[0].close;
  const b = points[points.length - 1].close;
  return { from: a, to: b, abs: b - a, pct: ((b - a) / a) * 100 };
}

function available(series, key) {
  if (!series.length) return false;
  const first = series[0].date;
  const today = series[series.length - 1].date;
  if (key === "YTD") return first <= `${today.slice(0, 4)}-01-01` || first.slice(0, 4) === today.slice(0, 4);
  const [, , days] = RANGES.find(([k]) => k === key);
  const d = new Date(`${today}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - days * 0.9);
  return first <= d.toISOString().slice(0, 10);
}

function niceTicks(lo, hi, n = 4) {
  const span = hi - lo || Math.abs(hi) || 1;
  const raw = span / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  let step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  if (Math.floor(hi / step) - Math.ceil(lo / step) + 1 < 3) step /= 2;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

export function mountPricePerformance(el, { api, ticker, holding, esc, initialData = null }) {
  const state = {
    range: localStorage.getItem(STORE_KEY) || "1Y",
    compare: false,
    series: [],
    spy: null,
    hover: null,
    anchor: null,
  };
  const shares = Number(holding?.shares) || 0;
  const avgCost = shares && holding?.basis_complete !== false && Number(holding?.cost_basis) ? Number(holding.cost_basis) / shares : null;

  function showData(data) {
    if (!el.isConnected) return;
    const series = seriesFrom(data);
    if (!series.length && state.series.length) return;
    state.series = series;
    if (!available(state.series, state.range)) state.range = RANGES.map(([k]) => k).reverse().find((k) => available(state.series, k)) || "1M";
    paint();
  }

  const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(() => el.isConnected ? drawChart() : ro.disconnect()) : null;
  if (initialData) showData(initialData);

  api(`/api/prices?ticker=${encodeURIComponent(ticker)}`)
    .then((data) => {
      showData(data);
    })
    .catch(() => {
      if (el.isConnected && !state.series.length) paint();
    });

  function points() {
    return sliceRange(state.series, state.range);
  }
  function spyPoints(pts) {
    if (!state.spy?.length || !pts.length) return [];
    const byDate = new Map(state.spy.map((r) => [r.date, r.close]));
    let last = null;
    const out = [];
    let si = 0;
    for (const p of pts) {
      while (si < state.spy.length && state.spy[si].date <= p.date) last = state.spy[si++].close;
      out.push(byDate.get(p.date) ?? last);
    }
    return out;
  }

  function paint() {
    const pts = points();
    if (pts.length < 2) {
      el.innerHTML =
        `<div class="pp-head"><div><h3>Price</h3></div></div>` +
        `<p class="help">No price history saved for ${esc(ticker)} yet. It appears after <strong>Refresh all stocks</strong> at the top.</p>`;
      return;
    }
    const rangeBtns = RANGES.map(([k, label]) => {
      const ok = available(state.series, k);
      return `<button type="button" role="tab" class="pp-range${k === state.range ? " is-active" : ""}" data-pp-range="${k}" aria-selected="${k === state.range}"` +
        `${ok ? "" : " disabled"} title="${esc(ok ? label[0].toUpperCase() + label.slice(1) : `Not enough saved history for the ${label}`)}">${k}</button>`;
    }).join("");
    el.innerHTML =
      `<div class="pp-head">` +
      `<div class="pp-headline" aria-live="polite"></div>` +
      `<div class="pp-controls">` +
      `<div class="pp-ranges" role="tablist" aria-label="Time range">${rangeBtns}</div>` +
      `<label class="pp-compare"><input type="checkbox" data-pp-compare${state.compare ? " checked" : ""}> Compare with S&amp;P 500</label>` +
      `</div></div>` +
      `<div class="pp-chart" tabindex="0" aria-label="${esc(`${ticker} price chart. Use left and right arrows to move between days.`)}"></div>` +
      `<div class="pp-stats"></div>` +
      `<details class="pp-table"><summary>Show as table</summary><div></div></details>`;
    el.querySelectorAll("[data-pp-range]").forEach((b) =>
      b.addEventListener("click", () => {
        state.range = b.dataset.ppRange;
        state.hover = state.anchor = null;
        try { localStorage.setItem(STORE_KEY, state.range); } catch {}
        paint();
      }),
    );
    el.querySelector("[data-pp-compare]").addEventListener("change", async (e) => {
      state.compare = e.target.checked;
      if (state.compare && !state.spy) {
        try {
          state.spy = seriesFrom(await api("/api/prices?ticker=SPY"));
        } catch {
          state.spy = [];
        }
      }
      if (!el.isConnected) return;
      drawChart();
      headline();
      stats();
    });
    const chart = el.querySelector(".pp-chart");
    chart.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End", "Escape"].includes(e.key)) return;
      e.preventDefault();
      const n = points().length;
      if (e.key === "Escape") state.hover = null;
      else if (e.key === "Home") state.hover = 0;
      else if (e.key === "End") state.hover = n - 1;
      else state.hover = Math.max(0, Math.min(n - 1, (state.hover ?? n - 1) + (e.key === "ArrowLeft" ? -1 : 1)));
      drawMarks();
      headline();
    });
    ro?.observe(chart);
    drawChart();
    headline();
    stats();
    table();
  }

  function headline() {
    const box = el.querySelector(".pp-headline");
    if (!box) return;
    const pts = points();
    const label = RANGES.find(([k]) => k === state.range)[1];
    let from = 0;
    let to = pts.length - 1;
    let when = label;
    if (state.anchor != null && state.hover != null && state.anchor !== state.hover) {
      from = Math.min(state.anchor, state.hover);
      to = Math.max(state.anchor, state.hover);
      when = `${dayLabel(pts[from].date)} – ${dayLabel(pts[to].date)}`;
    } else if (state.hover != null) {
      to = state.hover;
      when = `${dayLabel(pts[0].date, { month: "short", day: "numeric" })} – ${dayLabel(pts[to].date)}`;
    }
    const c = change([pts[from], pts[to]]);
    const dir = c.abs >= 0 ? "up" : "down";
    const priceLabel = state.hover != null ? `${pts[to].live ? "Latest" : "Close"} ${dayLabel(pts[to].date)}` : pts[to].live ? "Latest price" : `Close ${dayLabel(pts[to].date)}`;
    let vs = "";
    if (state.compare && state.spy?.length) {
      const s = spyPoints(pts);
      if (s[from] && s[to]) {
        const sp = ((s[to] - s[from]) / s[from]) * 100;
        const diff = c.pct - sp;
        vs = `<span class="pp-vs"><i class="pp-key pp-key-spy"></i>S&amp;P 500 ${pct(sp, 1)} · ${esc(ticker)} ${diff >= 0 ? "beat it" : "lagged it"} by ${Math.abs(diff).toFixed(1)} points</span>`;
      }
    }
    box.innerHTML =
      `<div class="pp-price"><span class="pp-price-value">${usd(pts[to].close)}</span><span class="pp-price-label">${esc(priceLabel)}</span></div>` +
      `<div class="pp-change is-${dir}"><span class="pp-arrow" aria-hidden="true">${dir === "up" ? "▲" : "▼"}</span>` +
      `<strong>${signed(c.abs)}</strong> <span>(${pct(c.pct)})</span> <span class="pp-when">${esc(when)}</span></div>` +
      vs;
  }

  function stats() {
    const box = el.querySelector(".pp-stats");
    if (!box) return;
    const pts = points();
    let hi = pts[0];
    let lo = pts[0];
    let best = null;
    let worst = null;
    for (let i = 1; i < pts.length; i++) {
      const p = pts[i];
      if (p.close > hi.close) hi = p;
      if (p.close < lo.close) lo = p;
      const d = { date: p.date, pct: ((p.close - pts[i - 1].close) / pts[i - 1].close) * 100 };
      if (!best || d.pct > best.pct) best = d;
      if (!worst || d.pct < worst.pct) worst = d;
    }
    const last = pts[pts.length - 1].close;
    const tile = (label, value, sub, cls = "") =>
      `<div class="pp-stat"><span class="pp-stat-label">${label}</span><strong class="${cls}">${value}</strong><span class="pp-stat-sub">${sub}</span></div>`;
    const tiles = [
      tile("High", usd(hi.close), `${dayLabel(hi.date)} · now ${pct(((last - hi.close) / hi.close) * 100, 1)}`),
      tile("Low", usd(lo.close), `${dayLabel(lo.date)} · now ${pct(((last - lo.close) / lo.close) * 100, 1)}`),
      best && tile("Best day", pct(best.pct, 1), dayLabel(best.date), best.pct >= 0 ? "is-up" : "is-down"),
      worst && tile("Worst day", pct(worst.pct, 1), dayLabel(worst.date), worst.pct >= 0 ? "is-up" : "is-down"),
    ];
    if (avgCost) {
      const value = shares * last;
      const gain = value - Number(holding.cost_basis);
      tiles.push(tile(`Your ${shares.toLocaleString("en-US", { maximumFractionDigits: 4 })} shares`, usd(value, 0),
        `<span class="${gain >= 0 ? "is-up" : "is-down"}">${signed(gain, 0)} (${pct((gain / Number(holding.cost_basis)) * 100, 1)})</span> · average cost ${usd(avgCost)}`));
    }
    box.innerHTML = tiles.filter(Boolean).join("");
  }

  function table() {
    const box = el.querySelector(".pp-table > div");
    if (!box) return;
    const pts = points();
    const step = Math.max(1, Math.ceil(pts.length / 24));
    const rows = pts.filter((_, i) => i % step === 0 || i === pts.length - 1);
    box.innerHTML =
      `<table class="data-table"><thead><tr><th>Date</th><th>Close</th><th>Change since ${esc(dayLabel(pts[0].date))}</th></tr></thead><tbody>` +
      rows.map((p) => `<tr><td>${esc(dayLabel(p.date))}</td><td>${usd(p.close)}</td><td>${pct(((p.close - pts[0].close) / pts[0].close) * 100)}</td></tr>`).join("") +
      `</tbody></table>`;
  }

  function drawChart() {
    const box = el.querySelector(".pp-chart");
    if (!box) return;
    const pts = points();
    const W = Math.max(280, box.clientWidth || 600);
    const H = W < 520 ? 200 : 260;
    const pad = { l: 8, r: 58, t: 14, b: 26 };
    const pw = W - pad.l - pad.r;
    const ph = H - pad.t - pad.b;
    const asPct = state.compare && state.spy?.length;
    const base = pts[0].close;
    const vals = pts.map((p) => (asPct ? ((p.close - base) / base) * 100 : p.close));
    const spy = asPct ? spyPoints(pts) : [];
    const spyVals = spy.map((v) => (v && spy[0] ? ((v - spy[0]) / spy[0]) * 100 : null));
    let lo = Math.min(...vals, ...spyVals.filter((v) => v != null));
    let hi = Math.max(...vals, ...spyVals.filter((v) => v != null));
    const showCost = !asPct && avgCost && avgCost > lo - (hi - lo) * 0.35 && avgCost < hi + (hi - lo) * 0.35;
    if (showCost) { lo = Math.min(lo, avgCost); hi = Math.max(hi, avgCost); }
    const padY = (hi - lo) * 0.08 || Math.abs(hi) * 0.02 || 1;
    lo -= padY; hi += padY;
    const x = (i) => pad.l + (pts.length === 1 ? pw : (i / (pts.length - 1)) * pw);
    const y = (v) => pad.t + (1 - (v - lo) / (hi - lo)) * ph;
    const c = change(pts);
    const dir = c.abs >= 0 ? "up" : "down";
    const line = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
    const area = `${line}L${x(pts.length - 1).toFixed(1)},${pad.t + ph}L${x(0).toFixed(1)},${pad.t + ph}Z`;
    let spyLine = "";
    spyVals.forEach((v, i) => { if (v != null) spyLine += `${spyLine ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; });
    const ticks = niceTicks(lo, hi, H < 240 ? 3 : 4);
    const fmtTick = (v) => (asPct ? `${v > 0 ? "+" : ""}${+v.toFixed(1)}%` : `$${v >= 1000 ? Math.round(v).toLocaleString("en-US") : +v.toFixed(v < 10 ? 2 : 0)}`);
    const grid = ticks.map((t) =>
      `<line class="pp-grid" x1="${pad.l}" x2="${pad.l + pw}" y1="${y(t).toFixed(1)}" y2="${y(t).toFixed(1)}"/>` +
      `<text class="pp-axis" x="${W - 4}" y="${(y(t) + 4).toFixed(1)}" text-anchor="end">${fmtTick(t)}</text>`).join("");
    // Start line: the baseline the change is measured from.
    const baseY = y(asPct ? 0 : base);
    // Short ranges label every trading day (so 1W never skips one); longer ones get evenly spaced dates.
    const maxLabels = W < 520 ? 4 : 8;
    const nX = W < 520 ? 3 : 5;
    const labelIdx = pts.length <= maxLabels
      ? pts.map((_, i) => i)
      : [...new Set(Array.from({ length: nX }, (_, k) => Math.round((k / (nX - 1)) * (pts.length - 1))))];
    const span = (new Date(pts[pts.length - 1].date) - new Date(pts[0].date)) / 864e5;
    const labelOpts = span > 400 ? { month: "short", year: "numeric" } : { month: "short", day: "numeric" };
    const xLabels = labelIdx.map((i, k) => {
        const anchor = labelIdx.length > 1 && k === 0 ? "start" : k === labelIdx.length - 1 ? "end" : "middle";
        return `<text class="pp-axis" x="${x(i).toFixed(1)}" y="${H - 6}" text-anchor="${anchor}">${esc(dayLabel(pts[i].date, labelOpts))}</text>`;
      }).join("") +
      // On short ranges, a faint tick where the market was closed (weekends, holidays) so the jump reads as intended.
      (span <= 45 ? pts.slice(1).map((p, i) => (new Date(p.date) - new Date(pts[i].date)) / 864e5 > 1.5
        ? `<line class="pp-closed-gap" x1="${((x(i) + x(i + 1)) / 2).toFixed(1)}" x2="${((x(i) + x(i + 1)) / 2).toFixed(1)}" y1="${pad.t + ph - 6}" y2="${pad.t + ph}"><title>Market closed between ${esc(dayLabel(pts[i].date, labelOpts))} and ${esc(dayLabel(p.date, labelOpts))}</title></line>`
        : "").join("") : "");
    state.geo = { pts, vals, spyVals, base, x, y, pad, ph, dir };
    const cost = showCost
      ? `<line class="pp-cost" x1="${pad.l}" x2="${pad.l + pw}" y1="${y(avgCost).toFixed(1)}" y2="${y(avgCost).toFixed(1)}"/>` +
        `<text class="pp-cost-label" x="${pad.l + 4}" y="${(y(avgCost) - 5).toFixed(1)}">Your average cost ${usd(avgCost)}</text>`
      : "";
    const gid = `ppg-${Math.random().toString(36).slice(2, 8)}`;
    box.innerHTML =
      `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(`${ticker} ${asPct ? "percent change" : "price"} ${RANGES.find(([k]) => k === state.range)[1]}: ${signed(c.abs)} (${pct(c.pct)})`)}">` +
      `<defs><linearGradient id="${gid}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" class="pp-fill-top is-${dir}"/><stop offset="1" class="pp-fill-bottom is-${dir}"/></linearGradient></defs>` +
      grid +
      `<line class="pp-base" x1="${pad.l}" x2="${pad.l + pw}" y1="${baseY.toFixed(1)}" y2="${baseY.toFixed(1)}"/>` +
      cost +
      `<path d="${area}" fill="url(#${gid})"/>` +
      (spyLine ? `<path class="pp-line-spy" d="${spyLine}"/>` : "") +
      `<path class="pp-line is-${dir}" d="${line}"/>` +
      `<g class="pp-marks">${marksSvg()}</g>` + xLabels +
      `<rect class="pp-hit" x="${pad.l}" y="0" width="${pw}" height="${H}"/>` +
      `</svg>` +
      (asPct ? `<div class="pp-legend"><span><i class="pp-key is-${dir}"></i>${esc(ticker)}</span><span><i class="pp-key pp-key-spy"></i>S&amp;P 500 (SPY)</span><span class="pp-legend-note">% change since ${esc(dayLabel(pts[0].date))}</span></div>` : "") +
      `<p class="pp-hint">Hover to see any day · drag across the chart to measure a stretch</p>`;
    const hit = box.querySelector(".pp-hit");
    const idx = (e) => {
      const r = hit.getBoundingClientRect();
      const fx = (e.clientX - r.left) / r.width;
      return Math.max(0, Math.min(pts.length - 1, Math.round(fx * (pts.length - 1))));
    };
    hit.addEventListener("pointermove", (e) => {
      const i = idx(e);
      if (i === state.hover) return;
      state.hover = i;
      drawMarks();
      headline();
    });
    hit.addEventListener("pointerdown", (e) => {
      state.anchor = idx(e);
      state.hover = state.anchor;
      hit.setPointerCapture?.(e.pointerId);
      drawMarks();
      headline();
    });
    const end = () => {
      if (state.anchor != null && state.anchor === state.hover) state.anchor = null; // a tap, not a drag
    };
    hit.addEventListener("pointerup", end);
    hit.addEventListener("pointerleave", (e) => {
      if (e.pointerType === "mouse" && e.buttons === 0) {
        state.hover = state.anchor = null;
        drawMarks();
        headline();
      }
    });
  }

  function drawMarks() {
    const g = el.querySelector(".pp-marks");
    if (g && state.geo) g.innerHTML = marksSvg();
  }

  function marksSvg() {
    const { pts, vals, spyVals, base, x, y, pad, ph, dir } = state.geo;
    let marks = "";
    if (state.anchor != null && state.hover != null && state.anchor !== state.hover) {
      const a = Math.min(state.anchor, state.hover);
      const b = Math.max(state.anchor, state.hover);
      const up = pts[b].close >= pts[a].close;
      marks += `<rect class="pp-band is-${up ? "up" : "down"}" x="${x(a).toFixed(1)}" y="${pad.t}" width="${(x(b) - x(a)).toFixed(1)}" height="${ph}"/>` +
        `<line class="pp-cross" x1="${x(a).toFixed(1)}" x2="${x(a).toFixed(1)}" y1="${pad.t}" y2="${pad.t + ph}"/>` +
        `<circle class="pp-dot is-${up ? "up" : "down"}" cx="${x(a).toFixed(1)}" cy="${y(vals[a]).toFixed(1)}" r="4.5"/>`;
    }
    if (state.hover != null) {
      const i = state.hover;
      marks += `<line class="pp-cross" x1="${x(i).toFixed(1)}" x2="${x(i).toFixed(1)}" y1="${pad.t}" y2="${pad.t + ph}"/>`;
      if (spyVals[i] != null) marks += `<circle class="pp-dot pp-dot-spy" cx="${x(i).toFixed(1)}" cy="${y(spyVals[i]).toFixed(1)}" r="4"/>`;
      marks += `<circle class="pp-dot is-${pts[i].close >= base ? "up" : "down"}" cx="${x(i).toFixed(1)}" cy="${y(vals[i]).toFixed(1)}" r="5"/>`;
    } else {
      const i = pts.length - 1;
      marks += `<circle class="pp-dot is-${dir}" cx="${x(i).toFixed(1)}" cy="${y(vals[i]).toFixed(1)}" r="4"/>`;
    }
    return marks;
  }
}
