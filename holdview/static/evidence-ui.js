export function evidencePanel({ data, esc, button, money, ticker = "", compact = false }) {
  let rows = (data.evidence_requests?.requests || []).filter((r) => !ticker || r.ticker === ticker);
  if (!ticker) {
    const shared = new Map();
    rows = rows
      .filter((row) => {
        if (
          row.requested_by !== "code" ||
          row.status !== "open" ||
          !["positions", "lots", "transactions", "realized"].includes(row.type)
        )
          return true;
        const prior = shared.get(row.type);
        if (prior) {
          prior.sharedCount = (prior.sharedCount || 0) + 1;
          return false;
        }
        const copy = { ...row };
        shared.set(row.type, copy);
        return true;
      })
      .map((row) => (shared.get(row.type)?.id === row.id ? shared.get(row.type) : row));
  }
  if (compact && !rows.length) return "";
  const limit = compact ? 2 : 3;
  const card = (r) =>
    `<article class="evidence-request" data-request-id="` +
    `${esc(r.id)}` +
    `"><div class="card-header"><strong>` +
    `${esc(r.need)}` +
    `</strong><span class="ticker-pill small">` +
    `${esc(r.ticker)}` +
    `</span></div>` +
    `${
      compact ? '<details class="evidence-explanation"><summary>Why this helps · next step</summary>' : ""
    }` +
    `<p><span class="eyebrow">Why</span> ` +
    `${r.value == null ? "Position value unavailable" : money(r.value, 2)}` +
    ` · ` +
    `${r.weight == null ? "Weight unavailable" : Number(r.weight).toFixed(1) + "% of portfolio"}` +
    `. ` +
    `${esc(r.why)}` +
    `${
      r.sharedCount
        ? ` The same export also helps ${r.sharedCount} other holding${r.sharedCount === 1 ? "" : "s"}.`
        : ""
    }` +
    `</p><p class="help"><span class="eyebrow">Then</span> Update ` +
    `${esc(r.affects.join(" / "))}` +
    ` and the decision summary.</p>` +
    "".concat(
      r.decision_context && (r.decision_context.disagreement || r.decision_context.close_call)
        ? `<p><button class="badge badge-info" data-action="status-help" data-label="Why this evidence has` +
            ` priority" data-help="` +
            "".concat(
              esc(
                "The review synthesis flagged " +
                  [
                    r.decision_context.close_call ? "a close decision" : "",
                    r.decision_context.disagreement ? "a material disagreement" : "",
                  ]
                    .filter(Boolean)
                    .join(" and ") +
                  ". This is an agent judgment, not a confidence score. Saved passage: " +
                  r.decision_context.basis,
              ),
            ) +
            `">` +
            "".concat(
              esc(
                [
                  r.decision_context.close_call ? "Close call" : "",
                  r.decision_context.disagreement ? "Reviewers disagree" : "",
                ]
                  .filter(Boolean)
                  .join(" · "),
              ),
            ) +
            ` ⓘ</button></p>`
        : "",
    ) +
    `${compact ? "</details>" : ""}` +
    `<div class="button-row">` +
    `${
      r.status === "fetched"
        ? button("Re-run affected passes", "evidence-rerun", `data-id="${esc(r.id)}"`, true)
        : button("How to get it", "evidence-get", `data-id="${esc(r.id)}"`)
    }` +
    `${
      ["research", "web", "filings"].includes(r.type) && data.research.length
        ? button("Use saved PDF", "evidence-use-source", `data-id="${esc(r.id)}"`)
        : ""
    }` +
    `${button("Skip: not worth it", "evidence-skip", `data-id="${esc(r.id)}"`)}` +
    `</div>` +
    `${
      r.status === "fetched"
        ? '<p class="help text-success">Matching source data available · ready to use</p>'
        : ""
    }` +
    `</article>`;
  return (
    `<section class="card evidence-panel ` +
    `${compact ? "is-compact" : ""}` +
    `" aria-label="Evidence requests"><div class="card-header"><h2>` +
    `${
      rows.length
        ? `Before you decide, ${Math.min(limit, rows.length)} thing${Math.min(limit, rows.length) === 1 ? "" : "s"} would help`
        : "Evidence requests"
    }` +
    `</h2>` +
    `${button("Get fresh data", "fresh-data")}` +
    `</div>` +
    `${
      rows.length
        ? rows.slice(0, limit).map(card).join("")
        : '<p class="help">Nothing worth fetching this session.</p>'
    }` +
    `${
      rows.length > limit
        ? `<details><summary>More (${rows.length - limit})</summary>${rows.slice(limit).map(card).join("")}</details>`
        : ""
    }` +
    `</section>`
  );
}

export function evidenceHelp(row, { esc, button }) {
  return (
    `<p>` +
    `${esc(row.need)}` +
    `</p><ol>` +
    `${row.steps.map((step) => `<li>${esc(step)}</li>`).join("")}` +
    `</ol>` +
    `${row.url ? `<p><a href="${esc(row.url)}" target="_blank" rel="noopener noreferrer">Open cited original source →</a></p>` : ""}` +
    `<p class="help">Confirm matching files in Get fresh data. Holdview attaches imported evidence` +
    ` to the update; the earlier review stays unchanged.</p><div class="button-row">` +
    `${button("Check Downloads", "fresh-data")}` +
    `${["research", "web", "filings"].includes(row.type) ? button("Use saved PDF", "evidence-use-source", `data-id="${esc(row.id)}"`) : ""}` +
    `${button("Already have it · upload PDF", "upload-pdf")}` +
    `${row.type === "earnings" ? button("Confirm earnings date", "calendar", `data-symbol="${esc(row.ticker)}"`) : ""}` +
    `${row.source === "SEC" ? button("Fetch SEC filings", "filings", `data-symbol="${esc(row.ticker)}"`) : ""}` +
    `</div>`
  );
}
