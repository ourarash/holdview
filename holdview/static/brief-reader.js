import { decorateEvidence } from "./evidence-labels.js";
import { briefOverview, bindBriefOverview } from './brief-overview.js';
import { restoreBriefPosition } from './brief-position.js';

// Present the author's actual text and citations; do not generate a new investment view.
export function briefReader({html, ticker, saved, evidence, figures, overview, readingKey, version, afterOverview = "", esc}) {
  const root = document.createElement("div");
  root.innerHTML = html;
  decorateEvidence(root);
  const compact=briefOverview(root,overview,{ticker,saved,esc});
  for (const link of root.querySelectorAll('a[href="#frozen-evidence-data-not-instructions"]')) {
    link.textContent = 'Saved facts';
    if (evidence?.startsWith('reviews/')) link.setAttribute('href', evidence);
    else { link.removeAttribute('href'); link.textContent = 'Saved facts (context not recorded)'; }
  }
  for (const link of root.querySelectorAll('a[href^="research/web/"]')) {
    // Saved web captures open as the formatted original; the text extract stays one click away.
    const path = link.getAttribute('href').split('#')[0];
    if (!/^research\/web\/[^/]+-context\.md$/.test(path)) continue;
    Object.assign(link, {target: '_blank', rel: 'noopener'});
    link.setAttribute('href', '/api/research/original?path=' + encodeURIComponent(path));
    link.insertAdjacentHTML('afterend', ` <a class="source-text-link" href="${esc(path)}" title="Text extract of this saved page">(text)</a>`);
  }
  const words = root.textContent.trim().split(/\s+/).length;
  const sections = [{title:"", nodes:[]}];
  const notes = [];
  for (const node of [...root.children]) {
    if (node.tagName === "H1") continue;
    if (node.tagName === 'P' && !node.textContent.trim() && !node.querySelector('img')) continue;
    if (node.tagName === "BLOCKQUOTE" && node.textContent.includes("Investment policy is unknown or incomplete")) {notes.push(node); continue;}
    if (node.tagName === "H2") sections.push({title:node.textContent.trim(), nodes:[]});
    else sections.at(-1).nodes.push(node);
  }
  const takeawayParagraph = (node) => node.tagName === "P" && node.textContent.trim() && !node.querySelector('img,a[href*="clip="]');
  const first = sections.find((section) => section.nodes.some(takeawayParagraph));
  const lead = first?.nodes.find(takeawayParagraph);
  if (lead && !compact) first.nodes = first.nodes.filter((node) => node !== lead);
  const body = (nodes) => nodes.map((node) => node.outerHTML).join("");
  const details = sections.filter((section) => section.nodes.length).map((section) => {
    const points = section.nodes.reduce((count, node) => count + (node.matches("p") ? 1 : node.querySelectorAll("li").length), 0);
    const visual = section.nodes.some((node) => node.matches('figure,img') || node.querySelector('img,figure,.generated-diagram,code.language-mermaid'));
    return `<details class="brief-section" ${visual ? "open" : ""}><summary><span>${esc(section.title || "Research context")}</span>${points ? `<small>${points} ${points === 1 ? "note" : "notes"}</small>` : ""}</summary><div class="markdown reading-sheet">${body(section.nodes)}</div></details>`;
  }).join("");
  return `<article class="brief-reader"${readingKey?` data-reading-key="${esc(readingKey)}" data-reading-version="${esc(version)}"`:''}>` + (compact || `<header class="brief-reading-header"><p class="brief-eyebrow">${esc(ticker)} · SAVED RESEARCH</p><h2>Investment brief</h2><p class="help">${saved ? `Saved ${esc(new Date(saved).toLocaleDateString([], {year:"numeric", month:"short", day:"numeric"}))} · ` : ""}Full brief: about ${Math.max(1, Math.ceil(words / 220))} min read</p></header>` +
    (lead ? `<section class="brief-takeaway" aria-label="Brief takeaway"><h3>Takeaway</h3><div class="markdown reading-sheet">${lead.outerHTML}</div></section>` : "")) +
    (notes.length ? `<details class="brief-context-note"><summary>Portfolio context</summary><div class="markdown">${body(notes)}</div></details>` : "") +
    (figures && ['failed', 'skipped'].includes(figures.status) ? `<details class="brief-context-note"><summary>${esc(figures.message)}</summary><ul>${(figures.notes || []).map((note) => `<li>${esc(note)}</li>`).join('')}</ul></details>` : '') +
    `${afterOverview}` +
    `<div class="brief-section-heading"><div><h3>Full report</h3><p class="help">${sections.filter((section)=>section.nodes.length).length} sections · About ${Math.max(1,Math.ceil(words/220))} min read</p></div><div class="brief-section-controls" role="group" aria-label="Report sections"><button type="button" class="text-button" data-brief-open>Open all</button><span aria-hidden="true">·</span><button type="button" class="text-button" data-brief-collapse>Collapse all</button></div></div><div class="brief-sections">${details || `<div class="markdown reading-sheet"><p class="help">${lead ? 'This brief contains only the takeaway above.' : 'This brief has no readable research text. Edit it to add research or a saved source figure.'}</p></div>`}</div></article>`;
}

export function bindBriefReader(root) {
  const reader=root.matches('.brief-reader')?root:root.querySelector('.brief-reader');
  if(reader?.dataset.readingKey) restoreBriefPosition(reader);
  if(reader) bindBriefOverview(reader);
  if(!reader) return;
  const open=reader.querySelector('[data-brief-open]'),close=reader.querySelector('[data-brief-collapse]');
  const sections=()=>[...reader.querySelectorAll('.brief-section,.brief-context-note')];
  const sync=()=>{const rows=sections();open.disabled=!rows.length||rows.every((row)=>row.open);close.disabled=!rows.some((row)=>row.open);};
  open.onclick=()=>{reader.dataset.reportExpansion='all';sections().forEach((row)=>row.open=true);sync();};
  close.onclick=()=>{reader.dataset.reportExpansion='none';sections().forEach((row)=>row.open=false);sync();};
  reader.addEventListener('click',(event)=>{if(event.target.closest('.brief-section>summary,.brief-context-note>summary')) delete reader.dataset.reportExpansion;});
  reader.addEventListener('toggle',sync,true);sync();
}
