function diffLine(parts, esc) {
  const text = parts.map(([kind, value]) => {
    if (kind === "same") return esc(value);
    const tag = kind === "removed" ? "del" : "ins";
    const label = parts.length === 1 && !value.trim() ? "Blank line" : value;
    return `<${tag}>${esc(label)}</${tag}>`;
  }).join("");
  return `<div class="brief-diff-line">${text}</div>`;
}

function inlineDiff(change, esc) {
  if (!change.inline_diff) {
    return `<details><summary>View changes</summary><pre class="brief-diff">${esc(change.diff)}</pre></details>`;
  }
  const hunks = change.inline_diff;
  const count = hunks.flat().filter((row) => row.change).length;
  if (!count) return '<p class="help">The brief text matches the previous version.</p>';

  const content = hunks.map((rows) => `<div class="brief-diff-hunk">${rows.map((row) =>
    row.change
      ? `<div class="brief-diff-change" data-brief-diff-change>${row.change.map((parts) => diffLine(parts, esc)).join("")}</div>`
      : `<div class="brief-diff-context">${esc(row.context)}</div>`
  ).join("")}</div>`).join("");
  return `<details class="brief-diff-details">
    <summary>View changes</summary>
    <div class="brief-diff-tools">
      <div class="brief-diff-key"><del>Removed</del><ins>Added</ins></div>
      <div class="brief-diff-steps" role="group" aria-label="Navigate brief changes">
        <button type="button" class="pill-btn" data-brief-diff-step="-1" aria-label="Previous change" disabled>↑ Previous</button>
        <output data-brief-diff-count aria-live="polite">${count} ${count === 1 ? "change" : "changes"}</output>
        <button type="button" class="pill-btn" data-brief-diff-step="1" aria-label="Next change">Next ↓</button>
      </div>
    </div>
    <div class="brief-diff" role="region" aria-label="Inline brief changes" tabindex="0">${content}</div>
  </details>`;
}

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
        ? '<p class="help">Later edits are included below. Undo requires the current brief to match the saved update.</p>'
        : ""
    }` +
    inlineDiff(change, esc) +
    `</aside>`
  );
}

export function bindBriefChange(root) {
  const details = root.querySelector(".brief-diff-details");
  if (!details) return;
  const view = details.querySelector(".brief-diff");
  const changes = [...view.querySelectorAll("[data-brief-diff-change]")];
  const count = details.querySelector("[data-brief-diff-count]");
  const [previous, next] = details.querySelectorAll("[data-brief-diff-step]");
  let current = -1;

  function step(direction) {
    const focused = document.activeElement;
    changes[current]?.removeAttribute("aria-current");
    current = Math.max(0, Math.min(changes.length - 1, current + direction));
    const change = changes[current];
    change.setAttribute("aria-current", "true");
    count.textContent = `${current + 1} of ${changes.length}`;
    previous.disabled = current === 0;
    next.disabled = current === changes.length - 1;

    const row = change.getBoundingClientRect();
    const top = row.top - view.getBoundingClientRect().top;
    view.scrollTop += top - Math.max(8, (view.clientHeight - row.height) / 2);
    if (focused === previous && previous.disabled) {
      (next.disabled ? view : next).focus({ preventScroll: true });
    } else if (focused === next && next.disabled) {
      (previous.disabled ? view : previous).focus({ preventScroll: true });
    }
  }

  previous.onclick = () => step(-1);
  next.onclick = () => step(1);
}
