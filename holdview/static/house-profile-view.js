// A House member's profile from public filings: trades by year, sectors, holdings estimated from the
// annual report, and how stocks did after each report was filed. Charts are plain HTML so text stays
// sharp at any width; every mark has a hover tip ([data-tip]) and every chart has a table view.

import { listCardSkeleton } from "./skeletons.js";

export const money = (v) => {
  const n = Math.abs(Number(v) || 0);
  if (n >= 1e9) return `$${(n / 1e9).toFixed(1)}B`;
  if (n >= 1e6) return `$${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, "")}M`;
  if (n >= 1e3) return `$${Math.round(n / 1e3)}K`;
  return `$${Math.round(n)}`;
};
const pct = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(Math.round(v * 100))}%`;
const day = (d) => new Date(`${d}T12:00:00`);
export const fullDate = (d) => (d ? day(d).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "");
const monthYear = (d) => (d ? day(d).toLocaleDateString(undefined, { month: "short", year: "numeric" }) : "");

// Round axis ticks (1, 2, 5 × 10^n) covering 0..max.
function ticks(max, count = 4) {
  if (!max) return [0];
  const raw = max / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const out = [];
  for (let v = 0; v <= max + step * 0.001; v += step) out.push(v);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}

export function table(caption, head, rows, esc) {
  return (
    `<details class="hp-table"><summary>Show as table</summary><table><caption class="sr-only">${esc(caption)}</caption>` +
    `<thead><tr>${head.map((h) => `<th scope="col">${esc(h)}</th>`).join("")}</tr></thead><tbody>` +
    rows.map((r) => `<tr>${r.map((c) => `<td>${esc(c)}</td>`).join("")}</tr>`).join("") +
    `</tbody></table></details>`
  );
}

function legend() {
  return `<div class="hp-legend" aria-hidden="true"><span><i class="hp-key buy"></i>Bought</span><span><i class="hp-key sell"></i>Sold</span></div>`;
}

function yearChart(p, esc) {
  const years = p.years.filter((y) => y.buy || y.sell || y.reports);
  if (!years.length) return `<p class="help">No readable trades yet.</p>`;
  const axis = ticks(Math.max(...years.map((y) => Math.max(y.buy, y.sell))));
  const top = axis[axis.length - 1] || 1;
  const h = (v) => `${Math.max(v ? 1.5 : 0, (v / top) * 100).toFixed(2)}%`;
  const cols = years
    .map((y) => {
      const tip =
        `${y.year}: bought about ${money(y.buy)} (${y.buys} trade${y.buys === 1 ? "" : "s"}), ` +
        `sold about ${money(y.sell)} (${y.sells} trade${y.sells === 1 ? "" : "s"})` +
        (y.unreadable ? ` · ${y.unreadable} paper report${y.unreadable === 1 ? "" : "s"} not counted` : "");
      return (
        `<div class="hp-col" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}">` +
        `<div class="hp-pair"><i class="buy" style="height:${h(y.buy)}"></i><i class="sell" style="height:${h(y.sell)}"></i></div>` +
        `<span class="hp-x">${y.unreadable ? `<b class="hp-flag" aria-hidden="true">!</b>` : ""}${esc(String(y.year).slice(2))}</span></div>`
      );
    })
    .join("");
  const grid = axis
    .map((v) => `<div class="hp-gridline" style="bottom:${((v / top) * 100).toFixed(2)}%"><span>${v ? money(v) : "0"}</span></div>`)
    .join("");
  return (
    `<div class="hp-chart-head"><h4>Estimated trades by year</h4>${legend()}</div>` +
    `<div class="hp-bars" role="group" aria-label="Estimated dollars bought and sold each year">` +
    `<div class="hp-plot">${grid}<div class="hp-cols">${cols}</div></div></div>` +
    `<p class="help hp-note">Each trade is reported as a range, so a year’s total adds up the middle of each range.` +
    `${p.progress.unreadable ? ` <b class="hp-flag" aria-hidden="true">!</b> marks years with paper reports that can’t be read, so those years are undercounted.` : ""}</p>` +
    table(
      "Estimated trades by year",
      ["Year", "Bought (est.)", "Buys", "Sold (est.)", "Sells", "Paper reports not counted"],
      years.map((y) => [y.year, money(y.buy), y.buys, money(y.sell), y.sells, y.unreadable || ""]),
      esc,
    )
  );
}

