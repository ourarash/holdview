import { studiesMenu } from "./chart-controls.js";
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

export function chartToolbar({ source, interval, range, settings, catalog, esc }) {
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
    `<div class="chart-tools"><div class="chart-toolbar" aria-label="Chart controls">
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
    ${studiesMenu({ settings, catalog, esc })}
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
  <div class="chart-secondary-toolbar"><div class="chart-display-toolbar">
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

  </div>
    <button class="chart-tool-button" type="button" id="chartSignals" aria-pressed="false">▲▼ Signals: off</button>
    <button class="chart-tool-button" type="button" id="spyComparison" aria-pressed="false">+ SPY %</button>
    <div class="chart-presets" aria-label="Chart presets"><span>Presets</span>${["Clean", "Trend", "Mean Reversion", "Levels"]
      .map((name) => `<button class="filter-pill" data-chart-preset="${name}">${name}</button>`).join("")}</div>
  </div></div>`
  );
}
