// Extractive "at a glance" summary for briefs without a checked visual overview.
// It only quotes the brief's own bullets (shortened) and links each row to its full section.
const ROWS = [
  {label: 'Case for holding', pattern: /thesis|reasons? to hold|\bbull\b|upside/i},
  {label: 'Main risks', pattern: /risk|concern|\bbear\b/i},
  {label: 'What would change it', pattern: /invalidat|what would change|to watch|watch next/i},
  {label: 'Not yet checked', pattern: /missing evidence|\bgaps?\b|unverified|unknowns?/i},
];
const KIND = {'claim-opinion': 'analyst view', 'claim-inference': 'interpretation'};
const LIMIT = 170, SHOWN = 3;

function shorten(text) {
  const sentences = text.match(/[^.!?]+(?:[.!?]+(?=\s|$)|$)/g) || [text];
  let out = '';
  for (const sentence of sentences) {
    if (out && (out.length >= 60 || out.length + sentence.length > LIMIT)) break;
    out += sentence;
  }
  out = out.trim();
  return out.length > LIMIT ? out.slice(0, LIMIT - 1).replace(/\s+\S*$/, '') + '…' : out;
}

function point(node) {
  const copy = node.cloneNode(true);
  const pill = copy.querySelector('.claim-pill');
  const kind = pill && KIND[[...pill.classList].find((name) => KIND[name])];
  copy.querySelectorAll('.claim-pill,ul,ol,img,figure').forEach((el) => el.remove());
  const first = copy.firstElementChild;
  const leading = first?.matches('strong,b') && !copy.textContent.slice(0, copy.textContent.indexOf(first.textContent)).trim();
  const label = leading ? first.textContent.replace(/[:：]\s*$/, '').trim() : '';
  if (leading) first.remove();
  const text = copy.textContent.replace(/\[[^\]\n]{0,120}\]/g, '').replace(/^\s*[:—–-]\s*/, '').replace(/\s+/g, ' ').replace(/\s+([.,;:])/g, '$1').trim();
  if (!text && !label) return null;
  if (/^see (the )?\w+/i.test(text) && text.length < 60) return null; // cross-references add nothing at a glance
  return {label, text: text ? shorten(text) : '', kind};
}

function points(nodes) {
  // Only the section's first run of lists: later lists are usually a "Sources:" block or appended notes.
  const items = [];
  for (const node of nodes) {
    if (node.matches('ul,ol')) items.push(...[...node.children].filter((li) => li.tagName === 'LI'));
    else if (items.length) break;
  }
  const source = items.length ? items : nodes.filter((node) => node.matches('p') && !/:\s*$/.test(node.textContent.trim()));
  return source.map(point).filter(Boolean);
}

// sections: [{title, nodes, index}] where index matches data-brief-section on the rendered <details>.
export function briefGlance(sections, {ticker, lead, saved, esc}) {
  const used = new Set();
  const rows = ROWS.map((row) => {
    const section = sections.find((s) => s.title && !used.has(s) && row.pattern.test(s.title));
    if (!section) return null;
    const items = points(section.nodes);
    if (!items.length) return null;
    used.add(section);
    return {...row, section, items};
  }).filter(Boolean);
  if (rows.length < 2) return '';
  const item = (p) => `<li>${p.label ? `<strong>${esc(p.label)}</strong>${p.text ? ' — ' : ''}` : ''}${esc(p.text)}${p.kind ? ` <span class="brief-glance-kind">${esc(p.kind)}</span>` : ''}</li>`;
  return `<section class="brief-glance" aria-label="Brief summary"><p class="brief-eyebrow">${esc(ticker)} · AT A GLANCE${saved ? `<span class="brief-eyebrow-date">Brief from ${esc(new Date(saved).toLocaleDateString([], {year:'numeric', month:'short', day:'numeric'}))}</span>` : ''}</p>` +
    (lead ? `<section class="brief-takeaway brief-glance-takeaway" aria-label="Brief takeaway"><h3>Takeaway</h3><div class="markdown reading-sheet">${lead}</div></section>` : '') +
    `<dl class="brief-glance-rows">` + rows.map((row) => {
      const more = row.items.length > SHOWN ? `All ${row.items.length}` : 'Details';
      return `<div class="brief-glance-row"><dt>${esc(row.label)}</dt><dd><ul>${row.items.slice(0, SHOWN).map(item).join('')}</ul>` +
        `<button type="button" class="text-button brief-glance-jump" data-brief-section-jump="${row.section.index}" aria-label="${esc(more + ' in ' + row.section.title)}">${esc(more)} ↓</button></dd></div>`;
    }).join('') + `</dl><p class="brief-glance-note">Shortened from the brief’s own sections. Sources and dates are in the full report below.</p></section>`;
}

export function bindBriefGlance(reader) {
  reader.addEventListener('click', (event) => {
    const jump = event.target.closest('[data-brief-section-jump]');
    if (!jump) return;
    const section = reader.querySelector(`.brief-section[data-brief-section="${CSS.escape(jump.dataset.briefSectionJump)}"]`);
    if (!section) return;
    section.open = true;
    section.scrollIntoView({block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
    section.querySelector('summary')?.focus({preventScroll: true});
  });
}
