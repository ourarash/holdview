import { directionLabel, typeLabel, intervalLabel, duration } from "./claims-language.js";
// Confirm the extracted claim as a short record; edit one part only when needed.
export function claimConfirmation({ cap, proposed, old, evaluateNext = false, esc }) {
  const field = (name, label, value = "", extra = "") =>
    `<label class="form-field">${label}<input name="${name}" value="${esc(value ?? "")}" ${extra}></label>`;
  const select = (name, label, values, value, required = false) =>
    `<label class="form-field">${label}<select name="${name}" aria-label="${esc(label)}" ${required ? "required" : ""}>${values.map((item) => {
      const [key, text] = Array.isArray(item) ? item : [item, item || "Not stated"];
      return `<option value="${esc(key)}" ${key === value ? "selected" : ""}>${esc(text)}</option>`;
    }).join("")}</select></label>`;
  const editor = (key, controls) => `<div class="claim-inline-editor" data-claim-editor="${key}" hidden>${controls}
    <button type="button" class="pill-btn" data-claim-done="${key}">Done</button></div>`;
  const row = (key, title, body, controls) => `<section class="claim-confirm-row" data-claim-row="${key}">
    <div class="claim-confirm-reading"><div><small>${title}</small><p data-claim-summary="${key}">${body}</p></div>
    <button type="button" class="text-button" data-claim-edit="${key}" aria-label="Edit ${title.toLowerCase()}">Edit</button></div>${editor(key, controls)}</section>`;
  const originalTime=proposed.posted_at || "";
  const clock=originalTime.match(/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?/)?.[0].replace(" ","T") || "";
  const zone=originalTime.match(/(Z|[+-]\d{2}:\d{2}|ET|PT|EST|EDT|PST|PDT|UTC|GMT)$/)?.[0].replace("Z","UTC") || "";
  const zones=["","UTC","ET","PT",...(zone && !["UTC","ET","PT"].includes(zone)?[zone]:[])];
  const publishedControls=`<input type="hidden" name="posted_at" value="${esc(originalTime)}"><label class="form-field">Publication date and time<input name="post_clock" aria-label="Publication date and time" type="datetime-local" step="1" value="${esc(clock)}" required></label>`+
    select('source_timezone','Timezone from the source',zones.map(z=>[z,z || 'Choose the source timezone']),zone,true)+`<p class="help">Keep the timezone shown by the original post. A date alone cannot establish a price-tracking start.</p>`;
  return `<form id="claimConfirm" class="claim-form claim-confirm-form" novalidate>
    <p class="help">${evaluateNext ? "Check the author’s claim below. Confirming starts the AI’s source research and evaluation." : "Check that this captures the author’s view. The AI assessment comes after you save it."}</p>
    <section class="claim-confirm-quote"><blockquote data-claim-summary="quote">${esc(proposed.quote || cap.text)}</blockquote>
    <button type="button" class="text-button" data-claim-edit="quote">Correct quote</button>
    ${editor("quote", `<label class="form-field">Exact quote<textarea name="quote" rows="3" required>${esc(proposed.quote || cap.text)}</textarea></label>`)}</section>
    ${row("author", "Source", "", field("author", "Author / username", proposed.author, "required") + field("platform", "Website or app", proposed.platform, 'placeholder="e.g. Reddit or The Motley Fool" required'))}
    ${row("call", "Author’s view", "", field("tickers", "Stock symbols", Array.isArray(proposed.tickers) ? proposed.tickers.join(", ") : proposed.ticker || "", 'placeholder="e.g. NVDA"') +
      `<fieldset class="decision-action-group"><legend>What does the author expect?</legend><div class="decision-actions">${['Long','Short','Avoid','Neutral'].map(key=>`<label class="decision-choice"><input type="radio" name="direction" value="${key}" ${proposed.direction===key?'checked':''} required><span>${directionLabel(key)}</span></label>`).join('')}</div></fieldset>` +
      select("type", "What is the prediction based on?", [["", "Choose a topic"], ...["Fundamental","Technical","Hype","Event"].map((key) => [key,typeLabel(key)])], proposed.type || "", true))}
    ${row("posted", "Published", "", publishedControls)}
    ${row("horizon", "Tracking period", "", `<div class="button-row">${[[1,'weeks','1 week'],[1,'months','1 month'],[3,'months','3 months'],[6,'months','6 months'],[12,'months','1 year'],['','months','Not stated']].map(([n,u,label])=>`<button type="button" class="filter-pill" data-period-count="${n}" data-period-unit="${u}">${label}</button>`).join('')}</div>`+field("horizon_count", "Custom timeframe stated by the author", proposed.vague ? "" : proposed.horizon_count, 'type="number" min="1" max="365"') +
      select("horizon_unit", "Timeframe unit", ["months", "weeks", "days"], proposed.horizon_unit || "months") + '<p class="help">Leave the length blank if the author did not give one. Holdview uses one month for chart calls or six months for other calls and records that assumption.</p>')}
    <div class="claim-stated-details">
    ${row("target", "Price target", "", field("target", "Price target stated by the author", proposed.target, 'type="number" step="any"') + select("target_kind", "Target unit", [["price", "USD"], ["percent", "% change"]], proposed.target_kind || "price") + '<p class="help">A price prediction, such as “will reach $200.” A suggestion to buy below a price is a purchase threshold.</p>')}
    ${row("stop", "Exit threshold (stop)", "", field("stop", "Stop price stated by the author", proposed.stop, 'type="number" step="any" min="0.000001"') + '<p class="help">The price where the author says they would exit, such as “sell if it falls to $120.” This does not place an order.</p>')}
    ${row("benchmark", "Comparison", "", field("benchmark", "Comparison named in the post", proposed.benchmark || "SPY") + '<p class="help">SPY follows the S&amp;P 500 and is the default comparison. Change this only if the post names a different stock or fund to compare with.</p>')}
    ${row("chart", "Chart interval", "", select("chart_interval", "Time covered by each chart candle", ["", "1m", "5m", "15m", "1h", "1d", "1wk", "1mo"].map((key) => [key,intervalLabel(key)]), proposed.chart_interval || "") + '<p class="help">For example, each candle on an hourly chart represents one hour. Leave this blank if the post does not say.</p>')}
    ${row("options", "Options or leverage", "", select("options_mode", "What should be tracked?", [["none", "A stock-price prediction"], ["unscorable", "Options or leverage — save without a price score"], ["underlying", "Only the stock price, excluding option returns"]], proposed.options_mode || "none") + '<p class="help">An option’s return can differ greatly from the stock’s. Holdview cannot score the option itself from stock prices.</p>')}
    ${row("unscorable", "Why there is no price score", "", field("unscorable_reason", "What prevents a price score?", proposed.unscorable_reason || "", 'placeholder="e.g. No stock named, or no prediction about price"'))}
    </div>
    <details class="claim-add-detail"><summary>Add a detail from the post</summary><div class="button-row">
      ${[["target", "Price target"], ["stop", "Exit threshold (stop)"], ["benchmark", "Different comparison"], ["chart", "Chart interval"], ["options", "Options / leverage"], ["unscorable", "Why there is no price score"]]
        .map(([key, label]) => `<button type="button" class="pill-btn" data-claim-edit="${key}">${label}</button>`).join("")}
    </div></details>
    ${!cap.text ? '<label class="study-switch"><input type="checkbox" name="transcription_confirmed" required>I checked this transcription against the screenshot</label>' : ""}
    ${old ? field("correction_reason", "Why are you correcting it?", "", "required") : ""}
    <p class="form-error" role="alert"></p><div class="claim-confirm-footer"><button class="primary-pill">${old ? "Save correction" : evaluateNext ? "Confirm & evaluate" : "Log claim"}</button>
    ${evaluateNext ? '<button class="text-button" type="submit" name="save_only">Save only</button>' : `<span class="help">${old ? "Keeps the original in the history." : "Saves this claim. Choose Evaluate next for the AI’s verdict."}</span>`}</div></form>`;
}

