export function reviewBasis({ review, content, esc, button }) {
  const documents = new Map();
  for (const source of review.attachments || []) {
    if (!documents.has(source.path))
      documents.set(source.path, { ...source, pages: new Set(), whole: false });
    const document = documents.get(source.path);
    if (source.page) document.pages.add(source.page);
    else document.whole = true;
  }
  // A cited URL is evidence of a citation, not evidence that a web tool ran.
  const webSources = new Map();
  for (const link of content.querySelectorAll("a[href]")) {
    const href = link.getAttribute("href");
    if (!/^https?:\/\//i.test(href)) continue;
    try {
      const url = new URL(href);
      url.hash = "";
      if (!webSources.has(url.href))
        webSources.set(url.href, {
          url,
          label: link.textContent.trim() || url.hostname,
        });
    } catch {
      /* Malformed URLs do not establish a source. */
    }
  }
  const web = review.web_research;
  const webStatus =
    web?.used === true
      ? "Web research used"
      : web?.allowed === false
        ? "Web research off"
        : web?.allowed === true
          ? "Web allowed · use not recorded"
          : "Web research not recorded";
  const documentStatus = Array.isArray(review.attachments)
    ? review.from_discussion
      ? `Original saved inputs · ${documents.size} added document${documents.size === 1 ? "" : "s"}`
      : `${documents.size} attached document${documents.size === 1 ? "" : "s"}`
    : "Attached documents not recorded";
  const portfolioStatus = review.evidence
    ? "Saved portfolio context"
    : review.snapshot
      ? "Portfolio snapshot recorded"
      : "Portfolio context not recorded";
  const documentList = [...documents.values()]
    .map((source) => {
      const pages = source.whole
        ? "Whole document"
        : "Pages " + [...source.pages].sort((a, b) => a - b).join(", ");
      const name = esc(source.name || source.path.split("/").at(-1));
      const date = source.captured
        ? "Captured " + source.captured.slice(0, 10)
        : source.report_date || "Date not recorded";
      return (
        `<li>` +
        `${
          source.path.startsWith("research/")
            ? `<a href="${esc(source.path)}${source.whole ? "" : "#page=" + Math.min(...source.pages)}">${name}</a>`
            : name
        }` +
        `<small>` +
        `${esc(date)}` +
        ` · ` +
        `${esc(source.captured ? "Prepared source note; section dates vary" : pages)}` +
        `</small></li>`
      );
    })
    .join("");
  const webList = [...webSources.values()]
    .map(
      ({ url, label }) =>
        `<li><a href="${esc(url.href)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a><small>${esc(url.hostname)}</small></li>`,
    )
    .join("");
  return (
    `<section class="review-basis" aria-label="Review basis">
    <div` +
    ` class="review-basis-line"><strong>Based on</strong><span>` +
    `${documentStatus}` +
    `</span><span>` +
    `${portfolioStatus}` +
    `</span><span class="review-web-status">` +
    `${webStatus}` +
    `</span></div>
    <details><summary>View sources</summary><div class="review-basis-sources` +
    ` markdown">
      <section><h3>Documents provided to ` +
    `${review.from_discussion ? "this follow-up conversation (additional sources)" : review.reused_from ? "updated reviewers and synthesis" : "reviewers"}` +
    `</h3>` +
    `${
      documentList
        ? `<ul>${documentList}</ul>`
        : `<p>${review.from_discussion ? "This follow-up used the original saved inputs. No additional documents were attached; inspect the saved inputs below for the original sources." : Array.isArray(review.attachments) ? "No original documents attached." : "The attached-document list was not recorded."}</p>`
    }` +
    `</section>
      <section><h3>Web sources cited (` +
    `${webSources.size}` +
    `)</h3>` +
    `${webList ? `<ul>${webList}</ul>` : "<p>No external web links cited in this review.</p>"}` +
    `</section>
    </div><p class="help">Attached documents were provided as context. Cited web` +
    ` pages are the sources linked in the review, not a complete search history or a guarantee that` +
    ` every claim was checked.</p>` +
    `${web?.recorded_from ? `<p class="help">${esc(web.recorded_from)}</p>` : ""}` +
    `${review.evidence ? button("Open saved portfolio context", "file", `data-path="${esc(review.evidence)}"`) : ""}` +
    `${review.evidence ? button("Inspect all saved inputs", "review-context", `data-path="${esc(review.path)}"`) : ""}` +
    `</details>
  </section>`
  );
}
