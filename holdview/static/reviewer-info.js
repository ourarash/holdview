const inspections = new Map();
const purposes = {
  bull: "Make the strongest supported case for keeping or adding shares, and acknowledge evidence against it.",
  bear: "Make the strongest supported case for reducing, selling or waiting, without manufacturing a bearish conclusion.",
  risk: "Check concentration, account placement, tax lots and missing information. A review flag is not a trade order.",
  synthesis: "Compare the independent reviews, explain agreements and disagreements, and frame the decision.",
  answer: "Bring the research together into one clear, source-linked investment brief. Explain the thesis, risks and what would change the view.",
  figures: "Choose useful excerpts from the selected PDFs, then check each crop against its original page before embedding it.",
};

export function reviewerIdentity(record, role) {
  const call = record.agent_calls?.[role];
  const actual = (record.models || record.agents || []).findLast((model) => model.role === role);
  return {
    call,
    actual,
    agent: actual?.agent || call?.agent || "Not recorded",
    model:
      actual?.model || call?.reported_model ||
      (call
        ? call.requested_model
          ? `${call.requested_model} (requested)`
          : "CLI default · model not reported yet"
        : "Not recorded"),
  };
}

export function reviewerSummary(record) {
  const rows = ["bull", "bear", "risk"]
    .map((role) => {
      const { agent, model } = reviewerIdentity(record, role);
      return { role, agent, text: `${agent}${model === "Not recorded" ? "" : " · " + model}` };
    })
    .filter((row) => row.agent !== "Not recorded");
  if (!rows.length) return "Reviewers not recorded";
  return new Set(rows.map((row) => row.text)).size === 1
    ? rows[0].text
    : rows.map((row) => `${row.role[0].toUpperCase() + row.role.slice(1)}: ${row.text}`).join(" / ");
}

export function reviewerInfo({ record, role, esc, button }) {
  const retained = record.retained_contexts?.[role];
  if (retained) record = { ...record, ...retained, provenance: retained };
  const { call, actual, agent, model } = reviewerIdentity(record, role);
  const context = record.provenance || record;
  const sources = new Map();
  for (const source of context.attachments || []) {
    if (!sources.has(source.path)) sources.set(source.path, { ...source, pages: new Set(), whole: false });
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
      return (
        `<li>` +
        `${
          source.path.startsWith("research/")
            ? `<a href="${esc(source.path)}${source.whole ? "" : "#page=" + Math.min(...source.pages)}">${name}</a>`
            : name
        }` +
        `<small>` +
        `${esc(date)}` +
        ` · ` +
        `${esc(source.captured ? "prepared source note; section dates vary" : pages)}` +
        `</small></li>`
      );
    })
    .join("");
  const agentName = agent === "Not recorded" ? agent : agent[0].toUpperCase() + agent.slice(1);
  const key = (record.id || record.path || context.evidence || "current") + ":" + role;
  const web =
    call?.web_used === true || record.web_research?.observed_roles?.includes(role)
      ? "Used by this reviewer"
      : call?.web === false || record.web_research?.allowed === false
        ? "Disabled"
        : record.web_research?.used === true
          ? "Used in this run; this reviewer's use was not recorded"
          : call?.web
            ? "Allowed · use not recorded"
            : "Not recorded";
  const identity =
    `<dl><dt>Agent</dt><dd>` +
    `${esc(agentName)}` +
    `</dd><dt>Model</dt><dd>` +
    `${esc(model)}` +
    `</dd><dt>Reasoning</dt><dd>` +
    `${esc(call?.effort || "CLI default · level not recorded")}` +
    `</dd><dt>Web research</dt><dd>` +
    `${esc(web)}` +
    `</dd></dl>`;
  inspections.set(key, {
    title: (role === 'answer' && record.kind === 'brief' ? 'Final brief' : role[0].toUpperCase() + role.slice(1)) + " run details",
    body:
      `${identity}` +
      `<details><summary>Read the exact task prompt</summary><pre>` +
      `${esc(call?.task || (call?.status === 'waiting' ? 'This role has not started. Its exact task will appear when it starts.' : "The exact task prompt was not saved for this older run."))}` +
      `</pre></details>${(call?.previous_calls || []).map((previous) => `<details><summary>Earlier task in this step</summary><pre>${esc(previous.task)}</pre></details>`).join('')}<details><summary>Read shared instructions</summary><pre>` +
      `${esc(record.agent_instructions || "The exact instructions were not saved for this older run.")}` +
      `</pre></details><h3>Context and sources</h3><div class="markdown">` +
      `${sourceList ? `<ul>${sourceList}</ul>` : "<p>No original documents were recorded.</p>"}` +
      `</div>` +
      `${
        context.evidence ? button("Open saved context", "file", `data-path="${esc(context.evidence)}"`) : ""
      }`,
  });
  return (
    `<details class="reviewer-info" data-info-key="` +
    `${esc(role)}` +
    `"><summary>Agent details</summary>` +
    `${
      retained
        ? `<p class="help">Retained analysis · earlier facts from ${esc(retained.created || "date unavailable")}.</p>`
        : ""
    }` +
    `${identity}` +
    `<p class="reviewer-purpose">` +
      `${esc(purposes[role] || "Explain the supplied research and its evidence.")}` +
    `</p>` +
    `${button("Inspect run details", "inspect-reviewer", `data-inspection="${esc(key)}"`)}` +
    `</details>`
  );
}

export function reviewerInspection(key) {
  return inspections.get(key);
}
