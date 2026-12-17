const BATCH_LABELS = {queued:"Starting", running:"Running", completed:"Complete", partial:"Some reviews did not finish",
  cancelled:"Stopped", interrupted:"Interrupted by an app restart"};
const ITEM_LABELS = {queued:"Waiting", running:"Reviewing…", completed:"Review ready", failed:"Failed",
  cancelled:"Stopped", interrupted:"Interrupted"};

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
          `${button("Review all flagged", "review-all", "", true)}` +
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
