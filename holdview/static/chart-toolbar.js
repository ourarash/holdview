export const candleIntervals = [
  ["1m", "1m", "1-minute"],
  ["5m", "5m", "5-minute"],
  ["15m", "15m", "15-minute"],
  ["1h", "1H", "Hourly"],
  ["1d", "1D", "Daily"],
  ["1wk", "1W", "Weekly"],
  ["1mo", "1M", "Monthly"],
];
export const isIntraday = (interval) => ["1m", "5m", "15m", "1h"].includes(interval);
export const candleLabel = (interval) => candleIntervals.find((row) => row[0] === interval)?.[2] || "Daily";
export const defaultChartRange = (interval) =>
  ({ "1m": "1D", "5m": "5D", "15m": "5D", "1h": "1M", "1mo": "All" })[interval] || "1Y";
export function chartRanges(interval) {
  if (interval === "1m") return ["1D", "5D", "All"];
  if (["5m", "15m"].includes(interval)) return ["1D", "5D", "1M", "All"];
  if (interval === "1h") return ["5D", "1M", "3M", "1Y", "All"];
  return ["3M", "6M", "1Y", "All"];
}

export function chartToolbar({ source, interval, range, settings }) {
  const field = (label, name, aria, options) =>
    `<label class="chart-select-control"><span>` +
    `${label}` +
    `</span><select name="` +
    `${name}` +
    `" aria-label="` +
    `${aria}` +
    `">` +
    `${options
      .map(
        ([value, text, disabled]) =>
          `<option value="${value}" ${disabled ? "disabled" : ""}>${text}</option>`,
      )
      .join("")}` +
    `</select></label>`;
  const p = settings.chartPeriods;
  return (
    `<div class="chart-toolbar" aria-label="Chart controls">
    <div class="chart-control-group">
 ` +
    `     ` +
    `${field("Source", "priceSource", "Price source", [
      ["yahoo", "Yahoo Finance"],
      ["local", "Imported CSV"],
      ["tiingo", "Tiingo"],
      ["fmp", "FMP"],
    ])}` +
    `
      <button type="button" class="chart-tool-button chart-icon-button"` +
    ` data-action="fetch-prices" aria-label="Refresh prices" title="Refresh prices"><svg viewBox="0` +
    ` 0 24 24" aria-hidden="true"><path d="M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7` +
    ` 0 0 0 12-1"/></svg></button>
      <button type="button" class="chart-tool-button"` +
    ` data-action="import">Import CSV</button>
      ` +
    `${field(
      "Interval",
      "interval",
      "Candle interval",
      candleIntervals.map(([v, t]) => [v, t, isIntraday(v) && source !== "yahoo"]),
    )}` +
    `
      ` +
    `${field("Pane", "indicator", "Indicator pane", [
      ["none", "None"],
      ["rsi", `RSI ${p.rsi}`],
      ["macd", "MACD"],
      ["stochastic", "Stochastic %K / %D"],
      ["adx", "ADX / DMI"],
      ["atr", "ATR"],
      ["obv", "OBV"],
      ["roc", "Rate of change"],
      ["drawdown", "Drawdown %"],
    ])}` +
    `<button type="button" class="signal-info" id="paneInfo" aria-label="Explain selected pane">i</button>` +
    `
    </div>
    <div class="chart-control-group chart-overlays" aria-label="Chart overlays">` +
    "".concat(
      [
        ["sma50", `SMA ${p.sma50}`, "#60a5fa"],
        ["sma200", `SMA ${p.sma200}`, "#c4a0ef"],
        ["bb", `Bollinger ${p.bb}`, "#8f9699"],
        ["high", "Trailing high", "#c7ac75"],
        ["ichimoku", "Ichimoku", "#7dad98"],
        ["vwap", "VWAP", "#cbb37c"],
        ["sequential", "Sequential 9/13", "#cf817b"],
      ]
        .map(
          ([id, label, color]) =>
            `<span class="study-toggle"><label class="indicator-chip" style="--swatch:` +
            "".concat(color) +
            `"><input type="checkbox" id="` +
            "".concat(id) +
            `"><i aria-hidden="true"></i>` +
            "".concat(label) +
            `</label>
            <button type="button" class="signal-info" data-study-info="` +
            "".concat(id) +
            `" aria-label="Explain ` +
            "".concat(label) +
            `">i</button></span>`,
        )
        .join(""),
    ) +
    `</div>
    <details class="indicator-settings"><summary>Indicators</summary><form` +
    ` id="indicatorSettings"><div class="form-grid">` +
    "".concat(
      Object.entries(p)
        .map(
          ([key, value]) =>
            `<label class="form-field">` +
            "".concat(
              {
                sma50: "First SMA",
                sma200: "Second SMA",
                rsi: "RSI",
                bb: "Bollinger period",
                bb_mult: "Bollinger multiplier",
                macd_fast: "MACD fast",
                macd_slow: "MACD slow",
                macd_signal: "MACD signal",
              }[key],
            ) +
            `<input aria-label="` +
            "".concat(key) +
            ` period" name="` +
            "".concat(key) +
            `" type="number" min="` +
            "".concat(key === "bb_mult" ? ".1" : "2") +
            `" max="` +
            "".concat(key === "bb_mult" ? "10" : "500") +
            `" step="` +
            "".concat(key === "bb_mult" ? ".1" : "1") +
            `" value="` +
            "".concat(value) +
            `" required></label>`,
        )
        .join(""),
    ) +
    `</div><button class="chart-tool-button" type="submit">Apply indicators</button><p` +
    ` id="indicatorError" role="alert"></p></form></details>
    <div class="chart-ranges"` +
    ` aria-label="Chart range">` +
    "".concat(
      chartRanges(interval)
        .map(
          (value) =>
            `<button type="button" class="filter-pill ` +
            "".concat(value === range ? "active" : "") +
            `" data-chart-range="` +
            "".concat(value) +
            `" aria-pressed="` +
            "".concat(value === range) +
            `">` +
            "".concat(value) +
            `</button>`,
        )
        .join(""),
    ) +
    `</div>
  </div>
  <div class="chart-display-toolbar">
    ` +
    `${field("Type", "chartType", "Chart type", [
      ["candles", "Candles"],
      ["line", "Line"],
    ])}` +
    `
    ` +
    `${field("Scale", "chartScale", "Price scale", [
      ["linear", "Linear"],
      ["log", "Logarithmic"],
    ])}` +
    `
    ` +
    `${field("View", "chartDisplay", "Chart display", [
      ["price", "Price"],
      ["percent", "Performance %"],
    ])}` +
    `
    <form id="chartCompareForm" class="chart-compare"><label` +
    ` class="chart-select-control"><span>Compare</span><input name="comparison"` +
    ` aria-label="Comparison ticker" placeholder="SPY, QQQ…" maxlength="25"></label><button` +
    ` class="chart-tool-button" type="submit">Apply</button><button class="chart-tool-button"` +
    ` type="button" id="clearComparison" aria-label="Remove comparison">×</button></form>
    <label` +
    ` class="chart-auto-toggle"><input type="checkbox" id="chartAuto" aria-label="Auto refresh` +
    ` chart"><span>Auto refresh</span></label>

  </div>`
  );
}