function sectorChart(p, esc) {
  const known = p.sectors.filter((s) => s.sector !== "Unclassified");
  if (!known.length) return "";
  const max = Math.max(...p.sectors.map((s) => s.estimate)) || 1;
  const total = p.sectors.reduce((a, s) => a + s.estimate, 0) || 1;
  const rows = p.sectors.slice(0, 8);
  return (
    `<div class="hp-chart-head"><h4>What they trade</h4></div>` +
    `<ul class="hp-hbars" aria-label="Estimated dollars traded by sector">` +
    rows
      .map((s) => {
        const tip = `${s.sector}: about ${money(s.estimate)} across ${s.trades} trade${s.trades === 1 ? "" : "s"} (${Math.round((s.estimate / total) * 100)}% of the total)`;
        return (
          `<li data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}"><span class="hp-hlabel">${esc(s.sector === "Unclassified" ? "Sector unknown" : s.sector)}</span>` +
          `<span class="hp-htrack"><i style="width:${((s.estimate / max) * 100).toFixed(2)}%"></i></span>` +
          `<span class="hp-hvalue">${Math.round((s.estimate / total) * 100)}%</span></li>`
        );
      })
      .join("") +
    `</ul>` +
    table("Estimated dollars by sector", ["Sector", "Estimated", "Trades"], p.sectors.map((s) => [s.sector, money(s.estimate), s.trades]), esc)
  );
}

function overview(p, esc) {
  const t = p.totals;
  const tiles = [
    [money(t.buy + t.sell), "traded (estimated)"],
    [String(t.trades), `trades in ${p.progress.reports} reports`],
    [monthYear(t.first), "first trade reported"],
    [fullDate(t.last), "latest trade"],
  ];
  return (
    `<div class="hp-tiles">${tiles.map(([v, l]) => `<div><strong>${esc(v)}</strong><span>${esc(l)}</span></div>`).join("")}</div>` +
    `<section class="hp-section">${yearChart(p, esc)}</section>` +
    (sectorChart(p, esc) ? `<section class="hp-section">${sectorChart(p, esc)}</section>` : "")
  );
}

// Holdings: value ranges on a log scale ($1K to $50M), so a $5M–$25M stake and a $1K–$15K one both show.
const LOG_MIN = 3; // $1K
const LOG_MAX = Math.log10(5e7);
const at = (v) => `${(((Math.log10(Math.max(v, 1e3)) - LOG_MIN) / (LOG_MAX - LOG_MIN)) * 100).toFixed(2)}%`;
const STATUS = {
  "as reported": ["", ""],
  "added since": ["↑", "Added since"],
  "bought since": ["＋", "New since"],
  "trimmed since": ["↓", "Trimmed since"],
  "sold since": ["×", "Sold since"],
};

const valueLabel = (a) =>
  a.low != null ? (a.high ? `${money(a.low)}–${money(a.high)}` : `over ${money(a.low)}`) : a.value === "Bought since" ? `~${money(a.estimate)}` : a.value;

function holdingRow(a, esc) {
  const [icon, word] = STATUS[a.status] || ["", ""];
  const moves = (a.since || []).map((m) => `${m.type === "buy" ? "bought" : m.type === "sell" ? "sold" : "sold part"} ${m.amount} on ${fullDate(m.traded)}`);
  const tip = `${a.ticker || a.asset}: ${a.value === "Bought since" ? `bought since the annual report, about ${money(a.estimate)}` : `${a.value} at the end of the year`}` +
    (moves.length ? ` · since then: ${moves.join("; ")}` : "");
  const bar =
    a.low != null
      ? `<i class="hp-range" style="left:${at(a.low)};width:calc(${at(a.high || a.low * 2)} - ${at(a.low)})"></i>`
      : a.estimate
        ? `<i class="hp-dot" style="left:${at(a.estimate)}"></i>`
        : "";
  return (
    `<li class="hp-holding${a.status === "sold since" ? " gone" : ""}" data-tip="${esc(tip)}" tabindex="0" aria-label="${esc(tip)}">` +
    `<span class="hp-hname">${a.ticker ? `<button class="ticker-pill house-ticker" data-ticker="${esc(a.ticker)}" title="Open ${esc(a.ticker)}">${esc(a.ticker)}</button>` : ""}` +
    `<span class="hp-asset">${esc(a.asset)}${a.asset_code === "OP" ? " <em>options</em>" : ""}</span>` +
    `${word ? `<span class="hp-status" data-status="${esc(a.status)}"><span aria-hidden="true">${icon}</span> ${esc(word)}</span>` : ""}` +
    `${a.yours ? `<span class="hp-yours">You own</span>` : ""}</span>` +
    `<span class="hp-rtrack">${bar}</span><span class="hp-hvalue">${esc(valueLabel(a))}</span></li>`
  );
}

