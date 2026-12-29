import { keepRestartPillOnTop, restartRowHtml, wireRestartRow } from "./restart-ui.js";

const WIDTH_KEY = "holdview-settings-width";
const HEIGHT_KEY = "holdview-settings-height";
const TABS = [
  ["general", "General"],
  ["goals", "Goals & policy"],
  ["accounts", "Accounts"],
  ["appearance", "Appearance"],
];

const POLICY_QUESTIONS = [
  ["How long do you plan to keep this money invested?", "horizon", "For example: at least 10 years"],
  ["Will you need to take money out soon?", "cash_needs", "For example: no planned withdrawals this year"],
  ["Do you have a mix of investments in mind?", "target_allocation", "For example: mostly funds, with some individual stocks"],
  ["What kind of loss would make you reconsider?", "loss_tolerance", "Describe a drop that would concern you"],
];

const KNOWN_POLICY = (value) =>
  value && !["unknown", "not specified", "i'm not sure yet"].includes(String(value).trim().toLowerCase())
    ? String(value)
    : "";

export function setupSettingsModal({ state, api, esc, refresh, toast, onThemeChange, onImport }) {
  let dialog = null;
  let activeTab = "general";
  let dirty = false;
  let saving = false;
  let pendingClose = false;
  let returnFocus = null;
  let savedTimer = null;

  const $ = (sel, root = document) => root.querySelector(sel);

  function loadSize(el) {
    try {
      const w = Number(localStorage.getItem(WIDTH_KEY));
      const h = Number(localStorage.getItem(HEIGHT_KEY));
      if (w >= 520) el.style.setProperty("--settings-width", `${w}px`);
      if (h >= 380) el.style.setProperty("--settings-height", `${h}px`);
    } catch {}
  }

  function wireResize(el) {
    const startDrag = (mode, event) => {
      event.preventDefault();
      const page = $(".settings-page", el);
      const rect = page.getBoundingClientRect();
      const startX = event.clientX;
      const startY = event.clientY;
      const handle = event.currentTarget;
      handle.classList.add("is-dragging");
      handle.setPointerCapture?.(event.pointerId);

      const onMove = (e) => {
        if (mode === "w" || mode === "both") {
          const w = Math.max(520, Math.min(window.innerWidth - 32, Math.round(rect.width + (e.clientX - startX) * 2)));
          el.style.setProperty("--settings-width", `${w}px`);
        }
        if (mode === "h" || mode === "both") {
          const h = Math.max(380, Math.min(window.innerHeight - 32, Math.round(rect.height + (e.clientY - startY) * 2)));
          el.style.setProperty("--settings-height", `${h}px`);
        }
      };
      const onEnd = () => {
        handle.classList.remove("is-dragging");
        window.removeEventListener("pointermove", onMove);
        window.removeEventListener("pointerup", onEnd);
        window.removeEventListener("pointercancel", onEnd);
        try {
          const finalRect = page.getBoundingClientRect();
          if (mode === "w" || mode === "both") localStorage.setItem(WIDTH_KEY, String(Math.round(finalRect.width)));
          if (mode === "h" || mode === "both") localStorage.setItem(HEIGHT_KEY, String(Math.round(finalRect.height)));
        } catch {}
      };
      window.addEventListener("pointermove", onMove);
      window.addEventListener("pointerup", onEnd);
      window.addEventListener("pointercancel", onEnd);
    };

    for (const [sel, mode] of [
      [".settings-resize", "w"],
      [".settings-resize-height", "h"],
      [".settings-resize-corner", "both"],
    ]) {
      const handle = $(sel, el);
      if (!handle) continue;
      handle.addEventListener("pointerdown", (e) => startDrag(mode, e));
      handle.addEventListener("dblclick", () => {
        if (mode === "w" || mode === "both") {
          el.style.removeProperty("--settings-width");
          try { localStorage.removeItem(WIDTH_KEY); } catch {}
        }
        if (mode === "h" || mode === "both") {
          el.style.removeProperty("--settings-height");
          try { localStorage.removeItem(HEIGHT_KEY); } catch {}
        }
      });
    }
  }

  function ensureDialog() {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.id = "settingsDialog";
    dialog.className = "settings-dialog";
    dialog.setAttribute("aria-labelledby", "settingsTitle");
    dialog.innerHTML =
      `<section class="settings-page" aria-labelledby="settingsTitle">` +
      `<div class="settings-resize" role="separator" aria-orientation="vertical" aria-label="Settings width" title="Drag to change width. Double-click to reset."></div>` +
      `<div class="settings-resize-height" role="separator" aria-orientation="horizontal" aria-label="Settings height" title="Drag to change height. Double-click to reset."></div>` +
      `<div class="settings-resize-corner" aria-hidden="true" title="Drag to change size. Double-click to reset."></div>` +
      `<div class="settings-head">` +
      `<h2 id="settingsTitle">Settings</h2>` +
      `<span class="settings-head-actions">` +
      `<button type="button" id="settingsSaveBtn" class="primary-pill settings-save-btn" disabled>Save changes</button>` +
      `<button type="button" id="settingsCloseBtn" class="settings-close-btn" aria-label="Close settings">&times;</button>` +
      `</span>` +
      `</div>` +
      `<div id="settingsBanner" class="settings-banner" role="status" hidden></div>` +
      `<form id="settingsForm" class="settings-layout" novalidate>` +
      `<div class="settings-tabs" role="tablist" aria-label="Settings sections">` +
      TABS.map(([id, label], idx) =>
        `<button type="button" role="tab" id="settingsTab-${id}" class="settings-tab" data-settings-tab="${id}" ` +
        `aria-selected="${idx === 0 ? "true" : "false"}" aria-controls="settingsPanel-${id}" tabindex="${idx === 0 ? "0" : "-1"}">${esc(label)}</button>`
      ).join("") +
      `</div>` +
      `<div class="settings-body" id="settingsBody"></div>` +
      `</form>` +
      `</section>`;
    document.body.append(dialog);
    loadSize(dialog);
    wireResize(dialog);

    const tabs = dialog.querySelectorAll("[data-settings-tab]");
    tabs.forEach((btn, idx) => {
      btn.addEventListener("click", () => selectTab(btn.dataset.settingsTab));
      btn.addEventListener("keydown", (e) => {
        if (!["ArrowDown", "ArrowUp", "ArrowRight", "ArrowLeft"].includes(e.key)) return;
        e.preventDefault();
        const dir = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : -1;
        const next = tabs[(idx + dir + tabs.length) % tabs.length];
        selectTab(next.dataset.settingsTab);
        next.focus();
      });
    });

    $("#settingsSaveBtn", dialog).addEventListener("click", () => void save());
    $("#settingsCloseBtn", dialog).addEventListener("click", () => requestClose());

    const form = $("#settingsForm", dialog);
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      if (dirty && !saving) void save();
    });
    form.addEventListener("input", (e) => {
      if (e.target.closest("[data-settings-local]")) return;
      markDirty();
    });
    form.addEventListener("change", (e) => {
      if (e.target.closest("[data-settings-local]")) return;
      // Focusing "Keep editing" blurs the active input and fires change; keep the discard banner open.
      if (dirty && pendingClose) return;
      markDirty();
    });
    form.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && dirty && !saving) {
        e.preventDefault();
        void save();
      }
    });

    dialog.addEventListener("click", (e) => {
      if (e.target === dialog) requestClose();
    });
    dialog.addEventListener("keydown", (e) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      e.preventDefault();
      requestClose();
    });
    dialog.addEventListener("cancel", (e) => {
      // Intercept native Esc so we can guard unsaved changes inline.
      e.preventDefault();
      requestClose();
    });
    return dialog;
  }

  function setBanner(html, { isError = false } = {}) {
    if (!dialog) return;
    const banner = $("#settingsBanner", dialog);
    if (!html) {
      banner.hidden = true;
      banner.classList.remove("is-error");
      banner.innerHTML = "";
      return;
    }
    banner.innerHTML = html;
    banner.classList.toggle("is-error", isError);
    banner.hidden = false;
  }

  function updateSaveButton(label = "Save changes") {
    if (!dialog) return;
    const btn = $("#settingsSaveBtn", dialog);
    btn.textContent = label;
    btn.disabled = saving || !dirty;
  }

  function markDirty() {
    clearTimeout(savedTimer);
    dirty = true;
    pendingClose = false;
    setBanner("");
    updateSaveButton("Save changes");
  }

  function selectTab(tab) {
    activeTab = TABS.some(([id]) => id === tab) ? tab : "general";
    if (!dialog) return;
    dialog.querySelectorAll("[data-settings-tab]").forEach((btn) => {
      const selected = btn.dataset.settingsTab === activeTab;
      btn.setAttribute("aria-selected", String(selected));
      btn.tabIndex = selected ? 0 : -1;
    });
    dialog.querySelectorAll("[data-settings-panel]").forEach((panel) => {
      panel.hidden = panel.dataset.settingsPanel !== activeTab;
    });
  }

  function renderBody() {
    const s = state.data?.setup || { policy: {}, caps: {}, accounts: [], tax_preferences: {} };
    const cfg = state.data?.portfolio?.settings || {};
    const caps = state.data?.capabilities || {};
    const theme = document.documentElement.dataset.theme || "graphite-dark";
    const remote = state.data?.remote;
    const remoteEnabled = Boolean(remote?.enabled && !remote?.phone);
    const cacheAt = state.data?.startup_cache?.saved_at;
    const defaultAgent = cfg.default_agent || "codex";
    const priceSource = cfg.price_source || "local";

    const generalPanel =
      `<div id="settingsPanel-general" data-settings-panel="general" role="tabpanel" aria-labelledby="settingsTab-general">` +
      `<h3 class="settings-section-title">Server</h3>` +
      restartRowHtml({ idPrefix: "settingsRestartHoldview" }) +
      `<section id="settingsRemoteSection" class="settings-remote-section" ${remoteEnabled ? "" : "hidden"}>` +
      `<h3 class="settings-section-title">On your phone</h3>` +
      `<div class="settings-remote-grid">` +
      `<div id="settingsRemoteQr" class="settings-remote-qr"></div>` +
      `<div>` +
      `<p class="settings-note" style="margin-top:0">Scan with your phone’s camera while Tailscale is on, then add Holdview to your Home Screen.</p>` +
      `<p id="settingsRemoteUrl" class="settings-unit" style="word-break:break-all"></p>` +
      `<p id="settingsRemoteSeen" class="settings-unit"></p>` +
      `<button type="button" class="pill-btn" id="settingsCopyRemoteUrl" style="margin-top:8px">Copy link</button>` +
      `</div></div></section>` +
      `<h3 class="settings-section-title">Review defaults</h3>` +
      `<div class="settings-row">` +
      `<label for="set_first_review">First reviews per session<span class="settings-hint">How many unreviewed holdings each weekly session suggests.</span></label>` +
      `<span class="settings-field"><input id="set_first_review" name="first_review_per_session" type="number" class="settings-input" min="1" max="20" step="1" value="${esc(cfg.first_review_per_session ?? 5)}"> <span class="settings-unit">holdings</span></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_max_review_days">Review cadence<span class="settings-hint">Default days before a decided holding is due for another check.</span></label>` +
      `<span class="settings-field"><input id="set_max_review_days" name="max_review_days" type="number" class="settings-input" min="1" max="3650" step="1" value="${esc(cfg.max_review_days ?? 90)}"> <span class="settings-unit">days</span></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_minor_pct">Quiet small positions<span class="settings-hint">Routine filings and alerts below this portfolio weight stay quiet. Set 0 to show all.</span></label>` +
      `<span class="settings-field"><input id="set_minor_pct" name="minor_position_pct" type="number" class="settings-input" min="0" max="50" step="any" value="${esc(cfg.minor_position_pct ?? 1.5)}"> <span class="settings-unit">%</span></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_tax_notice">Long-term tax notice<span class="settings-hint">Warn when short-term lots are within this many days of turning long-term.</span></label>` +
      `<span class="settings-field"><input id="set_tax_notice" name="tax_long_term_notice_days" type="number" class="settings-input" min="1" max="365" step="1" value="${esc(cfg.tax_long_term_notice_days ?? 30)}"> <span class="settings-unit">days</span></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_price_move">Price move alert<span class="settings-hint">Highlight single-day or session price moves beyond this threshold.</span></label>` +
      `<span class="settings-field"><input id="set_price_move" name="price_move_pct" type="number" class="settings-input" min="0.1" max="100" step="any" value="${esc(cfg.price_move_pct ?? 5)}"> <span class="settings-unit">%</span></span>` +
      `</div>` +
      `<h3 class="settings-section-title">Data &amp; agents</h3>` +
      `<div class="settings-row">` +
      `<label for="set_default_agent">Default agent<span class="settings-hint">Used when starting new briefs, reviews, and discussions.</span></label>` +
      `<span class="settings-field"><select id="set_default_agent" name="default_agent" class="settings-input">` +
      [["codex", "Codex"], ["claude", "Claude"], ["agy", "Agy"]].map(([v, l]) =>
        `<option value="${v}"${defaultAgent === v ? " selected" : ""}>${l}</option>`
      ).join("") +
      `</select></span></div>` +
      `<div class="settings-row">` +
      `<label for="set_price_source">Default price source<span class="settings-hint">Provider used for price chart history and refreshes.</span></label>` +
      `<span class="settings-field"><select id="set_price_source" name="price_source" class="settings-input">` +
      [
        ["local", "Local CSV only"],
        ["yahoo", "Yahoo Finance"],
        ["tiingo", caps.tiingo ? "Tiingo" : "Tiingo (no API key)"],
        ["fmp", caps.fmp ? "FMP" : "FMP (no API key)"],
      ].map(([v, l]) =>
        `<option value="${v}"${priceSource === v ? " selected" : ""}>${l}</option>`
      ).join("") +
      `</select></span></div>` +
      `<div class="settings-row">` +
      `<label for="set_timezone">Time zone<span class="settings-hint">IANA zone used for dates, market radar, and review stamps.</span></label>` +
      `<span class="settings-field"><input id="set_timezone" name="timezone" type="text" class="settings-input is-medium" value="${esc(cfg.timezone || "America/Los_Angeles")}"></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_sec_ua">SEC contact (User-Agent)<span class="settings-hint">Name and email sent with public EDGAR filing requests. Leave blank to pause filing downloads.</span></label>` +
      `<span class="settings-field"><input id="set_sec_ua" name="sec_user_agent" type="text" class="settings-input is-medium" placeholder="Your Name you@example.com" value="${esc(cfg.sec_user_agent || "")}"></span>` +
      `</div>` +
      `<details class="settings-advanced"><summary>Advanced</summary>` +
      `<div class="settings-row"><span class="settings-label">Workspace folder</span><span class="settings-unit" style="word-break:break-all">${esc(state.data?.workspace || "")}</span></div>` +
      `<div class="settings-row"><span class="settings-label">Config files</span><span class="settings-unit"><code>settings.md</code> · <code>AGENTS.md</code> · <code>accounts.csv</code></span></div>` +
      (cacheAt ? `<div class="settings-row"><span class="settings-label">Startup cache</span><span class="settings-unit">Saved ${esc(new Date(cacheAt).toLocaleString())}</span></div>` : "") +
      `</details>` +
      `</div>`;

    const goalsPanel =
      `<div id="settingsPanel-goals" data-settings-panel="goals" role="tabpanel" aria-labelledby="settingsTab-goals" hidden>` +
      `<p class="settings-note">Saved to <code>AGENTS.md</code> so briefs, reviews, and Option Cards reflect your real constraints. Leave anything blank if you’re unsure—we keep it explicitly unknown.</p>` +
      `<div class="settings-row">` +
      `<label for="set_tax_pref">Tax preference for rebalancing</label>` +
      `<span class="settings-field"><select id="set_tax_pref" name="tax_preference" class="settings-input" style="max-width:340px">` +
      `<option value="">Not specified</option>` +
      Object.entries(s.tax_preferences || {}).map(([k, label]) =>
        `<option value="${esc(k)}"${s.tax_preference === k ? " selected" : ""}>${esc(label)}</option>`
      ).join("") +
      `</select></span></div>` +
      POLICY_QUESTIONS.map(([label, name, example]) =>
        `<div class="settings-row is-stacked">` +
        `<label for="set_${name}">${esc(label)}</label>` +
        `<input id="set_${name}" name="${name}" type="text" class="settings-input is-text" placeholder="${esc(example)}" value="${esc(KNOWN_POLICY(s.policy?.[name]))}">` +
        `<div class="settings-goal-footer">` +
        `<button type="button" class="setup-unsure" data-unsure="${name}">I'm not sure yet</button>` +
        `<span class="help" id="settings-unknown-${name}" aria-live="polite"></span>` +
        `</div></div>`
      ).join("") +
      `<h3 class="settings-section-title">Concentration thresholds</h3>` +
      `<div class="settings-row">` +
      `<label for="set_pos_cap">Flag a single position above<span class="settings-hint">Workspace default, not a hard trade rule.</span></label>` +
      `<span class="settings-field"><input id="set_pos_cap" name="position_cap_pct" type="number" class="settings-input" min="0.01" max="100" step="any" value="${esc(s.caps?.position_cap_pct ?? 15)}"> <span class="settings-unit">% of total</span></span>` +
      `</div>` +
      `<div class="settings-row">` +
      `<label for="set_sector_cap">Flag a sector above<span class="settings-hint">Measured as share of single-stock holdings.</span></label>` +
      `<span class="settings-field"><input id="set_sector_cap" name="stock_sector_cap_pct" type="number" class="settings-input" min="0.01" max="100" step="any" value="${esc(s.caps?.stock_sector_cap_pct ?? 40)}"> <span class="settings-unit">% of single stocks</span></span>` +
      `</div>` +
      `</div>`;

    const accountsPanel =
      `<div id="settingsPanel-accounts" data-settings-panel="accounts" role="tabpanel" aria-labelledby="settingsTab-accounts" hidden>` +
      (s.accounts?.length
        ? `<p class="settings-note">Account types (Taxable / IRA) come from your broker imports. Names and ownership labels are saved to <code>accounts.csv</code>.</p>` +
          s.accounts.map((a, i) =>
            `<div class="settings-account-card">` +
            `<div class="settings-account-head">` +
            `<div><strong>${esc(a.label)}</strong><small>${esc(a.broker)} · ${esc(a.masked)}</small></div>` +
            `<span class="placement-pill ${a.account_type === "IRA" ? "is-ira" : ""}">${a.account_type === "IRA" ? "IRA" : "Taxable"}</span>` +
            `</div>` +
            `<div class="settings-account-fields">` +
            `<label>Nickname for ${esc(a.label)}<input type="text" class="settings-input" name="account_${i}" aria-label="${esc(a.label)} · ${esc(a.masked)}" value="${esc(a.label)}"></label>` +
            `<label>Owner name for ${esc(a.label)}<input type="text" class="settings-input" name="owner_${i}" aria-label="Owner name for ${esc(a.label)}" value="${esc(a.owner || "")}"></label>` +
            `<label>Belongs to<select class="settings-input" name="owner_group_${i}" aria-label="Ownership for ${esc(a.label)}">` +
            [["", "Not set"], ["me", "Me"], ["dependants", "Dependants"]].map(([v, l]) =>
              `<option value="${v}"${a.owner_group === v ? " selected" : ""}>${l}</option>`
            ).join("") +
            `</select></label>` +
            `</div></div>`
          ).join("")
        : `<div class="settings-empty"><p>No accounts imported yet. Import a broker export to manage account names and ownership.</p>` +
          `<button type="button" class="primary-pill" id="settingsImportBtn">Import broker data</button></div>`) +
      `</div>`;

    const appearancePanel =
      `<div id="settingsPanel-appearance" data-settings-panel="appearance" role="tabpanel" aria-labelledby="settingsTab-appearance" hidden>` +
      `<p class="settings-note">Saved immediately in this browser.</p>` +
      `<div class="settings-row is-stacked">` +
      `<span class="settings-label">Color theme</span>` +
      `<div class="settings-theme-grid" data-settings-local="1">` +
      `<button type="button" class="settings-theme-option" data-pick-theme="graphite-dark" aria-pressed="${theme === "graphite-dark"}"><span class="settings-theme-swatch is-dark" aria-hidden="true"></span>Graphite Dark</button>` +
      `<button type="button" class="settings-theme-option" data-pick-theme="graphite-light" aria-pressed="${theme === "graphite-light"}"><span class="settings-theme-swatch is-light" aria-hidden="true"></span>Graphite Light</button>` +
      `</div></div></div>`;

    const body = $("#settingsBody", dialog);
    body.innerHTML = generalPanel + goalsPanel + accountsPanel + appearancePanel;

    wireRestartRow($("#settingsRestartHoldviewRow", dialog), {
      isPhone: () => Boolean(state.data?.remote?.phone),
    });

    const form = $("#settingsForm", dialog);
    body.querySelectorAll("[data-unsure]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const name = btn.dataset.unsure;
        if (form.elements[name]) form.elements[name].value = "";
        const note = $(`#settings-unknown-${name}`, body);
        if (note) note.textContent = "Kept as unknown. You can add this later.";
        markDirty();
      });
    });

    body.querySelectorAll("[data-pick-theme]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const next = btn.dataset.pickTheme;
        onThemeChange?.(next);
        body.querySelectorAll("[data-pick-theme]").forEach((b) => {
          b.setAttribute("aria-pressed", String(b.dataset.pickTheme === next));
        });
      });
    });

    $("#settingsImportBtn", body)?.addEventListener("click", () => {
      closeNow();
      onImport?.();
    });

    if (remoteEnabled) void loadRemoteCard();
    selectTab(activeTab);
  }

  async function loadRemoteCard() {
    if (!dialog) return;
    try {
      const data = await api("/api/remote");
      const qr = $("#settingsRemoteQr", dialog);
      const url = $("#settingsRemoteUrl", dialog);
      const seen = $("#settingsRemoteSeen", dialog);
      const copy = $("#settingsCopyRemoteUrl", dialog);
      if (qr && data.qr) qr.innerHTML = data.qr;
      if (url) url.textContent = data.url || "";
      if (seen) {
        seen.textContent = Number(data.phones || 0) > 0
          ? "Phone connected now."
          : typeof data.last_seen === "number"
            ? "Last visit " + new Date(Math.round(data.last_seen * 1000)).toLocaleString()
            : "No phone connected yet.";
      }
      if (copy) {
        copy.onclick = async () => {
          try {
            await navigator.clipboard.writeText(data.url || "");
            toast("Phone link copied");
          } catch {
            toast("Could not copy link");
          }
        };
      }
    } catch {}
  }

  async function save() {
    if (!dialog || saving) return;
    const form = $("#settingsForm", dialog);
    const data = Object.fromEntries(new FormData(form));
    const s = state.data?.setup || { accounts: [], caps: {} };
    for (const key of ["position_cap_pct", "stock_sector_cap_pct"]) {
      if (data[key] === String(s.caps?.[key] ?? "")) delete data[key];
    }
    if (s.accounts?.length) {
      data.accounts = s.accounts.map((a, i) => ({
        broker: a.broker,
        account: a.account,
        account_type: a.account_type,
        label: data[`account_${i}`],
        owner: data[`owner_${i}`],
        owner_group: data[`owner_group_${i}`],
      }));
    }
    for (const key of Object.keys(data)) {
      if (/^(account|owner|owner_group)_\d+$/.test(key)) delete data[key];
    }
    saving = true;
    setBanner("");
    updateSaveButton("Saving…");
    try {
      await api("/api/settings", data);
      dirty = false;
      pendingClose = false;
      saving = false;
      await refresh(false);
      updateSaveButton("Saved");
      toast("Settings saved");
      savedTimer = setTimeout(() => {
        if (!dirty && !saving) updateSaveButton("Save changes");
      }, 1800);
    } catch (err) {
      saving = false;
      updateSaveButton("Save changes");
      setBanner(`<span>${esc(err?.message || "Could not save settings.")}</span>`, { isError: true });
    }
  }

  function closeNow() {
    if (!dialog) return;
    dirty = false;
    pendingClose = false;
    setBanner("");
    if (dialog.open) dialog.close();
    const target = returnFocus;
    returnFocus = null;
    if (target?.isConnected && typeof target.focus === "function") {
      target.focus({ preventScroll: true });
    }
  }

  function requestClose() {
    if (saving) return;
    if (!dirty) {
      closeNow();
      return;
    }
    if (pendingClose) {
      closeNow();
      return;
    }
    pendingClose = true;
    setBanner(
      `<span>You have unsaved changes.</span>` +
      `<span class="settings-banner-actions">` +
      `<button type="button" class="pill-btn" id="settingsKeepEditingBtn">Keep editing</button>` +
      `<button type="button" class="restart-plain-btn is-confirming" id="settingsDiscardBtn">Discard</button>` +
      `</span>`,
    );
    $("#settingsDiscardBtn", dialog)?.addEventListener("click", () => closeNow());
    $("#settingsKeepEditingBtn", dialog)?.addEventListener("click", () => {
      pendingClose = false;
      setBanner("");
    });
    $("#settingsKeepEditingBtn", dialog)?.focus({ preventScroll: true });
  }

  function open(tab = "general") {
    const el = ensureDialog();
    if (!el.open) returnFocus = document.activeElement;
    activeTab = TABS.some(([id]) => id === tab) ? tab : "general";
    dirty = false;
    saving = false;
    pendingClose = false;
    setBanner("");
    renderBody();
    updateSaveButton("Save changes");
    if (!el.open) el.showModal();
    keepRestartPillOnTop();
    $("#settingsTab-" + activeTab, el)?.focus({ preventScroll: true });
  }

  return { open, close: requestClose, isOpen: () => Boolean(dialog?.open) };
}
