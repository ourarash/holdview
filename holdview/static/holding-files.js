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
                : f.role === "capture_archive"
                  ? `<div class="button-row"><a class="pill-btn" href="/api/research/original?path=${encodeURIComponent(f.path)}" target="_blank" rel="noopener">Open in tab</a>` +
                    `${f.capture_context ? button("Extracted text", "file", `data-path="${esc(f.capture_context)}"`) : ""}</div>`
                  : f.role === "capture" && f.capture_archive
                    ? button("Original .mhtml", "file", `data-path="${esc(f.capture_archive)}"`)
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
    `</h2><div class="button-row">` +
    `${button("Collect Merrill research…", "fast-collect-merrill", `data-symbol="${esc(ticker)}"`, true)}` +
    `${button("Upload .mhtml / .html", "upload-web", `data-symbol="${esc(ticker)}"`)}` +
    `${button("Upload PDFs", "upload-pdf", `data-symbol="${esc(ticker)}"`)}` +
    `${button("Manage all research", "research-sources")}` +
    `</div></div><p class="help">PDF reports, .mhtml web captures, briefs, and reviews linked to ` +
    `${esc(ticker)}. Unassigned files stay in Research → Sources &amp; files until you assign their tickers.</p>` +
    `${current.length ? table(current) : '<p class="muted">No current documents assigned yet.</p>'}` +
    `${older.length ? `<details><summary>Older (${older.length})</summary>${table(older)}</details>` : ""}` +
    `</section>`
  );
}
