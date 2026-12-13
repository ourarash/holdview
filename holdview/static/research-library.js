import { freshnessBadge } from "./file-freshness.js";
import { sourceLibrary } from "./source-prep.js";
import { reviewerSummary } from "./reviewer-info.js";
import { followingPage } from "./following-ui.js";

export function researchLibrary({ state, esc, button }) {
  const mode = state.researchMode || "sources";
  const tabs = [
    ["sources", "Sources & files"],
    ["reviews", "Reviews"],
    ["briefs", "Briefs"],
    ["digests", "Digests"],
    ["investigations", "Investigations"],
    ["following", "Insiders, funds & Congress"],
    ["claims", "Claim tracker"],
  ];
  const info = (path) => state.data.files.find((f) => f.path === path);
  const nav =
    `<nav class="research-navigation" aria-label="Research views"><label>Research area <select name="researchArea" aria-label="Research area">${tabs.map(([key,label])=>`<option value="${key}" ${mode===key?'selected':''}>${label}</option>`).join('')}</select></label></nav>`;
  function folded(rows, render, label) {
    const current = rows.filter((r) => !info(r.path)?.older),
      old = rows.filter((r) => info(r.path)?.older);
    return (
      current.map(render).join("") +
      (old.length
        ? `<details class="library-older"><summary>Older ${label} (${old.length})</summary>${old.map(render).join("")}</details>`
        : "")
    );
  }
  if (mode === "following") return nav + followingPage({ state, esc });
  if (mode === "claims") return nav + '<div id="claimTracker"></div>';
  if (mode === "reviews") {
    const rows = state.data.reviews
      .filter((r) => r.kind === "review")
      .sort((a, b) => b.created.localeCompare(a.created));
    const row = (r) =>
      `<div class="triage-row library-review-row"><button class="review-entry" data-review-path="` +
      `${esc(r.path)}` +
      `" data-review-ticker="` +
      `${esc(r.ticker)}` +
      `"><span><b class="ticker-pill">` +
      `${esc(r.ticker)}` +
      `</b><small>` +
      `${esc(new Date(r.created).toLocaleString())}` +
      ` · ` +
      `${esc(reviewerSummary(r))}` +
      `</small></span><span>Read →</span></button>` +
      `${freshnessBadge(info(r.path), esc)}` +
      `</div>`;
    return (
      nav +
      `<section class="card"><h2>Saved reviews</h2>${folded(rows, row, "reviews") || '<p class="muted">No saved reviews yet.</p>'}</section>`
    );
  }
  if (mode !== "sources") {
    const rows = state.data.files.filter((f) => f.path.startsWith(mode + "/") && f.type === "md");
    const row = (f) =>
      `<div class="triage-row"><button class="review-entry" data-file="` +
      `${esc(f.path)}` +
      `"><span>` +
      `${f.tickers?.length ? `<b class="ticker-pill">${esc(f.tickers[0])}</b> ` : ""}` +
      `${esc(f.title || f.name)}` +
      `</span><span>Read →</span></button>` +
      `${freshnessBadge(f, esc)}` +
      `</div>`;
    return (
      nav +
      (`<section class="card"><div class="card-header"><h2>` +
        `${esc(tabs.find((t) => t[0] === mode)?.[1] || mode)}` +
        `</h2>` +
        `${mode === "briefs" ? button("New brief", "brief") : ""}` +
        `</div>` +
        `${folded(rows, row, "documents") || '<p class="muted">Nothing saved here yet.</p>'}` +
        `</section>`)
    );
  }
  const pdf = (d) => {
    const captured = d.captured || d.name.match(/captured (\d{4}-\d{2}-\d{2})/i)?.[1];
    return (
      `<div class="research-pdf-row file-card"><input type="checkbox" name="research-pdf" value="` +
      `${esc(d.path)}` +
      `" aria-label="Select ` +
      `${esc(d.name)}` +
      `" ` +
      `${state.selectedReports?.includes(d.path) ? "checked" : ""}` +
      `><button class="pdf-card-content" data-file="` +
      `${esc(d.path)}` +
      `"><strong title="` +
      `${esc(d.name)}` +
      `">` +
      `${esc(d.name)}` +
      `</strong><small>` +
      `${d.pages}` +
      ` pages · ` +
      `${
        captured ? "Captured " + esc(captured.slice(0, 10)) : esc(d.report_date || "Report date not recorded")
      }` +
      `<br>Uploaded ` +
      `${esc(
        new Date(d.uploaded).toLocaleDateString(undefined, {
          timeZone: state.data.portfolio.settings.timezone,
        }),
      )}` +
      `</small></button>` +
      `${freshnessBadge(info(d.path), esc)}` +
      `${button("Details", "report-details", `data-path="${esc(d.path)}"`)}` +
      `</div>`
    );
  };
  const mb = state.data.merrill_batch || {};
  const mbRunning = mb.status === "running";
  const mbStatus = mb.status && mb.status !== "idle"
    ? `<p class="help" style="margin-top:8px">${
        mbRunning
          ? `<span class="shimmer-text">Collecting Merrill research: ${esc(mb.current_ticker || "")} (${mb.completed || 0}/${mb.total || 0})…</span>`
          : mb.status === "login_required"
            ? `<strong>Merrill login needed:</strong> ${esc(mb.error || "Sign in inside the separate Chrome window, then click Collect Merrill PDFs again.")}`
            : `Last Merrill batch: ${esc(mb.status)} (${mb.completed || 0}/${mb.total || 0} tickers${mb.error ? " · " + esc(mb.error) : ""})`
      }</p>`
    : "";
  const fastCollectCard =
    `<section class="card" aria-label="Fast Collect"><div class="card-header"><div><h2>Fast Collect</h2>` +
    `<p class="card-subtitle">Pull dated Yahoo Finance news, refresh prices &amp; SEC filings, or batch-collect Merrill PDFs &amp; Stock Story captures in Chrome.</p></div>` +
    `<div class="button-row">` +
    `${button("Refresh prices & SEC", "refresh-all")}` +
    `${button("Fetch dated news", "fast-collect-news")}` +
    `${mbRunning ? button("Stop Merrill batch", "fast-collect-merrill-stop") : button("Collect Merrill PDFs + Story", "fast-collect-merrill", "", true)}` +
    `${button("Open Merrill browser", "merrill-browser")}` +
    `</div></div>${mbStatus}</section>`;
  return (
    nav +
    fastCollectCard +
    sourceLibrary({ sources: state.data.web_sources, files: state.data.files, esc }) +
    (`<section class="card"><div class="card-header"><div><h2>Research library</h2><p` +
      ` class="card-subtitle">Original reports and saved reading summaries.</p></div><div` +
      ` class="button-row">` +
      `${button("Upload .mhtml / .html", "upload-web")}` +
      `${button("Upload PDFs", "upload-pdf")}` +
      `${button("Digest selected reports", "digest")}` +
      `</div></div><div class="file-list">` +
      `${folded(state.data.research, pdf, "reports") || '<p class="muted">Add an original research PDF or .mhtml web capture to read and cite.</p>'}` +
      `</div></section>`)
  );
}
