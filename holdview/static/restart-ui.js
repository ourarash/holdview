// Inline Restart Holdview flow matching Proseview's animated Settings > Restart control.
export const RESTART_DONE_KEY = "holdview-restarted-at";

const RESTART_TIP =
  "Restarts the server so code changes take effect, then reloads this page.\n" +
  "- Same workspace, options and port.\n" +
  "- Waits until no agent is working and nothing is left unsaved.";

const RESTART_ARIA =
  "Restarts the server so code changes take effect, then reloads this page. " +
  "Same workspace, options and port. Waits until no agent is working and nothing is left unsaved.";

// Tracks an in-flight restart so reopening Settings or toggling the menu keeps UI in sync.
let activeRestart = null;

export function pageSessionToken() {
  return document.querySelector('meta[name="holdview-session"]')?.content || "";
}

export function announceRestarted(toast) {
  let at = 0;
  try {
    at = Number(sessionStorage.getItem(RESTART_DONE_KEY)) || 0;
    sessionStorage.removeItem(RESTART_DONE_KEY);
  } catch {}
  if (at && Date.now() - at < 60000 && typeof toast === "function") {
    toast("Holdview restarted.");
  }
}

export function restartRowHtml({ idPrefix = "restartHoldview", compact = false } = {}) {
  return (
    `<div class="restart-row${compact ? " is-compact" : ""}" id="${idPrefix}Row">` +
    `<div class="restart-row-head">` +
    `<span class="restart-label">Restart Holdview` +
    `<span class="restart-info-tip" tabindex="0" role="img" aria-label="${RESTART_ARIA}" title="${RESTART_TIP}">i</span>` +
    `</span>` +
    `<span class="restart-actions">` +
    `<button type="button" id="${idPrefix}Btn" class="restart-plain-btn" data-restart-btn>Restart</button>` +
    `</span>` +
    `</div>` +
    `<span id="${idPrefix}Msg" class="restart-status" data-restart-msg role="status" aria-live="polite"></span>` +
    `</div>`
  );
}

function restartSpinnerSvg() {
  return (
    '<svg class="hv-restart-spinner" viewBox="0 0 16 16" aria-hidden="true" focusable="false">' +
    '<circle class="hv-restart-track" cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.75"></circle>' +
    '<circle class="hv-restart-arc" cx="8" cy="8" r="6" fill="none" stroke="currentColor" stroke-width="1.75"></circle>' +
    "</svg>"
  );
}

function restartCheckSvg() {
  return (
    '<svg class="hv-restart-check" viewBox="0 0 16 16" aria-hidden="true" focusable="false">' +
    '<path class="hv-restart-check-path" d="M3.5 8.5l3 3 6-6.5" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"></path>' +
    "</svg>"
  );
}

function setRestartButtonVisual(btn, state) {
  if (!btn) return;
  if (state === "restarting") {
    btn.disabled = true;
    btn.setAttribute("aria-busy", "true");
    btn.classList.add("hv-restarting");
    btn.classList.remove("is-ready");
    btn.innerHTML = restartSpinnerSvg() + "<span>Restarting</span>";
    return;
  }
  if (state === "ready") {
    btn.disabled = true;
    btn.removeAttribute("aria-busy");
    btn.classList.add("hv-restarting", "is-ready");
    btn.innerHTML = restartCheckSvg() + "<span>Back online</span>";
    return;
  }
  btn.disabled = false;
  btn.removeAttribute("aria-busy");
  btn.classList.remove("hv-restarting", "is-ready");
  btn.textContent = "Restart";
}

function swapText(el, text) {
  if (!el || el.textContent === text) return;
  el.textContent = text;
  el.classList.remove("hv-restart-msg-swap");
  void el.offsetWidth;
  el.classList.add("hv-restart-msg-swap");
}

function syncAllRows() {
  document.querySelectorAll(".restart-row").forEach((row) => {
    const btn = row.querySelector("[data-restart-btn]");
    const msg = row.querySelector("[data-restart-msg]");
    if (!activeRestart) {
      setRestartButtonVisual(btn, "idle");
      return;
    }
    setRestartButtonVisual(btn, activeRestart.buttonState);
    if (msg) {
      if (activeRestart.animate) swapText(msg, activeRestart.rowMsg);
      else {
        msg.classList.remove("hv-restart-msg-swap");
        msg.textContent = activeRestart.rowMsg;
      }
    }
  });
}

