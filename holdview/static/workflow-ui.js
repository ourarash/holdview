import { mountModelPicker } from "./workflow-models.js";
import { sourcePreparation } from "./source-prep.js";

export function setupWorkflowUI(host) {
  const {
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
  } = host;
  const $ = (selector) => document.querySelector(selector);
  function workflowForm(kind, ticker = "") {
    if (kind === "group") return agentUI.openGroup();
    const review = kind === "review",
      group = kind === "group";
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
    const prefs = review ? state.data.review_defaults || {} : {};
    const defaultAgent =
      prefs.agent ||
      (["codex", "claude", "agy"].includes(state.agent)
        ? state.agent
        : "codex");
    const docs = state.data.research;
    const body = modal(
      names[kind] || kind,
      `<form id="workflowForm"><div class="form-grid">${["review", "brief", "signal", "transcript"].includes(kind) ? field("Ticker", "ticker", "text", ticker, "required") : field("Ticker (optional)", "ticker", "text", ticker)}${select("Agent / synthesis agent", "agent", agentOptions(), defaultAgent)}<div id="workflowModel"></div><label class="form-field wide">${kind === "transcript" ? "Quarter or focus (optional; defaults to the latest original IR transcript)" : "Question or research focus"}<textarea name="question" rows="3" ${group ? "required" : ""}></textarea></label>${review ? ["bull", "bear", "risk"].map((r) => `<div>${select(r[0].toUpperCase() + r.slice(1) + " agent", r, agentOptions(), prefs.roles?.[r] || defaultAgent)}<div id="workflowModel-${r}"></div></div>`).join("") : ""}<label class="form-field"><span><input name="web" type="checkbox" ${(review ? prefs.web : ["brief", "transcript", "investigation"].includes(kind)) ? "checked" : ""}> Allow web research</span></label></div>${docs.length ? `<details ${kind === "digest" ? "open" : ""}><summary>Attach original research</summary>${docs.map((d) => `<label class="form-field"><span><input type="checkbox" name="pdf" value="${esc(d.path)}" ${kind === "digest" && (state.selectedReports === undefined || state.selectedReports.includes(d.path)) ? "checked" : ""}> ${esc(d.name)} (${d.pages} pages)</span></label>`).join("")}</details>` : ""}<p class="help">Your policy, holdings, brief, digests, journal${charts.context() ? " and current chart" : ""} are frozen with this run.</p><button class="primary-pill" type="submit">Start ${kind}</button></form>`,
    );
    if (review || kind === "brief") {
      const form = $("#workflowForm"),
        grid = form.querySelector(".form-grid");
      const customize = document.createElement("details");
      customize.className = "workflow-customize";
      customize.innerHTML = "<summary>Customize</summary>";
      const tickerField = form.elements.ticker.closest("label");
      const webField = form.elements.web.closest("label");
      const defaults = document.createElement("div");
      defaults.className = "workflow-defaults";
      defaults.innerHTML = `<p class="help">${review ? ["bull", "bear", "risk"].map((role) => esc(role[0].toUpperCase() + role.slice(1) + ": " + (prefs.roles?.[role] || defaultAgent) + " · " + (prefs.role_models?.[role] || "CLI default"))).join("<br>") : esc(defaultAgent + " · CLI default")}</p>`;
      defaults.append(webField);
      grid.before(tickerField, defaults, customize);
      customize.append(grid);
    }
    const picker = mountModelPicker($("#workflowModel"), {
      api,
      agent: defaultAgent,
      model: prefs.model || "",
      effort: prefs.effort || "",
      label: review ? "synthesis" : kind,
    });
    if (review || kind === "brief") {
      const form = $("#workflowForm");
      const sourceSlot = document.createElement("section");
      sourceSlot.className = "source-preparation";
      form.querySelector("button[type=submit]").before(sourceSlot);
      const renderSources = () =>
        (sourceSlot.innerHTML = sourcePreparation({
          sources: state.data.web_sources,
          ticker: form.elements.ticker.value,
          esc,
        }));
      renderSources();
      form.elements.ticker.addEventListener("change", renderSources);
    }
    $("#workflowForm").elements.agent.onchange = (e) =>
      picker.setAgent(e.target.value);
    const rolePickers = {};
    if (review)
      for (const role of ["bull", "bear", "risk"]) {
        rolePickers[role] = mountModelPicker($("#workflowModel-" + role), {
          api,
          agent: prefs.roles?.[role] || defaultAgent,
          model: prefs.role_models?.[role] || "",
          effort: prefs.role_efforts?.[role] || "",
          label: role,
        });
        $("#workflowForm").elements[role].onchange = (e) =>
          rolePickers[role].setAgent(e.target.value);
      }
    $("#workflowForm").onsubmit = (e) => {
      e.preventDefault();
      const form = e.target;
      formTask(form, async () => {
        const f = new FormData(form);
        const data = Object.fromEntries(f);
        data.kind = kind;
        data.web = f.has("web");
        Object.assign(data, picker.get());
        if (charts.context() && data.ticker?.toUpperCase() === state.ticker)
          data.chart = charts.context();
        data.attachments = f.getAll("pdf").map((path) => ({ path }));
        if (review)
          data.roles = Object.fromEntries(
            ["bull", "bear", "risk"].map((r) => [r, data[r]]),
          );
        if (review) {
          data.role_models = Object.fromEntries(
            Object.entries(rolePickers).map(([r, p]) => [r, p.get().model]),
          );
          data.role_efforts = Object.fromEntries(
            Object.entries(rolePickers).map(([r, p]) => [r, p.get().effort]),
          );
        }
        if (group)
          data.participants = String(data.participants)
            .split(",")
            .map((x) => x.trim());
        const job = await api("/api/jobs", data);
        $("#modal").close();
        showJob(job);
      });
    };
  }
  return { open: workflowForm };
}
