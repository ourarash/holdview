import { renderChatModelOptions } from "./proseview-model-picker.js";

// The same provider-reported choices used by the chat and Group dock.
export function mountModelPicker(
  root,
  { api, agent, label = "workflow", model = "", effort = "", onChange = () => {} },
) {
  let provider = agent,
    selection = { model, effort },
    catalog,
    sequence = 0;
  root.classList.add("workflow-model-slot");
  root.innerHTML =
    `<button class="chart-tool-button workflow-model-button" type="button" aria-label="Choose ` +
    `${label}` +
    ` model" aria-expanded="false">Model · CLI default</button><div class="workflow-model-panel"` +
    ` hidden><strong>Model</strong><div class="discuss-model-list" role="radiogroup" aria-label="` +
    `${label}` +
    ` model"></div><strong>Reasoning effort</strong><div class="discuss-model-efforts"></div><p` +
    ` class="model-description help"></p><p class="model-foot help"></p></div>`;
  const button = root.querySelector("button"),
    panel = root.querySelector(".workflow-model-panel");
  function paint(note = "") {
    const row = catalog?.models.find((m) => m.id === selection.model);
    button.textContent =
      (row?.label || selection.model || "CLI default") + (selection.effort ? " · " + selection.effort : "");
    if (!catalog) return;
    renderChatModelOptions({
      catalog,
      selection,
      agentLabel: provider,
      list: root.querySelector(".discuss-model-list"),
      efforts: root.querySelector(".discuss-model-efforts"),
      description: root.querySelector(".model-description"),
      foot: root.querySelector(".model-foot"),
      note,
      footNote: "Applies to this workflow run.",
      chooseModel(id) {
        selection.model = id;
        selection.effort = catalog.models.find((m) => m.id === id)?.default_effort || "";
        paint();
        onChange();
      },
      chooseEffort(id) {
        selection.effort = id;
        paint();
        onChange();
      },
    });
  }
  button.onclick = async () => {
    panel.hidden = !panel.hidden;
    button.setAttribute("aria-expanded", String(!panel.hidden));
    if (panel.hidden) return;
    const request = ++sequence;
    try {
      const result = await api("/api/agents/models?agent=" + provider);
      if (request !== sequence || !root.isConnected) return;
      catalog = result.catalog;
      paint();
    } catch (e) {
      root.querySelector(".model-foot").textContent = e.message + " CLI default is available.";
    }
  };
  root.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.stopPropagation();
      panel.hidden = true;
      button.setAttribute("aria-expanded", "false");
      button.focus();
    }
  });
  paint();
  return {
    get: () => ({ ...selection }),
    setAgent(value) {
      provider = value;
      selection = { model: "", effort: "" };
      catalog = null;
      sequence++;
      panel.hidden = true;
      button.setAttribute("aria-expanded", "false");
      paint();
      onChange();
    },
  };
}
