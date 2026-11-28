import { mountModelPicker } from "./workflow-models.js";
import { sourcePreparation } from "./source-prep.js";

export function setupWorkflowUI(host) {
  const { state, api, esc, modal, field, select, agentOptions, agentUI, charts, formTask, showJob } = host;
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
    const prefs = review || kind === "brief" ? state.data[kind + "_defaults"] || {} : {};
    const defaultAgent =
      prefs.agent || (["codex", "claude", "agy"].includes(state.agent) ? state.agent : "codex");
    const docs = state.data.research;
    const body = modal(
      kind === "brief"
        ? `${state.data.files.some((f) => f.path === `briefs/${ticker}.md`) ? "Update" : "Create"} ${ticker ? esc(ticker) + " " : ""}investment brief`
        : names[kind] || kind,
      `<form id="workflowForm">` +
        `${
          kind === "brief"
            ? `<div class="brief-explanation"><p><strong>A saved research note you can keep updating.</strong>` +
              ` One AI agent brings together what the company does, recent results, reasons you might own it,` +
              ` risks and what would make you reconsider.</p><p class="help">Choose PDFs below and enable web` +
              ` research if you want fresh sources. Your saved brief, report digests, portfolio facts and` +
              ` cached filing links are included. After you click <b>Start brief</b>, the agent writes a` +
              ` source-linked note and saves it in the Brief tab. You can edit it afterward; updates preserve` +
              ` a previous version.</p></div>`
            : ""
        }` +
        `<div class="form-grid">` +
        `${
          ["review", "brief", "signal", "transcript"].includes(kind)
            ? field("Ticker", "ticker", "text", ticker, "required")
            : field("Ticker (optional)", "ticker", "text", ticker)
        }` +
        `${select("Agent / synthesis agent", "agent", agentOptions(), defaultAgent)}` +
        `<div id="workflowModel"></div><label class="form-field wide">` +
        `${
          kind === "transcript"
            ? "Quarter or focus (optional; defaults to the latest original IR transcript)"
            : "Question or research focus"
        }` +
        `<textarea name="question" rows="3" ` +
        `${group ? "required" : ""}` +
        `></textarea></label>` +
        "".concat(
          review
            ? ["bull", "bear", "risk"]
                .map(
                  (r) =>
                    `<div>` +
                    "".concat(
                      select(
                        r[0].toUpperCase() + r.slice(1) + " agent",
                        r,
                        agentOptions(),
                        prefs.roles?.[r] || defaultAgent,
                      ),
                    ) +
                    `<div id="workflowModel-` +
                    "".concat(r) +
                    `"></div></div>`,
                )
                .join("")
            : "",
        ) +
        `<label class="form-field"><span><input name="web" type="checkbox" ` +
        `${
          (review || kind === "brief" ? prefs.web : ["transcript", "investigation"].includes(kind))
            ? "checked"
            : ""
        }` +
        `> Allow web research</span></label></div>` +
        "".concat(
          docs.length
            ? `<details ` +
                "".concat(kind === "digest" ? "open" : "") +
                `><summary>Attach original research</summary>` +
                "".concat(
                  docs
                    .map(
                      (d) =>
                        `<label class="form-field"><span><input type="checkbox" name="pdf" value="` +
                        "".concat(esc(d.path)) +
                        `" ` +
                        "".concat(
                          (kind === "digest" &&
                            (state.selectedReports === undefined ||
                              state.selectedReports.includes(d.path))) ||
                            (["brief", "review"].includes(kind) &&
                              state.data.evidence_sources?.some(
                                (s) => s.ticker === ticker && s.path === d.path,
                              ))
                            ? "checked"
                            : "",
                        ) +
                        `> ` +
                        "".concat(esc(d.name)) +
                        ` (` +
                        "".concat(d.pages) +
                        ` pages)</span></label>`,
                    )
                    .join(""),
                ) +
                `</details>`
            : "",
        ) +
        `<p class="help">` +
        `${
          ["brief", "review"].includes(kind)
            ? "Confirmed PDFs are preselected; you can change them above. "
            : ""
        }` +
        `Your policy, holdings, brief, digests, journal` +
        `${charts.context() ? " and current chart" : ""}` +
        ` are frozen with this run.</p><button class="primary-pill" type="submit">Start ` +
        `${kind}` +
        `</button></form>`,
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
      defaults.innerHTML =
        `<p class="help" id="workflowDefaultsSummary">` +
        `${
          review
            ? ["bull", "bear", "risk"]
                .map((role) =>
                  esc(
                    role[0].toUpperCase() +
                      role.slice(1) +
                      ": " +
                      (prefs.roles?.[role] || defaultAgent) +
                      " · " +
                      (prefs.role_models?.[role] || "CLI default"),
                  ),
                )
                .join("<br>")
            : esc(defaultAgent + " · CLI default")
        }` +
        `</p>`;
      defaults.append(webField);
      grid.before(tickerField, defaults, customize);
      customize.append(grid);
    }
    let picker;
    const rolePickers = {};
    function renderDefaults() {
      const target = $("#workflowDefaultsSummary"),
        form = $("#workflowForm");
      if (!target || !picker) return;
      target.textContent = review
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
            .join(" · ")
        : form.elements.agent.value +
          " · " +
          (picker.get().model || "CLI default") +
          (picker.get().effort ? " · " + picker.get().effort : "");
    }
    picker = mountModelPicker($("#workflowModel"), {
      api,
      agent: defaultAgent,
      model: prefs.model || "",
      effort: prefs.effort || "",
      label: review ? "synthesis" : kind,
      onChange: renderDefaults,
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
          workflow: kind,
          esc,
        }));
      renderSources();
      form.elements.ticker.addEventListener("change", () => {
        renderSources();
        for (const box of form.querySelectorAll("input[name=pdf]:not(.source-preparation input)"))
          box.checked = !!state.data.evidence_sources?.some(
            (s) => s.ticker === form.elements.ticker.value.trim().toUpperCase() && s.path === box.value,
          );
      });
    }
    $("#workflowForm").elements.agent.onchange = (e) => picker.setAgent(e.target.value);
    if (review)
      for (const role of ["bull", "bear", "risk"]) {
        rolePickers[role] = mountModelPicker($("#workflowModel-" + role), {
          api,
          agent: prefs.roles?.[role] || defaultAgent,
          model: prefs.role_models?.[role] || "",
          effort: prefs.role_efforts?.[role] || "",
          label: role,
          onChange: renderDefaults,
        });
        $("#workflowForm").elements[role].onchange = (e) => rolePickers[role].setAgent(e.target.value);
      }
    renderDefaults();
    $("#workflowForm").onsubmit = (e) => {
      e.preventDefault();
      const form = e.target;
      formTask(form, async () => {
        const f = new FormData(form);
        const data = Object.fromEntries(f);
        data.kind = kind;
        data.web = f.has("web");
        Object.assign(data, picker.get());
        if (charts.context() && data.ticker?.toUpperCase() === state.ticker) data.chart = charts.context();
        data.attachments = f.getAll("pdf").map((path) => ({ path }));
        if (review) data.roles = Object.fromEntries(["bull", "bear", "risk"].map((r) => [r, data[r]]));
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
