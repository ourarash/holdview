import { indicatorDetails } from "./ui-format.js";
import { actionPill } from "./action-ui.js";
import { chartToolbar, isIntraday, candleLabel, chartRanges, defaultChartRange } from "./chart-toolbar.js";
import { legacyPeriods, signalPanel, miniSignal } from "./signal-ui.js";
import { extraOverlays, extraPanes, selectStudy, sequentialMarkers, cloudDrawing } from "./chart-studies.js";
import { overlayChoices, paneNames, defaultMarks, applyPreset } from "./chart-controls.js";
import { chartExperience } from "./chart-experience.js";
import { paintQuote, quoteStatus } from './ticker-quotes.js';
import { vixChartPreview } from './vix-chart-preview.js';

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
    "chartPanes",
    "chartSignals",
    "chartMarks",
    "chartMuted",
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
  const cache = new Map(), pending = new Map();
  const stop = () => {
    state.chartStudyUpdate = null;
    state.chartCleanup?.();
    state.chartCleanup = null;
    state.chartMenuCleanup?.();
    state.chartMenuCleanup = null;
    clearInterval(state.chartTimer);
    state.chartTimer = null;
    if (!state.chartPinned) state.chartContext = null;
  };
  const context = () =>
    state.chartContext &&
    ((state.view === "ticker" && state.tab === "chart") ||
      (state.chartPinned && state.chartContext.ticker === state.ticker))
      ? state.chartContext
      : null;
  async function render(target, prepared = null) {
    const menuKey=el=>el.id?'#'+el.id:el.dataset.tune?'[data-tune="'+el.dataset.tune+'"]':el.classList.length?'details.'+[...el.classList].join('.'):null;
    // A background update keeps every open menu. A full rebuild keeps only menus opened while it was
    // loading (e.g. Studies & Settings clicked right after applying a comparison), not stale ones.
    const openAtStart=new Set(target.querySelectorAll('details[open]'));
    const drafts=prepared?[...target.querySelectorAll('input[name]:not([type=checkbox]):not([type=radio])')].map(el=>[el.name,el.value]):[];
    const scope=JSON.stringify([state.ticker,state.chartInterval || "1d",state.chartSource || ""]);
    const sameScope=target._chartScope===scope;target._chartScope=scope;
    let preservedRange;
    try { if(sameScope && target.querySelector("#chartMount canvas")) preservedRange=state.chart?.timeScale().getVisibleLogicalRange(); } catch {}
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
      (state.chartInterval || "1d") === interval &&
      (state.chartSource || (state.data.demo ? "" : "yahoo")) === source &&
      state.tab === "chart" &&
      target.isConnected &&
      sequence === state.chartSeq;
    const key=JSON.stringify([ticker,source,interval,p,state.chartCompare || ""]);
    const saved=prepared || cache.get(key);
    const preview = !saved && ticker === "^VIX" && interval === "1d"
      ? vixChartPreview(target, state.data.market_outlook?.vix, esc, () => render(target).catch(showError))
      : null;
    if (preview) state.chartCleanup = preview.dispose;
    if(!saved && !preview) target.innerHTML = `<div class="card chart-loading" role="status"><span class="shimmer-text">Opening saved ${esc(ticker)} prices…</span></div>`;
    let warning=saved?.warning || "", refreshAttempted=false;
    const cachedHistory=(symbol)=>api(`/api/prices?ticker=${encodeURIComponent(symbol)}&source=${source}&interval=${interval}`);
    let r=saved?.r, signal=saved?.signal, comparison=saved?.comparison;
    if(!r) {
      try { r=await cachedHistory(ticker); } catch(e) { warning=e.message;r={rows:[],source:[]}; }
      if(!current()) return;
      if(!r.rows.length && source === "yahoo") {
        if (!preview) target.innerHTML=`<div class="card chart-loading" role="status"><span class="shimmer-text">Fetching ${esc(ticker)} ${esc(candleLabel(interval).toLowerCase())} prices…</span></div>`;
        refreshAttempted = true;
        try {await api("/api/prices/refresh",{ticker,source,interval,use_cache:true});r=await cachedHistory(ticker);}catch(e){warning=e.message;}
        if (!current()) return;
      }
      if (!r.rows.length && preview) {
        preview.failed(warning);
        return;
      }
    }
    const summary=state.data.signals?.[ticker];
    const summaryClose=summary?.modules?.sma?.values?.close;
    if(!signal && summary?.interval === interval && summary?.source === (source || r.source[0]?.source) && summary?.bar_date === r.rows.at(-1)?.date?.slice(0,10) && summary?.catalog && summaryClose != null && Number(summaryClose) === Number(r.rows.at(-1)?.close)) {
      signal={...summary,rows:r.rows,latest:Object.assign({},...Object.values(summary.modules || {}).map((m)=>m.values || {}))};
    }
    const compare=/^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(state.chartCompare || "") && state.chartCompare!==ticker ? state.chartCompare : "";
    if(signal) {r={...r,rows:signal.rows};state.signalSnapshot=signal;state.data.signals[ticker]=signal;state.data.actions[ticker]=signal.action;}
    if(!current())return;
    if(!target._chartInteractionBound) {
      target._chartInteractionBound=true;
      let releasePointer;
      target.addEventListener("pointerdown",()=>{clearTimeout(releasePointer);target._chartPointerDown=true;},{capture:true,passive:true});
      // Pointerup precedes click; keep the old controls mounted through the click's default action.
      for(const event of ["pointerup","pointercancel"])window.addEventListener(event,()=>{
        releasePointer=setTimeout(()=>{target._chartPointerDown=false;},0);
      },{passive:true});
    }
    const complete=async(force=false)=>{
      if(prepared && !force)return;
      if(!pending.has(key)) pending.set(key,(async()=>{
        let message=refreshAttempted ? warning : "";
        if(source === "yahoo" && !refreshAttempted)try{await api("/api/prices/refresh",{ticker,source,interval,use_cache:true});}catch(e){message=e.message;}
        const results=await Promise.allSettled([cachedHistory(ticker),api("/api/signals/read",{ticker,interval,source,periods:p}),compare?cachedHistory(compare):Promise.resolve(null),api("/api/chart/context?ticker="+encodeURIComponent(ticker))]);
        const next={r:results[0].status==="fulfilled"?results[0].value:r,signal:results[1].status==="fulfilled"?results[1].value:null,comparison:results[2].status==="fulfilled"?results[2].value:null,warning:message};
        if(results[1].status==="rejected")next.warning+=(next.warning?" · ":"")+"Indicators could not be updated. "+results[1].reason.message;
        if(results[3].status==="fulfilled" && current()) {
          for(const field of ["journal","filings"])state.data[field]=[...(state.data[field] || []).filter(item=>item.ticker!==ticker),...results[3].value[field]];
        }
        cache.set(key,next);return next;
      })().finally(()=>pending.delete(key)));
      try {const next=await pending.get(key);
        while(current() && (target._chartPointerDown || target.querySelector('.indicator-settings[open]') ||
          (target.contains(document.activeElement) && document.activeElement.matches('input,select,textarea'))))
          await new Promise(resolve=>setTimeout(resolve,50));
        if(current())await render(target,next);
      }catch(e){if(current())showError(e);}
    };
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
    const quote=paintQuote({state,ticker,quote:r.quote,esc,money});
    if (!current()) return;
    if (signal) {
      if ($(".header-trend")) $(".header-trend").innerHTML = miniSignal(signal, ticker, esc);
      if ($("#holdingAction")) $("#holdingAction").innerHTML = actionPill(signal.action, esc, { log: false });
    }
    const holdingQuote = state.data.portfolio.holdings.find((h) => h.ticker === ticker);
    const weightNode = $(".ticker-weight");
    if (weightNode && holdingQuote)
      weightNode.textContent =
        (holdingQuote.weight_total == null ? "Unknown" : holdingQuote.weight_total.toFixed(1) + "%") +
        " of total";
    const status=quoteStatus(quote,money);
    const expanded=[...target.querySelectorAll('details[open]')].filter(el=>prepared||!openAtStart.has(el)).map(menuKey).filter(Boolean);
    if (preview) {
      preview.dispose();
      if (state.chartCleanup === preview.dispose) state.chartCleanup = null;
    }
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
      `${chartToolbar({ source: sourceControl, interval, range: state.chartRange, settings: state, catalog: signal?.catalog || {}, esc })}` +
      `<p id="studyStatus" class="help" aria-live="polite"></p>` +
      `<p class="chart-source-note">` +
      `${sourceControl === "yahoo" ? "Yahoo Finance · regular session · prices may be delayed. " : ""}` +
      `${metadata.fetched ? "Fetched " + esc(new Date(metadata.fetched).toLocaleString()) + ". " : ""}` +
      `<span id="chartReturnBase"></span><span id="chartAutoStatus"></span></p><div id="chartReadout"` +
      ` class="chart-readout" aria-label="Chart OHLCV"></div><div class="chart-with-signal"><div id="chartMount"` +
      ` class="chart-mount" data-calculations-ready="${!!signal?.distances}"></div>${signalPanel(signal, esc)}</div><div id="technicalFacts" class="technical-facts"></div><details` +
      ` class="chart-provenance"><summary>Source and adjustments</summary><p class="help">` +
      `${esc(r.chart_note || "")}` +
      `</p><p class="help">` +
      `${esc(metadata.adjustment || "")}` +
      `</p></details><details id="chartDataDetails"><summary>View chart data (` +
      `${r.rows.length}` +
      ` rows)</summary><div class="button-row"><button class="chart-tool-button"` +
      ` id="exportChartData">Download chart CSV</button></div><div id="chartDataTable"` +
      ` class="table-wrap"></div></details><p class="help"><a` +
      ` href="https://www.tradingview.com/lightweight-charts/" target="_blank" rel="noopener">Charts` +
      ` by TradingView Lightweight Charts</a></p></div>`;
    $("#exportChartData").disabled=!signal?.distances;
    $("#exportChartData").textContent=signal?.distances?"Download chart CSV":"Preparing calculated chart data…";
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
    for (const [id] of overlayChoices)
      $("#" + id).checked = state.chartOverlays?.[id] ?? ["sma50", "cost"].includes(id);
    state.chartPanes ||=
      state.chartIndicator && state.chartIndicator !== "none" ? [state.chartIndicator] : [];
    state.chartMarks = { ...defaultMarks, ...state.chartMarks };
    for (const name of Object.keys(paneNames)) $("#pane-" + name).checked = state.chartPanes.includes(name);
    $$("[data-mark-study]").forEach((el) => (el.checked = !!state.chartMarks[el.dataset.markStudy]));
    const menu = $(".indicator-settings");
    const outside = (e) => {
      if (!menu.contains(e.target)) menu.open = false;
    };
    const escape = (e) => {
      if (e.key === "Escape") menu.open = false;
    };
    document.addEventListener("click", outside);
    document.addEventListener("keydown", escape);
    state.chartMenuCleanup = () => {
      document.removeEventListener("click", outside);
      document.removeEventListener("keydown", escape);
    };
    $("#closeStudies").onclick = () => (menu.open = false);
    const rerender = () => {
      save();
      render(target).catch(showError);
    };
    const studyInfo = (key) => {
      const name =
        { sma50: "sma", sma200: "sma", bb: "bollinger", high: "drawdown" }[key] || key.replace("pane-", "");
      const spec = signal?.catalog?.[name];
      if (!spec)
        return modal(
          "Chart context",
          `<p>` +
            "".concat(
              esc(
                {
                  fib:
                    "Fibonacci retracements use the highest high and lowest low in the visible cached candles, with" +
                    " the most recent extreme on ties. They are reference levels, not targets.",
                  cost: "Average imported cost per share is drawn only when all accounts have current reconciled lots and complete matching basis.",
                  lots: "Each reconciled tax lot gets its own imported basis-per-share line, with account and holding-period context.",
                  journal:
                    "Journal markers show your recorded decision date and reason. They do not imply an execution time or fill.",
                  filings: "SEC markers show the source filing date, not when you first saw it.",
                  insiders:
                    "Insider markers show reported open-market trades on their trade dates, with the later" +
                    " disclosure date in the event card. Their exact execution time is unavailable; this is delayed" +
                    " research evidence.",
                }[key] || "This needs a selected indicator.",
              ),
            ) +
            `</p>`,
        );
      modal(spec.name,indicatorDetails({...spec,values:Object.fromEntries(spec.fields.map((k)=>[k,signal?.latest?.[k]]))},esc));
    };
    $$("[data-study-info]").forEach((el) => (el.onclick = () => studyInfo(el.dataset.studyInfo)));
    $("#paneInfo").onclick = () => studyInfo(state.chartIndicator);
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
      if($(".chart-settings"))$(".chart-settings").open=false;
      const panel = $("#indicatorSettings"),
        left = event.target.getBoundingClientRect().left;
      panel.style.left = Math.max(12 - left, Math.min(0, innerWidth - left - panel.offsetWidth - 12)) + "px";
    };
    $("#indicatorSettings").onsubmit = async (e) => {
      e.preventDefault();
      const form = new FormData(e.target);
      const values = Object.fromEntries(Object.keys(defaults).map((k) => [k, Number(form.get(k))]));
      if (values.macd_fast >= values.macd_slow) {
        $("#indicatorError").textContent = "MACD fast must be shorter than slow.";
        return;
      }
      const parameters = {};
      for (const [name, spec] of Object.entries(signal?.catalog || {})) {
        const supplied = Object.fromEntries(
          Object.keys(spec.parameters)
            .filter((k) => form.has(`module_${name}_${k}`))
            .map((k) => [k, form.get(`module_${name}_${k}`)]),
        );
        if (Object.keys(supplied).length) parameters[name] = supplied;
      }
      Object.assign(parameters, {
        sma: { fast: values.sma50, slow: values.sma200 },
        rsi: { period: values.rsi },
        bollinger: { period: values.bb, multiplier: values.bb_mult },
        macd: { fast: values.macd_fast, slow: values.macd_slow, signal: values.macd_signal },
      });
      try {
        await api("/api/signals/settings", { ticker, settings: { interval, parameters } });
      } catch (error) {
        $("#indicatorError").textContent = error.message;
        return;
      }
      state.chartPeriods = values;
      rerender();
    };
    $("#resetStudies").onclick = async () => {
      try {
        const cfg = await api(
          `/api/signals/settings?ticker=${encodeURIComponent(ticker)}&interval=${interval}&defaults=1`,
        );
        await api("/api/signals/settings", { ticker, settings: { interval, parameters: cfg.parameters } });
        state.chartPeriods = legacyPeriods(cfg.parameters);
        state.chartOverlays = { sma50: true, cost: true };
        state.chartPanes = [];
        state.chartIndicator = "none";
        state.chartMuted = {};
        state.chartSignals = false;
        rerender();
      } catch (error) {
        $("#indicatorError").textContent = error.message;
      }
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
            if (current()) { cache.delete(key); await complete(true); }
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
      complete();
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
        ...new Set(Object.values(signal?.catalog || {}).flatMap((s) => s.fields)),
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
    const tableRows = r.rows.map((row) => ({ ...row }));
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
    let firstDraw = true;
    function redraw(keepRange = true) {
      const previousRange =
        !firstDraw && keepRange ? state.chart?.timeScale().getVisibleLogicalRange() : null;
      firstDraw = false;
      state.chartCleanup?.();
      if (state.chart) state.chart.remove();
      const mount = $("#chartMount");
      if (!mount) return;
      mount.replaceChildren();
      const pane = state.chartIndicator || "none";
      const chartHeight = () => 450 + state.chartPanes.length * 115;
      const height = chartHeight();
      mount.style.height = height + "px";
      $(".indicator-settings > summary").textContent =
        `Studies & Settings (${overlayChoices.filter(([id]) => $("#" + id).checked).length + state.chartPanes.length}) ⌄`;
      $("#paneInfo").hidden = pane === "none";
      const selected = [pane, ...extraOverlays.filter((id) => $("#" + id).checked)].filter(
        (id) => id !== "none",
      );
      $("#studyStatus").textContent = selected
        .filter((id) => !(signal?.catalog?.[id]?.fields || []).some((field) => values(field).length))
        .map((id) =>
          id === "vwap"
            ? "VWAP unavailable: this needs intraday candles from the session open with complete volume."
            : `${signal?.catalog?.[id]?.name || id}: this needs at least ${signal?.catalog?.[id]?.minimum_history || "more"} complete candles.`,
        )
        .join(" ");
      const css = getComputedStyle(document.documentElement),
        chart = LightweightCharts.createChart(mount, {
          width: mount.clientWidth,
          height,
          handleScroll: { mouseWheel: false },
          handleScale: { mouseWheel: false, pinch: true },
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
            rightOffset: 2,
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
      const curves = [
        { key: "close", field: "close", label: ticker, color: "#72a9c5", series: candles, pane: 0 },
      ];
      const addCurve = (field, label, color, pane = 0, type = LightweightCharts.LineSeries) => {
        const series = chart.addSeries(
          type,
          {
            color,
            lineWidth: 1,
            title: label,
            lastValueVisible: false,
            priceLineVisible: false,
            ...(pane === 0 ? { priceFormat: format } : {}),
          },
          pane,
        );
        series.setData(values(field).map((v) => ({ ...v, value: pane === 0 ? price(v.value) : v.value })));
        curves.push({ key: field, field, label, color, series, pane });
        return series;
      };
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
      if (comparing) {
        const series = chart.addSeries(LightweightCharts.LineSeries, {
          color: "#cbb37c",
          lineWidth: 2,
          priceFormat: format,
          title: compare,
        });
        series.setData(
          comparison.rows.map((row) => ({
            time: timeOf(row),
            value: (Number(row.close) / compareMap.get(common.time) - 1) * 100,
          })),
        );
        curves.push({
          key: "comparison",
          label: compare,
          color: "#cbb37c",
          series,
          pane: 0,
          getValue: (row) => comparison.rows.find((v) => timeOf(v) === timeOf(row))?.close,
          explanation:
            "Benchmark on a shared percentage scale, starting at the first matching visible candle.",
        });
      }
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
          row.volume == null || row.volume === ""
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
      curves.push({
        key: "volume",
        field: "volume",
        label: "Volume",
        color: "#94a1a7",
        series: volume,
        pane: 1,
      });
      for (const [id, field, label, color] of [
        ["sma50", "sma50", `SMA ${p.sma50}`, "#72a9c5"],
        ["sma200", "sma200", `SMA ${p.sma200}`, "#a598c7"],
        ["bb", "bb_upper", "Bollinger upper", "#94a1a7"],
        ["bb", "bb_lower", "Bollinger lower", "#94a1a7"],
        ["high", "trailing_high", "Trailing high", "#cbb37c"],
      ])
        if ($("#" + id).checked) addCurve(field, label, color);
      state.chartPanes.forEach((name, index) => {
        const paneIndex = index + 2;
        const fields =
          name === "rsi"
            ? [["rsi", `RSI ${p.rsi}`, "#a598c7"]]
            : name === "macd"
              ? [
                  ["macd", "MACD", "#72a9c5"],
                  ["macd_signal", "MACD signal", "#cbb37c"],
                  ["macd_hist", "MACD histogram", "#94a1a7"],
                ]
              : extraPanes[name] || [];
        for (const [field, label, color] of fields)
          addCurve(
            field,
            label,
            color,
            paneIndex,
            field === "macd_hist" ? LightweightCharts.HistogramSeries : LightweightCharts.LineSeries,
          );
      });
      if ($("#vwap").checked) addCurve("vwap", "Session VWAP", "#cbb37c");
      let drawCloud = () => {};
      if ($("#ichimoku").checked && signal?.params?.parameters?.ichimoku) {
        for (const [field, label, color] of [
          ["tenkan", "Tenkan", "#72a9c5"],
          ["kijun", "Kijun", "#cf817b"],
          ["cloud_a", "Cloud A", "#7dad98"],
          ["cloud_b", "Cloud B", "#cbb37c"],
          ["chikou", "Chikou (lagging)", "#a598c7"],
        ])
          addCurve(field, label, color);
        drawCloud = cloudDrawing({
          chart,
          mount,
          candles,
          rows: r.rows,
          timeOf,
          price,
          displacement: signal.params.parameters.ichimoku.displacement,
          enabled: () => !state.chartMuted?.cloud_a && !state.chartMuted?.cloud_b,
        });
        chart.timeScale().subscribeVisibleLogicalRangeChange(() => requestAnimationFrame(drawCloud));
        mount.onpointermove = () => requestAnimationFrame(drawCloud);
      }
      const guide = (raw, label, color) =>
        candles.createPriceLine({
          price: price(Number(raw)),
          color,
          lineWidth: 1,
          lineStyle: 2,
          title: label,
        });
      const lineAdapter = (lines) => ({
        applyOptions: ({ visible }) =>
          lines.forEach((line) => line.applyOptions({ lineVisible: visible, axisLabelVisible: visible })),
      });
      if ($("#cost").checked && signal?.cost_lines?.average != null) {
        const raw = signal.cost_lines.average,
          line = guide(raw, "Average basis", "#cf817b");
        curves.push({
          key: "cost",
          label: "Average basis",
          color: "#cf817b",
          series: lineAdapter([line]),
          getValue: () => raw,
          explanation: signal.cost_lines.method,
        });
      }
      if ($("#lots").checked && signal?.cost_lines?.lots?.length) {
        const lines = signal.cost_lines.lots.map((l) =>
          guide(l.price, `${l.account} · ${l.term || "term unknown"} · ${l.shares} shares`, "#a598c7"),
        );
        curves.push({
          key: "lots",
          label: "Tax lots",
          color: "#a598c7",
          series: lineAdapter(lines),
          getValue: () => `${lines.length} reconciled lots`,
          explanation: signal.cost_lines.lots
            .map(
              (l) =>
                `${l.account}: ${l.shares} shares, ${l.term || "term unavailable"}, basis/share $${l.price}.`,
            )
            .join(" "),
        });
      }
      if (($("#cost").checked || $("#lots").checked) && signal?.cost_lines?.unavailable)
        $("#studyStatus").textContent +=
          " Cost basis unavailable: current reconciled lots and matching complete basis are needed.";
      const journal = state.data.journal.filter((j) => j.ticker === ticker);
      if ($("#journal").checked)
        journal
          .filter((j) => j.trigger_kind.startsWith("price_") && j.trigger_value)
          .forEach((j, index) => {
            const line = guide(j.trigger_value, "Journal trigger", "#cbb37c");
            curves.push({
              key: "trigger" + index,
              label: `Journal trigger ${index + 1}`,
              color: "#cbb37c",
              series: lineAdapter([line]),
              getValue: () => j.trigger_value,
              explanation: `${j.trigger_kind}: ${j.reason || "No reason recorded."}`,
            });
          });
      let fibState = { levels: [] },
        fibLines = [],
        fibTimer,
        fibRequest = 0;
      if ($("#fib").checked)
        for (const [index, label] of ["23.6%", "38.2%", "50.0%", "61.8%"].entries())
          curves.push({
            key: "fib" + index,
            label: "Fib " + label,
            color: "#cbb37c",
            series: {
              applyOptions: ({ visible }) =>
                fibLines[index]?.applyOptions({ lineVisible: visible, axisLabelVisible: visible }),
            },
            getValue: () => fibState.levels[index]?.price,
            explanation:
              "Visible-range Fibonacci retracement from the most recent observed highest high and lowest low. A reference level, not a predicted target.",
          });
      const technical = state.chartSignals
        ? (signal?.chart_events || [])
            .filter((e) => state.chartMarks[e.study])
            .map((e) => ({ ...e, time: intraday ? Number(e.time) : e.time }))
        : [];
      const insiderMarks = $("#insiders").checked
        ? (state.data.following?.items || []).filter(
            (row) => row.ticker === ticker && row.source_kind === "insiders" && !row.routine,
          )
        : [];
      const events = [
        ...technical,
        ...insiderMarks.map((row) => ({
          time: markerTime(row.traded),
          label: `Insider ${row.type}`,
          reason: `${row.person}: ${row.shares} reported shares. Traded ${row.traded}; disclosed ${row.disclosed} (${row.lag_days} days later).`,
          coverage:
            "A delayed disclosed transaction. Its exact execution time is unavailable; this is not a current trade instruction.",
        })),
        ...($("#filings").checked
          ? (state.data.filings || [])
              .filter((f) => f.ticker === ticker)
              .map((f) => ({
                time: markerTime(f.date),
                label: `SEC ${f.form}`,
                reason: `Filed ${f.date}.`,
                coverage: "Filing date; not an execution time or a claim that the filing was reviewed.",
              }))
          : []),
        ...($("#journal").checked
          ? journal.map((j) => ({
              time: markerTime(j.date),
              label: `Journal · ${j.action}`,
              reason: j.reason || "No reason recorded.",
            }))
          : []),
      ];
      const markers = [
        ...insiderMarks.map((row) => ({
          day: row.traded,
          text: `Insider ${row.type}`,
          position: row.type === "buy" ? "belowBar" : "aboveBar",
          color: row.type === "buy" ? "#7dad98" : "#cf817b",
          shape: row.type === "buy" ? "arrowUp" : "arrowDown",
        })),
        ...[...new Map(technical.map((e) => [`${e.time}:${e.direction > 0 ? "up" : "down"}`, e])).values()].map((e) => ({
          time: e.time,
          day: null,
          text: "",
          position: e.direction > 0 ? "belowBar" : "aboveBar",
          color: e.direction > 0 ? "#7dad98" : "#cf817b",
          shape: e.direction > 0 ? "arrowUp" : "arrowDown",
        })),
        ...($("#sequential").checked
          ? sequentialMarkers(r.rows, timeOf).map((m) => ({ ...m, day: null }))
          : []),
        ...($("#journal").checked ? state.data.journal : [])
          .filter((j) => j.ticker === ticker)
          .map((j) => ({
            day: j.date,
            text: "Journal · " + j.action,
            position: "belowBar",
            color: "#60a5fa",
            shape: "circle",
          })),
        ...($("#filings").checked ? state.data.filings || [] : [])
          .filter((f) => f.ticker === ticker)
          .map((f) => ({
            day: f.date,
            text: f.form,
            position: "aboveBar",
            color: "#dd635f",
            shape: "square",
          })),
      ]
        .map(({ day, ...marker }) => (day === null ? marker : { ...marker, time: markerTime(day) }))
        .filter((m) => m.time != null)
        .sort((a, b) => (a.time > b.time ? 1 : a.time < b.time ? -1 : 0));
      if (markers.length) LightweightCharts.createSeriesMarkers(candles, markers);
      mount.dataset.markerCount = markers.length;
      const panes = chart.panes();
      panes[0]?.setHeight(Math.max(260, height - 115 * Math.max(0, panes.length - 2) - 115));
      panes[1]?.setHeight(85);
      panes.slice(2).forEach((pane) => pane.setHeight(115));
      const experience = chartExperience({
        chart,
        mount,
        curves,
        rows: r.rows,
        timeOf,
        signal: signal || { catalog: {} },
        currency: metadata.currency || "USD",
        state,
        esc,
        modal,
        save,
        events,
      });
      state.chartCleanup = () => {
        experience.stop();
        clearTimeout(fibTimer);
      };
      const show = (row) => {
        // The crosshair can still fire after the chart was replaced (another stock or tab); skip it then.
        const readout = $("#chartReadout");
        if (!readout || !row) return;
        readout.innerHTML =
          `<b>` +
          `${esc(timeText(row))}` +
          `</b>` +
          `${["open", "high", "low", "close"]
            .map((k) => `<span>${k[0].toUpperCase()} <strong>${money(Number(row[k]), 2)}</strong></span>`)
            .join("")}` +
          `<span>Vol <strong>` +
          `${row.volume == null || row.volume === "" ? "—" : Number(row.volume).toLocaleString()}` +
          `</strong></span>`;
      };
      show(r.rows.at(-1));
      chart.subscribeCrosshairMove((param) => {
        show(r.rows.find((row) => timeOf(row) === param.time) || r.rows.at(-1));
        requestAnimationFrame(drawCloud);
      });
      const facts = [
        ["Last close", money(bars.at(-1).close, 2)],
        [`SMA ${p.sma50}`, money(r.rows.at(-1).sma50 == null ? null : Number(r.rows.at(-1).sma50), 2)],
        [`SMA ${p.sma200}`, money(r.rows.at(-1).sma200 == null ? null : Number(r.rows.at(-1).sma200), 2)],
        [`RSI ${p.rsi}`, r.rows.at(-1).rsi == null ? "Unavailable" : Number(r.rows.at(-1).rsi).toFixed(1)],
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
        if ($("#fib").checked) {
          clearTimeout(fibTimer);
          const request = ++fibRequest;
          fibTimer = setTimeout(async () => {
            try {
              const next = await api("/api/chart/levels", {
                ticker,
                source,
                interval,
                from: canonical(bounds.from),
                to: canonical(bounds.to),
              });
              if (state.chart !== chart || !mount.isConnected || request !== fibRequest) return;
              fibLines.forEach((line) => candles.removePriceLine(line));
              fibState = next;
              fibLines = next.levels.map((level, index) =>
                guide(level.price, `Fib ${["23.6", "38.2", "50.0", "61.8"][index]}%`, "#cbb37c"),
              );
              fibLines.forEach((line, index) =>
                line.applyOptions({
                  lineVisible: !state.chartMuted?.["fib" + index],
                  axisLabelVisible: !state.chartMuted?.["fib" + index],
                }),
              );
              mount.dataset.fibLevels = JSON.stringify(next.levels);
              experience.refresh();
              if (next.unavailable) $("#studyStatus").textContent += " " + next.unavailable;
            } catch (error) {
              if (state.chart === chart) $("#studyStatus").textContent = error.message;
            }
          }, 180);
        }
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
      if (previousRange) chart.timeScale().setVisibleLogicalRange(previousRange);
      else if (state.chartRange === "All" || visible.length < 2) chart.timeScale().fitContent();
      else chart.timeScale().setVisibleRange({ from: visible[0].time, to: visible.at(-1).time });
      state.chartObserver?.disconnect();
      state.chartObserver = new ResizeObserver(() => {
        if (state.chart !== chart || !mount.clientWidth) return;
        const height = chartHeight();
        if (chart.options().width === mount.clientWidth && chart.options().height === height) return;
        const bounds = chart.timeScale().getVisibleLogicalRange();
        mount.style.height = height + "px";
        chart.applyOptions({ width: mount.clientWidth, height });
        if (bounds) chart.timeScale().setVisibleLogicalRange(bounds);
        requestAnimationFrame(drawCloud);
        requestAnimationFrame(() => experience.refresh());
      });
      state.chartObserver.observe(mount);
      requestAnimationFrame(drawCloud);
      requestAnimationFrame(() => experience.refresh());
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
          redraw(false);
        }),
    );
    for (const [id] of overlayChoices)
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
      state.chartPanes = e.target.value === "none" ? [] : [e.target.value];
      for (const name of Object.keys(paneNames)) $("#pane-" + name).checked = state.chartPanes.includes(name);
      save();
      redraw();
    };
    for (const name of ["chartType", "chartScale", "chartDisplay"])
      $("[name=" + name + "]").onchange = (e) => {
        state[name] = e.target.value;
        save();
        redraw();
      };
    for (const name of Object.keys(paneNames))
      $("#pane-" + name).onchange = (e) => {
        state.chartPanes = Object.keys(paneNames).filter((k) => $("#pane-" + k).checked);
        state.chartIndicator = state.chartPanes[0] || "none";
        $("[name=indicator]").value = state.chartIndicator;
        save();
        redraw();
      };
    $$("[data-mark-study]").forEach(
      (el) =>
        (el.onchange = () => {
          state.chartMarks[el.dataset.markStudy] = el.checked;
          save();
          redraw();
        }),
    );
    function signalToggle() {
      $("#chartSignals").textContent = `▲▼ Signals: ${state.chartSignals ? "on" : "off"}`;
      $("#chartSignals").setAttribute("aria-pressed", String(!!state.chartSignals));
    }
    $("#chartSignals").onclick = () => {
      state.chartSignals = !state.chartSignals;
      signalToggle();
      save();
      redraw();
    };
    signalToggle();
    $("#spyComparison").setAttribute("aria-pressed", String(compare === "SPY"));
    $("#spyComparison").onclick = () => {
      state.chartCompare = compare === "SPY" ? "" : "SPY";
      state.chartDisplay = "percent";
      rerender();
    };
    $$("[data-chart-preset]").forEach(
      (el) =>
        (el.onclick = () => {
          applyPreset(state, el.dataset.chartPreset);
          for(const [id] of overlayChoices) $("#"+id).checked=!!state.chartOverlays?.[id];
          for(const name of Object.keys(paneNames)) $("#pane-"+name).checked=state.chartPanes.includes(name);
          $("[name=indicator]").value=state.chartIndicator;
          signalToggle();save();redraw();
        }),
    );
    state.chartStudyUpdate=(key)=>{
      selectStudy(state,key);
      for(const [id] of overlayChoices) $("#"+id).checked=!!state.chartOverlays?.[id];
      for(const name of Object.keys(paneNames)) $("#pane-"+name).checked=state.chartPanes.includes(name);
      $("[name=indicator]").value=state.chartIndicator;
      save();redraw();
    };
    redraw();
    if(preservedRange) state.chart?.timeScale().setVisibleLogicalRange(preservedRange);
    for(const selector of expanded){const el=target.querySelector(selector);if(el)el.open=true;}
    for(const [name,value] of drafts){const el=target.querySelector('input[name="'+name+'"]');if(el)el.value=value;}
    save();
    if(!prepared) complete();
  }
  return { render, stop, context };
}
