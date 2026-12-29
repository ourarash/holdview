import { decorateEvidence } from "./evidence-labels.js";
import { briefOverview, bindBriefOverview } from './brief-overview.js';
import { restoreBriefPosition } from './brief-position.js';
import { briefGlance, bindBriefGlance } from './brief-glance.js';
import { briefStances, bindBriefStances } from './brief-stances.js';
import { priceBasis, unwrapTagCode, quietSources, labeledGrid } from './brief-layout.js';

// Present the author's actual text and citations; do not generate a new investment view.
export function briefReader({whoElse = '', html, ticker, saved, evidence, figures, overview, signal, capture, briefPrice, readingKey, version, afterOverview = "", esc}) {
  const root = document.createElement("div");
  root.innerHTML = unwrapTagCode(html);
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
  // The takeaway is the opening paragraph of the first section, never a paragraph pulled from deeper in the brief.
  const first = sections.find((section) => section.nodes.length);
  const listAt = first ? first.nodes.findIndex((node) => node.matches('ul,ol,table')) : -1;
  const leadAt = first ? first.nodes.findIndex((node, i) => (listAt < 0 || i < listAt) && takeawayParagraph(node)) : -1;
  const leadNodes = leadAt < 0 ? [] : [first.nodes[leadAt]];
  if (leadNodes.length && /:\s*$/.test(leadNodes[0].textContent.trim()) && first.nodes[leadAt + 1]?.matches('ul,ol')) leadNodes.push(first.nodes[leadAt + 1]);
  if (leadNodes.length && !compact) first.nodes = first.nodes.filter((node) => !leadNodes.includes(node));
  const body = (nodes) => nodes.map((node) => node.outerHTML).join("");
  const lead = leadNodes.length ? body(leadNodes) : "";
  const visible = sections.filter((section) => section.nodes.length).map((section, index) => ({...section, index}));
  const glance = compact ? "" : briefGlance(visible, {ticker, lead, saved, esc});
  const stances = briefStances(root, {signal, saved, capture, esc}); // marks quoted passages before sections are serialized
  quietSources(root);
  labeledGrid(root);
  const details = visible.map((section) => {
    const points = section.nodes.reduce((count, node) => count + (node.matches("p") ? 1 : node.querySelectorAll("li").length), 0);
    const visual = section.nodes.some((node) => node.matches('figure,img') || node.querySelector('img,figure,.generated-diagram,code.language-mermaid'));
    return `<details class="brief-section" data-brief-section="${section.index}" ${visual ? "open" : ""}><summary><span>${esc(section.title || "Research context")}</span>${points ? `<small>${points} ${points === 1 ? "note" : "notes"}</small>` : ""}</summary><div class="markdown reading-sheet">${body(section.nodes)}</div></details>`;
  }).join("");
  // The who-else line sits outside the live slot so refreshing signals does not clear it.
  const live = `<div class="brief-live" data-brief-live>${stances}${priceBasis(briefPrice, signal, esc)}</div>${whoElse}`;
  return `<article class="brief-reader"${readingKey?` data-reading-key="${esc(readingKey)}" data-reading-version="${esc(version)}"`:''}>` + (compact ? compact + live : `<header class="brief-reading-header"><p class="brief-eyebrow">${esc(ticker)} · SAVED RESEARCH</p><h2>Investment brief</h2><p class="help">${saved ? `Saved ${esc(new Date(saved).toLocaleDateString([], {year:"numeric", month:"short", day:"numeric"}))} · ` : ""}Full brief: about ${Math.max(1, Math.ceil(words / 220))} min read</p></header>` +
    live +
    (glance || (lead ? `<section class="brief-takeaway" aria-label="Brief takeaway"><h3>Takeaway</h3><div class="markdown reading-sheet">${lead}</div></section>` : ""))) +

    (notes.length ? `<details class="brief-context-note"><summary>Portfolio context</summary><div class="markdown">${body(notes)}</div></details>` : "") +
    (figures && ['failed', 'skipped'].includes(figures.status) ? `<details class="brief-context-note"><summary>${esc(figures.message)}</summary><ul>${(figures.notes || []).map((note) => `<li>${esc(note)}</li>`).join('')}</ul></details>` : '') +
    `${afterOverview}` +
    `<div class="brief-section-heading"><div><h3>Full report</h3><p class="help">${sections.filter((section)=>section.nodes.length).length} sections · About ${Math.max(1,Math.ceil(words/220))} min read</p></div><div class="brief-section-controls" role="group" aria-label="Report sections"><button type="button" class="text-button" data-brief-open>Open all</button><span aria-hidden="true">·</span><button type="button" class="text-button" data-brief-collapse>Collapse all</button></div></div><div class="brief-sections">${details || `<div class="markdown reading-sheet"><p class="help">${lead ? 'This brief contains only the takeaway above.' : 'This brief has no readable research text. Edit it to add research or a saved source figure.'}</p></div>`}</div></article>`;
}

