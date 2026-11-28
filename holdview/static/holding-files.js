import { freshnessBadge } from "./file-freshness.js";

export function holdingFiles({ files, ticker, esc, button }) {
  const rows = files.filter((f) => f.tickers?.includes(ticker) && f.group !== "data");
  const table = (items) =>
    `<div class="table-wrap"><table><thead><tr><th>Document</th><th>Saved / report` +
    ` date</th><th>Freshness</th><th></th></tr></thead><tbody>` +
    "".concat(
      items
        .map(
          (f) =>
            `<tr><td><button class="ticker-link" data-file="` +
            "".concat(esc(f.path)) +
            `" title="` +
            "".concat(esc(f.path)) +
            `">` +
            "".concat(esc(f.title)) +
            `</button><small class="asset-label">` +
            "".concat(esc(f.type.toUpperCase())) +
            `</small></td><td>` +
            "".concat(esc(f.sort_date?.slice(0, 10) || "Unavailable")) +
            `</td><td>` +
            "".concat(freshnessBadge(f, esc) || '<span class="muted">No update flag</span>') +
            `</td><td>` +
            "".concat(
              f.role === "pdf"
                ? button("Report details", "report-details", `data-path="${esc(f.path)}"`)
                : "",
            ) +
            `</td></tr>`,
        )
        .join(""),
    ) +
    `</tbody></table></div>`;
  const current = rows.filter((f) => !f.older),
    older = rows.filter((f) => f.older);
  return (
    `<section class="card"><div class="card-header"><h2>Files for ` +
    `${esc(ticker)}` +
    `</h2><button class="pill-btn" data-action="research-sources">Manage research` +
    ` PDFs</button></div><p class="help">Company assignments come from saved document details.` +
    ` Unassigned PDFs stay in Research → Sources & PDFs until you assign their tickers.</p>` +
    `${current.length ? table(current) : '<p class="muted">No current documents assigned yet.</p>'}` +
    `${older.length ? `<details><summary>Older (${older.length})</summary>${table(older)}</details>` : ""}` +
    `</section>`
  );
}
