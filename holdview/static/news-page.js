/** Dedicated News & Macro page backed by snapshot-stabilized server pagination, self-excluding facets & research saving. */

import { renderNewsCardRow, renderNewsListSkeleton, renderNewsPageSkeleton, wireNewsCardActions } from "./market-panels.js";

const PAGE_SIZE = 25;
const ALL_PRESET = {
  query: "", scope: "all", source: "", topic: "all", directOnly: false, unreadOnly: false,
  newOnly: false, hideSubscriber: false, days: "all", sort: "newest",
};
// Daily reading default: direct stories from the last 24h about holdings of 2% or more, no SEC filings.
const FOCUS_PRESET = { ...ALL_PRESET, scope: "focus", directOnly: true, days: "1" };
// "Hide paywalled" is a standing preference, not part of a view, so it never knocks you out of Focus.
const matchesPreset = (ui, preset) => Object.keys(preset).every((k) => k === "hideSubscriber" || ui[k] === preset[k]);
const HIDE_PAYWALLED_KEY = "holdview.news.hidePaywalled";
const loadHidePaywalled = () => {
  try { return localStorage.getItem(HIDE_PAYWALLED_KEY) === "1"; } catch { return false; }
};
const saveHidePaywalled = (on) => {
  try { localStorage.setItem(HIDE_PAYWALLED_KEY, on ? "1" : "0"); } catch { /* private mode */ }
};

