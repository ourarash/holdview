// Display-only reshaping of the saved brief: never changes its words, numbers or citations.

// E: say which price the brief used, beside the latest quote, so two different prices on one screen are explained.
export function priceBasis(briefPrice, signal, esc) {
  const then = Number(briefPrice?.price), now = Number(signal?.metadata?.quote_price);
  if (!Number.isFinite(then) || then <= 0) return '';
  const day = (value) => {
    const date = value && new Date(String(value).length === 10 ? value + 'T12:00:00' : value);
    return date && !isNaN(date) ? date.toLocaleDateString([], {month: 'short', day: 'numeric'}) : '';
  };
  const money = (n) => '$' + n.toLocaleString([], {minimumFractionDigits: 2, maximumFractionDigits: 2});
  let text = `Prices and position values in this brief are from ${day(briefPrice.as_of) || 'its snapshot'} (${money(then)}).`;
  if (Number.isFinite(now) && now > 0 && Math.abs(now / then - 1) >= 0.0005) {
    const change = (now / then - 1) * 100;
    text += ` Latest: ${money(now)}${signal.bar_date ? ' on ' + day(signal.bar_date) : ''}, ${Math.abs(change).toFixed(1)}% ${change < 0 ? 'lower' : 'higher'}.`;
  }
  return `<p class="brief-price-basis" role="note">${esc(text)}</p>`;
}

// D: the bracket tag sometimes contains `code` spans, which hide it from the chip decorator. Unwrap them inside the tag only.
export function unwrapTagCode(html) {
  return html.replace(/\[(Fact|Inference|Analyst opinion)((?:[^\]\n<]|<\/?code>){0,400})\]/g, (match) => match.replace(/<\/?code>/g, ''));
}

// D: plain source chips shrink to an icon with the source on hover; analyst and interpretation tags stay readable.
export function quietSources(root) {
  for (const pill of root.querySelectorAll('.claim-pill.claim-fact')) {
    pill.title = pill.textContent.trim();
    pill.classList.add('claim-quiet');
  }
}

// C: "**Label:** text" bullets become a two-column label | text grid, and figures in the text stand out.
const FIGURE = /[+−-]?\$[\d,]+(?:\.\d+)?(?:\s(?:billion|trillion|million)|[BMKT]\b)?|[+−-]?\d[\d,]*(?:\.\d+)?(?:%|×)/g;
export function labeledGrid(root) {
  for (const list of root.querySelectorAll('ul')) {
    const items = [...list.children].filter((li) => li.tagName === 'LI');
    const labeled = items.filter((li) => {
      const first = li.firstElementChild;
      return first?.matches('strong') && /:\s*$/.test(first.textContent) && !li.innerHTML.slice(0, li.innerHTML.indexOf('<strong')).trim();
    });
    if (labeled.length < 2 || labeled.length < items.length * 0.6) continue;
    list.classList.add('brief-kv');
    for (const li of labeled) {
      const label = li.firstElementChild;
      const text = document.createElement('span');
      text.className = 'brief-kv-text';
      label.remove();
      label.textContent = label.textContent.replace(/:\s*$/, '');
      label.className = 'brief-kv-label';
      while (li.firstChild) text.append(li.firstChild);
      if (text.firstChild?.nodeType === Node.TEXT_NODE) text.firstChild.textContent = text.firstChild.textContent.replace(/^\s+/, '');
      li.append(label, text);
      markFigures(text);
    }
  }
}

function markFigures(element) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) if (!walker.currentNode.parentElement.closest('a,code,button,.brief-num')) nodes.push(walker.currentNode);
  for (const node of nodes) {
    const text = node.textContent;
    const matches = [...text.matchAll(FIGURE)];
    if (!matches.length) continue;
    const fragment = document.createDocumentFragment();
    let start = 0;
    for (const match of matches) {
      fragment.append(text.slice(start, match.index));
      const span = document.createElement('span');
      span.className = 'brief-num';
      span.textContent = match[0];
      fragment.append(span);
      start = match.index + match[0].length;
    }
    fragment.append(text.slice(start));
    node.replaceWith(fragment);
  }
}
