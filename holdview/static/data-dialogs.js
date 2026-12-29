import {importInstructions} from './readiness-ui.js';
import {preparePdfImports,pdfImportPreview,pdfImportDetails} from "./pdf-import-preview.js";
export function setupDataDialogs({
  state,
  $,
  esc,
  money,
  percent,
  button,
  field,
  select,
  modal,
  formTask,
  errorAt,
  api,
  refresh,
  navigate,
  toast,
}) {
  function manualImportDialog(initialFile = null, context = null) {
    modal(
      context ? `Import ${context.kind} · ${context.account_label || context.account}` : "Import holdings or research",
      (context ? `<div class="import-context"><strong>${esc(context.broker)} · ${esc(context.account)}</strong><p>${esc(importInstructions(context))}</p></div>` : '') +
      `<p class="help">Known Holdview CSVs import directly. For a broker export, select exact columns` +
        ` and supply metadata explicitly. Original files and dated snapshots are preserved.</p><div` +
        ` class="button-row">` +
        `${button("Upload research PDFs", "upload-pdf")}` +
        `${["positions", "lots", "transactions", "prices"]
          .map(
            (k) =>
              `<a class="pill-btn" href="/api/template?kind=${k}" download="${k}-template.csv">${k} template ↓</a>`,
          )
          .join("")}` +
        `</div><hr style="border:0;border-top:1px solid var(--border);margin:20px 0"><form` +
        ` id="importForm"><div class="form-grid">` +
        `${select("File type", "kind", ["positions", "lots", "transactions", "prices"])}` +
        `<label class="form-field">CSV file<input type="file" id="csvFile" accept=".csv,text/csv"` +
        ` required></label>` +
        `${field("Preamble rows to skip (explicit)", "skip_rows", "number", "0", 'min="0"')}` +
        `${field("Price-history ticker (prices only)", "ticker")}` +
        `</div><div class="form-grid">` +
        `${select("Broker (if not in CSV)", "broker", [["", "Read from mapped column"], "Merrill", "Schwab", "Fidelity", "Vanguard", "HSBC"])}` +
        `${field("Account name (if not in CSV)", "account")}` +
        `${select("Account type (positions)", "account_type", [["", "Read from mapped column"], "IRA", "taxable"])}` +
        `${field("Positions / lots as-of date", "as_of", "date")}` +
        `${select("Asset type (if constant for entire file)", "asset_type", [
          ["", "Read from mapped column"],
          "stock",
          "etf",
          "fund",
          "cash",
          "money_market",
        ])}` +
        `${field("Transaction coverage start", "coverage_start", "date")}` +
        `${field("Transaction coverage end", "coverage_end", "date")}` +
        `</div><div id="csvMapping"></div><p class="help">Dates use YYYY-MM-DD. Cost basis is the total` +
        ` position/lot basis, not per share. Transaction actions: buy, sell, dividend, drip, split,` +
        ` transfer. Missing values remain unavailable. Lots imports replace all lots for each included` +
        ` account.</p><button class="primary-pill" type="submit">Validate & import</button></form>`,
    );
    if (context) {
      const form = $("#importForm");
      for (const name of ['kind', 'broker', 'account', 'account_type']) {
        if (context[name]) form.elements[name].value = context[name];
      }
    }
    let text = "",
      headers = [];
    const showMapping = async () => {
      if (!text) return;
      const form = $("#importForm");
      try {
        const inspected = await api("/api/import/inspect", {
          content: text,
          skip_rows: Number(form.elements.skip_rows.value),
        });
        headers = inspected.headers;
        const schemas = {
          positions: [
            "broker",
            "account",
            "account_type",
            "as_of",
            "ticker",
            "asset_type",
            "shares",
            "price",
            "cost_basis",
          ],
          lots: ["broker", "account", "ticker", "lot_id", "acquired", "shares", "cost_basis"],
          transactions: [
            "broker",
            "account",
            "date",
            "ticker",
            "action",
            "shares",
            "price",
            "amount",
            "realized_gain",
            "transaction_id",
          ],
          prices: ["date", "open", "high", "low", "close", "volume", "adjusted_close"],
        };
        $("#csvMapping").innerHTML =
          `<h3>Explicit column mapping</h3><p class="help">` +
          `${inspected.row_count}` +
          ` data rows. Select a source column, or leave blank to use the metadata above /` +
          ` unavailable.</p><div class="form-grid">` +
          `${schemas[form.elements.kind.value]
            .map((key) =>
              select(
                key,
                "map_" + key,
                [["", "Metadata / unavailable"], ...headers],
                headers.includes(key) ? key : "",
              ),
            )
            .join("")}` +
          `</div>`;
      } catch (e) {
        errorAt(form, e);
      }
    };
    $("#csvFile").onchange = async (e) => {
      text = await e.target.files[0].text();
      await showMapping();
    };
    $("#importForm").elements.kind.onchange = showMapping;
    $("#importForm").elements.skip_rows.onchange = showMapping;
    $("#importForm").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        if (!text) throw Error("Choose a CSV file");
        const values = Object.fromEntries(new FormData(e.target));
        const mapping = Object.fromEntries(
          Object.entries(values)
            .filter(([k, v]) => k.startsWith("map_") && v)
            .map(([k, v]) => [k.slice(4), v]),
        );
        const metadata = Object.fromEntries(
          ["broker", "account", "account_type", "as_of", "asset_type", "coverage_start", "coverage_end"]
            .filter((k) => values[k])
            .map((k) => [k, values[k]]),
        );
        const result = await api("/api/import", {
          kind: values.kind,
          content: text,
          filename: $("#csvFile").files[0]?.name || "",
          metadata,
          mapping,
          skip_rows: Number(values.skip_rows),
          ticker: values.ticker,
        });
        $("#modal").close();
        await refresh();
        toast(result.message);
      });
    };
    if (initialFile)
      initialFile.text().then(async (value) => {
        text = value;
        const transfer = new DataTransfer();
        transfer.items.add(initialFile);
        $("#csvFile").files = transfer.files;
        await showMapping();
      });
  }
  function uploadDialog() {
    modal(
      "Add original research PDFs",
      `<form id="uploadForm"><label class="form-field">PDF documents<input name="files" type="file"` +
        ` accept="application/pdf,.pdf" multiple required></label>` +
        `${field("Report date (optional, from document)", "report_date", "date")}` +
        `<p class="help">Stored locally without changing the original. Duplicate content is skipped.` +
        ` Maximum 30 MB per file.</p><div id="pdfImportPreparation" aria-live="polite"></div><button class="primary-pill" type="submit">Add PDFs</button></form>`,
    );
    const uploadForm=$("#uploadForm");let preparing=Promise.resolve([]),version=0;
    uploadForm.elements.files.onchange=()=>{
      const current=++version,target=$("#pdfImportPreparation");target.textContent="Reading printed document labels…";
      preparing=preparePdfImports(api,[...uploadForm.elements.files.files]);
      preparing.then(items=>{if(current===version && target.isConnected)target.innerHTML=pdfImportPreview(items,esc);}).catch(error=>{if(current===version)target.textContent=error.message;});
    };
    $("#uploadForm").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        const prepared=await preparing;
        for(const [index,item] of prepared.entries())await api("/api/research/upload",{...item.encoded,details:{...pdfImportDetails(uploadForm,index),...(uploadForm.elements.report_date.value?{report_date:uploadForm.elements.report_date.value}:{})}});
        $("#modal").close();
        await refresh();
        toast("Original PDFs added");
      });
    };
  }
  function uploadWebDialog(defaultTicker = "") {
    const symbol = String(defaultTicker || "").trim().toUpperCase();
    modal(
      "Upload saved web captures (.mhtml / .html)",
      `<form id="uploadWebForm">` +
        `${field("Ticker (optional if in page or filename)", "ticker", "text", symbol, 'placeholder="For example: NVDA"')}` +
        `<label class="form-field">Saved web pages (.mhtml, .mht, .html, .htm)<input name="files" type="file"` +
        ` accept=".mhtml,.mht,.html,.htm" multiple required></label>` +
        `<p class="help">Save a page in Chrome (File → Save Page As → Webpage, Single File). Original archives stay unchanged; duplicate content is skipped. Maximum 30 MB per file.</p>` +
        `<button class="primary-pill" type="submit">Add web captures</button></form>`,
    );
    $("#uploadWebForm").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        const form = $("#uploadWebForm");
        const ticker = String(form.elements.ticker.value || "").trim().toUpperCase();
        const files = [...form.elements.files.files];
        let added = 0, duplicates = 0;
        for (const file of files) {
          const bytes = new Uint8Array(await file.arrayBuffer());
          let binary = "";
          for (let i = 0; i < bytes.length; i += 32768)
            binary += String.fromCharCode(...bytes.subarray(i, i + 32768));
          const saved = await api("/api/research/web/upload", {
            name: file.name,
            data: btoa(binary),
            ticker,
          });
          if (saved.duplicate) duplicates++;
          else added++;
        }
        $("#modal").close();
        await refresh();
        toast(added ? `Added ${added} web capture${added === 1 ? "" : "s"}${duplicates ? ` (${duplicates} already saved)` : ""}` : "Selected web captures were already saved");
      });
    };
  }
  function watchDialog(ticker = "") {
    const existing = state.data.watchlist.find((w) => w.ticker === ticker);
    modal(
      "Watch a ticker",
      `<form id="watchForm">` +
        `${field("Ticker", "ticker", "text", ticker, existing ? "required readonly" : "required")}` +
        `${select("Optional trigger", "trigger_kind", [
          ["", "None"],
          ["price_above", "Price above"],
          ["price_below", "Price below"],
        ])}` +
        `${field("Trigger level", "trigger_value", "number", "", 'step="any"')}` +
        `<button type="submit" class="primary-pill">Save ticker</button></form>`,
    );
    if (existing) {
      $("#watchForm").elements.trigger_kind.value = existing.trigger_kind;
      $("#watchForm").elements.trigger_value.value = existing.trigger_value;
    }
    $("#watchForm").onsubmit = (e) => {
      e.preventDefault();
      formTask(e.target, async () => {
        await api("/api/watchlist", Object.fromEntries(new FormData(e.target)));
        $("#modal").close();
        await refresh();
        toast("Watchlist saved");
      });
    };
  }
  function pretradeDialog(ticker = "", proposal = null) {
    const accounts = state.data.portfolio.snapshot.accounts;
    modal(
      "Pre-trade sanity check",
      `<form id="pretradeForm"><div class="form-grid">` +
        `${field("Ticker", "ticker", "text", ticker, "required")}` +
        `${select("Asset type (new ticker)", "asset_type", [
          ["", "Use imported position"],
          ["stock", "Single stock"],
          ["etf", "ETF"],
          ["fund", "Fund"],
        ])}` +
        `${select("Proposed action", "action", ["sell", "buy"])}` +
        `${select(
          "Broker / account",
          "account_key",
          accounts.map((a) => [
            JSON.stringify([a.broker, a.account]),
            a.broker + " · " + (a.nickname || a.registration || a.account) + " (" + a.account_type + ")",
          ]),
        )}` +
        `${field("Quantity", "shares", "number", "", 'required min="0.000001" step="any"')}` +
        `${field(
          "Proposed execution price",
          "price",
          "number",
          state.data.portfolio.holdings.find((h) => h.ticker === ticker)?.price || "",
          'required min="0.000001" step="any"',
        )}` +
        `</div><div id="pretradeLots"></div><details id="pretradePlanned"><summary>Upcoming vests and purchases</summary>` +
        `<p class="help">Shares you receive within 30 days after a loss sale can disallow the loss.</p>` +
        `<ul id="plannedList"></ul><div class="form-grid">` +
        `<label class="form-field">Date<input type="date" id="plannedDate"></label>` +
        `<label class="form-field">Kind<select id="plannedKind"><option>RSU vest</option><option>ESPP purchase</option>` +
        `<option>Other purchase</option></select></label></div>` +
        `<button type="button" class="pill-btn" id="plannedAdd">Add date</button>` +
        `<p class="help" id="plannedError" role="alert"></p></details><p class="help">For taxable sales, enter the exact shares to` +
        ` dispose from each lot. No disposal method or tax rate is assumed.</p><button type="submit"` +
        ` class="primary-pill">Calculate before / after</button><div id="pretradeResult"></div></form>`,
    );
    const form = $("#pretradeForm");
    if (proposal) {
      form.elements.action.value = proposal.action;
      form.elements.shares.value = proposal.shares;
      form.elements.price.value = proposal.price;
      form.elements.account_key.value = JSON.stringify([proposal.broker, proposal.account]);
    }
    const lots = () => {
      let [broker, account] = JSON.parse(form.elements.account_key.value || "[]");
      const h = state.data.portfolio.holdings.find(
        (h) => h.ticker === form.elements.ticker.value.toUpperCase(),
      );
      $("#pretradeLots").innerHTML = (h?.lots || [])
        .filter((l) => l.broker === broker && l.account === account)
        .map(
          (l) =>
            `<label class="form-field">` +
            `${esc(l.lot_id)}` +
            ` · ` +
            `${l.shares}` +
            ` shares · ` +
            `${l.term}` +
            ` · ` +
            `${l.reconciled ? "reconciled" : "stale / mismatch"}` +
            `<input type="number" step="any" min="0" max="` +
            `${l.shares}` +
            `" name="lot_` +
            `${esc(l.lot_id)}` +
            `" data-lot="` +
            `${esc(l.lot_id)}` +
            `" placeholder="Shares from this lot"></label>`,
        )
        .join("");
    };
    // Start on the account that holds the stock (the most shares), not simply the first account,
    // so a sale doesn't fail with "Not enough shares" before you've chosen anything.
    const pickHoldingAccount = () => {
      const h = state.data.portfolio.holdings.find((x) => x.ticker === form.elements.ticker.value.trim().toUpperCase());
      const best = [...(h?.accounts || [])].sort((x, y) => Number(y.shares) - Number(x.shares))[0];
      const key = best && JSON.stringify([best.broker, best.account]);
      if (key && [...form.elements.account_key.options].some((o) => o.value === key)) form.elements.account_key.value = key;
    };
    const plannedTicker = () => form.elements.ticker.value.trim().toUpperCase();
    const planned = () => {
      const rows = (state.data.planned || []).filter((r) => r.ticker === plannedTicker());
      $("#plannedError").textContent = "";
      $("#plannedList").innerHTML = rows.length
        ? rows
            .map(
              (r) =>
                `<li>${esc(r.kind)} · ${esc(r.date)} <button type="button" class="pill-btn" data-planned-remove` +
                ` data-date="${esc(r.date)}" data-kind="${esc(r.kind)}" aria-label="Remove ${esc(r.kind)} ${esc(r.date)}">Remove</button></li>`,
            )
            .join("")
        : `<li>None entered${plannedTicker() ? ` for ${esc(plannedTicker())}` : ""}</li>`;
    };
    const savePlanned = async (row) => {
      try {
        const r = await api("/api/planned-acquisitions", { ticker: plannedTicker(), ...row });
        state.data.planned = r.planned;
        planned();
        $("#pretradeResult").innerHTML = "";
      } catch (error) {
        $("#plannedError").textContent = error.message;
      }
    };
    const addPlanned = () => {
      if (!plannedTicker() || !$("#plannedDate").value) {
        $("#plannedError").textContent = "Enter a ticker and a date first.";
        return;
      }
      savePlanned({ date: $("#plannedDate").value, kind: $("#plannedKind").value });
    };
    $("#plannedAdd").onclick = addPlanned;
    $("#plannedDate").onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        addPlanned();
      }
    };
    $("#plannedList").onclick = (e) => {
      const remove = e.target.closest("[data-planned-remove]");
      if (!remove) return;
      if (!remove.dataset.armed) {
        remove.dataset.armed = "1";
        remove.textContent = "Confirm remove";
        remove.setAttribute("aria-label", `Confirm remove ${remove.dataset.kind} ${remove.dataset.date}`);
        return;
      }
      savePlanned({ operation: "remove", date: remove.dataset.date, kind: remove.dataset.kind });
    };
    planned();
    if (!proposal) pickHoldingAccount();
    form.elements.account_key.onchange = lots;
    form.elements.ticker.onchange = () => {
      pickHoldingAccount();
      lots();
      planned();
    };
    lots();
    if (proposal)
      for (const l of proposal.lots || proposal.allocations || []) {
        const input = [...form.querySelectorAll("[data-lot]")].find((i) => i.dataset.lot === l.lot_id);
        if (input) input.value = l.shares;
      }
    form.onsubmit = (e) => {
      e.preventDefault();
      formTask(form, async () => {
        const f = Object.fromEntries(new FormData(form));
        const [broker, account] = JSON.parse(f.account_key || "[]");
        const selected = [...form.querySelectorAll("[data-lot]")]
          .filter((i) => Number(i.value) > 0)
          .map((i) => ({ lot_id: i.dataset.lot, shares: i.value }));
        const proposed = {
          ...f,
          broker,
          account,
          lots: selected,
        };
        const r = await api("/api/pretrade", proposed);
        state.pretradeProposal = {
          ticker: proposed.ticker.toUpperCase(),
          action: proposed.action,
          asset_type: proposed.asset_type,
          broker,
          account,
          shares: proposed.shares,
          price: proposed.price,
          lots: selected,
        };
        $("#pretradeResult").innerHTML =
          `<hr><h3>Calculated proposal · ` +
          `${esc(r.ticker)}` +
          `</h3><div class="stat-grid"><div><div class="stat-label">% total portfolio</div><strong>` +
          `${percent(r.before_weight)}` +
          ` → ` +
          `${percent(r.after_weight)}` +
          `</strong><p>` +
          `${r.within_cap ? "Within cap" : "Above cap"}` +
          ` (` +
          `${percent(r.cap)}` +
          `)</p></div><div><div class="stat-label">% of single stocks</div><strong>` +
          `${percent(r.before_stock_weight)}` +
          ` → ` +
          `${percent(r.after_stock_weight)}` +
          `</strong></div><div><div class="stat-label">` +
          `${esc(r.sector)}` +
          ` · % of single stocks</div><strong>` +
          `${percent(r.before_sector_weight)}` +
          ` → ` +
          `${percent(r.after_sector_weight)}` +
          `</strong><p>` +
          `${
            r.within_sector_cap == null
              ? "Coverage incomplete"
              : r.within_sector_cap
                ? "Within sector cap"
                : "Above sector cap"
          }` +
          ` (` +
          `${percent(r.sector_cap)}` +
          `)</p></div><div><div class="stat-label">Trade value</div><strong>` +
          `${money(r.amount, 2)}` +
          `</strong></div><div><div class="stat-label">Realized gain / loss</div><strong>` +
          `${money(r.realized_gain, 2)}` +
          `</strong><p class="help">` +
          `${esc(r.tax)}` +
          `</p></div></div>` +
          `${
            r.wash_conflicts.length
              ? `<div class="callout">${esc(r.wash_note || "Potential wash-sale conflict. Review replacement purchases and open windows.")}</div>`
              : ""
          }` +
          `${r.warnings.map((w) => `<p class="help">${esc(w)}</p>`).join("")}` +
          `<p class="help">Snapshot ` +
          `${esc(r.snapshot)}` +
          `</p>` +
          `${button("Record your decision", "journal-proposal", `data-symbol="${esc(r.ticker)}"`)}`;
      });
    };
  }

  return { manualImportDialog, uploadDialog, uploadWebDialog, watchDialog, pretradeDialog };
}