export async function mountNewsPage(container, { state, api, esc, button, toast, showError, modal }) {
  container.innerHTML = renderNewsPageSkeleton();

  const ui = (state._newsUi ||= { ...FOCUS_PRESET, hideSubscriber: loadHidePaywalled(), filtersOpen: false });

  let reqSeq = 0;
  let searchTimer = null;
  let observer = null;
  let loadingMore = false;
  let visitMarked = false;
  let sessionVisitCutoff = null;
  let feedState = {
    items: [],
    total: 0,
    total_matching: 0,
    has_more: false,
    next_cursor: "",
    stale_generation: false,
    facets: { sources: [], topics: [], tickers: [] },
  };

  function buildParams({ cursor = "" } = {}) {
    const params = new URLSearchParams();
    params.set("paginated", "1");
    params.set("limit", String(PAGE_SIZE));
    if (ui.query.trim()) params.set("q", ui.query.trim());
    if (ui.scope !== "all") params.set("scope", ui.scope);
    if (ui.source) params.set("source", ui.source);
    if (ui.topic !== "all") params.set("topic", ui.topic);
    if (ui.directOnly) params.set("direct_only", "1");
    if (ui.unreadOnly) params.set("unread_only", "1");
    if (ui.newOnly) params.set("new_only", "1");
    if (ui.hideSubscriber) params.set("hide_subscriber", "1");
    if (ui.days !== "all") params.set("days", ui.days);
    if (ui.sort !== "newest") params.set("sort", ui.sort);
    if (sessionVisitCutoff !== null) params.set("since", sessionVisitCutoff);
    if (cursor) params.set("cursor", cursor);
    return params.toString();
  }

  function disconnectObserver() {
    if (observer) {
      observer.disconnect();
      observer = null;
    }
  }

  function activeControlCount() {
    return (
      (ui.scope !== "all" ? 1 : 0) +
      (ui.source ? 1 : 0) +
      (ui.topic !== "all" ? 1 : 0) +
      (ui.days !== "all" ? 1 : 0) +
      (ui.sort !== "newest" ? 1 : 0) +
      (ui.directOnly ? 1 : 0) +
      (ui.unreadOnly ? 1 : 0) +
      (ui.newOnly ? 1 : 0) +
      (ui.hideSubscriber ? 1 : 0)
    );
  }

  function renderFilterControls() {
    const tickers = Array.isArray(feedState.facets?.tickers) ? feedState.facets.tickers : [];
    const sources = Array.isArray(feedState.facets?.sources) ? feedState.facets.sources : [];
    const facetTopics = Array.isArray(feedState.facets?.topics) ? feedState.facets.topics.map((t) => t.topic) : [];
    const topics = Array.from(new Set(["macro", "rates", "policy", "geopolitics", "company", "filing", ...facetTopics]));

    const scopeEl = container.querySelector("#newsScopeSelect");
    if (scopeEl) {
      const totalLabel = Number(feedState.total || 0).toLocaleString();
      scopeEl.innerHTML =
        `<option value="focus"${ui.scope === "focus" ? " selected" : ""}>Focus: holdings ≥2%, no filings</option>` +
        `<option value="all"${ui.scope === "all" ? " selected" : ""}>Scope: All (${totalLabel})</option>` +
        `<option value="holdings"${ui.scope === "holdings" ? " selected" : ""}>Portfolio holdings only</option>` +
        `<option value="sec"${ui.scope === "sec" ? " selected" : ""}>SEC filings only</option>` +
        `<option value="macro"${ui.scope === "macro" ? " selected" : ""}>Macro &amp; geopolitics</option>` +
        tickers
          .filter((t) => t.ticker !== "MACRO")
          .map(
            (t) =>
              `<option value="${esc(t.ticker)}"${ui.scope === t.ticker ? " selected" : ""}>${esc(t.ticker)}${t.weight_total ? ` (${Number(t.weight_total).toFixed(1)}%)` : ""} · ${t.count}</option>`,
          )
          .join("");
    }

    const srcEl = container.querySelector("#newsSourceSelect");
    if (srcEl) {
      const selectedSources = new Set(ui.source.split(",").map((s) => s.trim()).filter(Boolean));
      const allSrcs = new Set(sources.map((s) => s.source));
      selectedSources.forEach((s) => allSrcs.add(s));
      srcEl.innerHTML =
        `<option value=""${!ui.source ? " selected" : ""}>All sources</option>` +
        Array.from(allSrcs)
          .map((srcName) => {
            const found = sources.find((s) => s.source === srcName);
            const cnt = found ? found.count : 0;
            return `<option value="${esc(srcName)}"${ui.source === srcName ? " selected" : ""}>${esc(srcName)}${cnt ? ` · ${cnt}` : ""}</option>`;
          })
          .join("");
    }

    const topicEl = container.querySelector("#newsTopicPills");
    if (topicEl) {
      topicEl.innerHTML =
        `<button type="button" class="filter-pill ${ui.topic === "all" ? "active" : ""}" data-news-topic="all">All topics</button>` +
        topics
          .map((t) => `<button type="button" class="filter-pill ${ui.topic === t ? "active" : ""}" data-news-topic="${esc(t)}">${esc(t)}</button>`)
          .join("");
    }

    const clearSearchBtn = container.querySelector("#newsSearchClear");
    if (clearSearchBtn) {
      clearSearchBtn.hidden = !ui.query;
    }

    const filterBtn = container.querySelector("#newsToggleFilters");
    if (filterBtn) {
      const cnt = activeControlCount();
      filterBtn.textContent = `Filters${cnt ? ` (${cnt})` : ""}`;
      filterBtn.setAttribute("aria-expanded", ui.filtersOpen ? "true" : "false");
    }
    const drawer = container.querySelector(".news-filters-drawer");
    if (drawer) drawer.classList.toggle("is-open", Boolean(ui.filtersOpen));

    const directBtn = container.querySelector("#newsDirectToggle");
    if (directBtn) {
      directBtn.classList.toggle("active", Boolean(ui.directOnly));
      directBtn.setAttribute("aria-pressed", String(Boolean(ui.directOnly)));
    }
    const unreadBtn = container.querySelector("#newsUnreadToggle");
    if (unreadBtn) {
      unreadBtn.classList.toggle("active", Boolean(ui.unreadOnly));
      unreadBtn.setAttribute("aria-pressed", String(Boolean(ui.unreadOnly)));
    }
    const newBtn = container.querySelector("#newsNewToggle");
    if (newBtn) {
      newBtn.classList.toggle("active", Boolean(ui.newOnly));
      newBtn.setAttribute("aria-pressed", String(Boolean(ui.newOnly)));
    }
    const hideSubBtn = container.querySelector("#newsHideSubscriberToggle");
    if (hideSubBtn) {
      hideSubBtn.classList.toggle("active", Boolean(ui.hideSubscriber));
      hideSubBtn.setAttribute("aria-pressed", String(Boolean(ui.hideSubscriber)));
    }
  }

  function renderResults() {
    disconnectObserver();
    renderFilterControls();

    const mount = container.querySelector("#newsResultsMount");
    if (!mount) return;
    const rows = feedState.items || [];
    const total = Number(feedState.total || 0);
    const matching = Number(feedState.total_matching ?? rows.length);

    const countSummary =
      feedState.has_more
        ? `Showing ${rows.length.toLocaleString()} of ${matching.toLocaleString()}${matching !== total ? ` (${total.toLocaleString()} total)` : ""}`
        : `Showing ${rows.length.toLocaleString()} of ${total.toLocaleString()}`;

    const staleHtml = feedState.stale_generation
      ? `<div class="news-stale-banner" id="newsStaleBanner"><span>New stories are available from a recent refresh.</span><button type="button" class="pill-btn" id="newsReloadFresh">Refresh feed</button></div>`
      : "";

    const remaining = Math.max(0, matching - rows.length);
    const footerHtml = feedState.has_more
      ? `<div class="news-load-more-wrap"><button type="button" class="pill-btn" id="newsLoadMoreBtn">Show ${Math.min(PAGE_SIZE, remaining)} more (${remaining} remaining)</button></div><div id="newsScrollSentinel" aria-hidden="true" style="height:1px"></div>`
      : "";

    mount.innerHTML =
      `<div class="news-count-bar"><span class="news-result-count">${countSummary}` +
      `${matchesPreset(ui, FOCUS_PRESET)
        ? ` · Focus: direct stories, last 24h, holdings ≥2% · <button type="button" class="link-btn" id="newsShowAll">Show all news</button>`
        : ` · <button type="button" class="link-btn" id="newsResetFilters">Back to Focus</button>`}</span></div>` +
      `${staleHtml}` +
      `<section class="card">` +
      `${rows.length
        ? `<ul class="news-feed-list news-page-list" id="newsFeedList">${rows
            .map((item) => renderNewsCardRow(item, { esc, isMacro: item.ticker === "MACRO", includeDirect: true }))
            .join("")}</ul>${footerHtml}`
        : `<p class="help">${matchesPreset(ui, FOCUS_PRESET)
            ? "Nothing new about your larger holdings in the last 24 hours."
            : "No cached headlines match the current filters."}</p>`}` +
      `</section>`;

    const applyPreset = (preset) => {
      Object.assign(ui, { ...preset, hideSubscriber: ui.hideSubscriber });
      const searchEl = container.querySelector("#newsSearchInput");
      if (searchEl) searchEl.value = "";
      const daysEl = container.querySelector("#newsDaysSelect");
      if (daysEl) daysEl.value = preset.days;
      const sortEl = container.querySelector("#newsSortSelect");
      if (sortEl) sortEl.value = preset.sort;
      loadPage(false).catch(showError);
    };
    mount.querySelector("#newsResetFilters")?.addEventListener("click", () => applyPreset(FOCUS_PRESET));
    mount.querySelector("#newsShowAll")?.addEventListener("click", () => applyPreset(ALL_PRESET));

    mount.querySelector("#newsReloadFresh")?.addEventListener("click", () => {
      loadPage(false).catch(showError);
    });

    mount.querySelector("#newsLoadMoreBtn")?.addEventListener("click", () => {
      loadPage(true).catch(showError);
    });

    const sentinel = mount.querySelector("#newsScrollSentinel");
    if (sentinel && typeof IntersectionObserver !== "undefined") {
      observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting) && feedState.has_more && !loadingMore) {
            loadPage(true).catch(showError);
          }
        },
        { rootMargin: "200px" },
      );
      observer.observe(sentinel);
    }
  }

  async function loadPage(append = false) {
    if (append && (!feedState.has_more || !feedState.next_cursor || loadingMore)) return;
    const seq = ++reqSeq;
    if (append) loadingMore = true;
    const loadBtn = container.querySelector("#newsLoadMoreBtn");
    if (append && loadBtn) loadBtn.disabled = true;

    try {
      const res = await api(`/api/news/all?${buildParams({ cursor: append ? feedState.next_cursor : "" })}`);
      if (seq !== reqSeq || !container.isConnected || state.view !== "news") return;

      const incoming = Array.isArray(res.items) ? res.items : [];
      if (append && !res.expired) {
        const seenIds = new Set(feedState.items.map((it) => it.article_id).filter(Boolean));
        const deduped = incoming.filter((it) => !it.article_id || !seenIds.has(it.article_id));
        feedState = { ...res, items: [...feedState.items, ...deduped] };
      } else {
        feedState = { ...res, items: incoming };
      }
      renderResults();

      if (!append && !visitMarked) {
        visitMarked = true;
        sessionVisitCutoff = String(res.last_visit_at || "");
        api("/api/news/visit", {})
          .then(() => {
            // Remembered on state too: a radar requested before this visit may still arrive after it.
            state.newsVisitMarked = true;
            if (state.data?.home_radar) state.data.home_radar.has_visit_watermark = true;
          })
          .catch(() => {});
      }
    } finally {
      if (append) loadingMore = false;
    }
  }

  // Render compact single-card command bar once so typing & facet updates never steal focus.
  container.innerHTML =
    `<section class="card news-page-header">` +
    `<div class="news-head-row">` +
    `<div class="news-head-title">` +
    `<h2>Market &amp; portfolio news</h2>` +
    `</div>` +
    `<div class="button-row news-head-actions">` +
    `${button("Refresh news", "fast-collect-news", 'title="Fetch latest headlines for your holdings and market/policy sources"')}` +
    `${button("Ask agent about news", "ask-macro-news")}` +
    `</div></div>` +
    `<div class="news-toolbar">` +
    `<div class="news-search-row">` +
    `<div class="news-search-wrap">` +
    `<svg class="news-search-icon" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M11.742 10.344a6.5 6.5 0 1 0-1.397 1.398l3.85 3.85a1 1 0 0 0 1.415-1.414l-3.868-3.834Zm-5.242.656a5 5 0 1 1 0-10 5 5 0 0 1 0 10Z"/></svg>` +
    `<input type="search" id="newsSearchInput" aria-label="Search headlines, tickers, or sources" value="${esc(ui.query)}" placeholder="Search headline, ticker, or source… (press /)" />` +
    `<button type="button" class="news-search-clear" id="newsSearchClear" aria-label="Clear search" title="Clear search"${ui.query ? "" : " hidden"}>×</button>` +
    `</div>` +
    `<button type="button" class="pill-btn news-mobile-filter-btn" id="newsToggleFilters" aria-expanded="${ui.filtersOpen ? "true" : "false"}">Filters</button>` +
    `</div>` +
    `<div class="news-filters-drawer${ui.filtersOpen ? " is-open" : ""}">` +
    `<div class="news-select-group">` +
    `<select id="newsScopeSelect" aria-label="Scope or holding" title="Filter by holding or market scope"></select>` +
    `<select id="newsSourceSelect" aria-label="Source" title="Filter by publisher source"></select>` +
    `<select id="newsDaysSelect" aria-label="Date range" title="Filter by age">` +
    `<option value="all"${ui.days === "all" ? " selected" : ""}>All dates</option>` +
    `<option value="1"${ui.days === "1" ? " selected" : ""}>Last 24h</option>` +
    `<option value="3"${ui.days === "3" ? " selected" : ""}>Last 3 days</option>` +
    `<option value="7"${ui.days === "7" ? " selected" : ""}>Last 7 days</option>` +
    `<option value="30"${ui.days === "30" ? " selected" : ""}>Last 30 days</option>` +
    `</select>` +
    `<select id="newsSortSelect" aria-label="Sort by" title="Sort order">` +
    `<option value="newest"${ui.sort === "newest" ? " selected" : ""}>Newest first</option>` +
    `<option value="relevant"${ui.sort === "relevant" ? " selected" : ""}>Most relevant</option>` +
    `<option value="weight"${ui.sort === "weight" ? " selected" : ""}>Weight: high → low</option>` +
    `<option value="ticker"${ui.sort === "ticker" ? " selected" : ""}>Ticker A–Z</option>` +
    `<option value="source"${ui.sort === "source" ? " selected" : ""}>Source A–Z</option>` +
    `</select>` +
    `</div></div></div>` +
    `<div class="news-filters-drawer news-chips-drawer${ui.filtersOpen ? " is-open" : ""}">` +
    `<div class="news-chips-bar">` +
    `<div class="news-topic-pills" id="newsTopicPills" role="group" aria-label="Filter by topic"></div>` +
    `<span class="news-chips-sep" aria-hidden="true"></span>` +
    `<div class="news-filter-toggles">` +
    `<button type="button" class="filter-pill${ui.directOnly ? " active" : ""}" id="newsDirectToggle" aria-pressed="${ui.directOnly ? "true" : "false"}" title="Only direct stories where the holding is the main subject">Direct</button>` +
    `<button type="button" class="filter-pill${ui.unreadOnly ? " active" : ""}" id="newsUnreadToggle" aria-pressed="${ui.unreadOnly ? "true" : "false"}" title="Only unread articles">Unread</button>` +
    `<button type="button" class="filter-pill${ui.newOnly ? " active" : ""}" id="newsNewToggle" aria-pressed="${ui.newOnly ? "true" : "false"}" title="Stories added since your previous News visit">New</button>` +
    `<button type="button" class="filter-pill${ui.hideSubscriber ? " active" : ""}" id="newsHideSubscriberToggle" aria-pressed="${ui.hideSubscriber ? "true" : "false"}" title="Hide stories from subscriber-only sites, and stories Holdview found behind a paywall">Hide paywalled</button>` +
    `</div></div></div>` +
    `</section>` +
    // Keep placeholder cards up while the first page loads, instead of an empty page.
    `<div id="newsResultsMount">${renderNewsListSkeleton()}</div>`;

  wireNewsCardActions(container, { api, esc, modal, showError, toast });

  container.querySelector("#newsSearchInput")?.addEventListener("input", (e) => {
    ui.query = e.target.value;
    const clearBtn = container.querySelector("#newsSearchClear");
    if (clearBtn) clearBtn.hidden = !ui.query;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      loadPage(false).catch(showError);
    }, 90);
  });
  container.querySelector("#newsSearchClear")?.addEventListener("click", () => {
    ui.query = "";
    const inputEl = container.querySelector("#newsSearchInput");
    if (inputEl) {
      inputEl.value = "";
      inputEl.focus();
    }
    const clearBtn = container.querySelector("#newsSearchClear");
    if (clearBtn) clearBtn.hidden = true;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsSearchInput")?.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (ui.query) {
        ui.query = "";
        e.currentTarget.value = "";
        const clearBtn = container.querySelector("#newsSearchClear");
        if (clearBtn) clearBtn.hidden = true;
        loadPage(false).catch(showError);
      } else {
        e.currentTarget.blur();
      }
    }
  });
  if (typeof document !== "undefined") {
    const onSlash = (e) => {
      if (!container.isConnected || state.view !== "news") {
        document.removeEventListener("keydown", onSlash);
        return;
      }
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      const tag = (e.target?.tagName || "").toUpperCase();
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || e.target?.isContentEditable) return;
      const inputEl = container.querySelector("#newsSearchInput");
      if (inputEl) {
        e.preventDefault();
        inputEl.focus();
        inputEl.select();
      }
    };
    document.addEventListener("keydown", onSlash);
  }
  container.querySelector("#newsToggleFilters")?.addEventListener("click", () => {
    ui.filtersOpen = !ui.filtersOpen;
    renderFilterControls();
    container.querySelectorAll(".news-filters-drawer").forEach((el) => el.classList.toggle("is-open", Boolean(ui.filtersOpen)));
  });
  container.querySelector("#newsScopeSelect")?.addEventListener("change", (e) => {
    ui.scope = e.target.value;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsSourceSelect")?.addEventListener("change", (e) => {
    ui.source = e.target.value;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsDaysSelect")?.addEventListener("change", (e) => {
    ui.days = e.target.value;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsSortSelect")?.addEventListener("change", (e) => {
    ui.sort = e.target.value;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsDirectToggle")?.addEventListener("click", () => {
    ui.directOnly = !ui.directOnly;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsUnreadToggle")?.addEventListener("click", () => {
    ui.unreadOnly = !ui.unreadOnly;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsNewToggle")?.addEventListener("click", () => {
    ui.newOnly = !ui.newOnly;
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsHideSubscriberToggle")?.addEventListener("click", () => {
    ui.hideSubscriber = !ui.hideSubscriber;
    saveHidePaywalled(ui.hideSubscriber);
    loadPage(false).catch(showError);
  });
  container.querySelector("#newsTopicPills")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-news-topic]");
    if (!btn) return;
    ui.topic = btn.dataset.newsTopic || "all";
    loadPage(false).catch(showError);
  });

  await loadPage(false);
}
