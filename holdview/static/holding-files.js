import { freshnessBadge } from "./file-freshness.js";

const MONTH = { month: "short", day: "numeric", year: "numeric" };
// "2026-12-12" or a capture timestamp -> "Dec 12, 2026"; the full time stays in the tooltip.
function shown(value) {
  if (!value) return "";
  const day = new Date(value.length === 10 ? value + "T12:00:00" : value);
  if (Number.isNaN(day.getTime())) return value.slice(0, 10);
  // Saved pages carry the time they were saved, which tells two from the same day apart.
  return value.length > 10
    ? day.toLocaleString(undefined, { ...MONTH, hour: "numeric", minute: "2-digit" })
    : day.toLocaleDateString(undefined, MONTH);
}
// A readable name from the saved file: "2026-12-12 - CFRA - Stock Report.pdf" -> "CFRA Stock Report",
// "AAPL · Merrill Stock Story · Extracted text · Dec 11, 6:47 AM" -> "Merrill Stock Story".
function readable(f, ticker) {
  if (f.role === "capture" || f.role === "capture_archive") {
    const parts = String(f.title || "").split(" · ").filter((p) => p && p !== ticker);
    const kept = parts.filter((p) => !/^(Extracted text|Original page)$/i.test(p) && !/^[A-Z][a-z]{2} \d{1,2}, \d{1,2}:\d{2}/.test(p));
    return kept.join(" · ") || "Saved web page";
  }
  // A report's recorded publisher and series name it best ("CFRA Stock Report"), whatever the file is called.
  if (f.role === "pdf" && f.provider && f.report_type) return `${f.provider} ${f.report_type}`;
  const base = String(f.title || f.name || f.path).replace(/\.(pdf|md|txt|csv)$/i, "");
  return base.replace(/^\d{4}-\d{2}-\d{2}\s*-\s*/, "").replace(/\s+-\s+/g, " ") || base;
}
function kind(f) {
  if (f.role === "pdf" || f.type === "pdf") return "Report · PDF";
  if (f.role === "capture" || f.role === "capture_archive") return "Saved page · MHTML";
  if (String(f.path).startsWith("briefs/")) return "Brief";
  if (String(f.path).startsWith("reviews/")) return "Review";
  return (f.type || "File").toUpperCase();
}
function dateCell(f, archive) {
  if (!f.sort_date) return "Unavailable";
  if (archive) return `<span class="muted">Saved</span> ${shown(f.sort_date)}`;
  if (f.role !== "pdf") return shown(f.sort_date);
  const added = f.added && f.added.slice(0, 10) !== f.sort_date.slice(0, 10) ? `<small>added ${shown(f.added.slice(0, 10))}</small>` : "";
  return `<span class="muted">Published</span> ${shown(f.sort_date)}${added}`;
}
const removable = (f) => String(f.path).startsWith("research/") && ["pdf", "capture", "capture_archive"].includes(f.role);

// What the Freshness column's labels mean; shown on the column's ⓘ.
const FRESHNESS_HELP =
  "Whether this is still the version to rely on. " +
  "Current: the newest one Holdview has. " +
  "Older / Older copy: a newer report or saved page of the same kind replaced it. " +
  "6m old, 12m old: the report itself is that old. " +
  "Inputs changed: a brief or review was written before your holdings or data changed. " +
  "Date unknown: no date was found, so its age can't be judged. " +
  "Hover a label in a row for its own reason.";
const COLUMNS = [
  ["name", "Document"],
  ["kind", "Type"],
  ["date", "Date"],
  ["freshness", "Freshness"],
];
const value = {
  name: (r) => r.label.toLowerCase(),
  kind: (r) => r.kind,
  date: (r) => r.file.sort_date || "",
  freshness: (r) => (r.older ? 1 : 0) + (r.file.freshness_label || ""),
};

