import { setupFindingsUI } from "./findings-ui.js";
import { setupCasesUI } from "./cases-ui.js";
import { setupPageCopy } from "./page-copy.js";
import { setupHeatmapDetails } from './heatmap-details.js';
import { mountImportHistory, setupImportHistory, recordImportCompletion } from './import-history.js';
import { setupTodayLayout } from './today-layout.js';
import { setupAccountPicker, refreshAccountPicker } from './account-picker.js';
import { chooseScope, toggleAccountList } from "./account-scope.js";
import {setupReviewDiagrams} from "./review-diagrams.js";
import {setupDailyRefresh} from "./daily-refresh.js";
import {setupDiagrams} from "./diagrams.js";
import {reviewView} from "./review-ui.js";
import { organizeFiles } from "./file-organization-ui.js";
import { factsTable } from "./ui-format.js";
import { setupPanelLayout } from "./panel-layout.js";
import { setupWorkspaceChrome } from "./workspace-chrome.js";
import { setupActivityBar } from "./activity-bar.js";
import { setupRestartUI } from "./restart-ui.js";
import { setupSettingsModal } from "./settings-modal.js";
import { miniSignal, setupSignalUI } from "./signal-ui.js";
import { setupFollowingUI } from "./following-ui.js";
import { insiderTradesCard, applyInsiderFilter } from "./insider-trades.js";
import { openFilingReader, summarizeFiling } from "./filing-reader.js";
import { registerPassageReader, setupPassageActions } from "./passage-actions.js";
import { bindSearchPassages, markSearchPassage } from "./search-passage.js";
import { fillWhoElse } from "./who-else.js";
import { followingHome } from "./following-view.js";
import { setupClaimsUI } from "./claims-ui.js";
import { setupActionUI, quickDecision, QUICK_RECHECK_DAYS, actionPill } from "./action-ui.js";
import { setupTickerView } from "./ticker-view.js";
import { mountNewsPage } from "./news-page.js";
import { metricInfoHtml } from "./market-panels.js";
import { setupTickerQuotes, rememberQuote } from './ticker-quotes.js';
import { setupJobsUI } from "./jobs-ui.js";
import { setupPdfViewer } from "./pdf-viewer.js";
import { setupDataDialogs } from "./data-dialogs.js";
import { setupJournalUI } from "./journal-ui.js";
import { freshnessNotice } from "./file-freshness.js";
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
import { setupRemoteUI } from "./remote-ui.js";
import { reviewerInspection } from "./reviewer-info.js";
import { weeklyPanel } from "./weekly-ui.js";
import { inboxBanner, setupInboxUI } from "./inbox-ui.js";
import { evidencePanel, evidenceHelp } from "./evidence-ui.js";
import { claimHelp } from "./claim-help.js";
import { researchLibrary } from "./research-library.js";
import { setupMarketOutlook } from "./market-outlook.js";
import { updateTickerCollectionFreshness } from "./merrill-freshness.js";
import { rememberBriefPosition } from './brief-position.js';
const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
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
  const parts=Object.fromEntries(new Intl.DateTimeFormat("en-CA",{timeZone:state.data?.portfolio?.settings?.timezone || Intl.DateTimeFormat().resolvedOptions().timeZone,year:"numeric",month:"2-digit",day:"2-digit"}).formatToParts(new Date()).map(p=>[p.type,p.value]));
  const d=new Date(Date.UTC(Number(parts.year),Number(parts.month)-1,Number(parts.day)+days));
  return d.toISOString().slice(0,10);
};
const state = {
  data: null,
  view: "home",
  ticker: "",
  tab: "brief",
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
let toastTimer, findingsUI, casesUI, activityBar;
const labels = {
  needs_review: "Needs review",
  review_ready: "Review ready",
  awaiting_decision: "Awaiting decision",
  decided: "Decided ✓",
};
const statusBadge = (s) =>
  `<span class="badge ` +
  `${s === "decided" ? "badge-success" : s === "needs_review" ? "badge-warn" : "badge-info"}` +
  `">` +
  `${esc(labels[s] || s)}` +
  `</span>`;
const button = (label, action, extra = "", primary = false) =>
  `<button class="${primary ? "primary-pill" : "pill-btn"}" data-action="${action}" ${extra}>${label}</button>`;
function toast(text, undo=null) {
  const target=$("#toast");target.replaceChildren(document.createTextNode(text));
  if(undo){const button=document.createElement("button");button.className="text-button";button.textContent="Undo";button.onclick=async()=>{button.disabled=true;try{await undo();target.hidden=true;}catch(e){showError(e);}};target.append(button);}
  target.hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>target.hidden=true,undo?15000:4500);
}
async function api(path, data, extraHeaders = null, signal = null) {
  const headers = {
    ...(data === undefined ? {} : { "Content-Type": "application/json" }),
    ...(extraHeaders || {}),
  };
  const opts = {
    ...(signal ? { signal } : {}),
    ...(data === undefined ? {} : { method: "POST", body: JSON.stringify(data) }),
    ...(Object.keys(headers).length ? { headers } : {}),
  };
  const r = await fetch(path, opts);
  const value = await r.json();
  if (!r.ok) throw new Error(value.error || "Request failed");
  if(data!==undefined&&["/api/import","/api/import/merrill","/api/inbox/import"].includes(path)&&!value.duplicate&&data.kind!=="prices")recordImportCompletion({path,data,value});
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
function markdown(text, searchPassage = null) {
  let raw = String(text || "").replace(/```holdview-(?:signal-claims|action)\n[\s\S]*?```/g, "");
  if (raw.startsWith("---\n")) raw = raw.split("---\n").slice(2).join("---\n");
  raw = raw
    .split(/(```[\s\S]*?```|`[^`]*`)/g)
    .map((part) =>
      part.startsWith("`") ? part : part.replace(/\*\*([^\n]*?\S)\*\*(?=[\p{L}\p{N}])/gu, "**$1** "),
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
      if (attr.name.startsWith("on") || ["style", "srcdoc", "srcset", "src"].includes(attr.name) && !(el.tagName === 'IMG' && attr.name === 'src' && /^\/api\/research\/clip\.png\?id=[a-f0-9]{64}$/.test(attr.value)))
        el.removeAttribute(attr.name);
    if (el.tagName === 'IMG') {
      if (!el.hasAttribute('src')) { el.remove(); continue; }
      el.className = 'pdf-source-figure'; el.loading = 'lazy';
    }
    if (el.tagName === "A") {
      const href = el.getAttribute("href") || "";
      if (
        !/^(https?:|research\/|briefs\/|reviews\/|digests\/|journal\/|AGENTS\.md|#|\/api\/file)/i.test(href)
      )
        el.removeAttribute("href");
      else if (/^https?:/.test(href)) {
        el.target = "_blank";
        el.rel = "noopener noreferrer";
      }
    }
  }
  if (searchPassage) markSearchPassage(template.content, searchPassage);
  return template.innerHTML;
}
function syncTreeFoldToggle() {
  const btn = $("#treeFoldToggle");
  if (!btn) return;
  const anyOpen = Boolean(document.querySelector("#fileTree details[data-tree-key]:not(.older-files)[open]"));
  btn.textContent = anyOpen ? "Collapse all" : "Expand all";
  btn.title = anyOpen ? "Close every folder" : "Open every folder";
}
document.addEventListener("toggle", (e) => {
  if (e.target instanceof HTMLDetailsElement && e.target.closest("#fileTree")) syncTreeFoldToggle();
}, true);
new MutationObserver(() => syncTreeFoldToggle()).observe(document.getElementById("fileTree") || document.body, { childList: true });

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
  return (state.data?.agents || []).map((a) => [a.id, a.id + (a.ready ? "" : " — not installed")]);
}
async function loadDeferredSections(seq, deferred) {
  const list = Array.isArray(deferred) ? deferred : [];
  if (!list.length) return;
  const tasks = [];
  if (list.includes("signals")) {
    tasks.push(
      api("/api/state/section?name=signals")
        .then((res) => {
          if (state._refreshSeq !== seq || !state.data) return;
          state.data.signals = res.signals || {};
          if (res.actions) state.data.actions = { ...(state.data.actions || {}), ...res.actions };
          state.data.deferred = (state.data.deferred || []).filter((k) => k !== "signals");
          document.body.dataset.signalsLoading = "0";
          signalUI.noticeChanges();
          syncQueueCount();
          if (state.view === "portfolio" || (state.view === "research" && state.researchMode === "signals")) {
            if (!$("#mainContent .review-batch-menu[open]")) renderView();
          } else if (state.view === "ticker") {
            const trendEl = document.querySelector(".ticker-workspace-header .header-trend");
            if (trendEl) trendEl.outerHTML = `<span class="header-trend">${miniSignal(state.data.signals?.[state.ticker], state.ticker, esc)}</span>`;
            // Update the header in place. Rebuilding the page here would close open chart menus and
            // restart a chart that is still loading; the chart reads its own signals anyway.
            const actionEl = document.getElementById("holdingAction");
            if (actionEl && state.data.actions?.[state.ticker])
              actionEl.innerHTML = actionPill(state.data.actions[state.ticker], esc, { log: false });
          }
        })
        .catch(() => {
          if (state._refreshSeq === seq) document.body.dataset.signalsLoading = "0";
        }),
    );
  }
  if (list.includes("following")) {
    tasks.push(
      api("/api/state/section?name=following")
        .then((res) => {
          if (state._refreshSeq !== seq || !state.data) return;
          state.data.following = res.following || { items: [], new: 0 };
          state.data.deferred = (state.data.deferred || []).filter((k) => k !== "following");
          fillWhoElse(state, esc);
          if (state.view === "home") {
            const slot = document.querySelector(".following-home");
            if (slot) slot.outerHTML = followingHome(state, esc);
            const insiders = document.querySelector(".home-insiders");
            if (insiders) insiders.outerHTML = insiderTradesCard(state, esc);
          } else if (state.view === "research" && state.researchMode === "following") {
            renderView();
          }
        })
        .catch(() => {}),
    );
  }
  if (list.includes("home_radar")) tasks.push(loadRadar(seq));
  if (list.includes("filings")) {
    tasks.push(
      api("/api/state/section?name=filings")
        .then((res) => {
          if (state._refreshSeq !== seq || !state.data) return;
          state.data.filings = res.filings || [];
          state.data.deferred = (state.data.deferred || []).filter((k) => k !== "filings");
          // Open charts load their own filing context; keep their controls and pending history intact.
        })
        .catch(() => {}),
    );
  }
  for (const name of ["files", "inbox"].filter((name) => list.includes(name))) {
    tasks.push(api("/api/state/section?name=" + name)
      .then((res) => {
        if (state._refreshSeq !== seq || !state.data) return;
        const previousFiles = state.data.files;
        state.data[name] = res[name];
        state.data.deferred = (state.data.deferred || []).filter((key) => key !== name);
        if (name === "files") { renderFiles({background: true}); renderContexts(); }
        if (name === "inbox") {
          const slot = $("#homeInbox");
          if (slot) {
            const banner = inboxBanner({data: state.data, esc, button});
            slot.innerHTML = banner ? `<details class="card" open><summary>Files to import</summary>${banner}</details>` :
              (slot.parentElement.querySelector('.home-documents') ? "" : '<section class="card"><p class="help">Nothing to do: no files waiting and no documents requested.</p></section>');
          }
        }
        if (name === "files" && state.view === "research") renderBackgroundView();
        if (name === "files" && state.view === "ticker" && ["brief", "files"].includes(state.tab)) {
          const relevant = (files) => files.filter((file) => state.tab === 'brief' ? file.path === `briefs/${state.ticker}.md` : file.tickers?.includes(state.ticker)).map((file) => file.path).sort();
          if (JSON.stringify(relevant(previousFiles)) !== JSON.stringify(relevant(res.files)) || $("#tickerContent [data-files-loading]")) {
            const template = document.createElement('template');
            template.innerHTML = tickerView();
            const menu = $('.ticker-more-menu'), updated = template.content.querySelector('.ticker-more-menu');
            if (menu && updated) menu.replaceChildren(...updated.childNodes);
            rememberBriefPosition();
            loadTickerTab().catch(showError);
          }
        }
      })
      .catch(() => {
        if (state._refreshSeq !== seq || !state.data) return;
        state.data.deferred = (state.data.deferred || []).filter((key) => key !== name);
        if (name === "files") {
          state.data.file_scan_error = true; renderFiles({background: true});
          const waiting = $("#tickerContent [data-files-loading]");
          if (waiting) waiting.textContent = "Saved files could not be checked. Refresh to retry.";
        }
      }));
  }
  await Promise.allSettled(tasks);
}

function renderBackgroundView() {
  // A late refresh must not replace an editor, chart, open account picker or an active form.
  if ($("#mainContent .review-batch-menu[open]")) return;
  if (state.view === 'research' && ['claims', 'following'].includes(state.researchMode)) return;
  if (["home", "portfolio", "research", "journal"].includes(state.view) &&
      !document.activeElement?.closest("#mainContent")) renderView();
}

function savedDataStatus(failed = false) {
  const status = $("#workspaceCacheStatus"), cached = state.data?.startup_cache;
  status.hidden = !cached;
  if (!cached) return;
  const saved = new Date(cached.saved_at).toLocaleString();
  status.title = `Saved ${saved}. Fresh workspace data loads in the background.`;
  status.textContent = `Showing saved data · ${failed ? "Update failed. " : "Updating…"}`;
  if (failed) {
    const retry = document.createElement("button");
    retry.className = "text-button"; retry.textContent = "Retry";
    retry.onclick = () => { savedDataStatus(); refresh(true, {background: true}).catch(() => savedDataStatus(true)); };
    status.append(retry);
  }
}

// Today's radar (news, movers and why they moved) arrives after the rest of the page.
function loadRadar(seq) {
  if (state._radarLoad?.seq === seq) return state._radarLoad.promise;
  const promise = api("/api/state/section?name=home_radar")
    .then((res) => {
      if (state._refreshSeq !== seq || !state.data) return;
      state.data.home_radar = res.home_radar || {};
      if (state.newsVisitMarked) state.data.home_radar.has_visit_watermark = true;
      state.data.deferred = (state.data.deferred || []).filter((k) => k !== "home_radar");
      if (state.view === "home" || state.view === "portfolio") renderBackgroundView();
    })
    .catch(() => {});
  state._radarLoad = { seq, promise };
  return promise;
}
async function refresh(render = true, { reloadDeferred = false, startup = false, background = false, deferLoads = false } = {}) {
  const seq = (state._refreshSeq = (state._refreshSeq || 0) + 1);
  const prev = state.data;
  const data = await api("/api/state", undefined, { "X-Holdview-Lite": "1", ...(startup ? {"X-Holdview-Startup": "1"} : {}) });
  if (state._refreshSeq !== seq) return;
  // Market quotes have their own refresh and may arrive while this request is pending.
  if (prev?.market_outlook) data.market_outlook = prev.market_outlook;
  state.data = data;
  // Keep cached sections visible while their deferred replacements load.
  if (!reloadDeferred && prev) {
    if (state.data.following === null && prev.following) {
      state.data.following = prev.following;
    }
    if (!state.data.filings?.length && prev.filings?.length) {
      state.data.filings = prev.filings;
    }
    if (!state.data.home_radar && prev.home_radar) state.data.home_radar = prev.home_radar;
    if (!Object.keys(state.data.signals || {}).length && Object.keys(prev.signals || {}).length) {
      state.data.signals = prev.signals;
    }
  }
  savedDataStatus();
  const deferred = state.data.deferred || [];
  document.body.dataset.signalsLoading = deferred.includes("signals") ? "1" : "0";
  signalUI.noticeChanges();
  $("#demoBadge").hidden = !state.data.demo;
  $("#workspaceLabel").textContent = state.data.workspace;
  syncQueueCount();
  renderFiles({background});
  renderContexts();
  remoteUI.sync();
  if (render) { if (background) renderBackgroundView(); else renderView(); }
  if (background && state.view === 'ticker' && state.tab === 'review') {
    const reviews = (data) => (data?.reviews || []).filter((r) => r.ticker === state.ticker).map((r) => [r.path, r.created]);
    if (JSON.stringify(reviews(prev)) !== JSON.stringify(reviews(data))) loadTickerTab().catch(showError);
  } else if (background && state.view === "ticker" && state.tab === "brief") {
    const path = `briefs/${state.ticker}.md`;
    const before = prev?.brief_changes?.find((change) => change.path === path);
    const after = data.brief_changes?.find((change) => change.path === path);
    if (before?.id !== after?.id || before?.current_hash !== after?.current_hash) {
      rememberBriefPosition();
      loadTickerTab().catch(showError);
    }
  }
  refreshAccountPicker();
  findingsUI?.load().then(() => {
    if (state._refreshSeq === seq) updateFindingsView();
  }).catch(showError);
  if (state.view === 'ticker') updateTickerCollectionFreshness(state, esc);
  if (!deferLoads && deferred.length) loadDeferredSections(seq, deferred);
}
// Cmd/Ctrl-click or middle-click on a stock or a main view opens it in a new tab
// (a new app tab when Holdview is installed in Chrome's tabbed mode).
const pageLinkTarget = (target) => target.closest?.("[data-ticker]:not([data-action]), .tab-nav [data-view]");
function pageLink(el) {
  const hash = el.dataset.ticker
    ? "#view=ticker&ticker=" + encodeURIComponent(el.dataset.ticker) + (el.dataset.tab ? "&tab=" + encodeURIComponent(el.dataset.tab) : "")
    : "#view=" + encodeURIComponent(el.dataset.view);
  return location.origin + location.pathname + hash;
}
function openInNewTab(e) {
  if (!(e.metaKey || e.ctrlKey || e.button === 1)) return;
  const el = pageLinkTarget(e.target);
  if (!el) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  window.open(pageLink(el), "_blank", "noopener");
}
document.addEventListener("click", openInNewTab, true);
document.addEventListener("auxclick", openInNewTab, true);
// Stocks and views are buttons, so Chrome would show no link menu for them. On a right-click, an invisible
// real link is laid over the item first, so Chrome's own menu offers "Open link in new tab / app window".
function removeLinkOverlay() {
  document.querySelector(".page-link-overlay")?.remove();
}
document.addEventListener("pointerdown", (e) => {
  if (e.target.closest?.(".page-link-overlay")) return;
  removeLinkOverlay();
  if (!(e.button === 2 || (e.button === 0 && e.ctrlKey && /Mac/.test(navigator.platform)))) return;
  const el = pageLinkTarget(e.target);
  if (!el) return;
  const r = el.getBoundingClientRect();
  const link = document.createElement("a");
  link.className = "page-link-overlay";
  link.href = pageLink(el);
  link.tabIndex = -1;
  link.setAttribute("aria-hidden", "true");
  link.textContent = el.textContent.trim().slice(0, 80);
  Object.assign(link.style, { left: r.left + "px", top: r.top + "px", width: r.width + "px", height: r.height + "px" });
  // A plain click on the overlay still does what clicking the item does.
  link.addEventListener("click", (ev) => {
    if (ev.metaKey || ev.ctrlKey) return;
    ev.preventDefault();
    removeLinkOverlay();
    el.click();
  });
  link.addEventListener("pointerleave", () => setTimeout(removeLinkOverlay, 300));
  document.body.append(link);
}, true);
addEventListener("scroll", removeLinkOverlay, true);
// Fallback when Chrome's link menu isn't shown: a small menu of our own.
function closeLinkMenu() {
  document.querySelector(".page-link-menu")?.remove();
}
document.addEventListener("contextmenu", (e) => {
  closeLinkMenu();
  const el = pageLinkTarget(e.target);
  if (!el) return;
  e.preventDefault();
  const url = pageLink(el);
  const menu = document.createElement("div");
  menu.className = "page-link-menu";
  menu.setAttribute("role", "menu");
  menu.innerHTML =
    '<button type="button" role="menuitem" data-link-menu="open">Open in new tab</button>' +
    '<button type="button" role="menuitem" data-link-menu="copy">Copy link</button>';
  menu.style.left = Math.min(e.clientX, innerWidth - 190) + "px";
  menu.style.top = Math.min(e.clientY, innerHeight - 90) + "px";
  menu.addEventListener("click", async (ev) => {
    const which = ev.target.closest("[data-link-menu]")?.dataset.linkMenu;
    ev.stopPropagation();
    closeLinkMenu();
    if (which === "open") window.open(url, "_blank", "noopener");
    if (which === "copy") {
      await navigator.clipboard?.writeText(url).catch(() => {});
      toast("Link copied");
    }
  });
  document.body.append(menu);
  menu.querySelector("button").focus();
});
document.addEventListener("pointerdown", (e) => { if (!e.target.closest?.(".page-link-menu")) closeLinkMenu(); }, true);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeLinkMenu(); }, true);
addEventListener("blur", closeLinkMenu);
addEventListener("scroll", closeLinkMenu, true);
function syncQueueCount() {
  const count = (state.data?.portfolio?.queue || []).filter(
    (q) => q.needs_attention && q.status !== "decided",
  ).length;
  $$("[data-queue-count]").forEach((el) => {
    el.textContent = count;
    if (count > 0) delete el.dataset.zero;
    else el.dataset.zero = "1";
    el.setAttribute("tabindex", "0");
    el.dataset.badgeTitle = "Daily review queue";
    el.dataset.badgeBody = `${count} holding${count === 1 ? "" : "s"} need attention in your Daily Review on Today (separate from portfolio Findings).`;
  });
  const homeRailBtn = document.querySelector('#activityBar [data-view="home"]');
  if (homeRailBtn) homeRailBtn.dataset.tip = count > 0 ? `Home · ${count} due` : "Home";
}
function renderFiles(options) {
  filesUI.render(options);
}
// Deferred findings must not replace an in-progress classification or case edit.
document.addEventListener('input', event => {
  const form=event.target.closest('#findingClassifications,#caseTitle,#caseNotes,#caseComment,#caseCreate');
  if(form)form.dataset.dirty='true';
});
function updateFindingsView() {
  activityBar?.syncCounts();
  const slot = document.querySelector('[data-home-findings]');
  if (slot && !slot.contains(document.activeElement)) slot.innerHTML = findingsUI.card();
  syncTitle();
  if (['findings', 'cases', 'case'].includes(state.view) &&
      !document.querySelector('#mainContent form[data-dirty="true"]') &&
      !document.querySelector('#caseMetadataStatus[data-state], #caseTitle:not([hidden]), #caseNotes:not([hidden]), [data-comment-edit-form]') &&
      !document.activeElement?.matches('input,textarea,select,[contenteditable="true"]')) renderView();
}
function navigate(view, ticker = "", tab, reviewPath = "", briefSearch = null) {
  state.navSeq = (state.navSeq || 0) + 1;
  state.briefSearch = briefSearch;
  clearTimeout(state._tickerJobTimer);
  if (view === "ticker" && state.data) reading.prepare(ticker);
  if (view === "research")
    tab = state.researchMode = [
      "sources",
      "reviews",
      "briefs",
      "digests",
      "investigations",
      "following",
      "claims",
    ].includes(tab)
      ? tab
      : state.researchMode || "sources";
  else if (view === "journal")
    tab = state.journalMode = ["entries", "scorecard"].includes(tab) ? tab : state.journalMode || "entries";
  else if (view === "case") { state.caseId = tab || state.caseId; tab = ""; }
  else if (view === "import-history") tab=tab||"all";
  else if (view === "home")
    tab = state.homeTab = ["today", "news", "todo"].includes(tab === "inbox" ? (tab = "todo") : tab) ? tab : state.homeTab || "today";
  else tab = view === "ticker" ? tab || "brief" : "";
  if (state.view === "pdf" && view !== "pdf") state.selection = null;
  const openedTicker = view === "ticker" && ticker && ticker !== state.ticker ? ticker : "";
  state.view = view;
  state.ticker = view === "ticker" ? ticker : "";
  state.tab = tab;
  state.reviewPath = reviewPath;
  router.write({ view, ticker, tab, review: reviewPath || undefined,
    ...(view === 'portfolio' ? portfolioRoute() : {}),
    ...(view === 'case' ? {case: state.findings?.cases?.find(c=>c.id===state.caseId)?.number || state.caseId} : {}),
    ...(['findings','cases'].includes(view) ? {finding: view==='findings' ? state.findingId || '' : '', ...Object.fromEntries([...new URLSearchParams(location.hash.slice(1))].filter(([key])=>new URLSearchParams(location.hash.slice(1)).get('view')===view && ['q','priority','state','status','review','sort','page','accounts'].includes(key)))} : {}),
    ...(view === "research" && tab === "claims"
      ? { claimView: state.claimTab || "claims", claim: state.claimId, person: state.claimPerson } : {}) });
  $$("[data-view]").forEach((b) => {
    const active = b.dataset.view === view;
    b.classList.toggle("active", active);
    if (b.closest("#activityBar")) {
      if (active) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
  });
  document.querySelectorAll(".tree-role-section [data-findings-open], #activityBar [data-findings-open]").forEach((b) => {
    const active = view === "findings";
    b.classList.toggle("active", active);
    if (b.closest("#activityBar")) {
      if (active) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
  });
  document.querySelectorAll(".tree-role-section [data-cases-open], #activityBar [data-cases-open]").forEach((b) => {
    const active = view === "cases" || view === "case";
    b.classList.toggle("active", active);
    if (b.closest("#activityBar")) {
      if (active) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
  });
  $("#appShell").classList.remove("sidebar-open");
  renderView();
  renderContexts();
  $(".main-area").scrollTop = 0;
  if (openedTicker) revealTickerFolder(openedTicker);
  if (view !== "case") agentUI?.setCase(null);
  casesUI?.syncThread?.();
  if (findingsUI && ['home', 'findings', 'cases', 'case'].includes(view)) {
    const navSeq = state.navSeq;
    findingsUI.load().then(() => {
      if (state.navSeq === navSeq) updateFindingsView();
    }).catch(showError);
  }
}
// Opening a ticker opens its Files folder too (only on arrival, so a folder you close stays closed).
function revealTickerFolder(symbol) {
  (state.expandedFileGroups ??= new Map()).set("section:holdings", true);
  const section = document.querySelector('#fileTree details[data-tree-key="section:holdings"]');
  if (section) section.open = true;
  const key = "company:" + String(symbol).toUpperCase();
  state.expandedFileGroups.set(key, true);
  const folder = [...document.querySelectorAll("#fileTree details[data-tree-key]")].find((d) => d.dataset.treeKey === key);
  if (!folder) return;
  folder.open = true;
  const tree = $("#fileTree");
  const top = folder.getBoundingClientRect().top - tree.getBoundingClientRect().top;
  if (top < 0 || top > tree.clientHeight - 40) tree.scrollTop += top - 8;
}
function renderView() {
  if (!state.data) return;
  rememberBriefPosition();
  if (state.view !== "ticker" || state.tab !== "chart") charts.stop();
  if (state.view !== 'ticker') tickerQuotes.stop();
  const content = $("#mainContent");
  if (state.view === "home") {
    content.innerHTML = views.home({
      inbox: inboxBanner({ data: state.data, esc, button }),
      evidence: evidencePanel({ data: state.data, esc, button, money, compact: true }),
      weekly: weeklyPanel({ data: state.data, esc, button, embedded: true }),
      overview: sessionUI.card(true),
      recent: jobActivity(),
      findings: findingsUI?.card() || "",
    });
    sessionUI.mount();
    marketOutlookUI.mount();
  } else if (state.view === 'findings') findingsUI?.render();
  else if (state.view === 'case') casesUI?.render();
  else if (state.view === 'cases') casesUI?.list();
  else if (state.view === "portfolio")
    content.innerHTML = portfolioView();
  else if (state.view === "settings") {
    content.innerHTML = `<div class="hv-history-header"><div><button type="button" class="text-button" data-view="home">← Back to Today</button><h1>Settings</h1><p class="help">Workspace preferences, goals, accounts, and appearance.</p></div></div><section class="card"><button type="button" class="primary-pill" data-action="settings">Open Settings</button></section>`;
    settingsModal.open("general");
  }
  else if (state.view === "import-history") mountImportHistory({state,api,esc,navigate,root:content}).catch(showError);
  else if (state.view === "news")
    mountNewsPage(content, { state, api, esc, button, toast, showError, modal }).catch(showError);
  else if (state.view === "research") {
    content.innerHTML = researchView();
    if (state.researchMode === "claims") claimUI.mount().catch(showError);
  } else if (state.view === "journal") {
    content.innerHTML = journalView();
    const target = $("#scorecardPanel");
    if (target) renderScorecard(target, { api, esc, percent }).catch(showError);
  } else if (state.view === "ticker") {
    content.innerHTML = tickerView();
    tickerQuotes.start();
    loadTickerTab().catch(showError);
  } else if (state.view === "pdf") return;
}
// Files picked on a stock's page: sent one at a time (each stays well under the upload limit),
// identified by the server and filed under that stock.
async function addFilesToStock(input) {
  const ticker = input.dataset.symbol, files = [...input.files];
  input.value = "";
  if (!files.length) return;
  const label = document.querySelector(".ticker-tools [data-action=ticker-add-files]");
  label?.classList.add("is-busy");
  label?.setAttribute("aria-busy", "true");
  const added = [], same = [], held = [], skipped = [], failed = [];
  try {
    for (const file of files) {
      const bytes = new Uint8Array(await file.arrayBuffer());
      let binary = "";
      for (let i = 0; i < bytes.length; i += 32768) binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
      try {
        const r = await api("/api/research/files", { ticker, files: [{ name: file.name, data: btoa(binary) }] });
        for (const a of r.added) (a.duplicate ? same : added).push(a.label);
        held.push(...r.held);
        skipped.push(...r.skipped);
      } catch (error) {
        failed.push(`${file.name}: ${error.message}`);
      }
    }
  } finally {
    label?.classList.remove("is-busy");
    label?.removeAttribute("aria-busy");
  }
  const parts = [];
  if (added.length) parts.push(`Added to ${ticker}: ${added.join("; ")}`);
  if (same.length) parts.push(`${same.length} already saved`);
  for (const h of held) parts.push(`${h.name} is about ${h.ticker}, so it was not added`);
  if (skipped.length) parts.push(`Skipped ${skipped.length} that ${skipped.length === 1 ? "is" : "are"} not a PDF or saved page`);
  parts.push(...failed);
  toast(parts.join(" · ") || "Nothing was added");
  if (added.length) await refresh();
}
document.addEventListener("change", (event) => {
  const name = event.target.name;
  if (name === "ticker-add-files") return addFilesToStock(event.target);
  if(name==="researchArea")return navigate("research","",event.target.value);
  const insiderKeys = { insiderTicker: "ticker", insiderDays: "days", insiderBig: "big", insiderUnplanned: "unplanned" };
  if (insiderKeys[name])
    return applyInsiderFilter(state, esc, insiderKeys[name], event.target.type === "checkbox" ? event.target.checked : event.target.value);
  if (name === "research-pdf") {
    state.selectedReports = [...document.querySelectorAll("input[name=research-pdf]:checked")].map(
      (x) => x.value,
    );
    return;
  }
  const filters = {
    journalTicker: "ticker",
    journalAction: "action",
    journalFrom: "from",
    journalTo: "to",
    journalSort: "sort",
  };
  if (filters[name]) {
    state.journalFilter = {
      ...state.journalFilter,
      [filters[name]]: event.target.value,
    };
    renderView();
  }
  if (name === "holdingsSort" || name === "holdingsDirection" || name === "watchSort") {
    state[name] = event.target.value;
    if (name !== "watchSort") syncPortfolioRoute(true);
    renderView();
  }
  if (event.target.matches?.('.review-batch-menu input[name="reviewBatchTicker"]')) {
    const menu = event.target.closest(".review-batch-menu");
    const count = menu?.querySelectorAll('input[name="reviewBatchTicker"]:checked').length || 0;
    const btn = menu?.querySelector('[data-action="review-batch-start"]');
    if (btn) {
      btn.disabled = count === 0;
      btn.textContent = count ? `Start ${count} AI review${count === 1 ? "" : "s"}` : "Select at least 1";
    }
  }
});
function portfolioRoute() {
  const accounts = Array.isArray(state.accountSelection)
    ? state.accountSelection.length ? state.accountSelection.join(",") : "none"
    : "";
  return {
    filter: state.portfolioFilter && state.portfolioFilter !== "all" ? state.portfolioFilter : "",
    group: state.portfolioGrouping === "accounts" ? "accounts" : "",
    sort: state.holdingsSort && state.holdingsSort !== "value" ? state.holdingsSort : "",
    dir: state.holdingsDirection === "asc" ? "asc" : "",
    basis: state.weightBasis === "stocks" ? "stocks" : "",
    accounts,
  };
}
function syncPortfolioRoute(replace = true) {
  if (state.view === "portfolio") router.write({ view: "portfolio", ...portfolioRoute() }, replace);
}
function showError(e) {
  const message = esc(e.message || e);
  $("#notice").innerHTML =
    `<div class="error-banner" role="alert"><span class="error-banner-text">${message}</span>` +
    `<button type="button" class="icon-btn error-dismiss" data-action="dismiss-notice" aria-label="Dismiss error" title="Dismiss">×</button></div>`;
}
function journalView(...args) {
  return setupJournalUIInstance.journalView(...args);
}
function journalCard(...args) {
  return setupJournalUIInstance.journalCard(...args);
}
function journalDialog(...args) {
  return setupJournalUIInstance.journalDialog(...args);
}
function voidDialog(...args) {
  return setupJournalUIInstance.voidDialog(...args);
}
function fillDialog(...args) {
  return setupJournalUIInstance.fillDialog(...args);
}
function manualImportDialog(...args) {
  return setupDataDialogsInstance.manualImportDialog(...args);
}
function uploadDialog(...args) {
  return setupDataDialogsInstance.uploadDialog(...args);
}
function uploadWebDialog(...args) {
  return setupDataDialogsInstance.uploadWebDialog(...args);
}
function watchDialog(...args) {
  return setupDataDialogsInstance.watchDialog(...args);
}
function pretradeDialog(...args) {
  return setupDataDialogsInstance.pretradeDialog(...args);
}
function openPdf(...args) {
  return setupPdfViewerInstance.openPdf(...args);
}
function changePdfPage(...args) {
  return setupPdfViewerInstance.changePdfPage(...args);
}
function drawPdf(...args) {
  return setupPdfViewerInstance.drawPdf(...args);
}
function searchPdf(...args) {
  return setupPdfViewerInstance.searchPdf(...args);
}
function jobActivity(...args) {
  return setupJobsUIInstance.jobActivity(...args);
}
function openJob(...args) {
  return setupJobsUIInstance.openJob(...args);
}
function showJob(...args) {
  return setupJobsUIInstance.showJob(...args);
}
function pollJob(...args) {
  return setupJobsUIInstance.pollJob(...args);
}
function loadTickerTab(...args) {
  return setupTickerViewInstance.loadTickerTab(...args);
}
function home() {
  return views.home();
}
function accountCards(p) {
  return (
    `<div class="card"><h2>Account coverage</h2><div` +
    ` class="table-wrap"><table><thead><tr><th>Account</th><th>Type</th><th>Positions as` +
    ` of</th><th>Transactions</th><th>Lots as of</th></tr></thead><tbody>` +
    "".concat(
      p.snapshot.accounts
        .map(
          (a) =>
            `<tr><td>` +
            "".concat(esc(a.broker + " · " + (a.nickname || a.registration || a.account))) +
            `</td><td>` +
            "".concat(esc(a.account_type)) +
            `</td><td>` +
            "".concat(esc(a.as_of)) +
            `</td><td>` +
            "".concat(
              esc(
                a.transactions_from && a.transactions_through
                  ? a.transactions_from + " → " + a.transactions_through
                  : "Not imported",
              ),
            ) +
            `</td><td>` +
            "".concat(esc(a.lots_as_of || "Not imported")) +
            `</td></tr>`,
        )
        .join(""),
    ) +
    `</tbody></table></div></div>`
  );
}
function holdingsTable(holdings) {
  return (
    `<div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Placement</th><th` +
    ` class="num">Shares</th><th class="num">Value</th><th class="num">% total</th><th class="num">%` +
    ` stocks</th><th class="num">Unrealized gain</th></tr></thead><tbody>` +
    "".concat(
      holdings
        .map(
          (h) =>
            `<tr><td><button class="ticker-link" data-ticker="` +
            "".concat(h.ticker) +
            `">` +
            "".concat(h.ticker) +
            `</button><small class="muted"> ` +
            "".concat(esc(h.asset_type)) +
            `</small></td><td>` +
            "".concat([...new Set(h.accounts.map((a) => a.account_type))].join(" + ")) +
            `</td><td class="num">` +
            "".concat(h.shares.toLocaleString()) +
            `</td><td class="num">` +
            "".concat(h.value_complete ? money(h.value) : "Unknown") +
            `</td><td class="num">` +
            "".concat(percent(h.weight_total)) +
            `</td><td class="num">` +
            "".concat(h.asset_type === "stock" ? percent(h.weight_stocks) : "—") +
            `</td><td class="num">` +
            "".concat(money(h.gain)) +
            `</td></tr>`,
        )
        .join(""),
    ) +
    `</tbody></table></div>`
  );
}
function portfolioView() {
  return views.portfolio();
}
function washView(ticker = "") {
  const w = state.data.portfolio.wash_sales;
  return (
    `<div class="card"><h2>Wash-sale checks</h2><p class="help">` +
    `${esc(w.scope)}` +
    `</p>` +
    `${
      w.missing_accounts.length
        ? `<div class="callout">Transaction history missing: ${esc(w.missing_accounts.join(", "))}</div>`
        : ""
    }` +
    `${
      w.unknown_loss_sales
        ? `<div class="callout">${w.unknown_loss_sales} sale(s) lack realized gain/loss data.</div>`
        : ""
    }` +
    "".concat(
      w.unresolved_realized_symbols
        ? `<div class="callout">` +
            "".concat(w.unresolved_realized_symbols) +
            ` historical realized lots have no sourced ticker mapping. Exact-ticker checks are unavailable` +
            ` for those securities.</div>`
        : "",
    ) +
    "".concat(
      w.checks
        .filter((c) => !ticker || c.ticker === ticker)
        .map(
          (c) =>
            `<div class="triage-row"><div><strong>` +
            "".concat(esc(c.ticker)) +
            ` · ` +
            "".concat(esc(c.status)) +
            `</strong><small>Sale ` +
            "".concat(c.sale.date) +
            ` · ` +
            "".concat(c.open ? "Window open until" : "Window ended") +
            ` ` +
            "".concat(c.through) +
            ` · ` +
            "".concat(c.coverage_complete ? "Imported coverage complete" : "Partial imported coverage") +
            "".concat(c.same_lot?.length ? ` · Sold from the ${esc(c.same_lot[0].date)} purchase or vest itself` : "") +
            `</small></div><span>` +
            "".concat(c.matches.length) +
            ` replacement buys/DRIPs</span></div>`,
        )
        .join("") || '<p class="muted">No loss sales identified in the available history.</p>',
    ) +
    `</div>`
  );
}
function researchView() {
  return researchLibrary({ state, esc, button });
}
function tickerView() {
  return views.tickerHeader();
}
async function workflowForm(kind, ticker = "", options = {}) {
  try {
    if (kind !== 'group') {
      // Source choices need the current index, not an earlier startup snapshot.
      const data = await api('/api/state/section?name=research');
      state.data.research = data.research;
    }
    return workflows.open(kind, ticker, options);
  } catch (error) { showError(error); }
}
function importDialog() {
  importUI.open();
}
async function openFile(path, searchPassage = null) {
  const sequence = (state.navSeq = (state.navSeq || 0) + 1);
  state.briefSearch = null;
  clearTimeout(state._tickerJobTimer);
  state.file = path;
  const savedPage = state.data.web_sources?.find((source) => source.archive === path);
  if (savedPage) {
    state.view = "file";
    charts.stop();
    router.write({ view: "file", path });
    $(".main-area").scrollTop = 0;
    $("#mainContent").innerHTML = `<iframe title="Saved page viewer" src="/api/research/original?path=${encodeURIComponent(path)}" style="display:block;width:100%;height:calc(100dvh - 150px);min-height:480px;border:0" referrerpolicy="no-referrer"></iframe>`;
    return;
  }
  if (path.endsWith(".pdf")) return openPdf(path, 1);
  if (path.startsWith("briefs/"))
    return navigate("ticker", path.split("/").pop().replace(".md", ""), "brief", "",
      searchPassage ? { path, passage: searchPassage } : null);
  if (path.startsWith("prices/") && !path.endsWith("-source.csv"))
    return navigate("ticker", path.split("/").pop().replace(".csv", ""), "chart");
  if (path === "journal/decisions.csv" || path === "journal/events.csv") return navigate("journal");
  const data = await api("/api/file?path=" + encodeURIComponent(path));
  if (sequence !== state.navSeq) return;
  state.view = "file";
  charts.stop();
  router.write({ view: "file", path });
  $(".main-area").scrollTop = 0;
  const savedReview=state.data.reviews.find(r=>r.kind==="review" && r.path===path) ||
    (data.metadata?.kind === 'review' ? {...data.metadata, path} : null);
  if(savedReview){
    $("#mainContent").innerHTML=reviewView({review:{...savedReview,body:data.content},ticker:savedReview.ticker,
      markdown: (text) => markdown(text, searchPassage),esc,button,sources:state.data.web_sources});
    const reader = $("#mainContent .review-view");
    registerPassageReader(reader, {
      path, hash: data.source_hash || data.hash, ticker: savedReview.ticker,
      label: savedReview.ticker ? `${savedReview.ticker} review` : path.split("/").pop(),
    });
    $("#mainContent").insertAdjacentHTML("beforeend",'<details class="technical-file-details"><summary>Technical file details</summary><p>File checksum, used to detect changes to this version.</p><code>'+esc(data.hash)+'</code></details>');
    if (searchPassage) bindSearchPassages(reader);
    return;
  }
  $("#mainContent").innerHTML =
    freshnessNotice(
      state.data.files.find((f) => f.path === path),
      { esc, button },
    ) +
    (`<div class="card document-reading"><div class="card-header"><h2 title="` +
      `${esc(path)}` +
      `">` +
      `${esc(state.data.files.find((f) => f.path === path)?.title || path)}` +
      `</h2>` +
      `${button(reading.focusLabel(), "focus")}` +
      `${path.endsWith(".md") && /^(reviews|digests|investigations)\//.test(path) ? button("Continue in chat →","chat-artifact",`data-path="${esc(path)}"`) : ""}` +
      `${data.editable ? button("Edit", "edit", `data-path="${esc(path)}"`) : ""}` +
      `</div>` +
      `${
        path.endsWith(".md")
          ? `<div class="markdown reading-sheet">${markdown(data.content, searchPassage)}</div>`
          : `<pre style="overflow:auto">${esc(data.content)}</pre>`
      }` +
      `<details class="technical-file-details"><summary>Technical file details</summary><p>File checksum, used to detect changes to this version.</p>` +
      `${data.hash}` +
      `</details></div>`);
  if (searchPassage) bindSearchPassages($("#mainContent .document-reading"));
  if (data.metadata?.kind === "sec_filing") {
    registerPassageReader($("#mainContent .reading-sheet"), {
      path, hash: data.source_hash || data.hash, ticker: data.metadata.ticker, label: path.split("/").pop(),
    });
  }
}
// Opens a file in a window over the current page (the Files tab stays where it was).
async function previewFile(path) {
  const file = state.data.files.find((f) => f.path === path);
  const title = file?.title?.replace(/ · Extracted text.*$/, "") || path.split("/").pop();
  const full = `<button type="button" class="pill-btn" data-file="${esc(path)}">Open full page</button>`;
  if (path.toLowerCase().endsWith(".pdf")) {
    modal(title, `<div class="file-preview"><iframe title="${esc(title)}" src="/api/file?path=${encodeURIComponent(path)}"></iframe><div class="button-row">${full}</div></div>`);
    return;
  }
  const data = await api("/api/file?path=" + encodeURIComponent(path));
  const original = file?.capture_archive
    ? `<a class="pill-btn" href="/api/research/original?path=${encodeURIComponent(file.capture_archive)}" target="_blank" rel="noopener">Open saved page ↗</a>`
    : "";
  const body = modal(title, `<div class="file-preview">` +
    (path.endsWith(".md") ? `<div class="markdown reading-sheet">${markdown(data.content)}</div>` : `<pre style="overflow:auto">${esc(data.content)}</pre>`) +
    `<div class="button-row">${original}${full}</div></div>`);
  if (path.startsWith("briefs/") || ["review", "sec_filing"].includes(data.metadata?.kind)) {
    registerPassageReader(body.querySelector(".reading-sheet"), {
      path, hash: data.source_hash || data.hash, ticker: data.metadata?.ticker || file?.ticker, label: title,
    });
  }
}
async function editFile(path) {
  const data = await api("/api/file?path=" + encodeURIComponent(path));
  if (!data.editable)
    throw Error("This file is preserved as original evidence. Duplicate it as a note to edit it.");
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
document.addEventListener('holdview-command',(e)=>{const {key,type}=e.detail;if(type==='view')return navigate(key);if(key==='add-claim')return claimUI.addDialog();if(key==='agents'){workspaceChrome.openAgents();return;}if(key==='import')return importDialog();});
function searchDialog() {
  researchTools.search();
}
function attach(a) {
  if (!state.attachments.some((x) => JSON.stringify(x) === JSON.stringify(a)))
    state.attachments.push({ ...a });
  $("#appShell").classList.remove("dock-closed");
  renderContexts();
  toast("Evidence attached; nothing has been sent yet");
}
async function askAboutPassage({ root, dialog, source, text }) {
  if ([...text].length > 8000) {
    toast("Select up to 8,000 characters to ask about a passage");
    return;
  }
  try {
    let hash = source.hash;
    if (!hash) {
      // Ticker reviews can be rendered from the saved review list before the file is opened.
      const file = await api("/api/file?path=" + encodeURIComponent(source.path));
      const body = file.content.startsWith("---\n") ? file.content.split("---\n").slice(2).join("---\n") : file.content;
      if (source.body?.trim() !== body.trim()) throw Error("This review changed. Reopen it to attach the current passage.");
      hash = file.source_hash || file.hash;
    }
    if (!root.isConnected || (dialog && !dialog.open)) return;
    dialog?.close();
    $("#appShell").classList.remove("dock-closed");
    const focus = source.ticker ? `my ${source.ticker} thesis` : "my investment thesis";
    agentUI.compose(`How does this passage from the attached source affect ${focus}?`, {
      ticker: source.ticker, preserveDraft: true,
    });
    attach({ path: source.path, hash, label: source.label, selection: text });
  } catch (error) {
    toast(error.message);
  }
}
async function askNewsItem(button, { isMacro = false, symbol = "", mode = "ask" } = {}) {
  const targetTicker = isMacro ? "" : (symbol || state.ticker);
  const title = button.dataset.title || (isMacro ? "this macro headline" : "this article");
  const src = button.dataset.source || "";
  const dt = button.dataset.date || "";
  const url = button.dataset.url || "";
  const topic = button.dataset.topic || "macro";
  const articleId = button.dataset.articleId || "";
  let articlePath = button.dataset.articlePath || "";
  let articleHash = button.dataset.articleHash || "";

  if (!articlePath && articleId && button.dataset.gated !== "1") {
    button.disabled = true;
    try {
      const res = await api(`/api/news/reader?id=${encodeURIComponent(articleId)}`);
      if (res?.ok && !res.gated && res.path) {
        articlePath = res.path;
        articleHash = res.hash || "";
      }
    } catch {
      // Fall back to headline and URL if no local reader copy is available.
    } finally {
      button.disabled = false;
    }
  }

  document.querySelector("#appShell")?.classList.remove("dock-closed");
  const sourceDate = [src, dt].filter(Boolean).join(", ");
  const holdingRef = targetTicker ? `my ${targetTicker} position or brief` : "my current holdings";
  const articleLabel = targetTicker ? `${targetTicker} article` : "article";
  const inParens = `("${title}"${sourceDate ? ` — ${sourceDate}` : ""})`;
  const headlineBlock = `"${title}"${sourceDate ? ` (${sourceDate})` : ""}${url ? `\n\n${url}` : ""}`;
  let prompt;
  if (mode === "summarize") {
    if (articlePath) {
      prompt = isMacro
        ? `Summarize the local copy of this ${topic} article at \`${articlePath}\` ${inParens} in plain English — read the local file instead of fetching the web page:\n\n- In 2–3 sentences, what is actually new or substantive (separate reported facts from opinion/commentary)?\n- Up to 3 specific numbers, dates, or facts from the article that matter.\n- One line on whether anything here affects my portfolio or risks, or if it's routine noise.`
        : `Summarize the local copy of this ${articleLabel} at \`${articlePath}\` ${inParens} in plain English — read the local file instead of fetching the web page:\n\n- In 2–3 sentences, what is actually new or substantive (separate reported facts from opinion/commentary)?\n- Up to 3 specific numbers, dates, or facts from the article that matter.\n- One line on whether anything here affects ${holdingRef}, or if it's routine noise.`;
    } else {
      toast("No local copy available; drafted a headline summary prompt instead");
      prompt = isMacro
        ? `Summarize what this ${topic} headline means for my current holdings and risks, and note what can't be verified without the full article:\n\n${headlineBlock}`
        : `Summarize what this ${targetTicker ? `${targetTicker} ` : ""}headline means for ${holdingRef}, and note what can't be verified without the full article:\n\n${headlineBlock}`;
    }
  } else if (articlePath) {
    prompt = isMacro
      ? `Using the local copy at \`${articlePath}\` ${inParens} instead of fetching the web page, what—if anything—in this ${topic} article actually matters for my current holdings and risks? Separate concrete facts from commentary, and say plainly if it's routine noise.`
      : `Using the local copy at \`${articlePath}\` ${inParens} instead of fetching the web page, what—if anything—in this article actually matters for ${holdingRef}? Separate concrete facts from commentary, and say plainly if it's routine noise.`;
  } else {
    prompt = isMacro
      ? `What—if anything—does this ${topic} headline mean for my current holdings and risks? Note what can't be verified without the full article.\n\n${headlineBlock}`
      : `What—if anything—does this ${targetTicker ? `${targetTicker} ` : ""}headline mean for ${holdingRef}? Note what can't be verified without the full article.\n\n${headlineBlock}`;
  }

  agentUI.compose(
    prompt,
    targetTicker && targetTicker !== "MACRO" ? { ticker: targetTicker } : undefined,
  );
  if (articlePath) {
    if (!state.attachments.some((x) => x.path === articlePath)) {
      state.attachments.push({ path: articlePath, ...(articleHash ? { hash: articleHash } : {}), label: title });
    }
    renderContexts();
  }
}
function renderContexts() {
  if (!state.data) return;
  const chartActive =
    state.chartContext &&
    ((state.view === "ticker" && state.tab === "chart") ||
      (state.chartPinned && state.chartContext.ticker === state.ticker));
    const activeTicker = state.view === "ticker" ? state.ticker : (state.ticker || agentUI?.currentTicker?.() || "");
    $("#agentContexts").innerHTML =
    (state.discussionOrigin ? `<button type="button" class="ctx-chip on" data-agent-action="inspect-context">${esc(state.discussionOrigin.label || "Saved research")} · inspect ⓘ</button>` :
    (activeTicker?`<button type="button" class="ctx-chip on" data-agent-action="inspect-context">${esc(activeTicker)} ⓘ</button>`:"")+
    (chartActive?`<button type="button" class="ctx-chip on" data-agent-action="inspect-context">Chart · ${esc(state.chartContext.interval)} ⓘ</button>${state.chartPinned ? `<button type="button" class="ctx-chip" data-action="unpin-chart" title="Unpin chart">Unpin chart ×</button>` : ""}`:"")) +
    "".concat(
      state.attachments
        .map((a, i) => ({ a, i }))
        .filter(({ a }) => !a.viaMention)
        .map(({ a, i }) => {
          const quote = typeof a.selection === "string" && !a.page ? a.selection.replace(/\s+/g, " ") : "";
          const excerpt = quote.length > 120 ? quote.slice(0, 120) + "…" : quote;
          const title = a.path + (a.page ? " · PDF page " + a.page : "") +
            (a.selection ? " · selected passage" : "") + (quote ? "\n\n" + a.selection : "");
          return `<button type="button" class="ctx-chip on${quote ? " has-passage" : ""}" data-remove-context="${i}" title="${esc(title)}">
            <span>${esc(a.label || a.path.split("/").pop())}${a.page ? " p." + esc(a.page) : ""}${a.selection ? " · quote" : ""} ×</span>
            ${excerpt ? `<small>“${esc(excerpt)}”</small>` : ""}
          </button>`;
        })
        .join(""),
    );
  agentUI.refreshContext();

  if (state.attachments.some((a) => a.kind === "signal")) {
    $("#agentContexts").insertAdjacentHTML(
      "beforeend",
      `<span class="signal-prompts">${[
        "Do you agree with this signal?",
        "What would change it?",
        "Is the trend consistent with the news and reports?",
        "Compare 1H vs 1D.",
      ]
        .map((q) => `<button class="pill-btn" data-signal-prompt="${esc(q)}">${esc(q)}</button>`)
        .join("")}</span>`,
    );
  }
}
function attachDialog() {
  modal(
    "Attach evidence to the next question",
    `<p class="help">Choose exactly which file to include. For a page or passage, open its PDF first.</p>${state.data.files
      .filter((f) => ["md", "pdf", "csv"].includes(f.type) && !f.path.includes("evidence-"))
      .map((f) => `<button class="triage-row" data-attach-file="${esc(f.path)}">${esc(f.path)} +</button>`)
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
      ...(!state.data?.remote?.phone && !location.hostname.endsWith(".ts.net")
        ? [["Connect phone (QR code)", "connect-phone"]]
        : []),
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
    if (t.dataset.copyOrder) {
      await navigator.clipboard?.writeText(t.dataset.copyOrder).catch(() => {});
      toast("Order details copied: " + t.dataset.copyOrder);
      return;
    }
    if (t.dataset.reviewPath)
      return navigate("ticker", t.dataset.reviewTicker, "review", t.dataset.reviewPath);
    if (t.dataset.chartTicker) return openTickerChart(t.dataset.chartTicker);
    // The account picker's rename link opens setup on its Rename accounts section.
    if (t.dataset.openRename) state.openRename = true;
    if (t.dataset.accountScope) {
      chooseScope(state, t.dataset.accountScope);
      syncPortfolioRoute(true);
      return renderView();
    }
    if (t.dataset.accountList !== undefined) {
      toggleAccountList(state);
      return renderView();
    }
    if (t.dataset.holdingFilter) {
      if (["IRA", "taxable"].includes(t.dataset.holdingFilter)) {
        chooseScope(state, t.dataset.holdingFilter);
        state.portfolioFilter = "all";
      } else state.portfolioFilter = t.dataset.holdingFilter;
      syncPortfolioRoute(true);
      return renderView();
    }
    if (t.dataset.portfolioGrouping) {
      state.portfolioGrouping = t.dataset.portfolioGrouping;
      syncPortfolioRoute(true);
      return renderView();
    }
    if (t.dataset.balanceCategory) {
      state.portfolioFilter = t.dataset.balanceCategory;
      return navigate("portfolio");
    }
    if (t.dataset.weightBasis) {
      state.weightBasis = t.dataset.weightBasis;
      syncPortfolioRoute(true);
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
    if (t.dataset.settingsPanel) return inboxUI.action("inbox-settings", t);
    if (t.dataset.previewFile) return await previewFile(t.dataset.previewFile);
    if (t.dataset.file) {
      $("#modal").close();
      return await openFile(t.dataset.file);
    }
    if (t.dataset.ticker) {
      return navigate("ticker", t.dataset.ticker, t.dataset.tab || undefined);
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
        if (!path.toLowerCase().endsWith(".pdf")) return await openFile(decodeURIComponent(path));
        const params = new URLSearchParams(hash);
        const paragraph = e.target.closest("p, li, td")?.cloneNode(true);
        paragraph?.querySelectorAll("a, button").forEach((node) => node.remove());
        return await openPdf(path, Number(params.get("page") || 1), {
          quote: params.get("quote") || "",
          clip: params.get("clip") || "",
          context: paragraph?.textContent.replace(/\s+/g, " ").trim().slice(0, 400) || "",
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
    if (a === "app-back") return history.back();
    if (a === "app-reload") return location.reload();
    if (a === "dismiss-notice") {
      $("#notice").innerHTML = "";
      return;
    }
    if (a === "market-outlook-ask") return await marketOutlookUI.ask();
    // Any action closes the stock page's ⋯ menu, including the shortcuts that sit beside it.
    if (t.closest(".ticker-actions")) document.querySelectorAll(".ticker-more[open]").forEach((menu) => (menu.open = false));
    if(a==="show-original"){
      const section=t.closest('.review-view').querySelector('.review-original');section.open=true;section.scrollIntoView({block:'start',behavior:'smooth'});return;
    }
    if(a==="organize-files")return organizeFiles({api,esc,modal,refresh,toast});
    if(a==="review-context") {
      const file=await api('/api/file?path='+encodeURIComponent(t.dataset.path));
      const record=state.data.reviews.find(r=>r.path===t.dataset.path), call=record?.agents?.at(-1);
      return agentUI.inspectContext({inspect_saved:true,agent:call?.agent,model:call?.model,web_status:record?.web_research,discussion_origin:{path:t.dataset.path,hash:file.hash,label:state.data.files.find(f=>f.path===t.dataset.path)?.title || 'Saved review'}});
    }
    if(a==="chat-artifact") {
      $("#modal").close();
      const path=t.dataset.path, record=state.data.reviews.find(r=>r.path===path);
      const file=await api("/api/file?path="+encodeURIComponent(path));
      const call=(record?.agents || []).find(c=>c.role===t.dataset.role) || record?.agents?.at(-1);
      return agentUI.discuss({origin:{path,hash:file.hash,label:state.data.files.find(f=>f.path===path)?.title || path},agent:call?.agent || state.data.portfolio.settings.default_agent || "codex",model:call?.model || "",ticker:record?.ticker || state.ticker,question:t.dataset.role?`Explain the ${t.dataset.role} view and its evidence. What are the important uncertainties?`:""});
    }
    if (a === "settings") return settingsModal.open(t.dataset.settingsTab || "general");
    if (a === "setup" && t.dataset.settingsTab) return settingsModal.open(t.dataset.settingsTab);
    if (await sessionUI.action(a, symbol)) return;
    if (await inboxUI.action(a, t)) return;
    if (remoteUI.handleAction(a)) return;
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
    if (a === "research-sources") return navigate("research", "", "sources");
    if (a === "report-details") {
      filesUI.reportDetails(state.data.files.find((f) => f.path === t.dataset.path));
      return;
    }
    if (a === "brief-undo" || a === "brief-accept") {
      await api("/api/brief/change/resolve", {
        id: t.dataset.id,
        hash: t.dataset.hash,
        action: a === "brief-undo" ? "undo" : "accept",
      });
      await refresh();
      toast(
        a === "brief-undo" ? "Previous brief restored; updated version preserved" : "Update acknowledged",
      );
      return;
    }
    if (a === "holding-prev" || a === "holding-next") return reading.step(a === "holding-next" ? 1 : -1);
    if (a === "refresh-all" || a === "daily-refresh") {
      // One refresh for the whole page: market and holding quotes (Today's top cards) alongside prices and filings.
      marketOutlookUI.refresh().catch(() => {});
      return await dailyRefresh.start();
    }
    if (a === "refresh-details") return dailyRefresh.inspect();
    if (a === "view-running-batch") {
      navigate("home", "", "today");
      requestAnimationFrame(() => document.querySelector("#weeklyPanel")?.scrollIntoView({ block: "nearest", behavior: "smooth" }));
      return;
    }
    if (a === "review-batch-start") {
      const menu = t.closest(".review-batch-menu");
      const tickers = [...(menu?.querySelectorAll('input[name="reviewBatchTicker"]:checked') || [])].map((el) => el.value);
      if (!tickers.length) return;
      if (menu) menu.open = false;
      await api("/api/reviews/batch", { tickers });
      await refresh();
      toast(`Started ${tickers.length} weekly review${tickers.length === 1 ? "" : "s"} in the background`);
      return;
    }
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
        factsTable({Type:record.kind,Created:record.created,Agents:record.agents?.map((a)=>a.agent+" · "+a.model).join("; ") || "Not recorded",Sources:record.attachments?.length ?? "Not recorded",Research:record.web_research?.used === true ? "Web research used" : "See recorded source details"},esc) + `<details><summary>Technical metadata</summary><pre>${esc(JSON.stringify({ ...record, body: undefined }, null, 2))}</pre></details>`,
      );
      return;
    }
    if (a === "evidence-use-source") {
      evidenceSources.open(t.dataset.id);
      return;
    }
    if (a === "evidence-get") {
      const row = state.data.evidence_requests.requests.find((r) => r.id === t.dataset.id);
      if (row) modal("Get the missing evidence", evidenceHelp(row, { esc, button }));
      return;
    }
    if (a === "evidence-skip") {
      await api("/api/evidence/skip", { id: t.dataset.id });
      await refresh();
      return;
    }
    if (a === "evidence-rerun") {
      t.disabled = true;
      try {
        const job = await api("/api/evidence/rerun", { id: t.dataset.id });
        showJob(job);
      } finally {
        t.disabled = false;
      }
      return;
    }
    if (a === "research-mode") {
      navigate("research", "", t.dataset.mode);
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
    } else if (a === "dock") workspaceChrome.toggleAgents();
    else if (a === "theme") {
      const theme =
        document.documentElement.dataset.theme === "graphite-dark" ? "graphite-light" : "graphite-dark";
      document.documentElement.dataset.theme = theme;
      localStorage.setItem("holdview-theme", theme);
      if (state.view === "ticker" && state.tab === "chart") renderView();
    } else if (a === "privacy") {
      $("#privacyOverlay").hidden = !$("#privacyOverlay").hidden;
      if ($("#privacyOverlay").hidden) syncTitle();
      else document.title = "Budget";
    } else if (a === "refresh" || a === "refresh-market") {
      await refreshMarket(a === "refresh-market" ? state.data.watchlist.map((w) => w.ticker) : undefined);
    } else if (a === "search") searchDialog();
    else if (a === "start") startDialog();
    else if (a === "show-job") await openJob(t.dataset.id);
    else if (a === "open-review") {
      const path = t.dataset.path;
      if (state.view === "ticker" && state.ticker === symbol && state.tab === "review" &&
          $("#tickerContent .review-view")?.dataset.reviewPath === path) {
        state.reviewPath = path;
        router.write({ view: "ticker", ticker: symbol, tab: "review", review: path });
        return;
      }
      if (state.data?.reviews?.some((r) => r.path === path)) {
        navigate("ticker", symbol, "review", path);
        return;
      }
      const seq = (state.navSeq = (state.navSeq || 0) + 1);
      await refresh(false);
      if (state.navSeq !== seq) return;
      navigate("ticker", symbol, "review", path);
    } else if (a === "close-modal") $("#modal").close();
    else if (a === "classify-assets") {
      t.disabled = true;
      toast("Looking up missing stock/fund labels…");
      try {
        const result = await api("/api/assets/classify", {});
        await refresh();
        toast(`${result.updated} categories filled · ${result.unavailable} still unclassified`);
      } finally {
        t.disabled = false;
      }
    } else if (a === "import") importDialog();
    else if (a === "upload-pdf") uploadDialog();
    else if (a === "upload-web") uploadWebDialog(symbol);
    else if (a === "research") navigate("research");
    else if (a === "policy") await editFile("AGENTS.md");
    else if (a === "new-note") filesUI.newNote();
    else if (a === "collapse-files") {
      // One button: folds every open section/folder, or unfolds every folder when all are folded.
      const folders = [...document.querySelectorAll("#fileTree details[data-tree-key]:not(.older-files)")];
      const anyOpen = folders.some((d) => d.open);
      state.expandedFileGroups ??= new Map();
      for (const d of document.querySelectorAll(anyOpen ? "#fileTree details[open]" : "#fileTree details[data-tree-key]:not(.older-files)")) {
        d.open = !anyOpen;
        if (d.dataset.treeKey) state.expandedFileGroups.set(d.dataset.treeKey, d.open);
      }
      syncTreeFoldToggle();
    }
    else if (a === "watchlist") watchDialog(t.dataset.symbol || "");
    else if (a === "remove-watch") {
      await api("/api/watchlist", { ticker: symbol, operation: "remove" });
      await refresh();
      toast(symbol + " removed from watchlist");
    } else if (a === "journal-proposal") journalDialog(symbol, state.pretradeProposal);
    else if (a === "journal") journalDialog(symbol);
    else if (a === "confirm-positions") {
      await api("/api/positions/confirm", {});
      await refresh();
      toast("Got it — positions marked current. Holdview will check again in a few days.");
    } else if (a === "quick-log") {
      document.querySelector("#modal")?.open && document.querySelector("#modal").close();
      journalDialog(symbol, null, { ...quickDecision(state.data.actions?.[symbol]), recheck: dateInput(QUICK_RECHECK_DAYS) });
    }
    else if (a === "review-decision") {
      const upcoming = state.data.calendar
        .filter((row) => row.ticker === symbol && row.status === "confirmed" && row.date >= dateInput())
        .sort((a, b) => a.date.localeCompare(b.date))[0];
      journalDialog(symbol, null, {
        review:t.dataset.sourceReview,
        invalidation: t.dataset.invalidation,
        recheck: upcoming?.date,
      });
    } else if (a === "next-session") {
      const next = state.data.portfolio.queue.find(
        (row) => row.needs_attention && row.status !== "decided" && row.ticker !== state.ticker,
      );
      navigate(next ? "ticker" : "home", next?.ticker || "");
    } else if (a === "review-debate") {
      const text = t.closest(".review-disagreement").querySelector(".markdown").innerText;
      const review = state.data.reviews.find(
        (r) => r.ticker === symbol && (t.dataset.sourceReview ? r.path===t.dataset.sourceReview : !state.reviewPath || r.path===state.reviewPath),
      );
      if (review?.evidence) attach({ path: review.evidence });
      agentUI.debate(
        `Resolve this disagreement about ` +
          `${symbol}` +
          `, using the attached saved review facts. Identify which source and date supports each disputed` +
          ` claim.\n\n` +
          `${text}`,
      );
    } else if (a === "fill") fillDialog(t.dataset.id);
    else if (a === "journal-voided") {
      state.showVoided = !state.showVoided;
      renderView();
    } else if (a === "journal-void") voidDialog(t.dataset.id);
    else if (a === "pretrade") pretradeDialog(symbol);
    else if (a === "review-proposal") {
      const review = state.data.reviews.find((r) => r.kind === "review" && r.ticker === symbol && r.proposal && (!t.dataset.sourceReview || r.path===t.dataset.sourceReview));
      if (review) pretradeDialog(symbol, review.proposal);
    } else if (a === "weekly") {
      const q = state.data.portfolio.queue.find((q) => q.needs_attention && q.status !== "decided");
      if (q) navigate("ticker", q.ticker);
      else toast("No open reviews. Choose any holding from Portfolio.");
    } else if (a === "ticker") navigate("ticker", symbol);
    else if (a === "home") navigate("home");
    else if (a === "portfolio-filter") {
      state.portfolioFilter = t.dataset.filter || "all";
      navigate("portfolio");
    } else if (a === "set-tax-pref") {
      const policy = state.data.setup?.policy || {};
      await api("/api/goals", {
        tax_preference: t.dataset.pref,
        cash_target: policy.cash_target ?? "",
        position_cap: policy.position_cap_pct ?? "",
      });
      await refresh(false);
      renderView();
      toast("Rebalancing tax preference updated");
    } else if (a === "portfolio-briefing") {
      const agent = $("#agentSelect")?.value || state.data.agents.default || "codex";
      const job = await api("/api/jobs", { kind: "portfolio_briefing", agent });
      await showJob(job);
    } else if (a === "ask-portfolio") {
      const latest = [...(state.data.reviews || [])]
        .filter((r) => r.kind === "portfolio_briefing")
        .sort((a, b) => (b.created || "").localeCompare(a.created || ""))[0];
      if (latest?.evidence) attach({ path: latest.evidence });
      $("#appShell").classList.remove("dock-closed");
      agentUI.setThreadScope?.("global");
      agentUI.compose(
        "**Review my portfolio** using my current facts sheet, goals, existing findings, and cases.\n\n- Share **at most 5** ranked observations (usually 3 or fewer)\n- Tie each one to a **specific holding, lot, account, dollar amount, or data gap**\n- Include why it matters, a concrete next step, and any missing data or assumptions\n- Skip generic finance/tax advice where you do not have my numbers",
        { clearTicker: true },
      );
    } else if (a === "pin-chart") {
      state.chartPinned = !state.chartPinned;
      t.textContent = state.chartPinned ? "Pinned to agents" : "Pin to agents";
      t.setAttribute("aria-pressed", String(state.chartPinned));
      renderContexts();
    } else if (a === "unpin-chart") {
      state.chartPinned = false;
      if (!(state.view === "ticker" && state.tab === "chart")) state.chartContext = null;
      const pinBtn = $("#pinChartAgents");
      if (pinBtn) {
        pinBtn.textContent = "Pin to agents";
        pinBtn.setAttribute("aria-pressed", "false");
      }
      renderContexts();
    } else if (a === "discuss-chart") {
      state.chartPinned = true;
      const pinBtn = $("#pinChartAgents");
      if (pinBtn) {
        pinBtn.textContent = "Pinned to agents";
        pinBtn.setAttribute("aria-pressed", "true");
      }
      renderContexts();
      agentUI.compose(
        `Analyze the pinned ${symbol || state.ticker} chart, Trend Dial, active technical indicators, and my cost basis lines against policy.`,
      );
    } else if (a === "ask-indicator") {
      const targetTicker = symbol || state.ticker;
      const ind = t.dataset.indicator || "indicator";
      state.chartPinned = true;
      if (state.chartContext && state.chartContext.ticker === targetTicker) {
        state.chartContext = {
          ...state.chartContext,
          display: { ...(state.chartContext.display || {}), focus_indicator: ind },
        };
      } else {
        state.chartContext = {
          ticker: targetTicker,
          interval: state.chartInterval || "1d",
          source: state.chartSource || "",
          periods: state.chartPeriods,
          display: { focus_indicator: ind },
        };
      }
      renderContexts();
      agentUI.compose(
        `Explain the ${ind} reading for ${targetTicker} on the attached chart relative to the trend dial and my holding.`,
      );
    } else if (a === "fast-collect-news") {
      t.disabled = true;
      toast("Fetching dated news headlines for top holdings…");
      try {
        const res = await api("/api/collect/news", { include_macro: true });
        await refresh(false);
        renderView();
        const errs = res.errors?.length || 0;
        const macroErr = res.macro?.status === "error";
        const cov = res.coverage || {};
        const covText = cov.total ? `${cov.succeeded || 0}/${cov.total} holdings checked` + (cov.deferred ? ` · ${cov.deferred} deferred` : "") : "";
        if (!res.updated && (errs || macroErr)) {
          showError(new Error(cov.deferred ? `Rate-limited (${covText}); saved news was preserved.` : "Could not refresh headlines; saved news was preserved."));
        } else if (errs || macroErr || cov.deferred) {
          toast(`Updated news (${covText || `${res.updated} holdings`}, ${res.items} articles) · some sources had errors`);
        } else {
          toast(`News updated for ${res.updated} tickers (${res.items} articles)`);
        }
      } finally {
        t.disabled = false;
      }
    } else if (a === "refresh-macro-news") {
      t.disabled = true;
      toast("Refreshing market & policy headlines…");
      try {
        const res = await api("/api/collect/news", { tickers: ["MACRO"], include_macro: true });
        await refresh(false);
        renderView();
        if (res.macro?.status === "error") {
          showError(new Error("Could not refresh market & policy headlines; saved news was preserved."));
        } else if (res.macro?.status === "partial") {
          toast(`Market & policy news updated (${res.macro?.items || 0} headlines) · one source didn’t respond`);
        } else {
          toast(`Market & policy news updated (${res.macro?.items || 0} headlines)`);
        }
      } finally {
        t.disabled = false;
      }
    } else if (a === "ask-macro-news") {
      document.querySelector("#appShell")?.classList.remove("dock-closed");
      agentUI.compose(
        "Review the latest cached Macro & Geopolitical headlines and Treasury rates in my workspace relative to my current portfolio allocation and sector weights.",
      );
    } else if (a === "ask-macro-item") {
      await askNewsItem(t, { isMacro: true });
    } else if (a === "summarize-macro-item") {
      await askNewsItem(t, { isMacro: true, mode: "summarize" });
    } else if (a === "refresh-ticker-all") {
      // One refresh for the ticker page: latest price, key numbers and headlines together.
      const targetTicker = symbol || state.ticker;
      t.disabled = true;
      toast(`Refreshing ${targetTicker}: price, key numbers and news…`);
      try {
        const [quote, news, fund] = await Promise.allSettled([
          api("/api/quotes/refresh", { ticker: targetTicker }),
          api("/api/collect/news", { tickers: [targetTicker] }),
          api("/api/collect/fundamentals", { tickers: [targetTicker], force: true }),
        ]);
        if (quote.status === "fulfilled") rememberQuote(state, targetTicker, quote.value.quote);
        await refresh(false);
        if (state.view === "ticker" && state.ticker === targetTicker) await loadTickerTab();
        const failed = [["price", quote], ["news", news], ["key numbers", fund]]
          .filter(([, r]) => r.status === "rejected" || (r.value?.errors?.length && !r.value?.updated)).map(([name]) => name);
        if (failed.length) showError(new Error(`Could not refresh ${targetTicker} ${failed.join(" and ")}; saved data was kept.`));
        else toast(`${targetTicker} updated`);
      } finally {
        t.disabled = false;
      }
    } else if (a === "refresh-ticker-news") {
      const targetTicker = symbol || state.ticker;
      t.disabled = true;
      toast(`Fetching latest headlines for ${targetTicker}…`);
      try {
        const res = await api("/api/collect/news", { tickers: [targetTicker] });
        await refresh(false);
        if (state.view === "ticker" && state.ticker === targetTicker) await loadTickerTab();
        if (res.errors?.length && !res.updated) {
          showError(new Error(`Could not refresh ${targetTicker} news; saved headlines were preserved.`));
        } else {
          toast(`${targetTicker} news updated (${res.items} articles)`);
        }
      } finally {
        t.disabled = false;
      }
    } else if (a === "refresh-ticker-fundamentals") {
      const targetTicker = symbol || state.ticker;
      t.disabled = true;
      toast(`Refreshing SEC XBRL & fundamentals for ${targetTicker}…`);
      try {
        const res = await api("/api/collect/fundamentals", { tickers: [targetTicker], force: true });
        await refresh(false);
        if (state.view === "ticker" && state.ticker === targetTicker) await loadTickerTab();
        const errs = (res.errors?.length || 0) + (res.calendar?.errors?.length || 0);
        if (!res.updated && errs) {
          showError(new Error(`Could not refresh ${targetTicker} fundamentals; saved figures were preserved.`));
        } else if (errs) {
          toast(`${targetTicker} fundamentals updated · some sources didn’t respond`);
        } else {
          toast(`${targetTicker} fundamentals updated`);
        }
      } finally {
        t.disabled = false;
      }
    } else if (a === "filing-read") {
      await openFilingReader(t, { api, modal, esc });
    } else if (a === "filing-summarize") {
      await summarizeFiling(t, {
        api,
        agentUI,
        toast,
        attachFiling: (f) => {
          if (!state.attachments.some((x) => x.path === f.path && !x.selection && !x.page)) state.attachments.push(f);
          document.querySelector("#appShell")?.classList.remove("dock-closed");
          renderContexts();
        },
      });
    } else if (a === "ask-news-item") {
      await askNewsItem(t, { symbol });
    } else if (a === "summarize-news-item") {
      await askNewsItem(t, { symbol, mode: "summarize" });
    } else if (a === "metric-info") {
      const d = t.dataset;
      const info = metricInfoHtml(
        { key: d.metric, ticker: symbol, value: d.value || "", detail: d.detail || "", yoy: d.yoy || "", reading: d.reading || "" },
        esc,
      );
      modal(info.title, info.body);
    } else if (a === "ask-fundamentals") {
      const targetTicker = symbol || state.ticker;
      document.querySelector("#appShell")?.classList.remove("dock-closed");
      agentUI.compose(
        `Review the latest SEC XBRL fundamentals, margin profile, cash/debt position, and valuation multiples cached for ${targetTicker} relative to my position size and tax lots.`,
        targetTicker && targetTicker !== "MACRO" ? { ticker: targetTicker } : undefined,
      );
    } else if (a === "research-remove-cancel") {
      const box = t.closest("details.file-remove");
      if (box) { box.open = false; box.querySelector("summary")?.focus(); }
    } else if (a === "research-remove-many") {
      const paths = JSON.parse(t.dataset.paths || "[]");
      t.disabled = true;
      const ids = [];
      try {
        for (const path of paths) ids.push((await api("/api/research/remove", { path, confirmed: true })).id);
      } finally {
        t.disabled = false;
        await refresh();
      }
      toast(`Removed ${ids.length} older version${ids.length === 1 ? "" : "s"}`, async () => {
        for (const id of ids) await api("/api/research/restore", { id });
        await refresh();
        toast(`Restored ${ids.length} file${ids.length === 1 ? "" : "s"}`);
      });
    } else if (a === "research-remove") {
      // Moves the file to the workspace's Removed folder; nothing is erased, and Undo puts it back.
      t.disabled = true;
      try {
        const removed = await api("/api/research/remove", { path: t.dataset.path, confirmed: true });
        await refresh();
        toast(removed.message, async () => {
          const back = await api("/api/research/restore", { id: removed.id });
          await refresh();
          toast(back.message);
        });
      } finally {
        t.disabled = false;
      }
    } else if (a === "ticker-add-files") {
      document.querySelector('input[name="ticker-add-files"]')?.click();
    } else if (a === "fast-collect-merrill") {
      agentUI.collectMerrill(t.dataset.symbol || "");
    } else if (a === "merrill-chat") {
      await agentUI.openMerrill();
    } else if (a === "fast-collect-merrill-stop") {
      await agentUI.stopMerrill();
    } else if (a === "merrill-browser") {
      await api("/api/collect/merrill/browser", { ticker: symbol || "" });
      toast("Opened Merrill Chrome window; complete login there before running batch");
    } else if (a === "delete-brief") {
      const current = await api(`/api/files/info?path=${encodeURIComponent(`briefs/${symbol}.md`)}`);
      modal(`Delete ${symbol} brief?`,
        `<form id="deleteBriefForm"><p>Remove the current ${esc(symbol)} brief without starting a new run?</p>` +
        `<p class="help">Your PDFs, sources and agent conversations stay saved. A copy of the brief is kept in history.</p>` +
        `<div class="button-row"><button type="button" class="pill-btn" data-action="close-modal">Cancel</button>` +
        `<button type="submit" class="primary-pill">Delete brief</button></div></form>`);
      const form = $("#deleteBriefForm");
      form.onsubmit = e => {
        e.preventDefault();
        formTask(form, async () => {
          const deleted = await api("/api/brief/delete", { ticker: symbol, hash: current.hash });
          $("#modal").close();
          await refresh();
          if (state.view === "ticker" && state.ticker === symbol) navigate("ticker", symbol, "brief");
          toast(`${symbol} brief deleted`, async () => {
            await api("/api/brief/restore", { id: deleted.id });
            await refresh();
          });
        });
      };
    }
    else if (a === "fresh-brief") {
      const current = await api(`/api/file?path=${encodeURIComponent(`briefs/${symbol}.md`)}`);
      workflowForm("brief", symbol, { fresh: true, expectedBriefHash: current.hash });
    }
    else if (["brief", "review", "digest", "investigation", "group", "signal", "transcript"].includes(a))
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
        tab: "brief",
      };
      navigate(back.view, back.ticker, back.tab, back.reviewPath || "");
    } else if (a === "pdf-clear-citation") {
      state.pdfCitation = null;
      $("#pdfQuoteOverlay").replaceChildren();
      $("#pdfCitationNotice").hidden = true;
      router.write({ view: "pdf", path: state.pdfInfo.path, page: state.page }, true);
    } else if (a === "focus") {
      reading.toggleFocus();
    } else if (a === "pdf-attach-page")
      attach({
        path: state.pdfInfo.path,
        hash: state.pdfInfo.hash,
        page: state.page,
      });
    else if (a === "pdf-attach-doc") attach({ path: state.pdfInfo.path, hash: state.pdfInfo.hash });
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
        if (source === "local") throw new Error("Use Import CSV to update the local price cache");
        const refreshed = await Promise.allSettled(
          [...new Set([symbol, state.chartCompare].filter(Boolean))].map((ticker) =>
            api("/api/prices/refresh", {
              ticker,
              source,
              interval: state.chartInterval || "1d",
            }),
          ),
        );
        await refresh();
        const failed = refreshed.filter((r) => r.status === "rejected");
        if (failed.length) throw Error(failed.map((r) => r.reason.message).join("; "));
        toast("Price cache updated");
      } finally {
        t.disabled = false;
      }
    } else if (a === "events") eventsDialog();
    else if (a === "home-tab") navigate("home", "", t.dataset.mode);
    else if (a === "insider-filter") applyInsiderFilter(state, esc, t.dataset.key, t.dataset.value);
    else if (a === "scorecard" || a === "journal-mode") {
      navigate("journal", "", t.dataset.mode || "scorecard");
    } else if (a === "what-if") whatIfDialog();
    else if (a === "calendar") calendarDialog(symbol);
  } catch (err) {
    if ($("#modal").open) errorAt($("#modalBody"), err);
    else showError(err);
  }
});
const DISMISSIBLE_MENUS = ".ticket-more-menu[open], .message-bubble-actions > details[open], .chat-save-menu[open], .comment-copy-menu[open], .ticker-more[open], details.file-remove[open], .review-batch-menu[open]";
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    searchDialog();
  }
  if (e.key === "Escape" && !$("#privacyOverlay").hidden) {
    $("#privacyOverlay").hidden = true;
    syncTitle();
  }
  // Esc closes open dropdown menus and returns focus to their trigger button.
  const menu = e.key === "Escape" && (e.target.closest?.(DISMISSIBLE_MENUS) || document.querySelector(DISMISSIBLE_MENUS));
  if (menu) {
    e.preventDefault();
    menu.open = false;
    menu.querySelector("summary")?.focus();
  }
});
// Holdings table headers sort the table: a new column starts high-to-low (A–Z for tickers), a second click flips it.
document.addEventListener("click", (e) => {
  const th = e.target.closest?.("[data-holdings-sort]");
  if (!th) return;
  const key = th.dataset.holdingsSort;
  if ((state.holdingsSort || "value") === key) state.holdingsDirection = state.holdingsDirection === "asc" ? "desc" : "asc";
  else {
    state.holdingsSort = key;
    state.holdingsDirection = key === "ticker" ? "asc" : "desc";
  }
  syncPortfolioRoute(true);
  renderView();
});
// Files tab headers sort its table: dates start newest first, names A–Z; a second click flips it.
document.addEventListener("click", (e) => {
  const th = e.target.closest?.("[data-files-sort]");
  if (!th) return;
  const key = th.dataset.filesSort;
  if ((state.filesSort || "date") === key) state.filesDirection = (state.filesDirection || "desc") === "asc" ? "desc" : "asc";
  else {
    state.filesSort = key;
    state.filesDirection = key === "date" ? "desc" : "asc";
  }
  renderView();
});
// A click anywhere outside open dropdown menus closes them.
document.addEventListener("click", (e) => {
  for (const menu of document.querySelectorAll(DISMISSIBLE_MENUS)) if (!menu.contains(e.target)) menu.open = false;
});
// Opening a file's remove dropdown closes any other and says which briefs still cite the file.
document.addEventListener("toggle", async (e) => {
  const box = e.target;
  if (!box.matches?.("details.file-remove") || !box.open) return;
  for (const other of document.querySelectorAll("details.file-remove[open]")) if (other !== box) other.open = false;
  const note = box.querySelector(".file-remove-cited");
  if (!box.dataset.path || !note) return;
  try {
    const plan = await api("/api/research/remove", { path: box.dataset.path });
    if (plan.cited_by?.length && note) {
      note.textContent = `Cited by the ${plan.cited_by.join(", ")} brief${plan.cited_by.length === 1 ? "" : "s"}; those citations won't open while it's removed.`;
      note.hidden = false;
    }
  } catch {}
}, true);
$("#modal").addEventListener("click", (e) => {
  if (e.target === $("#modal")) $("#modal").close();
});
document.documentElement.dataset.theme = localStorage.getItem("holdview-theme") || "graphite-dark";
// Installed as an app, the window's title bar (with its back and reload buttons) takes this color; follow the theme.
// Each window or app tab is named after what it shows ("AAPL · Market", "Portfolio"), most telling part first.
const TICKER_TABS = { brief: "Brief", market: "Market", chart: "Chart", lots: "Lots & tax", journal: "Journal", files: "Files", review: "Past reviews" };
function syncTitle() {
  if (!$("#privacyOverlay")?.hidden) return; // the privacy screen keeps its neutral title
  const route = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
  const fileTitle = (path) =>
    (state.data?.files?.find((f) => f.path === path)?.title || String(path || "").split("/").pop() || "File").replace(/\.(pdf|md)$/i, "");
  const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");
  const page =
    route.view === "ticker" && route.ticker ? route.ticker + (TICKER_TABS[route.tab] ? " · " + TICKER_TABS[route.tab] : "")
    : route.view === "file" || route.view === "pdf" ? fileTitle(route.path)
    : route.view === "job" ? (() => {
        const job = state.data?.jobs?.find((j) => j.id === route.id) || state.data?.research_runs?.find?.((j) => j.id === route.id);
        return job?.ticker ? job.ticker + " · " + (job.kind === "review" ? "Review run" : "Brief run") : "Research run";
      })()
    : route.view === "research" ? "Research" + (route.tab && route.tab !== "sources" ? " · " + cap(route.tab) : "")
    : route.view === "journal" ? (route.tab === "scorecard" ? "Journal · Scorecard" : "Journal")
    : route.view === "findings" ? "Findings"
    : route.view === "cases" ? "Cases"
    : route.view === "case" ? (state.findings?.cases?.find(c=>c.id===route.case||c.number===route.case)?.title || "Case")
    : route.view === "settings" ? "Settings"
    : route.view === "import-history" ? "Import history"
    : route.view === "portfolio" ? "Portfolio"
    : route.view === "news" ? "News"
    : "Today";
  document.title = page + " — Holdview";
}
function syncThemeColor() {
  const css = getComputedStyle(document.documentElement);
  const color = (css.getPropertyValue("--bg-titlebar") || css.getPropertyValue("--bg-app")).trim();
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta && color) meta.content = color;
}
syncThemeColor();
new MutationObserver(syncThemeColor).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
function openTickerChart(raw) {
  const ticker = raw.trim().toUpperCase();
  if (!/^[A-Z0-9^][A-Z0-9.^-]{0,24}$/.test(ticker))
    return showError("Enter a ticker such as NVDA, AAPL or BRK-B.");
  $("#modal").close();
  $("#notice").innerHTML = "";
  state.chartSource = "yahoo";
  navigate("ticker", ticker, "chart");
}
const setupJournalUIInstance = setupJournalUI({
  state,
  $,
  esc,
  money,
  percent,
  button,
  field,
  select,
  modal,
  formTask,
  dateInput,
  api,
  refresh,
  navigate,
  toast,
});
const setupDataDialogsInstance = setupDataDialogs({
  state,
  $,
  esc,
  money,
  percent,
  button,
  field,
  select,
  modal,
  formTask,
  errorAt,
  api,
  refresh,
  navigate,
  toast,
});
const setupPdfViewerInstance = setupPdfViewer({
  state,
  $,
  esc,
  button,
  api,
  showError,
  renderContexts,
  stopChart: () => charts.stop(),
  writeRoute: (...args) => router.write(...args),
  focusLabel: () => reading.focusLabel(),
  modal, toast, refresh, openFile,
});
const setupJobsUIInstance = setupJobsUI({
  state,
  $,
  esc,
  button,
  api,
  toast,
  showError,
  modal,
  markdown,
  showError,
  refresh,
  stopChart: () => charts.stop(),
  writeRoute: (...args) => router.write(...args),
  openResearchRun: async job => {
    if (state.data?.jobs && !state.data.jobs.some(j => j.id === job.id)) state.data.jobs.unshift(job);
    agentUI.openResearch(job);
    // Opening the dock leaves a PDF or an existing document exactly where it is,
    // while refreshing the ticker brief/review tab so the running indicator appears immediately.
    if (state.view === "ticker" && state.ticker === job.ticker && ["brief", "review"].includes(state.tab)) {
      renderView();
      return;
    }
    if (["pdf", "file"].includes(state.view)) return;
    if (job.path) await openFile(job.path);
    else navigate("ticker", job.ticker, job.kind === "brief" ? "brief" : "review");
  },
});
const setupTickerViewInstance = setupTickerView({
  state,
  $,
  esc,
  money,
  button,
  api,
  toast,
  showError,
  modal,
  markdown,
  journalCard,
  washView,
  focusLabel: () => reading.focusLabel(),
  renderChart: (target) => charts.render(target),
  loadPublicClaims: (target, ticker) => claimUI.strip(target, ticker),
  onJobDone: async job => {
    await refresh(false);
    if (state.view === "ticker" && state.ticker === job.ticker && state.tab === job.kind &&
        $("#tickerContent .running-research-banner")) renderView();
  },
  onApplyOption: (ticker, opt, sourcePath) => {
    const days = Number(opt.recheck_days) || state.data.portfolio.settings.max_review_days;
    journalDialog(ticker, opt.pretrade || opt.trade || null, {
      action: opt.action,
      reason: opt.why,
      invalidation: opt.invalidation,
      recheck: dateInput(days),
      review: sourcePath && sourcePath.startsWith("reviews/") ? sourcePath : "",
    });
  },
  onDiscussOptions: async (ticker, opts, info = {}) => {
    const summary = opts
      .map((o) => `Option ${o.id} (${o.title}): ${o.why}${o.pretrade ? ` [Pre-trade: ${Number(o.pretrade.before_weight).toFixed(1)}% -> ${Number(o.pretrade.after_weight).toFixed(1)}%, ${o.pretrade.shares} sh @ $${Number(o.pretrade.price).toFixed(2)} in ${o.pretrade.broker} / ${o.pretrade.account}]` : ""}`)
      .join("\n");
    const prompt = opts.length > 1
      ? `Compare these ${ticker} options against my portfolio and saved sources:\n${summary}`
      : `Discuss this ${ticker} option and test edge cases or share count adjustments:\n${summary}`;
    if (info.evidence) attach({ path: info.evidence });
    else if (info.path) attach({ path: info.path });
    agentUI.debate(prompt);
  },
});
const tickerQuotes=setupTickerQuotes({state,api,esc,money});
const signalUI = setupSignalUI({
  state,
  api,
  esc,
  modal,
  navigate,
  renderView,
  showError,
  toast,
  attach,
  compose: (text) => agentUI.compose(text),
});
setupActionUI({ state, api, esc, modal, button, showError });
const evidenceSources = setupEvidenceSources({ state, api, esc, modal, field, formTask, refresh, toast });
const inboxUI = setupInboxUI({
  state,
  api,
  esc,
  button,
  modal,
  field,
  formTask,
  refresh,
  toast,
  money,
  editFile,
});
const importUI = setupImportUI({
  state,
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
  resolveCase: reference => state.findings?.cases?.find(c=>c.id===reference||c.number===reference) || api('/api/cases?id='+encodeURIComponent(reference)),
  onRoute: () => {syncTitle();casesUI?.syncThread();},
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
  modal,
});
const claimUI = setupClaimsUI({state, api, esc, modal, navigate, pollJob, showError, toast, mountModelPicker, compose: (text) => agentUI.compose(text), discuss:(params)=>agentUI.discuss(params)});
setupFollowingUI({
  state,
  api,
  esc,
  modal,
  refresh,
  renderView,
  navigate,
  workflow: (kind, data) => workflowForm(kind, data.ticker),
  toast,
  showError,
  pollJob,
  agentOptions: () =>
    agentOptions()
      .map(([value, label]) => `<option value="${esc(value)}">${esc(label)}</option>`)
      .join(""),
  mountModelPicker,
  openPdf,
});
const balances = balanceViews({ state, esc, money, percent, button });
const reading = setupReadingControls({ state, balances, navigate, editFile, showError });
const views = workspaceViews({
  balances,
  holdingStepper: (esc) => reading.stepper(esc),
  state,
  esc,
  money,
  percent,
  button,
  statusBadge,
  accountCards,
  washView,
});
const settingsModal = setupSettingsModal({
  state,
  api,
  esc,
  refresh,
  toast,
  onThemeChange: (theme) => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("holdview-theme", theme);
    if (state.view === "ticker" && state.tab === "chart") renderView();
  },
  onImport: () => importDialog(),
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
  refreshAll: () => { marketOutlookUI.refresh().catch(() => {}); return dailyRefresh.start(); },
  navigate,
  showJob,
  button,
  openSettings: (tab) => settingsModal.open(tab),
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
const remoteUI = setupRemoteUI({
  state,
  api,
  esc,
  modal,
  toast,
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
  onCaseReply: async (caseId) => {
    try {
      await findingsUI?.load({ force: true });
      if (state.view === "case" && state.caseId === caseId) {
        const updated = state.findings?.cases?.find((x) => x.id === caseId)?.updated;
        const el = document.querySelector("#caseUpdated");
        if (el && updated) {
          el.textContent = "Updated " + new Date(updated).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short", timeZone: state.data.portfolio.settings.timezone });
        }
      }
    } catch {}
  },
  onFindingsChanged: async (data) => {
    if (data && data.findings) {
      state.findings = data;
      renderFiles({ background: true });
      if (state.view === "findings" || state.view === "home") renderView();
    } else {
      await findingsUI?.load({ force: true });
    }
  },
  openCase: async (id) => {
    await findingsUI?.load({ force: true });
    state.caseId = id;
    navigate("case");
  },
  renderContexts, openFile,
  onCollectionChange: () => {
    if (state.view === "research" && (state.researchMode || "sources") === "sources") renderView();
    if (state.view === "ticker") updateTickerCollectionFreshness(state, esc);
  },
  onResearchComplete: job => {
    if (
      state.view === "ticker" &&
      state.ticker === job.ticker &&
      ((job.kind === "brief" && state.tab === "brief") ||
        (job.kind === "review" && state.tab === "review" && state.reviewPath !== job.path)) &&
      $("#tickerContent .running-research-banner")
    )
      renderView();
  },
});
setupPassageActions(askAboutPassage);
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

setupPanelLayout();
const workspaceChrome = setupWorkspaceChrome();
const dailyRefresh = setupDailyRefresh({state,api,esc,modal,refresh,renderView,showError});
const marketOutlookUI = setupMarketOutlook({state,api,esc,attach,agentUI,toast});

// Loading text remains selectable while startup controls stay protected.
const openingMessage = $("#workspaceOpening");
// It floats outside the shell, so line it up with the main column; the side panels may already be open.
const placeOpening = () => {
  const column = $("#mainContent")?.getBoundingClientRect();
  if (!openingMessage || !column?.width) return;
  openingMessage.style.left = column.left + "px";
  openingMessage.style.right = Math.max(0, innerWidth - column.right) + "px";
};
const openingWatch = new ResizeObserver(placeOpening);
if (openingMessage) { document.body.append(openingMessage); placeOpening(); openingWatch.observe($("#mainContent")); }
const closeOpening = () => { openingWatch.disconnect(); openingMessage?.remove(); };
refresh(false, {startup: true, deferLoads: true})
  .then(async () => {
    await router.restore();
    $("#appShell").inert = false;
    closeOpening();
    // Let the saved view paint before any fresh calculations or directory scans begin.
    requestAnimationFrame(() => setTimeout(() => {
      if (state.data.startup_cache) refresh(true, {background: true}).catch(() => savedDataStatus(true));
      else loadDeferredSections(state._refreshSeq, state.data.deferred || []);
    }, 0));
    dailyRefresh.opened();
    await agentUI.restore();
  })
  .catch((error) => {
    $("#appShell").inert = false;
    closeOpening();
    showError(error);
  });

function whatIfDialog() {
  modal(
    "Portfolio what-if",
    `<form id="whatIfForm"><div class="form-grid">` +
      `${field("Start date", "start", "date", "", "required")}` +
      `${field("End date", "end", "date", "", "required")}` +
      `${field(
        "Optional largest-position cap (% total; excess stays in cash)",
        "cap_largest_pct",
        "number",
        "",
        'min="0.1" max="100" step="0.1"',
      )}` +
      `</div><p class="help">Replays today’s holdings and weights backward. Needs` +
      ` dividend/split-adjusted price history for every holding and SPY.</p><button` +
      ` class="primary-pill" type="submit">Calculate</button><div id="whatIfResult"></div></form>`,
  );
  $("#whatIfForm").onsubmit = (e) => {
    e.preventDefault();
    formTask(e.target, async () => {
      const r = await api("/api/what-if", Object.fromEntries(new FormData(e.target)));
      $("#whatIfResult").innerHTML =
        `<div class="callout">` +
        `${esc(r.warning)}` +
        `</div><p>Portfolio: ` +
        `${percent(r.return_pct)}` +
        ` · SPY: ` +
        `${percent(r.spy_return_pct)}` +
        `</p><p>Capped alternative: ` +
        `${percent(r.capped_return_pct)}` +
        ` · Additional cash: ` +
        `${percent(r.released_cash_pct)}` +
        `</p><p class="help">Missing history: ` +
        `${esc(r.missing.join(", ") || "None")}` +
        `</p>`;
    });
  };
}

function calendarDialog(ticker = state.ticker) {
  modal(
    "Confirm a sourced earnings date",
    `<form id="calendarForm"><div class="form-grid">` +
      `${field("Ticker", "ticker", "text", ticker, "required")}` +
      `${field("Earnings date", "date", "date", "", "required")}` +
      `${select("Date status", "status", ["confirmed", "estimated", "reported"])}` +
      `${field("Original source URL", "source", "url", "", "required")}` +
      `</div><p class="help">Use company IR or another original calendar source. Confirm the date` +
      ` before adding it; dates can change. Upcoming events appear in the session queue within seven` +
      ` days.</p><button type="submit" class="primary-pill">Confirm date</button></form>`,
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
  if (!state.data?.batches?.some((batch) => ["queued", "running"].includes(batch.status))) return;
  try {
    await refresh(false);
    const slot = document.querySelector("#weeklyPanel");
    if (slot) slot.innerHTML = weeklyPanel({ data: state.data, esc, button, embedded: true });
  } catch {
    /* A later poll can recover while the local server restarts. */
  }
}, 1500);

findingsUI = setupFindingsUI({state,api,esc,markdown,navigate,renderView,renderFiles,showError,pretradeDialog,openFile,refresh,toast,importData: context => importUI.open(context),refreshPrices: refreshMarket,newCase: () => casesUI.newCase(),
  writeRoute: route => router.write(route), askPortfolio: () => {$("#appShell").classList.remove("dock-closed");agentUI.setThreadScope?.("global");agentUI.compose('**Review my portfolio** using my current facts sheet, goals, existing findings, and cases.\n\n- Share **at most 5** ranked observations (usually 3 or fewer)\n- Tie each one to a **specific holding, lot, account, dollar amount, or data gap**\n- Include why it matters, a concrete next step, and any missing data or assumptions\n- Skip generic finance/tax advice where you do not have my numbers', { clearTicker: true });}});
casesUI = setupCasesUI({state,api,esc,markdown,navigate,showError,renderView,openFile,pollJob,pretradeDialog,writeRoute: (route,replace=false) => router.write(route,replace),load: (options = {}) => findingsUI.load({force:true,...options}),
  setCase: (caseInfo) => agentUI.setCase(caseInfo),
  setThreadScope: (mode) => agentUI.setThreadScope(mode),
  globalThread: () => {$("#appShell").classList.remove("dock-closed");agentUI.setThreadScope("global");agentUI.switchTab(state.agent || 'codex');}});

setupDiagrams();
setupPageCopy({state, api, toast, showError});

setupReviewDiagrams({api,esc});

setupAccountPicker({state,render:renderView,esc,onChange:()=>syncPortfolioRoute(true)});

setupTodayLayout();

setupImportHistory({state,api,esc,navigate,refresh,render:renderView,toast});

setupHeatmapDetails({esc});
setupRestartUI({state, toast});
activityBar = setupActivityBar({
  state,
  onToggleFiles: () => {
    if (innerWidth < 760) $("#appShell").classList.toggle("sidebar-open");
    else $("#appShell").classList.toggle("sidebar-closed");
  },
});
