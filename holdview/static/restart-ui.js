// Inline Restart Holdview flow matching Proseview's Settings > Restart control.
export const RESTART_DONE_KEY = "holdview-restarted-at";

const RESTART_TIP =
  "Restarts the server so code changes take effect, then reloads this page.\n" +
  "- Same workspace, options and port.\n" +
  "- Waits until no agent is working and nothing is left unsaved.";

const RESTART_ARIA =
  "Restarts the server so code changes take effect, then reloads this page. " +
  "Same workspace, options and port. Waits until no agent is working and nothing is left unsaved.";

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
    if (msg) msg.textContent = "The page reloads when the server is back.";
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
  const say = (text) => {
    if (msg) msg.textContent = text;
  };
  let busy = false;
  btn.addEventListener("click", async () => {
    if (busy || btn.classList.contains("is-confirming")) return;
    const probe = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(probe);
    if (probe.defaultPrevented) {
      say("Save or discard your unsaved edits first.");
      return;
    }
    if (!(await confirmRestart(btn, msg))) return;
    busy = true;
    btn.disabled = true;
    say("Restarting…");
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
      busy = false;
      btn.disabled = false;
      say((data && data.error) || "Could not restart.");
      return;
    }
    const started = Date.now();
    const sessionUrl = "/api/session?token=" + encodeURIComponent(token);
    const poll = async () => {
      try {
        const response = await fetch(sessionUrl, { cache: "no-store" });
        const state = response.ok ? await response.json() : null;
        if (state && state.ok && state.current === false) {
          try {
            sessionStorage.setItem(RESTART_DONE_KEY, String(Date.now()));
          } catch {}
          location.reload();
          return;
        }
      } catch {}
      if (Date.now() - started > 60000) {
        busy = false;
        btn.disabled = false;
        say(
          isPhone()
            ? "Holdview did not come back. Start it again on your Mac."
            : "Holdview did not come back. Check the Terminal it runs in.",
        );
        return;
      }
      setTimeout(poll, 500);
    };
    setTimeout(poll, 500);
  });
}

export function setupRestartUI({ state, toast }) {
  announceRestarted(toast);
  const row = document.querySelector("#restartHoldviewRow");
  if (row) {
    wireRestartRow(row, { isPhone: () => Boolean(state.data?.remote?.phone) });
  }
}
