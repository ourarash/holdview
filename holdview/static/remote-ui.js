export function setupRemoteUI({ state, api, esc, modal, toast }) {
  const $ = (s) => document.querySelector(s);

  function onPhone() {
    return !!state.data?.remote?.phone || location.hostname.endsWith(".ts.net");
  }

  function visitTime(ms) {
    const when = new Date(ms);
    const time = when.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    const today = new Date();
    const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
    if (when.toDateString() === today.toDateString()) return "today at " + time;
    if (when.toDateString() === yesterday.toDateString()) return "yesterday at " + time;
    return when.toLocaleDateString([], { month: "short", day: "numeric" }) + " at " + time;
  }

  function statusText(remote) {
    if (!remote?.enabled) return "Remote mode is off";
    if (Number(remote.phones || 0) > 0) return "Phone connected now";
    if (typeof remote.last_seen === "number") {
      return "Last phone visit " + visitTime(Math.round(remote.last_seen * 1000));
    }
    return "No phone yet";
  }

  async function copyText(text, doneMessage) {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const field = document.createElement("textarea");
      field.value = text;
      field.style.cssText = "position:fixed;opacity:0";
      document.body.append(field);
      field.select();
      const copied = document.execCommand("copy");
      field.remove();
      if (!copied) throw Error("Clipboard unavailable. Copy: " + text);
    }
    toast(doneMessage);
  }

  function setPopover(open) {
    const badge = $("#remoteBadge");
    const popover = $("#remotePopover");
    if (!badge || !popover) return;
    if (open) sync();
    popover.hidden = !open;
    badge.setAttribute("aria-expanded", open ? "true" : "false");
  }

  function sync() {
    const wrap = $("#remoteBadgeWrap");
    const badge = $("#remoteBadge");
    if (!wrap || !badge) return;
    const remote = state.data?.remote;
    wrap.hidden = !remote?.enabled || onPhone();
    if (wrap.hidden) {
      const popover = $("#remotePopover");
      if (popover) popover.hidden = true;
      return;
    }
    const live = Number(remote.phones || 0) > 0;
    const status = statusText(remote);
    badge.classList.toggle("is-live", live);
    badge.title = "Connect phone · " + status;
    const line = $("#remotePopoverStatus");
    if (line) {
      line.textContent = status;
      line.classList.toggle("is-live", live);
    }
    const urlEl = $("#remotePopoverUrl");
    if (urlEl) urlEl.textContent = (remote.url || "").replace(/^https:\/\//, "");
  }

  async function openQrModal() {
    setPopover(false);
    if (onPhone()) return;
    const remote = state.data?.remote;
    if (!remote?.enabled) {
      const workspace = state.data?.workspace;
      const cmd = "uv run --extra claude holdview" +
        (workspace ? " --data '" + workspace.replaceAll("'", "'\\''") + "'" : "") + " serve --remote";
      modal(
        "Connect phone",
        `<p>Start Holdview with Tailscale remote access to open your workspace securely from your phone.</p>` +
          `<div class="remote-qr-url-row"><code class="remote-qr-url">${esc(cmd)}</code>` +
          `<button type="button" class="pill-btn" data-action="copy-remote-cmd">Copy command</button></div>` +
          `<p class="help">Requires Tailscale signed into the same account on both your Mac and phone, ` +
          `with MagicDNS and HTTPS Certificates turned on.</p>`,
      );
      const copyBtn = document.querySelector('[data-action="copy-remote-cmd"]');
      if (copyBtn) copyBtn.onclick = () => copyText(cmd, "Command copied");
      return;
    }
    const data = await api("/api/remote");
    const live = Number(data.phones || 0) > 0;
    const status = statusText(data);
    modal(
      "Connect phone",
      `<div class="remote-qr-layout">` +
        `<div class="remote-qr-box" id="remoteQrBox"></div>` +
        `<div class="remote-qr-meta">` +
        `<p class="remote-popover-status ${live ? "is-live" : ""}">${esc(status)}</p>` +
        `<p class="settings-note">Scan this with your phone’s camera while Tailscale is on, ` +
        `then add the page to the Home Screen. It only saves typing the address; it is not a login.</p>` +
        `<div class="remote-qr-url-row"><code class="remote-qr-url">${esc(data.url || "")}</code>` +
        `<button type="button" class="pill-btn" id="copyRemoteQrUrl">Copy link</button></div>` +
        `<p class="help">To cut off a lost phone, remove it in the ` +
        `<a href="https://login.tailscale.com/admin/machines" target="_blank" ` +
        `rel="noopener noreferrer">Tailscale admin console</a>.</p>` +
        `</div></div>`,
    );
    const box = $("#remoteQrBox");
    if (box && data.qr) box.innerHTML = data.qr;
    const copyBtn = $("#copyRemoteQrUrl");
    if (copyBtn) copyBtn.onclick = () => copyText(data.url || "", "Phone link copied");
  }

  function handleAction(action) {
    if (action === "connect-phone-popover") {
      const popover = $("#remotePopover");
      setPopover(popover ? popover.hidden : false);
      return true;
    }
    if (action === "connect-phone") {
      void openQrModal();
      return true;
    }
    if (action === "copy-remote-url") {
      const url = state.data?.remote?.url;
      if (url) void copyText(url, "Phone link copied");
      setPopover(false);
      return true;
    }
    return false;
  }

  document.addEventListener("click", (event) => {
    const popover = $("#remotePopover");
    if (!popover || popover.hidden) return;
    if (!event.target.closest("#remoteBadgeWrap")) setPopover(false);
  });

  document.addEventListener("keydown", (event) => {
    const popover = $("#remotePopover");
    if (event.key === "Escape" && popover && !popover.hidden) {
      setPopover(false);
      $("#remoteBadge")?.focus();
    }
  });

  return { sync, openQrModal, handleAction };
}
