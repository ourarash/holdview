const BATCH_LABELS = {queued:"Starting", running:"Running", completed:"Complete", partial:"Some reviews did not finish",
  cancelled:"Stopped", interrupted:"Interrupted by an app restart"};
const ITEM_LABELS = {queued:"Waiting", running:"Reviewing…", completed:"Review ready", failed:"Failed",
  cancelled:"Stopped", interrupted:"Interrupted"};

export function reviewBatchSummary(data, scope = null) {
  const running = data?.batches?.find((batch) => ["queued", "running"].includes(batch.status)) || null;
  const allEligible = (data?.portfolio?.queue || []).filter(
    (q) => q.needs_attention && q.status === "needs_review",
  );
  const filtered = Boolean(scope && scope.key && scope.key !== "all");
  const scopedTickers = filtered ? new Set((scope.holdings || []).map((h) => h.ticker)) : null;
  const eligible = scopedTickers
    ? allEligible.filter((q) => scopedTickers.has(q.ticker))
    : allEligible;
  return {
    running,
    filtered,
    allEligible,
    eligible,
    next: eligible.slice(0, 5),
    outsideCount: Math.max(0, allEligible.length - eligible.length),
  };
}

export function queueReason(q) {
  if (!q) return "";
  if (q.triggers?.length) return q.triggers.join(" · ");
  if (q.backlog_selected) return "Never reviewed (selected for session)";
  return "Needs review";
}

export function reviewBatchControl({ data, esc, scope = null, primary = false }) {
  const info = reviewBatchSummary(data, scope);
  const cls = primary ? "primary-pill" : "pill-btn";
  if (info.running) {
    return `<button type="button" class="${cls}" data-action="view-running-batch" title="A weekly review batch is already running. Open it on Home.">Review running…</button>`;
  }
  if (!info.eligible.length) {
    const tip = info.outsideCount
      ? `No holdings need a new review in ${scope?.label || "the selected accounts"} (${info.outsideCount} elsewhere in your portfolio).`
      : "No holdings currently need a new review.";
    return `<button type="button" class="${cls}" disabled title="${esc(tip)}">0 to review</button>`;
  }
  const summaryLabel =
    info.eligible.length > 5
      ? `Review flagged (${info.next.length} of ${info.eligible.length})`
      : `Review flagged (${info.eligible.length})`;
  const scopeNote = info.filtered
    ? `${scope?.label || "Selected accounts"} · up to 5 at a time`
    : "Whole portfolio · up to 5 at a time";
  const rows = info.next
    .map(
      (q) =>
        `<label class="review-batch-item">` +
        `<input type="checkbox" name="reviewBatchTicker" value="${esc(q.ticker)}" checked>` +
        `<span><b class="ticker-pill">${esc(q.ticker)}</b><small>${esc(queueReason(q))}</small></span>` +
        `</label>`,
    )
    .join("");
  const extra =
    info.eligible.length > info.next.length
      ? `<p class="review-batch-note">Showing the first ${info.next.length} of ${info.eligible.length} eligible holdings. The remaining ${info.eligible.length - info.next.length} stay queued for the next batch.</p>`
      : "";
  const outside = info.outsideCount
    ? `<p class="review-batch-note">${info.outsideCount} other holding${info.outsideCount === 1 ? "" : "s"} need review outside the selected accounts.</p>`
    : "";
  return (
    `<details class="review-batch-menu">` +
    `<summary class="${cls}" aria-haspopup="true">${esc(summaryLabel)}</summary>` +
    `<div class="review-batch-popover" role="group" aria-label="Start background AI reviews">` +
    `<div class="review-batch-head"><strong>Start background AI reviews</strong><small>${esc(scopeNote)}</small></div>` +
    `<div class="review-batch-list">${rows}</div>` +
    `${extra}${outside}` +
    `<div class="review-batch-foot"><span class="review-batch-note">Uses your saved default reviewers.</span>` +
    `<button type="button" class="primary-pill" data-action="review-batch-start">Start ${info.next.length} AI review${info.next.length === 1 ? "" : "s"}</button>` +
    `</div></div></details>`
  );
}

export function weeklyPanel({ data, esc, button, embedded = false }) {
  const running = data.batches?.find((batch) => ["queued", "running"].includes(batch.status));
  const content = (data.batches || []).length;
  if (embedded && !content) return "";
  return (
    `${
      embedded
        ? '<div class="weekly-batches">'
        : `<section class="card weekly-panel" aria-label="Weekly session"><div` +
          ` class="card-header"><div><h2>This session</h2><p class="help">Refresh your evidence, then` +
          ` review up to five flagged holdings using your saved reviewers.</p></div><div` +
          ` class="button-row">` +
          `${reviewBatchControl({ data, esc, primary: true })}` +
          `</div></div>`
    }` +
    "".concat(
      (data.batches || [])
        .slice(0, 2)
        .map(
          (batch) =>
            `<div class="weekly-batch"><strong>Weekly reviews · ` +
            "".concat(esc(BATCH_LABELS[batch.status] || batch.status)) +
            `</strong>` +
            "".concat(
              running?.id === batch.id
                ? button("Stop batch", "stop-batch", `data-id="${esc(batch.id)}"`)
                : "",
            ) +
            "".concat(
              batch.items
                .map(
                  (item) =>
                    `<div class="triage-row"><span><b class="ticker-pill">` +
                    "".concat(esc(item.ticker)) +
                    `</b> ` +
                    "".concat(esc(ITEM_LABELS[item.status] || item.status)) +
                    "".concat(item.error ? " · " + esc(item.error) : "") +
                    `</span>` +
                    "".concat(
                      item.job
                        ? button(
                            item.status === "completed" ? "Read review" : "View progress",
                            "show-job",
                            `data-id="${esc(item.job)}"`,
                          )
                        : "",
                    ) +
                    `</div>`,
                )
                .join(""),
            ) +
            `</div>`,
        )
        .join(""),
    ) +
    `${embedded ? "</div>" : "</section>"}`
  );
}
