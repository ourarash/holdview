const actions = [
  ["hold", "Hold", "Keep the shares you have."],
  ["trim", "Trim", "Reduce part of the position."],
  ["add", "Add", "Increase the position."],
  ["sell", "Sell", "Close the position."],
  ["watch", "Watch", "Keep researching before deciding."],
];

export function decisionForm({ ticker, tickers, recheck, proposal, defaultAction = "", defaultReason = "", esc, money }) {
  const selected = defaultAction || (proposal ? (proposal.action === "buy" ? "add" : "trim") : "");
  return (
    `<form id="journalForm" class="decision-form">
    ` +
    `${
      ticker
        ? `<input name="ticker" type="hidden" value="${esc(ticker)}">`
        : `<label class="form-field">Which ticker?<input name="ticker" required list="tickerList"` +
          ` autocomplete="off"></label><datalist id="tickerList">` +
          `${tickers.map((t) => `<option>${esc(t)}</option>`).join("")}` +
          `</datalist>`
    }` +
    `
    ` +
    "".concat(
      proposal
        ? `<details class="decision-proposal"><summary>Checked trade details</summary><p` +
            ` id="decisionProposal">` +
            "".concat(esc(proposal.action)) +
            ` ` +
            "".concat(esc(proposal.shares)) +
            ` ` +
            "".concat(esc(proposal.ticker)) +
            ` at ` +
            "".concat(money(Number(proposal.price), 2)) +
            ` · ` +
            "".concat(esc(proposal.broker)) +
            ` / ` +
            "".concat(esc(proposal.account)) +
            "".concat(
              proposal.lots?.length
                ? " · Lots " + proposal.lots.map((l) => esc(l.lot_id) + ": " + esc(l.shares)).join(", ")
                : "",
            ) +
            `. Rechecked when you save.</p></details>`
        : "",
    ) +
    `
    <fieldset class="decision-action-group"><legend>What are you planning to do?</legend><div` +
    ` class="decision-actions">` +
    "".concat(
      actions
        .map(
          ([value, label]) =>
            `<label class="decision-choice"><input type="radio" name="action" value="` +
            "".concat(value) +
            `" required ` +
            "".concat(value === selected ? "checked" : "") +
            `><span>` +
            "".concat(label) +
            `</span></label>`,
        )
        .join(""),
    ) +
    `</div><p class="help decision-action-help" id="decisionActionHelp">` +
    `${actions.find(([value]) => value === selected)?.[2] || "Choose the decision you want to record."}` +
    `</p></fieldset>
    <label class="form-field">Why this decision?<textarea name="reason"
    rows="3" required placeholder="The main reason, in your own words">${esc(defaultReason)}</textarea></label>
   ` +
    ` <label class="form-field"><span>What would change your mind? <small` +
    ` class="decision-optional">Optional</small></span><textarea name="invalidation" rows="2"` +
    ` placeholder="A result, change or concern you want to watch for"></textarea></label>
    <label` +
    ` class="form-field decision-recheck">Review again on<input name="recheck" aria-label="Review` +
    ` again on" type="date" value="` +
    `${esc(recheck)}` +
    `" required><small class="help">Uses the workspace review period. Change it to fit your` +
    ` plan.</small></label>
    <details class="decision-extra"><summary>Add a price or weight` +
    ` reminder</summary><p class="help">Bring this ticker back to Needs a look when a cached quote` +
    ` or portfolio weight crosses your level.</p><label class="form-field">Remind me when<select` +
    ` name="trigger_kind" aria-label="Remind me when"><option value="">No extra` +
    ` reminder</option><option value="price_above">Price rises above</option><option` +
    ` value="price_below">Price falls below</option><option value="weight_above">Weight exceeds (%` +
    ` of total portfolio)</option></select></label><label class="form-field" id="decisionTrigger"` +
    ` hidden><span id="decisionTriggerLabel">Price ($)</span><input name="trigger_value"` +
    ` type="number" step="any" disabled></label></details>
    <details` +
    ` class="decision-extra"><summary>Prices recorded with this decision</summary><div class="help` +
    ` decision-baselines" id="decisionBaselines" role="status">Checking available` +
    ` prices…</div></details>
    <div class="decision-save"><p class="help">This saves a journal` +
    ` note. Record an actual fill later if you trade.</p><div class="button-row"><button type="button"` +
    ` class="pill-btn" data-action="close-modal">Cancel</button><button type="submit"` +
    ` class="primary-pill">Save decision</button></div></div>
  </form>`
  );
}

export function bindDecisionControls(form) {
  form.elements.action.forEach((input) =>
    input.addEventListener("change", () => {
      form.querySelector("#decisionActionHelp").textContent = actions.find(
        ([value]) => value === input.value,
      )[2];
    }),
  );
  form.elements.trigger_kind.addEventListener("change", () => {
    const kind = form.elements.trigger_kind.value;
    form.querySelector("#decisionTrigger").hidden = !kind;
    form.elements.trigger_value.disabled = !kind;
    form.elements.trigger_value.required = Boolean(kind);
    if (!kind) form.elements.trigger_value.value = "";
    form.querySelector("#decisionTriggerLabel").textContent =
      kind === "weight_above" ? "Weight (% of total portfolio)" : "Price ($)";
  });
}

export function baselineSummary({ ticker, quote, spy, esc, money }) {
  return (
    [
      [ticker, quote],
      ["SPY", spy],
    ]
      .map(([name, item]) => {
        const stamp = item?.as_of || item?.timestamp;
        const date =
          stamp && /^\d{4}-\d{2}-\d{2}/.test(stamp)
            ? new Intl.DateTimeFormat("en-US", {
                year: "numeric",
                month: "short",
                day: "numeric",
                timeZone: "UTC",
              }).format(new Date(stamp.slice(0, 10) + "T12:00:00Z"))
            : "Date unavailable";
        return (
          `<p><strong>` +
          `${esc(name)}` +
          `: ` +
          `${item?.price == null ? "Unavailable" : money(Number(item.price), 2)}` +
          `</strong><small>` +
          `${esc(date)}` +
          ` · ` +
          `${esc(item?.source || "Source unavailable")}` +
          `</small></p>`
        );
      })
      .join("") +
    '<p class="help">These are dated baselines for later comparison, not live execution prices.</p>'
  );
}
