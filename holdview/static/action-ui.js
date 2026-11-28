// Action labels are supplied by deterministic backend rules, never inferred from prose.
export function actionPill(action, esc) {
  if (!action) return "";
  const attention = ["Consider trim", "Review now"].includes(action.label);
  const help = `${action.chips.map((c) => c.text).join(". ")}. ${action.explanation}`;
  return `<span class="action-control ${attention ? "attention" : ""}">
    <button class="action-pill" data-action-info="${esc(action.ticker)}">${esc(action.label)}</button>
    <button class="signal-info" data-action-info="${esc(action.ticker)}"
      aria-label="Explain action for ${esc(action.ticker)}" title="${esc(help)}">i</button>
    <span class="signal-tooltip" role="tooltip">${esc(help)}</span></span>`;
}

export function actionContext(action, esc) {
  if (!action || action.label !== "Consider trim") return "";
  const tax = action.tax.filter((c) => c.kind !== "coverage");
  return `<div class="action-context" aria-label="Before a sale">
    <span class="eyebrow">Before a sale</span>
    ${tax.map((c) => `<span class="badge badge-neutral">${esc(c.text)}</span>`).join("")}
    <button class="text-button" data-action-info="${esc(action.ticker)}">All checks</button></div>`;
}

export function setupActionUI({ state, api, esc, modal, button, showError }) {
  async function show(ticker) {
    const a = state.data.actions?.[ticker] || (await api("/api/action?ticker=" + encodeURIComponent(ticker)));
    modal(
      `${ticker} · ${a.label}`,
      `<div class="action-explanation">
      <p>${esc(a.explanation)}</p><h3>Because</h3>
      <ul>${a.all_chips.map((c) => `<li>${esc(c.text)}</li>`).join("")}</ul>
      <h3>Tax and execution context</h3>
      <ul>${a.tax.map((c) => `<li>${esc(c.text)}</li>`).join("") || "<li>No imported tax lots for this ticker.</li>"}</ul>
      ${a.unavailable.map((t) => `<p class="callout">Unavailable: ${esc(t)}</p>`).join("")}
      <p class="help">${esc(a.conflict)}</p>
      <p class="help">Checked ${esc(new Date(a.created).toLocaleString())}. This records no trade.</p>
      ${button("Check a specific trade", "pretrade", `data-symbol="${esc(ticker)}"`)}
      </div>`,
    );
  }
  document.addEventListener("click", (event) => {
    const control = event.target.closest("[data-action-info]");
    if (control) show(control.dataset.actionInfo).catch(showError);
  });
  return { show };
}