function refreshStanceGroups(current, incoming, selector, append, update) {
  const previous = new Map([...current.querySelectorAll(selector)].map((row) => [row.dataset.briefStanceGroup, row]));
  for (const row of incoming.querySelectorAll(selector)) {
    const key = row.dataset.briefStanceGroup, existing = previous.get(key);
    if (existing) { update(existing, row); previous.delete(key); }
    else append(row);
  }
  previous.forEach((row) => row.remove());
}

// Late signals update the displayed facts without replacing open disclosures or citation buttons.
// Passage markers come out identical on a fresh parse of the same saved brief.
export function refreshBriefLive(container, {html, saved, signal, capture, briefPrice, esc}) {
  const slot = container.querySelector('.brief-reader [data-brief-live]');
  if (!slot) return;
  const root = document.createElement('div');
  root.innerHTML = unwrapTagCode(html);
  decorateEvidence(root);
  const next = document.createElement('div');
  next.innerHTML = briefStances(root, {signal, saved, capture, esc}) + priceBasis(briefPrice, signal, esc);
  const current = slot.querySelector('.brief-stances'), incoming = next.querySelector('.brief-stances');
  if (current && incoming) {
    refreshStanceGroups(current, incoming, '.brief-stance-line',
      (row) => current.querySelector('.brief-stance-board').append(row),
      (existing, row) => {
        for (const selector of ['.brief-stance-verdict-pill', '.brief-stance-reason']) {
          const before = existing.querySelector(selector), after = row.querySelector(selector);
          if (!before.isEqualNode(after)) before.replaceWith(after);
        }
      });
    refreshStanceGroups(current, incoming, '.brief-stance-about',
      (row) => current.insertBefore(row, current.querySelector('.brief-stance-verdict')),
      (existing, row) => {
        if (existing.innerHTML !== row.innerHTML) existing.replaceChildren(...row.childNodes);
      });
    refreshStanceGroups(current, incoming, '.brief-stance-row',
      (row) => current.querySelector('.brief-stance-details').append(row),
      (existing, row) => {
        if (!existing.isEqualNode(row)) existing.replaceChildren(...row.childNodes);
      });
    current.querySelector('.brief-stance-verdict').innerHTML = incoming.querySelector('.brief-stance-verdict').innerHTML;
    if (incoming.dataset.hasSignal) current.dataset.hasSignal = incoming.dataset.hasSignal;
    else delete current.dataset.hasSignal;
  } else {
    current?.remove();
    if (incoming) slot.prepend(incoming);
  }
  const before = slot.querySelector('.brief-price-basis'), after = next.querySelector('.brief-price-basis');
  if (before && after) before.textContent = after.textContent;
  else if (before) before.remove();
  else if (after) slot.append(after);
}

export function bindBriefReader(root, { restoreScroll = true } = {}) {
  const reader=root.matches('.brief-reader')?root:root.querySelector('.brief-reader');
  if(reader?.dataset.readingKey) restoreBriefPosition(reader, { scroll: restoreScroll });
  if(reader) bindBriefOverview(reader);
  if(!reader) return;
  bindBriefGlance(reader);
  bindBriefStances(reader);
  const open=reader.querySelector('[data-brief-open]'),close=reader.querySelector('[data-brief-collapse]');
  const sections=()=>[...reader.querySelectorAll('.brief-section,.brief-context-note')];
  const sync=()=>{const rows=sections();open.disabled=!rows.length||rows.every((row)=>row.open);close.disabled=!rows.some((row)=>row.open);};
  open.onclick=()=>{reader.dataset.reportExpansion='all';sections().forEach((row)=>row.open=true);sync();};
  close.onclick=()=>{reader.dataset.reportExpansion='none';sections().forEach((row)=>row.open=false);sync();};
  reader.addEventListener('click',(event)=>{if(event.target.closest('.brief-section>summary,.brief-context-note>summary')) delete reader.dataset.reportExpansion;});
  reader.addEventListener('toggle',sync,true);sync();
}
