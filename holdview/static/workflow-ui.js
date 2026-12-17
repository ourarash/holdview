import { mountModelPicker } from "./workflow-models.js";
import { attachWebCaptureUpload, sourcePreparation } from "./source-prep.js";

const FOCUS_IDEAS = [
  "What changed since last quarter?",
  "Key thesis-breaking risks & invalidation criteria",
  "Position sizing, concentration & tax-lot tradeoffs",
];

function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes <= 0) return "";
  if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
  return Math.max(1, Math.round(bytes / 1024)) + " KB";
}

function readAsBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const idx = result.indexOf(",");
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(new Error("Could not read selected file"));
    reader.readAsDataURL(file);
  });
}

function displayAgentLabel(id, rawLabel) {
  const title = id ? id[0].toUpperCase() + id.slice(1) : "";
  const missing = String(rawLabel || "").includes("not installed");
  return { title, missing };
}

export function setupWorkflowUI(host) {
  const { state, api, esc, modal, select, agentOptions, agentUI, charts, formTask, showJob } = host;
  const $ = (selector) => document.querySelector(selector);

  function renderAgentButtons(name, options, selected) {
    return (
      `<div class="wf-agent-group" data-agent-target="${esc(name)}">` +
      `<div class="wf-agent-pills" role="group" aria-label="${esc(name)} agent">` +
      options
        .map(([id, rawLabel]) => {
          const { title, missing } = displayAgentLabel(id, rawLabel);
          return (
            `<button type="button" class="wf-agent-pill ${id === selected ? "is-selected" : ""}${
              missing ? " is-missing" : ""
            }" data-agent-value="${esc(id)}" aria-pressed="${id === selected}">` +
            `<span class="wf-agent-dot"></span><span>${esc(title)}</span>` +
            `${missing ? "<small>unavailable</small>" : ""}</button>`
          );
        })
        .join("") +
      `</div>` +
      `<select class="wf-hidden-select" name="${esc(name)}" aria-hidden="true" tabindex="-1">` +
      options
        .map(([id, rawLabel]) => `<option value="${esc(id)}" ${id === selected ? "selected" : ""}>${esc(rawLabel)}</option>`)
        .join("") +
      `</select></div>`
    );
  }

  function buildPresets(kind, availableIds, fallbackAgent, readyIds = availableIds) {
    const pool = readyIds.length ? readyIds : availableIds;
    const baseFallback = pool.includes(fallbackAgent) ? fallbackAgent : pool[0] || fallbackAgent;
    const pick = (preferred) => (pool.includes(preferred) ? preferred : baseFallback);
    if (kind === "review") {
      return [
        {
          id: "balanced-trio",
          name: "Balanced trio",
          sub: "3 roles + synthesis",
          depth: "panel",
          web: true,
          focus: "",
          agent: pick("agy"),
          roles: { bull: pick("agy"), bear: pick("codex"), risk: pick("codex") },
        },
        {
          id: "adversarial",
          name: "Adversarial check",
          sub: "Split providers across roles",
          depth: "panel",
          web: true,
          focus: "Challenge consensus assumptions and highlight where filings contradict guidance.",
          agent: pick("claude"),
          roles: { bull: pick("agy"), bear: pick("codex"), risk: pick("claude") },
        },
        {
          id: "quick-check",
          name: "Quick 1-agent check",
          sub: "Fast single-agent pulse",
          depth: "single",
          web: true,
          focus: "Quick sanity check on thesis, valuation, and near-term catalysts.",
          agent: pick("codex"),
        },
        {
          id: "pre-trim",
          name: "Pre-trim & tax check",
          sub: "1 agent · sizing & tax-lot lens",
          depth: "single",
          web: false,
          focus: "Evaluate position sizing, concentration thresholds, and reasons to trim vs hold.",
          agent: pick("claude"),
        },
      ];
    }
    return [
      {
        id: "quick-brief",
        name: "Quick thesis draft",
        sub: "1 agent · standard speed + web",
        depth: "single",
        web: true,
        focus: "",
        agent: pick("codex"),
      },
      {
        id: "refresh-10q",
        name: "Refresh after 10-Q / PDFs",
        sub: "1 agent · highlights what changed",
        depth: "single",
        web: true,
        focus: "Compare new filings & analyst reports against the existing brief; call out thesis shifts.",
        agent: pick("claude"),
      },
      {
        id: "panel-brief",
        name: "Adversarial brief (3 roles)",
        sub: "Bull + Bear + Risk + author merge",
        depth: "panel",
        web: true,
        focus: "Stress-test core thesis assumptions and identify disconfirming evidence.",
        agent: pick("claude"),
        roles: { bull: pick("agy"), bear: pick("codex"), risk: pick("claude") },
      },
      {
        id: "pdfs-only",
        name: "Attached PDFs only",
        sub: "1 agent · web disabled",
        depth: "single",
        web: false,
        focus: "Summarize strictly from attached PDFs and saved captures.",
        agent: pick("codex"),
      },
    ];
  }

  function workflowForm(kind, ticker = "", settings = {}) {
    if (kind === "group") return agentUI.openGroup();
    const fresh = kind === "brief" && settings.fresh === true;
    const review = kind === "review";
    const isBriefOrReview = review || kind === "brief";
    const names = {
      review: "Independent holding review",
      brief: "New / update brief",
      chat: "Ask agent",
      digest: "Digest research PDFs",
      group: "Discuss one disagreement",
      investigation: "Research investigation",
      signal: "Record a signal hypothesis",
      transcript: "Research an earnings transcript",
    };

    const options = agentOptions();
    const availableIds = options.map(([id]) => id);
    const readyIds = options
      .filter(([, rawLabel]) => !String(rawLabel || "").includes("not installed"))
      .map(([id]) => id);
    const prefs = isBriefOrReview ? state.data[kind + "_defaults"] || {} : {};
    const preferReady = (id) => (readyIds.length ? readyIds.includes(id) : availableIds.includes(id));
    const defaultAgent =
      prefs.agent && preferReady(prefs.agent)
        ? prefs.agent
        : ["codex", "claude", "agy"].includes(state.agent) && preferReady(state.agent)
          ? state.agent
          : readyIds[0] || availableIds[0] || "codex";

    const initialDepth = isBriefOrReview
      ? prefs.depth || (review ? "panel" : "single")
      : "single";
    const initialWeb = isBriefOrReview
      ? prefs.web ?? (kind === "brief")
      : ["transcript", "investigation"].includes(kind);

    const holdings = [...new Set(
      (state.data.portfolio?.holdings || [])
        .filter((h) => h.ticker && !["cash", "money_market"].includes(h.asset_type))
        .map((h) => h.ticker),
    )].slice(0, 8);

    const presets = isBriefOrReview ? buildPresets(kind, availableIds, defaultAgent, readyIds) : [];

    const existingBrief = ticker && state.data.files?.some((f) => f.path === `briefs/${ticker}.md`);
    const titleText =
      kind === "brief"
        ? fresh
          ? `Start fresh ${esc(ticker)} brief`
          : `${existingBrief ? "Update" : "Create"} ${ticker ? esc(ticker) + " " : ""}investment brief`
        : review && ticker
          ? `${esc(ticker)} holding review`
          : names[kind] || kind;

    const tickerRequired = ["review", "brief", "signal", "transcript"].includes(kind);

    const explanationHtml =
      kind === "brief"
        ? fresh
          ? `<div class="brief-explanation wf-intro"><p><strong>Build a new brief from your selected sources.</strong> The agent will not receive the previous brief.</p>` +
            `<p class="help">The new brief replaces the current one only after it succeeds. Your previous brief stays recoverable in history with Undo. Your PDFs, sources and agent conversations are kept.</p>` +
            `<p class="help">Choose the sources and agents below, then click <b>Start fresh brief</b>. Cancelling leaves your current brief unchanged.</p></div>`
          : `<div class="brief-explanation wf-intro">` +
          `<p><strong>A saved thesis note you can keep updating.</strong> One AI agent brings together recent results, thesis, risks and invalidation criteria. ` +
          `After you click <b>Start brief</b>, updates save in the Brief tab while preserving earlier revisions.</p>` +
          `<p class="help">The author will choose and check useful excerpts from your selected PDFs automatically. Diagrams are preferred when they help explain the evidence.</p>` +
          `<details class="wf-more-info"><summary>What gets included automatically</summary>` +
          `<p class="help">Your existing brief, report digests, portfolio facts, cached filing links, plus checked PDFs and web captures below.</p></details></div>`
        : review
          ? `<div class="wf-intro"><p class="help">Run one quick pass or three independent reviewers (Bull, Bear, Risk) synthesized together against your frozen sources.</p></div>`
          : "";

    const tickerRowHtml =
      `<div class="wf-ticker-bar">` +
      `<label class="wf-ticker-field"><span>${tickerRequired ? "Ticker" : "Ticker (optional)"}</span>` +
      `<input class="wf-ticker-input" name="ticker" type="text" value="${esc(ticker)}" placeholder="e.g. NVDA" ${
        tickerRequired ? "required" : ""
      } ${fresh ? "readonly" : ""}></label>` +
      `${
        holdings.length && !fresh
          ? `<div class="wf-chip-row" aria-label="Quick ticker choices">` +
            holdings
              .map(
                (sym) =>
                  `<button type="button" class="wf-chip ${sym === ticker.toUpperCase() ? "is-selected" : ""}" data-pick-ticker="${esc(
                    sym,
                  )}">${esc(sym)}</button>`,
              )
              .join("") +
            `</div>`
          : ""
      }</div>`;

    const modeAndPresetsHtml = isBriefOrReview
      ? `<div class="wf-section">` +
        `<input type="hidden" name="depth" value="${esc(initialDepth)}">` +
        `<div class="wf-section-head"><span class="wf-section-label">Workflow mode</span><span class="help">Choose speed vs independent critique</span></div>` +
        `<div class="wf-mode-grid">` +
        `<button type="button" class="wf-mode-btn ${initialDepth === "single" ? "is-selected" : ""}" data-depth="single">` +
        `<strong>Quick (1 agent)</strong><small>${review ? "Single focused review pass" : "One author writes the brief"}</small></button>` +
        `<button type="button" class="wf-mode-btn ${initialDepth === "panel" ? "is-selected" : ""}" data-depth="panel">` +
        `<strong>Independent panel (3 roles)</strong><small>Bull, Bear &amp; Risk in parallel + Synthesis</small></button>` +
        `</div>` +
        `<div class="wf-section-head" style="margin-top:12px"><span class="wf-section-label">Built-in workflows</span><span class="help">1-click presets</span></div>` +
        `<div class="wf-preset-grid">` +
        presets
          .map(
            (p) =>
              `<button type="button" class="wf-preset-btn" data-preset="${esc(p.id)}">` +
              `<strong>${esc(p.name)}</strong><small>${esc(p.sub)}</small></button>`,
          )
          .join("") +
        `</div></div>`
      : "";

    const roleRowsHtml = isBriefOrReview
      ? `<div class="wf-section">` +
        `<div class="wf-section-head"><span class="wf-section-label">Agents</span>` +
        `<label class="wf-web-toggle"><input name="web" type="checkbox" ${initialWeb ? "checked" : ""}> Allow web research</label></div>` +
        `<div class="wf-role-table">` +
        `<div class="wf-role-row"><div class="wf-role-meta"><strong id="primaryRoleTitle">${
          initialDepth === "panel" ? (review ? "Synthesis" : "Final brief") : review ? "Review agent" : "Brief author"
        }</strong><small id="primaryRoleSub">${
          initialDepth === "panel" ? "Merges &amp; finalizes" : "Writes the full output"
        }</small></div>${renderAgentButtons("agent", options, defaultAgent)}</div>` +
        `<div class="wf-panel-roles" ${initialDepth === "panel" ? "" : "hidden"}>` +
        ["bull", "bear", "risk"]
          .map((role) => {
            const notes = {
              bull: "Case to hold or add",
              bear: "What could break thesis",
              risk: "Sizing, lots & portfolio fit",
            };
            const picked =
              prefs.roles?.[role] && preferReady(prefs.roles[role])
                ? prefs.roles[role]
                : defaultAgent;
            return (
              `<div class="wf-role-row"><div class="wf-role-meta"><strong>${
                role[0].toUpperCase() + role.slice(1)
              } agent</strong><small>${notes[role]}</small></div>` +
              `${renderAgentButtons(role, options, picked)}</div>`
            );
          })
          .join("") +
        `</div></div>` +
        `<div class="workflow-defaults"><p class="help" id="workflowDefaultsSummary"></p></div>` +
        `<details class="workflow-customize"><summary>Customize</summary>` +
        `<div class="wf-customize-body">` +
        `<div class="wf-model-grid">` +
        `<div class="wf-model-row"><span class="wf-model-role" id="primaryModelRoleLabel">${
          review ? "Synthesis model" : "Brief model"
        }</span><div id="workflowModel"></div></div>` +
        `<div class="wf-panel-model-rows" ${initialDepth === "panel" ? "" : "hidden"}>` +
        ["bull", "bear", "risk"]
          .map(
            (r) =>
              `<div class="wf-model-row"><span class="wf-model-role">${
                r[0].toUpperCase() + r.slice(1)
              } model</span><div id="workflowModel-${r}"></div></div>`,
          )
          .join("") +
        `</div></div>` +
        `<label class="form-field wide">Question or research focus` +
        `<textarea name="question" rows="2" placeholder="Optional: specific quarter, catalyst, or risk to focus on"></textarea></label>` +
        `<div class="wf-chip-row wf-focus-chips">${FOCUS_IDEAS.map(
          (text) => `<button type="button" class="wf-chip" data-focus-idea="${esc(text)}">${esc(text)}</button>`,
        ).join("")}</div>` +
        `</div></details></div>`
      : `<div class="wf-section"><div class="wf-role-table">` +
        `<div class="wf-role-row"><div class="wf-role-meta"><strong>Agent</strong><small>Runs this workflow</small></div>` +
        `${renderAgentButtons("agent", options, defaultAgent)}</div></div>` +
        `<div class="wf-inline-bar"><div id="workflowModel"></div>` +
        `<label class="wf-web-toggle"><input name="web" type="checkbox" ${initialWeb ? "checked" : ""}> Allow web research</label></div>` +
        `<label class="form-field wide">${
          kind === "transcript"
            ? "Quarter or focus (optional; defaults to the latest original IR transcript)"
            : "Question or research focus"
        }<textarea name="question" rows="3"></textarea></label></div>`;

    const bodyHtml =
      `<form id="workflowForm">` +
      explanationHtml +
      tickerRowHtml +
      modeAndPresetsHtml +
      roleRowsHtml +
      `<div class="wf-section" id="wfPdfSection"></div>` +
      `${isBriefOrReview ? `<section class="source-preparation"></section>` : ""}` +
      `<div class="workflow-footer">` +
      `<div class="wf-submit-status help" role="status" aria-live="polite" hidden></div>` +
      `<div class="wf-footer-summary" id="wfFooterSummary"></div>` +
      `<button class="primary-pill" type="submit">${fresh ? "Start fresh brief" : `Start ${esc(kind)}`}</button>` +
      `</div></form>`;

    modal(titleText, bodyHtml);

    const form = $("#workflowForm");
    let picker;
    const rolePickers = {};
    let activePresetId = "";
    let workflowStarting = false;

    function currentTicker() {
      return (form.elements.ticker?.value || "").trim().toUpperCase();
    }

    function currentDepth() {
      return isBriefOrReview ? form.elements.depth?.value || "single" : "single";
    }

    function docMatchesTicker(doc, sym) {
      if (!sym) return false;
      const tagged = String(doc.tickers || "")
        .split(",")
        .map((t) => t.trim().toUpperCase())
        .filter(Boolean);
      if (tagged.includes(sym)) return true;
      if (state.data.evidence_sources?.some((s) => s.ticker === sym && s.path === doc.path)) return true;
      if (!tagged.length) {
        const escaped = sym.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
        if (new RegExp("^" + escaped + "(?:\\W|$)", "i").test(String(doc.name || ""))) return true;
      }
      return false;
    }

    // Newest report per publisher first; earlier editions of the same report are kept
    // out of the way so a brief reads the current view unless you add history on purpose.
    function splitLatest(docs) {
      const day = (d) => d.report_date || (d.captured || "").slice(0, 10) || "";
      const sorted = [...docs].sort((a, b) => day(b).localeCompare(day(a)));
      const seen = new Set();
      const latest = [];
      const older = [];
      for (const d of sorted) {
        const key = d.provider ? d.provider + "|" + (d.report_type || "") : "path:" + d.path;
        if (seen.has(key)) older.push(d);
        else {
          seen.add(key);
          latest.push(d);
        }
      }
      return { latest, older };
    }

    const customChecked = new Set();
    const userToggledPdfs = new Map();
    let pdfUploading = false;
    let webUploading = false;
    let pdfUploadMessage = "";
    let pdfUploadErrors = [];
    let lastFilteredTicker = currentTicker();
    if (isBriefOrReview) {
      for (const doc of state.data.research || []) {
        if (state.data.evidence_sources?.some((s) => s.ticker === lastFilteredTicker && s.path === doc.path)) {
          customChecked.add(doc.path);
        }
      }
    } else if (kind === "digest") {
      for (const doc of state.data.research || []) {
        if (state.selectedReports === undefined || state.selectedReports.includes(doc.path)) {
          customChecked.add(doc.path);
        }
      }
    }

    function renderDocRow(doc, checked) {
      // When the report was published, and when it was collected into Holdview.
      const day = (v, opts = {}) => {
        const d = new Date(v.length > 10 ? v : v + "T12:00:00");
        return Number.isNaN(d.getTime()) ? v.slice(0, 10) : d.toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", ...opts });
      };
      const published = doc.report_date ? "Published " + day(doc.report_date) : doc.captured ? "Captured " + day(doc.captured) : "Date unknown";
      const dateStr = published + (doc.uploaded ? " · collected " + day(doc.uploaded) : "");
      const sizeStr = formatBytes(doc.size_bytes) || "Size unavailable";
      const pagesStr = doc.pages ? `${doc.pages} pages` : "PDF";
      const tickerBadge = doc.tickers ? doc.tickers : "General";
      return (
        `<div class="source-row">` +
        `<label class="prepared-source"><input type="checkbox" name="pdf" value="${esc(doc.path)}" ${
          checked ? "checked" : ""
        }><span><strong>${esc(doc.name)}</strong>` +
        `<small>${esc(dateStr)} · ${esc(pagesStr)} · ${esc(sizeStr)} · ${esc(tickerBadge)}</small></span></label>` +
        `<a class="mini-pill-link" href="/api/file?path=${encodeURIComponent(
          doc.path,
        )}" target="_blank" rel="noopener">Preview</a></div>`
      );
    }

    function renderPdfSection({ resetForTicker = false } = {}) {
      const container = form.querySelector("#wfPdfSection");
      if (!container) return;
      const docs = state.data.research || [];
      const sym = currentTicker();

      if (resetForTicker) {
        customChecked.clear();
        for (const doc of docs) {
          if (state.data.evidence_sources?.some((s) => s.ticker === sym && s.path === doc.path)) {
            customChecked.add(doc.path);
          }
          if (userToggledPdfs.has(doc.path)) {
            const tagged = String(doc.tickers || "").split(",").map((t) => t.trim().toUpperCase()).filter(Boolean);
            const belongsElsewhere = tagged.length > 0 && sym && !tagged.includes(sym);
            if (!belongsElsewhere) {
              if (userToggledPdfs.get(doc.path)) customChecked.add(doc.path);
              else customChecked.delete(doc.path);
            }
          }
        }
      }

      if (!isBriefOrReview) {
        container.innerHTML =
          `<div class="wf-section-head"><span class="wf-section-label">Original research PDFs</span>` +
          `<span class="help">${docs.length} in library</span></div>` +
          `<details ${kind === "digest" ? "open" : ""}><summary>Attach original research (${docs.length})</summary>` +
          `<div class="wf-source-list">${
            docs.map((d) => renderDocRow(d, customChecked.has(d.path))).join("") ||
            '<p class="help">No saved PDFs yet.</p>'
          }</div></details>`;
        return;
      }

      const { latest: matched, older } = splitLatest(sym ? docs.filter((d) => docMatchesTicker(d, sym)) : []);
      const others = sym ? docs.filter((d) => !docMatchesTicker(d, sym)) : docs;
      const allMatchedChecked = matched.length > 0 && matched.every((d) => customChecked.has(d.path));

      container.innerHTML =
        `<div class="wf-source-card">` +
        `<div class="wf-source-toolbar">` +
        `<div class="wf-source-head-text"><strong>Sources for ${sym ? esc(sym) : "selected ticker"}</strong>` +
        `<small>${
          matched.length
            ? `Latest ${matched.length === 1 ? "report" : `${matched.length} reports`}${older.length ? ` · ${older.length} older edition${older.length === 1 ? "" : "s"} below` : ""}`
            : sym
              ? `No saved PDFs tagged ${esc(sym)} yet`
              : "Pick a ticker above to filter PDFs"
        }</small></div>` +
        `<div class="source-prep-actions">` +
        `<label class="mini-pill-btn wf-pdf-upload-trigger" role="button" tabindex="0">+ Upload PDFs<input type="file" class="wf-pdf-upload-input" accept=".pdf,application/pdf" multiple ${pdfUploading || webUploading || workflowStarting ? "disabled" : ""} hidden></label>` +
        `${
          matched.length
            ? `<button type="button" class="mini-pill-btn" data-toggle-matched>${
                allMatchedChecked ? "Clear all" : "Select all"
              }</button>`
            : ""
        }</div></div>` +
        `<div class="wf-source-list">${
          matched.length
            ? matched.map((d) => renderDocRow(d, customChecked.has(d.path))).join("")
            : `<p class="help wf-empty-docs">${
                sym
                  ? `No saved PDFs for ${esc(sym)}. Upload a PDF above, use saved web captures below, or leave web research on.`
                  : "Choose a holding or enter a ticker above to see matching documents."
              }</p>`
        }</div>` +
        `${
          older.length
            ? `<details class="wf-other-sources wf-older-editions" ${older.some((d) => customChecked.has(d.path)) ? "open" : ""}><summary>Older editions (${older.length})</summary>` +
              `<div class="wf-source-list">${older.map((d) => renderDocRow(d, customChecked.has(d.path))).join("")}</div></details>`
            : ""
        }` +
        `<p class="wf-pdf-upload-status help" aria-live="polite">${esc(pdfUploadMessage)}</p>` +
        `<div class="wf-pdf-upload-errors">${pdfUploadErrors.length ? `<ul>${pdfUploadErrors.map((error) => `<li>${esc(error)}</li>`).join("")}</ul>` : ""}</div>` +
        `${
          others.length
            ? `<details class="wf-other-sources"><summary>${
                sym
                  ? `Include PDFs from other tickers or undated files (${others.length})`
                  : `Browse all research PDFs (${others.length})`
              }</summary><div class="wf-source-list">${others
                .map((d) => renderDocRow(d, customChecked.has(d.path)))
                .join("")}</div></details>`
            : ""
        }</div>`;
    }

    function updateSummaryAndFooter() {
      const target = form.querySelector("#workflowDefaultsSummary");
      const footer = form.querySelector("#wfFooterSummary");
      const depth = currentDepth();
      const agent = form.elements.agent?.value || defaultAgent;
      const primaryChosen = picker?.get() || {};
      const primaryDesc =
        agent + " · " + (primaryChosen.model || "CLI default") + (primaryChosen.effort ? " · " + primaryChosen.effort : "");

      if (target) {
        const missingSelected = [];
        const checkReady = (id) => {
          if (id && !readyIds.includes(id) && readyIds.length && !missingSelected.includes(id)) missingSelected.push(id);
        };
        checkReady(agent);
        if (isBriefOrReview && depth === "panel") {
          for (const role of ["bull", "bear", "risk"]) checkReady(form.elements[role]?.value);
        }
        const summaryLine =
          isBriefOrReview && depth === "panel"
            ? ["bull", "bear", "risk"]
                .map((role) => {
                  const chosen = rolePickers[role]?.get() || {};
                  return (
                    role[0].toUpperCase() +
                    role.slice(1) +
                    ": " +
                    form.elements[role].value +
                    " · " +
                    (chosen.model || "CLI default") +
                    (chosen.effort ? " · " + chosen.effort : "")
                  );
                })
                .join(" · ") + ` · ${review ? "Synth" : "Brief"}: ${primaryDesc}`
            : primaryDesc;
        target.textContent = missingSelected.length
          ? `${summaryLine} · Warning: ${missingSelected.map((id) => displayAgentLabel(id).title).join(", ")} CLI is not installed.`
          : summaryLine;
      }

      if (footer) {
        const docsByPath = new Map([
          ...(state.data.research || []).map((d) => [d.path, d.size_bytes]),
          ...(state.data.web_sources || []).map((w) => [w.context, w.size_bytes]),
        ]);
        const checkedBoxes = [...form.querySelectorAll("input[name=pdf]:checked")];
        const totalBytes = checkedBoxes.reduce((sum, el) => sum + (Number(docsByPath.get(el.value)) || 0), 0);
        const sizeLabel = formatBytes(totalBytes);
        const sym = currentTicker() || "Pick ticker";
        const panelAgents =
          depth === "panel"
            ? [...new Set(["bull", "bear", "risk", "agent"].map((r) => displayAgentLabel(form.elements[r]?.value || agent).title).filter(Boolean))]
            : [];
        const modeText =
          depth === "panel"
            ? `Panel (${panelAgents.length > 1 ? panelAgents.join("/") : panelAgents[0] || displayAgentLabel(agent).title})`
            : `1 agent (${displayAgentLabel(agent).title})`;
        const webText = form.elements.web?.checked ? "Web on" : "Web off";
        footer.innerHTML =
          `<strong>${esc(sym)}</strong> · ${esc(modeText)} · ${checkedBoxes.length} source${
            checkedBoxes.length === 1 ? "" : "s"
          }${sizeLabel ? ` (${esc(sizeLabel)})` : ""} · ${esc(webText)}`;
      }
    }

    function setDepth(depth) {
      if (!isBriefOrReview) return;
      form.elements.depth.value = depth;
      for (const btn of form.querySelectorAll(".wf-mode-btn")) {
        btn.classList.toggle("is-selected", btn.dataset.depth === depth);
      }
      const panelRoles = form.querySelector(".wf-panel-roles");
      const panelModels = form.querySelector(".wf-panel-model-rows");
      if (panelRoles) panelRoles.hidden = depth !== "panel";
      if (panelModels) panelModels.hidden = depth !== "panel";
      const primaryTitle = $("#primaryRoleTitle");
      const primarySub = $("#primaryRoleSub");
      const modelRoleLabel = $("#primaryModelRoleLabel");
      if (primaryTitle) {
        primaryTitle.textContent = depth === "panel" ? (review ? "Synthesis" : "Final brief") : review ? "Review agent" : "Brief author";
      }
      if (primarySub) {
        primarySub.textContent = depth === "panel" ? "Merges & finalizes" : "Writes the full output";
      }
      if (modelRoleLabel) {
        modelRoleLabel.textContent = depth === "panel" ? (review ? "Synthesis model" : "Final brief model") : review ? "Review model" : "Brief model";
      }
      updateSummaryAndFooter();
    }

    function syncAgentControl(roleName, agentId) {
      const sel = form.elements[roleName];
      if (!sel || !availableIds.includes(agentId)) return;
      if (sel.value !== agentId) {
        sel.value = agentId;
        sel.dispatchEvent(new Event("change", { bubbles: true }));
      }
      const group = form.querySelector(`.wf-agent-group[data-agent-target="${roleName}"]`);
      if (group) {
        for (const btn of group.querySelectorAll(".wf-agent-pill")) {
          const on = btn.dataset.agentValue === agentId;
          btn.classList.toggle("is-selected", on);
          btn.setAttribute("aria-pressed", String(on));
        }
      }
    }

    function highlightPreset(id) {
      activePresetId = id;
      for (const btn of form.querySelectorAll(".wf-preset-btn")) {
        btn.classList.toggle("is-selected", btn.dataset.preset === id);
      }
    }

    picker = mountModelPicker($("#workflowModel"), {
      api,
      agent: defaultAgent,
      model: prefs.model || "",
      effort: prefs.effort || "",
      label: review ? "synthesis" : kind,
      onChange: () => {
        highlightPreset("");
        updateSummaryAndFooter();
      },
    });
    form.elements.agent.onchange = (e) => {
      picker.setAgent(e.target.value);
      updateSummaryAndFooter();
    };

    if (isBriefOrReview) {
      for (const role of ["bull", "bear", "risk"]) {
        const chosenAgent =
          prefs.roles?.[role] && preferReady(prefs.roles[role])
            ? prefs.roles[role]
            : defaultAgent;
        rolePickers[role] = mountModelPicker($("#workflowModel-" + role), {
          api,
          agent: chosenAgent,
          model: prefs.role_models?.[role] || "",
          effort: prefs.role_efforts?.[role] || "",
          label: role,
          onChange: () => {
            highlightPreset("");
            updateSummaryAndFooter();
          },
        });
        form.elements[role].onchange = (e) => {
          rolePickers[role].setAgent(e.target.value);
          updateSummaryAndFooter();
        };
      }
    }

    const sourceSlot = form.querySelector(".source-preparation");
    const webCheckedPaths = new Set();
    function renderWebSources({ resetWebSelection = false } = {}) {
      if (!sourceSlot) return;
      if (!resetWebSelection) {
        for (const box of sourceSlot.querySelectorAll("input[name=pdf]")) {
          if (box.checked) webCheckedPaths.add(box.value);
          else webCheckedPaths.delete(box.value);
        }
      }
      sourceSlot.innerHTML = sourcePreparation({
        sources: state.data.web_sources,
        ticker: currentTicker(),
        workflow: kind,
        esc,
        checkedPaths: resetWebSelection ? null : webCheckedPaths,
        uploadBusy: pdfUploading || webUploading || workflowStarting,
      });
    }

    if (sourceSlot) {
      renderWebSources({ resetWebSelection: true });
      attachWebCaptureUpload({
        slot: sourceSlot,
        getTicker: currentTicker,
        api,
        state,
        canUpload: () => !pdfUploading && !workflowStarting,
        onBusyChange(busy) {
          webUploading = busy;
          syncUploadControls();
        },
        onUploaded(saved) {
          webCheckedPaths.add(saved.context);
          renderWebSources({ resetWebSelection: false });
          updateSummaryAndFooter();
        },
      });
    }

    renderPdfSection({ resetForTicker: false });
    updateSummaryAndFooter();

    function syncUploadControls() {
      const busy = pdfUploading || webUploading || workflowStarting;
      for (const control of form.querySelectorAll('.wf-pdf-upload-input, .web-capture-file-input, [type="submit"], [name="ticker"], [data-pick-ticker]')) {
        control.disabled = busy;
      }
    }

    // Form interactions
    form.addEventListener("click", (event) => {
      const pill = event.target.closest(".wf-agent-pill");
      if (pill) {
        const group = pill.closest(".wf-agent-group");
        if (group) {
          highlightPreset("");
          syncAgentControl(group.dataset.agentTarget, pill.dataset.agentValue);
          updateSummaryAndFooter();
        }
        return;
      }

      const modeBtn = event.target.closest(".wf-mode-btn");
      if (modeBtn) {
        highlightPreset("");
        setDepth(modeBtn.dataset.depth);
        return;
      }

      const presetBtn = event.target.closest(".wf-preset-btn");
      if (presetBtn) {
        const preset = presets.find((p) => p.id === presetBtn.dataset.preset);
        if (!preset) return;
        highlightPreset(preset.id);
        setDepth(preset.depth);
        if (form.elements.web) form.elements.web.checked = !!preset.web;
        if (form.elements.question) form.elements.question.value = preset.focus || "";
        syncAgentControl("agent", preset.agent);
        if (preset.roles) {
          for (const [r, ag] of Object.entries(preset.roles)) syncAgentControl(r, ag);
        }
        updateSummaryAndFooter();
        return;
      }

      const tickerBtn = event.target.closest("[data-pick-ticker]");
      if (tickerBtn) {
        form.elements.ticker.value = tickerBtn.dataset.pickTicker;
        form.elements.ticker.dispatchEvent(new Event("change", { bubbles: true }));
        return;
      }

      const ideaBtn = event.target.closest("[data-focus-idea]");
      if (ideaBtn && form.elements.question) {
        highlightPreset("");
        form.elements.question.value = ideaBtn.dataset.focusIdea;
        const details = form.querySelector(".workflow-customize");
        if (details && !details.open) details.open = true;
        return;
      }

      if (event.target.closest("[data-toggle-matched]")) {
        const sym = currentTicker();
        const { latest: matched } = splitLatest((state.data.research || []).filter((d) => docMatchesTicker(d, sym)));
        const allChecked = matched.every((d) => customChecked.has(d.path));
        for (const d of matched) {
          if (allChecked) customChecked.delete(d.path);
          else customChecked.add(d.path);
          userToggledPdfs.set(d.path, !allChecked);
        }
        renderPdfSection({ resetForTicker: false });
        updateSummaryAndFooter();
      }
    });

    form.addEventListener("keydown", (event) => {
      const trigger = event.target.closest(".wf-pdf-upload-trigger");
      if (trigger && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        trigger.querySelector(".wf-pdf-upload-input")?.click();
      }
    });

    form.addEventListener("change", async (event) => {
      const target = event.target;
      if (target === form.elements.ticker) {
        const sym = currentTicker();
        for (const chip of form.querySelectorAll("[data-pick-ticker]")) {
          chip.classList.toggle("is-selected", chip.dataset.pickTicker === sym);
        }
        lastFilteredTicker = sym;
        renderPdfSection({ resetForTicker: true });
        renderWebSources({ resetWebSelection: true });
        updateSummaryAndFooter();
        return;
      }
      if (target === form.elements.web) {
        highlightPreset("");
        updateSummaryAndFooter();
        return;
      }
      if (target.name === "pdf") {
        if (target.closest(".source-preparation")) {
          if (target.checked) webCheckedPaths.add(target.value);
          else webCheckedPaths.delete(target.value);
        } else {
          if (target.checked) customChecked.add(target.value);
          else customChecked.delete(target.value);
          userToggledPdfs.set(target.value, target.checked);
        }
        updateSummaryAndFooter();
        return;
      }
      if (target.classList.contains("wf-pdf-upload-input") && target.files?.length && !pdfUploading && !webUploading && !workflowStarting) {
        const files = [...target.files];
        target.value = "";
        const sym = currentTicker();
        pdfUploading = true;
        pdfUploadErrors = [];
        let uploaded = 0;
        let duplicates = 0;
        // Keep this batch tied to its ticker and prevent starting an incomplete brief.
        syncUploadControls();
        try {
          for (const [index, file] of files.entries()) {
            pdfUploadMessage = `Uploading ${index + 1} of ${files.length}: ${file.name}…`;
            const statusEl = form.querySelector(".wf-pdf-upload-status");
            if (statusEl) statusEl.textContent = pdfUploadMessage;
            try {
              const encoded = await readAsBase64(file);
              const row = await api("/api/research/upload", {
                name: file.name,
                data: encoded,
                tickers: sym,
              });
              row.size_bytes = file.size;
              state.data.research = [row, ...(state.data.research || []).filter((r) => r.path !== row.path)];
              customChecked.add(row.path);
              userToggledPdfs.set(row.path, true);
              if (row.duplicate) duplicates++;
              else uploaded++;
            } catch (err) {
              pdfUploadErrors.push(`${file.name}: ${err.message || String(err)}`);
            }
          }
          const parts = [];
          if (uploaded) parts.push(`${uploaded} PDF${uploaded === 1 ? "" : "s"} uploaded`);
          if (duplicates) parts.push(`${duplicates} already in the library`);
          pdfUploadMessage = parts.length
            ? `${parts.join(" · ")}. Attached to this ${kind}.`
            : "No PDFs attached.";
          if (pdfUploadErrors.length) pdfUploadMessage += ` ${pdfUploadErrors.length} file${pdfUploadErrors.length === 1 ? "" : "s"} could not be uploaded. You can select those files again to retry.`;
        } finally {
          pdfUploading = false;
          renderPdfSection({ resetForTicker: false });
          syncUploadControls();
          updateSummaryAndFooter();
        }
      }
    });

    if (form.elements.question) {
      form.elements.question.addEventListener("input", () => highlightPreset(""));
    }

    form.elements.ticker.addEventListener("input", () => {
      const sym = currentTicker();
      if (sym !== lastFilteredTicker) {
        lastFilteredTicker = sym;
        for (const chip of form.querySelectorAll("[data-pick-ticker]")) {
          chip.classList.toggle("is-selected", chip.dataset.pickTicker === sym);
        }
        renderPdfSection({ resetForTicker: true });
        renderWebSources({ resetWebSelection: true });
        updateSummaryAndFooter();
      }
    });

    form.onsubmit = (e) => {
      e.preventDefault();
      if (pdfUploading || webUploading || workflowStarting) return;
      formTask(form, async () => {
        const f = new FormData(form);
        workflowStarting = true;
        const feedback = form.querySelector(".wf-submit-status");
        const submit = form.querySelector('[type="submit"]');
        const originalLabel = submit.textContent;
        feedback.hidden = false;
        feedback.setAttribute("role", "status");
        feedback.classList.add("progress-pulse", "shimmer-text");
        feedback.textContent = "Preparing your selected sources. The agent has not started yet…";
        submit.textContent = `Preparing ${kind}…`;
        syncUploadControls();
        try {
          const data = Object.fromEntries(f);
          data.kind = kind;
          if (fresh) {
            data.fresh_brief = true;
            data.expected_brief_hash = settings.expectedBriefHash;
          }
          data.web = f.has("web");
          Object.assign(data, picker.get());
          if (charts.context() && data.ticker?.toUpperCase() === state.ticker) data.chart = charts.context();
          data.attachments = f.getAll("pdf").map((path) => ({ path }));
          if (isBriefOrReview && data.depth === "panel") {
            data.roles = Object.fromEntries(["bull", "bear", "risk"].map((r) => [r, data[r]]));
            data.role_models = Object.fromEntries(
              Object.entries(rolePickers).map(([r, p]) => [r, p.get().model]),
            );
            data.role_efforts = Object.fromEntries(
              Object.entries(rolePickers).map(([r, p]) => [r, p.get().effort]),
            );
          }
          const job = await api("/api/jobs", data);
          $("#modal").close();
          showJob(job);
        } catch (err) {
          const reason = /Context exceeds|Fact pack is too large/i.test(err.message || "")
            ? "The selected sources contain too much text to send together. Uncheck one or more sources, then try again. Your files are still saved."
            : err.message || String(err);
          feedback.setAttribute("role", "alert");
          feedback.textContent = `${kind[0].toUpperCase() + kind.slice(1)} didn’t start. ${reason}`;
        } finally {
          workflowStarting = false;
          feedback.classList.remove("progress-pulse", "shimmer-text");
          submit.textContent = originalLabel;
          syncUploadControls();
        }
      });
    };
  }
  return { open: workflowForm };
}
