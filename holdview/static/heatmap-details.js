export const heatmapCompany = (ticker, name) =>
  name || "Company name unavailable";
export function setupHeatmapDetails({ esc }) {
  const tip = document.createElement("div");
  tip.id = "hvHeatmapTooltip";
  tip.className = "hv-heatmap-tooltip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  let active = null,
    timer = 0;
  const usd = (v) =>
    Number(v).toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      maximumFractionDigits: 2,
    });
  const signed = (v) => (Number(v) < 0 ? "−" : "+") + usd(Math.abs(Number(v)));
  function hide() {
    clearTimeout(timer);
    active?.removeAttribute("aria-describedby");
    active = null;
    tip.hidden = true;
    tip.remove();
  }
  function place() {
    if (!active?.isConnected) return hide();
    const r = active.getBoundingClientRect();
    if (r.bottom < 0 || r.top > innerHeight) return hide();
    const w = tip.getBoundingClientRect().width,
      h = tip.getBoundingClientRect().height,
      left = Math.max(
        10,
        Math.min(
          r.left + r.width / 2 - w / 2,
          document.documentElement.clientWidth - w - 10,
        ),
      );
    let top = r.top - h - 10;
    if (top < 10) top = r.bottom + 10;
    top = Math.max(10, Math.min(top, innerHeight - h - 10));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }
  function show(tile) {
    if (active !== tile) hide();
    active = tile;
    if (!tip.isConnected) document.body.append(tip);
    const d = tile.dataset,
      value = Number(d.heatValue),
      weight = d.heatWeight === "" ? null : Number(d.heatWeight),
      move = Number(d.heatPercent),
      impact = Number(d.heatImpact);
    tip.innerHTML = `<div class="hv-heatmap-tooltip-heading"><strong>${esc(d.ticker)}</strong><span>${esc(d.heatCompany)}</span></div><dl><div><dt>Position value</dt><dd>${usd(value)}</dd></div><div><dt>Portfolio weight</dt><dd>${weight == null ? "Unavailable" : weight.toFixed(1) + "%"}</dd></div><div><dt>Today’s move</dt><dd class="${move >= 0 ? "is-up" : "is-down"}">${move >= 0 ? "+" : "−"}${Math.abs(move).toFixed(2)}%</dd></div><div><dt>Dollar impact</dt><dd class="${impact >= 0 ? "is-up" : "is-down"}">${signed(impact)}</dd></div></dl><p>${d.heatScope === "portfolio" ? "All accounts" : "Selected accounts"} · Click to open holding</p>`;
    tip.hidden = false;
    tile.setAttribute("aria-describedby", tip.id);
    place();
  }
  document.addEventListener("pointerover", (e) => {
    const tile = e.target.closest(".heat-tile[data-heat-company]");
    if (!tile || e.pointerType === "touch" || tile.contains(e.relatedTarget))
      return;
    clearTimeout(timer);
    timer = setTimeout(() => show(tile), 90);
  });
  document.addEventListener("pointerout", (e) => {
    const tile = e.target.closest(".heat-tile[data-heat-company]");
    if (!tile || tile.contains(e.relatedTarget)) return;
    clearTimeout(timer);
    if (document.activeElement !== tile) hide();
  });
  document.addEventListener("focusin", (e) => {
    const tile = e.target.closest(".heat-tile[data-heat-company]");
    if (tile) show(tile);
    else hide();
  });
  document.addEventListener("focusout", (e) => {
    if (e.target === active) hide();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") hide();
  });
  document.addEventListener("click", (e) => {
    if (e.target.closest(".heat-tile")) hide();
  });
  window.addEventListener("resize", () => {
    if (active) place();
  });
  window.addEventListener(
    "scroll",
    () => {
      if (active) place();
    },
    true,
  );
  new MutationObserver(() => {
    if (active && !active.isConnected) hide();
  }).observe(document.querySelector("#mainContent"), {
    childList: true,
    subtree: true,
  });
}
