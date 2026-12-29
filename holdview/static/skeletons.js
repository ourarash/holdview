// Shared calm loading skeletons matching Holdview's Graphite card & ticket layouts.

export function findingsHomeSkeleton() {
  const row =
    `<article class="finding-row ticket-list-row" aria-hidden="true">` +
    `<div class="ticket-row-main skeleton-card">` +
    `<div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill"></span><span class="skeleton-line short"></span></div>` +
    `<span class="skeleton-line med"></span>` +
    `<span class="skeleton-line short"></span>` +
    `</div></article>`;
  return `<section class="card" aria-label="Findings" aria-busy="true"><div class="section-heading"><h2>Findings</h2><span class="skeleton-pill"></span></div>${row}${row}</section>`;
}

export function ticketListSkeleton(title = "Findings", rows = 3) {
  const row =
    `<article class="finding-row ticket-list-row" aria-hidden="true">` +
    `<div class="ticket-row-main skeleton-card">` +
    `<div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill"></span><span class="skeleton-line short"></span></div>` +
    `<span class="skeleton-line med"></span>` +
    `<span class="skeleton-line short"></span>` +
    `<div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill"></span><span class="skeleton-pill"></span></div>` +
    `</div></article>`;
  return (
    `<div class="ticket-page-header" aria-busy="true"><div><h1>${title}</h1><div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill"></span></div></div></div>` +
    `<section class="ticket-toolbar card skeleton-card" aria-hidden="true"><div class="skeleton-pills"><span class="skeleton-line med"></span><span class="skeleton-pill"></span></div><div class="skeleton-pills"><span class="skeleton-pill"></span><span class="skeleton-pill"></span><span class="skeleton-pill"></span><span class="skeleton-pill"></span></div></section>` +
    `<section class="card ticket-list-card" aria-busy="true" aria-label="Loading ${title.toLowerCase()}">${Array.from({ length: rows }, () => row).join("")}</section>`
  );
}

export function caseDetailSkeleton() {
  return (
    `<article class="case-ticket" aria-busy="true" aria-label="Loading case">` +
    `<header class="case-ticket-header"><div class="skeleton-pills"><span class="skeleton-pill"></span></div><div class="skeleton-line med skeleton-title"></div></header>` +
    `<section class="card case-content skeleton-card">` +
    `<div class="case-metadata"><div class="case-metadata-fields"><div class="skeleton-metric"></div><div class="skeleton-metric"></div><div class="skeleton-metric"></div></div></div>` +
    `<div class="case-description skeleton-card"><span class="skeleton-line short"></span><span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line short"></span></div>` +
    `</section>` +
    `<section class="card case-comments skeleton-card"><span class="skeleton-line short"></span><span class="skeleton-line"></span><span class="skeleton-line med"></span></section>` +
    `</article>`
  );
}

export function listCardSkeleton({ heading = "", statusText = "", rows = 3, cls = "", attrs = "" } = {}) {
  const lines = Array.from({ length: rows }, (_, i) =>
    `<span class="skeleton-line${i % 3 === 2 ? " short" : i % 2 ? " med" : ""}"></span>`,
  ).join("");
  return (
    `<section class="card skeleton-card${cls ? ` ${cls}` : ""}" aria-busy="true"${attrs ? ` ${attrs}` : ""}>` +
    `${heading ? `<div class="card-header"><h3>${heading}</h3></div>` : ""}` +
    `${statusText ? `<p class="help" role="status">${statusText}</p>` : ""}` +
    `${lines}</section>`
  );
}

export function metricsCardSkeleton({ heading = "Key numbers", statusText = "Loading saved numbers…", cls = "market-card market-fund-card" } = {}) {
  return (
    `<section class="card ${cls} skeleton-card" aria-busy="true">` +
    `<div class="card-header"><h3>${heading}</h3></div>` +
    `${statusText ? `<p class="help" role="status">${statusText}</p>` : ""}` +
    `<div class="kn-grid kn-grid-3" aria-hidden="true"><div class="skeleton-metric"></div><div class="skeleton-metric"></div><div class="skeleton-metric"></div></div>` +
    `<span class="skeleton-line med" aria-hidden="true"></span>` +
    `</section>`
  );
}
