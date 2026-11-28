import { sourceLibrary } from "./source-prep.js";
import { reviewerSummary } from "./reviewer-info.js";

export function researchLibrary({state, esc, button}) {
  const mode = state.researchMode || "sources";
  const tabs = [["sources","Sources & PDFs"],["reviews","Reviews"],["briefs","Briefs"],["digests","Digests"],["investigations","Investigations"]];
  const nav = `<nav class="ws-subtabs" aria-label="Research views">${tabs.map(([key,label])=>`<button data-action="research-mode" data-mode="${key}" class="${mode===key?"active":""}">${label}</button>`).join("")}</nav>`;
  if (mode === "reviews") return nav + `<section class="card"><h2>Saved reviews</h2>${state.data.reviews.filter(r=>r.kind==="review").map(r=>`<button class="triage-row" data-review-path="${esc(r.path)}" data-review-ticker="${esc(r.ticker)}"><span><b class="ticker-pill">${esc(r.ticker)}</b><small>${esc(new Date(r.created).toLocaleString())} · ${esc(reviewerSummary(r))}</small></span><span>Read →</span></button>`).join("") || '<p class="muted">No saved reviews yet.</p>'}</section>`;
  if (mode !== "sources") return nav + `<section class="card"><div class="card-header"><h2>${esc(tabs.find(t=>t[0]===mode)?.[1] || mode)}</h2>${mode==="briefs"?button("New brief","brief"):""}</div>${state.data.files.filter(f=>f.path.startsWith(mode+"/") && f.type==="md").map(f=>`<button class="triage-row" data-file="${esc(f.path)}">${esc(f.name)} <span>Read →</span></button>`).join("") || '<p class="muted">Nothing saved here yet.</p>'}</section>`;
  return nav + sourceLibrary({sources:state.data.web_sources,esc}) + `<section class="card"><div class="card-header"><div><h2>Research library</h2><p class="card-subtitle">Original reports and saved reading summaries.</p></div><div class="button-row">${button("Upload PDFs","upload-pdf")}${button("Digest selected reports","digest")}</div></div><div class="file-list">${state.data.research.map(d=> {
    const captured = d.captured || d.name.match(/captured (\d{4}-\d{2}-\d{2})/i)?.[1];
    return `<div class="research-pdf-row file-card"><input type="checkbox" name="research-pdf" value="${esc(d.path)}" aria-label="Select ${esc(d.name)}" ${state.selectedReports?.includes(d.path)?"checked":""}><button class="pdf-card-content" data-file="${esc(d.path)}"><strong title="${esc(d.name)}">${esc(d.name)}</strong><small>${d.pages} pages · ${captured?"Captured "+esc(captured.slice(0,10)):esc(d.report_date || "Report date not recorded")}<br>Uploaded ${esc(new Date(d.uploaded).toLocaleDateString(undefined,{timeZone:state.data.portfolio.settings.timezone}))}</small></button></div>`;
  }).join("") || '<p class="muted">Add an original research PDF to read and cite.</p>'}</div></section>`;
}
