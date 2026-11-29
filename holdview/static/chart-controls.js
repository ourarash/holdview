import { fieldLabel } from "./ui-format.js";
export const overlayChoices = [
  ["sma50", "First SMA", "#72a9c5", "sma"],
  ["sma200", "Second SMA", "#a598c7", "sma"],
  ["bb", "Bollinger bands", "#94a1a7", "bollinger"],
  ["high", "Trailing high", "#cbb37c", "drawdown"],
  ["ichimoku", "Ichimoku cloud", "#7dad98", "ichimoku"],
  ["vwap", "Session VWAP", "#cbb37c", "vwap"],
  ["sequential", "Sequential 9/13", "#cf817b", "sequential"],
  ["fib", "Auto Fibonacci", "#cbb37c", "fib"],
  ["cost", "Average cost basis", "#cf817b", "cost"],
  ["lots", "Tax-lot lines", "#a598c7", "lots"],
  ["journal", "Journal decisions", "#72a9c5", "journal"],
  ["filings", "SEC filing markers", "#cf817b", "filings"],
  ["insiders", "Disclosed insider trades", "#7dad98", "insiders"],
];
export const paneNames = {
  rsi: "RSI",
  macd: "MACD",
  stochastic: "Stochastic",
  adx: "ADX / DMI",
  atr: "ATR",
  obv: "OBV",
  roc: "Rate of change",
  drawdown: "Drawdown %",
};
export const defaultMarks = { MACD: true, RSI: true, "SMA cross": true, "Seq 9": false };
const parameters = {
  sma: [
    ["sma50", "First SMA"],
    ["sma200", "Second SMA"],
  ],
  rsi: [["rsi", "RSI period"]],
  bollinger: [
    ["bb", "Bollinger period"],
    ["bb_mult", "Band width"],
  ],
  macd: [
    ["macd_fast", "Fast"],
    ["macd_slow", "Slow"],
    ["macd_signal", "Signal"],
  ],
};
export function studiesMenu({ settings, catalog, esc }) {
  const field = (name, label, value, min = 2, max = 2000, step = 1) =>
    `<label class="form-field">` +
    "".concat(esc(label)) +
    `
    <input name="` +
    "".concat(name) +
    `" aria-label="` +
    "".concat(name) +
    ` period" type="number" min="` +
    "".concat(min) +
    `" max="` +
    "".concat(max) +
    `" step="` +
    "".concat(step) +
    `" value="` +
    "".concat(esc(value)) +
    `" required></label>`;
  const tune = (name) => {
    const spec = catalog[name];
    if (!spec || !Object.keys(spec.parameters).length) return "";
    const inputs = parameters[name]
      ? parameters[name]
          .map(([key, label]) =>
            field(
              key,
              label,
              settings.chartPeriods[key],
              key === "bb_mult" ? ".1" : 2,
              key === "bb_mult" ? 10 : 500,
              key === "bb_mult" ? ".1" : 1,
            ),
          )
          .join("")
      : Object.entries(spec.parameters)
          .map(([key, value]) => {
            const [min, max, whole] = spec.ranges?.[key] || [2, 2000, true];
            return field(`module_${name}_${key}`, fieldLabel(key), value, min, max, whole ? 1 : ".1");
          })
          .join("");
    return `<details class="study-tune" data-tune="${name}"><summary>Tune</summary><div class="form-grid">${inputs}</div></details>`;
  };
  const row = ([id, label, color, module], includeTune = true) =>
    `<div class="study-row">
    <label class="study-switch"><input type="checkbox" id="` +
    "".concat(id) +
    `"><span style="--swatch:` +
    "".concat(color) +
    `" class="study-dot"></span>` +
    "".concat(esc(label)) +
    `</label>
    <button type="button" class="signal-info" data-study-info="` +
    "".concat(id) +
    `" aria-label="Explain ` +
    "".concat(esc(label)) +
    `">i</button>
    ` +
    "".concat(includeTune ? tune(module) : "") +
    `</div>`;
  const count =
    overlayChoices.filter(
      ([id]) => settings.chartOverlays?.[id] ?? ["sma50", "cost", "journal", "filings"].includes(id),
    ).length +
    (settings.chartPanes?.length || (settings.chartIndicator && settings.chartIndicator !== "none" ? 1 : 0));
  return (
    `<details class="indicator-settings"><summary>Studies &amp; Settings (` +
    "".concat(count) +
    `) <span aria-hidden="true">⌄</span></summary>
    <form id="indicatorSettings"><div` +
    ` class="study-menu-heading"><strong>Chart studies</strong>
    <button type="button"` +
    ` class="chart-tool-button" id="closeStudies" aria-label="Close studies">×</button></div>
    <p` +
    ` class="help">Choose what to draw. Parameters are shared with the gauge; drawing alone does not` +
    ` enable a gauge vote.</p>
    <fieldset><legend>Trend &amp; Volatility</legend>` +
    "".concat(
      overlayChoices
        .slice(0, 7)
        .map((r, i) => row(r, i !== 1))
        .join(""),
    ) +
    `
      ` +
    "".concat(
      ["adx", "atr", "obv"].map((name) => row([`pane-${name}`, paneNames[name], "#94a1a7", name])).join(""),
    ) +
    `</fieldset>
    <fieldset><legend>Levels &amp; Portfolio Context</legend>` +
    "".concat(
      overlayChoices
        .slice(7)
        .map((r) => row(r, false))
        .join(""),
    ) +
    `</fieldset>
    <fieldset><legend>Oscillators</legend>` +
    "".concat(
      ["rsi", "macd", "stochastic", "roc", "drawdown"]
        .map((name) => row([`pane-${name}`, paneNames[name], "#a598c7", name], name !== "drawdown"))
        .join(""),
    ) +
    `</fieldset>
    <fieldset><legend>Chart Signal Triangles</legend><p class="help">Historical` +
    ` annotations, not a tested trading strategy.</p>
      ` +
    "".concat(
      Object.keys(defaultMarks)
        .map(
          (name) =>
            `<label class="study-switch"><input type="checkbox" data-mark-study="${name}">${esc(name)}</label>`,
        )
        .join(""),
    ) +
    `
    </fieldset><div class="study-menu-footer"><button type="button" class="chart-tool-button"` +
    ` id="resetStudies">Reset to defaults</button>
    <button class="chart-tool-button"` +
    ` type="submit">Apply indicators</button></div><p id="indicatorError"` +
    ` role="alert"></p></form></details>`
  );
}
export function applyPreset(state, preset) {
  state.chartOverlays = { cost: true, journal: true, filings: false };
  state.chartPanes = [];
  state.chartIndicator = "none";
  state.chartSignals = false;
  if (preset === "Trend") {
    Object.assign(state.chartOverlays, { sma50: true, sma200: true });
    state.chartPanes = ["macd"];
    state.chartSignals = true;
  }
  if (preset === "Mean Reversion") {
    state.chartOverlays.bb = true;
    state.chartPanes = ["rsi"];
  }
  if (preset === "Levels") Object.assign(state.chartOverlays, { fib: true, high: true });
  state.chartIndicator = state.chartPanes[0] || "none";
  state.chartMuted = {};
}
