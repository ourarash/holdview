export async function renderScorecard(target, { api, esc, percent }) {
  const modal = (title, html) => {
    if (target.isConnected) target.innerHTML = html;
  };
  const r = await api("/api/scorecard");
  modal(
    "Decision scorecard",
    `<details class="scorecard-methodology"><summary>Methodology ⓘ</summary><p class="help">` +
      `${r.assumptions.map(esc).join("<br>")}` +
      `</p></details>` +
      "".concat(
        r.records
          .map(
            (row) =>
              `<h3>` +
              `${esc(row.ticker)}` +
              ` · ` +
              `${esc(row.action || "")}` +
              ` · ` +
              `${esc(row.date || "")}` +
              `</h3><p class="help">` +
              `${esc(row.status)}` +
              `</p><div class="table-wrap"><table><thead><tr><th>Horizon</th><th>Security total` +
              ` return</th><th>SPY total return</th><th>vs doing nothing</th><th>` +
              `${["sell", "trim"].includes(row.action) ? "Cash proceeds vs SPY" : "Investment vs SPY"}` +
              `</th><th>Reinvest in SPY vs keep shares</th><th>Status / units</th></tr></thead><tbody>` +
              "".concat(
                row.horizons
                  .map(
                    (h) =>
                      `<tr><td>` +
                      "".concat(h.months) +
                      ` months</td><td>` +
                      "".concat(percent(h.ticker_return_pct)) +
                      `</td><td>` +
                      "".concat(percent(h.spy_return_pct)) +
                      `</td><td>` +
                      "".concat(
                        h.vs_doing_nothing == null ? "Unavailable" : Number(h.vs_doing_nothing).toFixed(2),
                      ) +
                      `</td><td>` +
                      "".concat(h.vs_spy == null ? "Unavailable" : Number(h.vs_spy).toFixed(2)) +
                      `</td><td>` +
                      "".concat(
                        h.reinvest_spy_vs_holding == null
                          ? "—"
                          : Number(h.reinvest_spy_vs_holding).toFixed(2),
                      ) +
                      `</td><td>` +
                      "".concat(esc(h.status)) +
                      `</td></tr>`,
                  )
                  .join(""),
              ) +
              `</tbody></table></div>`,
          )
          .join("") || "<p>No eligible decisions yet.</p>",
      ),
  );
}