// Pie of likely holdings now: the six largest stocks, the rest of their stocks, and everything that isn't a stock.
// Each holding counts at the middle of its reported range, since exact values aren't disclosed.
const PIE_SLOTS = 6;
function portfolioPie(h, esc) {
  const byTicker = new Map();
  let nonStock = 0;
  let nonStockCount = 0;
  for (const a of h.assets) {
    if (a.status === "sold since" || !a.estimate) continue;
    if (!a.ticker) {
      nonStock += a.estimate;
      nonStockCount += 1;
      continue;
    }
    const e = byTicker.get(a.ticker) || { name: a.ticker, asset: a.asset, value: 0 };
    e.value += a.estimate;
    byTicker.set(a.ticker, e);
  }
  const stocks = [...byTicker.values()].sort((x, y) => y.value - x.value || x.name.localeCompare(y.name));
  const top = stocks.slice(0, PIE_SLOTS).map((e, i) => ({ ...e, slot: `s${i + 1}`, label: e.name, ticker: e.name, detail: e.asset }));
  const rest = stocks.slice(PIE_SLOTS);
  const slices = [...top];
  if (rest.length)
    slices.push({ label: `${rest.length} other stock${rest.length === 1 ? "" : "s"}`, detail: rest.map((e) => e.name).join(", "), value: rest.reduce((t, e) => t + e.value, 0), slot: "rest" });
  if (nonStock)
    slices.push({ label: "Not stocks", detail: `${nonStockCount} other asset${nonStockCount === 1 ? "" : "s"}: real estate, businesses, bank accounts, bonds`, value: nonStock, slot: "s7" });
  return pieChart(slices, {
    title: "What they likely own now",
    whole: "of what they likely own",
    note: "Each holding counts at the middle of the range they reported, so stocks reported in the same range (for example $5M–$25M) get equal slices even if their real values differ.",
    caption: "Share of likely holdings",
  }, esc);
}

// A pie for one whole split into a few named parts. Slices: {label, ticker?, detail, value, slot}; slot is s1–s7 or
// "rest" (gray). Wedges are SVG with a surface gap; names, shares and values sit in HTML beside it.
export function pieChart(slices, { title, whole, note, caption }, esc) {
  const total = slices.reduce((t, e) => t + e.value, 0);
  if (!total || slices.length < 2) return "";
  let angle = 0;
  const point = (a) => `${(50 + 48 * Math.sin(a)).toFixed(3)} ${(50 - 48 * Math.cos(a)).toFixed(3)}`;
  const share = (v) => (v / total < 0.005 ? "<1%" : `${Math.round((v / total) * 100)}%`);
  const tipFor = (e) => `${e.label}${e.ticker && e.detail ? ` (${e.detail})` : ""}: about ${money(e.value)}, ${share(e.value)} ${whole}` + (!e.ticker && e.detail ? ` · ${e.detail}` : "");
  const wedges = slices.map((e) => {
    const sweep = (e.value / total) * 2 * Math.PI;
    const shape =
      sweep >= 2 * Math.PI - 1e-6
        ? `<circle cx="50" cy="50" r="48"`
        : `<path d="M50 50 L${point(angle)} A48 48 0 ${sweep > Math.PI ? 1 : 0} 1 ${point(angle + sweep)} Z"`;
    angle += sweep;
    return `${shape} class="hp-wedge ${e.slot}" data-tip="${esc(tipFor(e))}" tabindex="0" aria-label="${esc(tipFor(e))}"/>`;
  });
  const key = slices
    .map(
      (e) =>
        `<li><i class="hp-swatch ${e.slot}" aria-hidden="true"></i>` +
        `<span class="hp-pie-name">${e.ticker ? `<button class="ticker-pill house-ticker" data-ticker="${esc(e.ticker)}" title="Open ${esc(e.ticker)}">${esc(e.ticker)}</button>` : esc(e.label)}</span>` +
        `<span class="hp-pie-share">${share(e.value)}</span><span class="hp-pie-value">${money(e.value)}</span></li>`,
    )
    .join("");
  return (
    `<div class="hp-chart-head"><h4>${esc(title)}</h4><span class="help">about ${money(total)} in all${note ? " · estimated" : ""}</span></div>` +
    `<div class="hp-pie-wrap"><svg class="hp-pie" viewBox="0 0 100 100" role="group" aria-label="${esc(caption)}">${wedges.join("")}</svg>` +
    `<ul class="hp-pie-key">${key}</ul></div>` +
    (note ? `<p class="help hp-note">${esc(note)}</p>` : "") +
    table(caption, ["Holding", "Value", "Share", "Includes"], slices.map((e) => [e.label, money(e.value), share(e.value), e.detail || ""]), esc)
  );
}