function showRestartPill(state, title, phase) {
  let pill = document.getElementById("hvRestartPill");
  if (!pill) {
    pill = document.createElement("div");
    pill.id = "hvRestartPill";
    pill.className = "hv-restart-pill";
    pill.setAttribute("role", "status");
    pill.setAttribute("aria-live", "polite");
    if (typeof pill.showPopover === "function") {
      pill.setAttribute("popover", "manual");
    }
    pill.innerHTML =
      '<span class="hv-restart-pill-icon" aria-hidden="true"></span>' +
      '<span class="hv-restart-pill-copy">' +
      '<span class="hv-restart-pill-title"></span>' +
      '<span class="hv-restart-pill-phase"></span>' +
      "</span>";
    document.body.append(pill);
  }
  const isReady = state === "ready";
  const wasReady = pill.dataset.state === "ready";
  pill.dataset.state = state;
  pill.classList.toggle("is-ready", isReady);
  const icon = pill.querySelector(".hv-restart-pill-icon");
  if (icon && (icon.childElementCount === 0 || isReady !== wasReady)) {
    icon.innerHTML = isReady ? restartCheckSvg() : restartSpinnerSvg();
  }
  const titleEl = pill.querySelector(".hv-restart-pill-title");
  if (titleEl && titleEl.textContent !== title) titleEl.textContent = title;
  const phaseEl = pill.querySelector(".hv-restart-pill-phase");
  swapText(phaseEl, phase || "");
  if (typeof pill.showPopover === "function") {
    try {
      if (!pill.matches(":popover-open")) pill.showPopover();
    } catch {
      pill.classList.add("is-open");
    }
  } else {
    pill.classList.add("is-open");
  }
}

export function keepRestartPillOnTop() {
  const pill = document.getElementById("hvRestartPill");
  if (!pill || typeof pill.showPopover !== "function") return;
  try {
    if (pill.matches(":popover-open")) {
      pill.hidePopover();
      pill.showPopover();
    }
  } catch {}
}

function hideRestartPill() {
  const pill = document.getElementById("hvRestartPill");
  if (!pill) return;
  if (typeof pill.hidePopover === "function") {
    try {
      if (pill.matches(":popover-open")) pill.hidePopover();
    } catch {}
  }
  pill.classList.remove("is-open", "is-ready");
  pill.remove();
}

function confirmRestart(btn, msg) {
  return new Promise((resolve) => {
    if (!btn) {
      resolve(true);
      return;
    }
    const label = btn.textContent;
    const cancel = document.createElement("button");
    cancel.type = "button";
    cancel.className = "restart-plain-btn";
    cancel.dataset.restartCancel = "";
    cancel.textContent = "Cancel";
    const confirm = document.createElement("span");
    confirm.className = "settings-inline-confirm";
    confirm.dataset.restartConfirm = "";
    confirm.append(cancel);
    btn.before(confirm);
    btn.textContent = "Confirm restart";
    btn.classList.add("is-confirming");
    if (msg) {
      msg.classList.remove("hv-restart-msg-swap");
      msg.textContent = "The page reloads when the server is back.";
    }
    let settled = false;
    const close = (ok, refocus) => {
      if (settled) return;
      settled = true;
      window.removeEventListener("keydown", onKey, true);
      document.removeEventListener("pointerdown", onOutside, true);
      btn.removeEventListener("click", onConfirm);
      cancel.removeEventListener("click", onCancel);
      confirm.remove();
      btn.textContent = label;
      btn.classList.remove("is-confirming");
      if (msg && !ok) msg.textContent = "";
      if (refocus) btn.focus({ preventScroll: true });
      resolve(ok);
    };
    const onConfirm = (e) => {
      e.preventDefault();
      e.stopPropagation();
      close(true, false);
    };
    const onCancel = (e) => {
      e.preventDefault();
      e.stopPropagation();
      close(false, true);
    };
    const onKey = (e) => {
      if (e.key !== "Escape") return;
      // Window capture phase so parent menu/dialog stays open.
      e.preventDefault();
      e.stopPropagation();
      close(false, true);
    };
    const onOutside = (e) => {
      if (e.target === btn || confirm.contains(e.target)) return;
      close(false, false);
    };
    btn.addEventListener("click", onConfirm);
    cancel.addEventListener("click", onCancel);
    window.addEventListener("keydown", onKey, true);
    document.addEventListener("pointerdown", onOutside, true);
    btn.focus({ preventScroll: true });
  });
}

