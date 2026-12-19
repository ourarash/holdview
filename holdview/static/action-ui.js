// Action labels are supplied by deterministic backend rules, never inferred from prose.
// The saved labels stay as they are (Hold, Watch, Consider trim…); on screen "Watch" reads as "Monitor"
// so it isn't mistaken for adding the stock to a watchlist, and the pill says it is a suggestion.
const SHOWN = { Watch: "Monitor" };
export const actionName = (label) => SHOWN[label] || label;

export function actionPill(action, esc, { log = true } = {}) {
  if (!action) return "";
  const attention = ["Consider trim", "Review now"].includes(action.label);
  return `<span class="action-control ${attention ? "attention" : ""}">
    <button class="action-pill" data-action-info="${esc(action.ticker)}"
      title="${esc(`Holdview’s suggested action for ${action.ticker}. Click to see why.`)}"><span class="action-eyebrow">Holdview suggests:</span> ${esc(actionName(action.label))}</button>
    <button class="signal-info" data-action-info="${esc(action.ticker)}"
      aria-label="Explain action for ${esc(action.ticker)}">i</button>
    ${log ? `<button class="action-log" data-action="quick-log" data-symbol="${esc(action.ticker)}"
      title="Log a decision for ${esc(action.ticker)}, prefilled from this label">Log</button>` : ""}</span>`;
}

export function actionContext(action, esc) {
  if (!action || action.label !== "Consider trim") return "";
  const tax = action.tax.filter((c) => c.kind !== "coverage");
  return `<div class="action-context" aria-label="Before a sale">
    <span class="eyebrow">Before a sale</span>
    ${tax.map((c) => `<span class="badge badge-neutral">${esc(c.text)}</span>`).join("")}
    <button class="text-button" data-action-info="${esc(action.ticker)}">All checks</button></div>`;
}

const fullDay = (value) => {
  const d = new Date(String(value).length <= 10 ? `${value}T12:00:00` : value);
  return Number.isNaN(d.getTime()) ? String(value).slice(0, 10) : d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
};
// One plain sentence on why this label, written for the person rather than the rules engine.
function lead(a, ticker) {
  const label = a.label;
  if (label === "Consider trim") return `${ticker} has grown past a limit you set, so it may be worth selling some to get back under it.`;
  if (label === "Review now" && a.layer === "events") return `Something new has come in about ${ticker} since your last review, so it’s worth another look.`;
  if (label === "Review now") return `A re-check you set for ${ticker} is due.`;
  if (a.layer === "review") return `Your latest review of ${ticker} suggested “${actionName(label)}”, and nothing newer has changed that.`;
  if (label === "Watch") return a.layer === "trend"
    ? `${ticker}’s price has been trending down. Nothing calls for selling, but it’s worth keeping a closer eye on it.`
    : `You don’t own ${ticker}. Holdview is just keeping an eye on it.`;
  if (label === "Hold") return `Nothing in your limits, reviews or the price trend calls for doing anything with ${ticker} right now.`;
  return `Holdview suggests “${actionName(label)}” for ${ticker}.`;
}
// Rewrites the engine's terse reasons ("Weak 1d trend: score -0.6667") into plain words.
function plainReason(text) {
  const trend = /^Weak (\S+) trend: score (-?[\d.]+)/.exec(text || "");
  if (trend) {
    const span = { "1d": "daily", "1wk": "weekly", "1h": "hourly" }[trend[1]] || trend[1];
    return `The ${span} price trend is weak (trend score ${Number(trend[2]).toFixed(2)}; scores run from −1, falling, to +1, rising).`;
  }
  if (text === "Re-check due") return "A re-check date you set has arrived.";
  if (text === "Journal/watchlist trigger hit") return "A price alert you set in your journal or watchlist was hit.";
  if (text === "Review age exceeded") return "Your last review is older than the review interval in Settings.";
  if (text === "No rule-triggered action in the available data") return "None of your limits or re-check dates apply right now.";
  return text;
}

