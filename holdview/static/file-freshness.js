export function freshnessBadge(file, esc) {
  if (!file?.freshness_label) return "";
  return (
    `<button type="button" class="freshness-pill" title="` +
    `${esc(file.freshness_reason)}` +
    `" aria-label="Explain ` +
    `${esc(file.freshness_label)}` +
    `" data-action="status-help" data-label="` +
    `${esc(file.freshness_label)}` +
    `" data-help="` +
    `${esc(file.freshness_reason)}` +
    `">` +
    `${esc(file.freshness_label)}` +
    ` ⓘ</button>`
  );
}

export function freshnessNotice(file, { esc, button }) {
  if (!file?.freshness_label) return "";
  let label = ["pdf", "capture"].includes(file.role) ? "Find newer report →" : "Get fresh data →",
    action = "fresh-data",
    attrs = "";
  if (file.latest_path) {
    label = "Open newer version →";
    action = "file";
    attrs = `data-path="${esc(file.latest_path)}"`;
  } else if (file.role === "brief") {
    label = "Update brief →";
    action = "brief";
    attrs = `data-symbol="${esc(file.tickers[0])}"`;
  } else if (file.role === "review") {
    label = "Run new review →";
    action = "review";
    attrs = `data-symbol="${esc(file.tickers[0])}"`;
  } else if (file.role === "overview") {
    label = "Update overview →";
    action = "overview";
  } else if (file.role === "pdf" && file.freshness === "unknown") {
    label = "Set report details →";
    action = "report-details";
    attrs = `data-path="${esc(file.path)}"`;
  }
  return (
    `<aside class="file-freshness-notice" aria-label="Document freshness">` +
    `${freshnessBadge(file, esc)}` +
    `<span>` +
    `${esc(file.freshness_summary || file.freshness_reason)}` +
    `</span>` +
    `${button(label, action, attrs)}` +
    `</aside>`
  );
}
