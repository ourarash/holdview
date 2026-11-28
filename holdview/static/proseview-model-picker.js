// Reused from Proseview (MIT). Only application naming was adapted.
function elementWith(className, text) {
  const el = document.createElement("span");
  el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}
// Shared model controls and the Group composer. Agent identity and conversation
// state remain separate; the rendered model options are common to both chats.
export function renderChatModelOptions(config) {
  var catalog = config.catalog,
    selection = config.selection,
    list = config.list,
    efforts = config.efforts;
  if (!catalog || !list) return;
  // Choosing anything rebuilds both rows, which would drop a keyboard
  // user back to the document. Remember where they were standing.
  var active = list.parentElement.contains(document.activeElement)
    ? document.activeElement
    : null;
  var restore =
    active &&
    active.dataset &&
    (active.dataset.discussModel !== undefined
      ? { kind: "model", id: active.dataset.discussModel }
      : active.dataset.discussEffort
        ? { kind: "effort", id: active.dataset.discussEffort }
        : null);
  list.replaceChildren();
  var rows = [
    {
      id: "",
      label: config.inheritLabel || "Follow " + config.agentLabel + " settings",
      description:
        config.inheritDescription ||
        (catalog.default.label
          ? catalog.default.label +
            (catalog.default.effort ? " · " + catalog.default.effort : "") +
            ", from " +
            (catalog.default.source || "your own configuration")
          : catalog.default.source ||
            "Whatever this agent is configured to use"),
      badge: "Default",
    },
  ].concat(catalog.models || []);
  rows.forEach(function (row) {
    var option = document.createElement("button");
    option.type = "button";
    option.className = "discuss-model-option";
    option.setAttribute("role", "radio");
    var checked = (row.id || "") === selection.model;
    option.setAttribute("aria-checked", checked ? "true" : "false");
    option.appendChild(
      elementWith("discuss-model-option-tick", checked ? "●" : ""),
    );
    var body = document.createElement("span");
    body.style.minWidth = "0";
    var name = document.createElement("strong");
    name.textContent = row.label || row.id;
    body.appendChild(name);
    body.appendChild(elementWith("", row.description || ""));
    option.appendChild(body);
    if (row.badge)
      option.appendChild(elementWith("discuss-model-badge", row.badge));
    else if (row.retiring)
      option.appendChild(
        elementWith("discuss-model-badge retiring", "Retiring"),
      );
    else option.appendChild(document.createElement("span"));
    option.dataset.discussModel = row.id || "";
    option.onclick = function () {
      config.chooseModel(row.id || "");
    };
    list.appendChild(option);
  });
  var ladder = selection.model
    ? discussModelEfforts(catalog, selection.model)
    : [];
  var describedBy = null;
  efforts.replaceChildren();
  // Always the full union, with this model's missing rungs greyed
  // out: a row that silently loses its top entries hides the reason
  // a cheaper model cannot think as hard.
  discussModelEffortUnion(catalog).forEach(function (entry) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "discuss-model-effort-option";
    button.textContent = entry.id;
    var supported = !ladder.length
      ? false
      : ladder.some(function (row) {
          return row.id === entry.id;
        });
    button.disabled = !supported;
    var active = supported && selection.effort === entry.id;
    button.setAttribute("aria-pressed", active ? "true" : "false");
    if (active) describedBy = entry.description || "";
    if (entry.description) button.title = entry.description;
    button.dataset.discussEffort = entry.id;
    button.onclick = function () {
      config.chooseEffort(entry.id);
    };
    efforts.appendChild(button);
  });
  if (restore) {
    var again =
      restore.kind === "model"
        ? list.querySelector(
            '[data-discuss-model="' + CSS.escape(restore.id) + '"]',
          )
        : efforts.querySelector(
            '[data-discuss-effort="' +
              CSS.escape(restore.id) +
              '"]:not(:disabled)',
          );
    if (again) again.focus();
  }
  config.description.textContent = selection.model
    ? describedBy || "Model default"
    : config.inheritEffortDescription ||
      "Set by your " + config.agentLabel + " configuration";
  var foot = config.foot;
  if (config.note) {
    foot.textContent = config.note;
    foot.dataset.kind = "warning";
  } else {
    foot.dataset.kind = "info";
    foot.textContent =
      config.footNote ||
      (selection.model
        ? "Pinned to this conversation, from your next message on."
        : "Holdview sends no model, so " +
          config.agentLabel +
          " uses its own configuration.");
  }
}

function discussModelRow(catalog, modelId) {
  if (!catalog || !modelId) return null;
  var rows = catalog.models || [];
  for (var i = 0; i < rows.length; i++) {
    if (rows[i].id === modelId) return rows[i];
  }
  return null;
}

function discussModelEfforts(catalog, modelId) {
  var row = discussModelRow(catalog, modelId);
  return (row && row.efforts) || [];
}

function discussModelEffortUnion(catalog) {
  var seen = Object.create(null);
  var union = [];
  (catalog.models || []).forEach(function (row) {
    (row.efforts || []).forEach(function (entry) {
      if (seen[entry.id]) return;
      seen[entry.id] = true;
      union.push(entry);
    });
  });
  return union;
}
