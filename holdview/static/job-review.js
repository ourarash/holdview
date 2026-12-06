import { reviewerInfo, reviewerIdentity } from "./reviewer-info.js";
import { evidenceLabels } from "./evidence-labels.js";
import { briefReader, bindBriefReader } from "./brief-reader.js";

const views = new WeakMap();
const activeRun = (job) => ["queued", "running"].includes(job.status);
const purposes = {
  bull: "Case for holding or adding · tests the strongest reasons to own the stock.",
  bear: "Risks to the thesis · challenges the case and looks for reasons it could fail.",
  risk: "Portfolio risk · checks financial exposure, concentration and reasons to reconsider.",
  synthesis: "Decision summary · compares the perspectives and explains what matters for your decision.",
  answer: "Final brief · brings the evidence and perspectives together into your saved research note.",
  figures: "Source figures · chooses useful PDF excerpts, then checks the crops against the original pages.",
};
export const roleName = (role, job) => ({bull:"Bull", bear:"Bear", risk:"Risk", synthesis:"Decision summary", figures:"Source figures", answer:job.kind === "brief" ? "Final brief" : "Answer"})[role] || role;

export function jobRoles(job) {
  if (job.roles?.length) return job.roles;
  const recorded = [...(job.models || []).map((m) => m.role), ...Object.keys(job.agent_calls || {}), ...Object.keys(job.drafts || {})];
  const panel = job.depth === "panel" || recorded.some((r) => ["bull", "bear", "risk"].includes(r)) || (job.kind === "review" && job.depth !== "single");
  return [...(panel ? ["bull", "bear", "risk"] : []), job.kind === "review" ? "synthesis" : "answer"];
}

export function roleStatus(job, role) {
  const call = job.agent_calls?.[role];
  if (call?.status === "incomplete") return "Needs attention";
  if (role === 'figures' && job.source_figures) {
    if (['cancelled', 'interrupted'].includes(job.status) && ['waiting', 'working'].includes(job.source_figures.status)) return 'Stopped';
    return ({waiting:'Waiting',working:'Working',completed:'Done',skipped:'Skipped',failed:'Needs attention'})[job.source_figures.status] || 'Waiting';
  }
  if (call?.status === "completed" || (!call?.status && (job.models || []).some((m) => m.role === role))) return "Done";
  if (call?.status === "failed") return "Failed";
  if (call?.status === "stopped" || job.status === "cancelled") return "Stopped";
  if (["failed", "completed", "interrupted"].includes(job.status)) return "Not completed";
  if (call?.status === "waiting" || job.status === "queued") return "Waiting";
  if (["starting", "connecting"].includes(call?.status)) return "Connecting";
  if (["ready", "working"].includes(call?.status) || job.drafts?.[role]) return "Working";
  if (["answer", "synthesis"].includes(role) && jobRoles(job).length > 1) return "Waiting";
  return "Waiting for update";
}

export function duration(ms) {
  const seconds = Math.max(0, Math.floor(ms / 1000));
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;
}

function recordedActivities(job) {
  if (job.activities?.length) return job.activities;
  const grouped = new Map();
  for (const [i, raw] of (job.progress || []).entries()) {
    const line = String(raw).trim();
    const match = line.match(/^([a-z_]+):\s*([\s\S]*)$/);
    const role = match?.[1] || "answer", text = match?.[2] || line;
    const key = role + ":" + text;
    if (grouped.has(key)) grouped.get(key).count++;
    else grouped.set(key, {key:"legacy-" + i, role, kind:"legacy", text, count:1});
  }
  return [...grouped.values()];
}

function safeUrl(value) {
  try { const url = new URL(value); return ["https:", "http:"].includes(url.protocol) ? url.href : ""; } catch { return ""; }
}

function resultsList(results, esc) {
  return (Array.isArray(results) ? results : []).filter((r) => r && typeof r === "object").map((row) => {
    const url = safeUrl(row.url || row.link || row.source?.url);
    if (!url) return "";
    return `<li><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(row.title || row.name || url)}</a>${row.snippet || row.description ? `<p>${esc(row.snippet || row.description)}</p>` : ""}</li>`;
  }).join("");
}

