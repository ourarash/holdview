// Action labels are supplied by deterministic backend rules, never inferred from prose.
export function actionPill(action, esc) {
  if (!action) return "";
  const attention = ["Consider trim", "Review now"].includes(action.label);
  return `<span class="action-control ${attention ? "attention" : ""}">
    <button class="action-pill" data-action-info="${esc(action.ticker)}">${esc(action.label)}</button>
    <button class="signal-info" data-action-info="${esc(action.ticker)}"
      aria-label="Explain action for ${esc(action.ticker)}">i</button>
    <button class="action-log" data-action="quick-log" data-symbol="${esc(action.ticker)}"
      title="Log a decision for ${esc(action.ticker)}, prefilled from this label">Log</button></span>`;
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
    const panel = modal(
      `${ticker} · ${a.label}`,
      `<div class="action-explanation">
      <p>` +
        "".concat(esc(a.explanation)) +
        `</p><h3>Because</h3>
      <ul>` +
        "".concat(
          a.all_chips
            .map(
              (c) => `<li>${c.kind ? `<small>${esc(c.kind)}</small> · ` : ""}${esc(c.text)}
          ${
            /^(https?:\/\/|research\/|sources\/|filings\/|reviews\/)/.test(c.source || "")
              ? `<span class="markdown"><a href="${esc(c.source)}">Open source</a></span>`
              : ""
          }</li>`,
            )
            .join(""),
        ) +
        `</ul>
      <h3>Tax and execution context</h3>
      <ul>` +
        "".concat(
          a.tax.map((c) => `<li>${esc(c.text)}</li>`).join("") ||
            "<li>No imported tax lots for this ticker.</li>",
        ) +
        `</ul>
      <h3>Latest review</h3><p>${esc(a.review.verdict || "No explicit reviewer verdict available")}
      ${a.review.stale ? " · Stale" : ""} · ${esc(a.review.agreement || "Agreement unavailable")}</p>
      <p class="help">${esc(a.review.freshness_reason || "Run a review to record a sourced verdict.")}</p>
      ${a.review.path ? `<button class="pill-btn" data-review-path="${esc(a.review.path)}" data-review-ticker="${esc(ticker)}">Open saved review</button>` : ""}
      ` +
        "".concat(a.unavailable.map((t) => `<p class="callout">Unavailable: ${esc(t)}</p>`).join("")) +
        `
      <p class="help">` +
        "".concat(esc(a.conflict)) +
        `</p>
      <p class="help">Checked ` +
        "".concat(esc(new Date(a.created).toLocaleString())) +
        `. This records no trade.</p>
      ` +
        "".concat(button("Log decision", "quick-log", `data-symbol="${esc(ticker)}"`, true)) +
        "".concat(button("Check a specific trade", "pretrade", `data-symbol="${esc(ticker)}"`)) +
        `<button class="pill-btn" data-signal-ask="` +
        "".concat(esc(ticker)) +
        `">Ask about this action</button>
      </div>`,
    );
    panel.querySelector("[data-review-path]")?.addEventListener("click", () => document.querySelector("#modal").close());
  }
  document.addEventListener("click", (event) => {
    const control = event.target.closest("[data-action-info]");
    if (control) show(control.dataset.actionInfo).catch(showError);
  });
  return { show };
}

// Turns a rules label into a prefilled journal entry; the person still reviews and confirms it.
const LABEL_TO_DECISION = { "Consider trim": "trim", "Review now": "watch", Watch: "watch", Hold: "hold" };
export const QUICK_RECHECK_DAYS = 30;
export function quickDecision(action) {
  if (!action) return {};
  const because = (action.chips || []).map((c) => c.text).filter(Boolean);
  return {
    action: LABEL_TO_DECISION[action.label] || "",
    reason: because.length ? `${action.label}: ${because.join("; ")}` : action.label || "",
  };
}