export function wireRestartRow(container, { isPhone = () => false } = {}) {
  if (!container || container.dataset.restartWired === "1") return;
  const btn = container.querySelector("[data-restart-btn]");
  const msg = container.querySelector("[data-restart-msg]");
  if (!btn) return;
  container.dataset.restartWired = "1";

  // Reflect an active restart immediately if this row mounts mid-restart (e.g., Settings reopened).
  if (activeRestart) {
    setRestartButtonVisual(btn, activeRestart.buttonState);
    if (msg) msg.textContent = activeRestart.rowMsg;
  }

  const say = (text, animate = false) => {
    if (!msg) return;
    if (animate) swapText(msg, text);
    else {
      msg.classList.remove("hv-restart-msg-swap");
      msg.textContent = text;
    }
  };

  btn.addEventListener("click", async () => {
    if (activeRestart || btn.classList.contains("is-confirming")) return;
    const probe = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(probe);
    if (probe.defaultPrevented) {
      say("Save or discard your unsaved edits first.");
      return;
    }
    if (!(await confirmRestart(btn, msg))) return;

    activeRestart = { buttonState: "restarting", rowMsg: "Restarting…", animate: false };
    syncAllRows();

    const token = pageSessionToken();
    let data;
    try {
      const response = await fetch("/api/restart", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Holdview-Session": token,
        },
        body: "{}",
      });
      data = await response.json();
    } catch {
      data = { ok: false, error: "Could not reach Holdview." };
    }
    if (!data || !data.ok) {
      activeRestart = null;
      syncAllRows();
      hideRestartPill();
      say((data && data.error) || "Could not restart.");
      return;
    }

    const started = Date.now();
    const sessionUrl = "/api/session?token=" + encodeURIComponent(token);
    let phase = "";
    const setPhase = (nextPhase, rowMsg, pillTitle, pillPhase, buttonState = "restarting") => {
      if (phase === nextPhase) return;
      phase = nextPhase;
      activeRestart = { buttonState, rowMsg, animate: true };
      syncAllRows();
      showRestartPill(nextPhase === "ready" ? "ready" : "restarting", pillTitle, pillPhase);
    };

    setPhase("stopping", "Stopping server…", "Restarting Holdview", "Stopping server…");
    const reducedMotion = Boolean(
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    );

    const poll = async () => {
      let disconnected = false;
      try {
        const response = await fetch(sessionUrl, { cache: "no-store" });
        const state = response.ok ? await response.json() : null;
        if (state && state.ok && state.current === false) {
          setPhase("ready", "Back online — reloading…", "Back online", "Reloading…", "ready");
          try {
            sessionStorage.setItem(RESTART_DONE_KEY, String(Date.now()));
          } catch {}
          setTimeout(() => {
            document.documentElement.classList.add("hv-reloading");
            setTimeout(() => location.reload(), reducedMotion ? 0 : 120);
          }, reducedMotion ? 160 : 380);
          return;
        }
      } catch {
        disconnected = true;
      }
      if ((disconnected || Date.now() - started >= 1200) && phase === "stopping") {
        setPhase("starting", "Starting server…", "Restarting Holdview", "Starting server…");
      }
      if (Date.now() - started > 60000) {
        activeRestart = null;
        syncAllRows();
        hideRestartPill();
        say(
          isPhone()
            ? "Holdview did not come back. Start it again on your Mac."
            : "Holdview did not come back. Check the Terminal it runs in.",
        );
        return;
      }
      setTimeout(poll, 350);
    };
    setTimeout(poll, 300);
  });
}

export function setupRestartUI({ state, toast }) {
  announceRestarted(toast);
  const row = document.querySelector("#restartHoldviewRow");
  if (row) {
    wireRestartRow(row, { isPhone: () => Boolean(state.data?.remote?.phone) });
  }
}