function activityItem(item, job, esc) {
  if(job.kind==='brief' && item.role==='answer' && item.text) item={...item,text:item.text.replace(/```holdview-overview\s*\n[\s\S]*?(?:```|$)/g,'').trim()};
  const queries = item.queries?.length ? item.queries : item.query ? [item.query] : [];
  const web = ["webSearch", "webFetch"].includes(item.kind);
  const legacyWeb = item.kind === "legacy" && /^(webSearch|webFetch)$/.test(item.text);
  const title = ({webSearch:"Web search",webFetch:item.action === "findInPage" ? "Find text on a page" : "Read a web page",message:"Agent update",progress:"Provider update",error:"Agent error",warning:"Agent notice",commandExecution:"Command activity",fileChange:"File activity"})[item.kind] || (legacyWeb ? `Web search observed${item.count > 1 ? ` · ${item.count} steps` : ""}` : item.kind === "legacy" ? "Recorded activity" : "Run update");
  const links = resultsList(item.results, esc);
  const url = safeUrl(item.url);
  const status = ({completed:"Finished",complete:"Finished",running:"In progress",inProgress:"In progress",failed:"Failed",cancelled:"Stopped"})[item.status] || "";
  return `<li class="job-activity-item"><div class="job-activity-heading"><strong>${esc(roleName(item.role, job))} · ${esc(title)}</strong><span>${item.at ? `<time datetime="${esc(item.at)}">${esc(new Date(item.at).toLocaleTimeString([], {hour:"numeric",minute:"2-digit",second:"2-digit"}))}</time>` : ""}${status ? ` · ${status}` : ""}</span></div>` +
    (queries.length && item.kind !== "webFetch" ? `<ul class="job-search-queries">${queries.map((q) => `<li>${esc(q)}</li>`).join("")}</ul>` : "") +
    (url ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(url)}</a>` : "") +
    (item.pattern ? `<p>Find: ${esc(item.pattern)}</p>` : "") +
    (item.text && !legacyWeb ? item.text.length > 320 ? `<details data-activity-detail="${esc(item.key)}:text"><summary>Read agent update</summary><p class="job-activity-text">${esc(item.text)}</p></details>` : `<p class="job-activity-text">${esc(item.text.trim() === "Thinking" ? "The provider reported work in progress." : item.text)}</p>` : "") +
    (item.path ? `<p>File: ${esc(item.path)}</p>` : "") +
    (item.command ? `<details data-activity-detail="${esc(item.key)}:command"><summary>Command reported by the provider</summary><pre>${esc(item.command)}</pre></details>` : "") +
    (links ? `<ul class="job-search-results">${links}</ul>` : "") +
    (item.output ? `<details data-activity-detail="${esc(item.key)}:output"><summary>Read provider output</summary><pre>${esc(item.output)}</pre>${item.output_truncated ? '<p class="help">Preview shortened. Download the full activity record for the reported output.</p>' : ""}</details>` : "") +
    (web && !links && !item.output ? '<p class="help">The provider has not supplied a result list for this step. Its findings may appear in the response.</p>' : "") +
    `</li>`;
}

export function renderJobReviewers(target, job, {esc, button, markdown}) {
  if (!["review", "brief"].includes(job.kind)) return;
  const roles = jobRoles(job);
  let view = views.get(target);
  if (!view || view.roles.join() !== roles.join()) {
    view = {roles, active:"overview", signatures:new Map()};
    views.set(target, view);
    target.classList.add("job-workspace");
    target.innerHTML = `<div class="job-role-tabs" role="tablist" aria-label="Research perspectives">` +
      ["overview", ...roles].map((role) => `<button type="button" role="tab" id="job-tab-${role}" aria-controls="job-panel-${role}" data-role-tab="${role}">${({overview:"Overview",bull:"Bull · Case for holding",bear:"Bear · Thesis risks",risk:"Risk · Portfolio"})[role] || esc(roleName(role, job))}<small data-tab-status="${role}"></small></button>`).join("") + `</div>` +
      `<section id="job-panel-overview" role="tabpanel" aria-labelledby="job-tab-overview"><h3>Where things stand</h3><p class="help">${roles.includes('bull') ? "Three perspectives work independently. The final writer then combines their responses." : "One agent is preparing a balanced response from your selected evidence."}${roles.includes('figures') ? " Then the author chooses and checks useful PDF excerpts automatically." : ""}</p><div class="job-role-overview"></div></section>` +
      roles.map((role) => `<section class="job-reviewer" id="job-panel-${role}" role="tabpanel" aria-labelledby="job-tab-${role}" hidden><div class="job-reviewer-heading"><h3>${esc(roleName(role, job))}</h3><span class="badge badge-neutral" data-role-status="${role}"></span></div><p class="job-role-purpose">${esc(purposes[role])}</p><p class="job-reviewer-model" data-role-identity="${role}"></p><p class="help" data-role-timing="${role}"></p><div data-role-info="${role}"></div><details class="reviewer-draft" data-info-key="${role}-draft"><summary data-draft-title="${role}">Read response</summary><div data-job-draft="${role}" class="markdown"></div></details></section>`).join("") +
      `<section class="job-activity-card"><div class="job-reviewer-heading"><h3 data-activity-title>Activity log</h3><a class="text-button" href="/api/job/activity?id=${encodeURIComponent(job.id)}" download>Download full record</a></div><p class="help">Reported tool activity and agent updates. Search results show what was returned, not a verification of their claims.</p><ol class="job-activity-list"></ol></section>`;
    target.onclick = (event) => {
      const tab = event.target.closest("[data-role-tab]");
      const jump = event.target.closest("[data-open-role]");
      if (!tab && !jump) return;
      view.active = (tab || jump).dataset[tab ? "roleTab" : "openRole"];
      renderJobReviewers(target, view.job, view.helpers);
    };
    target.onkeydown = (event) => {
      const current = event.target.closest('[role="tab"]');
      if (!current || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const tabs = [...target.querySelectorAll('[role="tab"]')];
      let index = tabs.indexOf(current);
      index = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : (index + (event.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[index].click(); tabs[index].focus();
    };
  }
  view.job = job; view.helpers = {esc, button, markdown};
  for (const tab of target.querySelectorAll("[data-role-tab]")) {
    const selected = tab.dataset.roleTab === view.active;
    tab.setAttribute("aria-selected", String(selected)); tab.tabIndex = selected ? 0 : -1;
    target.querySelector(`#job-panel-${tab.dataset.roleTab}`).hidden = !selected;
  }
  const overview = target.querySelector(".job-role-overview");
  const overviewHtml = roles.map((role) => {
    const {agent, model} = reviewerIdentity(job, role);
    return `<button type="button" class="job-role-step" data-open-role="${role}"><strong>${esc(roleName(role, job))}<span>${esc(roleStatus(job, role))}</span></strong><small>${esc(purposes[role])}</small><small>${esc(agent)} · ${esc(model)}</small></button>`;
  }).join("");
  if (view.signatures.get("overview") !== overviewHtml) {overview.innerHTML = overviewHtml; view.signatures.set("overview", overviewHtml);}
  for (const role of roles) {
    const status = roleStatus(job, role);
    const call = job.agent_calls?.[role];
    target.querySelector(`[data-role-status="${role}"]`).textContent = status;
    target.querySelector(`[data-tab-status="${role}"]`).textContent = status;
    const identity = reviewerIdentity(job, role);
    target.querySelector(`[data-role-identity="${role}"]`).textContent = `${identity.agent} · ${identity.model}`;
    const timing = target.querySelector(`[data-role-timing="${role}"]`);
    timing.textContent = call?.started_at ? `${status === "Done" ? "Took" : "Elapsed"} ${duration(new Date(call.finished_at || job.finished_at || Date.now()) - new Date(call.started_at))}` + (activeRun(job) && call.last_event_at ? ` · Last update ${duration(Date.now() - new Date(call.last_event_at))} ago` : "") : status === "Waiting" && roles.length > 1 && ["answer", "synthesis"].includes(role) ? "Starts when all three perspectives have finished." : status === "Done" ? "Response saved." : "Waiting for a provider update. This older run did not record per-agent timing.";
    const info = target.querySelector(`[data-role-info="${role}"]`);
    const infoSignature = JSON.stringify([identity.agent, identity.model, call?.task, call?.effort, call?.web_used]);
    if (view.signatures.get(role + "info") !== infoSignature) {
      const expanded = info.querySelector("details")?.open;
      info.innerHTML = reviewerInfo({record:job, role, esc, button});
      if (expanded) info.querySelector("details").open = true;
      view.signatures.set(role + "info", infoSignature);
    }
    const draft = target.querySelector(`[data-job-draft="${role}"]`);
    if (role === 'figures') {
      const report = job.source_figures || {};
      const html = `<p role="status">${esc(report.message || 'Waiting for the brief before choosing source figures.')}</p>` +
        (report.figures || []).map((figure) => `<figure><img loading="lazy" src="/api/research/clip.png?id=${encodeURIComponent(figure.id)}" alt="${esc(figure.caption)}"><figcaption><strong>${esc(figure.caption)}</strong><p>${esc(figure.reason)}</p><a href="${esc(figure.path)}#page=${figure.page}&clip=${encodeURIComponent(figure.id)}">See original PDF · page ${figure.page}</a></figcaption></figure>`).join('') +
        (report.notes?.length ? `<details data-info-key="figure-notes"><summary>Selection and crop checks</summary><ul>${report.notes.map((note) => `<li>${esc(note)}</li>`).join('')}</ul></details>` : '');
      if (view.signatures.get('figure-report') !== html) {
        const expanded = draft.querySelector('details')?.open;
        draft.innerHTML = html;
        if (expanded) draft.querySelector('details').open = true;
        view.signatures.set('figure-report', html);
      }
      draft.closest('details').open = true;
      target.querySelector(`[data-draft-title="${role}"]`).textContent = 'PDF excerpts and checks';
      continue;
    }
    const raw = job.drafts?.[role] || (role === 'answer' || role === 'synthesis' ? job.text : "") || "";
    const text = job.kind==='brief' && role==='answer' ? raw.replace(/```holdview-overview\s*\n[\s\S]*?(?:```|$)/g,'').trim() : raw;
    const draftSignature = JSON.stringify([text, status, role === 'answer' ? [job.source_figures,job.brief_overview] : null]);
    if (view.signatures.get(role + "draft") !== draftSignature) {
      const finalBrief = text && job.kind === 'brief' && role === 'answer' && status === 'Done';
      const priorReader=draft.querySelector('.brief-reader');
      const expansion=priorReader?.dataset.reportExpansion;
      const openSections=new Map([...(priorReader?.querySelectorAll('.brief-section,.brief-context-note')||[])].map((section)=>[section.querySelector('summary')?.textContent,section.open]));
      draft.innerHTML = finalBrief ? briefReader({html:markdown(text), ticker:job.ticker, saved:job.created, evidence:job.provenance?.evidence, figures:job.source_figures, overview:job.brief_overview, esc}) : text ? evidenceLabels(markdown(text)) : `<p class="help">${status === "Waiting" ? "No response yet; this role is waiting to start." : "No response received yet. Activity appears below as the provider reports it."}</p>`;
      if (finalBrief) {
        for(const section of draft.querySelectorAll('.brief-section,.brief-context-note')) {
          const key=section.querySelector('summary')?.textContent;
          if(expansion) section.open=expansion==='all';
          else if(openSections.has(key)) section.open=openSections.get(key);
        }
        if(expansion) draft.querySelector('.brief-reader').dataset.reportExpansion=expansion;
        bindBriefReader(draft);
      }
      view.signatures.set(role + "draft", draftSignature);
    }
    target.querySelector(`[data-draft-title="${role}"]`).textContent = status === "Done" ? "Read response" : "Live response · may change";
  }
  // Mechanical crop-selection replies are shown as excerpts/checks above; retain raw replies in the download.
  const items = recordedActivities(job).filter((item) => !(item.role === 'figures' && item.kind === 'message') && (view.active === "overview" || item.role === view.active));
  target.querySelector('.job-activity-card > .help').textContent = !job.activities?.length && job.progress?.length
    ? 'This older run recorded tool names only. Its search terms and results were not saved. New runs retain provider-reported activity details.'
    : 'Reported tool activity and agent updates. Search results show what was returned, not a verification of their claims.';
  target.querySelector("[data-activity-title]").textContent = view.active === "overview" ? "Activity log · all agents" : `Activity log · ${roleName(view.active, job)}`;
  const activityHtml = items.length ? items.map((item) => activityItem(item, job, esc)).join("") : '<li class="help">No tool activity reported yet. The agent may be reading the supplied context; its next reported update will appear here.</li>';
  if (view.signatures.get("activity") !== activityHtml) {
    const list = target.querySelector(".job-activity-list");
    const open = new Set([...list.querySelectorAll("details[open]")].map((detail) => detail.dataset.activityDetail));
    list.innerHTML = activityHtml;
    for (const detail of list.querySelectorAll("details")) detail.open = open.has(detail.dataset.activityDetail);
    view.signatures.set("activity", activityHtml);
  }
}