export function holdingFiles({ files, ticker, esc, button, sort = "date", direction = "desc" }) {
  const all = files.filter((f) => f.tickers?.includes(ticker) && f.group !== "data");
  // A saved page is stored as its original and its extracted text; show it once, with both.
  const paired = new Set(all.filter((f) => f.role === "capture" && f.capture_archive).map((f) => f.capture_archive));
  const rows = all
    .filter((f) => !(f.role === "capture_archive" && paired.has(f.path)))
    .map((f) => ({ file: f, label: readable(f, ticker), kind: kind(f), older: Boolean(f.older) }));
  // Saving the same page again makes the earlier copies older versions, as a newer report does for a PDF.
  const latestPage = {};
  for (const r of rows.filter((r) => r.kind.startsWith("Saved page")))
    if (!latestPage[r.label] || (r.file.sort_date || "") > (latestPage[r.label].file.sort_date || "")) latestPage[r.label] = r;
  for (const r of rows) if (r.kind.startsWith("Saved page") && latestPage[r.label] !== r) r.older = true;
  const key = value[sort] ? sort : "date";
  const order = (a, b) => {
    const x = value[key](a), y = value[key](b);
    return (x < y ? -1 : x > y ? 1 : 0) * (direction === "asc" ? 1 : -1) || a.label.localeCompare(b.label);
  };
  const head = ([k, label]) => {
    const active = k === key;
    return `<th${active ? ` aria-sort="${direction === "asc" ? "ascending" : "descending"}"` : ""}>` +
      `<button type="button" class="th-sort" data-files-sort="${k}">${label}` +
      `<span class="th-arrow" aria-hidden="true">${active ? (direction === "asc" ? "↑" : "↓") : ""}</span></button>` +
      (k === "freshness" ? `<span class="files-info" tabindex="0" role="note" aria-label="${esc(FRESHNESS_HELP)}" title="${esc(FRESHNESS_HELP)}">i</span>` : "") +
      `</th>`;
  };
  const actions = (f) => {
    const out = [];
    // Only needed when Holdview read a report's stock, date or publisher wrong.
    if (f.role === "pdf")
      out.push(`<button type="button" class="file-edit" data-action="report-details" data-path="${esc(f.path)}"` +
        ` aria-label="Correct details for ${esc(readable(f, ticker))}" title="Correct the stock, date or publisher if Holdview read them wrong">` +
        `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg></button>`);
    // A small × opens a confirm dropdown under it; nothing is removed until its Remove button.
    if (removable(f))
      out.push(
        `<details class="file-remove" data-path="${esc(f.path)}"><summary aria-label="Remove ${esc(readable(f, ticker))}" title="Remove">` +
        `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></summary>` +
        `<div class="file-remove-menu" role="group" aria-label="Confirm removal"><p><strong>Remove ${esc(readable(f, ticker))}?</strong></p>` +
        `<p class="file-remove-note">It moves to the Removed folder in your workspace. You can undo.</p><p class="file-remove-cited" hidden></p>` +
        `<div class="file-remove-buttons"><button type="button" class="pill-btn" data-action="research-remove-cancel">Cancel</button>` +
        `<button type="button" class="primary-pill" data-action="research-remove" data-path="${esc(f.path)}">Remove</button></div></div></details>`,
      );
    return out.join("");
  };
  const table = (items) =>
    `<div class="table-wrap"><table class="files-table"><thead><tr>${COLUMNS.map(head).join("")}<th><span class="visually-hidden">Actions</span></th></tr></thead><tbody>` +
    [...items].sort(order).map(({ file: f, label, kind: k, older: old }) => {
      // The name opens the readable copy (a saved page's extracted text); the small icon opens the original page.
      const archive = f.role === "capture_archive" ? f.path : f.capture_archive;
      const original = archive
        ? `<a class="file-original" href="/api/research/original?path=${encodeURIComponent(archive)}" target="_blank" rel="noopener" aria-label="Open in tab" title="Open the original saved page in a new tab">` +
          `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/></svg></a>`
        : "";
      return `<tr><td><span class="file-name"><button class="file-open" ${f.path.startsWith("research/") ? "data-preview-file" : "data-file"}="${esc(f.role === "capture_archive" && f.capture_context ? f.capture_context : f.path)}" title="${archive ? "Read the page's text" : "Open"} · ${esc(f.name || f.path)}">${esc(label)}</button>${original}</span></td>` +
      `<td class="muted">${esc(k)}</td>` +
      // A report's date is when it was published; say so, and when it was added if that was a different day.
      `<td class="files-date" title="${esc(f.sort_date || "")}">${dateCell(f, archive)}</td>` +
      `<td>${freshnessBadge(f, esc) || `<span class="muted">${old ? "Older copy" : "Current"}</span>`}</td>` +
      `<td class="files-actions">${actions(f)}</td></tr>`;
    }).join("") +
    `</tbody></table></div>`;
  // Removing every older version at once, with the same small confirm dropdown and one Undo.
  const removeAll = (items) => {
    const paths = items.map((r) => r.file).filter(removable).map((f) => f.path);
    if (!paths.length) return "";
    return `<div class="files-older-actions"><details class="file-remove file-remove-all">` +
      `<summary class="pill-btn" aria-label="Remove all ${paths.length} older versions">Remove all ${paths.length}</summary>` +
      `<div class="file-remove-menu" role="group" aria-label="Confirm removal"><p><strong>Remove all ${paths.length} older versions?</strong></p>` +
      `<p class="file-remove-note">They move to the Removed folder in your workspace. You can undo.</p>` +
      `<div class="file-remove-buttons"><button type="button" class="pill-btn" data-action="research-remove-cancel">Cancel</button>` +
      `<button type="button" class="primary-pill" data-action="research-remove-many" data-paths="${esc(JSON.stringify(paths))}">Remove all</button></div></div></details></div>`;
  };
  const current = rows.filter((r) => !r.older),
    older = rows.filter((r) => r.older);
  return (
    `<section class="card"><div class="card-header"><h2>Files for ${esc(ticker)}</h2><div class="button-row">` +
    `${button("Collect Merrill research…", "fast-collect-merrill", `data-symbol="${esc(ticker)}"`, true)}` +
    // One upload for any mix of PDFs and saved pages: each file is recognized and filed (same as Add files above).
    `${button("Upload files", "ticker-add-files", `title="Research PDFs or saved Stock Story pages: Holdview works out what each one is"`)}` +
    `${button("Manage all research", "research-sources")}` +
    `</div></div><p class="help">Reports, saved pages, briefs and reviews for ${esc(ticker)}. Click a name to open it.` +
    ` Removed files move to a Removed folder in your workspace and can be brought back.</p>` +
    `${current.length ? table(current) : '<p class="muted">No current documents assigned yet.</p>'}` +
    `${older.length ? `<details class="files-older"><summary>Older versions (${older.length})</summary>${removeAll(older)}${table(older)}</details>` : ""}` +
    `</section>`
  );
}
