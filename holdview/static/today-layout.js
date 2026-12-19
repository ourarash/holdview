export function todayCards({ movers, snapshot, review }) {
  return `<div class="hv-layout-columns hv-movers-snapshot"><div class="hv-layout-column">${snapshot}</div><div class="hv-layout-column">${movers}</div></div>${review}`;
}
export function setupTodayLayout() {
  setupBalancedHeatmap();
}

// Use the heatmap's spare vertical room to balance the overview cards.
// Keep a readable minimum and cap growth instead of creating oversized tiles.
function setupBalancedHeatmap() {
  const BASE = 46,
    MAX = 96;
  let frame = 0;
  const schedule = () => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      balance();
    });
  };
  function balance() {
    const row = document.querySelector(".hv-movers-snapshot");
    if (!row) return;
    const movers = row.querySelector(".portfolio-movers"),
      snapshot = row.querySelector(".snapshot-card");
    if (!movers || !snapshot) return;
    // Measure content without the previous balancing minimum, then apply one shared height.
    movers.style.minHeight = "";
    snapshot.style.minHeight = "";
    const m = movers.getBoundingClientRect(),
      s = snapshot.getBoundingClientRect();
    const sideBySide =
      Math.abs(m.top - s.top) < 2 && Math.abs(m.left - s.left) > 50;
    if (!sideBySide) {
      row.style.removeProperty("--hv-balanced-tile-height");
      row.dataset.heatmapBalanced = "stacked";
      return;
    }
    const tiles = [...row.querySelectorAll(".heat-tile")];
    if (tiles.length) {
      const rows = new Set(
        tiles.map((t) => Math.round(t.getBoundingClientRect().top)),
      ).size;
      const current = tiles[0].getBoundingClientRect().height;
      const natural = m.height - (current - BASE) * rows;
      const requested = BASE + (s.height - natural) / rows;
      const height = Math.max(BASE, Math.min(MAX, requested));
      const applied = parseFloat(
        row.style.getPropertyValue("--hv-balanced-tile-height"),
      );
      if (!Number.isFinite(applied) || Math.abs(applied - height) > 0.15)
        row.style.setProperty(
          "--hv-balanced-tile-height",
          height.toFixed(3) + "px",
        );
      row.dataset.heatmapBalanced =
        requested > MAX + 0.2
          ? "capped"
          : requested < BASE - 0.2
            ? "natural"
            : "matched";
    } else {
      row.style.removeProperty("--hv-balanced-tile-height");
      row.dataset.heatmapBalanced = "empty";
    }
    const target = Math.max(
      movers.getBoundingClientRect().height,
      snapshot.getBoundingClientRect().height,
    );
    movers.style.minHeight = target + "px";
    snapshot.style.minHeight = target + "px";
  }

  const resize = new ResizeObserver(schedule);
  function watch() {
    resize.disconnect();
    const row = document.querySelector(".hv-movers-snapshot");
    if (row) {
      resize.observe(row);
      for (const card of row.querySelectorAll(
        ".portfolio-movers,.snapshot-card",
      ))
        resize.observe(card);
    }
    schedule();
  }
  const main = document.querySelector("#mainContent");
  if (main)
    new MutationObserver(watch).observe(main, {
      childList: true,
      subtree: true,
    });
  window.addEventListener("resize", schedule);
  document.addEventListener("toggle", schedule, true);
  watch();
}
