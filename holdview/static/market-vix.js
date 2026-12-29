const SOURCE =
  "https://www.cboe.com/tradable-products/vix/vix-historical-data/";
const finite = (value) => typeof value === "number" && Number.isFinite(value);
const dateLabel = (value) =>
  /^\d{4}-\d{2}-\d{2}$/.test(value || "")
    ? new Date(value + "T12:00:00").toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
      })
    : "Date unavailable";
const signed = (value) =>
  (value > 0 ? "+" : value < 0 ? "−" : "") + Math.abs(value).toFixed(2);
const explanation =
  "Expected S&P 500 swings over the next 30 days. Higher means more uncertainty.";
function gaugePosition(value) {
  if (value <= 14) return Math.max(2, (value / 14) * 22);
  if (value <= 20) return 22 + ((value - 14) / 6) * 28;
  if (value <= 30) return 50 + ((value - 20) / 10) * 28;
  return Math.min(98, 78 + ((value - 30) / 15) * 22);
}
function vixZone(value) {
  if (value < 14) return { key: "low", label: "Low", detail: "Below 14 · unusually calm market" };
  if (value <= 20) return { key: "normal", label: "Normal", detail: "14–20 · typical market swings" };
  if (value <= 30) return { key: "elevated", label: "Elevated", detail: "20–30 · heightened caution" };
  return { key: "high", label: "High", detail: "Above 30 · high stress / big swings" };
}
function gauge(value, esc) {
  const zone = vixZone(value);
  const pos = gaugePosition(value).toFixed(1);
  const tipTitle = `VIX ${value.toFixed(2)} · ${zone.label}`;
  const tipBody = `${zone.detail}. Scale: Low (<14), Normal (14–20), Elevated (20–30), High (30+).`;
  const seg = (key, flex) =>
    `<span class="vix-seg is-${key}${zone.key === key ? " is-active" : ""}" style="flex:${flex}"></span>`;
  return (
    `<div class="outlook-vix-gauge" tabindex="0" data-badge-title="${esc(tipTitle)}" data-badge-body="${esc(tipBody)}" aria-label="${esc(tipTitle + " — " + zone.detail)}">` +
    `<div class="vix-gauge-head"><span>Volatility level</span><span class="vix-zone-pill is-${zone.key}">${esc(zone.label)}</span></div>` +
    `<div class="vix-gauge-track" aria-hidden="true">${seg("low", 22)}${seg("normal", 28)}${seg("elevated", 28)}${seg("high", 22)}<i class="vix-gauge-marker is-${zone.key}" style="left:${pos}%"></i></div>` +
    `<div class="vix-gauge-scale" aria-hidden="true"><span>Low</span><span style="left:22%">14</span><span style="left:50%">20</span><span style="left:78%">30</span><span>High</span></div>` +
    `</div>`
  );
}
function trend(points, esc) {
  const rows = (points || [])
    .filter((p) => finite(p.close) && p.close > 0)
    .slice(-30);
  if (rows.length < 2)
    return '<span class="outlook-vix-no-trend">Trend unavailable</span>';
  const values = rows.map((p) => p.close),
    low = Math.min(...values),
    high = Math.max(...values);
  const span = high - low;
  const xy = rows.map(
    (p, i) =>
      `${(3 + (i / (rows.length - 1)) * 134).toFixed(2)},${(span ? 27 - ((p.close - low) / span) * 22 : 16).toFixed(2)}`,
  );
  const last = xy.at(-1).split(",");
  const label = `VIX, ${rows.length} daily closes: ${dateLabel(rows[0].date)} to ${dateLabel(rows.at(-1).date)}. Range ${low.toFixed(2)} to ${high.toFixed(2)}.`;
  return `<figure class="outlook-vix-trend"><svg viewBox="0 0 140 32" role="img" tabindex="0" aria-label="${esc(label)}"><title>${esc(label)}</title><polyline points="${xy.join(" ")}"/><circle cx="${last[0]}" cy="${last[1]}" r="2"/></svg><figcaption>${rows.length} daily closes</figcaption></figure>`;
}
export function marketVix(data, esc) {
  const v = data?.vix || {},
    available = finite(v.value) && v.value > 0;
  const change =
    finite(v.change) && finite(v.change_pct)
      ? `<span class="outlook-vix-change" title="${esc("Change from previous available daily close: " + dateLabel(v.previous_date))}">${signed(v.change)} (${signed(v.change_pct)}%)</span>`
      : "";
  return `<div class="outlook-vix" role="group" aria-label="VIX volatility"><div class="outlook-vix-reading"><div><a href="#view=ticker&amp;ticker=%5EVIX&amp;tab=chart" data-ticker="^VIX" data-tab="chart" title="Open VIX chart">VIX</a>${available ? `<strong>${v.value.toFixed(2)}</strong>${change}` : '<span class="help">Daily close unavailable</span>'}</div>${available ? `<small>Daily close · <time datetime="${esc(v.as_of || "")}">${esc(dateLabel(v.as_of))}</time>${v.stale ? ` · <span class="outlook-vix-saved" title="${esc(v.error || "The latest expected daily close is not available yet.")}">${v.error ? "Saved close" : "Older close"}</span>` : ""} · <a href="${SOURCE}" target="_blank" rel="noopener">Cboe</a></small>` : ""}</div>${available ? gauge(v.value, esc) + trend(v.points, esc) : ""}<p>${explanation}</p></div>`;
}
