import { holdingFiles } from "./holding-files.js";
import { freshnessNotice } from "./file-freshness.js";
import { briefChangeCard } from "./brief-change-ui.js";
import { setupReadingControls } from "./reading-controls.js";
import { setupEvidenceSources } from "./evidence-source-ui.js";
import { setupImportUI } from "./import-ui.js";
import { setupSessionUI } from "./session-ui.js";
import { setupCharts } from "./charts.js";
import { mountModelPicker } from "./workflow-models.js";
import { setupRouting } from "./routing.js";
import { setupResearchTools } from "./research-ui.js";
import { renderScorecard } from "./journal-scorecard.js";
import { setupWorkflowUI } from "./workflow-ui.js";
import { setupAgentUI } from "./agents-ui.js";
import { balanceViews } from "./balances-ui.js";
import { workspaceViews } from "./workspace-views.js";
import { setupFilesUI } from "./files-ui.js";
import { reviewView } from "./review-ui.js";
import { reviewerInspection } from "./reviewer-info.js";
import { renderJobReviewers } from "./job-review.js";
import { weeklyPanel, runRefresh } from "./weekly-ui.js";
import { inboxBanner, setupInboxUI } from "./inbox-ui.js";
import { evidencePanel, evidenceHelp } from "./evidence-ui.js";
import { claimHelp } from "./claim-help.js";
import { researchLibrary } from "./research-library.js";
import {
  decisionForm,
  bindDecisionControls,
  baselineSummary,
} from "./decision-form.js";
import { highlightPdfQuote, citationNotice } from "./pdf-citations.js";
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const money = (v, d = 0) =>
  v == null
    ? "Unavailable"
    : Number(v).toLocaleString(undefined, {
        style: "currency",
        currency: "USD",
        maximumFractionDigits: d,
      });
const percent = (v) => (v == null ? "Unknown" : Number(v).toFixed(1) + "%");
const dateInput = (days = 0) => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
};
const state = {
  data: null,
  view: "home",
  ticker: "",
  tab: "review",
  agent: "codex",
  attachments: [],
  history: [],
  pdf: null,
  pdfPages: [],
  page: 1,
  zoom: "fit",
  selection: null,
  pdfSeq: 0,
  chart: null,
  job: null,
};
let toastTimer, pdfTask, pdfRender;
const labels = {
  needs_review: "Needs review",
  review_ready: "Review ready",
  awaiting_decision: "Awaiting decision",
  decided: "Decided ✓",
};
const statusBadge = (s) =>
  `<span class="badge ${s === "decided" ? "badge-success" : s === "needs_review" ? "badge-warn" : "badge-info"}">${esc(labels[s] || s)}</span>`;
const button = (label, action, extra = "", primary = false) =>
  `<button class="${primary ? "primary-pill" : "pill-btn"}" data-action="${action}" ${extra}>${label}</button>`;
