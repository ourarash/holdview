import { freshnessBadge } from "./file-freshness.js";
const readerUrl = (source) => "/api/research/reader?path=" + encodeURIComponent(source.reader);
const captureDate = (source) => source.captured?.slice(0, 10) || "date unavailable";

export function sourceLibrary({ sources, esc, files = [] }) {
  if (!sources?.length) return "";
  return (
    `<section class="card"><h2>Saved web research</h2><p class="help">Dated captures prepared before` +
    ` a review. Each section keeps its own data date.</p>` +
    "".concat(
      sources
        .map(
          (source) =>
            `<article class="saved-web-source"><div><strong>` +
            "".concat(esc(source.name)) +
            `</strong><small>Captured ` +
            "".concat(esc(captureDate(source))) +
            ` · ` +
            "".concat(esc(source.ticker)) +
            `</small></div>` +
            "".concat(
              freshnessBadge(
                files.find((f) => f.path === source.context),
                esc,
              ),
            ) +
            "".concat(
              source.available
                ? `<a class="pill-btn" href="${readerUrl(source)}" target="_blank" rel="noopener">Read source summary</a>`
                : '<span class="badge badge-warn">Capture files unavailable</span>',
            ) +
            `</article>`,
        )
        .join(""),
    ) +
    `</section>`
  );
}

export function sourcePreparation({ sources, ticker, esc, workflow = "review" }) {
  ticker = ticker.trim().toUpperCase();
  const latest = new Map();
  for (const source of sources || [])
    if (source.ticker === ticker && !latest.has(source.kind)) latest.set(source.kind, source);
  const url =
    "https://olui2.fs.ml.com/RIStocksUI/RIStocksStory.aspx#/stock-story/" + encodeURIComponent(ticker) + "/0";
  return (
    `<h3>Saved web sources for this ` +
    `${esc(workflow)}` +
    `</h3>` +
    "".concat(
      [...latest.values()]
        .map(
          (source) =>
            `<label class="prepared-source"><input type="checkbox" name="pdf" value="` +
            "".concat(esc(source.context)) +
            `" ` +
            "".concat(source.available ? "checked" : "disabled") +
            `><span><strong>` +
            "".concat(esc(source.name)) +
            `</strong><small>Captured ` +
            "".concat(esc(captureDate(source))) +
            "".concat(source.available ? " · used when checked" : " · capture files unavailable") +
            `</small></span></label>` +
            "".concat(
              source.available
                ? `<a href="${readerUrl(source)}" target="_blank" rel="noopener">Read the saved source</a>`
                : "",
            ),
        )
        .join("") || '<p class="help">No saved web source for this ticker yet.</p>',
    ) +
    `<details><summary>Prepare or refresh a Merrill Stock Story</summary><ol><li>` +
    `${
      ticker
        ? `<a href="${url}" target="_blank" rel="noopener">Open ${esc(ticker)} Stock Story in Merrill</a>`
        : "Open the ticker’s Stock Story in Merrill."
    }` +
    `</li><li>In Chrome, use File → Save Page As → Webpage, Single File. This preserves the page` +
    ` more faithfully than printing it.</li><li>Ask your desktop assistant to import the archive and` +
    ` prepare a dated source note. Then reopen this ` +
    `${esc(workflow)}` +
    ` to include it.</li></ol><p class="help">Your browser sign-in stays with you. Source gathering` +
    ` happens before ` +
    `${workflow === "brief" ? "the agent starts" : "the reviewers start"}` +
    `. Report dates and section dates remain separate from the capture date.</p></details>`
  );
}
