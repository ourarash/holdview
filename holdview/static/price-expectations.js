// "What is this price assuming?": the sales growth that would justify today's price, calculated by the server.

const pct = (value) => `${Number(value).toFixed(Math.abs(value) >= 10 ? 0 : 1)}%`;
const growth = (value) =>
  value == null ? "No growth rate works" : value === "over_50" ? "Over 50%" : value <= -50 ? "Shrinking" : pct(value);
const big = (value) => {
  const n = Math.abs(Number(value));
  const sign = value < 0 ? "−" : "";
  return n >= 1e12 ? `${sign}$${(n / 1e12).toFixed(2)}T` : n >= 1e9 ? `${sign}$${(n / 1e9).toFixed(1)}B` : `${sign}$${(n / 1e6).toFixed(0)}M`;
};

// Bars are the growth this price needs; the lines are what the company has actually done.
function diagram(x, { esc }) {
  const rate = x.central_return;
  const needs = x.rows.map((r) => r.growth_needed_pct[rate]);
  const past = x.past_growth_pct;
  const quarter = x.latest_quarter_growth_pct;
  const top = Math.max(10, ...needs.map((v) => (v === "over_50" ? 50 : (v ?? 0))), past ?? 0) * 1.08;
  // A latest quarter far beyond everything else would flatten the bars, so it is named in the key instead.
  const marks = [["past", past], ["quarter", quarter]].filter(([, v]) => v != null && v >= 0 && v <= top);
  const shown = (key) => marks.some(([k]) => k === key);
  const lines = marks
    .map(([key, v]) => `<i class="pe-line is-${key}" style="left:${((v / top) * 100).toFixed(2)}%"></i>`)
    .join("");
  const kept = (v) =>
    v < 0 ? `spends $${Math.abs(v).toFixed(2)} more than it brings in per $100 of sales` : `keeps $${v.toFixed(2)} per $100 of sales`;
  const row = (r, n) => {
    const need = needs[n];
    const label = r.label.replace(/^Cash flow stays/, "Stays");
    const value = typeof need === "number" && need <= 0 ? "None" : need == null ? "Not possible" : growth(need);
    const width = need === "over_50" ? 100 : Math.max(0, ((need ?? 0) / top) * 100);
    const hint = `${label}: growth needed ${value}${past == null ? "" : `, past growth ${pct(past)} a year`}`;
    return (
      `<div class="pe-row" title="${esc(hint)}">` +
      `<span class="pe-label">${esc(label)}<small>${esc(kept(r.cash_per_100_sales))}</small></span>` +
      `<span class="pe-track" aria-hidden="true"><b style="width:${width.toFixed(2)}%"></b>${lines}</span>` +
      `<span class="pe-value">${esc(value)}</span></div>`
    );
  };
  const key = (name, text) => `<span><i class="pe-key is-${name}" aria-hidden="true"></i>${esc(text)}</span>`;
  const off = (name) => (shown(name) ? "" : " (not drawn)");
  return (
    `<figure class="pe-chart"><figcaption>Sales growth needed each year for a ${esc(rate)} return, if cash flow…</figcaption>` +
    `${x.rows.map(row).join("")}<div class="pe-legend">${key("need", "Growth needed")}` +
    `${past == null ? "" : key("past", `Actual, past ${x.past_years} years: ${pct(past)} a year${off("past")}`)}` +
    `${quarter == null ? "" : key("quarter", `Actual, latest quarter: ${pct(quarter)}${off("quarter")}`)}</div></figure>`
  );
}

export function priceExpectationsCard(x, { esc, button }) {
  if (!x) return "";
  const head =
    `<section class="price-expectations" aria-labelledby="priceExpectationsTitle">` +
    `<h3 id="priceExpectationsTitle">What is this price assuming?</h3>`;
  if (x.needs_refresh)
    return (
      `${head}<p class="help">${esc(x.reason)}</p>` +
      `<div class="button-row">${button("Load cash flow", "refresh-ticker-fundamentals", `data-symbol="${esc(x.ticker)}"`)}</div></section>`
    );
  if (!x.available) return `${head}<p class="help">Can’t calculate this for ${esc(x.ticker)}. ${esc(x.reason)}</p></section>`;
  const rates = Object.keys(x.rows[0].growth_needed_pct);
  const i = x.inputs;
  const row = (r) =>
    `<tr><th scope="row">${esc(r.label.replace(/^Cash flow stays/, "Stays"))}</th>` +
    `<td>${r.cash_per_100_sales < 0 ? "−" : ""}$${Math.abs(r.cash_per_100_sales).toFixed(2)}</td>` +
    `${rates.map((k) => `<td>${esc(growth(r.growth_needed_pct[k]))}</td>`).join("")}</tr>`;
  return (
    `${head}${x.summary ? `<p class="price-expectations-lead"><strong>${esc(x.summary.title)}</strong></p><p>${esc(x.summary.text)}</p>` +
      `<p><strong>What to watch:</strong> ${esc(x.summary.watch)}</p>` : ""}` +
    `${diagram(x, { esc })}` +
    `<details><summary>See all the numbers</summary>` +
    `<div class="table-wrap"><table><caption>Sales growth needed each year for ${x.years} years, by the yearly return you want</caption>` +
    `<thead><tr><th scope="col">If cash flow…</th><th scope="col">Cash kept per $100 of sales</th>` +
    `${rates.map((r) => `<th scope="col">${esc(r)} return</th>`).join("")}</tr></thead>` +
    `<tbody>${x.rows.map(row).join("")}</tbody></table></div></details>` +
    `<details><summary>How this is calculated</summary><ul>` +
    `<li>Uses a share price of $${Number(x.price).toFixed(2)}${x.price_date ? ` from ${esc(x.price_date)}` : ""}. That values all shares at ${big(i.market_value)}.</li>` +
    `<li>Adds ${big(i.debt)} of debt, then subtracts ${big(i.cash)} of cash and ${big(i.investments)} of investments, as of ${esc(i.balance_date)}.</li>` +
    `<li>In the 12 months to ${esc(i.period_end)}, the business had ${big(i.sales)} of sales, brought in ${big(i.operating_cash_flow)} of cash and spent ${big(i.capital_spending)} on equipment and buildings.</li>` +
    `<li>Assumes ${x.years} years of steady growth, then ${pct(x.later_growth_pct)} a year.</li>` +
    `<li>Pay given in company stock is not subtracted${i.stock_pay ? ` (${big(i.stock_pay)} in the last 12 months)` : ""}. Counting it would raise the growth needed.</li>` +
    `${x.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul></details>` +
    `<p class="help">Not a forecast or a price target. Company figures come from SEC filings.</p></section>`
  );
}
