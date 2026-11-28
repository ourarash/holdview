export function weeklyPanel({ data, esc, button, embedded = false }) {
  const running = data.batches?.find((batch) =>
    ["queued", "running"].includes(batch.status),
  );
  const content = (data.batches || []).length;
  if (embedded && !content) return "";
  return `${embedded ? '<div class="weekly-batches">' : `<section class="card weekly-panel" aria-label="Weekly session"><div class="card-header"><div><h2>This session</h2><p class="help">Refresh your evidence, then review up to five flagged holdings using your saved reviewers.</p></div><div class="button-row">${button("Refresh all", "refresh-all")}${button("Review all flagged", "review-all", "", true)}</div></div>`}${(
    data.batches || []
  )
    .slice(0, 2)
    .map(
      (batch) =>
        `<div class="weekly-batch"><strong>Weekly reviews · ${esc(batch.status)}</strong>${running?.id === batch.id ? button("Stop batch", "stop-batch", `data-id="${esc(batch.id)}"`) : ""}${batch.items.map((item) => `<div class="triage-row"><span><b class="ticker-pill">${esc(item.ticker)}</b> ${esc(item.status)}${item.error ? " · " + esc(item.error) : ""}</span>${item.job ? button(item.status === "completed" ? "Read review" : "View progress", "show-job", `data-id="${esc(item.job)}"`) : ""}</div>`).join("")}</div>`,
    )
    .join("")}${embedded ? "</div>" : "</section>"}`;
}

export async function runRefresh({ api, modal, esc, refresh }) {
  const body = modal(
    "Refresh all",
    '<p role="status">Updating prices, filings and sector classifications…</p><p class="help">Cached values stay available when a provider fails.</p>',
  );
  try {
    const result = await api("/api/refresh-all", {});
    if (!body.isConnected) return;
    body.innerHTML = `<p>Refresh finished. Each source keeps its own date.</p><div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Prices</th><th>Filings / sectors</th></tr></thead><tbody>${Object.entries(
      result.tickers,
    )
      .map(
        ([ticker, row]) =>
          `<tr><td>${esc(ticker)}</td><td>${esc(row.price_error || row.prices)}</td><td>${esc(row.filing_error || row.filings)}</td></tr>`,
      )
      .join(
        "",
      )}</tbody></table></div><button class="pill-btn" data-action="filings">Set SEC contact / fetch sectors →</button>`;
    await refresh(false);
  } catch (error) {
    body.textContent = error.message;
  }
}
