// Plotting adapters only. Every indicator value comes from the Decimal backend.
export const extraOverlays = ["ichimoku", "vwap", "sequential"];
export const extraPanes = {
  stochastic: [
    ["stoch_k", "%K", "#72a9c5"],
    ["stoch_d", "%D", "#cbb37c"],
  ],
  adx: [
    ["adx", "ADX", "#a598c7"],
    ["di_plus", "+DI", "#7dad98"],
    ["di_minus", "−DI", "#cf817b"],
  ],
  atr: [["atr", "ATR", "#cbb37c"]],
  obv: [["obv", "OBV", "#72a9c5"]],
  roc: [
    ["roc_short", "Short ROC %", "#72a9c5"],
    ["roc_long", "Long ROC %", "#a598c7"],
  ],
  drawdown: [["drawdown_pct", "Drawdown %", "#cf817b"]],
};
export function selectStudy(state, key) {
  const mapped =
    { trend: "sma", momentum: "macd", stretch: "rsi", drawdown: "high", bollinger: "bb" }[key] || key;
  state.chartOverlays = Object.fromEntries(
    ["sma50", "sma200", "bb", "high", ...extraOverlays].map((id) => [id, false]),
  );
  if (mapped === "sma") state.chartOverlays.sma50 = state.chartOverlays.sma200 = true;
  else if (["bb", "high", ...extraOverlays].includes(mapped)) state.chartOverlays[mapped] = true;
  if (key === "stretch") state.chartOverlays.bb = true;
  state.chartIndicator = ["rsi", "macd", ...Object.keys(extraPanes)].includes(mapped) ? mapped : "none";
  state.chartPanes = state.chartIndicator === "none" ? [] : [state.chartIndicator];
}
export function sequentialMarkers(rows, timeOf) {
  return rows.flatMap((row) => {
    const count = row.seq_countdown || row.seq_setup;
    if (!count) return [];
    const down = row.seq_direction < 0;
    const phase = row.seq_countdown ? "Count" : "Setup";
    return [
      {
        time: timeOf(row),
        text: `${phase} ${count}${row.seq_perfected ? " ✓" : ""}`,
        position: down ? "belowBar" : "aboveBar",
        color: down ? "#7dad98" : "#cf817b",
        shape: "circle",
      },
    ];
  });
}
export function cloudDrawing({
  chart,
  mount,
  candles,
  rows,
  timeOf,
  price,
  displacement,
  enabled = () => true,
}) {
  const canvas = document.createElement("canvas");
  canvas.className = "ichimoku-cloud";
  canvas.setAttribute(
    "aria-label",
    "Ichimoku cloud; projected by candle index, without invented future dates",
  );
  mount.append(canvas);
  return () => {
    if (!canvas.isConnected) return;
    const ratio = devicePixelRatio || 1,
      width = mount.clientWidth;
    const height = chart.panes()[0]?.getHeight() || mount.clientHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    if (!enabled()) return;
    ctx.beginPath();
    ctx.rect(0, 0, chart.timeScale().width(), height);
    ctx.clip();
    const timeScale = chart.timeScale();
    // The source at index i is displayed displacement bars to the right.
    for (let i = 0; i < rows.length - 1; i++) {
      const a = rows[i],
        b = rows[i + 1];
      if ([a.senkou_a, a.senkou_b, b.senkou_a, b.senkou_b].some((v) => v == null)) continue;
      const x1 = timeScale.logicalToCoordinate(i + displacement),
        x2 = timeScale.logicalToCoordinate(i + 1 + displacement);
      const ys = [a.senkou_a, b.senkou_a, b.senkou_b, a.senkou_b].map((v) =>
        candles.priceToCoordinate(price(Number(v))),
      );
      if (x1 == null || x2 == null || ys.some((v) => v == null)) continue;
      ctx.beginPath();
      ctx.moveTo(x1, ys[0]);
      ctx.lineTo(x2, ys[1]);
      ctx.lineTo(x2, ys[2]);
      ctx.lineTo(x1, ys[3]);
      ctx.closePath();
      ctx.fillStyle = Number(a.senkou_a) >= Number(a.senkou_b) ? "#7dad982b" : "#cf817b2b";
      ctx.fill();
      if (i + displacement >= rows.length - 1) {
        ctx.strokeStyle = "#7dad9899";
        ctx.beginPath();
        ctx.moveTo(x1, ys[0]);
        ctx.lineTo(x2, ys[1]);
        ctx.stroke();
        ctx.strokeStyle = "#cf817b99";
        ctx.beginPath();
        ctx.moveTo(x1, ys[3]);
        ctx.lineTo(x2, ys[2]);
        ctx.stroke();
      }
    }
  };
}