function holdingsTab(p, esc) {
  const h = p.holdings;
  if (!h) return `<p class="help">No annual financial disclosure was found for this member in the House index.</p>`;
  if (!h.readable) return `<p class="help">Their latest annual report (filed ${esc(fullDate(h.filed))}) is a scanned paper filing that can’t be read. <a href="${esc(h.url)}" target="_blank" rel="noopener">View it ↗</a></p>`;
  const stocks = h.assets.filter((a) => a.ticker && ["ST", "OP", ""].includes(a.asset_code));
  const other = h.assets.filter((a) => !stocks.includes(a));
  const scale = [1e3, 1e4, 1e5, 1e6, 1e7].map((v) => `<span style="left:${at(v)}">${money(v)}</span>`).join("");
  return (
    `<div class="hp-explain">` +
    `<div class="hp-flow" aria-label="How this list is built">` +
    `<div><strong>Annual report</strong><span>What they owned on ${esc(fullDate(h.as_of))}<br>filed ${esc(fullDate(h.filed))}</span></div>` +
    `<span class="hp-arrow" aria-hidden="true">+</span>` +
    `<div><strong>Trades reported since</strong><span>buys and sales after ${esc(fullDate(h.as_of))}</span></div>` +
    `<span class="hp-arrow" aria-hidden="true">=</span>` +
    `<div class="hp-flow-out"><strong>Likely holdings now</strong><span>values are ranges they reported</span></div></div>` +
    `</div>` +
    (h.overlap.length
      ? `<p class="hp-overlap">You both own ${h.overlap.map((t) => `<strong>${esc(t)}</strong>`).join(", ")}.</p>`
      : `<p class="help">None of their stocks are in your portfolio.</p>`) +
    portfolioPie(h, esc) +
    `<div class="hp-chart-head"><h4>Stocks and options</h4><span class="help">bar = reported value range</span></div>` +
    `<div class="hp-scale" aria-hidden="true">${scale}</div>` +
    `<ul class="hp-holdings">${stocks.map((a) => holdingRow(a, esc)).join("")}</ul>` +
    (other.length
      ? `<details class="hp-other"><summary>Other assets (${other.length}): real estate, businesses, bank accounts, bonds</summary>` +
        `<ul class="hp-holdings">${other.map((a) => holdingRow(a, esc)).join("")}</ul></details>`
      : "") +
    table(
      "Likely holdings",
      ["Ticker", "Asset", "Reported value", "Owner", "Since the annual report"],
      h.assets.map((a) => [a.ticker || "", a.asset, a.value, a.owner, (STATUS[a.status] || ["", "As reported"])[1] || "As reported"]),
      esc,
    ) +
    `<p class="help hp-note">From the annual financial disclosure for ${esc(h.year)} (<a href="${esc(h.url)}" target="_blank" rel="noopener">PDF ↗</a>), ` +
    `updated with trades reported since. Share counts aren’t disclosed, so values are the ranges they reported, not current prices.</p>`
  );
}

