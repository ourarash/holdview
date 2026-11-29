export function exactPassage(text, quote) {
  if (!text || !quote) return null;
  const pattern = quote.trim().split(/\s+/).map((part) => [...part].map((char) =>
    /['‘’]/.test(char) ? "['‘’]" : /["“”]/.test(char) ? '["“”]' : char.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("")).join("\\s+");
  return new RegExp(pattern, "u").exec(text);
}
const base = (url) => url.split("#", 1)[0];
export function passageURL(url, quote) {
  if (!quote || !/^https?:\/\//.test(url)) return url;
  const [page, fragment = ""] = url.split("#");
  return `${page}#${fragment.split(":~:", 1)[0]}:~:text=${encodeURIComponent(quote)}`;
}
export function checkSources(check, row, evaluationIndex, checkIndex, esc) {
  return check.sources.map((url) => {
    const original = base(url) === base(row.capture.url || row.url || "");
    const match = original ? exactPassage(row.capture.text, check.quote) : null;
    const quote = match?.[0] || check.source_quotes?.[url];
    if (original && match) return `<button class="text-button" data-claim-passage="${evaluationIndex}:${checkIndex}">Read quoted passage</button>
      <a href="${esc(passageURL(url, quote))}" target="_blank" rel="noopener">Original ↗</a>`;
    if (/^https?:\/\//.test(url)) return `<a href="${esc(passageURL(url, quote))}" target="_blank" rel="noopener">${quote ? "Read supporting passage" : "Open source"} ↗</a>${quote ? "" : '<small> · exact passage not recorded</small>'}`;
    if (url.startsWith("research/") && /\.pdf(?:#|$)/i.test(url)) {
      const [path, fragment = ""] = url.split("#");
      const params = new URLSearchParams(fragment);
      if (quote) params.set("quote", quote);
      return `<a class="markdown" href="${esc(path + "#" + params.toString())}">${quote ? "Read supporting passage" : "Open cited PDF"}</a>`;
    }
    return `<button class="text-button" data-file="${esc(base(url))}">Open source</button>`;
  }).join(" · ");
}
export function savedPassage(row, check, esc) {
  const match = exactPassage(row.capture.text, check.quote);
  if (!match) return '<p>The exact passage is unavailable in this saved capture. Open the original source to inspect it.</p>';
  const text = row.capture.text, start = Math.max(0, match.index - 450), end = Math.min(text.length, match.index + match[0].length + 450);
  return `<p class="help">This highlights what the author wrote. The claim’s verification status is a separate assessment.</p>
    <article class="claim-passage-text">${start ? "…" : ""}${esc(text.slice(start, match.index))}<mark>${esc(match[0])}</mark>${esc(text.slice(match.index + match[0].length, end))}${end < text.length ? "…" : ""}</article>
    ${row.url ? `<p><a href="${esc(passageURL(row.url, match[0]))}" target="_blank" rel="noopener">Open this passage on the original page ↗</a></p>` : ""}
    <p class="help">Saved ${esc(new Date(row.capture.created).toLocaleString())}.</p>`;
}
