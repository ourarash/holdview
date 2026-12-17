import { requestChoices } from "./evidence-source-ui.js";
import { guidedChecklist, copyInstructions } from "./guided-downloads.js";
import { evidencePanel } from "./evidence-ui.js";

const labels = {
  positions: "Holdings",
  lots: "Tax lots",
  transactions: "Activity",
  realized: "Realized gain/loss",
  pdf: "Optional research PDF",
  web: "Saved web page",
  unknown: "Not recognized",
};
const RESEARCH = ["pdf", "web"];
const day = (iso) =>
  iso ? new Date(iso + "T12:00:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "";
// "CFRA Stock Report · Dec 1, 2026" from what the file's own first page says.
function reportLabel(r) {
  const who = r.identity || {};
  const what = [who.provider !== "Merrill" ? who.provider : "", who.report_type].filter(Boolean).join(" ") ||
    (r.kind === "web" ? "Saved web page" : "Research PDF");
  return [what, day(who.report_date)].filter(Boolean).join(" · ");
}
// A file looks like research when Holdview found a stock or a research publisher in it. Payslips,
// receipts and other personal PDFs in Downloads are neither, and stay out of the way.
export const looksLikeResearch = (r) => RESEARCH.includes(r.kind) && Boolean(r.identity?.ticker || r.identity?.provider);
// Research files grouped by the stock they are about; files with no stock come last, keyed "".
function researchGroups(candidates) {
  const groups = new Map();
  for (const r of candidates.filter(looksLikeResearch)) {
    const key = r.identity?.ticker || "";
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(r);
  }
  return [...groups].sort(([a], [b]) => (!a) - (!b) || a.localeCompare(b));
}
export function inboxBanner({ data, esc, button }) {
  const inbox = data.inbox;
  if (!inbox) return "";
  const symbols = [
    ...data.portfolio.holdings.map((h) => h.ticker),
    ...(data.watchlist || []).map((w) => w.ticker),
    ...(data.evidence_requests?.requests || []).map((r) => r.ticker),
  ];
  const rows = inbox.candidates.filter(
    (r) =>
      r.kind !== "unknown" &&
      !r.superseded &&
      (!RESEARCH.includes(r.kind) ||
        symbols.includes(r.identity?.ticker) ||
        symbols.some(
          (symbol) =>
            r.name.toUpperCase().startsWith(symbol) &&
            !/^[A-Z0-9]/.test(r.name.toUpperCase().slice(symbol.length)),
        )),
  );
  const dates = data.portfolio.snapshot.accounts
    .map((a) => a.as_of)
    .filter(Boolean)
    .sort();
  const stale = dates.length && Date.now() - new Date(dates[0] + "T12:00:00").getTime() > 14 * 86400000;
  if (!rows.length && !stale) return "";
  return (
    `<aside class="card inbox-banner" role="region" aria-label="Downloads inbox"><div><strong>` +
    `${
      rows.length
        ? `${rows.length} new file${rows.length === 1 ? "" : "s"} waiting`
        : "Your holdings need a fresh export"
    }` +
    `</strong><small>` +
    `${
      rows.length
        ? esc(
            rows
              .map((r) => labels[r.kind])
              .filter((v, i, a) => a.indexOf(v) === i)
              .join(" · "),
          )
        : `Oldest account date: ${esc(dates[0])}`
    }` +
    `</small></div>` +
    `${button(rows.length ? "Review & import" : "Get fresh data", "fresh-data")}` +
    `</aside>`
  );
}

export function setupInboxUI(host) {
  const { state, api, esc, button, modal, field, formTask, refresh, toast, money } = host;
  const $ = (s) => document.querySelector(s);
  let timer,
    selection,
    current,
    previewed = [];
  const selected = () =>
    [...document.querySelectorAll("#inboxResults input[name=inbox-file]:checked")].map((e) => e.value);
  function renderPreview(result) {
    const s = result.summary;
    return (
      `<h3>Preview & confirm</h3><p>` +
      `${s.positions}` +
      ` positions · ` +
      `${s.lots}` +
      ` lots · ` +
      `${s.activity_rows}` +
      ` activity rows · ` +
      `${s.realized_lots}` +
      ` realized lots</p><p class="help">Lots and holdings checked where both have the same COB date.` +
      ` Missing or stale lots remain unavailable.</p><div` +
      ` class="table-wrap"><table><thead><tr><th>Account</th><th>Holdings</th><th>Lots</th><th>Recorde` +
      `d activity span</th></tr></thead><tbody>` +
      "".concat(
        result.accounts
          .map(
            (a) =>
              `<tr><td>` +
              "".concat(esc(a.label)) +
              `</td><td>` +
              "".concat(esc(a.as_of)) +
              `</td><td>` +
              "".concat(esc(a.lots_as_of || "Unavailable")) +
              `</td><td>` +
              "".concat(
                esc(
                  a.transactions_from && a.transactions_through
                    ? a.transactions_from + " → " + a.transactions_through
                    : "Unavailable",
                ),
              ) +
              `</td></tr>`,
          )
          .join(""),
      ) +
      `</tbody></table></div>` +
      `${s.warnings.map((w) => `<p class="callout">${esc(w)}</p>`).join("")}` +
      "".concat(
        s.identical_activity_groups
          ? `<p class="help">` +
              "".concat(s.identical_activity_groups) +
              ` identical activity group(s) retained from the original export. Check these against your` +
              ` statement.</p>`
          : "",
      ) +
      `<p class="help">Activity dates describe imported records. Days without a covering export remain` +
      ` unavailable.</p>` +
      `${button("Confirm & import selected files", "inbox-confirm", "", true)}`
    );
  }
  function paint(inbox) {
    current = inbox;
    const target = $("#inboxResults");
    if (!target) return;
    const picks = selection || new Set(inbox.selected);
    selection = picks;
    const sameDefaults = JSON.stringify([...picks].sort()) === JSON.stringify([...inbox.selected].sort());
    previewed = sameDefaults && inbox.preview ? [...picks].sort() : [];
    const companies = Object.fromEntries(
      (state.data.portfolio?.holdings || []).map((h) => [h.ticker, h.quote?.company_name || h.description || ""]),
    );
    const groups = researchGroups(inbox.candidates);
    const research = groups.length
      ? `<section class="inbox-research" aria-label="Research for your stocks"><h3>Research for your stocks</h3>` +
        groups
          .map(([ticker, rows]) => {
            // A file Holdview could not place is added on its own; a placed one only needs a correction.
            const one = ticker ? "Edit" : "Add as research";
            const named = rows.filter((r) => r.identity?.ticker_from === "file name").length;
            const list = rows
              .map(
                (r) =>
                  `<li><span class="inbox-report">${esc(reportLabel(r))}</span><small>${esc(r.name)}` +
                  `${r.identity?.ticker_from === "file name" ? ` · <span class="text-warning">stock matched from the file name</span>` : ""}` +
                  `</small>${r.kind === "pdf" ? button(one, "inbox-pdf", `data-id="${esc(r.id)}"${ticker ? ` aria-label="Edit details for ${esc(r.name)}"` : ""}`) : ""}</li>`,
              )
              .join("");
            if (!ticker)
              return `<div class="inbox-group"><div class="inbox-group-head"><strong>Stock not recognized</strong>` +
                `<small>Say which stock each one covers</small></div><ul>${list}</ul></div>`;
            return `<div class="inbox-group"><div class="inbox-group-head"><strong>${esc(ticker)}</strong>` +
              `${companies[ticker] ? `<small>${esc(companies[ticker])}</small>` : ""}` +
              `${button(`Add ${rows.length === 1 ? "to" : `all ${rows.length} to`} ${ticker} research`, "inbox-research", `data-stock="${esc(ticker)}" data-ids="${esc(rows.map((r) => r.id).join(","))}"`, true)}</div>` +
              `<ul>${list}</ul>` +
              `<p class="help">${named ? "Check the file-name matches before adding." : `Each file's first page names ${esc(ticker)}.`}` +
              ` Originals stay in your folder.</p></div>`;
          })
          .join("") +
        `</section>`
      : "";
    const others = inbox.candidates.filter((r) => RESEARCH.includes(r.kind) && !looksLikeResearch(r));
    const otherList = others.length
      ? `<details class="inbox-others"><summary>${others.length} other PDF${others.length === 1 ? "" : "s"} in this folder` +
        ` <small>no stock or research publisher found in them</small></summary><ul>` +
        others
          .map((r) => `<li><span>${esc(r.name)}</span>${button("Add as research", "inbox-pdf", `data-id="${esc(r.id)}"`)}</li>`)
          .join("") +
        `</ul></details>`
      : "";
    const exports = inbox.candidates.filter((r) => !RESEARCH.includes(r.kind));
    target.innerHTML =
      research +
      otherList +
      `<h3 class="inbox-exports-title">Broker exports</h3><p class="help">` +
      `${esc(inbox.folder)}` +
      ` · checked ` +
      `${new Date().toLocaleTimeString()}` +
      ` · originals stay in this folder</p><div class="table-wrap"><table` +
      ` class="inbox-table"><thead><tr><th></th><th>File</th><th>Recognized as</th><th>As of /` +
      ` accounts</th><th></th></tr></thead><tbody>` +
      "".concat(
        exports
          .map(
            (r) =>
              `<tr><td>` +
              "".concat(
                ["positions", "lots", "transactions", "realized"].includes(r.kind)
                  ? `<input type="checkbox" name="inbox-file" value="${esc(r.id)}" aria-label="Select ${esc(r.name)}" ${picks.has(r.id) ? "checked" : ""}>`
                  : "",
              ) +
              `</td><td>` +
              "".concat(esc(r.name)) +
              "".concat(
                r.copies.length
                  ? `<small>${r.copies.length} identical download cop${r.copies.length === 1 ? "y" : "ies"} grouped</small>`
                  : "",
              ) +
              "".concat(r.error ? `<small>${esc(r.error)}</small>` : "") +
              `</td><td>` +
              "".concat(labels[r.kind]) +
              "".concat(r.rows != null ? `<small>${r.rows} rows</small>` : "") +
              `</td><td>` +
              "".concat(esc(r.as_of || "Date unavailable")) +
              "".concat(
                r.accounts.length
                  ? `<small>${r.accounts.length} account${r.accounts.length === 1 ? "" : "s"}</small>`
                  : "",
              ) +
              "".concat(
                r.superseded
                  ? '<small class="text-warning">Superseded by a more complete or newer file</small>'
                  : "",
              ) +
              `</td><td>` +
              "".concat(
                r.kind === "pdf" ? button("Add as research", "inbox-pdf", `data-id="${esc(r.id)}"`) : "",
              ) +
              `</td></tr>`,
          )
          .join("") || '<tr><td colspan="5">No new broker exports in the last 14 days.</td></tr>',
      ) +
      `</tbody></table></div><div class="button-row">` +
      `${button("Preview selected files", "inbox-preview", "", true)}` +
      `${button("Check for new files", "inbox-scan")}` +
      `</div><div id="inboxPreview" aria-live="polite">` +
      `${inbox.error ? `<p class="callout">${esc(inbox.error)}</p>` : inbox.preview && sameDefaults ? renderPreview(inbox.preview) : ""}` +
      `</div>`;
    const guide = $("#guidedDownloads");
    if (guide) guide.innerHTML = guidedChecklist({ inbox, esc, button });
    target.querySelectorAll("input[name=inbox-file]").forEach(
      (e) =>
        (e.onchange = () => {
          selection = new Set(selected());
          previewed = [];
          $("#inboxPreview").innerHTML =
            '<p class="help">Selection changed. Preview these files before importing.</p>';
        }),
    );
  }
  async function scan() {
    const inbox = await api("/api/inbox/scan", {});
    const ids = new Set(current?.candidates.map((r) => r.id) || []);
    if (selection) for (const id of inbox.selected) if (!ids.has(id)) selection.add(id);
    state.data.inbox = inbox;
    paint(inbox);
    if (host.onScan) await host.onScan(inbox);
  }
  async function open() {
    clearInterval(timer);
    selection = null;
    modal(
      "Get fresh data",
      `<p>Download exports and research in your own browser; they show up here, sorted by stock.` +
        ` Holdview checks again every 30 seconds.</p><div class="button-row">` +
        `${button("Inbox settings", "inbox-settings")}` +
        `${button("Choose files manually", "import")}` +
        `</div><section id="inboxResults" aria-live="polite">Checking` +
        ` Downloads…</section><div id="guidedDownloads"></div><div id="inboxEvidence">` +
        `${evidencePanel({ data: state.data, esc, button, money })}` +
        `</div>`,
    );
    await scan();
    timer = setInterval(() => {
      if (!$("#inboxResults") || !$("#modal").open) return clearInterval(timer);
      if (!document.activeElement?.closest("#inboxResults input"))
        scan().catch((error) => toast(error.message));
    }, 30000);
  }
  function settings() {
    clearInterval(timer);
    modal(
      "Inbox settings",
      `<form id="inboxSettings">` +
        `${field("Watched folder", "folder", "text", state.data.inbox?.folder || "", "required")}` +
        `<p class="help">Recent CSVs and PDFs only. Nothing is moved or deleted.</p><button` +
        ` type="submit" class="primary-pill">Save folder</button></form><h3>Skipped evidence types</h3>` +
        "".concat(
          Object.keys(state.data.evidence_requests?.suppressed || {})
            .map(
              (type) =>
                `<div class="triage-row"><span>${esc(type)}</span>${button("Suggest again", "evidence-reset", `data-type="${esc(type)}"`)}</div>`,
            )
            .join("") || '<p class="help">No request types hidden.</p>',
        ) +
        `<div class="button-row">` +
        `${button("Edit workspace settings", "file", 'data-path="settings.md"')}` +
        `${button("Back to fresh data", "fresh-data")}` +
        `</div>`,
    );
    $("#inboxSettings").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        await api("/api/inbox/settings", Object.fromEntries(new FormData(e.target)));
        await refresh(false);
        await open();
      });
    };
  }
  function pdf(id) {
    clearInterval(timer);
    const row = current.candidates.find((r) => r.id === id);
    modal(
      "Confirm research PDF",
      `<form id="inboxPdf"><p>` +
        `${esc(row.name)}` +
        `</p>` +
        `${field("Descriptive title", "name", "text", row.name, "required")}` +
        `${field("Ticker(s)", "tickers", "text", row.identity?.ticker || "", 'placeholder="For example: ORCL" required')}` +
        `${field("Report date (from document, if stated)", "report_date", "date", row.identity?.report_date || "")}` +
        `${field("Original source URL (optional)", "source_url", "url")}` +
        `<div id="pdfRequests"></div><label class="setup-confirm"><input type="checkbox"` +
        ` name="confirmed" required> I checked the ticker, date and any selected missing items against` +
        ` this PDF. A blank date means unavailable.</label><button type="submit"` +
        ` class="primary-pill">Add this PDF as research</button></form>`,
    );
    const form = $("#inboxPdf");
    form.elements.tickers.oninput = () => {
      $("#pdfRequests").innerHTML = requestChoices({
        data: state.data,
        tickers: form.elements.tickers.value,
        esc,
      });
    };
    $("#inboxPdf").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        await api("/api/inbox/pdf", {
          ...Object.fromEntries(new FormData(e.target)),
          id,
          confirmed: e.target.elements.confirmed.checked,
          fulfills: new FormData(e.target).getAll("fulfills"),
        });
        await refresh(false);
        await open();
        toast("Research imported; matching evidence requests updated");
      });
    };
  }
  async function action(name, target) {
    if (name === "copy-download-instructions")
      await copyInstructions({ api, site: target.dataset.site, esc, toast });
    else if (name === "new-playbook") {
      modal(
        "Add site playbook",
        `<form id="newPlaybook">` +
          `${field("Site name (lowercase, hyphens)", "site", "text", "", 'required placeholder="my-research-site"')}` +
          `${field("Display name", "title", "text", "", "required")}` +
          `<p class="help">Starts in inbox-only mode. Edit its read-only page URLs after checking the` +
          ` site’s terms.</p><button type="submit" class="primary-pill">Create playbook</button></form>`,
      );
      $("#newPlaybook").onsubmit = (e) => {
        e.preventDefault();
        formTask(e.target, async () => {
          const result = await api(
            "/api/downloads/playbooks/new",
            Object.fromEntries(new FormData(e.target)),
          );
          await refresh(false);
          $("#modal").close();
          await host.editFile(result.path);
        });
      };
    } else if (name === "fresh-data") await open();
    else if (name === "inbox-settings") settings();
    else if (name === "inbox-scan") await scan();
    else if (name === "inbox-pdf") pdf(target.dataset.id);
    else if (name === "inbox-research") {
      const result = await api("/api/inbox/research", {
        ticker: target.dataset.stock,
        selected: target.dataset.ids.split(","),
        confirmed: true,
      });
      await refresh(false);
      await scan();
      toast(result.message);
    }
    else if (name === "inbox-preview") {
      const result = await api("/api/inbox/preview", { selected: selected() });
      previewed = selected().sort();
      $("#inboxPreview").innerHTML = renderPreview(result);
    } else if (name === "inbox-confirm") {
      if (!previewed.length || JSON.stringify(selected().sort()) !== JSON.stringify(previewed))
        throw Error("Preview the current selection before importing.");
      const result = await api("/api/inbox/import", { selected: selected() });
      selection = null;
      await refresh(false);
      await scan();
      $("#inboxEvidence").innerHTML = evidencePanel({ data: state.data, esc, button, money });
      toast(result.message);
    } else if (name === "evidence-reset") {
      await api("/api/evidence/reset", { type: target.dataset.type });
      await refresh(false);
      settings();
    } else return false;
    return true;
  }
  return { open, action, settings, scan };
}
