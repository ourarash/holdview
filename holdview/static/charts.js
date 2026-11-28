import {actionPill} from "./action-ui.js";
import { chartToolbar, isIntraday, candleLabel, chartRanges, defaultChartRange } from "./chart-toolbar.js";
import { legacyPeriods, signalPanel, miniSignal } from "./signal-ui.js";
import {extraOverlays, extraPanes, selectStudy, sequentialMarkers, cloudDrawing} from "./chart-studies.js";

export function setupCharts({ state, api, esc, money, showError, refresh, renderContexts, modal }) {
  const $ = (s) => document.querySelector(s),
    $$ = (s) => [...document.querySelectorAll(s)];
  const defaults = {
    sma50: 50,
    sma200: 200,
    rsi: 14,
    bb: 20,
    bb_mult: 2,
    macd_fast: 12,
    macd_slow: 26,
    macd_signal: 9,
  };
  const preferenceKeys = [
    "chartSource",
    "chartInterval",
    "chartRange",
    "chartIndicator",
    "chartOverlays",
    "chartType",
    "chartScale",
    "chartDisplay",
    "chartCompare",
    "chartAuto",
    "chartPeriods",
  ];
  try {
    const saved = JSON.parse(localStorage.getItem("holdview-chart") || "{}");
    for (const key of preferenceKeys) if (key in saved) state[key] = saved[key];
  } catch {}
  state.chartPeriods = { ...defaults, ...state.chartPeriods };
  let perTicker = {};
  try {
    perTicker = JSON.parse(localStorage.getItem("holdview-charts") || "{}");
  } catch {}
  function restoreTicker(ticker) {
    if (state.chartSettingsTicker === ticker) return;
    for (const key of preferenceKeys) delete state[key];
    Object.assign(state, perTicker[ticker] || {});
    const signal = state.data.signals?.[ticker];
    if (signal?.params) {
      state.chartInterval = signal.interval;
      state.chartSource = signal.params.source === "legacy" ? "" : signal.params.source;
      state.chartPeriods = legacyPeriods(signal.params.parameters);
    }
    state.chartPeriods = { ...defaults, ...state.chartPeriods };
    state.chartSettingsTicker = ticker;
  }
  const save = () => {
    perTicker[state.ticker] = Object.fromEntries(preferenceKeys.map((k) => [k, state[k]]));
    localStorage.setItem("holdview-charts", JSON.stringify(perTicker));
  };
  const stop = () => {
    clearInterval(state.chartTimer);
    state.chartTimer = null;
    state.chartContext = null;
  };
  const context = () => (state.view === "ticker" && state.tab === "chart" ? state.chartContext : null);
  async function render(target) {
    stop();
    restoreTicker(state.ticker);
    if (state.signalPlot?.ticker === state.ticker) {
      selectStudy(state, state.signalPlot.key);
      state.signalPlot = null;
    }
    const ticker = state.ticker,
      source = state.chartSource || (state.data.demo ? "" : "yahoo");
    const interval = state.chartInterval || "1d",
      intraday = isIntraday(interval),
      p = state.chartPeriods;
    if (!chartRanges(interval).includes(state.chartRange)) state.chartRange = defaultChartRange(interval);
    const sequence = (state.chartSeq = (state.chartSeq || 0) + 1);
    const current = () =>
      state.view === "ticker" &&
      state.ticker === ticker &&
      state.tab === "chart" &&
      target.isConnected &&
      sequence === state.chartSeq;
    target.innerHTML = `<div class="card" role="status">Loading ${esc(ticker)} price history${source === "yahoo" ? " from Yahoo Finance" : ""}…</div>`;
    let warning = "";
    async function history(symbol) {
      if (source === "yahoo")
        try {
          await api("/api/prices/refresh", {
            ticker: symbol,
            source,
            interval,
            use_cache: true,
          });
        } catch (e) {
          warning += `${symbol}: ${e.message} `;
        }
      return api(
        `/api/prices?ticker=${encodeURIComponent(symbol)}&source=${source}&interval=${interval}`,
      );
    }
    let r, comparison;
    try {
      r = await history(ticker);
    } catch (e) {
      warning += e.message;
      r = { rows: [], source: [] };
    }
    const compare =
      /^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(state.chartCompare || "") && state.chartCompare !== ticker
        ? state.chartCompare
        : "";
    let signal;
    try {
      signal = await api("/api/signals/read", {
        ticker,
        interval,
        source: source,
        periods: p,
      });
      r.rows = signal.rows;
      state.signalSnapshot = signal;
      state.data.signals[ticker] = signal;
      state.data.actions[ticker] = signal.action;
    } catch (e) {
      warning += `Signal unavailable: ${e.message} `;
    }
    if (compare)
      try {
        comparison = await history(compare);
      } catch (e) {
        warning += `${compare}: ${e.message}`;
      }
    if (!current()) return;
    await refresh(false);
    if (!current()) return;
    const metadata = r.source[0] || {},
      sourceControl =
        source || (["yahoo", "tiingo", "fmp"].includes(metadata.source) ? metadata.source : "local");
    const timeOf = (row) => (intraday ? Number(row.timestamp) : row.date);
    const timeText = (row) =>
      intraday
        ? new Date(Number(row.timestamp) * 1000).toLocaleString(undefined, {
            timeZone: metadata.timezone || "UTC",
            month: "short",
            day: "numeric",
            hour: "2-digit",
            minute: "2-digit",
            timeZoneName: "short",
          })
        : row.date;
    const quote =
      state.data.portfolio.queue.find((q) => q.ticker === ticker)?.quote ||
      (await api("/api/quotes?ticker=" + ticker)).quote;
    if (!current()) return;
    if (signal) {
      if ($('.header-trend')) $('.header-trend').innerHTML=miniSignal(signal,ticker,esc);
      if ($('#holdingAction')) $('#holdingAction').innerHTML=actionPill(signal.action,esc);
    }
    const quoteNode = $(".ticker-quote");
    if (quoteNode && quote.price != null) {
      quoteNode.textContent = money(Number(quote.price), 2);
      quoteNode.title = `${quote.kind} · ${quote.timestamp || quote.as_of} · ${quote.source}`;
    }
    const holdingQuote = state.data.portfolio.holdings.find((h) => h.ticker === ticker);
    const weightNode = $(".ticker-weight");
    if (weightNode && holdingQuote)
      weightNode.textContent =
        (holdingQuote.weight_total == null ? "Unknown" : holdingQuote.weight_total.toFixed(1) + "%") +
        " of total";
    const age = quote.timestamp
      ? Math.max(0, Math.floor((Date.now() - Date.parse(quote.timestamp)) / 60000))
      : null;
    const status =
      `${quote.kind}` +
      `: ` +
      `${quote.price == null ? "Unavailable" : money(Number(quote.price), 2)}` +
      ` · ` +
      `${quote.timestamp ? new Date(quote.timestamp).toLocaleString() : quote.as_of || "date unavailable"}` +
      `${age == null ? "" : ` · ${age < 60 ? age + "m" : Math.floor(age / 60) + "h"} old`}` +
      ` · Market ` +
      `${String(quote.market_status || "unknown").toLowerCase()}`;
    target.innerHTML =
      `<div class="card chart-card"><div class="card-header"><div><h2>` +
      `${esc(ticker)}` +
      ` · price history</h2><p class="card-subtitle">` +
      `${esc(metadata.source === "yahoo" ? "Yahoo Finance" : metadata.source || "Imported prices")}` +
      ` · ` +
      `${esc(metadata.currency || "USD")}` +
      ` · ` +
      `${candleLabel(interval)}` +
      `${r.rows.length ? " · Latest bar " + esc(timeText(r.rows.at(-1))) : ""}` +
      `</p><p class="quote-status" aria-label="Quote freshness">` +
      `${esc(status)}` +
      `</p></div></div>` +
      "".concat(
        warning
          ? `<div class="callout" role="alert">${esc(warning)}${r.rows.length ? " Showing saved prices; the latest refresh failed." : ""}</div>`
          : "",
      ) +
      `${chartToolbar({ source: sourceControl, interval, range: state.chartRange, settings: state })}` +
      `<p id="studyStatus" class="help" aria-live="polite"></p>` +
      `<p class="chart-source-note">` +
      `${sourceControl === "yahoo" ? "Yahoo Finance · regular session · prices may be delayed. " : ""}` +
      `${metadata.fetched ? "Fetched " + esc(new Date(metadata.fetched).toLocaleString()) + ". " : ""}` +
      `<span id="chartReturnBase"></span><span id="chartAutoStatus"></span></p><div id="chartReadout"` +
      ` class="chart-readout" aria-label="Chart OHLCV"></div><div class="chart-with-signal"><div id="chartMount"` +
      ` class="chart-mount"></div>${signalPanel(signal, esc)}</div><div id="technicalFacts" class="technical-facts"></div><details` +
      ` class="chart-provenance"><summary>Source and adjustments</summary><p class="help">` +
      `${esc(r.chart_note || "")}` +
      `</p><p class="help">` +
      `${esc(metadata.adjustment || "")}` +
      `</p></details><details><summary>View chart data (` +
      `${r.rows.length}` +
      ` rows)</summary><div class="button-row"><button class="chart-tool-button"` +
      ` id="exportChartData">Download chart CSV</button></div><div id="chartDataTable"` +
      ` class="table-wrap"></div></details><p class="help"><a` +
      ` href="https://www.tradingview.com/lightweight-charts/" target="_blank" rel="noopener">Charts` +
      ` by TradingView Lightweight Charts</a></p></div>`;
    $("[name=priceSource]").value = sourceControl;
    $("[name=interval]").value = interval;
    $("[name=indicator]").value = state.chartIndicator || "none";
    for (const [name, fallback] of [
      ["chartType", "candles"],
      ["chartScale", "linear"],
      ["chartDisplay", "price"],
    ])
      $("[name=" + name + "]").value = state[name] || fallback;
    $("[name=comparison]").value = compare;
    $("#clearComparison").hidden = !compare;
    $("#chartAuto").checked = !!state.chartAuto;
    $("#chartAuto").disabled = sourceControl === "local";
    for (const id of ["sma50", "sma200", "bb", "high", ...extraOverlays])
      $("#" + id).checked = state.chartOverlays?.[id] ?? id === "sma50";
    const rerender = () => {
      save();
      render(target).catch(showError);
    };
    const studyInfo = key => {
      const name = {sma50:"sma",sma200:"sma",bb:"bollinger",high:"drawdown"}[key] || key;
      const spec = signal?.catalog?.[name];
      if (!spec) return;
      const raw = spec.fields.map(k=>`${k}: ${signal.latest[k] ?? "Unavailable"}`).join(" · ");
      modal(spec.name, `<p>${esc(spec.explanation)}</p><p>${esc(spec.formula)}</p>
        <p class="help">Minimum history: ${spec.minimum_history} candles. Parameters: ${esc(JSON.stringify(spec.parameters))}.</p>
        <p>${esc(raw)}</p><p class="help">Closed candle ${esc(signal.bar_time || "unavailable")}; ${esc(signal.source)}.
        Chart visibility does not change gauge votes. Enable gauge modules in Signal settings.</p>`);
    };
    $$('[data-study-info]').forEach(el=>el.onclick=()=>studyInfo(el.dataset.studyInfo));
    $('#paneInfo').onclick=()=>studyInfo(state.chartIndicator);
    $("[name=priceSource]").onchange = (e) => {
      state.chartSource = e.target.value;
      if (state.chartSource !== "yahoo" && intraday) {
        state.chartInterval = "1d";
        state.chartRange = "1Y";
      }
      rerender();
    };
    $("[name=interval]").onchange = async (e) => {
      state.chartInterval = e.target.value;
      try {
        const cfg = await api(
          `/api/signals/settings?ticker=${encodeURIComponent(ticker)}&interval=${state.chartInterval}`,
        );
        state.chartPeriods = legacyPeriods(cfg.parameters);
      } catch (e) {
        showError(e);
        return;
      }
      state.chartRange = defaultChartRange(state.chartInterval);
      rerender();
    };
    $("#chartCompareForm").onsubmit = (e) => {
      e.preventDefault();
      const value = $("[name=comparison]").value.trim().toUpperCase();
      if (value && !/^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(value))
        return showError("Enter a comparison ticker such as SPY.");
      state.chartCompare = value;
      if (value) state.chartDisplay = "percent";
      rerender();
    };
    $("#clearComparison").onclick = () => {
      state.chartCompare = "";
      rerender();
    };
    $("#chartAuto").onchange = (e) => {
      state.chartAuto = e.target.checked;
      save();
      startAuto();
    };
    $(".indicator-settings").ontoggle = (event) => {
      if (!event.target.open) return;
      const panel = $("#indicatorSettings"),
        left = event.target.getBoundingClientRect().left;
      panel.style.left = Math.max(12 - left, Math.min(0, innerWidth - left - panel.offsetWidth - 12)) + "px";
    };
    $("#indicatorSettings").onsubmit = (e) => {
      e.preventDefault();
      const values = Object.fromEntries([...new FormData(e.target)].map(([k, v]) => [k, Number(v)]));
      if (values.macd_fast >= values.macd_slow) {
        $("#indicatorError").textContent = "MACD fast must be shorter than slow.";
        return;
      }
      state.chartPeriods = values;
      rerender();
    };
    function startAuto() {
      clearInterval(state.chartTimer);
      const seconds = intraday ? 60 : 300;
      $("#chartAutoStatus").textContent =
        state.chartAuto && sourceControl !== "local"
          ? `Refreshes every ${seconds / 60} min while this chart is visible.`
          : "Manual refresh.";
      if (state.chartAuto && sourceControl !== "local")
        state.chartTimer = setInterval(async () => {
          if (!current() || document.hidden || state.chartRefreshing) return;
          state.chartRefreshing = true;
          try {
            const refreshed = await Promise.allSettled(
              [...new Set([ticker, compare].filter(Boolean))].map((symbol) =>
                api("/api/prices/refresh", {
                  ticker: symbol,
                  source: sourceControl,
                  interval,
                }),
              ),
            );
            if (current()) await render(target);
            const failed = refreshed.filter((r) => r.status === "rejected");
            if (failed.length) throw Error(failed.map((r) => r.reason.message).join("; "));
          } catch (e) {
            showError(e);
          } finally {
            state.chartRefreshing = false;
          }
        }, seconds * 1000);
    }
    startAuto();
    if (!r.rows.length) {
      $("#chartMount").innerHTML =
        '<div class="empty-state"><p>No price history available. Check the ticker and use Refresh prices.</p></div>';
      return;
    }
    const bars = r.rows.map((row) => ({
      time: timeOf(row),
      ...Object.fromEntries(["open", "high", "low", "close"].map((k) => [k, Number(row[k])])),
    }));
    const values = (key) =>
      (signal?.rows || []).flatMap((row) =>
        row[key] == null ? [] : [{ time: timeOf(row), value: Number(row[key]) }],
      );
    const sma1 = values("sma50"),
      sma2 = values("sma200"),
      bb = { upper: values("bb_upper"), lower: values("bb_lower") },
      rsi = values("rsi"),
      macd = { macdLine: values("macd"), signalLine: values("macd_signal"), hist: values("macd_hist") };
    const numericSeries = Object.fromEntries(
      [
        "sma50",
        "sma200",
        "bb_upper",
        "bb_lower",
        "rsi",
        "macd",
        "macd_signal",
        "macd_hist",
        "roc_short",
        "roc_long",
        "trailing_high",
        "drawdown_pct",
        ...new Set(Object.values(signal?.catalog || {}).flatMap(s=>s.fields)),
      ].map((key) => [key, values(key)]),
    );
    const seriesMaps = Object.fromEntries(
      Object.entries(numericSeries).map(([key, values]) => [
        key,
        new Map(values.map((v) => [v.time, v.value])),
      ]),
    );
    const columns = [
      "date",
      "open",
      "high",
      "low",
      "close",
      "volume",
      "adjusted_close",
      ...Object.keys(numericSeries),
    ];
    const tableRows = r.rows.map((row) => ({
      ...row,
      ...Object.fromEntries(
        Object.entries(seriesMaps).map(([key, map]) => [key, map.get(timeOf(row)) ?? ""]),
      ),
    }));
    $("#chartDataTable").innerHTML =
      `<table><thead><tr>${columns.map((k) => `<th>${esc(k)}</th>`).join("")}</tr></thead><tbody>${[
        ...tableRows,
      ]
        .reverse()
        .map((row) => `<tr>${columns.map((k) => `<td>${esc(row[k] ?? "")}</td>`).join("")}</tr>`)
        .join("")}</tbody></table>`;
    $("#exportChartData").onclick = () => {
      const csv = [columns, ...tableRows.map((row) => columns.map((k) => row[k] ?? ""))]
        .map((row) => row.map((v) => '"' + String(v).replaceAll('"', '""') + '"').join(","))
        .join("\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `${ticker}-${interval}-indicators.csv`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
    const visibleBars = () => {
      const range = state.chartRange;
      if (range === "All") return bars;
      if (intraday && ["1D", "5D"].includes(range)) {
        const days = [...new Set(r.rows.map((row) => row.date.slice(0, 10)))];
        const first = days[Math.max(0, days.length - (range === "1D" ? 1 : 5))];
        return bars.filter((bar, i) => r.rows[i].date.slice(0, 10) >= first);
      }
      const days = { "1M": 30, "3M": 90, "6M": 180, "1Y": 365 }[range] || 365;
      const cutoff = (intraday ? bars.at(-1).time * 1000 : Date.parse(bars.at(-1).time)) - days * 86400000;
      return bars.filter((bar) => (intraday ? bar.time * 1000 : Date.parse(bar.time)) >= cutoff);
    };
    function markerTime(day) {
      if (day < r.rows[0].date.slice(0, 10) || day > r.rows.at(-1).date.slice(0, 10)) return null;
      if (interval === "1wk" || interval === "1mo") {
        const bucket = (value) => {
          if (interval === "1mo") return value.slice(0, 7);
          const d = new Date(value + "T12:00:00Z");
          d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
          return d.toISOString().slice(0, 10);
        };
        return r.rows.find((row) => bucket(row.date) === bucket(day))?.date;
      }
      return (
        r.rows.find((row) => row.date.slice(0, 10) >= day) &&
        timeOf(r.rows.find((row) => row.date.slice(0, 10) >= day))
      );
    }
    function redraw() {
      if (state.chart) state.chart.remove();
      const mount = $("#chartMount");
      if (!mount) return;
      mount.replaceChildren();
      const pane = state.chartIndicator || "none",
        height = pane === "none" ? 450 : 560;
      mount.style.height = height + "px";
      $('#paneInfo').hidden = pane === "none";
      const selected = [pane,...extraOverlays.filter(id=>$('#'+id).checked)].filter(id=>id!=="none");
      $('#studyStatus').textContent = selected.filter(id=>
        !(signal?.catalog?.[id]?.fields || []).some(field=>values(field).length)
      ).map(id=>id==='vwap' ? 'VWAP unavailable: this needs intraday candles from the session open with complete volume.'
        : `${signal?.catalog?.[id]?.name || id}: this needs at least ${signal?.catalog?.[id]?.minimum_history || "more"} complete candles.`).join(' ');
      const css = getComputedStyle(document.documentElement),
        chart = LightweightCharts.createChart(mount, {
          width: mount.clientWidth,
          height,
          layout: {
            background: {
              color: css.getPropertyValue("--surface-card").trim(),
            },
            textColor: css.getPropertyValue("--text-main").trim(),
          },
          grid: {
            vertLines: { color: css.getPropertyValue("--border").trim() },
            horzLines: { color: css.getPropertyValue("--border").trim() },
          },
          timeScale: {
            borderVisible: false,
            timeVisible: intraday,
            secondsVisible: false,
            ...(intraday
              ? {
                  tickMarkFormatter: (time, type) =>
                    new Date(time * 1000).toLocaleString(undefined, {
                      timeZone: metadata.timezone || "UTC",
                      ...(type >= 3
                        ? { hour: "2-digit", minute: "2-digit" }
                        : type === 0
                          ? { year: "numeric" }
                          : type === 1
                            ? { month: "short" }
                            : { day: "numeric" }),
                    }),
                }
              : {}),
          },
          ...(intraday
            ? {
                localization: {
                  timeFormatter: (time) => timeText({ timestamp: time }),
                },
              }
            : {}),
        });
      state.chart = chart;
      let visible = visibleBars(),
        base = visible[0]?.close || bars[0].close;
      const compareMap = new Map((comparison?.rows || []).map((row) => [timeOf(row), Number(row.close)]));
      const common = visible.find((bar) => compareMap.has(bar.time));
      const comparing = !!(compare && common),
        percentage = state.chartDisplay === "percent" || comparing;
      if (comparing) base = common.close;
      const price = (value) => (percentage ? (value / base - 1) * 100 : value);
      const format = percentage
        ? {
            type: "custom",
            formatter: (value) => value.toFixed(2) + "%",
            minMove: 0.01,
          }
        : { type: "price", precision: 2, minMove: 0.01 };
      chart.priceScale("right").applyOptions({
        mode: !percentage && state.chartScale === "log" ? 1 : 0,
      });
      $("[name=chartScale]").disabled = percentage;
      $("[name=chartDisplay]").disabled = comparing;
      $("[name=chartDisplay]").title = comparing
        ? "Comparison uses a shared percentage scale. Remove the comparison to return to price view."
        : "";
      $("#chartReturnBase").textContent = percentage
        ? `Returns since ${comparing ? timeText(r.rows[bars.indexOf(common)]) : timeText(r.rows[bars.indexOf(visible[0] || bars[0])])}. `
        : "";
      const candles = chart.addSeries(
        state.chartType === "line" ? LightweightCharts.LineSeries : LightweightCharts.CandlestickSeries,
        {
          upColor: "#34b38a",
          downColor: "#dd635f",
          borderVisible: false,
          wickUpColor: "#34b38a",
          wickDownColor: "#dd635f",
          color: "#69a9c5",
          priceFormat: format,
          title: ticker,
        },
      );
      candles.setData(
        bars.map((bar) =>
          state.chartType === "line"
            ? { time: bar.time, value: price(bar.close) }
            : {
                time: bar.time,
                ...Object.fromEntries(["open", "high", "low", "close"].map((k) => [k, price(bar[k])])),
              },
        ),
      );
      if (comparing)
        chart
          .addSeries(LightweightCharts.LineSeries, {
            color: "#c7ac75",
            lineWidth: 2,
            priceFormat: format,
            title: compare,
          })
          .setData(
            (comparison.rows || []).map((row) => ({
              time: timeOf(row),
              value: (Number(row.close) / compareMap.get(common.time) - 1) * 100,
            })),
          );
      if (compare && !common)
        $("#chartReturnBase").textContent = `${compare}: no matching candles available for this range. `;
      const volume = chart.addSeries(
        LightweightCharts.HistogramSeries,
        {
          priceFormat: { type: "volume" },
          lastValueVisible: false,
          priceLineVisible: false,
        },
        1,
      );
      volume.setData(
        r.rows.flatMap((row, i) =>
          row.volume === ""
            ? []
            : [
                {
                  time: timeOf(row),
                  value: Number(row.volume),
                  color: bars[i].close >= bars[i].open ? "#34b38a33" : "#dd635f33",
                },
              ],
        ),
      );
      volume.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0 } });
      for (const [id, values, color] of [
        ["sma50", sma1, "#60a5fa"],
        ["sma200", sma2, "#c4a0ef"],
        ["bb", bb.upper, "#8f9699"],
        ["bb", bb.lower, "#8f9699"],
        ["high", numericSeries.trailing_high, "#c7ac75"],
      ])
        if ($("#" + id).checked)
          chart
            .addSeries(LightweightCharts.LineSeries, {
              color,
              lineWidth: 1,
              priceFormat: format,
              lastValueVisible: false,
              priceLineVisible: false,
            })
            .setData(values.map((v) => ({ ...v, value: price(v.value) })));
      if (pane === "rsi")
        chart.addSeries(LightweightCharts.LineSeries, { color: "#c4a0ef", lineWidth: 1 }, 2).setData(rsi);
      if (pane === "macd") {
        chart
          .addSeries(LightweightCharts.LineSeries, { color: "#60a5fa", lineWidth: 1 }, 2)
          .setData(macd.macdLine);
        chart
          .addSeries(LightweightCharts.LineSeries, { color: "#f59e0b", lineWidth: 1 }, 2)
          .setData(macd.signalLine);
        chart.addSeries(LightweightCharts.HistogramSeries, {}, 2).setData(macd.hist);
      }
      for (const [field, label, color] of extraPanes[pane] || [])
        chart.addSeries(LightweightCharts.LineSeries, {color, lineWidth:1, title:label}, 2).setData(values(field));
      if ($("#vwap").checked)
        chart.addSeries(LightweightCharts.LineSeries, {color:"#cbb37c",lineWidth:2,title:"Session VWAP",priceFormat:format})
          .setData(values("vwap").map(v=>({...v,value:price(v.value)})));
      let drawCloud = () => {};
      if ($("#ichimoku").checked) {
        for (const [field, color] of [["tenkan","#72a9c5"],["kijun","#cf817b"],["cloud_a","#7dad98"],["cloud_b","#cbb37c"],["chikou","#a598c7"]])
          chart.addSeries(LightweightCharts.LineSeries, {color,lineWidth:1,title:field,priceFormat:format,lastValueVisible:false,priceLineVisible:false})
            .setData(values(field).map(v=>({...v,value:price(v.value)})));
        drawCloud = cloudDrawing({chart,mount,candles,rows:r.rows,timeOf,price,displacement:signal.params.parameters.ichimoku.displacement});
        chart.timeScale().subscribeVisibleLogicalRangeChange(()=>requestAnimationFrame(drawCloud));
        mount.onpointermove=()=>requestAnimationFrame(drawCloud);
      }
      const holding = state.data.portfolio.holdings.find((h) => h.ticker === ticker);
      if (holding?.basis_complete && holding.shares)
        candles.createPriceLine({
          price: price(holding.cost_basis / holding.shares),
          color: "#dd635f",
          lineWidth: 1,
          lineStyle: 2,
          title: "Average basis",
        });
      for (const j of state.data.journal.filter(
        (j) => j.ticker === ticker && j.trigger_kind.startsWith("price_") && j.trigger_value,
      ))
        candles.createPriceLine({
          price: price(Number(j.trigger_value)),
          color: "#f59e0b",
          lineWidth: 1,
          lineStyle: 2,
          title: "Journal trigger",
        });
      const markers = [
        ...($("#sequential").checked ? sequentialMarkers(r.rows,timeOf).map(m=>({...m,day:null})) : []),
        ...state.data.journal
          .filter((j) => j.ticker === ticker)
          .map((j) => ({
            day: j.date,
            text: j.action,
            position: "belowBar",
            color: "#60a5fa",
            shape: "circle",
          })),
        ...(state.data.filings || [])
          .filter((f) => f.ticker === ticker)
          .map((f) => ({
            day: f.date,
            text: f.form,
            position: "aboveBar",
            color: "#dd635f",
            shape: "square",
          })),
      ]
        .map(({ day, ...marker }) => day === null ? marker : ({ ...marker, time: markerTime(day) }))
        .filter((m) => m.time != null)
        .sort((a, b) => (a.time > b.time ? 1 : a.time < b.time ? -1 : 0));
      if (markers.length) LightweightCharts.createSeriesMarkers(candles, markers);
      mount.dataset.markerCount = markers.length;
      const panes = chart.panes();
      panes[0]?.setHeight(300);
      panes[1]?.setHeight(85);
      panes[2]?.setHeight(115);
      const show = (row) => {
        $("#chartReadout").innerHTML =
          `<b>` +
          `${esc(timeText(row))}` +
          `</b>` +
          `${["open", "high", "low", "close"]
            .map((k) => `<span>${k[0].toUpperCase()} <strong>${money(Number(row[k]), 2)}</strong></span>`)
            .join("")}` +
          `<span>Vol <strong>` +
          `${row.volume === "" ? "—" : Number(row.volume).toLocaleString()}` +
          `</strong></span>`;
      };
      show(r.rows.at(-1));
      chart.subscribeCrosshairMove((param) =>
        {show(r.rows.find((row) => timeOf(row) === param.time) || r.rows.at(-1)); requestAnimationFrame(drawCloud);},
      );
      const facts = [
        ["Last close", money(bars.at(-1).close, 2)],
        [`SMA ${p.sma50}`, money(sma1.at(-1)?.value, 2)],
        [`SMA ${p.sma200}`, money(sma2.at(-1)?.value, 2)],
        [`RSI ${p.rsi}`, rsi.at(-1)?.value?.toFixed(1) || "Unavailable"],
      ];
      $("#technicalFacts").innerHTML =
        '<span class="eyebrow">Technical facts</span>' +
        facts.map(([label, value]) => `<span>${label}<b class="num">${value}</b></span>`).join("");
      chart.timeScale().subscribeVisibleTimeRangeChange((bounds) => {
        if (!bounds || !current() || state.chart !== chart || !mount.isConnected) return;
        const canonical = (t) =>
          typeof t === "object"
            ? `${t.year}-${String(t.month).padStart(2, "0")}-${String(t.day).padStart(2, "0")}`
            : t;
        state.chartContext = {
          ticker,
          source: source,
          interval,
          from: canonical(bounds.from),
          to: canonical(bounds.to),
          periods: p,
          display: {
            type: state.chartType || "candles",
            scale: state.chartScale || "linear",
            view: percentage ? "percent" : "price",
            comparison: comparing ? compare : "",
            overlays: Object.fromEntries(
              ["sma50", "sma200", "bb", "high"].map((id) => [id, $("#" + id).checked]),
            ),
            baseline_time: comparing ? common.time : (visible[0] || bars[0]).time,
            pane,
          },
        };
        renderContexts();
      });
      if (state.chartRange === "All" || visible.length < 2) chart.timeScale().fitContent();
      else chart.timeScale().setVisibleRange({ from: visible[0].time, to: visible.at(-1).time });
      state.chartObserver?.disconnect();
      state.chartObserver = new ResizeObserver(() => {
        if (state.chart !== chart || !mount.clientWidth || chart.options().width === mount.clientWidth)
          return;
        const bounds = chart.timeScale().getVisibleLogicalRange();
        chart.applyOptions({ width: mount.clientWidth });
        if (bounds) chart.timeScale().setVisibleLogicalRange(bounds);
        requestAnimationFrame(drawCloud);
      });
      state.chartObserver.observe(mount);
      requestAnimationFrame(drawCloud);
    }
    $$("[data-chart-range]").forEach(
      (button) =>
        (button.onclick = () => {
          state.chartRange = button.dataset.chartRange;
          $$("[data-chart-range]").forEach((b) => {
            b.classList.toggle("active", b === button);
            b.setAttribute("aria-pressed", String(b === button));
          });
          save();
          redraw();
        }),
    );
    for (const id of ["sma50", "sma200", "bb", "high", ...extraOverlays])
      $("#" + id).onchange = () => {
        state.chartOverlays = {
          ...state.chartOverlays,
          [id]: $("#" + id).checked,
        };
        save();
        redraw();
      };
    $("[name=indicator]").onchange = (e) => {
      state.chartIndicator = e.target.value;
      save();
      redraw();
    };
    for (const name of ["chartType", "chartScale", "chartDisplay"])
      $("[name=" + name + "]").onchange = (e) => {
        state[name] = e.target.value;
        save();
        redraw();
      };
    redraw();
    save();
  }
  return { render, stop, context };
}
