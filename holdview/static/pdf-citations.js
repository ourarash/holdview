// Match only an actual quoted passage. Never choose a passage from a paraphrase.
const ligatures = { ﬀ: "ff", ﬁ: "fi", ﬂ: "fl", ﬃ: "ffi", ﬄ: "ffl" };
const letters = (char) => (char === "\u00ad" ? "" : ligatures[char] || char);
const normalized = (value) => [...value].map(letters).join("").replace(/\s+/g, " ").trim();

export function highlightPdfQuote({ layer, sheet, overlay, quote }) {
  overlay.replaceChildren();
  const needle = normalized(quote || "");
  if (!needle) return 0;
  const chars = [],
    positions = [];
  function append(char, position) {
    if (/\s/.test(char)) char = " ";
    if (char === " " && (!chars.length || chars.at(-1) === " ")) return;
    chars.push(char);
    positions.push(position);
  }
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
  let node, previousRect;
  while ((node = walker.nextNode())) {
    if (node.nodeName === "BR") {
      append(" ", null);
      previousRect = null;
    }
    if (node.nodeType !== Node.TEXT_NODE || !node.textContent) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const rect = range.getBoundingClientRect();
    // PDF text items can be separate spans without a literal space node.
    if (
      previousRect &&
      (Math.abs(rect.top - previousRect.top) > Math.max(2, rect.height / 2) ||
        rect.left - previousRect.right > Math.max(1, rect.height * 0.12))
    )
      append(" ", null);
    let offset = 0;
    for (const original of node.textContent) {
      for (const char of letters(original))
        append(char, { node, start: offset, end: offset + original.length });
      offset += original.length;
    }
    previousRect = rect;
  }
  const haystack = chars.join("");
  const bounds = sheet.getBoundingClientRect(),
    seen = new Set();
  let count = 0,
    from = 0,
    found;
  while ((found = haystack.indexOf(needle, from)) !== -1) {
    from = found + needle.length;
    const first = positions[found],
      last = positions[found + needle.length - 1];
    if (!first || !last) continue;
    const range = document.createRange();
    range.setStart(first.node, first.start);
    range.setEnd(last.node, last.end);
    const rects = [...range.getClientRects()].filter((rect) => rect.width > 0.5 && rect.height > 0.5);
    if (!rects.length) continue;
    count++;
    for (const rect of rects) {
      const key = [rect.left, rect.top, rect.width, rect.height].map((n) => Math.round(n * 100)).join(":");
      if (seen.has(key)) continue;
      seen.add(key);
      const mark = document.createElement("span");
      mark.className = "pdf-quote-mark";
      Object.assign(mark.style, {
        left: rect.left - bounds.left + "px",
        top: rect.top - bounds.top + "px",
        width: rect.width + "px",
        height: rect.height + "px",
      });
      overlay.append(mark);
    }
  }
  return count;
}

export function citationNotice({ citation, count, esc, button }) {
  if (!citation) return "";
  const message = citation.quote
    ? count
      ? `Highlighted ${count === 1 ? "the exact quoted passage" : count + " exact matches"} on this page.`
      : "The quoted passage could not be matched on this page. No passage has been highlighted; scanned" +
        " text or different wording may need a manual check."
    : "This citation specifies a page, without an exact quote. The page is open; a precise passage is not recorded.";
  return (
    `<div><strong>` +
    `${esc(message)}` +
    `</strong>` +
    `${
      citation.quote
        ? `<blockquote>${esc(citation.quote)}</blockquote>`
        : citation.context
          ? `<p class="help">From the review: ${esc(citation.context)}</p>`
          : ""
    }` +
    `<small>Temporary reading annotation · the original PDF stays unchanged.</small></div>` +
    `${button(citation.quote && count ? "Clear highlight" : "Dismiss", "pdf-clear-citation")}`
  );
}