function returnsTab(p, esc) {
  const r = p.returns;
  if (!r.points.length) return `<p class="help">No stock trades from the last five years to measure yet.</p>`;
  const clamp = (v) => Math.max(-1, Math.min(1, v));
  const x = (v) => `${(((clamp(v) + 1) / 2) * 100).toFixed(2)}%`;
  const row = (side, label) => {
    const pts = r.points.filter((pt) => pt.type === side);
    return (
      `<div class="hp-strip"><span class="hp-strip-label">${label}</span><div class="hp-strip-track">` +
      `<i class="hp-zero" style="left:50%"></i>` +
      pts
        .map((pt) => {
          const tip =
            `${pt.ticker} ${side === "buy" ? "bought" : "sold"} · report filed ${fullDate(pt.filed)}: stock ${pct(pt.stock)}, ` +
            `S&P 500 ${pct(pt.market)} since → ${side === "buy" ? "following the buy" : "following the sale"} ${pt.edge >= 0 ? "beat" : "trailed"} the market by ${pct(Math.abs(pt.edge)).replace(/^[+−]/, "")}`;
          return `<button class="hp-pt ${side}${Math.abs(pt.edge) > 1 ? " off" : ""}" style="left:${x(pt.edge)}" data-tip="${esc(tip)}" aria-label="${esc(tip)}" data-ticker="${esc(pt.ticker)}"></button>`;
        })
        .join("") +
      `</div></div>`
    );
  };
  const s = r.summary;
  const line = (side, n) =>
    n.count
      ? `<li><i class="hp-key ${side}"></i><span><strong>${n.beat} of ${n.count}</strong> ${side === "buy" ? "buys: the stock beat the S&P 500 after the report was filed" : "sales: the stock did worse than the S&P 500 after the report was filed"}` +
        ` · typical result of copying: ${pct(n.median_edge)} vs the S&amp;P 500</span></li>`
      : "";
  return (
    `<p class="hp-lead">If you had copied each trade the day its report became public, did it pay off against simply holding the S&P 500?</p>` +
    `<ul class="hp-summary">${line("buy", s.buy)}${line("sell", s.sell)}</ul>` +
    `<div class="hp-chart-head"><h4>Each trade since its report was filed</h4>${legend()}</div>` +
    `<div class="hp-stripchart" role="group" aria-label="How each trade did against the S&P 500">` +
    `<div class="hp-strip-axis" aria-hidden="true"><span style="left:0">−100%</span><span style="left:25%">−50%</span><span style="left:50%">S&amp;P 500</span><span style="left:75%">+50%</span><span style="left:100%">+100%</span></div>` +
    row("buy", "Buys") +
    row("sell", "Sales") +
    `<div class="hp-strip-ends" aria-hidden="true"><span>← copying lost to the market</span><span>copying beat the market →</span></div></div>` +
    `<p class="help hp-note">Measured from the filing date, not the trade date, because that’s the first day anyone could act. ` +
    `Dots past ±100% sit at the edge. Prices from Yahoo Finance through ${esc(fullDate(r.as_of))}; trades before ${esc(fullDate(r.from))} aren’t measured.</p>` +
    table(
      "Each trade against the S&P 500",
      ["Ticker", "Side", "Report filed", "Stock since", "S&P 500 since", "Copying vs market"],
      r.points.map((pt) => [pt.ticker, pt.type === "buy" ? "Bought" : "Sold", fullDate(pt.filed), pct(pt.stock), pct(pt.market), pct(pt.edge)]),
      esc,
    )
  );
}

export const PROFILE_TABS = [
  ["overview", "Overview"],
  ["holdings", "Holdings"],
  ["returns", "Copying returns"],
  ["reports", "Reports"],
];

export function houseProfileHtml(profile, tab, esc) {
  if (!profile) return listCardSkeleton({ statusText: "Loading their history…", rows: 4, cls: "hp-loading" });
  if (profile.error) return `<p class="help">Couldn’t build this profile: ${esc(profile.error)}</p>`;
  const prog = profile.progress;
  const busy = !profile.done
    ? `<div class="hp-progress"><span>Reading their reports from the House Clerk… ${prog.read} of ${prog.reports}</span>` +
      `<progress max="${prog.reports}" value="${prog.read}"></progress></div>`
    : "";
  const body = tab === "holdings" ? holdingsTab(profile, esc) : tab === "returns" ? returnsTab(profile, esc) : overview(profile, esc);
  return busy + body;
}
