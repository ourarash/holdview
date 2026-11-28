export function signalChecks(review, esc) {
  const checks = Object.entries(review.signal_checks || {});
  if (!checks.length) return "";
  const bad = checks.filter(([, check]) => check.status === "mismatch");
  return `<details class="review-signal-checks ${bad.length ? "callout" : ""}" ${bad.length ? "open" : ""}>
    <summary>Signal figure checks · ${bad.length ? `${bad.length} responses need attention` : "view what was checked"}</summary>
    <p class="help">Only figures explicitly declared by an agent are checked against the frozen signal snapshot.
    Other prose is not certified. Open Saved facts below to inspect the evidence.</p>
    ${checks
      .map(
        ([role, c]) => `<div><strong>${esc(role)}</strong><p>${esc(c.message)}</p>
      ${(c.claims || [])
        .map(
          (r) => `<p class="help">${esc(r.claim?.metric || "Unknown metric")}: quoted ${esc(r.claim?.value)};
      frozen value ${esc(r.expected ?? "Unavailable")} · ${esc(r.reason)}</p>`,
        )
        .join("")}</div>`,
      )
      .join("")}</details>`;
}