function toast(text) {
  $("#toast").textContent = text;
  $("#toast").hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("#toast").hidden = true), 4500);
}
async function api(path, data) {
  const r = await fetch(
    path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        },
  );
  const value = await r.json();
  if (!r.ok) throw new Error(value.error || "Request failed");
  return value;
}
async function refreshMarket(tickers) {
  toast("Refreshing market prices…");
  const result = await api("/api/prices/refresh-all", {
    ...(tickers ? { tickers } : {}),
    use_cache: false,
  });
  await refresh();
  const failures = Object.entries(result.errors || {});
  if (failures.length)
    showError(
      "Prices refreshed with " +
        failures.length +
        " unavailable: " +
        failures.map(([t, e]) => t + " — " + e).join("; "),
    );
  else toast("Prices and portfolio values updated");
}
function markdown(text) {
  let raw = String(text || "");
  if (raw.startsWith("---\n")) raw = raw.split("---\n").slice(2).join("---\n");
  raw = raw
    .split(/(```[\s\S]*?```|`[^`]*`)/g)
    .map((part) =>
      part.startsWith("`")
        ? part
        : part.replace(/\*\*([^\n]*?\S)\*\*(?=[\p{L}\p{N}])/gu, "**$1** "),
    )
    .join("");
  const template = document.createElement("template");
  template.innerHTML = marked.parse(raw);
  for (const el of template.content.querySelectorAll("*")) {
    if (
      [
        "SCRIPT",
        "STYLE",
        "IFRAME",
        "OBJECT",
        "EMBED",
        "FORM",
        "INPUT",
        "BUTTON",
        "SVG",
        "MATH",
        "LINK",
        "META",
      ].includes(el.tagName)
    ) {
      el.remove();
      continue;
    }
    for (const attr of [...el.attributes])
      if (
        attr.name.startsWith("on") ||
        ["style", "srcdoc", "src"].includes(attr.name)
      )
        el.removeAttribute(attr.name);
    if (el.tagName === "A") {
      const href = el.getAttribute("href") || "";
      if (
        !/^(https?:|research\/|briefs\/|reviews\/|digests\/|journal\/|AGENTS\.md|#|\/api\/file)/i.test(
          href,
        )
      )
        el.removeAttribute("href");
      else if (/^https?:/.test(href)) {
        el.target = "_blank";
        el.rel = "noopener noreferrer";
      }
    }
  }
  return template.innerHTML;
}
function modal(title, body) {
  $("#modalTitle").textContent = title;
  $("#modalBody").innerHTML = body;
  if (!$("#modal").open) $("#modal").showModal();
  return $("#modalBody");
}
function errorAt(form, e) {
  let el = form.querySelector(".form-error");
  if (!el) {
    el = document.createElement("div");
    el.className = "form-error";
    el.setAttribute("role", "alert");
    form.prepend(el);
  }
  el.textContent = e.message || e;
}
async function formTask(form, fn) {
  const btn = form.querySelector("[type=submit]");
  if (btn) btn.disabled = true;
  try {
    await fn();
  } catch (e) {
    errorAt(form, e);
  } finally {
    if (btn) btn.disabled = false;
  }
}
function field(label, name, type = "text", value = "", extra = "") {
  return `<label class="form-field">${label}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;
}
function select(label, name, options, value = "") {
  return `<label class="form-field">${label}<select name="${name}">${options
    .map((o) => {
      const [v, l] = Array.isArray(o) ? o : [o, o];
      return `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(l)}</option>`;
    })
    .join("")}</select></label>`;
}
function agentOptions() {
  return (state.data?.agents || []).map((a) => [
    a.id,
    a.id + (a.ready ? "" : " — not installed"),
  ]);
}
async function refresh(render = true) {
  state.data = await api("/api/state");
  $("#demoBadge").hidden = !state.data.demo;
  $("#workspaceLabel").textContent = state.data.workspace;
  $("#queueCount").textContent = state.data.portfolio.queue.filter(
    (q) => q.needs_attention && q.status !== "decided",
  ).length;
  renderFiles();
  renderContexts();
  if (render) renderView();
}
function renderFiles() {
  filesUI.render();
}
function navigate(view, ticker = "", tab, reviewPath = "") {
  if (view === 'ticker' && state.data) reading.prepare(ticker);
  if (view === 'research') tab = state.researchMode = ['sources','reviews','briefs','digests','investigations'].includes(tab) ? tab : state.researchMode || 'sources';
  else if (view === 'journal') tab = state.journalMode = ['entries','scorecard'].includes(tab) ? tab : state.journalMode || 'entries';
  else tab = view === 'ticker' ? tab || 'review' : '';
  if (state.view === "pdf" && view !== "pdf") state.selection = null;
  state.view = view;
  state.ticker = view === "ticker" ? ticker : "";
  state.tab = tab;
  state.reviewPath = reviewPath;
  router.write({ view, ticker, tab, review: reviewPath || undefined });
  $$("[data-view]").forEach((b) =>
    b.classList.toggle("active", b.dataset.view === view),
  );
  $("#appShell").classList.remove("sidebar-open");
  renderView();
  renderContexts();
  $(".main-area").scrollTop = 0;
}
function renderView() {
  if (!state.data) return;
  if (state.view !== "ticker" || state.tab !== "chart") charts.stop();
  const content = $("#mainContent");
  if (state.view === "home") {
    content.innerHTML =
      views.home({
        inbox: inboxBanner({data:state.data, esc, button}),
        evidence: evidencePanel({data:state.data, esc, button, money, compact:true}),
        weekly: weeklyPanel({data:state.data, esc, button, embedded:true}),
        overview: sessionUI.card(true), recent:jobActivity(),
      });
    sessionUI.mount();
  } else if (state.view === "portfolio")
    content.innerHTML =
      `<div class="button-row">${button("Refresh all", "refresh-all")}${button("Review all flagged", "review-all")}</div>` +
      portfolioView();
  else if (state.view === "research") {
    content.innerHTML = researchView();
  } else if (state.view === "journal") {
    content.innerHTML = journalView();
    const target = $("#scorecardPanel");
    if (target) renderScorecard(target, { api, esc, percent }).catch(showError);
  } else if (state.view === "ticker") {
    content.innerHTML = tickerView();
    loadTickerTab().catch(showError);
  } else if (state.view === "pdf") return;
}
document.addEventListener("change", (event) => {
  const name = event.target.name;
  if (name === "research-pdf") {
    state.selectedReports = [...document.querySelectorAll("input[name=research-pdf]:checked")].map((x) => x.value);
    return;
  }
  const filters = {
    journalTicker: "ticker",
    journalAction: "action",
    journalFrom: "from",
    journalTo: "to",
    journalSort: "sort",
  };
  if (name === "accountScope") {
    state.accountScope = event.target.value;
    renderView();
  }
  if (filters[name]) {
    state.journalFilter = {
      ...state.journalFilter,
      [filters[name]]: event.target.value,
    };
    renderView();
  }
  if (
    name === "holdingsSort" ||
    name === "holdingsDirection" ||
    name === "watchSort"
  ) {
    state[name] = event.target.value;
    renderView();
  }
});
function showError(e) {
  $("#notice").innerHTML =
    `<div class="error-banner" role="alert">${esc(e.message || e)}</div>`;
}
function home() {
  return views.home();
}
function accountCards(p) {
  return `<div class="card"><h2>Account coverage</h2><div class="table-wrap"><table><thead><tr><th>Account</th><th>Type</th><th>Positions as of</th><th>Transactions</th><th>Lots as of</th></tr></thead><tbody>${p.snapshot.accounts.map((a) => `<tr><td>${esc(a.broker + " · " + (a.nickname || a.registration || a.account))}</td><td>${esc(a.account_type)}</td><td>${esc(a.as_of)}</td><td>${esc(a.transactions_from && a.transactions_through ? a.transactions_from + " → " + a.transactions_through : "Not imported")}</td><td>${esc(a.lots_as_of || "Not imported")}</td></tr>`).join("")}</tbody></table></div></div>`;
}
function holdingsTable(holdings) {
  return `<div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Placement</th><th class="num">Shares</th><th class="num">Value</th><th class="num">% total</th><th class="num">% stocks</th><th class="num">Unrealized gain</th></tr></thead><tbody>${holdings.map((h) => `<tr><td><button class="ticker-link" data-ticker="${h.ticker}">${h.ticker}</button><small class="muted"> ${esc(h.asset_type)}</small></td><td>${[...new Set(h.accounts.map((a) => a.account_type))].join(" + ")}</td><td class="num">${h.shares.toLocaleString()}</td><td class="num">${h.value_complete ? money(h.value) : "Unknown"}</td><td class="num">${percent(h.weight_total)}</td><td class="num">${h.asset_type === "stock" ? percent(h.weight_stocks) : "—"}</td><td class="num">${money(h.gain)}</td></tr>`).join("")}</tbody></table></div>`;
}
function portfolioView() {
  return views.portfolio();
}
function washView(ticker = "") {
  const w = state.data.portfolio.wash_sales;
  return `<div class="card"><h2>Wash-sale checks</h2><p class="help">${esc(w.scope)}</p>${w.missing_accounts.length ? `<div class="callout">Transaction history missing: ${esc(w.missing_accounts.join(", "))}</div>` : ""}${w.unknown_loss_sales ? `<div class="callout">${w.unknown_loss_sales} sale(s) lack realized gain/loss data.</div>` : ""}${w.unresolved_realized_symbols ? `<div class="callout">${w.unresolved_realized_symbols} historical realized lots have no sourced ticker mapping. Exact-ticker checks are unavailable for those securities.</div>` : ""}${
    w.checks
      .filter((c) => !ticker || c.ticker === ticker)
      .map(
        (c) =>
          `<div class="triage-row"><div><strong>${esc(c.ticker)} · ${esc(c.status)}</strong><small>Sale ${c.sale.date} · ${c.open ? "Window open until" : "Window ended"} ${c.through} · ${c.coverage_complete ? "Imported coverage complete" : "Partial imported coverage"}</small></div><span>${c.matches.length} replacement buys/DRIPs</span></div>`,
      )
      .join("") ||
    '<p class="muted">No loss sales identified in the available history.</p>'
  }</div>`;
}
function researchView() {
  return researchLibrary({state, esc, button});
}
function journalView() {
  const nav = `<nav class="ws-subtabs" aria-label="Journal views">${["entries", "scorecard"].map((mode) => `<button data-action="journal-mode" data-mode="${mode}" class="${(state.journalMode || "entries") === mode ? "active" : ""}">${mode === "entries" ? "Entries" : "Scorecard"}</button>`).join("")}</nav>`;
  if (state.journalMode === "scorecard")
    return (
      nav +
      '<div class="card"><h2>Decision scorecard</h2><div id="scorecardPanel" role="status">Loading outcomes…</div></div>'
    );

  const f = state.journalFilter || {},
    entries = [...state.data.journal, ...(state.showVoided ? state.data.voided_journal || [] : [])].filter(
      (j) =>
        (!f.ticker || j.ticker === f.ticker) &&
        (!f.action || j.action === f.action) &&
        (!f.from || j.date >= f.from) &&
        (!f.to || j.date <= f.to),
    );
  if (f.sort === "oldest") entries.reverse();
  else if (f.sort === "ticker")
    entries.sort((a, b) => a.ticker.localeCompare(b.ticker));
  return (
    nav +
    `<div class="card"><div class="card-header"><div><h2>Decision journal</h2><p class="card-subtitle">Confirmed decisions stay unchanged. Fills are appended later.</p></div><div class="button-row">${button("Decision scorecard", "scorecard")}${button("+ Log decision", "journal", "", true)}</div></div><div class="list-controls">${select("Ticker", "journalTicker", [["", "All tickers"], ...[...new Set(state.data.journal.map((j) => j.ticker))].sort()], f.ticker)}${select("Action", "journalAction", [["", "All actions"], "hold", "trim", "add", "sell", "watch"], f.action)}${field("From", "journalFrom", "date", f.from || "")}${field("Through", "journalTo", "date", f.to || "")}${select(
      "Sort",
      "journalSort",
      [
        ["newest", "Newest first"],
        ["oldest", "Oldest first"],
        ["ticker", "Ticker"],
      ],
      f.sort || "newest",
    )}</div><p class="help">${entries.length} of ${state.data.journal.length} decisions</p>${button((state.showVoided ? "Hide voided" : "Show voided") + ` (${state.data.voided_journal?.length || 0})`, "journal-voided")}${entries.map(journalCard).join("") || '<p class="muted">No matching decisions.</p>'}</div>`
  );
}
function journalCard(j) {
  const h = state.data.portfolio.holdings.find((h) => h.ticker === j.ticker);
  const current =
    state.data.portfolio.queue.find((q) => q.ticker === j.ticker)?.price ||
    h?.price;
  const move =
    current && j.price ? (Number(current) / Number(j.price) - 1) * 100 : null;
  return `<article class="card" style="background:var(--surface-note)"><div class="card-header"><strong><button class="ticker-link" data-ticker="${j.ticker}">${j.ticker}</button> · ${esc(j.action)} · ${esc(j.date)}</strong><span class="badge badge-neutral">${j.void ? "Voided · excluded from outcomes" : "Confirmed · append-only"}</span></div><p>${esc(j.reason)}</p><p class="muted">What would change my mind: ${esc(j.invalidation || "Not recorded")}</p><p class="help">Re-check: ${esc(j.recheck)} · Entry price ${money(j.price ? Number(j.price) : null, 2)} (${esc(j.price_as_of || "date unavailable")}) · Price change ${percent(move)} · SPY baseline ${money(j.spy ? Number(j.spy) : null, 2)} (${esc(j.spy_as_of || "unavailable")})</p><div class="help">${j.action === "hold" ? "Explicitly reviewed hold" : j.acted ? "Fill recorded" : "Decision logged; execution not recorded"}</div>${j.proposal ? `<div class="proposal-summary help">Proposed: ${esc(j.proposal.action)} ${esc(j.proposal.shares)} @ ${money(Number(j.proposal.price), 2)} · ${esc(j.proposal.broker)} / ${esc(j.proposal.account)}${j.proposal.lots?.length ? " · Lots " + j.proposal.lots.map((l) => esc(l.lot_id) + ": " + esc(l.shares)).join(", ") : ""}</div>` : ""}${j.events.map((e) => `<div class="help">Fill ${esc(e.date)}: ${esc(e.shares)} shares @ ${money(Number(e.price), 2)} · ${esc(e.account)}</div>`).join("")}${j.void ? `<p class="callout">Voided: ${esc(j.void.reason)}${j.void.replaced_by ? ` · Replaced by ${esc(j.void.replaced_by)}` : ""}</p>` : `<div class="button-row">${["trim", "add", "sell"].includes(j.action) ? button("Record actual fill", "fill", `data-id="${j.id}"`) : ""}${button("Void", "journal-void", `data-id="${j.id}"`)}</div>`}</article>`;
}
function tickerView() {
  return views.tickerHeader();
}
async function loadTickerTab() {
  const target = $("#tickerContent");
  if (!target) return;
  if (state.tab === "review") {
    const review = state.data.reviews.find(
      (r) =>
        r.kind === "review" &&
        r.ticker === state.ticker &&
        (!state.reviewPath || r.path === state.reviewPath),
    );
    target.innerHTML = freshnessNotice(state.data.files.find(f=>f.path===review?.path),{esc,button}) + reviewView({
      review,
      sources: state.data.web_sources,
      evidence: evidencePanel({data:state.data, esc, button, money, ticker:state.ticker}),
      decisionSaved: state.lastDecisionTicker === state.ticker,
      ticker: state.ticker,
      markdown,
      esc,
      button,
    });
    const past = state.data.journal.filter((j) => j.ticker === state.ticker);
    if (past.length)
      target.innerHTML += `<div class="card"><h2>Past decisions and what happened</h2>${past.map(journalCard).join("")}</div>`;
  } else if (state.tab === "brief") {
    const f = state.data.files.find(
      (f) => f.path === `briefs/${state.ticker}.md`,
    );
    if (f) {
      const data = await api("/api/file?path=" + encodeURIComponent(f.path));
      const pending=state.data.brief_changes?.find(c=>c.path===f.path);
      const change=pending ? await api('/api/brief/change?id='+encodeURIComponent(pending.id)) : null;
      if (state.tab !== "brief" || f.path !== `briefs/${state.ticker}.md`) return;
      target.innerHTML = `<div class="card">${freshnessNotice(f,{esc,button})}${briefChangeCard(change,{esc,button})}<div class="button-row">${button(reading.focusLabel(),'focus')}${button("Edit brief", "edit", `data-path="${esc(f.path)}"`)}${button("Update with agent", "brief", `data-symbol="${state.ticker}"`)}</div><div class="markdown reading-sheet">${markdown(data.content)}</div></div>`;
    } else
      target.innerHTML = `<div class="card"><h2>Your ${esc(state.ticker)} research note</h2><p>A brief is a saved explanation of the business: what it does, recent results, reasons you might own it, the main risks, and what would make you reconsider.</p><p><strong>What happens next:</strong> choose sources and an AI agent in the next window. Click <b>Start brief</b> there to have the agent research ${esc(state.ticker)} and save a source-linked note in this tab. You can edit the note and update it as new information arrives.</p><p class="help">A holding review uses Bull, Bear and Risk agents to help with a decision today. A brief uses one agent to keep the research in one place.</p>${button("Choose sources & create brief", "brief", `data-symbol="${state.ticker}"`, true)}</div>`;
  } else if (state.tab === "files") {
    target.innerHTML=holdingFiles({files:state.data.files,ticker:state.ticker,esc,button});
  } else if (state.tab === "lots") {
    const h = state.data.portfolio.holdings.find(
      (h) => h.ticker === state.ticker,
    );
    target.innerHTML = `<div class="card"><h2>Lots & tax · ${esc(state.ticker)}</h2><p class="help">Long-term starts after more than one year. Dates use the imported acquisition date; adjusted/tacked holding periods must be reflected in your source data.</p>${h ? `<div class="table-wrap"><table><thead><tr><th>Account</th><th>Lot</th><th>Acquired</th><th>Shares</th><th>Basis (total)</th><th>Gain/loss</th><th>Term</th><th>Long-term on</th><th>Reconciled</th></tr></thead><tbody>${h.lots.map((l, index) => `<tr class="${l.term === "short" && l.days_to_long_term != null && l.days_to_long_term <= 30 ? "lot-soon" : ""}"><td>${esc(l.account_label || l.account)}</td><td><span title="${esc(l.lot_id)}">Lot ${index + 1}</span></td><td>${l.acquired}</td><td>${l.shares}</td><td>${money(l.cost_basis, 2)}</td><td>${money(l.gain, 2)}</td><td>${esc(l.term || "Unavailable")}</td><td>${l.long_term_on ? l.long_term_on + (l.term === "short" ? " · in " + l.days_to_long_term + " days" : "") : "Unavailable"}</td><td>${l.reconciled ? "Yes" : "Unavailable / stale"}</td></tr>`).join("")}</tbody></table></div>` : "<p>No imported position.</p>"}${h && !h.lots.length ? '<div class="callout">Lot-level tax checks need a lots export.</div>' : ""}</div>${washView(state.ticker)}`;
  } else if (state.tab === "journal")
    target.innerHTML =
      `<div class="card"><div class="card-header"><h2>Decisions · ${esc(state.ticker)}</h2>${button("Log decision", "journal", `data-symbol="${state.ticker}"`)}</div></div>` +
      (state.data.journal
        .filter((j) => j.ticker === state.ticker)
        .map(journalCard)
        .join("") || '<div class="card"><p>No decisions yet.</p></div>');
  else await charts.render(target);
}
function workflowForm(kind, ticker = "") {
  return workflows.open(kind, ticker);
}
function jobActivity() {
  const byId = new Map(state.data.jobs.map((job) => [job.id, job]));
  for (const review of state.data.reviews.filter(
    (record) => record.kind === "review",
  )) {
    const id = review.path.match(/-(\d{8}T\d{12}Z-[a-f0-9]+)\.md$/)?.[1];
    if (id && !byId.has(id))
      byId.set(id, { ...review, id, status: "completed" });
  }
  const jobs = [...byId.values()]
    .filter((j) => ["review", "overview", "brief", "digest"].includes(j.kind))
    .sort((a, b) => b.created.localeCompare(a.created))
    .slice(0, 4);
  if (!jobs.length) return "";
  return `<section class="card" aria-label="Research activity"><h2>Research activity</h2>${jobs.map((j) => `<div class="triage-row"><div><strong>${esc(j.ticker || "Portfolio")} · ${esc(j.kind)}</strong><small>${esc(j.status)} · ${esc(new Date(j.created).toLocaleString(undefined, {dateStyle:"medium", timeStyle:"medium", timeZone:state.data.portfolio.settings.timezone}))} · ${esc(j.agent || "Saved review") + (j.model ? " · " + esc(j.model) : "")}</small></div>${button(["queued", "running"].includes(j.status) ? "View progress" : "View run", "show-job", `data-id="${esc(j.id)}"`)}</div>`).join("")}</section>`;
}
async function openJob(id) {
  const job = await api("/api/job?id=" + encodeURIComponent(id));
  showJob(job).catch(showError);
}
async function showJob(job) {
  const viewSeq = (state.jobViewSeq = (state.jobViewSeq || 0) + 1);
  state.job = job.id;
  state.view = "job";
  charts.stop();
  router.write({ view: "job", id: job.id });
  $("#mainContent").innerHTML =
    `<div class="card"><div class="job-strip"><h2>${esc(job.kind)} · ${esc(job.ticker || job.agent)}</h2><div class="button-row">${button("Home", "home")}${button("Stop", "stop-job", `data-id="${job.id}"`)}</div></div><div id="jobStatus" class="job-status progress-pulse">Starting…</div><p id="reviewStages" class="help" aria-live="polite"></p><div id="jobReviewers" class="job-reviewers"></div><details class="metadata job-activity-log"><summary>Technical activity</summary><p>These events record tool use. Search queries and results were not recorded here; read the reviewers’ responses for findings and source links.</p><pre id="jobProgress" class="help"></pre></details><details class="job-live-draft" ${job.kind === "review" ? "hidden" : ""}><summary>Live draft · may change</summary><div id="jobDraft" class="markdown"></div></details></div>`;
  await pollJob(job.id, (j) => {
    const target = $("#jobStatus");
    if (target && state.job === j.id && state.jobViewSeq === viewSeq) {
      target.textContent = j.status === "failed" ? j.error : j.status;
      if (j.kind === "review") {
        renderJobReviewers($("#jobReviewers"), j, { esc, button, markdown });
        const done = new Set(j.models.map((m) => m.role));
        $("#reviewStages").textContent = ["bull", "bear", "risk", "synthesis"]
          .map(
            (role) =>
              (role === "synthesis"
                ? "Decision summary"
                : role[0].toUpperCase() + role.slice(1)) +
              ": " +
              (done.has(role)
                ? "Done"
                : j.status === "cancelled"
                  ? "Stopped"
                  : ["failed", "completed"].includes(j.status)
                    ? "Not completed"
                    : j.status === "queued" ||
                        (role === "synthesis" && done.size < 3)
                      ? "Waiting"
                      : "Working"),
          )
          .join(" · ");
      }
      target.classList.toggle(
        "progress-pulse",
        ["running", "queued"].includes(j.status),
      );
      $("#jobProgress").textContent = j.progress.join("\n");
      if (j.kind !== "review")
        $("#jobDraft").innerHTML = markdown(
          j.kind === "overview"
            ? j.text || "Ranking your holdings against the frozen facts…"
            : j.text ||
                Object.entries(j.drafts)
                  .map(([role, text]) => "## " + role + "\n\n" + text)
                  .join("\n\n"),
        );
      if (!["queued", "running"].includes(j.status)) {
        $("#mainContent [data-action=stop-job]")?.remove();
        $("#jobStatus").insertAdjacentHTML(
          "afterend",
          j.path
            ? `<p>${j.kind === "review" ? button("Open review", "open-review", `data-symbol="${esc(j.ticker)}" data-path="${esc(j.path)}"`, true) : button("Open saved result", "file", `data-path="${esc(j.path)}"`)}</p>`
            : "",
        );
      }
    }
  });
  await refresh(false);
}
async function pollJob(id, onUpdate) {
  let job;
  do {
    job = await api("/api/job?id=" + encodeURIComponent(id));
    onUpdate(job);
    if (["queued", "running"].includes(job.status))
      await new Promise((r) => setTimeout(r, 400));
  } while (["queued", "running"].includes(job.status));
  return job;
}
function importDialog() {
  importUI.open();
}
function manualImportDialog(initialFile = null) {
  modal(
    "Import holdings or research",
    `<p class="help">Known Holdview CSVs import directly. For a broker export, select exact columns and supply metadata explicitly. Original files and dated snapshots are preserved.</p><div class="button-row">${button("Upload research PDFs", "upload-pdf")}${["positions", "lots", "transactions", "prices"].map((k) => `<a class="pill-btn" href="/api/template?kind=${k}" download="${k}-template.csv">${k} template ↓</a>`).join("")}</div><hr style="border:0;border-top:1px solid var(--border);margin:20px 0"><form id="importForm"><div class="form-grid">${select("File type", "kind", ["positions", "lots", "transactions", "prices"])}<label class="form-field">CSV file<input type="file" id="csvFile" accept=".csv,text/csv" required></label>${field("Preamble rows to skip (explicit)", "skip_rows", "number", "0", 'min="0"')}${field("Price-history ticker (prices only)", "ticker")}</div><div class="form-grid">${select("Broker (if not in CSV)", "broker", [["", "Read from mapped column"], "Merrill", "Schwab"])}${field("Account name (if not in CSV)", "account")}${select("Account type (positions)", "account_type", [["", "Read from mapped column"], "IRA", "taxable"])}${field("Positions / lots as-of date", "as_of", "date")}${select("Asset type (if constant for entire file)", "asset_type", [["", "Read from mapped column"], "stock", "etf", "fund", "cash", "money_market"])}${field("Transaction coverage start", "coverage_start", "date")}${field("Transaction coverage end", "coverage_end", "date")}</div><div id="csvMapping"></div><p class="help">Dates use YYYY-MM-DD. Cost basis is the total position/lot basis, not per share. Transaction actions: buy, sell, dividend, drip, split, transfer. Missing values remain unavailable. Lots imports replace all lots for each included account.</p><button class="primary-pill" type="submit">Validate & import</button></form>`,
  );
  let text = "",
    headers = [];
  const showMapping = async () => {
    if (!text) return;
    const form = $("#importForm");
    try {
      const inspected = await api("/api/import/inspect", {
        content: text,
        skip_rows: Number(form.elements.skip_rows.value),
      });
      headers = inspected.headers;
      const schemas = {
        positions: [
          "broker",
          "account",
          "account_type",
          "as_of",
          "ticker",
          "asset_type",
          "shares",
          "price",
          "cost_basis",
        ],
        lots: [
          "broker",
          "account",
          "ticker",
          "lot_id",
          "acquired",
          "shares",
          "cost_basis",
        ],
        transactions: [
          "broker",
          "account",
          "date",
          "ticker",
          "action",
          "shares",
          "price",
          "amount",
          "realized_gain",
          "transaction_id",
        ],
        prices: [
          "date",
          "open",
          "high",
          "low",
          "close",
          "volume",
          "adjusted_close",
        ],
      };
      $("#csvMapping").innerHTML =
        `<h3>Explicit column mapping</h3><p class="help">${inspected.row_count} data rows. Select a source column, or leave blank to use the metadata above / unavailable.</p><div class="form-grid">${schemas[form.elements.kind.value].map((key) => select(key, "map_" + key, [["", "Metadata / unavailable"], ...headers], headers.includes(key) ? key : "")).join("")}</div>`;
    } catch (e) {
      errorAt(form, e);
    }
  };
  $("#csvFile").onchange = async (e) => {
    text = await e.target.files[0].text();
    await showMapping();
  };
  $("#importForm").elements.kind.onchange = showMapping;
  $("#importForm").elements.skip_rows.onchange = showMapping;
  $("#importForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      if (!text) throw Error("Choose a CSV file");
      const values = Object.fromEntries(new FormData(e.target));
      const mapping = Object.fromEntries(
        Object.entries(values)
          .filter(([k, v]) => k.startsWith("map_") && v)
          .map(([k, v]) => [k.slice(4), v]),
      );
      const metadata = Object.fromEntries(
        [
          "broker",
          "account",
          "account_type",
          "as_of",
          "asset_type",
          "coverage_start",
          "coverage_end",
        ]
          .filter((k) => values[k])
          .map((k) => [k, values[k]]),
      );
      const result = await api("/api/import", {
        kind: values.kind,
        content: text,
        metadata,
        mapping,
        skip_rows: Number(values.skip_rows),
        ticker: values.ticker,
      });
      $("#modal").close();
      await refresh();
      toast(result.message);
    });
  };
  if (initialFile)
    initialFile.text().then(async (value) => {
      text = value;
      const transfer = new DataTransfer();
      transfer.items.add(initialFile);
      $("#csvFile").files = transfer.files;
      await showMapping();
    });
}
function uploadDialog() {
  modal(
    "Add original research PDFs",
    `<form id="uploadForm"><label class="form-field">PDF documents<input name="files" type="file" accept="application/pdf,.pdf" multiple required></label>${field("Report date (optional, from document)", "report_date", "date")}<p class="help">Stored locally without changing the original. Duplicate content is skipped. Maximum 30 MB per file.</p><button class="primary-pill" type="submit">Add PDFs</button></form>`,
  );
  $("#uploadForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      const files = e.target.elements.files.files;
      for (const file of files) {
        const bytes = new Uint8Array(await file.arrayBuffer());
        if (bytes.length > 30 * 1024 * 1024) throw Error("PDF exceeds 30 MB");
        let binary = "";
        for (let i = 0; i < bytes.length; i += 32768)
          binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
        await api("/api/research/upload", {
          name: file.name,
          data: btoa(binary),
          report_date: e.target.elements.report_date.value,
        });
      }
      $("#modal").close();
      await refresh();
      toast("Original PDFs added");
    });
  };
}
async function journalDialog(ticker = "", proposal = null, suggestions = {}) {
  const options = [
    ...new Set(
      [
        ...state.data.portfolio.holdings.map((h) => h.ticker),
        ...state.data.watchlist.map((w) => w.ticker),
        ticker,
      ].filter(Boolean),
    ),
  ];
  const form = modal(
    ticker ? `Log your ${ticker} decision` : "Log a decision",
    decisionForm({
      ticker,
      tickers: options,
      recheck: suggestions.recheck || dateInput(28),
      proposal,
      esc,
      money,
    }),
  ).querySelector("#journalForm");
  bindDecisionControls(form);
  if (suggestions.invalidation) {
    form.elements.invalidation.value = suggestions.invalidation;
    form.elements.invalidation.insertAdjacentHTML(
      "afterend",
      '<small class="help">Suggested from the review. Edit this to reflect your own view.</small>',
    );
  }
  const origin = {
    view: state.view,
    ticker: state.ticker,
    review: state.reviewPath,
  };
  let baselineVersion = 0;
  async function baselines() {
    const symbol = form.elements.ticker.value.trim().toUpperCase();
    const version = ++baselineVersion;
    const preview = form.querySelector("#decisionBaselines");
    preview.textContent = symbol
      ? "Checking available prices…"
      : "Choose a ticker to record available prices.";
    if (!symbol) return;
    try {
      await api("/api/prices/refresh-all", {
        tickers: [symbol, "SPY"],
        use_cache: true,
      });
      await refresh(false);
      const result = await api("/api/quotes?ticker=" + symbol);
      if (!form.isConnected || version !== baselineVersion) return;
      const held = state.data.portfolio.holdings.find(
        (h) => h.ticker === symbol,
      );
      const q =
        result.quote.price == null && held
          ? held.quote || {
              price: held.price,
              as_of: held.price_as_of,
              source: "Broker import",
            }
          : result.quote;
      preview.innerHTML = baselineSummary({
        ticker: symbol,
        quote: q,
        spy: result.spy,
        esc,
        money,
      });
    } catch (e) {
      if (form.isConnected && version === baselineVersion)
        preview.textContent =
          "Available price lookup failed. Missing prices will be saved as unavailable. " +
          e.message;
    }
  }
  let baselineTask;
  form.elements.ticker.onchange = () => {
    baselineTask = baselines();
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      await baselineTask;
      const data = Object.fromEntries(new FormData(e.target));
      if (proposal) data.proposal = proposal;
      const matching = state.data.reviews.filter(
        (r) => r.kind === "review" && r.ticker === data.ticker.toUpperCase(),
      );
      const review =
        matching.find((r) => r.path === state.reviewPath) || matching[0];
      data.review = review?.path || "";
      data.provenance = review
        ? {
            evidence: review.evidence,
            snapshot: review.snapshot,
            brief_hash: review.brief_hash,
            policy_hash: review.policy_hash,
          }
        : {};
      await api("/api/journal", data);
      $("#modal").close();
      await refresh(false);
      state.lastDecisionTicker = data.ticker.toUpperCase();
      if (origin.view === "ticker")
        navigate("ticker", origin.ticker, "review", origin.review);
      else navigate("journal");
      toast("Decision saved to your journal");
    });
  };
  baselineTask = baselines();
}
function voidDialog(id) {
  const decision = state.data.journal.find(j => j.id === id);
  if (!decision) return;
  const replacements = state.data.journal.filter(j => j.id !== id && j.ticker === decision.ticker);
  const form = modal(`Void ${decision.ticker} decision`, `
    <form id="voidForm"><p>The original decision and any fills stay in your files.
    This excludes it from the journal, reviews and scorecard.</p>
    ${field("Why are you voiding it?", "reason", "text", "", "required")}
    ${select("Replacement decision (optional)", "replaced_by", [["", "No replacement"],
      ...replacements.map(j => [j.id, `${j.date} · ${j.action} · ${j.reason}`])])}
    <button type="submit" class="primary-pill">Void decision</button></form>`).querySelector("form");
  form.onsubmit = e => {
    e.preventDefault();
    formTask(form, async () => {
      await api("/api/journal/void", {void_of:id, ...Object.fromEntries(new FormData(form))});
      $("#modal").close();
      await refresh();
      toast("Decision voided; original preserved");
    });
  };
}
function fillDialog(id) {
  const j = state.data.journal.find((j) => j.id === id);
  const proposal = j.proposal;
  modal(
    "Record actual execution",
    `<form id="fillForm"><p>${esc(j.ticker)} · ${esc(j.action)} · ${esc(j.date)}</p><div class="form-grid">${field("Fill date", "date", "date", dateInput(), "required")}${field("Quantity", "shares", "number", proposal?.shares || "", 'required min="0.000001" step="any"')}${field("Fill price", "price", "number", proposal?.price || "", 'required min="0.000001" step="any"')}${field("Broker / account", "account", "text", proposal ? proposal.broker + " / " + proposal.account : "", "required")}${field("Broker transaction ID (optional)", "transaction_id")}</div><button type="submit" class="primary-pill">Append fill</button></form>`,
  );
  $("#fillForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      await api("/api/journal/fill", {
        decision_id: id,
        ...Object.fromEntries(new FormData(e.target)),
      });
      $("#modal").close();
      await refresh();
      toast("Fill appended; decision unchanged");
    });
  };
}
function watchDialog(ticker = "") {
  const existing = state.data.watchlist.find((w) => w.ticker === ticker);
  modal(
    "Watch a ticker",
    `<form id="watchForm">${field("Ticker", "ticker", "text", ticker, existing ? "required readonly" : "required")}${select(
      "Optional trigger",
      "trigger_kind",
      [
        ["", "None"],
        ["price_above", "Price above"],
        ["price_below", "Price below"],
      ],
    )}${field("Trigger level", "trigger_value", "number", "", 'step="any"')}<button type="submit" class="primary-pill">Save ticker</button></form>`,
  );
  if (existing) {
    $("#watchForm").elements.trigger_kind.value = existing.trigger_kind;
    $("#watchForm").elements.trigger_value.value = existing.trigger_value;
  }
  $("#watchForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      await api("/api/watchlist", Object.fromEntries(new FormData(e.target)));
      $("#modal").close();
      await refresh();
      toast("Watchlist saved");
    });
  };
}
function pretradeDialog(ticker = "", proposal = null) {
  const accounts = state.data.portfolio.snapshot.accounts;
  modal(
    "Pre-trade sanity check",
    `<form id="pretradeForm"><div class="form-grid">${field("Ticker", "ticker", "text", ticker, "required")}${select(
      "Asset type (new ticker)",
      "asset_type",
      [
        ["", "Use imported position"],
        ["stock", "Single stock"],
        ["etf", "ETF"],
        ["fund", "Fund"],
      ],
    )}${select("Proposed action", "action", ["sell", "buy"])}${select(
      "Broker / account",
      "account_key",
      accounts.map((a) => [
        JSON.stringify([a.broker, a.account]),
        a.broker +
          " · " +
          (a.nickname || a.registration || a.account) +
          " (" +
          a.account_type +
          ")",
      ]),
    )}${field("Quantity", "shares", "number", "", 'required min="0.000001" step="any"')}${field("Proposed execution price", "price", "number", state.data.portfolio.holdings.find((h) => h.ticker === ticker)?.price || "", 'required min="0.000001" step="any"')}</div><div id="pretradeLots"></div><p class="help">For taxable sales, enter the exact shares to dispose from each lot. No disposal method or tax rate is assumed.</p><button type="submit" class="primary-pill">Calculate before / after</button><div id="pretradeResult"></div></form>`,
  );
  const form = $("#pretradeForm");
  if (proposal) {
    form.elements.action.value = proposal.action;
    form.elements.shares.value = proposal.shares;
    form.elements.price.value = proposal.price;
    form.elements.account_key.value = JSON.stringify([
      proposal.broker,
      proposal.account,
    ]);
  }
  const lots = () => {
    let [broker, account] = JSON.parse(form.elements.account_key.value || "[]");
    const h = state.data.portfolio.holdings.find(
      (h) => h.ticker === form.elements.ticker.value.toUpperCase(),
    );
    $("#pretradeLots").innerHTML = (h?.lots || [])
      .filter((l) => l.broker === broker && l.account === account)
      .map(
        (l) =>
          `<label class="form-field">${esc(l.lot_id)} · ${l.shares} shares · ${l.term} · ${l.reconciled ? "reconciled" : "stale / mismatch"}<input type="number" step="any" min="0" max="${l.shares}" name="lot_${esc(l.lot_id)}" data-lot="${esc(l.lot_id)}" placeholder="Shares from this lot"></label>`,
      )
      .join("");
  };
  form.elements.account_key.onchange = lots;
  form.elements.ticker.onchange = lots;
  lots();
  if (proposal)
    for (const l of proposal.lots || proposal.allocations || []) {
      const input = [...form.querySelectorAll("[data-lot]")].find(
        (i) => i.dataset.lot === l.lot_id,
      );
      if (input) input.value = l.shares;
    }
  form.onsubmit = (e) => {
    e.preventDefault();
    formTask(form, async () => {
      const f = Object.fromEntries(new FormData(form));
      const [broker, account] = JSON.parse(f.account_key || "[]");
      const selected = [...form.querySelectorAll("[data-lot]")]
        .filter((i) => Number(i.value) > 0)
        .map((i) => ({ lot_id: i.dataset.lot, shares: i.value }));
      const proposed = {
        ...f,
        broker,
        account,
        lots: selected,
      };
      const r = await api("/api/pretrade", proposed);
      state.pretradeProposal = {
        ticker: proposed.ticker.toUpperCase(),
        action: proposed.action,
        asset_type: proposed.asset_type,
        broker,
        account,
        shares: proposed.shares,
        price: proposed.price,
        lots: selected,
      };
      $("#pretradeResult").innerHTML =
        `<hr><h3>Calculated proposal · ${esc(r.ticker)}</h3><div class="stat-grid"><div><div class="stat-label">% total portfolio</div><strong>${percent(r.before_weight)} → ${percent(r.after_weight)}</strong><p>${r.within_cap ? "Within cap" : "Above cap"} (${percent(r.cap)})</p></div><div><div class="stat-label">% of single stocks</div><strong>${percent(r.before_stock_weight)} → ${percent(r.after_stock_weight)}</strong></div><div><div class="stat-label">${esc(r.sector)} · % of single stocks</div><strong>${percent(r.before_sector_weight)} → ${percent(r.after_sector_weight)}</strong><p>${r.within_sector_cap == null ? "Coverage incomplete" : r.within_sector_cap ? "Within sector cap" : "Above sector cap"} (${percent(r.sector_cap)})</p></div><div><div class="stat-label">Trade value</div><strong>${money(r.amount, 2)}</strong></div><div><div class="stat-label">Realized gain / loss</div><strong>${money(r.realized_gain, 2)}</strong><p class="help">${esc(r.tax)}</p></div></div>${r.wash_conflicts.length ? '<div class="callout">Potential wash-sale conflict. Review replacement purchases and open windows.</div>' : ""}${r.warnings.map((w) => `<p class="help">${esc(w)}</p>`).join("")}<p class="help">Snapshot ${esc(r.snapshot)}</p>${button("Record your decision", "journal-proposal", `data-symbol="${esc(r.ticker)}"`)}`;
    });
  };
}
async function openFile(path) {
  state.file = path;
  if (path.endsWith(".pdf")) return openPdf(path, 1);
  if (path.startsWith("briefs/"))
    return navigate(
      "ticker",
      path.split("/").pop().replace(".md", ""),
      "brief",
    );
  if (path.startsWith("prices/") && !path.endsWith("-source.csv"))
    return navigate(
      "ticker",
      path.split("/").pop().replace(".csv", ""),
      "chart",
    );
  if (path === "journal/decisions.csv" || path === "journal/events.csv")
    return navigate("journal");
  const data = await api("/api/file?path=" + encodeURIComponent(path));
  state.view = "file";
  charts.stop();
  router.write({ view: "file", path });
  $(".main-area").scrollTop = 0;
  $("#mainContent").innerHTML =
    freshnessNotice(state.data.files.find(f=>f.path===path),{esc,button})+`<div class="card document-reading"><div class="card-header"><h2 title="${esc(path)}">${esc(state.data.files.find(f=>f.path===path)?.title || path)}</h2>${button(reading.focusLabel(), "focus")}${data.editable ? button("Edit", "edit", `data-path="${esc(path)}"`) : ""}</div>${path.endsWith(".md") ? `<div class="markdown reading-sheet">${markdown(data.content)}</div>` : `<pre style="overflow:auto">${esc(data.content)}</pre>`}<details class="metadata"><summary>Content fingerprint</summary>${data.hash}</details></div>`;
}
async function editFile(path) {
  const data = await api("/api/file?path=" + encodeURIComponent(path));
  if (!data.editable)
    throw Error(
      "This file is preserved as original evidence. Duplicate it as a note to edit it.",
    );
  const { openEditor } = await import("./editor.js");
  openEditor({
    path,
    data,
    modal,
    esc,
    api,
    toast,
    afterSave: async (savedPath) => {
      await refresh(false);
      if (state.view === "ticker") renderView();
      else await openFile(savedPath);
    },
  });
}
function searchDialog() {
  researchTools.search();
}
async function openPdf(path, page = 1, citation = null) {
  path = decodeURIComponent(path);
  const doc = state.data.research.find((d) => d.path === path);
  if (!doc) throw Error("Original PDF is not in the research library");
  if (state.view !== "pdf")
    state.pdfBack = {
      view: state.view,
      ticker: state.ticker,
      tab: state.tab,
      reviewPath: state.reviewPath,
    };
  state.view = "pdf";
  charts.stop();
  const opening = (state.pdfOpenSeq = (state.pdfOpenSeq || 0) + 1);
  const current = () => state.view === "pdf" && state.pdfOpenSeq === opening;
  state.pdfCitation = citation
    ? { ...citation, page: Number(page) || 1 }
    : null;
  state.pdfCitationScroll = Boolean(citation?.quote);
  router.write({
    view: "pdf",
    path,
    page,
    citation: citation ? "1" : "",
    quote: citation?.quote,
    context: citation?.context,
  });
  state.selection = null;
  state.page = Number(page) || 1;
  state.zoom = "fit";
  state.pdfSeq++;
  if (pdfTask) await pdfTask.destroy();
  if (!current()) return;
  const lib = await import("/static/vendor/pdfjs/pdf.min.mjs");
  if (!current()) return;
  lib.GlobalWorkerOptions.workerSrc = "/static/vendor/pdfjs/pdf.worker.min.mjs";
  state.pdfLib = lib;
  pdfTask = lib.getDocument({
    url: "/api/file?path=" + encodeURIComponent(path),
  });
  state.pdf = await pdfTask.promise;
  if (!current()) return;
  state.pdfInfo = doc;
  const result = await api("/api/pdf/pages?path=" + encodeURIComponent(path));
  if (!current()) return;
  state.pdfPages = result.pages;
  state.page = Math.max(1, Math.min(state.pdf.numPages, state.page));
  $("#mainContent").innerHTML =
    freshnessNotice(state.data.files.find(f=>f.path===path),{esc,button})+`<div class="card-header" style="margin-bottom:14px"><div><div class="button-row">${button("← Back", "pdf-back")}<strong>${esc(doc.name)}</strong><span class="badge badge-neutral">${doc.pages} pages · original document</span></div><div class="button-row" style="margin-top:12px">${button(reading.focusLabel(), "focus")}${button("+ Add page to agent", "pdf-attach-page")}${button("+ Add whole PDF", "pdf-attach-doc")}<a class="pill-btn" href="/api/file?path=${encodeURIComponent(path)}" target="_blank" rel="noopener">Open separately ↗</a></div></div></div><div class="pdf-toolbar">${button("‹ Prev", "pdf-prev")}<label>Page <input class="pdf-page-input" id="pdfPageInput" type="number" min="1" max="${doc.pages}" value="${state.page}" aria-label="PDF page"></label><span>/ ${doc.pages}</span>${button("Next ›", "pdf-next")}<span id="printedPageLabel" class="help"></span><div class="button-row pdf-tools-end"><input id="pdfSearch" placeholder="Find in whole PDF…" aria-label="Find in whole PDF"><select id="pdfZoom" aria-label="PDF zoom"><option value="fit">Fit width</option>${[75, 100, 125, 150, 200].map((x) => `<option value="${x}">${x}%</option>`).join("")}</select></div></div><div id="pdfSearchResults" class="pdf-search-results" hidden></div><aside id="pdfCitationNotice" class="pdf-citation-notice" aria-label="Citation annotation" hidden></aside><div id="pdfStage" class="pdf-stage"><div id="pdfSheet" class="pdf-sheet"><canvas id="pdfCanvas"></canvas><div id="pdfQuoteOverlay" class="pdf-quote-overlay" aria-hidden="true"></div><div id="pdfTextLayer" class="textLayer"></div></div></div><div id="pdfSelection" class="selection-bar" hidden></div>`;
  $("#pdfPageInput").onchange = () =>
    changePdfPage(Number($("#pdfPageInput").value));
  $("#pdfZoom").onchange = () => {
    state.zoom = $("#pdfZoom").value;
    drawPdf().catch(showError);
  };
  $("#pdfSearch").oninput = searchPdf;
  $("#pdfStage").onmouseup = () => {
    const selection = window.getSelection();
    if (
      !selection ||
      selection.isCollapsed ||
      !$("#pdfTextLayer").contains(selection.anchorNode) ||
      !$("#pdfTextLayer").contains(selection.focusNode)
    )
      return;
    const text = selection.toString().trim();
    if (!text) return;
    state.selection = {
      path: doc.path,
      hash: doc.hash,
      page: state.page,
      selection: text,
    };
    $("#pdfSelection").hidden = false;
    $("#pdfSelection").innerHTML =
      `<span><strong>Selected from p.${state.page}:</strong> ${esc(text.slice(0, 160))}${text.length > 160 ? "…" : ""}</span>${button("Ask agent about passage", "pdf-quote")}`;
  };
  await drawPdf();
  if (!current() || !$("#pdfStage")) return;
  if (state.pdfObserver) state.pdfObserver.disconnect();
  let pending;
  let lastWidth = $("#pdfStage").clientWidth;
  state.pdfObserver = new ResizeObserver(() => {
    const width = $("#pdfStage")?.clientWidth;
    if (!width || width === lastWidth) return;
    lastWidth = width;
    clearTimeout(pending);
    pending = setTimeout(() => {
      if (state.view === "pdf" && state.zoom === "fit")
        drawPdf().catch(showError);
    }, 120);
  });
  state.pdfObserver.observe($("#pdfStage"));
  renderContexts();
}
async function changePdfPage(page) {
  if (!state.pdf) return;
  state.page = Math.max(1, Math.min(state.pdf.numPages, page));
  router.write(
    {
      view: "pdf",
      path: state.pdfInfo.path,
      page: state.page,
      citation: state.pdfCitation?.page === state.page ? "1" : "",
      quote:
        state.pdfCitation?.page === state.page ? state.pdfCitation.quote : "",
      context:
        state.pdfCitation?.page === state.page ? state.pdfCitation.context : "",
    },
    true,
  );
  if (state.pdfCitation?.page !== state.page) state.pdfCitation = null;
  state.selection = null;
  $("#pdfSelection").hidden = true;
  $("#pdfPageInput").value = state.page;
  window.getSelection()?.removeAllRanges();
  await drawPdf();
}
async function drawPdf() {
  const seq = ++state.pdfSeq;
  if (state.view !== "pdf" || !$("#pdfStage")) return;
  if (pdfRender)
    try {
      pdfRender.cancel();
    } catch {}
  const page = await state.pdf.getPage(state.page);
  if (seq !== state.pdfSeq) return;
  const base = page.getViewport({ scale: 1 });
  const width = Math.max(100, $("#pdfStage").clientWidth - 24);
  const scale =
    state.zoom === "fit" ? width / base.width : Number(state.zoom) / 100;
  const viewport = page.getViewport({ scale });
  const canvas = $("#pdfCanvas"),
    sheet = $("#pdfSheet"),
    layer = $("#pdfTextLayer");
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.ceil(viewport.width * dpr);
  canvas.height = Math.ceil(viewport.height * dpr);
  canvas.style.width = viewport.width + "px";
  canvas.style.height = viewport.height + "px";
  sheet.style.width = viewport.width + "px";
  sheet.style.height = viewport.height + "px";
  layer.replaceChildren();
  $("#pdfQuoteOverlay").replaceChildren();
  layer.style.setProperty("--scale-factor", scale);
  layer.style.setProperty("--total-scale-factor", scale);
  sheet.style.setProperty("--scale-factor", scale);
  sheet.style.setProperty("--total-scale-factor", scale);
  pdfRender = page.render({
    canvasContext: canvas.getContext("2d"),
    viewport,
    transform: dpr === 1 ? undefined : [dpr, 0, 0, dpr, 0, 0],
  });
  try {
    await pdfRender.promise;
  } catch (e) {
    if (e.name === "RenderingCancelledException") return;
    throw e;
  }
  if (seq !== state.pdfSeq) return;
  await new state.pdfLib.TextLayer({
    textContentSource: await page.getTextContent(),
    container: layer,
    viewport,
  }).render();
  if (seq !== state.pdfSeq) return;
  const overlay = $("#pdfQuoteOverlay"),
    notice = $("#pdfCitationNotice");
  const count =
    state.pdfCitation?.page === state.page
      ? highlightPdfQuote({
          layer,
          sheet,
          overlay,
          quote: state.pdfCitation.quote,
        })
      : 0;
  notice.hidden = !state.pdfCitation;
  notice.innerHTML = citationNotice({
    citation: state.pdfCitation,
    count,
    esc,
    button,
  });
  if (state.pdfCitationScroll && count)
    overlay.firstElementChild?.scrollIntoView({ block: "center" });
  state.pdfCitationScroll = false;
  if ($("#printedPageLabel"))
    $("#printedPageLabel").textContent =
      "Printed label: " + (state.pdfPages[state.page - 1]?.label || state.page);
}
function searchPdf() {
  const q = $("#pdfSearch").value.trim().toLowerCase();
  const results = $("#pdfSearchResults");
  if (!q) {
    results.hidden = true;
    return;
  }
  const matches = state.pdfPages.filter((p) =>
    p.text.toLowerCase().includes(q),
  );
  results.hidden = false;
  results.innerHTML = matches.length
    ? `<p class="help">${matches.length} matching pages in the whole document</p>` +
      matches
        .map((p) =>
          button(
            "Page " +
              p.page +
              " · " +
              esc(
                p.text.slice(
                  Math.max(0, p.text.toLowerCase().indexOf(q) - 30),
                  p.text.toLowerCase().indexOf(q) + 100,
                ),
              ),
            "pdf-goto",
            `data-page="${p.page}"`,
          ),
        )
        .join(" ")
    : '<p class="help">No extractable-text matches. Scanned pages may need OCR.</p>';
}
function attach(a) {
  if (!state.attachments.some((x) => JSON.stringify(x) === JSON.stringify(a)))
    state.attachments.push({ ...a });
  $("#appShell").classList.remove("dock-closed");
  renderContexts();
  toast("Evidence attached; nothing has been sent yet");
}
function renderContexts() {
  if (!state.data) return;
  $("#agentContexts").innerHTML =
    `<span class="ctx-chip on" title="Investment policy is always included">Policy</span><span class="ctx-chip on" title="Current imported holdings are included">Snapshot</span>${state.ticker ? `<span class="ctx-chip on">${esc(state.ticker)}</span>` : ""}${state.view === "ticker" && state.tab === "chart" && state.chartContext ? `<span class="ctx-chip on" title="Visible candles, indicator values and settings are supplied with your question">Chart · ${esc(state.chartContext.interval)}</span>` : ""}${state.attachments.map((a, i) => `<button class="ctx-chip on" data-remove-context="${i}" title="${esc(a.path + (a.page ? " · PDF page " + a.page : "") + (a.selection ? " · selected passage" : ""))}">${esc(a.path.split("/").pop())}${a.page ? " p." + a.page : ""}${a.selection ? " · quote" : ""} ×</button>`).join("")}`;
  agentUI.refreshContext();
}
function attachDialog() {
  modal(
    "Attach evidence to the next question",
    `<p class="help">Choose exactly which file to include. For a page or passage, open its PDF first.</p>${state.data.files
      .filter(
        (f) =>
          ["md", "pdf", "csv"].includes(f.type) &&
          !f.path.includes("evidence-"),
      )
      .map(
        (f) =>
          `<button class="triage-row" data-attach-file="${esc(f.path)}">${esc(f.path)} +</button>`,
      )
      .join("")}`,
  );
}
function startDialog() {
  modal(
    "Start a workflow",
    `<div class="file-list">${[
      ["Weekly check-in", "weekly"],
      ["Holding review", "review"],
      ["New / update brief", "brief"],
      ["Pre-trade sanity check", "pretrade"],
      ["Import CSVs / PDFs", "import"],
      ["New note", "new-note"],
      ["Research investigation", "investigation"],
      ["Event study", "events"],
      ["Portfolio what-if", "what-if"],
      ["Group discussion", "group"],
      ["Signal hypothesis", "signal"],
      ["Record earnings date", "calendar"],
      ["Research transcript", "transcript"],
    ]
      .map(
        ([label, action]) =>
          `<button class="file-card" data-action="${action}"><strong>${label}</strong></button>`,
      )
      .join("")}</div>`,
  );
}
function eventsDialog() {
  researchTools.events();
}
document.addEventListener("click", async (e) => {
  const t = e.target.closest("button,a");
  if (!t) return;
  try {
    if (t.dataset.reviewPath) return navigate("ticker", t.dataset.reviewTicker, "review", t.dataset.reviewPath);
    if (t.dataset.chartTicker) return openTickerChart(t.dataset.chartTicker);
    if (t.dataset.holdingFilter) {
      if (["IRA", "taxable"].includes(t.dataset.holdingFilter)) {
        state.accountScope = t.dataset.holdingFilter;
        state.portfolioFilter = "all";
      } else state.portfolioFilter = t.dataset.holdingFilter;
      return renderView();
    }
    if (t.dataset.portfolioGrouping) {
      state.portfolioGrouping = t.dataset.portfolioGrouping;
      return renderView();
    }
    if (t.dataset.balanceCategory) {
      state.portfolioFilter = t.dataset.balanceCategory;
      return navigate("portfolio");
    }
    if (t.dataset.weightBasis) {
      state.weightBasis = t.dataset.weightBasis;
      return renderView();
    }
    if (t.dataset.removeContext !== undefined) {
      state.attachments.splice(Number(t.dataset.removeContext), 1);
      renderContexts();
      return;
    }
    if (t.dataset.attachFile) {
      attach({ path: t.dataset.attachFile });
      $("#modal").close();
      return;
    }
    if (t.dataset.settingsPanel) return inboxUI.action("inbox-settings",t);
    if (t.dataset.file) {
      $("#modal").close();
      return await openFile(t.dataset.file);
    }
    if (t.dataset.ticker) {
      return navigate("ticker", t.dataset.ticker);
    }
    if (t.dataset.view) {
      return navigate(t.dataset.view);
    }
    if (t.dataset.tab) {
      return navigate("ticker", state.ticker, t.dataset.tab);
    }
    if (t.tagName === "A" && t.closest(".markdown")) {
      const href = t.getAttribute("href");
      if (href?.startsWith("research/")) {
        e.preventDefault();
        const [path, hash] = href.split("#");
        if (!path.toLowerCase().endsWith(".pdf"))
          return await openFile(decodeURIComponent(path));
        const params = new URLSearchParams(hash);
        const paragraph = e.target.closest("p, li, td")?.cloneNode(true);
        paragraph
          ?.querySelectorAll("a, button")
          .forEach((node) => node.remove());
        return await openPdf(path, Number(params.get("page") || 1), {
          quote: params.get("quote") || "",
          context:
            paragraph?.textContent.replace(/\s+/g, " ").trim().slice(0, 400) ||
            "",
        });
      }
      if (href && /^(briefs|reviews|digests|journal)\//.test(href)) {
        e.preventDefault();
        return await openFile(href.split("#")[0]);
      }
    }
    const a = t.dataset.action,
      symbol = t.dataset.symbol || state.ticker;
    if (!a) return;
    if (await sessionUI.action(a, symbol)) return;
    if (await inboxUI.action(a, t)) return;
    if (
      ![
        "close-modal",
        "pdf-prev",
        "pdf-next",
        "pdf-goto",
        "pdf-attach-page",
        "pdf-attach-doc",
        "pdf-quote",
        "focus",
      ].includes(a) &&
      $("#modal").open
    )
      $("#modal").close();
    if (a === 'research-sources') return navigate('research','','sources');
    if (a === 'report-details') { filesUI.reportDetails(state.data.files.find(f=>f.path===t.dataset.path)); return; }
    if (a === 'brief-undo'  || a === 'brief-accept') {
      await api('/api/brief/change/resolve',{id:t.dataset.id,hash:t.dataset.hash,action:a==='brief-undo'?'undo':'accept'});
      await refresh(); toast(a==='brief-undo'?'Previous brief restored; updated version preserved':'Update acknowledged'); return;
    }
    if (a === 'holding-prev' || a === 'holding-next') return reading.step(a === 'holding-next'?1:-1);
    if (a === "refresh-all")
      return await runRefresh({ api, modal, esc, refresh });
    if (a === "review-all") {
      await api("/api/reviews/batch", {});
      await refresh();
      toast("Weekly reviews started in the background");
      return;
    }
    if (a === "stop-batch") {
      await api("/api/reviews/batch/stop", { id: t.dataset.id });
      await refresh();
      return;
    }
    if (a === "inspect-reviewer") {
      const inspection = reviewerInspection(t.dataset.inspection);
      if (inspection) modal(inspection.title, inspection.body);
      return;
    }
    if (a === "inspect-review") {
      const record = state.data.reviews.find((r) => r.path === t.dataset.path);
      modal(
        "Review run details",
        `<pre>${esc(JSON.stringify({ ...record, body: undefined }, null, 2))}</pre>`,
      );
      return;
    }
    if (a === "evidence-use-source") {
      evidenceSources.open(t.dataset.id);
      return;
    }
    if (a === "evidence-get") {
      const row = state.data.evidence_requests.requests.find(r => r.id === t.dataset.id);
      if (row) modal("Get the missing evidence", evidenceHelp(row, {esc, button}));
      return;
    }
    if (a === "evidence-skip") {
      await api("/api/evidence/skip", {id:t.dataset.id});
      await refresh();
      return;
    }
    if (a === "evidence-rerun") {
      t.disabled = true;
      try { const job = await api("/api/evidence/rerun", {id:t.dataset.id}); showJob(job); }
      finally { t.disabled = false; }
      return;
    }
    if (a === "research-mode") {
      navigate('research', '', t.dataset.mode);
      return;
    }
    if (a === "status-help") {
      modal(t.dataset.label, `<p>${esc(t.dataset.help)}</p>`);
      return;
    }
    if (a === "claim-help") {
      const help = claimHelp(t.dataset.claim, esc);
      if (help) modal(help.title, help.body);
    } else if (a === "sidebar") {
      if (innerWidth < 760) $("#appShell").classList.toggle("sidebar-open");
      else $("#appShell").classList.toggle("sidebar-closed");
    } else if (a === "dock") $("#appShell").classList.toggle("dock-closed");
    else if (a === "theme") {
      const theme =
        document.documentElement.dataset.theme === "graphite-dark"
          ? "graphite-light"
          : "graphite-dark";
      document.documentElement.dataset.theme = theme;
      localStorage.setItem("holdview-theme", theme);
      if (state.view === "ticker" && state.tab === "chart") renderView();
    } else if (a === "privacy") {
      $("#privacyOverlay").hidden = !$("#privacyOverlay").hidden;
      document.title = $("#privacyOverlay").hidden ? "Holdview" : "Budget";
    } else if (a === "refresh" || a === "refresh-market") {
      await refreshMarket(
        a === "refresh-market"
          ? state.data.watchlist.map((w) => w.ticker)
          : undefined,
      );
    } else if (a === "search") searchDialog();
    else if (a === "start") startDialog();
    else if (a === "show-job") await openJob(t.dataset.id);
    else if (a === "open-review") {
      await refresh(false);
      navigate("ticker", symbol, "review", t.dataset.path);
    } else if (a === "close-modal") $("#modal").close();
    else if (a === "classify-assets") {
      t.disabled = true;
      toast("Looking up missing stock/fund labels…");
      try {
        const result = await api("/api/assets/classify", {});
        await refresh();
        toast(
          `${result.updated} categories filled · ${result.unavailable} still unclassified`,
        );
      } finally {
        t.disabled = false;
      }
    } else if (a === "import") importDialog();
    else if (a === "upload-pdf") uploadDialog();
    else if (a === "research") navigate("research");
    else if (a === "policy") await editFile("AGENTS.md");
    else if (a === "new-note") filesUI.newNote();
    else if (a === "watchlist") watchDialog(t.dataset.symbol || "");
    else if (a === "remove-watch") {
      await api("/api/watchlist", { ticker: symbol, operation: "remove" });
      await refresh();
      toast(symbol + " removed from watchlist");
    } else if (a === "journal-proposal")
      journalDialog(symbol, state.pretradeProposal);
    else if (a === "journal") journalDialog(symbol);
    else if (a === "review-decision") {
      const upcoming = state.data.calendar
        .filter(
          (row) =>
            row.ticker === symbol &&
            row.status === "confirmed" &&
            row.date >= dateInput(),
        )
        .sort((a, b) => a.date.localeCompare(b.date))[0];
      journalDialog(symbol, null, {
        invalidation: t.dataset.invalidation,
        recheck: upcoming?.date,
      });
    } else if (a === "next-session") {
      const next = state.data.portfolio.queue.find(
        (row) =>
          row.needs_attention &&
          row.status !== "decided" &&
          row.ticker !== state.ticker,
      );
      navigate(next ? "ticker" : "home", next?.ticker || "");
    } else if (a === "review-debate") {
      const text = t
        .closest(".review-disagreement")
        .querySelector(".markdown").innerText;
      const review = state.data.reviews.find(
        (r) =>
          r.ticker === symbol &&
          (!state.reviewPath || r.path === state.reviewPath),
      );
      if (review?.evidence) attach({ path: review.evidence });
      agentUI.debate(
        `Resolve this disagreement about ${symbol}, using the attached saved review facts. Identify which source and date supports each disputed claim.\n\n${text}`,
      );
    } else if (a === "fill") fillDialog(t.dataset.id);
    else if (a === "journal-voided") {
      state.showVoided = !state.showVoided;
      renderView();
    } else if (a === "journal-void") voidDialog(t.dataset.id);
    else if (a === "pretrade") pretradeDialog(symbol);
    else if (a === "review-proposal") {
      const review = state.data.reviews.find(
        (r) => r.kind === "review" && r.ticker === symbol && r.proposal,
      );
      if (review) pretradeDialog(symbol, review.proposal);
    } else if (a === "weekly") {
      const q = state.data.portfolio.queue.find(
        (q) => q.needs_attention && q.status !== "decided",
      );
      if (q) navigate("ticker", q.ticker);
      else toast("No open reviews. Choose any holding from Portfolio.");
    } else if (a === "ticker") navigate("ticker", symbol);
    else if (a === "home") navigate("home");
    else if (
      [
        "brief",
        "review",
        "digest",
        "investigation",
        "group",
        "signal",
        "transcript",
      ].includes(a)
    )
      workflowForm(a, symbol);
    else if (a === "stop-job") {
      await api("/api/jobs/stop", { id: t.dataset.id });
      toast("Stopping agent turn");
    } else if (a === "file") await openFile(t.dataset.path);
    else if (a === "edit") await editFile(t.dataset.path);
    else if (a === "attach") attachDialog();
    else if (a === "group") agentUI.openGroup();
    else if (a === "pdf-prev") await changePdfPage(state.page - 1);
    else if (a === "pdf-next") await changePdfPage(state.page + 1);
    else if (a === "pdf-goto") await changePdfPage(Number(t.dataset.page));
    else if (a === "pdf-back") {
      const back = state.pdfBack || {
        view: "research",
        ticker: "",
        tab: "review",
      };
      navigate(back.view, back.ticker, back.tab, back.reviewPath || "");
    } else if (a === "pdf-clear-citation") {
      state.pdfCitation = null;
      $("#pdfQuoteOverlay").replaceChildren();
      $("#pdfCitationNotice").hidden = true;
      router.write(
        { view: "pdf", path: state.pdfInfo.path, page: state.page },
        true,
      );
    } else if (a === "focus") {
      reading.toggleFocus();
    } else if (a === "pdf-attach-page")
      attach({
        path: state.pdfInfo.path,
        hash: state.pdfInfo.hash,
        page: state.page,
      });
    else if (a === "pdf-attach-doc")
      attach({ path: state.pdfInfo.path, hash: state.pdfInfo.hash });
    else if (a === "pdf-quote") {
      if (!state.selection) throw Error("Select a passage first");
      const selected = { ...state.selection };
      attach(selected);
      agentUI.compose(
        `How does this passage on page ${selected.page} of ${selected.path.split("/").pop()} affect my thesis?`,
      );
    } else if (a === "fetch-prices") {
      t.disabled = true;
      try {
        const source = $("[name=priceSource]").value;
        if (source === "local")
          throw new Error("Use Import CSV to update the local price cache");
        const refreshed = await Promise.allSettled(
          [...new Set([symbol, state.chartCompare].filter(Boolean))].map(
            (ticker) =>
              api("/api/prices/refresh", {
                ticker,
                source,
                interval: state.chartInterval || "1d",
              }),
          ),
        );
        await refresh();
        const failed = refreshed.filter((r) => r.status === "rejected");
        if (failed.length)
          throw Error(failed.map((r) => r.reason.message).join("; "));
        toast("Price cache updated");
      } finally {
        t.disabled = false;
      }
    } else if (a === "events") eventsDialog();
    else if (a === "scorecard" || a === "journal-mode") {
      navigate('journal', '', t.dataset.mode || 'scorecard');
    } else if (a === "what-if") whatIfDialog();
    else if (a === "calendar") calendarDialog(symbol);
  } catch (err) {
    if ($("#modal").open) errorAt($("#modalBody"), err);
    else showError(err);
  }
});
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    searchDialog();
  }
  if (e.key === "Escape" && !$("#privacyOverlay").hidden) {
    $("#privacyOverlay").hidden = true;
    document.title = "Holdview";
  }
});
$("#modal").addEventListener("click", (e) => {
  if (e.target === $("#modal")) $("#modal").close();
});
document.documentElement.dataset.theme =
  localStorage.getItem("holdview-theme") || "graphite-dark";
function openTickerChart(raw) {
  const ticker = raw.trim().toUpperCase();
  if (!/^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(ticker))
    return showError("Enter a ticker such as NVDA, AAPL or BRK-B.");
  $("#modal").close();
  $("#notice").innerHTML = "";
  state.chartSource = "yahoo";
  navigate("ticker", ticker, "chart");
}
const evidenceSources = setupEvidenceSources({state,api,esc,modal,field,formTask,refresh,toast});
const inboxUI = setupInboxUI({state, api, esc, button, modal, field, formTask, refresh, toast, money, editFile});
const importUI = setupImportUI({
  api,
  esc,
  modal,
  refresh,
  toast,
  manualImportDialog,
});
const router = setupRouting({
  state,
  navigate,
  openPdf,
  openFile,
  openJob,
  showError,
});
const researchTools = setupResearchTools({
  state,
  api,
  esc,
  modal,
  button,
  select,
  agentOptions,
  mountModelPicker,
  openFile,
  openPdf,
  openTickerChart,
  pollJob,
});
const charts = setupCharts({
  state,
  api,
  esc,
  money,
  percent,
  showError,
  refresh,
  renderContexts,
});
const balances = balanceViews({ state, esc, money, percent, button });
const reading = setupReadingControls({state,balances,navigate,editFile,showError});
const views = workspaceViews({
  balances,
  holdingStepper: esc => reading.stepper(esc),
  state,
  esc,
  money,
  percent,
  button,
  statusBadge,
  accountCards,
  washView,
});
const sessionUI = setupSessionUI({
  toast,
  state,
  api,
  esc,
  modal,
  field,
  formTask,
  refresh,
  navigate,
  showJob,
  button,
});
const filesUI = setupFilesUI({
  state,
  api,
  esc,
  modal,
  toast,
  refresh,
  openFile,
  editFile,
  attach,
});
const agentUI = setupAgentUI({
  state,
  api,
  esc,
  markdown,
  modal,
  toast,
  refresh,
  pollJob,
  renderContexts,
});
const workflows = setupWorkflowUI({
  state,
  api,
  esc,
  modal,
  field,
  select,
  agentOptions,
  agentUI,
  charts,
  formTask,
  showJob,
});

refresh()
  .then(async () => {
    await agentUI.restore();
    await router.restore();
  })
  .catch(showError);

function whatIfDialog() {
  modal(
    "Portfolio what-if",
    `<form id="whatIfForm"><div class="form-grid">${field("Start date", "start", "date", "", "required")}${field("End date", "end", "date", "", "required")}${field("Optional largest-position cap (% total; excess stays in cash)", "cap_largest_pct", "number", "", 'min="0.1" max="100" step="0.1"')}</div><p class="help">Replays today’s holdings and weights backward. Needs dividend/split-adjusted price history for every holding and SPY.</p><button class="primary-pill" type="submit">Calculate</button><div id="whatIfResult"></div></form>`,
  );
  $("#whatIfForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      const r = await api(
        "/api/what-if",
        Object.fromEntries(new FormData(e.target)),
      );
      $("#whatIfResult").innerHTML =
        `<div class="callout">${esc(r.warning)}</div><p>Portfolio: ${percent(r.return_pct)} · SPY: ${percent(r.spy_return_pct)}</p><p>Capped alternative: ${percent(r.capped_return_pct)} · Additional cash: ${percent(r.released_cash_pct)}</p><p class="help">Missing history: ${esc(r.missing.join(", ") || "None")}</p>`;
    });
  };
}

function calendarDialog(ticker = state.ticker) {
  modal(
    "Confirm a sourced earnings date",
    `<form id="calendarForm"><div class="form-grid">${field("Ticker", "ticker", "text", ticker, "required")}${field("Earnings date", "date", "date", "", "required")}${select("Date status", "status", ["confirmed", "estimated", "reported"])}${field("Original source URL", "source", "url", "", "required")}</div><p class="help">Use company IR or another original calendar source. Confirm the date before adding it; dates can change. Upcoming events appear in the session queue within seven days.</p><button type="submit" class="primary-pill">Confirm date</button></form>`,
  );
  $("#calendarForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      await api("/api/calendar", Object.fromEntries(new FormData(e.target)));
      $("#modal").close();
      await refresh();
      toast("Sourced earnings date recorded");
    });
  };
}

setInterval(async () => {
  if (
    !state.data?.batches?.some((batch) =>
      ["queued", "running"].includes(batch.status),
    )
  )
    return;
  try {
    await refresh(false);
    const slot = document.querySelector("#weeklyPanel");
    if (slot) slot.innerHTML = weeklyPanel({ data: state.data, esc, button, embedded:true });
  } catch {
    /* A later poll can recover while the local server restarts. */
  }
}, 1500);
