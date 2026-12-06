/** Dedicated News & Macro page with search, scope/topic/window filters, thumbnails, and sorting. */

import { formatHumanDate, renderNewsPageSkeleton, safeExternalUrl, safeImageUrl } from "./market-panels.js";

export async function mountNewsPage(container, { state, api, esc, button }) {
  container.innerHTML = renderNewsPageSkeleton();
  let payload;
  try {
    payload = await api("/api/news/all");
  } catch (err) {
    container.innerHTML = `<section class="card"><h2>Market &amp; portfolio news</h2><p class="form-error">${esc(err?.message || "Could not load cached news")}</p></section>`;
    return;
  }
  if (!container.isConnected || state.view !== "news") return;

  const ui = (state._newsUi ||= {
    query: "",
    scope: "all",
    topic: "all",
    days: "all",
    sort: "newest",
    filtersOpen: false,
  });

  const allItems = Array.isArray(payload.items) ? payload.items : [];
  const tickers = Array.isArray(payload.tickers) ? payload.tickers : [];
  const topics = Array.from(new Set(["macro", "rates", "policy", "geopolitics", "company", ...allItems.map((i) => i.topic).filter(Boolean)]));

  function filterAndSort() {
    const q = ui.query.trim().toLowerCase();
    const nowMs = Date.now();
    const maxAgeDays = ui.days === "all" ? null : Number(ui.days);

    const filtered = allItems.filter((item) => {
      if (ui.scope === "macro" && item.ticker !== "MACRO") return false;
      if (ui.scope === "holdings" && item.scope !== "holding") return false;
      if (!["all", "macro", "holdings"].includes(ui.scope) && item.ticker !== ui.scope) return false;
      if (ui.topic !== "all" && item.topic !== ui.topic) return false;
      if (maxAgeDays != null && item.published) {
        const dtMs = Date.parse(`${item.published}T12:00:00Z`);
        if (Number.isFinite(dtMs) && (nowMs - dtMs) / 86400000 > maxAgeDays) return false;
      }
      if (q) {
        const hay = `${item.ticker} ${item.title} ${item.summary || ""} ${item.source || ""} ${item.topic || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    filtered.sort((a, b) => {
      if (ui.sort === "weight") {
        const dw = Number(b.weight_total || 0) - Number(a.weight_total || 0);
        if (dw !== 0) return dw;
      } else if (ui.sort === "ticker") {
        const dt = String(a.ticker || "").localeCompare(String(b.ticker || ""));
        if (dt !== 0) return dt;
      } else if (ui.sort === "source") {
        const ds = String(a.source || "").localeCompare(String(b.source || ""));
        if (ds !== 0) return ds;
      }
      return String(b.published_at || b.published || "").localeCompare(String(a.published_at || a.published || ""));
    });
    return filtered;
  }

  function render() {
    const rows = filterAndSort();
    const activeControlCount =
      (ui.scope !== "all" ? 1 : 0) + (ui.topic !== "all" ? 1 : 0) + (ui.days !== "all" ? 1 : 0) + (ui.sort !== "newest" ? 1 : 0);
    const hasActiveFilter = Boolean(ui.query.trim()) || activeControlCount > 0;
    const scopeOptions = [
      `<option value="all"${ui.scope === "all" ? " selected" : ""}>All (${allItems.length})</option>`,
      `<option value="holdings"${ui.scope === "holdings" ? " selected" : ""}>Portfolio holdings only</option>`,
      `<option value="macro"${ui.scope === "macro" ? " selected" : ""}>Macro &amp; geopolitics only</option>`,
      ...tickers
        .filter((t) => t.ticker !== "MACRO")
        .map(
          (t) =>
            `<option value="${esc(t.ticker)}"${ui.scope === t.ticker ? " selected" : ""}>${esc(t.ticker)}${t.weight_total ? ` (${Number(t.weight_total).toFixed(1)}%)` : ""} · ${t.count}</option>`,
        ),
    ].join("");

    container.innerHTML =
      `<section class="card news-page-header">` +
      `<div class="card-header"><div>` +
      `<h2>Market &amp; portfolio news</h2>` +
      `<p class="card-subtitle">Filter and sort cached headlines across macro, geopolitics, and your holdings without re-fetching external feeds.</p>` +
      `</div><div class="button-row">` +
      `${button("Refresh macro", "refresh-macro-news")}` +
      `${button("Refresh holdings news", "fast-collect-news")}` +
      `${button("Ask agent about news", "ask-macro-news")}` +
      `</div></div>` +
      `<div class="news-search-row">` +
      `<label class="news-filter-field news-filter-search"><span class="eyebrow">Search</span>` +
      `<input type="search" id="newsSearchInput" value="${esc(ui.query)}" placeholder="Search headline, ticker, or source…" /></label>` +
      `<button type="button" class="pill-btn news-mobile-filter-btn" id="newsToggleFilters" aria-expanded="${ui.filtersOpen ? "true" : "false"}">` +
      `Filters${activeControlCount ? ` (${activeControlCount})` : ""}</button>` +
      `</div>` +
      `<div class="news-filters-drawer${ui.filtersOpen ? " is-open" : ""}">` +
      `<div class="news-filters-bar">` +
      `<label class="news-filter-field"><span class="eyebrow">Scope / Holding</span>` +
      `<select id="newsScopeSelect">${scopeOptions}</select></label>` +
      `<label class="news-filter-field"><span class="eyebrow">Date range</span>` +
      `<select id="newsDaysSelect">` +
      `<option value="all"${ui.days === "all" ? " selected" : ""}>All cached dates</option>` +
      `<option value="1"${ui.days === "1" ? " selected" : ""}>Last 24 hours</option>` +
      `<option value="3"${ui.days === "3" ? " selected" : ""}>Last 3 days</option>` +
      `<option value="7"${ui.days === "7" ? " selected" : ""}>Last 7 days</option>` +
      `</select></label>` +
      `<label class="news-filter-field"><span class="eyebrow">Sort by</span>` +
      `<select id="newsSortSelect">` +
      `<option value="newest"${ui.sort === "newest" ? " selected" : ""}>Newest first</option>` +
      `<option value="weight"${ui.sort === "weight" ? " selected" : ""}>Holding weight (high → low)</option>` +
      `<option value="ticker"${ui.sort === "ticker" ? " selected" : ""}>Ticker A–Z</option>` +
      `<option value="source"${ui.sort === "source" ? " selected" : ""}>Source A–Z</option>` +
      `</select></label>` +
      `</div>` +
      `<div class="news-topic-pills" role="group" aria-label="Filter by topic">` +
      `<button type="button" class="filter-pill ${ui.topic === "all" ? "active" : ""}" data-news-topic="all">All topics</button>` +
      `${topics.map((t) => `<button type="button" class="filter-pill ${ui.topic === t ? "active" : ""}" data-news-topic="${esc(t)}">${esc(t)}</button>`).join("")}` +
      `</div></div>` +
      `<div class="news-count-bar"><span class="news-result-count">Showing ${rows.length} of ${allItems.length}` +
      `${hasActiveFilter ? ` · <button type="button" class="link-btn" id="newsResetFilters">Reset filters</button>` : ""}</span></div>` +
      `</section>` +
      `<section class="card">` +
      `${rows.length
        ? `<ul class="news-feed-list news-page-list">${rows
            .map((item) => {
              const href = safeExternalUrl(item.url);
              const img = safeImageUrl(item.image);
              const hd = formatHumanDate(item.published);
              const ariaAsk = `Ask agent about: ${item.title}`;
              const isMacro = item.ticker === "MACRO";
              return (
                `<li class="news-feed-item">` +
                `${img ? `<span class="news-thumb-wrap"><img class="news-thumb" src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('.news-thumb-wrap').hidden=true" /></span>` : ""}` +
                `<div class="news-feed-main">` +
                `<div class="news-feed-meta">` +
                `${isMacro ? `<span class="badge badge-neutral">MACRO</span>` : `<button type="button" class="ticker-link" data-ticker="${esc(item.ticker)}" data-tab="market">${esc(item.ticker)}</button>`}` +
                `${!isMacro && item.weight_total ? `<span class="badge badge-neutral">${Number(item.weight_total).toFixed(1)}%</span>` : ""}` +
                `${isMacro && item.topic === "macro" ? "" : `<span class="badge badge-neutral">${esc(item.topic || "news")}</span>`}` +
                `<small class="news-date-nowrap" title="${esc(item.published || "")}">${esc(item.source || "News")} · ${esc(hd)}</small>` +
                `</div>` +
                `<div class="news-feed-title">${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)} ↗</a>` : esc(item.title)}</div>` +
                `${item.summary ? `<p class="help news-feed-summary">${esc(item.summary)}</p>` : ""}` +
                `</div>` +
                `<div class="news-feed-actions news-row-ask">` +
                `<button type="button" class="pill-btn" aria-label="${esc(ariaAsk)}" data-action="${isMacro ? "ask-macro-item" : "ask-news-item"}" data-symbol="${esc(item.ticker)}" data-title="${esc(item.title)}" data-topic="${esc(item.topic || "macro")}" data-source="${esc(item.source || "")}" data-date="${esc(item.published || "")}" data-url="${esc(href)}">Ask agent</button>` +
                `</div>` +
                `</li>`
              );
            })
            .join("")}</ul>`
        : `<p class="help">No cached headlines match the current filters.</p>`}` +
      `</section>`;

    container.querySelector("#newsSearchInput")?.addEventListener("input", (e) => {
      const pos = e.target.selectionStart;
      ui.query = e.target.value;
      render();
      const restored = container.querySelector("#newsSearchInput");
      if (restored) {
        restored.focus();
        if (pos != null) restored.setSelectionRange(pos, pos);
      }
    });
    container.querySelector("#newsToggleFilters")?.addEventListener("click", () => {
      ui.filtersOpen = !ui.filtersOpen;
      render();
    });
    container.querySelector("#newsScopeSelect")?.addEventListener("change", (e) => {
      ui.scope = e.target.value;
      render();
    });
    container.querySelector("#newsDaysSelect")?.addEventListener("change", (e) => {
      ui.days = e.target.value;
      render();
    });
    container.querySelector("#newsSortSelect")?.addEventListener("change", (e) => {
      ui.sort = e.target.value;
      render();
    });
    container.querySelectorAll("[data-news-topic]").forEach((btn) =>
      btn.addEventListener("click", () => {
        ui.topic = btn.dataset.newsTopic || "all";
        render();
      }),
    );
    container.querySelector("#newsResetFilters")?.addEventListener("click", () => {
      Object.assign(ui, { query: "", scope: "all", topic: "all", days: "all", sort: "newest" });
      render();
    });
  }

  render();
}
