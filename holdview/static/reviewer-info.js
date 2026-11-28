const purposes = {
  bull: "Make the strongest supported case for keeping or adding shares, and acknowledge evidence against it.",
  bear: "Make the strongest supported case for reducing, selling or waiting, without manufacturing a bearish conclusion.",
  risk: "Check concentration, account placement, tax lots and missing information. A review flag is not a trade order.",
  synthesis:
    "Compare the independent reviews, explain agreements and disagreements, and frame the decision.",
};

export function reviewerIdentity(record, role) {
  const call = record.agent_calls?.[role];
  const actual = (record.models || record.agents || []).find(
    (model) => model.role === role,
  );
  return {
    call,
    actual,
    agent: actual?.agent || call?.agent || "Not recorded",
    model:
      actual?.model ||
      (call
        ? call.requested_model
          ? `${call.requested_model} (requested)`
          : "CLI default · model not reported yet"
        : "Not recorded"),
  };
}

export function reviewerInfo({ record, role, esc, button }) {
  const { call, actual, agent, model } = reviewerIdentity(record, role);
  const context = record.provenance || record;
  const sources = new Map();
  for (const source of context.attachments || []) {
    if (!sources.has(source.path))
      sources.set(source.path, { ...source, pages: new Set(), whole: false });
    const item = sources.get(source.path);
    if (source.page) item.pages.add(source.page);
    else item.whole = true;
  }
  const sourceList = [...sources.values()]
    .map((source) => {
      const name = esc(source.name || source.path.split("/").at(-1));
      const pages = source.whole
        ? "whole document"
        : "pages " + [...source.pages].sort((a, b) => a - b).join(", ");
      const date = source.captured
        ? "Captured " + source.captured.slice(0, 10)
        : source.report_date || "Report date not recorded";
      return `<li>${source.path.startsWith("research/") ? `<a href="${esc(source.path)}${source.whole ? "" : "#page=" + Math.min(...source.pages)}">${name}</a>` : name}<small>${esc(date)} · ${esc(source.captured ? "prepared source note; section dates vary" : pages)}</small></li>`;
    })
    .join("");
  const agentName =
    agent === "Not recorded" ? agent : agent[0].toUpperCase() + agent.slice(1);
  return `<details class="reviewer-info" data-info-key="${esc(role)}"><summary>Agent details</summary>
    <dl><dt>Agent</dt><dd>${esc(agentName)}</dd><dt>Model</dt><dd>${esc(model)}</dd><dt>Reasoning</dt><dd>${esc(call ? call.effort || "CLI default · level not recorded" : "Not recorded")}</dd><dt>Web research</dt><dd>${call?.web_used === true ? "Used" : call ? (call.web ? "Allowed · use not recorded" : "Disabled") : "Setting not recorded"}</dd></dl>
    <p class="reviewer-purpose">${esc(purposes[role] || "Answer the requested research question.")}</p>
    ${record.focus ? `<details data-info-key="${esc(role)}-focus"><summary>Your research focus</summary><p>${esc(record.focus)}</p></details>` : ""}
    <details data-info-key="${esc(role)}-task"><summary>Task prompt</summary>${call?.task ? `<pre>${esc(call.task)}</pre>` : "<p>The exact task prompt was not saved for this older run.</p>"}</details>
    <details data-info-key="${esc(role)}-instructions"><summary>Shared writing and safety instructions</summary>${record.agent_instructions ? `<pre>${esc(record.agent_instructions)}</pre>` : "<p>The exact shared instructions were not saved for this older run.</p>"}</details>
    <details data-info-key="${esc(role)}-context"><summary>Context and sources</summary><p>All three reviewers start from the same saved portfolio facts and sources. They do not see each other’s responses. The summary agent receives their completed reviews.</p><div class="markdown reviewer-source-list">${sourceList ? `<ul>${sourceList}</ul>` : "<p>No original PDFs attached to this run.</p>"}</div>${context.evidence ? button("Open saved context", "file", `data-path="${esc(context.evidence)}"`) : "<p>The saved context is unavailable.</p>"}</details>
    ${!actual && call ? '<p class="help">The actual model is shown when this reviewer finishes.</p>' : ""}
  </details>`;
}