export function bindClaimConfirmation(form) {
  const val = (name) => form.elements[name].value.trim();
  const published = () => {
    if (!val("posted_at")) return "Original post time needed — it won’t be guessed";
    const date = new Date(val("posted_at").replace(" ", "T").replace(/ UTC$/, "Z"));
    return Number.isNaN(date.getTime()) ? val("posted_at") : date.toLocaleString(undefined,
      { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" });
  };
  const summaries = () => ({
    quote: val("quote"),
    author: [val("author") || "Author needed", val("platform") || "Source needed"].join(" · "),
    call: [val("tickers") || "No stock named", directionLabel(val("direction")) || "Author’s view needed",
      typeLabel(val("type")) || "Prediction topic needed"].join(" · "),
    posted: published(),
    horizon: val("horizon_count") ? `${duration(val("horizon_count"),val("horizon_unit"))} · stated by author` :
      `Not stated · track for ${val("type") === "Technical" ? "one month" : "six months"} by default`,
    target: val("target") ? `${val("target_kind") === "price" ? "$" : ""}${val("target")}${val("target_kind") === "percent" ? "%" : ""}` : "Not stated",
    stop: val("stop") ? "$" + val("stop") : "Not stated",
    benchmark: val("benchmark") || "SPY",
    chart: intervalLabel(val("chart_interval")),
    options: { none: "Stock-price prediction", unscorable: "Options or leverage · no price score", underlying: "Tracking only the stock price, excluding option returns" }[val("options_mode")],
    unscorable: val("unscorable_reason") || "No limitation supplied",
  });
  function update() {
    for (const [key, text] of Object.entries(summaries())) form.querySelector(`[data-claim-summary="${key}"]`).textContent = text;
    for (const [key, present] of Object.entries({ target: val("target"), stop: val("stop"), benchmark: val("benchmark") && val("benchmark") !== "SPY", chart: val("chart_interval"), options: val("options_mode") !== "none", unscorable: val("unscorable_reason") })) {
      const row = form.querySelector(`[data-claim-row="${key}"]`);
      row.hidden = !present && row.querySelector("[data-claim-editor]").hidden;
    }
  }
  function edit(key) {
    form.querySelectorAll("[data-claim-editor]").forEach((box) => { box.hidden = box.dataset.claimEditor !== key; });
    const box = form.querySelector(`[data-claim-editor="${key}"]`);
    box.closest("[data-claim-row]")?.removeAttribute("hidden");
    form.querySelector(".claim-add-detail").open = false;
    box.querySelector("input,select,textarea").focus();
    update();
  }
  form.addEventListener("click", (event) => {
    const control = event.target.closest("[data-claim-edit],[data-claim-done]");
    if (!control) return;
    if (control.dataset.claimEdit) edit(control.dataset.claimEdit);
    else { form.querySelector(`[data-claim-editor="${control.dataset.claimDone}"]`).hidden = true; update(); }
  });
  form.addEventListener("input",(e)=>{
    if(['post_clock','source_timezone'].includes(e.target.name)) {
      const clock=val('post_clock'),zone=val('source_timezone');
      form.elements.posted_at.value=clock && zone?clock+(/^[+-]/.test(zone)?zone:' '+zone):'';
    }
    update();
  });
  form.querySelectorAll('[data-period-count]').forEach(button=>button.onclick=()=>{form.elements.horizon_count.value=button.dataset.periodCount;form.elements.horizon_unit.value=button.dataset.periodUnit;update();});
  form.addEventListener("invalid", (event) => {
    const box = event.target.closest("[data-claim-editor]");
    if (box) { box.hidden = false; box.closest("[data-claim-row]")?.removeAttribute("hidden"); }
  }, true);
  update();
  if(!val('direction'))form.querySelector('[data-claim-editor="call"]').hidden=false;
  // Only unresolved required facts appear as inputs on the initial screen.
  form.querySelectorAll("[required]").forEach((input) => {
    if (!input.value) input.closest("[data-claim-editor]")?.removeAttribute("hidden");
  });
}
