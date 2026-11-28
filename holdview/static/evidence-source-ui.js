export function sourceCriteria(row) {
  const m = row.match || {};
  return [
    row.requested_by === "code" && row.type === "research" && "Report dated within the past 365 days",
    m.provider && `Provider: ${m.provider}`,
    m.title && `Document: ${m.title}`,
    m.filing_form && `SEC form: ${m.filing_form}`,
    m.not_before && `Dated on/after ${m.not_before}`,
    m.not_after && `Dated on/before ${m.not_after}`,
    m.tax_year && `Tax year: ${m.tax_year}`,
    row.url && `Source: ${row.url}`,
  ]
    .filter(Boolean)
    .join(" · ");
}

export function requestChoices({ data, tickers, esc }) {
  const symbols = tickers
    .toUpperCase()
    .split(",")
    .map((t) => t.trim());
  const rows = (data.evidence_requests?.requests || []).filter(
    (r) =>
      r.status === "open" && ["research", "web", "filings"].includes(r.type) && symbols.includes(r.ticker),
  );
  if (!rows.length) return "";
  return (
    `<fieldset class="source-requests"><legend>Does this PDF answer a missing item? <span` +
    ` class="muted">optional</span></legend><p class="help">Check only the items you verified in` +
    ` this document. A matching ticker alone is not enough.</p>` +
    "".concat(
      rows
        .map(
          (r) =>
            `<label><input type="checkbox" name="fulfills" value="` +
            "".concat(esc(r.id)) +
            `"><span>` +
            "".concat(esc(r.need)) +
            `<small>` +
            "".concat(esc(sourceCriteria(r))) +
            `</small></span></label>`,
        )
        .join(""),
    ) +
    `</fieldset>`
  );
}

export function setupEvidenceSources({ state, api, esc, modal, field, formTask, refresh, toast }) {
  const $ = (s) => document.querySelector(s);
  function open(id) {
    const row = state.data.evidence_requests.requests.find((r) => r.id === id);
    if (!row) throw Error("Refresh the evidence requests before choosing a source.");
    const reports = state.data.research.filter(
      (r) => !r.tickers || r.tickers.split(",").includes(row.ticker),
    );
    const candidates = new Set(row.candidate_reports || []);
    reports.sort((a, b) => Number(candidates.has(b.path)) - Number(candidates.has(a.path)));
    modal(
      "Match a saved PDF to this request",
      `<form id="matchEvidence"><p><strong>` +
        `${esc(row.need)}` +
        `</strong></p><p class="help">` +
        `${esc(sourceCriteria(row))}` +
        `</p><label class="form-field">Saved PDF<select name="path" required><option value="">Choose a` +
        ` saved PDF…</option>` +
        `${reports.map((r) => `<option value="${esc(r.path)}">${esc(r.name)}</option>`).join("")}` +
        `</select></label><a class="pill-btn" id="inspectMatchedPdf" hidden target="_blank"` +
        ` rel="noopener">Read this PDF ↗</a>` +
        `${field("Report date (from the document, if stated)", "report_date", "date")}` +
        `${field("Original source URL", "source_url", "url", row.url || "")}` +
        `<p class="help">The original PDF and prior reviews stay unchanged. The confirmed source is` +
        ` selected for future briefs and reviews; you can change that selection.</p><label` +
        ` class="setup-confirm"><input type="checkbox" name="confirmed" required> I checked that this` +
        ` PDF answers the exact request above, including its provider and date` +
        ` requirements.</label><button type="submit" class="primary-pill">Use this` +
        ` source</button></form>`,
    );
    const form = $("#matchEvidence");
    form.elements.report_date.required =
      row.requested_by === "code" || !!(row.match?.not_before || row.match?.not_after);
    form.elements.source_url.required = !!row.url;
    form.elements.path.onchange = () => {
      form.elements.confirmed.checked = false;
      const report = reports.find((r) => r.path === form.elements.path.value);
      const link = $("#inspectMatchedPdf");
      link.hidden = !report;
      if (report) link.href = "/api/file?path=" + encodeURIComponent(report.path);
      form.elements.report_date.value = report?.report_date || "";
      form.elements.source_url.value = report?.source_url || row.url || "";
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        await api("/api/evidence/confirm-source", {
          ...Object.fromEntries(new FormData(form)),
          tickers: row.ticker,
          fulfills: [row.id],
          confirmed: form.elements.confirmed.checked,
        });
        $("#modal").close();
        await refresh();
        toast("Source confirmed · ready for the affected review passes");
      });
    };
  }
  return { open };
}
