// Checkable Option Cards with code-verified pretrade() math and verbatim source quotes.
const cardStates = new WeakMap();

export function optionCards({ options = [], ticker = "", esc, money }) {
  if (!Array.isArray(options) || !options.length) return "";
  return (
    `<section class="option-cards-section" aria-label="Decision options">` +
    `<div class="option-cards-head"><div><span class="brief-eyebrow">${esc(ticker)} · DECISION OPTIONS</span>` +
    `<h3>Your options</h3><p class="help">Check an option to apply or discuss it, or check two to compare them in Group.</p></div></div>` +
    `<div class="option-cards-grid">${options.map((opt) => {
      const p = opt.pretrade;
      const mathSummary = p
        ? `Weight: ${Number(p.before_weight).toFixed(1)}% → ${Number(p.after_weight).toFixed(1)}% · ${p.broker} / ${p.account} · ${p.shares} sh @ ${money(Number(p.price), 2)}` +
          (p.realized_gain != null ? ` · Est. gain: ${money(Number(p.realized_gain), 2)}` : ` · ${p.tax}`)
        : "";
      return (
        `<article class="option-card" data-option-id="${esc(opt.id)}">` +
        `<div class="option-card-top">` +
        `<label class="option-card-check"><input type="checkbox" data-toggle-option="${esc(opt.id)}"><span>Option ${esc(opt.id)}</span></label>` +
        `${opt.recommended ? '<span class="badge badge-neutral option-rec-badge">Recommended</span>' : ""}` +
        `</div>` +
        `<h4>${esc(opt.title)}</h4>` +
        `<p class="option-card-why">${esc(opt.why)}</p>` +
        `<div class="option-proof-chips">` +
        `${p ? `<button type="button" class="pill-btn option-proof-btn" data-option-proof="${esc(opt.id)}:math" aria-expanded="false">Compare math ▾</button>` : ""}` +
        `${opt.source_verified && opt.source_quote ? `<button type="button" class="pill-btn option-proof-btn" data-option-proof="${esc(opt.id)}:source" aria-expanded="false">Check source${opt.source_label ? " (" + esc(opt.source_label) + ")" : ""} ▾</button>` : ""}` +
        `</div>` +
        `${p ? `<div class="option-proof-box" data-proof-box="${esc(opt.id)}:math" hidden><strong>Code-verified pre-trade check</strong><p class="option-math-line">${esc(mathSummary)}</p>${(p.warnings || []).length ? `<ul class="option-math-warnings">${p.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</div>` : ""}` +
        `${opt.trade_error ? `<p class="help option-trade-note">Pre-trade check note: ${esc(opt.trade_error)}</p>` : ""}` +
        `${opt.source_verified && opt.source_quote ? `<div class="option-proof-box is-source" data-proof-box="${esc(opt.id)}:source" hidden><strong>${esc(opt.source_label || "Verified source passage")}</strong><blockquote>${esc(opt.source_quote)}</blockquote></div>` : ""}` +
        `<div class="option-card-actions">` +
        `<button type="button" class="pill-btn" data-discuss-option="${esc(opt.id)}">Discuss</button>` +
        `<button type="button" class="${opt.recommended ? "primary-pill" : "pill-btn"}" data-apply-option="${esc(opt.id)}">Confirm →</button>` +
        `</div>` +
        `</article>`
      );
    }).join("")}</div>` +
    `<div class="option-selection-bar" hidden>` +
    `<div class="option-selection-info"><span data-selection-count></span><span class="option-selection-pills" data-selection-pills></span><button type="button" class="text-button" data-clear-options>Clear</button></div>` +
    `<div class="option-selection-actions"><button type="button" class="pill-btn" data-discuss-selected></button><button type="button" class="primary-pill" data-apply-selected hidden></button></div>` +
    `</div></section>`
  );
}

export function bindOptionCards(root, { options = [], esc, onApplyOption, onDiscussOptions }) {
  const section = root.querySelector(".option-cards-section");
  if (!section || !options.length) return;
  const state = { selected: new Set() };
  cardStates.set(section, state);
  const byId = new Map(options.map((opt) => [opt.id, opt]));

  function syncSelectionBar() {
    const chosen = [...state.selected].map((id) => byId.get(id)).filter(Boolean);
    for (const card of section.querySelectorAll(".option-card")) {
      card.classList.toggle("is-checked", state.selected.has(card.dataset.optionId));
    }
    const bar = section.querySelector(".option-selection-bar");
    bar.hidden = !chosen.length;
    if (!chosen.length) return;
    bar.querySelector("[data-selection-count]").textContent = `${chosen.length} option${chosen.length === 1 ? "" : "s"} selected`;
    bar.querySelector("[data-selection-pills]").innerHTML = chosen.map((o) => `<span class="badge badge-neutral">${esc(o.id)}</span>`).join("");
    const discussBtn = bar.querySelector("[data-discuss-selected]");
    discussBtn.textContent = chosen.length > 1
      ? `Compare ${chosen.map((o) => o.id).join(" & ")} in Group`
      : `Discuss Option ${chosen[0].id}`;
    const applyBtn = bar.querySelector("[data-apply-selected]");
    applyBtn.hidden = chosen.length !== 1;
    if (chosen.length === 1) applyBtn.textContent = `Apply Option ${chosen[0].id} →`;
  }

  section.addEventListener("change", (event) => {
    const cb = event.target.closest("[data-toggle-option]");
    if (!cb) return;
    if (cb.checked) state.selected.add(cb.dataset.toggleOption);
    else state.selected.delete(cb.dataset.toggleOption);
    syncSelectionBar();
  });

  section.addEventListener("click", (event) => {
    const proofBtn = event.target.closest("[data-option-proof]");
    if (proofBtn) {
      const box = section.querySelector(`[data-proof-box="${CSS.escape(proofBtn.dataset.optionProof)}"]`);
      if (!box) return;
      const open = !box.hidden;
      box.hidden = open;
      proofBtn.setAttribute("aria-expanded", String(!open));
      return;
    }
    if (event.target.closest("[data-clear-options]")) {
      state.selected.clear();
      for (const cb of section.querySelectorAll("[data-toggle-option]")) cb.checked = false;
      syncSelectionBar();
      return;
    }
    const applyBtn = event.target.closest("[data-apply-option]");
    if (applyBtn) {
      const opt = byId.get(applyBtn.dataset.applyOption);
      if (opt) onApplyOption?.(opt);
      return;
    }
    if (event.target.closest("[data-apply-selected]")) {
      const opt = byId.get([...state.selected][0]);
      if (opt) onApplyOption?.(opt);
      return;
    }
    const discussBtn = event.target.closest("[data-discuss-option]");
    if (discussBtn) {
      const opt = byId.get(discussBtn.dataset.discussOption);
      if (opt) onDiscussOptions?.([opt]);
      return;
    }
    if (event.target.closest("[data-discuss-selected]")) {
      const chosen = [...state.selected].map((id) => byId.get(id)).filter(Boolean);
      if (chosen.length) onDiscussOptions?.(chosen);
    }
  });
}
