// Contextual shortcuts never intercept typing, browser modifiers, or PDF arrow keys.
export function setupReadingControls({ state, balances, navigate, editFile, showError }) {
  let before = null,
    prepared = false;
  try {
    state.holdingSequence = JSON.parse(localStorage.getItem("holdview-holding-sequence") || "null");
  } catch {
    /* use session */
  }
  function sequence(ticker = state.ticker) {
    const saved = state.holdingSequence;
    if (Array.isArray(saved?.tickers) && saved.tickers.includes(ticker)) return saved;
    const tickers = (state.data?.portfolio.session.selected || []).filter((t) =>
      /^[A-Z0-9.^-]{1,25}$/.test(t),
    );
    return { label: "Session", tickers: tickers.includes(ticker) ? tickers : [ticker] };
  }
  function prepare(ticker) {
    if (state.view === "ticker") return;
    if (
      !prepared &&
      new URLSearchParams(location.hash.slice(1)).get("ticker") === ticker &&
      state.holdingSequence?.tickers?.includes(ticker)
    ) {
      prepared = true;
      return;
    }
    prepared = true;
    const tickers =
      state.view === "portfolio"
        ? balances.navigationTickers()
        : state.view === "home"
          ? state.data.portfolio.queue.filter((q) => q.needs_attention).map((q) => q.ticker)
          : sequence(ticker).tickers;
    state.holdingSequence = {
      label: state.view === "portfolio" ? "Portfolio filter" : "Session",
      tickers: tickers.includes(ticker) ? tickers : [ticker],
    };
    localStorage.setItem("holdview-holding-sequence", JSON.stringify(state.holdingSequence));
  }
  function step(delta) {
    const rows = sequence().tickers,
      index = rows.indexOf(state.ticker),
      next = rows[index + delta];
    if (next) navigate("ticker", next, state.tab);
  }
  function stepper(esc) {
    const s = sequence(),
      i = s.tickers.indexOf(state.ticker);
    if (s.tickers.length <= 1) return "";
    return (
      `<div class="holding-stepper" aria-label="Holding navigation"><button class="circle-button"` +
      ` data-action="holding-prev" aria-label="Previous holding" title="Previous holding · ` +
      `${esc(s.label)}` +
      `" ` +
      `${i <= 0 ? "disabled" : ""}` +
      `><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M10 3.5 5.5 8l4.5 4.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button><span class="help">` +
      `${i + 1}` +
      ` of ` +
      `${s.tickers.length}` +
      `</span><button class="circle-button" data-action="holding-next" aria-label="Next holding"` +
      ` title="Next holding · ` +
      `${esc(s.label)}` +
      `" ` +
      `${i < 0 || i >= s.tickers.length - 1 ? "disabled" : ""}` +
      `><svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button></div>`
    );
  }
  function toggleFocus() {
    const shell = document.querySelector("#appShell");
    if (before) {
      for (const [name, on] of Object.entries(before)) shell.classList.toggle(name, on);
      before = null;
    } else {
      before = Object.fromEntries(
        ["sidebar-closed", "dock-closed"].map((c) => [c, shell.classList.contains(c)]),
      );
      shell.classList.add("sidebar-closed", "dock-closed");
    }
    for (const b of document.querySelectorAll('[data-action="focus"]')) {
      b.textContent = before ? "Exit focus" : "Focus view";
      b.setAttribute("aria-pressed", String(!!before));
    }
  }
  document.addEventListener("keydown", (e) => {
    if (
      e.defaultPrevented ||
      e.metaKey ||
      e.ctrlKey ||
      e.altKey ||
      e.shiftKey ||
      e.isComposing ||
      document.querySelector("dialog[open]") ||
      e.target.closest('input,textarea,select,[contenteditable="true"],.ProseMirror')
    )
      return;
    const reading =
      state.view === "pdf" ||
      state.view === "file" ||
      (state.view === "ticker" && ["brief", "review"].includes(state.tab));
    if (e.key.toLowerCase() === "f" && (reading || before)) {
      e.preventDefault();
      toggleFocus();
    }
    if (e.key.toLowerCase() === "e") {
      const path =
        state.view === "ticker" && state.tab === "brief"
          ? `briefs/${state.ticker}.md`
          : state.view === "file"
            ? state.file
            : "";
      if (state.data.files.some((f) => f.path === path && f.editable)) {
        e.preventDefault();
        editFile(path).catch(showError);
      }
    }
  });
  return { prepare, step, stepper, toggleFocus, focusLabel: () => (before ? "Exit focus" : "Focus view") };
}
