function normalize(text) {
  return text.normalize("NFKC")
    .replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/−/g, "-")
    .replace(/\[(?:Fact|Inference|Analyst opinion)[^\]\n]*\]/g, "")
    .replace(/[*_`#]/g, "").replace(/\s+/g, " ").trim()
    .toLowerCase().replace(/ß/g, "ss").replace(/ς/g, "σ");
}

export function markSearchPassage(content, { query, snippet, occurrence, index, total }) {
  for (const node of content.querySelectorAll("[data-search-passage], [data-search-initial]")) {
    node.removeAttribute("data-search-passage");
    node.removeAttribute("data-search-initial");
  }
  const needle = normalize(query);
  if (!needle) return;
  // Mark the saved paragraph before the reader moves it or makes excerpts.
  const matches = [];
  for (const block of content.querySelectorAll("p, li, th, td")) {
    const text = [...block.childNodes]
      .filter((node) => !node.matches?.("p, ul, ol"))
      .map((node) => node.nodeName === "BR" ? " " : node.textContent)
      .join("");
    const normalized = normalize(text);
    if (normalized.includes(needle)) matches.push({ block, text: normalized });
  }
  const excerpt = normalize(snippet);
  const contextual = excerpt ? matches.filter((match) => match.text.includes(excerpt)) : [];
  // Use document order only when both Markdown and the reader found the same number of passages.
  const match = contextual[occurrence] ?? (matches.length === total ? matches[index] : null);
  if (match) {
    matches.forEach(({ block }, position) => { block.dataset.searchPassage = String(position); });
    match.block.dataset.searchInitial = "";
  }
}

export function bindSearchPassages(reader, { jump = true, focus = jump, activeMatch, onMatch } = {}) {
  const initial = reader?.querySelector("[data-search-initial]");
  if (!initial) return;
  // Reviews also render a complete saved copy. Prefer the first presentation of each passage.
  const byPosition = new Map();
  for (const block of reader.querySelectorAll("[data-search-passage]")) {
    const position = Number(block.dataset.searchPassage);
    if (!byPosition.has(position)) byPosition.set(position, block);
  }
  const positions = [...byPosition.keys()].sort((a, b) => a - b);
  const start = byPosition.has(activeMatch) ? activeMatch : Number(initial.dataset.searchPassage);
  let current = positions.indexOf(start);
  let highlighted;

  function highlight({ scroll = true, moveFocus = false } = {}) {
    highlighted?.classList.remove("search-passage-highlight");
    highlighted = byPosition.get(positions[current]);
    highlighted.classList.add("search-passage-highlight");
    highlighted.tabIndex = -1;
    if (scroll) {
      for (let parent = highlighted.parentElement; parent && parent !== reader; parent = parent.parentElement)
        if (parent.tagName === "DETAILS") parent.open = true;
    }
    if (moveFocus) highlighted.focus({ preventScroll: true });
    if (scroll) highlighted.scrollIntoView({ block: "center", behavior: "instant" });
    onMatch?.(positions[current]);
  }

  if (positions.length > 1) {
    const controls = document.createElement("div");
    controls.className = "search-match-controls";
    controls.setAttribute("role", "group");
    controls.setAttribute("aria-label", "Search matches");
    controls.innerHTML = `
      <button type="button" class="pill-btn" aria-label="Previous match">↑ Previous</button>
      <output aria-live="polite"></output>
      <button type="button" class="pill-btn" aria-label="Next match">Next ↓</button>
    `;
    const [previous, next] = controls.querySelectorAll("button");
    const count = controls.querySelector("output");
    function sync() {
      count.textContent = `Match ${current + 1} of ${positions.length}`;
      previous.disabled = current === 0;
      next.disabled = current === positions.length - 1;
    }
    function step(direction) {
      const focused = document.activeElement;
      current += direction;
      sync();
      highlight();
      if (focused === previous && previous.disabled) next.focus({ preventScroll: true });
      if (focused === next && next.disabled) previous.focus({ preventScroll: true });
    }
    previous.onclick = () => step(-1);
    next.onclick = () => step(1);
    sync();
    reader.prepend(controls);
  }
  highlight({ scroll: jump, moveFocus: focus });
}
