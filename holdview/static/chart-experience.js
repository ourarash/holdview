export function chartExperience({
  chart,
  mount,
  curves,
  rows,
  timeOf,
  signal,
  currency = "USD",
  state,
  esc,
  modal,
  save,
  events,
}) {
  const legends = document.createElement("div");
  legends.className = "chart-legends";
  mount.append(legends);
  const hint = document.createElement("div");
  hint.className = "chart-scroll-hint";
  hint.textContent = "Hold ⌘ / Ctrl + scroll to zoom · Swipe left/right to pan";
  mount.append(hint);
  const zoom = document.createElement("div");
  zoom.className = "chart-zoom";
  zoom.innerHTML = `<button type="button" aria-label="Zoom in"><svg viewBox="0 0 16 16"><path d="M3 8h10M8 3v10"/></svg></button>
    <button type="button" aria-label="Zoom out"><svg viewBox="0 0 16 16"><path d="M3 8h10"/></svg></button>
    <button type="button" aria-label="Fit chart">Fit</button>`;
  mount.append(zoom);
  state.chartMuted ||= {};
  let timeout,
    active = rows.at(-1);
  function scale(factor, position = 0.5) {
    const current = chart.timeScale().getVisibleLogicalRange();
    if (!current) return;
    const anchor = current.from + (current.to - current.from) * position;
    chart.timeScale().setVisibleLogicalRange({
      from: anchor - (anchor - current.from) * factor,
      to: anchor + (current.to - anchor) * factor,
    });
  }
  zoom.children[0].onclick = () => scale(0.8);
  zoom.children[1].onclick = () => scale(1.25);
  zoom.children[2].onclick = () => chart.timeScale().fitContent();
  const wheel = (e) => {
    const units = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? mount.clientHeight : 1;
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const rect = mount.getBoundingClientRect();
      scale(
        Math.exp(Math.max(-500, Math.min(500, e.deltaY * units)) * 0.0015),
        Math.max(0, Math.min(1, (e.clientX - rect.left) / chart.timeScale().width())),
      );
    } else if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) {
      const range = chart.timeScale().getVisibleLogicalRange();
      if (!range) return;
      e.preventDefault();
      const delta = (e.deltaX * units) / chart.timeScale().options().barSpacing;
      chart.timeScale().setVisibleLogicalRange({ from: range.from + delta, to: range.to + delta });
    } else {
      hint.classList.add("show");
      clearTimeout(timeout);
      timeout = setTimeout(() => hint.classList.remove("show"), 1500);
    }
  };
  mount.addEventListener("wheel", wheel, { passive: false });
  const panes = [...new Set(curves.map((c) => c.pane || 0))];
  for (const pane of panes) {
    const legend = document.createElement("div");
    legend.className = "curve-legend";
    legend.dataset.pane = pane;
    legend.setAttribute(
      "aria-label",
      pane === 0 ? "Price curve legend" : pane === 1 ? "Volume legend" : `Indicator legend ${pane - 1}`,
    );
    legend.innerHTML = curves
      .filter((c) => (c.pane || 0) === pane)
      .map(
        (c) =>
          `<span class="curve-item" style="--curve:` +
          "".concat(c.color) +
          `">
      <button type="button" class="curve-mute" data-curve="` +
          "".concat(c.key) +
          `" aria-label="Mute ` +
          "".concat(esc(c.label)) +
          `"><i></i>` +
          "".concat(esc(c.label)) +
          `
      <strong class="curve-value"></strong></button><button type="button" class="signal-info"` +
          ` data-curve-info="` +
          "".concat(c.key) +
          `" aria-label="Explain ` +
          "".concat(esc(c.label)) +
          ` curve">i</button></span>`,
      )
      .join("");
    legends.append(legend);
  }
  const eventCard = document.createElement("div");
  eventCard.className = "chart-event-card";
  eventCard.hidden = true;
  eventCard.setAttribute("aria-label", "Chart event details");
  mount.closest(".chart-with-signal").after(eventCard);
  const value = (curve, row) => (curve.getValue ? curve.getValue(row) : row[curve.field]);
  const text = (v, curve) =>
    v == null || v === ""
      ? "Unavailable"
      : Number.isFinite(Number(v))
        ? Number(v).toLocaleString(undefined, curve?.pane === 0 || curve?.pane == null
          ? { style: "currency", currency, minimumFractionDigits: 2, maximumFractionDigits: 2 }
          : { maximumFractionDigits: curve.field === "rsi" ? 1 : 2 })
        : String(v);
  const info = (curve) => {
    const spec = Object.values(signal.catalog || {}).find((s) => s.fields.includes(curve.field));
    const index = rows.indexOf(active),
      distance = signal.distances?.[index]?.[curve.field];
    modal(
      curve.label,
      `<p>${esc(curve.explanation || spec?.explanation || "Closing price or reported volume from the selected source.")}</p>
      <p>${esc(spec?.formula || curve.formula || "This value comes from the selected cached source.")}</p>
      <p><strong>${esc(active.date)} · ${esc(text(value(curve, active), curve))}</strong></p>
      ${distance == null ? "" : `<p>${esc(Number(distance).toFixed(2))}% from this candle’s closing price.</p>`}
      <p class="help">${esc(signal.source)} · ${esc(signal.interval)}. ${spec ? `Minimum history: ${spec.minimum_history} candles.` : ""}
      Muting a curve changes the drawing only. It does not change any signal reading.</p>`,
    );
  };
  const update = (row) => {
    active = row;
    let top = 8;
    for (let index = 0; index < chart.panes().length; index++) {
      const legend = legends.querySelector(`[data-pane="${index}"]`);
      if (legend) legend.style.top = top + "px";
      top += chart.panes()[index].getHeight();
    }
    for (const curve of curves) {
      const button = legends.querySelector(`[data-curve="${curve.key}"]`);
      if (!button) continue;
      const muted = !!state.chartMuted[curve.key];
      button.setAttribute("aria-pressed", String(!muted));
      button.setAttribute("aria-label", `${muted ? "Unmute" : "Mute"} ${curve.label}`);
      button.classList.toggle("muted", muted);
      button.querySelector("strong").textContent = text(value(curve, row), curve);
    }
    const marked = events.filter((e) => e.time === timeOf(row));
    eventCard.hidden = !marked.length;
    eventCard.innerHTML = marked
      .map(
        (e) => `<p><strong>${esc(e.label || e.study)}</strong> · ${esc(e.reason)}</p>
      <p class="help">${esc(e.coverage || "Journal date only; no execution time or fill price is implied.")}</p>`,
      )
      .join("");
  };
  legends.onclick = (e) => {
    const infoKey = e.target.closest("[data-curve-info]")?.dataset.curveInfo;
    if (infoKey) return info(curves.find((c) => c.key === infoKey));
    const key = e.target.closest("[data-curve]")?.dataset.curve;
    if (!key) return;
    state.chartMuted[key] = !state.chartMuted[key];
    const curve = curves.find((c) => c.key === key);
    curve.series.applyOptions({ visible: !state.chartMuted[key] });
    save();
    update(active);
    mount.dispatchEvent(new Event("pointermove"));
  };
  for (const curve of curves) curve.series.applyOptions({ visible: !state.chartMuted[curve.key] });
  chart.subscribeCrosshairMove((p) => update(rows.find((r) => timeOf(r) === p.time) || rows.at(-1)));
  update(active);
  return {
    update,
    refresh() {
      update(active);
    },
    stop() {
      clearTimeout(timeout);
      mount.removeEventListener("wheel", wheel);
      eventCard.remove();
    },
  };
}
