export function briefChangeCard(change, { esc, button }) {
  if (!change) return "";
  const attrs = `data-id="${esc(change.id)}" data-hash="${esc(change.current_hash)}"`;
  const models = [...new Set((change.models || []).map((m) => m.model).filter(Boolean))].join(", ");
  return (
    `<aside class="brief-change-card" aria-label="Brief update"><div` +
    ` class="card-header"><div><strong>Updated by ` +
    `${esc(change.agent)}` +
    `${models ? " · " + esc(models) : ""}` +
    `</strong><p class="help">` +
    `${esc(new Date(change.created).toLocaleString())}` +
    ` · Previous version preserved</p></div><div class="button-row">` +
    `${button("Undo update", "brief-undo", attrs + (change.can_undo ? "" : " disabled"))}` +
    `${button(change.can_undo ? "Looks good" : "Dismiss notice", "brief-accept", attrs)}` +
    `</div></div>` +
    `${
      !change.can_undo
        ? '<p class="help">This brief has later edits. Automatic Undo is unavailable; compare the versions below.</p>'
        : ""
    }` +
    `<details><summary>Expand diff</summary><pre class="brief-diff">` +
    `${esc(change.diff)}` +
    `</pre></details></aside>`
  );
}
