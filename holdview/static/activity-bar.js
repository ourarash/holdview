// Syncs the Proseview/VS Code-style left activity bar with shell state, view state, and counts.
export function setupActivityBar({ state, onToggleFiles }) {
  const shell = document.querySelector("#appShell");
  const rail = document.querySelector("#activityBar");
  const filesBtn = document.querySelector("#activityFilesBtn");
  if (!shell || !rail) return { syncCounts: () => {} };

  const syncSidebarToggle = () => {
    if (!filesBtn) return;
    const isPhone = matchMedia("(max-width: 760px)").matches;
    const open = isPhone
      ? shell.classList.contains("sidebar-open")
      : !shell.classList.contains("sidebar-closed");
    filesBtn.setAttribute("aria-pressed", String(open));
  };

  const syncCounts = () => {
    const fBadge = document.querySelector("#activityFindingsCount");
    const cBadge = document.querySelector("#activityCasesCount");
    if (fBadge) {
      const n = state.findings?.counts
        ? Object.values(state.findings.counts).reduce((sum, v) => sum + Number(v || 0), 0)
        : 0;
      fBadge.textContent = String(n);
      if (n > 0) delete fBadge.dataset.zero;
      else fBadge.dataset.zero = "1";
      const btn = fBadge.closest(".activity-btn");
      if (btn) btn.dataset.tip = n > 0 ? `Findings · ${n} open` : "Findings";
    }
    if (cBadge) {
      const n = state.findings?.cases?.filter((c) => c.status === "open").length || 0;
      cBadge.textContent = String(n);
      if (n > 0) delete cBadge.dataset.zero;
      else cBadge.dataset.zero = "1";
      const btn = cBadge.closest(".activity-btn");
      if (btn) btn.dataset.tip = n > 0 ? `Cases · ${n} open` : "Cases";
    }
  };

  new MutationObserver(syncSidebarToggle).observe(shell, {
    attributes: true,
    attributeFilter: ["class"],
  });
  window.addEventListener("resize", syncSidebarToggle);

  // Bare "B" toggles the Files sidebar (matching Proseview).
  window.addEventListener("keydown", (e) => {
    if (e.key.toLowerCase() !== "b" || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
    if (document.querySelector("dialog[open]")) return;
    const overlay = document.querySelector("#privacyOverlay");
    if (overlay && !overlay.hidden) return;
    const target = e.target;
    if (target instanceof HTMLElement && target.matches("input, textarea, select, [contenteditable='true'], [contenteditable='']")) return;
    if (target instanceof HTMLElement && target.closest?.("[contenteditable='true']")) return;
    e.preventDefault();
    onToggleFiles?.();
  });

  syncSidebarToggle();
  syncCounts();
  return { syncCounts, syncSidebarToggle };
}
