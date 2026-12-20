import {importInstructions} from './readiness-ui.js';
import {preparePdfImports,pdfImportPreview,pdfImportDetails} from "./pdf-import-preview.js";
import { looksLikeResearch } from "./inbox-ui.js";
export function setupImportUI({ state, api, esc, modal, refresh, toast, manualImportDialog }) {
  const $ = (s) => document.querySelector(s);
  async function encode(file) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    let binary = "";
    for (let i = 0; i < bytes.length; i += 32768)
      binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
    return { name: file.name, data: btoa(binary) };
  }
  function open(context = null) {
    modal(
      context ? `Update ${context.broker} · ${context.account_label || context.account}` : "Import broker exports or research",
      (context ? `<section class="import-context"><strong>${esc(context.kind==='lots'?'Tax lots':'Positions')} · ${esc(context.broker)} · ${esc(context.account)}</strong><p>${esc(importInstructions(context))}</p><p class="help">Importing recalculates the finding. The preview shows which accounts the file will update.</p></section>` : '') +
      `<div class="button-row"><button class="pill-btn" data-action="fresh-data">Check Downloads` +
        ` inbox</button><span id="importInboxHint" class="help"></span></div><div id="importDropZone"` +
        ` class="import-drop-zone"><strong>Drop broker downloads, research` +
        ` PDFs or saved Stock Story pages</strong><p>Merrill's export pack; Fidelity's positions, tax lots and activity;` +
        ` Schwab's positions and history exports and its Equity Award Center details; Vanguard's Download center file. Each is recognized from its columns; no column mapping.</p><label class="pill-btn">Choose` +
        ` files<input id="csvFile" aria-label="Broker CSVs, research PDFs or saved pages" type="file"` +
        ` accept=".csv,.xlsx,.pdf,.mhtml,.mht" multiple></label></div><p class="help">Use the tabular Download/Export` +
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
    $("#manualImport").onclick = () => manualImportDialog(null, context);
    $("#csvFile").onchange = (e) => choose([...e.target.files], context);
    const zone = $("#importDropZone");
    zone.ondragover = (e) => {
      e.preventDefault();
      zone.classList.add("drag-over");
    };
    zone.ondragleave = () => zone.classList.remove("drag-over");
    zone.ondrop = (e) => {
      e.preventDefault();
      zone.classList.remove("drag-over");
      choose([...e.dataTransfer.files], context);
    };
  }
  // A broker's downloads (Fidelity, Schwab, Vanguard) in one go: the positions file, then Fidelity's tax lots,
  // activity in date order and closed positions. Confirm each account's tax treatment and the dates first.
  const HISTORY_HELP = {
    Fidelity: "Each download covers every Fidelity account.",
    Schwab: "Each history file is one Schwab account.",
    Vanguard: "The download covers every account in it.",
    HSBC: "Each history file is one HSBC account.",
  };
  const REALIZED_HELP = {
    Fidelity: "Add the Closed positions download to fill it in.",
    HSBC: "Add Gain/Loss → Realized (Export to Excel) for that year to fill it in.",
  };
  function brokerPreview(target, items, broker) {
    const money = (v) => (v === "" || v == null ? "—" : Number(v).toLocaleString(undefined, { style: "currency", currency: "USD" }));
    const today = new Date().toLocaleDateString("en-CA");
    const key = broker.toLowerCase();
    const positions = items.find((i) => i.info.format === key),
      lotFiles = items.filter((i) => /-lots$/.test(i.info.format)),
      // Vanguard's one file also holds the activity: it is listed as its own row and imported second.
      activity = items.filter((i) => i.info.format === `${key}-activity`)
        .concat(positions?.info.activity?.rows ? [{ ...positions, info: { ...positions.info.activity, part: "activity" } }] : [])
        .sort((a, b) => a.info.start.localeCompare(b.info.start)),
      closed = items.filter((i) => ["fidelity-closed", "hsbc-realized"].includes(i.info.format));
    if (items.filter((i) => i.info.format === key).length > 1)
      throw Error(`this imports one ${broker} holdings file at a time: add the others after this one`);
    const info = positions?.info;
    // Schwab history files that don't name their account get a choice of the Schwab accounts.
    const schwabAccounts = [...new Map([
      ...(state.data?.portfolio?.snapshot?.accounts || []).filter((a) => a.broker === broker).map((a) => [a.account, a.nickname || a.registration || a.account]),
      ...(info?.accounts || []).map((a) => [a.account, a.name]),
    ])];
    const title = info ? "positions" : lotFiles.length ? "tax lots" : activity.length ? "activity" : "closed positions";
    const day = (v) => new Date(v + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
    target.innerHTML =
      `<h3>${esc(broker)} ${title}</h3>` +
      (info
        ? `<p>${info.positions.length} holding${info.positions.length === 1 ? "" : "s"} in ${info.accounts.length} account${info.accounts.length === 1 ? "" : "s"}.` +
          ` Importing replaces Holdview's earlier ${esc(broker)} holdings for these accounts.</p>` +
          `<label class="field">Holdings as of <input type="date" id="fidelityAsOf" style="width:auto" value="${esc(info.as_of || today)}" max="${today}"></label>` +
          (info.as_of ? "" : `<p class="help">The file has no download date, so check this is the day you downloaded it.</p>`) +
          `<div class="table-wrap"><table><thead><tr><th>Account</th><th>Holdings</th><th>Value</th><th>Tax treatment</th></tr></thead><tbody>` +
          info.accounts.map((a) =>
            `<tr><td>${esc(a.name)}${a.name === a.account ? "" : ` <small>${esc(a.masked ? "••" + a.masked : a.account)}</small>`}</td><td>${a.holdings}</td><td>${money(a.value)}</td>` +
            `<td><select data-fidelity-account="${esc(a.account)}" aria-label="Tax treatment for ${esc(a.name)}">` +
            `<option value="taxable"${a.account_type === "taxable" ? " selected" : ""}>Taxable</option>` +
            `<option value="IRA"${a.account_type === "IRA" ? " selected" : ""}>IRA / retirement</option></select></td></tr>`).join("") +
          `</tbody></table></div>` +
          (info.source === "schwab-awards"
            ? `<label class="field">Cash in the Equity Award Center <input type="number" id="awardCash" min="0" step="0.01" inputmode="decimal" style="width:10em" placeholder="0.00"></label>` : "") +
          (info.lots
            ? `<p>${info.lots.count} vests still held become tax lots (${day(info.lots.first)} to ${day(info.lots.last)}, from ${info.lots.awards} awards),` +
              ` each at the price on the day it vested.</p>` : "") +
          info.warnings.map((w) => `<p class="help">${esc(w)}</p>`).join("") +
          (info.positions.some((p) => p.asset_type === "unclassified")
            ? `<p class="help">Holdings without a stock/fund label get one from Fill missing categories on Portfolio.</p>` : "")
        : lotFiles.length || activity.length ? `<p class="help">Import the Positions file first if Holdview doesn't have these accounts yet.</p>` : "") +
      (lotFiles.length
        ? `<h4>Tax lots</h4><ul class="fidelity-lots">` +
          lotFiles.map(({ info: l }) => {
            const shares = l.lots.reduce((sum, lot) => sum + Number(lot.shares), 0),
              count = `${l.lots.length} lot${l.lots.length === 1 ? "" : "s"}`;
            // HSBC's Unrealized Gain/Loss holds every holding's lots for the account, and replaces its earlier lots.
            if (!l.ticker) {
              const holdings = new Set(l.lots.map((lot) => lot.ticker)).size;
              return `<li><strong>All holdings</strong> in ${esc(l.account)} · ${count} across ${holdings} holding${holdings === 1 ? "" : "s"}</li>` +
                (l.warnings || []).map((w) => `<li class="help">${esc(w)}</li>`).join("");
            }
            return `<li><strong>${esc(l.ticker)}</strong> in ${esc(l.account_name)} · ${count}, ${shares.toLocaleString()} shares</li>`;
          }).join("") + `</ul>`
        : broker === "Fidelity" && info && info.accounts.some((a) => a.account_type === "taxable")
          ? `<p class="help">For the tax estimate before a sale, add each taxable holding's lots: open the holding on Fidelity's` +
            ` Positions page and choose Download tax lots.</p>` : "") +
      (activity.length
        ? `<h4>Activity</h4><p class="help">${HISTORY_HELP[broker] || ""} Check each file's dates match the period you chose on ${esc(broker)};` +
          ` a day with no activity still counts as covered.</p><div class="table-wrap"><table><thead><tr><th>File</th>${broker === "Schwab" ? "<th>Account</th>" : ""}<th>Rows</th><th>From</th><th>To</th></tr></thead><tbody>` +
          activity.map(({ file, info: a }, i) =>
            `<tr><td>${esc(file.name)}${a.sales ? ` <small>${a.sales} sale${a.sales === 1 ? "" : "s"}</small>` : ""}</td>` +
            (broker === "Schwab"
              ? `<td><select data-activity-account="${i}" aria-label="Account for ${esc(file.name)}">${a.account ? "" : `<option value="">Choose…</option>`}` +
                schwabAccounts.map(([id, name]) => `<option value="${esc(id)}"${id === a.account ? " selected" : ""}>${esc(name)}</option>`).join("") +
                `</select></td>` : "") +
            `<td>${a.rows}</td>` +
            `<td><input type="date" style="width:auto" data-activity-start="${i}" value="${esc(a.start)}" max="${today}" aria-label="Activity from, ${esc(file.name)}"></td>` +
            `<td><input type="date" style="width:auto" data-activity-end="${i}" value="${esc(a.end)}" max="${today}" aria-label="Activity to, ${esc(file.name)}"></td></tr>`).join("") +
          `</tbody></table></div>` +
          (activity.some((a) => a.info.identical)
            ? `<p class="help">Some rows repeat exactly (two equal purchases on one day, say). Holdview keeps each one.</p>` : "") +
          (activity.some((a) => a.info.sales) && !closed.length
            ? `<p class="help">Sales arrive without their gain or loss. ${REALIZED_HELP[broker] || ""}</p>` : "")
        : "") +
      (closed.length
        ? `<h4>${broker === "HSBC" ? "Realized gains" : "Closed positions"}</h4><ul class="fidelity-closed">` +
          closed.flatMap(({ info: c }) => c.format === "hsbc-realized"
            ? [`<li>Realized gain or loss for ${c.sales} sale${c.sales === 1 ? "" : "s"}, matched to the sales in the history</li>`]
            : c.rows.map((r) => `<li><strong>${esc(r.ticker)}</strong> ${c.year} · realized ${money(r.total)}</li>`)).join("") + `</ul>`
        : "") +
      `<div class="button-row"><button class="primary-pill" id="fidelityImport">Import</button></div>`;
    $("#fidelityImport").onclick = async (e) => {
      e.target.disabled = true;
      const done = [];
      try {
        // Ask for every missing choice before importing anything, so a retry starts clean.
        const unnamed = activity.find((item, i) => target.querySelector(`[data-activity-account="${i}"]`)?.value === "");
        if (unnamed) throw Error(`Choose the Schwab account for ${unnamed.file.name}`);
        if (positions) {
          const account_types = Object.fromEntries([...target.querySelectorAll("[data-fidelity-account]")].map((el) => [el.dataset.fidelityAccount, el.value]));
          const result = await api("/api/import", { content: positions.text, filename: positions.file.originalName || positions.file.name, metadata: { as_of: $("#fidelityAsOf").value, account_types, part: "positions", ...($("#awardCash")?.value ? { cash: $("#awardCash").value } : {}) } });
          done.push(result.duplicate ? "positions already imported" : `${result.rows} holdings`);
          if (info.lots) {
            const lots = await api("/api/import", { content: positions.text, filename: positions.file.originalName || positions.file.name, metadata: { as_of: $("#fidelityAsOf").value, part: "lots" } });
            done.push(lots.duplicate ? "tax lots already imported" : `${lots.rows} tax lots`);
          }
        }
        let lotCount = 0;
        for (const item of lotFiles) {
          const result = await api("/api/import", { content: item.text, filename: item.file.originalName || item.file.name });
          if (!result.duplicate) lotCount += result.rows;
        }
        if (lotFiles.length) done.push(lotCount ? `${lotCount} tax lots` : "tax lots already imported");
        let activityCount = 0;
        for (const [i, item] of activity.entries()) {
          const metadata = { coverage_start: target.querySelector(`[data-activity-start="${i}"]`).value, coverage_end: target.querySelector(`[data-activity-end="${i}"]`).value };
          if (item.info.part) metadata.part = item.info.part;
          const account = target.querySelector(`[data-activity-account="${i}"]`);
          if (account) metadata.account = account.value;
          const result = await api("/api/import", { content: item.text, filename: item.file.originalName || item.file.name, metadata });
          if (!result.duplicate) activityCount += result.rows;
        }
        if (activity.length)
          done.push(activityCount ? `${activityCount} activity rows (${day(target.querySelector("[data-activity-start]").value)} to ${day(target.querySelector(`[data-activity-end="${activity.length - 1}"]`).value)})` : "activity already imported");
        for (const item of closed) {
          const result = await api("/api/import", { content: item.text, filename: item.file.originalName || item.file.name });
          done.push(result.message.charAt(0).toLowerCase() + result.message.slice(1));
        }
        $("#modal").close();
        await refresh();
        toast(`Imported ${broker} ${done.join(" and ")}`);
      } catch (err) {
        e.target.disabled = false;
        target.insertAdjacentHTML("beforeend", `<p class="callout">${esc(err.message)}</p>`);
        if (done.length) await refresh();
      }
    };
  }
  async function choose(files, context = null) {
    const target = $("#importPreview");
    target.textContent = "Validating the selected files…";
    try {
      if (!files.length) throw Error("this needs at least one export or PDF");
      // Spreadsheet downloads (Schwab's Equity Award Center) are read as CSV text on the server, then handled like CSVs.
      const sheets = await Promise.all(files.filter((f) => f.name.toLowerCase().endsWith(".xlsx")).map(async (f) => {
        const { content } = await api("/api/import/xlsx", { data: (await encode(f)).data });
        return Object.assign(new File([content], f.name.replace(/\.xlsx$/i, ".csv"), { type: "text/csv" }), { originalName: f.name });
      }));
      const csv = files.filter((f) => f.name.toLowerCase().endsWith(".csv")).concat(sheets),
        pdf = files.filter((f) => f.name.toLowerCase().endsWith(".pdf")),
        pages = files.filter((f) => /\.(mhtml?|html?)$/i.test(f.name));
      if (csv.length + pdf.length + pages.length !== files.length)
        throw Error("this needs CSV or Excel exports, research PDFs or saved web pages (.mhtml)");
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
      if (csv.length && !pdf.length) {
        const items = await Promise.all(csv.map(async (file) => {
          const text = await file.text();
          const info = await api("/api/import/inspect", { content: text, filename: file.name }).catch(() => ({}));
          return { file, text, info };
        }));
        const brokers = [...new Set(items.map((i) => i.info.broker || ""))];
        if (brokers.length === 1 && brokers[0]) return brokerPreview(target, items, brokers[0]);
        if (brokers.some(Boolean))
          throw Error("this needs one broker's files at a time: import them separately");
      }
      if (csv.length === 1 && !pdf.length) {
        const text = await csv[0].text(),
          inspected = await api("/api/import/inspect", { content: text, filename: csv[0].name });
        if (
          inspected.format !== "merrill" &&
          !inspected.headers.some((h) => ["Account #", "Account Registration", "COB Date"].includes(h))
        ) {
          manualImportDialog(csv[0], context);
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
