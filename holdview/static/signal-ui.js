import { actionPill } from "./action-ui.js";
export const legacyPeriods = (p) => ({
  sma50: p.sma.fast,
  sma200: p.sma.slow,
  rsi: p.rsi.period,
  bb: p.bollinger.period,
  bb_mult: Number(p.bollinger.multiplier),
  macd_fast: p.macd.fast,
  macd_slow: p.macd.slow,
  macd_signal: p.macd.signal,
});
const numeric = (value) =>
  value == null ? "Unavailable" : Number(value).toLocaleString(undefined, { maximumFractionDigits: 4 });
const signed = (value) =>
  value == null ? "Unavailable" : `${Number(value) > 0 ? "+" : ""}${numeric(value)}`;
const colors = ["#cf7772", "#8e989b", "#77af95"];
const bandHelp = [
  "Terracotta means a weaker historical trend, not an instruction to sell.",
  "Graphite means mixed or unavailable evidence, not low investment risk.",
  "Sage means a stronger historical trend, not a probability of a gain.",
];
function dial(signal, mini = false) {
  const point = (angle) => [
    100 + 78 * Math.cos((angle * Math.PI) / 180),
    100 - 78 * Math.sin((angle * Math.PI) / 180),
  ];
  const thresholds = signal?.params?.thresholds;
  const edges = [
    180,
    (1 - (Number(thresholds?.weak ?? -0.5) + 1) / 2) * 180,
    (1 - (Number(thresholds?.strong ?? 0.5) + 1) / 2) * 180,
    0,
  ];
  const arcs = colors
    .map((color, i) => {
      const a = point(edges[i]),
        b = point(edges[i + 1]);
      return `<path d="M${a.join(" ")} A78 78 0 0 1 ${b.join(" ")}" stroke="${color}"><title>${bandHelp[i]}</title></path>`;
    })
    .join("");
  const angle = signal?.score == null ? null : (1 - (Number(signal.score) + 1) / 2) * Math.PI;
  const x = angle == null ? 100 : 100 + 62 * Math.cos(angle),
    y = angle == null ? 100 : 100 - 62 * Math.sin(angle);
  return `<svg class="trend-dial ${mini ? "mini" : ""}" viewBox="0 0 200 118" aria-hidden="true">
    <g fill="none" stroke-width="13" opacity="${angle == null ? ".3" : ".85"}">${arcs}</g>
    ${angle == null ? "" : `<path d="M100 100 L${x} ${y}" class="dial-needle"/><circle cx="100" cy="100" r="5" class="dial-center"/>`}
    </svg>`;
}
function summary(signal) {
  if (!signal) return "No closed-candle reading yet. Open the chart to load history.";
  return (
    "".concat(signal.label) +
    `. ` +
    "".concat(signal.available ?? 0) +
    ` of 3 directional groups available.
    ` +
    "".concat(signal.source || "Source unavailable") +
    ` · ` +
    "".concat(signal.interval || "1d") +
    ` · closed candle ` +
    "".concat(signal.bar_time || signal.bar_date || "unavailable") +
    `.
    Score ` +
    "".concat(signed(signal.score)) +
    ` on a -1 to +1 scale. ` +
    "".concat(signal.formula || "") +
    `
    Terracotta: weaker; graphite: mixed; sage: stronger. This is not investment confidence.`
  );
}
export function miniSignal(signal, ticker, esc) {
  return `<span class="action-control mini-signal">
    <button class="mini-dial-button" data-signal-open="${esc(ticker)}" aria-label="Open trend chart for ${esc(ticker)}">
      ${dial(signal, true)}<span>${esc(signal?.label || "Unavailable")}</span></button>
    <button class="signal-info" data-signal-details="${esc(ticker)}" aria-label="Explain trend for ${esc(ticker)}"
      title="${esc(summary(signal))}">i</button><span class="signal-tooltip" role="tooltip">${esc(summary(signal))}</span></span>`;
}
function moduleInfo(module) {
  return `${module.explanation} ${module.formula}. Values: ${Object.entries(module.values)
    .map(([k, v]) => `${k}: ${v == null ? "Unavailable" : v}`)
    .join("; ")}.
    Minimum history: ${module.minimum_history} candles. Score: ${signed(module.score)}. Parameters: ${JSON.stringify(module.parameters)}.`;
}
export function signalPanel(signal, esc) {
  if (!signal) return '<aside class="signal-panel">Signal unavailable</aside>';
  const record = signal.track_record?.records.find((r) => r.kind === "gauge" && r.label === signal.label);
  return (
    `<aside class="signal-panel ` +
    "".concat(record?.no_edge ? "no-edge" : "") +
    `" aria-label="Trend gauge">
    <div class="card-header"><h3>Price trend</h3><button` +
    ` class="signal-info" data-signal-details="` +
    "".concat(esc(signal.ticker)) +
    `"
      title="` +
    "".concat(esc(summary(signal))) +
    `" aria-label="Explain trend for ` +
    "".concat(esc(signal.ticker)) +
    `">i</button></div>
    <button class="dial-button" data-signal-details="` +
    "".concat(esc(signal.ticker)) +
    `" title="` +
    "".concat(esc(summary(signal))) +
    `">
      ` +
    "".concat(dial(signal)) +
    `<strong>` +
    "".concat(esc(signal.label)) +
    `</strong></button>
    <div class="dial-scale"><span>Weak</span><span>Mixed</span><span>Strong<` +
    `/span></div>
    <p class="help">` +
    "".concat(signal.available) +
    ` of 3 directional groups · ` +
    "".concat(signal.all_available) +
    ` of 4 groups available</p>
    <p class="help">` +
    "".concat(esc(signal.source)) +
    ` · ` +
    "".concat(esc(signal.interval)) +
    ` · closed candle ` +
    "".concat(esc(signal.bar_time || signal.bar_date || "unavailable")) +
    `
      ` +
    "".concat(signal.live_bars_excluded ? " · Live candle excluded" : "") +
    `</p>
    <div class="signal-inputs">` +
    "".concat(
      signal.inputs
        .map((input) => {
          const help =
            (input.modules.map((n) => moduleInfo(signal.modules[n])).join(" ") ||
              "This group has no enabled modules; enable an indicator in Signal settings.") +
            ` Closed candle ${signal.bar_time || signal.bar_date || "unavailable"}. Terracotta: negative; graphite: neutral/unavailable; sage: positive.
            Stretch is a mean-reversion reading and does not move the trend needle.`;
          const score = input.score == null ? null : Number(input.score);
          return (
            `<div class="signal-input"><button data-signal-plot="` +
            "".concat(input.key) +
            `" data-symbol="` +
            "".concat(esc(signal.ticker)) +
            `"
        title="` +
            "".concat(esc(help)) +
            `"><span>` +
            "".concat(esc(input.name)) +
            "".concat(input.directional ? "" : " · companion") +
            `</span>
        <span class="num">` +
            "".concat(esc(signed(score))) +
            `</span><span class="signal-track"><i style="left:` +
            "".concat(score < 0 ? (1 + score) * 50 : 50) +
            `%;
        width:` +
            "".concat(score == null ? 0 : Math.abs(score) * 50) +
            `%;background:` +
            "".concat(score < 0 ? colors[0] : colors[2]) +
            `"></i></span></button>
        <button class="signal-info" data-signal-input="` +
            "".concat(input.key) +
            `" data-symbol="` +
            "".concat(esc(signal.ticker)) +
            `"
          title="` +
            "".concat(esc(help)) +
            `" aria-label="Explain ` +
            "".concat(esc(input.name)) +
            `">i</button><span class="signal-tooltip" role="tooltip">` +
            "".concat(esc(help)) +
            `</span></div>`
          );
        })
        .join(""),
    ) +
    `</div>
    <p class="help">Stretch: ` +
    "".concat(esc(signal.stretch_label)) +
    `. It does not move the needle.</p>
    <div class="dial-band-info">` +
    "".concat(
      colors
        .map(
          (c, i) =>
            `<span class="action-control"><button class="signal-info" style="border-color:` +
            "".concat(c) +
            `" data-signal-band="` +
            "".concat(i) +
            `"
      title="` +
            "".concat(bandHelp[i]) +
            `" aria-label="Explain ` +
            "".concat(["terracotta", "graphite", "sage"][i]) +
            `">i</button><span class="signal-tooltip" role="tooltip">` +
            "".concat(bandHelp[i]) +
            `</span></span>`,
        )
        .join(""),
    ) +
    `</div>
    ` +
    "".concat(actionPill(signal.action, esc)) +
    `
    <p class="help signal-conflict">` +
    "".concat(esc(signal.action.conflict)) +
    `</p>
    <button class="text-button" data-signal-record="` +
    "".concat(esc(signal.ticker)) +
    `">` +
    "".concat(
      record
        ? "".concat(record.samples) +
            ` outcomes · ` +
            "".concat(numeric(record.hit_rate_pct)) +
            `% matched direction over ` +
            "".concat(record.horizon) +
            ` ` +
            "".concat(record.unit) +
            ` · ` +
            "".concat(
              record.too_few
                ? "too few to trust"
                : record.no_edge
                  ? "no positive average edge"
                  : "view track record",
            )
        : "Track record: no completed outcomes yet",
    ) +
    `</button>
    <button class="text-button" data-signal-settings="` +
    "".concat(esc(signal.ticker)) +
    `">Signal settings</button>
    </aside>`
  );
}
export function setupSignalUI({ state, api, esc, modal, navigate, renderView, showError, toast }) {
  const find = (ticker) =>
    state.signalSnapshot?.ticker === ticker ? state.signalSnapshot : state.data.signals?.[ticker];
  async function details(ticker, input) {
    const s = find(ticker);
    if (!s?.inputs)
      return modal(`${ticker} · Trend unavailable`, "<p>Open Chart & indicators to load price history.</p>");
    const inputs = input ? s.inputs.filter((i) => i.key === input) : s.inputs;
    modal(
      `${ticker} · ${input ? input + " input" : "Trend breakdown"}`,
      `<p>${esc(summary(s))}</p>
      <div class="table-wrap"><table><thead><tr><th>Input</th><th>Score</th><th>Values and formula</th></tr></thead><tbody>
      ${inputs
        .map(
          (
            i,
          ) => `<tr><td><button class="text-button" data-signal-plot="${i.key}" data-symbol="${esc(ticker)}">${esc(i.name)}</button></td>
        <td>${esc(signed(i.score))}</td><td>${i.modules.map((n) => `<p>${esc(moduleInfo(s.modules[n]))}</p>`).join("")}</td></tr>`,
        )
        .join("")}
      </tbody></table></div><p class="help">These are descriptive rules. They do not measure investment confidence.</p>`,
    );
  }
  async function trackRecord(ticker) {
    const s = find(ticker),
      r =
        s?.track_record ||
        (await api(
          `/api/signals/scorecard?ticker=${encodeURIComponent(ticker)}&interval=${s?.interval || "1d"}&config=${s?.config_hash || ""}`,
        ));
    modal(
      `${ticker} · Signal track record`,
      `<p>Intervals and settings are separate. Returns below are percentages per hypothetical` +
        ` dollar.</p>
      <div class="table-wrap"><table><thead><tr><th>Reading</th><th>Horizon</th><t` +
        `h>Samples</th><th>Stock vs SPY</th><th>Hit rate</th><th>Evidence</th></tr></thead>
      <tbody>` +
        "".concat(
          r.records
            .map(
              (v) =>
                `<tr><td>` +
                "".concat(esc(v.kind)) +
                ` · ` +
                "".concat(esc(v.label)) +
                `</td><td>` +
                "".concat(v.horizon) +
                ` ` +
                "".concat(esc(v.unit)) +
                `</td><td>` +
                "".concat(v.samples) +
                `</td>
        <td>` +
                "".concat(numeric(v.average_vs_spy_pct)) +
                `%</td><td>` +
                "".concat(
                  v.hit_rate_pct == null ? "No directional prediction" : numeric(v.hit_rate_pct) + "%",
                ) +
                `</td>
        <td>` +
                "".concat(esc(v.interpretation)) +
                "".concat(v.overlapping_windows ? " · Overlapping windows" : "") +
                `</td></tr>`,
            )
            .join("") ||
            '<tr><td colspan="6">No completed outcomes yet. Missing adjusted history is excluded, not scored as zero.</td></tr>',
        ) +
        `</tbody></table></div>
      <details><summary>Methodology and unavailable outcomes</summary>` +
        "".concat(r.methodology.map((t) => `<p>${esc(t)}</p>`).join("")) +
        `
      ` +
        "".concat(
          Object.entries(r.excluded)
            .map(([reason, n]) => `<p>${n}: ${esc(reason)}</p>`)
            .join(""),
        ) +
        `</details>`,
    );
  }
  async function settings(ticker) {
    const cfg = await api(`/api/signals/settings?ticker=${encodeURIComponent(ticker)}`);
    const field = (label, name, value) =>
      `<label class="form-field">${esc(label)}<input name="${name}" value="${esc(value)}" required></label>`;
    const form = modal(
      `${ticker} · Signal settings`,
      `<form id="signalSettingsForm"><p>Changes start a separate track record. Nothing` +
        ` self-tunes.</p>
      <p>` +
        "".concat(esc(cfg.interval)) +
        ` candles · periods count bars, not calendar days.</p>
      <details open><summary>Directional` +
        ` group weights</summary><div class="form-grid">` +
        "".concat(
          Object.entries(cfg.weights)
            .map(([k, v]) => field(k, "weight_" + k, v))
            .join(""),
        ) +
        `</div><p class="help">Stretch stays separate. Modules within a group share its` +
        ` weight.</p></details>
      <details><summary>Indicators and periods</summary>` +
        "".concat(
          Object.entries(cfg.parameters)
            .map(
              ([name, p]) =>
                `<fieldset><legend>
        <label><input type="checkbox" name="enabled" value="` +
                "".concat(name) +
                `" ` +
                "".concat(cfg.enabled.includes(name) ? "checked" : "") +
                `> ` +
                "".concat(esc(name)) +
                `</label></legend>
        <div class="form-grid">` +
                "".concat(
                  Object.entries(p)
                    .map(([k, v]) => field(k, `param_${name}_${k}`, v))
                    .join(""),
                ) +
                `</div></fieldset>`,
            )
            .join(""),
        ) +
        `</details>
      <details><summary>Thresholds and scoring horizons</summary><div` +
        ` class="form-grid">` +
        "".concat(
          Object.entries(cfg.thresholds)
            .map(([k, v]) => field(k, "threshold_" + k, v))
            .join(""),
        ) +
        `</div>` +
        "".concat(field("Forward horizons, separated by commas", "horizons", cfg.horizons.join(","))) +
        `</details>
      <label class="help"><input type="checkbox" name="notices" ` +
        "".concat(cfg.notices ? "checked" : "") +
        `> Show an in-app notice when this label changes</label>
      <p class="form-error"` +
        ` role="alert"></p><button class="primary-pill" type="submit">Save signal` +
        ` settings</button></form>`,
    ).querySelector("form");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const data = new FormData(form),
        parameters = {},
        weights = {},
        thresholds = {};
      for (const [name, p] of Object.entries(cfg.parameters))
        parameters[name] = Object.fromEntries(Object.keys(p).map((k) => [k, data.get(`param_${name}_${k}`)]));
      for (const k of Object.keys(cfg.weights)) weights[k] = data.get("weight_" + k);
      for (const k of Object.keys(cfg.thresholds)) thresholds[k] = data.get("threshold_" + k);
      try {
        await api("/api/signals/settings", {
          ticker,
          settings: {
            interval: cfg.interval,
            parameters,
            weights,
            thresholds,
            enabled: data.getAll("enabled"),
            horizons: data
              .get("horizons")
              .split(",")
              .map((v) => Number(v.trim())),
            notices: data.has("notices"),
          },
        });
        state.chartPeriods = legacyPeriods(parameters);
        state.chartSettingsTicker = ticker;
        document.querySelector("#modal").close();
        await renderView();
        toast("Signal settings saved; previous readings preserved");
      } catch (error) {
        form.querySelector("[role=alert]").textContent = error.message;
      }
    };
  }
  document.addEventListener("click", (event) => {
    const el = event.target.closest(
      "[data-signal-open],[data-signal-details],[data-signal-input],[data-signal-plot],[data-signal-record],[data-signal-settings],[data-signal-band]",
    );
    if (!el) return;
    const ticker =
      el.dataset.symbol ||
      el.dataset.signalOpen ||
      el.dataset.signalDetails ||
      el.dataset.signalRecord ||
      el.dataset.signalSettings;
    const perform = async () => {
      if (el.dataset.signalBand !== undefined)
        return modal("Trend colors", `<p>${bandHelp[Number(el.dataset.signalBand)]}</p>`);
      if (el.dataset.signalDetails || el.dataset.signalInput) return details(ticker, el.dataset.signalInput);
      if (el.dataset.signalRecord) return trackRecord(ticker);
      if (el.dataset.signalSettings) return settings(ticker);
      if (el.dataset.signalPlot) {
        const key = el.dataset.signalPlot;
        state.chartOverlays = {
          ...state.chartOverlays,
          sma50: key === "trend",
          sma200: key === "trend",
          bb: key === "stretch",
          high: key === "drawdown",
        };
        state.chartIndicator = key === "momentum" ? "macd" : key === "stretch" ? "rsi" : "none";
        state.signalPlot = { ticker, key };
        document.querySelector("#modal").close();
      }
      navigate("ticker", ticker, "chart");
    };
    perform().catch(showError);
  });
  function noticeChanges() {
    const key = "holdview-signal-labels:" + state.data.workspace;
    let previous = {};
    try {
      previous = JSON.parse(localStorage.getItem(key) || "{}");
    } catch {}
    const next = {},
      changes = [];
    for (const [ticker, s] of Object.entries(state.data.signals || {})) {
      if (!s.action) continue;
      next[ticker] = s.action.label;
      if (s.params?.notices && previous[ticker] && previous[ticker] !== s.action.label)
        changes.push(`${ticker}: ${previous[ticker]} → ${s.action.label}`);
    }
    localStorage.setItem(key, JSON.stringify(next));
    if (changes.length) toast(changes.slice(0, 3).join(" · "));
  }
  return { details, trackRecord, noticeChanges };
}
