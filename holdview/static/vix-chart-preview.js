// Show the dated closes already on Today while full candle history is fetched.
export function vixChartPreview(target, data, esc, retry) {
  const byDate = new Map();
  for (const point of data?.points || []) {
    if (/^\d{4}-\d{2}-\d{2}$/.test(point.date || "") &&
        typeof point.close === "number" && Number.isFinite(point.close) && point.close > 0)
      byDate.set(point.date, point.close);
  }
  const points = [...byDate].sort(([a], [b]) => a.localeCompare(b))
    .map(([time, value]) => ({time, value}));
  if (points.length < 2) return null;
  target.innerHTML = `<section class="card chart-card" data-vix-preview>
    <div class="card-header"><div><h2>VIX · saved daily closes</h2>
      <p class="card-subtitle">Cboe · ${points.length} daily closes · ${esc(points[0].time)} to ${esc(points.at(-1).time)}</p>
    </div></div>
    <p class="help" role="status" data-vix-history-status>Loading full price history…</p>
    <div class="chart-mount" data-vix-preview-chart style="height:360px" role="img" aria-label="Saved VIX daily closes"></div>
    <button type="button" class="pill-btn" data-vix-history-retry hidden>Retry full history</button>
  </section>`;
  const mount = target.querySelector("[data-vix-preview-chart]");
  const css = getComputedStyle(document.documentElement);
  const chart = LightweightCharts.createChart(mount, {
    autoSize: true,
    layout: {
      background: {color: css.getPropertyValue("--surface-card").trim()},
      textColor: css.getPropertyValue("--text-main").trim(),
    },
    grid: {
      vertLines: {color: css.getPropertyValue("--border").trim()},
      horzLines: {color: css.getPropertyValue("--border").trim()},
    },
    handleScroll: {mouseWheel: false},
    handleScale: {mouseWheel: false, pinch: true},
    timeScale: {borderVisible: false},
  });
  const line = chart.addSeries(LightweightCharts.LineSeries, {
    color: css.getPropertyValue("--secondary").trim(), lineWidth: 2,
    title: "VIX", priceFormat: {type: "price", precision: 2, minMove: .01},
  });
  line.setData(points);
  chart.timeScale().fitContent();
  const button = target.querySelector("[data-vix-history-retry]");
  button.onclick = retry;
  let disposed = false;
  return {
    dispose() {
      if (disposed) return;
      disposed = true;
      chart.remove();
    },
    failed(error) {
      if (disposed || !mount.isConnected) return;
      const status = target.querySelector("[data-vix-history-status]");
      status.textContent = "Full history unavailable. Showing saved Cboe daily closes.";
      status.title = error || "";
      button.hidden = false;
    },
  };
}
