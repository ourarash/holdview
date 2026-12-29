import { readableChanges } from "./import-changes.js";
import { listCardSkeleton } from "./skeletons.js";
let config,
  pending = [],
  timer = 0,
  request = 0,
  notice = null;
const when = (value) =>
  value
    ? new Date(value).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
      })
    : "Date unavailable";
const count = (n) => Number(n).toLocaleString();
const currentTab = () => config.state.tab || "all";
function go(id = "all") {
  notice = null;
  paintNotice();
  config.navigate("import-history", "", id);
}
function historyHeader(title, description, back = "home") {
  const { esc } = config;
  return `<div class="hv-history-header"><div><button type="button" class="text-button" ${back === "home" ? 'data-view="home"' : "data-history-list"}>← ${back === "home" ? "Back to Today" : "Import history"}</button><h1>${esc(title)}</h1><p class="help">${esc(description)}</p></div><div class="button-row"><button type="button" class="pill-btn" data-action="import">Import files</button></div></div>`;
}
function recordRow(r) {
  const { esc } = config,
    accounts =
      r.kind === "prices"
        ? "Price history"
        : `${r.accounts.length} account${r.accounts.length === 1 ? "" : "s"}`;
  return `<article class="hv-history-record" data-import-record="${esc(r.hash)}"><div class="hv-history-record-main"><strong>${esc(r.label)}</strong><div class="hv-history-record-meta"><span>${esc(r.broker || "Imported file")}</span><span>${esc(r.part_label)} · ${count(r.rows)} rows · ${accounts}</span><time datetime="${esc(r.created)}">${esc(when(r.created))}</time></div></div><div class="button-row"><button type="button" class="${r.can_compare ? "primary-pill" : "pill-btn"}" data-history-id="${esc(r.hash)}">${r.can_compare ? "Review changes" : "View details"}</button><button type="button" class="text-button" data-action="file" data-path="${esc(r.path)}">Open original</button></div></article>`;
}
export async function mountImportHistory({ state, api, esc, navigate, root }) {
  if (!config) config = { state, api, esc, navigate };
  const version = ++request,
    tab = currentTab();
  root.innerHTML =
    historyHeader(
      "Import history",
      "Saved broker files and the changes recorded with each import.",
    ) + listCardSkeleton({ statusText: "Loading imports…", rows: 4 });
  const detail = tab !== "all" && tab !== "prices",
    payload = await api(
      "/api/import-history" + (detail ? "?id=" + encodeURIComponent(tab) : ""),
    );
  if (
    version !== request ||
    state.view !== "import-history" ||
    currentTab() !== tab
  )
    return;
  if (!detail) {
    const broker = payload.records.filter((r) => r.kind !== "prices"),
      prices = payload.records.filter((r) => r.kind === "prices"),
      rows = tab === "prices" ? prices : broker;
    root.innerHTML =
      historyHeader(
        "Import history",
        "Review an import when you need to reconcile positions. Saved originals remain available.",
      ) +
      `<nav class="ws-subtabs hv-history-tabs" aria-label="Import types"><button type="button" data-history-list class="${tab === "all" ? "active" : ""}">Broker files <small>${broker.length}</small></button><button type="button" data-history-prices class="${tab === "prices" ? "active" : ""}">Price files <small>${prices.length}</small></button></nav><section class="card hv-history-list">${rows.map(recordRow).join("") || '<p class="help">No imports in this group yet.</p>'}</section>`;
  } else {
    const r = payload.record,
      p = payload.portfolio;
    root.innerHTML =
      historyHeader(
        r.label,
        `${r.part_label} · ${when(r.created)}`,
        "history",
      ) +
      `<section class="card hv-import-summary"><div><span>Broker</span><strong>${esc(r.broker || "Imported file")}</strong></div><div><span>Accounts</span><strong>${r.kind === "prices" ? "—" : r.accounts.length}</strong></div><div><span>Rows imported</span><strong>${count(r.rows)}</strong></div><div><button type="button" class="pill-btn" data-action="file" data-path="${esc(r.path)}">Open saved original</button></div></section>` +
      (p
        ? readableChanges(
            p,
            { key: "all", accounts: p.snapshot.accounts },
            esc,
          ).replace("Since previous imports", "For this import only")
        : `<section class="card"><h2>Import details</h2><p class="help">${esc(payload.message)}</p></section>`);
  }
  paintNotice();
}
function paintNotice() {
  const root = document.querySelector("#mainContent");
  if (!root) return;
  const existing = document.querySelector("#hvImportComplete");
  if (!notice) {
    existing?.remove();
    return;
  }
  if (existing?.dataset.importId === notice.hash) return;
  existing?.remove();
  const area = document.createElement("div");
  area.id = "hvImportComplete";
  area.className = "hv-import-complete";
  area.dataset.importId = notice.hash;
  area.setAttribute("role", "status");
  area.innerHTML = `<div><strong>Import complete</strong><span>${config.esc(notice.label)}</span></div><button type="button" class="pill-btn" data-history-id="${config.esc(notice.historyTarget)}">${notice.can_compare ? "Review changes" : "View import"}</button><button type="button" class="icon-btn" data-history-dismiss aria-label="Dismiss import confirmation">×</button>`;
  root.prepend(area);
}
export function recordImportCompletion(info) {
  if (!config) return;
  pending.push({ ...info, at: Date.now() });
  clearTimeout(timer);
  timer = setTimeout(flush, 180);
}
async function flush() {
  if (document.querySelector("#modal")?.open) {
    timer = setTimeout(flush, 200);
    return;
  }
  const batch = pending.splice(0);
  if (!batch.length) return;
  try {
    const payload = await config.api("/api/import-history");
    const ids = new Set(batch.flatMap((b) => b.value?.import_ids || []));
    const records = payload.records.filter(
      (r) => r.kind !== "prices" && ids.has(r.hash),
    );
    if (records.length) {
      notice = {
        ...records[0],
        historyTarget: records.length === 1 ? records[0].hash : "all",
        label:
          records.length === 1
            ? records[0].label
            : `${records.length} broker files imported`,
        can_compare: records.some((r) => r.can_compare),
      };
      paintNotice();
    }
  } catch {}
}
export function setupImportHistory(options) {
  config = options;
  document.addEventListener("click", async (e) => {
    const b = e.target.closest(
      '[data-action="import-history"],[data-history-id],[data-history-list],[data-history-prices],[data-history-dismiss]',
    );
    if (!b) return;
    if (b.dataset.historyId) return go(b.dataset.historyId);
    if (b.hasAttribute("data-history-dismiss")) {
      notice = null;
      paintNotice();
      return;
    }
    if (b.hasAttribute("data-history-prices")) return go("prices");
    if (
      b.dataset.action === "import-history" ||
      b.hasAttribute("data-history-list")
    )
      return go();
  });
  new MutationObserver(paintNotice).observe(
    document.querySelector("#mainContent"),
    { childList: true },
  );
}
