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

export function chartToolbar({source,interval,range,settings,catalog,esc}) {
  const field=(label,name,aria,options)=>`<label class="chart-select-control"><span>${label}</span><select name="${name}" aria-label="${aria}">${options.map(([v,t,disabled])=>`<option value="${v}" ${disabled?'disabled':''}>${t}</option>`).join('')}</select></label>`;
  return `<div class="chart-tools"><div class="chart-toolbar" aria-label="Chart controls">
  ${field('Interval','interval','Candle interval',candleIntervals.map(([v,t])=>[v,t,isIntraday(v)&&source!=='yahoo']))}
  <div class="chart-ranges" aria-label="Chart range">${chartRanges(interval).map(v=>`<button class="filter-pill ${v===range?'active':''}" data-chart-range="${v}" aria-pressed="${v===range}">${v}</button>`).join('')}</div>
  ${studiesMenu({settings,catalog,esc})}
  <button class="chart-tool-button" id="chartSignals" aria-pressed="false">▲▼ Signals: off</button><button class="chart-tool-button" id="spyComparison" aria-pressed="false">+ SPY %</button>
  <button type="button" class="chart-tool-button" id="pinChartAgents" data-action="pin-chart" aria-pressed="${settings.chartPinned ? 'true' : 'false'}">${settings.chartPinned ? 'Pinned to agents' : 'Pin to agents'}</button>
  <button type="button" class="chart-tool-button" id="discussChart" data-action="discuss-chart">Discuss this chart →</button>
  <details class="chart-settings"><summary aria-label="Chart options">Options</summary><div class="chart-settings-panel">
  ${field('Source','priceSource','Price source',[['yahoo','Yahoo Finance'],['local','Imported CSV'],['tiingo','Tiingo'],['fmp','FMP']])}
  <button class="chart-tool-button" data-action="fetch-prices" aria-label="Refresh prices">Refresh prices</button><button class="chart-tool-button" data-action="import">Import CSV</button>
  ${field('Pane','indicator','Indicator pane',[['none','None'],['rsi',`RSI ${settings.chartPeriods.rsi}`],['macd','MACD'],['stochastic','Stochastic'],['adx','ADX / DMI'],['atr','ATR'],['obv','OBV'],['roc','Rate of change'],['drawdown','Drawdown %']])}<button class="signal-info" id="paneInfo" aria-label="Explain selected pane">i</button>
  ${field('Type','chartType','Chart type',[['candles','Candles'],['line','Line']])}
  ${field('Scale','chartScale','Price scale',[['linear','Linear'],['log','Logarithmic']])}
  ${field('View','chartDisplay','Chart display',[['price','Price'],['percent','Performance %']])}
  <form id="chartCompareForm" class="chart-compare"><label class="chart-select-control"><span>Compare</span><input name="comparison" aria-label="Comparison ticker" placeholder="SPY, QQQ…" maxlength="25"></label><button class="chart-tool-button">Apply</button><button type="button" class="chart-tool-button" id="clearComparison" aria-label="Remove comparison">×</button></form>
  <label class="chart-auto-toggle"><input type="checkbox" id="chartAuto" aria-label="Auto refresh chart">Auto refresh</label>
  <div class="chart-presets" aria-label="Chart presets"><span>Presets</span>${['Clean','Trend','Mean Reversion','Levels'].map(name=>`<button class="filter-pill" data-chart-preset="${name}">${name}</button>`).join('')}</div>
  </div></details></div></div>`;
}
