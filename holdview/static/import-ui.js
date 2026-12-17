import {preparePdfImports,pdfImportPreview,pdfImportDetails} from "./pdf-import-preview.js";
import { looksLikeResearch } from "./inbox-ui.js";
export function setupImportUI({ api, esc, modal, refresh, toast, manualImportDialog }) {
  const $ = (s) => document.querySelector(s);
  async function encode(file) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768)
      binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return { name: file.name, data: btoa(binary) };
  }
  function open() {
    modal(
      "Import broker exports or research",
      `<div class="button-row"><button class="pill-btn" data-action="fresh-data">Check Downloads` +
        ` inbox</button><span id="importInboxHint" class="help"></span></div><div id="importDropZone"` +
        ` class="import-drop-zone"><strong>Drop your Merrill export pack, research` +
        ` PDFs or saved Stock Story pages</strong><p>Holdings, tax lots, quarterly activity and yearly realized gain/loss files.` +
        ` Merrill headers are recognized exactly; no column mapping.</p><label class="pill-btn">Choose` +
        ` files<input id="csvFile" aria-label="Broker CSVs, research PDFs or saved pages" type="file"` +
        ` accept=".csv,.pdf,.mhtml,.mht" multiple></label></div><p class="help">Use the tabular Download/Export` +
        ` files. Account/Portfolio Summary is a free-form report and cannot be imported.</p><div` +
        ` id="importPreview" aria-live="polite"></div><button class="pill-btn" id="manualImport">Other` +
        ` CSV / manual mapping</button>`,
    );
    const inboxHint = $("#importInboxHint");
    const checkInbox = async () => {
      const result = await api("/api/inbox/scan", {});
      if (!inboxHint.isConnected) return;
      // Say what is actually waiting: research files by stock as well as broker spreadsheets.
      const research = result.candidates.filter(looksLikeResearch);
      const stocks = [...new Set(research.map((r) => r.identity?.ticker).filter(Boolean))];
      const parts = [];
      if (research.length)
        parts.push(`${research.length} research file${research.length === 1 ? "" : "s"}` +
          (stocks.length ? ` for ${stocks.slice(0, 3).join(", ")}${stocks.length > 3 ? ` +${stocks.length - 3}` : ""}` : ""));
      if (result.selected.length)
        parts.push(`${result.selected.length} broker export${result.selected.length === 1 ? "" : "s"}`);
      inboxHint.textContent = parts.length ? parts.join(" · ") + " waiting in Downloads" : "Nothing new in Downloads";
    };
    checkInbox().catch(() => {});
    const inboxTimer = setInterval(() => {
      if (!inboxHint.isConnected || !$("#modal").open) return clearInterval(inboxTimer);
      checkInbox().catch(() => {});
    }, 30000);
    $("#manualImport").onclick = () => manualImportDialog();
    $("#csvFile").onchange = (e) => choose([...e.target.files]);
    const zone = $("#importDropZone");
    zone.ondragover = (e) => {
      e.preventDefault();
      zone.classList.add("drag-over");
    };
    zone.ondragleave = () => zone.classList.remove("drag-over");
    zone.ondrop = (e) => {
      e.preventDefault();
      zone.classList.remove("drag-over");
      choose([...e.dataTransfer.files]);
    };
  }
  async function choose(files) {
    const target = $("#importPreview");
    target.textContent = "Validating the selected files…";
    try {
      if (!files.length) throw Error("this needs at least one export or PDF");
      const csv = files.filter((f) => f.name.toLowerCase().endsWith(".csv")),
        pdf = files.filter((f) => f.name.toLowerCase().endsWith(".pdf")),
        pages = files.filter((f) => /\.(mhtml?|html?)$/i.test(f.name));
      if (csv.length + pdf.length + pages.length !== files.length)
        throw Error("this needs CSV exports, research PDFs or saved web pages (.mhtml)");
      // Saved pages (a Merrill Stock Story, say) need no preview: each one names its stock.
      if (pages.length) {
        let added = 0;
        for (const file of pages) {
          const saved = await api("/api/research/web/upload", await encode(file));
          if (!saved.duplicate) added++;
        }
        toast(`${added ? `Added ${added} saved page${added === 1 ? "" : "s"}` : "Saved pages were already in this workspace"}`);
        await refresh(false);
        if (!csv.length && !pdf.length) {
          target.textContent = "";
          return;
        }
      }
      if (csv.length === 1 && !pdf.length) {
        const text = await csv[0].text(),
          inspected = await api("/api/import/inspect", { content: text });
        if (
          inspected.format !== "merrill" &&
          !inspected.headers.some((h) => ["Account #", "Account Registration", "COB Date"].includes(h))
        ) {
          manualImportDialog(csv[0]);
          return;
        }
      }
      const encoded = await Promise.all(csv.map(encode));
      const result = csv.length ? await api("/api/import/merrill/preview", { files: encoded }) : null;
      if (!target.isConnected) return;
      const prepared=await preparePdfImports(api,pdf);
      if(!target.isConnected)return;
      const summary = result?.summary;
      if (result && !result.files.length && !pdf.length) {
        target.innerHTML =
          `<h3>Already imported</h3><p>All ` +
          `${csv.length}` +
          ` selected files are already in this workspace. Nothing will be added or counted twice.</p><p` +
          ` class="help">Your existing positions, activity and snapshots are unchanged.</p><button` +
          ` class="primary-pill" data-action="close-modal">Done</button>`;
        return;
      }
      target.innerHTML =
        `<h3>Preview & confirm</h3>` +
        "".concat(
          result
            ? `<p>Workspace after import: ` +
                `${summary.positions}` +
                ` positions · ` +
                `${summary.lots}` +
                ` lots · ` +
                `${summary.activity_rows}` +
                ` activity rows · ` +
                `${summary.realized_lots}` +
                ` realized lots</p><div class="table-wrap"><table><thead><tr><th>File</th><th>Recognized` +
                ` type</th><th>Rows</th></tr></thead><tbody>` +
                `${result.files.map((f) => `<tr><td>${esc(f.name)}</td><td>${esc(f.kind)}</td><td>${f.rows}</td></tr>`).join("")}` +
                `</tbody></table></div>` +
                `${
                  summary.identical_activity_groups
                    ? `<p class="callout">Possible duplicate activity: ` +
                      `${summary.identical_activity_groups}` +
                      ` group(s) of identical rows in the source export; both occurrences are retained. This does not` +
                      ` mean the files were imported twice. Check these rows against your statement.</p>`
                    : ""
                }` +
                `${
                  summary.unclassified_positions
                    ? `<p class="help">` +
                      `${summary.unclassified_positions}` +
                      ` holdings still need a stock/fund label. Their values are included. Use Fill missing categories` +
                      ` on Portfolio to look up the labels.</p>`
                    : ""
                }` +
                `${summary.warnings.map((w) => `<p class="callout">${esc(w)}</p>`).join("")}` +
                `<details><summary>Positions and special rows</summary><div` +
                ` class="table-wrap"><table><thead><tr><th>Security</th><th>Account</th><th>Shares</th><th>Value` +
                `</th><th>Cost basis from lots</th></tr></thead><tbody>` +
                "".concat(
                  result.positions
                    .map(
                      (p) =>
                        `<tr><td>` +
                        "".concat(esc(p.ticker)) +
                        "".concat(
                          p.active_ticker === "false"
                            ? "<small> No active market ticker / cash sweep</small>"
                            : "",
                        ) +
                        `</td><td>` +
                        "".concat(esc(p.registration)) +
                        `</td><td>` +
                        "".concat(esc(p.shares)) +
                        `</td><td>` +
                        "".concat(esc(p.market_value || "Unavailable")) +
                        `</td><td>` +
                        "".concat(esc(p.cost_basis || "Unavailable")) +
                        `</td></tr>`,
                    )
                    .join(""),
                ) +
                `</tbody></table></div></details>` +
                "".concat(
                  result.files.some((f) => f.kind === "transactions")
                    ? `<fieldset id="activityAccounts"><legend>Accounts selected when exporting activity</legend><p` +
                        ` class="help">Confirm accounts included in the export, even when an account had no activity` +
                        ` rows.</p>` +
                        "".concat(
                          result.accounts
                            .map(
                              (a) =>
                                `<label><input type="checkbox" value="${esc(a.account)}" checked> ${esc(a.label)} (${esc(a.account_type)})</label>`,
                            )
                            .join(""),
                        ) +
                        `</fieldset>`
                    : "",
                )
            : "",
        ) +
        "".concat(
          pdf.length
            ? `<p>` +
                "".concat(pdf.length) +
                ` original PDF(s): ` +
                "".concat(pdf.map((f) => esc(f.name)).join(", ")) +
                `</p>${pdfImportPreview(prepared,esc)}<label class="form-field">Set one report date for all selected PDFs (optional)<input type="date"` +
                ` id="packReportDate"></label>`
            : "",
        ) +
        `<p class="help">Original files remain unchanged. Holdings and lots are the source of truth for` +
        ` share counts.</p><button class="primary-pill" id="confirmMerrill">Confirm &` +
        ` import</button><div id="packImportError" role="alert"></div>`;
      $("#confirmMerrill").onclick = async (event) => {
        event.target.disabled = true;
        try {
          let imported;
          if (csv.length) {
            const selected = $("#activityAccounts");
            imported = await api("/api/import/merrill", {
              files: encoded,
              ...(selected
                ? {
                    activity_accounts: [...selected.querySelectorAll("input:checked")].map((i) => i.value),
                  }
                : {}),
            });
          }
          for (const [index,item] of prepared.entries())
            await api("/api/research/upload",{...item.encoded,details:{...pdfImportDetails(target,index),...($("#packReportDate").value?{report_date:$("#packReportDate").value}:{})}});
          $("#modal").close();
          await refresh();
          toast(imported?.message || "Original research PDFs imported");
        } catch (error) {
          if ($("#packImportError")) $("#packImportError").textContent = error.message;
          event.target.disabled = false;
        }
      };
    } catch (error) {
      if (target.isConnected)
        target.innerHTML = `<p class="error-banner" role="alert">${esc(error.message)}</p>`;
    }
  }
  return { open };
}