export function setupActionUI({ state, api, esc, modal, button, showError }) {
  async function show(ticker) {
    // A saved Today view may predate a new review; details use the current local facts.
    const a = await api("/api/action?ticker=" + encodeURIComponent(ticker));
    state.data.actions = {...state.data.actions, [ticker]: a};
    const name = actionName(a.label);
    const when = new Date(a.created);
    const clock = Number.isNaN(when.getTime()) ? "" : when.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
    const reviewDay = a.review.created ? fullDay(a.review.created) : "";
    const reviewLine = a.review.verdict
      ? `Your latest review${reviewDay ? ` (${reviewDay})` : ""} suggested <strong>${esc(actionName(a.review.verdict))}</strong>${a.review.stale ? ", but it is out of date, so it no longer counts" : ""}.${
          a.review.agreement === "Pass verdicts differ" ? " Pass verdicts differ: the review’s separate passes didn’t agree." : a.review.agreement ? ` ${esc(a.review.agreement)}.` : ""}`
      : a.review.path
        ? `Your latest review${reviewDay ? ` (${reviewDay})` : ""} didn’t record a clear suggestion, so it doesn’t count here. You can still open it and read it.`
        : `You haven’t saved a review of ${esc(ticker)} yet.`;
    const panel = modal(
      `${ticker} · Holdview suggests: ${name}`,
      `<div class="action-explanation">
      <p class="action-lead">${esc(lead(a, ticker))}</p>
      <h3>Why</h3>
      <ul>${a.all_chips.map((c) => `<li>${esc(plainReason(c.text))}${/^(https?:\/\/|research\/|sources\/|filings\/|reviews\/)/.test(c.source || "") ? ` <span class="markdown"><a href="${esc(c.source)}">Open source</a></span>` : ""}</li>`).join("")}</ul>
      ${a.unavailable.length ? `<p class="help">Holdview couldn’t check everything: ${a.unavailable.map((t) => esc(t.charAt(0).toLowerCase() + t.slice(1))).join("; ")}.</p>` : ""}
      <h3>Latest review</h3>
      <p>${reviewLine}</p>
      ${a.review.path ? `<button class="pill-btn" data-review-path="${esc(a.review.path)}" data-review-ticker="${esc(ticker)}">Open saved review</button>` : ""}
      <h3>Tax and execution context</h3>
      <p class="help">Only matters if you decide to sell.</p>
      <ul>${a.tax.map((c) => `<li>${esc(c.text)}</li>`).join("") || "<li>No imported tax lots for this stock.</li>"}</ul>
      <details class="action-how"><summary>How Holdview picks a suggestion</summary>
        <p>It goes down this list and stops at the first thing that applies:</p>
        <ol>
          <li><strong>Consider trim</strong> if the stock (or its sector) is bigger than a cap you set in Settings.</li>
          <li><strong>Review now</strong> if a re-check date you set has arrived, or something new came in since your last review, such as a filing, news or an insider trade.</li>
          <li>Your <strong>latest review’s suggestion</strong>, if it recorded one and it is still recent.</li>
          <li><strong>Monitor</strong> if the price trend is weak; otherwise <strong>Hold</strong>.</li>
        </ol>
        <p>It is a prompt to take a look, never an instruction to trade, and nothing is bought or sold for you.</p>
      </details>
      <p class="help action-when">Worked out ${esc(clock || "just now")} from your saved prices, rules and reviews. Holdview works it out again every time new data comes in. To update it now, refresh ${esc(ticker)}: that fetches the latest price, news and key numbers.</p>
      <div class="button-row">
      ${button("Log decision", "quick-log", `data-symbol="${esc(ticker)}"`, true)}
      ${button(`↻ Refresh ${ticker}`, "refresh-ticker-all", `data-symbol="${esc(ticker)}"`)}
      ${button("Check a specific trade", "pretrade", `data-symbol="${esc(ticker)}"`)}
      <button class="pill-btn" data-signal-ask="${esc(ticker)}">Ask about this suggestion</button>
      </div>
      </div>`,
    );
    panel.querySelector("[data-review-path]")?.addEventListener("click", () => document.querySelector("#modal").close());
    panel.querySelector('[data-action="refresh-ticker-all"]')?.addEventListener("click", () => document.querySelector("#modal").close());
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
    reason: because.length ? `${actionName(action.label)}: ${because.join("; ")}` : actionName(action.label) || "",
  };
}
