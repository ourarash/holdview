// Display saved, code-verified facts. Never substitute today's prices in an old overview.
export function overviewRows({ overview, session, esc, button }) {
  const factsFor = (row) =>
    Object.fromEntries(
      [
        ...Object.values(overview.facts || {}).filter((f) => f.ticker === row.ticker),
        ...(row.facts || []),
      ].map((f) => [f.field, f]),
    );
  const missingFor = (facts) =>
    String(facts.missing_data?.value || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  const sharedSector = overview.ranked.filter((row) => missingFor(factsFor(row)).includes("sector")).length;
  const action = (label, name, help) => button(label, name, `type="button" title="${esc(help)}"`);
  const money = (fact) =>
    fact
      ? `${fact.value.startsWith("-") ? "−" : ""}$${esc(fact.display.replace(/^-/, ""))}`
      : '<span class="muted">Unavailable</span>';
  const reasons = (row, facts) => {
    const tags = [];
    if (row.reason_tags.includes("concentration"))
      tags.push(
        `<span class="badge badge-warn">Above ${esc(facts.cap?.display || "unknown")} % threshold</span>`,
      );
    if (row.reason_tags.includes("tax_loss"))
      tags.push(`<span class="badge badge-neutral">Long-term loss ${money(facts.tax_loss)}</span>`);
    if (row.reason_tags.includes("near_long_term"))
      tags.push(
        `<span class="badge badge-info">Long-term in ${esc(facts.near_long_term?.display || "unknown")} days</span>`,
      );
    if (row.reason_tags.includes("policy_fit"))
      tags.push(
        '<span class="badge badge-neutral" title="Agent judgment about your investing preferences">Portfolio fit</span>',
      );
    for (const gap of missingFor(facts).filter((g) => g !== "sector")) {
      const label =
        {
          "cost basis": "Basis unavailable",
          price: "Price unavailable",
          "unrealized gain/loss": "Gain unavailable",
          "asset classification": "Category unknown",
        }[gap] || `${gap} unavailable`;
      const name =
        gap === "price" ? "refresh-all" : gap === "asset classification" ? "classify-assets" : "fresh-data";
      tags.push(action(label, name, "Get the missing source data; update the overview afterward."));
    }
    return tags.join("") || '<span class="muted">Review suggested</span>';
  };
  return (
    `${
      sharedSector
        ? `<div class="overview-gaps"><span class="badge badge-neutral" title="Sector labels were missing` +
          ` when this overview was saved. Update the overview after fetching sectors.">Sector unknown · ` +
          `${sharedSector}` +
          ` holding` +
          `${sharedSector === 1 ? "" : "s"}` +
          `</span>` +
          `${action("Fetch SEC sectors", "filings", "Fetch current sector labels, then update this saved overview.")}` +
          `</div>`
        : ""
    }` +
    `<div class="table-wrap"><table class="overview-table"><thead><tr><th>Holding</th><th` +
    ` class="num">% of portfolio</th><th class="num">Unrealized gain / loss</th><th>Why` +
    ` review</th></tr></thead><tbody>` +
    "".concat(
      overview.ranked
        .map((row, i) => {
          const f = factsFor(row),
            selected = session.picked ? session.selected.includes(row.ticker) : i < 5;
          return (
            `<tr><td><label class="overview-choice"><input type="checkbox" name="holding" value="` +
            "".concat(esc(row.ticker)) +
            `" aria-label="Select ` +
            "".concat(esc(row.ticker)) +
            ` for this session" ` +
            "".concat(selected ? "checked" : "") +
            `><b class="ticker-pill">` +
            "".concat(esc(row.ticker)) +
            `</b></label></td><td class="num">` +
            "".concat(
              f.weight_total ? esc(f.weight_total.display) + "%" : '<span class="muted">Unavailable</span>',
            ) +
            `</td><td class="num ` +
            "".concat(
              f.gain?.value.startsWith("-")
                ? "text-danger"
                : f.gain && !/^0(?:\.0+)?$/.test(f.gain.value)
                  ? "text-success"
                  : "",
            ) +
            `">` +
            "".concat(money(f.gain)) +
            `</td><td><div class="overview-reasons">` +
            "".concat(reasons(row, f)) +
            `</div></td></tr>`
          );
        })
        .join(""),
    ) +
    `</tbody></table></div>`
  );
}
