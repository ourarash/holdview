import { quoteStripCard } from "./ticker-range.js";
import { pricePerformanceSlot } from "./price-performance.js";
/** Shared render helpers for Home Macro context, Brief summary line, Market tab panels, and skeletons. */
import { filingButtons } from "./filing-reader.js";
import { metricsCardSkeleton, listCardSkeleton } from "./skeletons.js";

export function renderSkeletonCard({ title = "", rows = 4 } = {}) {
  const widths = ["med", "", "short", ""];
  const lines = Array.from({ length: rows }, (_, i) => `<span class="skeleton-line ${widths[i % widths.length]}"></span>`).join("");
  return (
    `<section class="card skeleton-card" aria-busy="true">` +
    `${title ? `<div class="card-header"><h3>${title}</h3></div>` : `<span class="skeleton-line short"></span>`}` +
    `${lines}</section>`
  );
}

export function renderMarketSkeleton() {
  const metrics = Array.from({ length: 6 }, () => `<div class="skeleton-metric"></div>`).join("");
  const newsRows = Array.from(
    { length: 4 },
    () =>
      `<li class="news-feed-item">` +
      `<span class="skeleton-thumb"></span>` +
      `<div class="news-feed-main skeleton-card"><span class="skeleton-line short"></span><span class="skeleton-line"></span><span class="skeleton-line med"></span></div>` +
      `</li>`,
  ).join("");
  return (
    `<div class="market-grid" aria-busy="true">` +
    `<section class="card market-card market-fund-card"><div class="card-header"><h3>Key numbers</h3></div><div class="fund-metrics-grid">${metrics}</div></section>` +
    `<section class="card market-card market-news-card"><div class="card-header"><h3>Latest news</h3></div><ul class="news-feed-list">${newsRows}</ul></section>` +
    `</div>`
  );
}

// Placeholder cards shown until the first page of the feed arrives.
export function renderNewsListSkeleton(count = 5) {
  const rows = Array.from(
    { length: count },
    () =>
      `<li class="news-feed-item">` +
      `<span class="skeleton-thumb"></span>` +
      `<div class="news-feed-main skeleton-card"><span class="skeleton-line short"></span><span class="skeleton-line"></span><span class="skeleton-line med"></span></div>` +
      `</li>`,
  ).join("");
  return `<section class="card" aria-busy="true" aria-label="Loading news"><ul class="news-feed-list news-page-list">${rows}</ul></section>`;
}

export function renderNewsPageSkeleton() {
  return (
    `<section class="card news-page-header" aria-busy="true">` +
    `<div class="news-head-row"><div class="news-head-title"><h2>Market &amp; portfolio news</h2></div></div>` +
    `<div class="news-toolbar"><div class="skeleton-line"></div></div>` +
    `</section>` +
    renderNewsListSkeleton()
  );
}

export function safeExternalUrl(url) {
  return /^https?:\/\//i.test(String(url || "").trim()) ? String(url).trim() : "";
}

export function safeImageUrl(url) {
  const clean = String(url || "").trim();
  if (!/^https:\/\//i.test(clean)) return "";
  if (clean.toLowerCase().includes("s.yimg.com/rz/stage/p/yahoo_finance_")) return "";
  return clean;
}

const SOURCE_MONOGRAMS = {
  yahoo: "YF",
  "yahoo finance": "YF",
  "yahoo finance rss": "YF",
  benzinga: "BZ",
  reuters: "RT",
  seekingalpha: "SA",
  "seeking alpha": "SA",
  chartmill: "CM",
  cnbc: "CN",
  "cnbc world rss": "CN",
  "federal reserve rss": "FED",
  marketwatch: "MW",
  bloomberg: "BB",
  sec: "SEC",
};

export function sourceMonogram(source) {
  const raw = String(source || "").trim();
  if (!raw) return "NW";
  const key = raw.toLowerCase();
  if (SOURCE_MONOGRAMS[key]) return SOURCE_MONOGRAMS[key];
  const words = raw.replace(/[^A-Za-z0-9\s]/g, " ").trim().split(/\s+/).filter(Boolean);
  if (words.length >= 2) return `${words[0][0]}${words[1][0]}`.toUpperCase();
  return raw.replace(/[^A-Za-z0-9]/g, "").slice(0, 3).toUpperCase() || "NW";
}

export function renderNewsBadges(item, esc, { includeDirect = false } = {}) {
  const parts = [];
  if (item?.is_new) parts.push(`<span class="badge badge-info news-new-badge" title="Arrived since your last visit to News">New</span>`);
  if (item?.topic === "filing" || item?.is_sec) parts.push(`<span class="badge badge-neutral">SEC Filing</span>`);
  if (includeDirect && item?.relevance === "direct") parts.push(`<span class="badge badge-ok" title="The story is mainly about this company, not a roundup that only mentions it">Direct</span>`);
  if (item?.access === "known_subscriber") parts.push(`<span class="badge badge-neutral news-subscriber-badge" title="Known subscriber site">Subscriber</span>`);
  return parts.join("");
}

export function renderNewsClusterSources(item, esc) {
  const others = Array.isArray(item?.cluster_others) ? item.cluster_others : [];
  if (!others.length) return "";
  const sourceNames = Array.from(new Set(others.map((o) => o.source).filter(Boolean))).slice(0, 3);
  const labelNames = sourceNames.length ? ` (${sourceNames.join(", ")}${others.length > sourceNames.length ? ", …" : ""})` : "";
  const rows = others
    .map((o) => {
      const href = safeExternalUrl(o.url);
      const ts = formatNewsTimestamp(o.published_at, o.published);
      const sub = o.access === "known_subscriber" ? ` <span class="badge badge-neutral news-subscriber-badge">Subscriber</span>` : "";
      return (
        `<li class="news-cluster-item">` +
        `<strong>${esc(o.source || "News")}</strong>${sub} · <small>${esc(ts.label)}</small>: ` +
        `${href ? `<a href="${esc(href)}" target="_blank" rel="noopener" data-news-open="${esc(o.article_id || "")}">${esc(o.title)} ↗</a>` : esc(o.title)}` +
        `</li>`
      );
    })
    .join("");
  return (
    `<div class="news-cluster-wrap">` +
    `<button type="button" class="link-btn news-cluster-toggle" aria-expanded="false">+${others.length} more source${others.length > 1 ? "s" : ""}${esc(labelNames)}</button>` +
    `<ul class="news-cluster-list" hidden>${rows}</ul>` +
    `</div>`
  );
}

export function renderExpandableSummary(summary, esc, { threshold = 240 } = {}) {
  const clean = String(summary || "").trim();
  if (!clean) return "";
  if (clean.length <= threshold) {
    return `<p class="help news-feed-summary">${esc(clean)}</p>`;
  }
  const shortText = `${clean.slice(0, threshold).trimEnd()}…`;
  return (
    `<p class="help news-feed-summary" data-news-summary>` +
    `<span class="news-summary-short">${esc(shortText)}</span>` +
    `<span class="news-summary-full" hidden>${esc(clean)}</span> ` +
    `<button type="button" class="link-btn news-summary-toggle" aria-expanded="false">More</button>` +
    `</p>`
  );
}

export function wireNewsSummaryToggles(root) {
  if (!root || root.__newsSummaryWired) return;
  root.__newsSummaryWired = true;
  root.addEventListener("click", (e) => {
    const btn = e.target.closest(".news-summary-toggle");
    if (!btn) return;
    const wrap = btn.closest("[data-news-summary]");
    if (!wrap) return;
    const shortEl = wrap.querySelector(".news-summary-short");
    const fullEl = wrap.querySelector(".news-summary-full");
    if (!shortEl || !fullEl) return;
    const expanded = btn.getAttribute("aria-expanded") === "true";
    shortEl.hidden = !expanded;
    fullEl.hidden = expanded;
    btn.setAttribute("aria-expanded", String(!expanded));
    btn.textContent = expanded ? "More" : "Less";
  });
}

export function wireNewsCardActions(root, { api, esc, modal, showError, toast } = {}) {
  wireNewsSummaryToggles(root);
  if (!root || root.__newsCardActionsWired) return;
  root.__newsCardActionsWired = true;
  // Fill in thumbnails for whatever cards get rendered here: first page, "Show more", re-filters.
  let thumbTimer = 0;
  const queueThumbs = () => {
    clearTimeout(thumbTimer);
    thumbTimer = setTimeout(() => hydrateNewsThumbs(root, api, esc || ((v) => String(v ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch])))), 60);
  };
  if (typeof MutationObserver !== "undefined") {
    new MutationObserver(() => {
      if (root.querySelector("[data-image-pending]")) queueThumbs();
    }).observe(root, { childList: true, subtree: true });
  }
  queueThumbs();
  root.addEventListener("click", async (e) => {
    const clusterBtn = e.target.closest(".news-cluster-toggle");
    if (clusterBtn) {
      const wrap = clusterBtn.closest(".news-cluster-wrap");
      const list = wrap?.querySelector(".news-cluster-list");
      if (list) {
        const expanded = clusterBtn.getAttribute("aria-expanded") === "true";
        list.hidden = expanded;
        clusterBtn.setAttribute("aria-expanded", String(!expanded));
      }
      return;
    }
    const readerBtn = e.target.closest("[data-news-reader]");
    // Cmd/Ctrl/middle-click on a headline still opens the original in a new tab.
    if (readerBtn && readerBtn.tagName === "A" && (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1)) return;
    if (readerBtn && api && modal) {
      e.preventDefault();
      const aid = readerBtn.dataset.newsReader || "";
      const title = readerBtn.dataset.title || "Article reader";
      const sym = readerBtn.dataset.symbol || "";
      const isMacro = readerBtn.dataset.macro === "1" || sym === "MACRO";
      const topic = readerBtn.dataset.topic || "macro";
      const askAction = isMacro ? "ask-macro-item" : "ask-news-item";
      const sumAction = isMacro ? "summarize-macro-item" : "summarize-news-item";
      const rawUrl = safeExternalUrl(readerBtn.dataset.url);
      const li = readerBtn.closest(".news-feed-item");
      if (li) li.classList.add("is-read");
      if (aid) api("/api/news/seen", { article_ids: [aid], seen: true }).catch(() => {});

      const safeEsc = esc || ((v) => String(v ?? "").replace(/[&<>"]/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[ch])));
      const bodyEl = modal(
        title,
        `<div class="news-reader-loading skeleton-card" aria-busy="true"><span class="skeleton-line short"></span><span class="skeleton-line"></span><span class="skeleton-line med"></span><span class="skeleton-line"></span></div>`,
      );
      try {
        const res = await api(`/api/news/reader?id=${encodeURIComponent(aid)}`);
        if (!bodyEl.isConnected) return;
        const extUrl = safeExternalUrl(res.final_url || res.url || rawUrl);
        if (!res.ok || res.gated) {
          bodyEl.innerHTML =
            `<div class="news-reader-gated">` +
            `<p class="news-reader-meta">${safeEsc(res.source || "")}${res.domain && res.domain !== "news.google.com" ? ` · ${safeEsc(res.domain)}` : ""}</p>` +
            `${res.lead ? `<aside class="news-reader-brief"><strong>In brief · from the news feed</strong><p>${safeEsc(res.lead)}</p></aside>` : ""}` +
            `<p class="help">${safeEsc(res.domain === "news.google.com"
              ? "The full article isn't available here: Google News only reveals the publisher's link inside a browser."
              : res.message || "Subscriber-only or protected article — open in your browser ↗")}</p>` +
            `<div class="button-row news-reader-actions">` +
            `${extUrl ? `<a class="primary-pill" href="${safeEsc(extUrl)}" target="_blank" rel="noopener">Open in browser ↗</a>` : ""}` +
            `<button type="button" class="pill-btn" data-action="${askAction}" data-article-id="${safeEsc(res.article_id || aid)}" data-gated="1" data-symbol="${safeEsc(sym)}" data-topic="${safeEsc(topic)}" data-title="${safeEsc(res.title || title)}" data-source="${safeEsc(res.source || "")}" data-date="${safeEsc(String(res.published_at || res.published || "").slice(0, 10))}" data-url="${safeEsc(extUrl)}">Ask agent</button>` +
            `</div></div>`;
          bodyEl.querySelectorAll('[data-action="ask-news-item"], [data-action="ask-macro-item"], [data-action="summarize-news-item"], [data-action="summarize-macro-item"]').forEach((btn) => btn.addEventListener("click", () => bodyEl.closest("dialog")?.close()));
          return;
        }
        const ts = formatNewsTimestamp(res.published_at, res.published);
        bodyEl.innerHTML =
          `<div class="news-reader-meta">` +
          `<span>${safeEsc(res.source || "")}${res.domain ? ` · ${safeEsc(res.domain)}` : ""} · ${safeEsc(ts.label)}</span>` +
          `<span>${Math.round(Number(res.char_count || 0) / 5)} words</span>` +
          `</div>` +
          `<div class="news-reader-actions button-row">` +
          `<button type="button" class="primary-pill" id="newsReaderSaveFull" data-article-id="${safeEsc(res.article_id || aid)}">Save full text to research</button>` +
          `${extUrl ? `<a class="pill-btn" href="${safeEsc(extUrl)}" target="_blank" rel="noopener">Open original ↗</a>` : ""}` +
          `<button type="button" class="pill-btn" data-action="${sumAction}" data-article-id="${safeEsc(res.article_id || aid)}" data-article-path="${safeEsc(res.path || "")}" data-article-hash="${safeEsc(res.hash || "")}" data-symbol="${safeEsc(sym)}" data-topic="${safeEsc(topic)}" data-title="${safeEsc(res.title || title)}" data-source="${safeEsc(res.source || "")}" data-date="${safeEsc(String(res.published_at || res.published || "").slice(0, 10))}" data-url="${safeEsc(extUrl)}" title="Draft a prompt for the agent to summarize the local copy">Summarize</button>` +
          `<button type="button" class="pill-btn" data-action="${askAction}" data-article-id="${safeEsc(res.article_id || aid)}" data-article-path="${safeEsc(res.path || "")}" data-article-hash="${safeEsc(res.hash || "")}" data-symbol="${safeEsc(sym)}" data-topic="${safeEsc(topic)}" data-title="${safeEsc(res.title || title)}" data-source="${safeEsc(res.source || "")}" data-date="${safeEsc(String(res.published_at || res.published || "").slice(0, 10))}" data-url="${safeEsc(extUrl)}">Ask agent</button>` +
          `</div>` +
          `${res.lead ? `<aside class="news-reader-brief"><strong>In brief</strong><p>${safeEsc(res.lead)}</p></aside>` : ""}` +
          `<article class="news-reader-article">${res.html || ""}</article>`;

        const saveFullBtn = bodyEl.querySelector("#newsReaderSaveFull");
        bodyEl.querySelectorAll('[data-action="ask-news-item"], [data-action="ask-macro-item"], [data-action="summarize-news-item"], [data-action="summarize-macro-item"]').forEach((btn) => btn.addEventListener("click", () => bodyEl.closest("dialog")?.close()));
        saveFullBtn?.addEventListener("click", async () => {
          saveFullBtn.disabled = true;
          try {
            await api("/api/news/save", {
              article_id: res.article_id || aid,
              ticker: sym || undefined,
              evidence_kind: "full_text",
            });
            saveFullBtn.textContent = "Saved full text ✓";
            const cardSaveBtn = root.querySelector(`button[data-news-save="${CSS?.escape ? CSS.escape(aid) : aid}"]`);
            if (cardSaveBtn) {
              cardSaveBtn.dataset.saved = "1";
              cardSaveBtn.classList.add("is-saved");
              cardSaveBtn.textContent = "Saved ✓";
            }
            if (toast) toast("Saved full-text article to research/news/saved.json");
          } catch (err) {
            if (showError) showError(err);
            saveFullBtn.disabled = false;
          }
        });
      } catch (err) {
        if (!bodyEl.isConnected) return;
        bodyEl.innerHTML =
          `<div class="news-reader-gated">` +
          `<p>${safeEsc(err?.message || "Could not load article reader view.")}</p>` +
          `${rawUrl ? `<div class="button-row"><a class="pill-btn" href="${safeEsc(rawUrl)}" target="_blank" rel="noopener">Open in browser ↗</a></div>` : ""}` +
          `</div>`;
      }
      return;
    }
    const openLink = e.target.closest("a[data-news-open]");
    if (openLink && api) {
      const aid = openLink.dataset.newsOpen;
      if (aid) {
        const li = openLink.closest(".news-feed-item");
        if (li) li.classList.add("is-read");
        api("/api/news/seen", { article_ids: [aid], seen: true }).catch(() => {});
      }
      return;
    }
    const saveBtn = e.target.closest("button[data-news-save]");
    if (!saveBtn || !api) return;
    const aid = saveBtn.dataset.newsSave;
    const isSaved = saveBtn.dataset.saved === "1";
    saveBtn.disabled = true;
    try {
      if (isSaved) {
        await api("/api/news/unsave", { article_id: aid });
        saveBtn.dataset.saved = "0";
        saveBtn.classList.remove("is-saved");
        saveBtn.textContent = "Save";
        if (toast) toast("Removed saved news citation");
      } else {
        await api("/api/news/save", {
          article_id: aid,
          ticker: saveBtn.dataset.symbol || "",
          title: saveBtn.dataset.title || "",
          source: saveBtn.dataset.source || "",
          published_at: saveBtn.dataset.date || "",
          url: saveBtn.dataset.url || "",
          excerpt: saveBtn.closest(".news-feed-item")?.querySelector(".news-summary-full, .news-feed-summary")?.textContent || "",
          evidence_kind: "headline_excerpt",
        });
        saveBtn.dataset.saved = "1";
        saveBtn.classList.add("is-saved");
        saveBtn.textContent = "Saved ✓";
        if (toast) toast("Saved citation to research/news/saved.json");
      }
    } catch (err) {
      if (showError) showError(err);
    } finally {
      saveBtn.disabled = false;
    }
  });
}

function thumbImgHtml(img, monogram, esc) {
  return (
    `<img class="news-thumb" src="${esc(img)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="const m=this.nextElementSibling;this.remove();if(m)m.hidden=false;" />` +
    `<span class="news-thumb news-monogram" aria-hidden="true" hidden>${esc(monogram)}</span>`
  );
}

export function renderNewsThumb(item, esc) {
  const img = safeImageUrl(item?.image);
  const monogram = sourceMonogram(item?.source);
  if (img) return `<span class="news-thumb-wrap">${thumbImgHtml(img, monogram, esc)}</span>`;
  const pending = item?.image_pending && item?.article_id ? ` data-image-pending="${esc(item.article_id)}"` : "";
  return `<span class="news-thumb-wrap"${pending}><span class="news-thumb news-monogram" aria-hidden="true">${esc(monogram)}</span></span>`;
}

// Cards whose feed sent no picture ask the server to read the story page's share image, then swap it in.
export async function hydrateNewsThumbs(root, api, esc) {
  const wraps = [...(root?.querySelectorAll("[data-image-pending]") || [])];
  if (!wraps.length || !api) return;
  const ids = [...new Set(wraps.map((w) => w.dataset.imagePending))];
  wraps.forEach((w) => w.removeAttribute("data-image-pending"));
  let images = {};
  try {
    images = (await api("/api/news/images", { article_ids: ids }))?.images || {};
  } catch {
    return;
  }
  for (const w of wraps) {
    const card = w.closest("[data-article-id]");
    const img = safeImageUrl(images[card?.dataset.articleId || ""]);
    if (!img || !w.isConnected) continue;
    const monogram = w.querySelector(".news-monogram")?.textContent || "";
    w.innerHTML = thumbImgHtml(img, monogram, esc);
  }
}

const TOPIC_LABELS = { macro: "Macro", rates: "Rates", policy: "Policy", geopolitics: "Geopolitics", earnings: "Earnings" };

export function renderNewsCardRow(item, { esc, contextTicker = "", isMacro = false, includeDirect = true } = {}) {
  const href = safeExternalUrl(item.url);
  const ts = formatNewsTimestamp(item.published_at, item.published);
  const aid = String(item.article_id || "");
  const ariaAsk = `Ask agent about: ${item.title}`;
  const tickerList =
    Array.isArray(item.tickers) && item.tickers.length
      ? item.tickers
      : [{ ticker: item.ticker || contextTicker, weight_total: item.weight_total }];
  const tickerChips = isMacro || contextTicker
    ? ""
    : tickerList
        .filter((t) => t.ticker && t.ticker !== "MACRO")
        .map((t) => {
          const pct = t.weight_total ? Number(t.weight_total).toFixed(1) : "";
          return (
            `<button type="button" class="ticker-link news-ticker-chip" data-ticker="${esc(t.ticker)}" data-tab="market"` +
            ` title="${esc(t.ticker)}${pct ? ` is ${pct}% of your portfolio` : ""}. Open its page.">` +
            `${esc(t.ticker)}${pct ? `<span class="news-ticker-weight">${pct}%</span>` : ""}</button>`
          );
        })
        .join("");
  const askSym = contextTicker || item.ticker || "";
  const isFiling = item.topic === "filing" && Boolean(item.accession);
  const saved = Boolean(item.is_saved);
  const readCls = item.is_unread === false ? " is-read" : "";
  const canRead = item.readable !== false;
  const topicLabel = isMacro && item.topic === "macro" ? "" : TOPIC_LABELS[item.topic] || "";
  const roundup = includeDirect && !isMacro && !isFiling && item.relevance && item.relevance !== "direct";
  const metaBits = [
    esc(item.source || "News"),
    `<span title="${esc(ts.full)}">${esc(ts.label)}</span>`,
    topicLabel ? esc(topicLabel) : "",
    roundup ? `<span title="This story covers several companies; it only mentions this one">Roundup</span>` : "",
  ].filter(Boolean);
  // The headline always opens the original story in a new tab (where any subscription login applies);
  // the ad-free reader is its own "Read here" button, offered only when Holdview can read the story.
  const subscriber = item.access === "known_subscriber";
  const titleHtml = href
    ? `<a class="news-title-link" href="${esc(href)}" target="_blank" rel="noopener" data-news-open="${esc(aid)}"` +
      ` title="${subscriber ? "Open on the publisher's site — sign in with your subscription" : "Open the original story"}">` +
      `${esc(item.title)}<span class="news-ext-link" aria-hidden="true">↗</span></a>`
    : esc(item.title);
  const readHere =
    href && aid && canRead && !isFiling
      ? `<button type="button" class="news-action-btn news-read-btn" data-news-reader="${esc(aid)}" data-macro="${isMacro ? "1" : ""}" data-topic="${esc(item.topic || "macro")}" data-title="${esc(item.title)}" data-symbol="${esc(askSym)}" data-url="${esc(href)}" title="Read the story inside Holdview, without ads">Read here</button>`
      : "";
  const ariaSummarize = `Summarize article: ${item.title}`;
  const summarizeBtn =
    href && aid && canRead && !isFiling
      ? `<button type="button" class="news-action-btn news-summarize-btn" aria-label="${esc(ariaSummarize)}" data-action="${isMacro ? "summarize-macro-item" : "summarize-news-item"}" data-article-id="${esc(aid)}" data-symbol="${esc(askSym)}" data-title="${esc(item.title)}" data-topic="${esc(item.topic || "macro")}" data-source="${esc(item.source || "")}" data-date="${esc(item.published || "")}" data-url="${esc(href)}" title="Draft a prompt for the agent to summarize the local copy">Summarize</button>`
      : "";
  const brief = item.lead
    ? `<p class="news-feed-lead">${esc(item.lead)}</p>`
    : renderExpandableSummary(item.summary, esc);
  const actions = isFiling
    ? filingButtons({ accession: item.accession, ticker: item.ticker, label: item.filing_label, form: item.form }, esc)
    : readHere +
      summarizeBtn +
      `${aid ? `<button type="button" class="news-action-btn news-save-btn${saved ? " is-saved" : ""}" data-news-save="${esc(aid)}" data-saved="${saved ? "1" : "0"}" data-title="${esc(item.title)}" data-source="${esc(item.source || "")}" data-date="${esc(item.published || "")}" data-url="${esc(href)}" data-symbol="${esc(askSym)}">${saved ? "Saved ✓" : "Save"}</button>` : ""}` +
      `<button type="button" class="news-action-btn" aria-label="${esc(ariaAsk)}" data-action="${isMacro ? "ask-macro-item" : "ask-news-item"}" data-article-id="${esc(aid)}" data-symbol="${esc(askSym)}" data-title="${esc(item.title)}" data-topic="${esc(item.topic || "macro")}" data-source="${esc(item.source || "")}" data-date="${esc(item.published || "")}" data-url="${esc(href)}">Ask agent</button>`;
  return (
    `<li class="news-feed-item news-card${readCls}" data-article-id="${esc(aid)}">` +
    `${renderNewsThumb(item, esc)}` +
    `<div class="news-feed-main">` +
    `<div class="news-feed-meta">` +
    `${tickerChips}${isMacro ? `<span class="news-topic-tag">Macro</span>` : ""}` +
    `${renderNewsBadges(item, esc, { includeDirect: false })}` +
    `<small class="news-card-source">${metaBits.join(" · ")}</small>` +
    `</div>` +
    `<div class="news-feed-title">${titleHtml}</div>` +
    brief +
    `${renderNewsClusterSources(item, esc)}` +
    `<div class="news-feed-actions">${actions}</div>` +
    `</div>` +
    `</li>`
  );
}

export function formatNewsTimestamp(publishedAt, publishedDate = "") {
  const rawIso = String(publishedAt || "").trim();
  if (rawIso && /T\d{2}:\d{2}/.test(rawIso)) {
    const dt = new Date(rawIso);
    if (!Number.isNaN(dt.getTime())) {
      const full = dt.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
      const diffSec = Math.floor((Date.now() - dt.getTime()) / 1000);
      if (diffSec >= 0 && diffSec < 60) return { label: "Just now", full };
      if (diffSec >= 60 && diffSec < 3600) return { label: `${Math.floor(diffSec / 60)} min ago`, full };
      if (diffSec >= 3600 && diffSec < 86400) return { label: `${Math.floor(diffSec / 3600)}h ago`, full };
      return { label: formatHumanDate(publishedDate || rawIso), full };
    }
  }
  const hd = formatHumanDate(publishedDate || rawIso);
  return { label: hd, full: String(publishedDate || rawIso || "") };
}

export function formatHumanDate(dateStr) {
  const raw = String(dateStr || "").trim().slice(0, 10);
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) return raw || "Undated";
  const [y, m, d] = raw.split("-").map(Number);
  const dt = new Date(y, m - 1, d);
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diffDays = Math.round((dt - today) / 86400000);
  if (diffDays === 0) return "Today";
  if (diffDays === -1) return "Yesterday";
  if (diffDays === 1) return "Tomorrow";
  return dt.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(dt.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}

export function formatLocalTimestamp(isoStr) {
  if (!isoStr) return { short: "Not fetched yet", full: "" };
  const dt = new Date(isoStr);
  if (Number.isNaN(dt.getTime())) {
    return { short: String(isoStr).slice(0, 16), full: String(isoStr) };
  }
  const full = dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
  const ageMin = Math.round((Date.now() - dt.getTime()) / 60000);
  if (ageMin >= 0 && ageMin < 2) return { short: "Just now", full };
  if (ageMin >= 2 && ageMin < 60) return { short: `${ageMin}m ago`, full };
  const ageHr = Math.round(ageMin / 60);
  if (ageMin >= 60 && ageHr < 24) return { short: `${ageHr}h ago`, full };
  return { short: full, full };
}

function formatMetricValue(key, m) {
  if (!m || m.value == null) return "Unavailable";
  const val = Number(m.value);
  if (!Number.isFinite(val)) return String(m.value);
  const unit = String(m.unit || "");
  if (unit === "USD" && !key.includes("eps") && !key.includes("week52")) return compactUsd(val);
  if (unit === "USD_M") return compactUsd(val * 1e6);
  if (unit === "USD/shares" || key.includes("week52")) return `$${val.toFixed(2)}`;
  if (unit === "shares") {
    if (val >= 1e9) return `${(val / 1e9).toFixed(2)}B`;
    if (val >= 1e6) return `${(val / 1e6).toFixed(1)}M`;
    return val.toLocaleString();
  }
  if (unit === "%") return `${val >= 0 && key.includes("yoy") ? "+" : ""}${trimNumber(val, Math.abs(val) >= 100 ? 0 : 1)}%`;
  if (unit === "x") return `${val.toFixed(1)}×`;
  return String(val);
}

// Round, then drop trailing zeros: 35.10 → "35.1", 600.0 → "600".
function trimNumber(val, decimals) {
  return String(Number(val.toFixed(decimals)));
}

// Dollar amounts in the shortest clear form: $3.4T, $35.1B, $9.1B, $600M, $12.5K.
function compactUsd(val) {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  const scaled = (div, suffix) => {
    const n = abs / div;
    return `${sign}$${trimNumber(n, n >= 100 ? 0 : n >= 10 ? 1 : 2)}${suffix}`;
  };
  if (abs >= 1e12) return scaled(1e12, "T");
  if (abs >= 1e9) return scaled(1e9, "B");
  if (abs >= 1e6) return scaled(1e6, "M");
  if (abs >= 1e3) return scaled(1e3, "K");
  return `${sign}$${abs.toFixed(2)}`;
}

// Plain-English explanations for each Key number, shown from its (i) button.
const METRIC_HELP = {
  revenue_latest: {
    title: "Revenue",
    what: "All the money the company brought in from selling its products and services during the quarter, before any costs are taken out. It is often called “sales” or “the top line”.",
    why: "A company can only keep growing its profits if its sales grow too. Revenue is the clearest sign of whether customers want more of what the company sells.",
    read: [
      "Compare it with the same quarter last year (the YoY figure), not with the previous quarter. Many businesses sell more at certain times of year.",
      "Steady growth is usually healthier than one big jump, which can come from a one-off order or from buying another company.",
      "Falling revenue isn’t always bad news, but it needs an explanation.",
    ],
    careful: "Revenue says nothing about profit. A company can sell more and still lose money.",
  },
  net_income_latest: {
    title: "Net income",
    what: "What is left after every cost has been paid: making the products, salaries, research, interest on debt and taxes. It is often called “the bottom line”.",
    why: "This is the profit that belongs to shareholders. Over long periods, share prices tend to follow profits.",
    read: [
      "Positive means the company made money this quarter. Negative means it lost money.",
      "One-off events, such as selling part of the business, a legal settlement or writing down an asset, can make a single quarter look much better or worse than usual.",
      "Look at the trend over several quarters rather than one.",
    ],
    careful: "This is the official accounting (GAAP) figure. It can differ from the “adjusted” profit companies highlight in their press releases.",
  },
  diluted_eps_latest: {
    title: "Diluted EPS (earnings per share)",
    what: "Net income divided by the number of shares: the profit earned for each single share. “Diluted” means it also counts shares that could be created from stock options and convertible debt, so it is the more cautious version.",
    why: "It is the profit figure that matters to you as a shareholder, because it accounts for the company issuing new shares. Analysts’ earnings forecasts are based on it.",
    read: [
      "The YoY figure shows growth compared with the same quarter last year.",
      "If net income grows but EPS doesn’t, the company has probably issued a lot of new shares.",
      "If EPS grows faster than net income, the company is probably buying back its own shares.",
    ],
    careful: "Because it is built on net income, one-off events affect it too.",
  },
  cash_latest: {
    title: "Cash & equivalents",
    what: "Money the company had in the bank, plus very safe investments it can sell almost instantly, on the last day of the quarter.",
    why: "Cash is the company’s safety cushion. It pays for hard times, new projects, acquisitions, buybacks and dividends without having to borrow.",
    read: [
      "Compare it with total debt. Net cash does this for you.",
      "A big drop from one quarter to the next is worth understanding: was the money spent on something useful, or lost through losses?",
    ],
    careful: "This is a snapshot of a single day. Some companies also hold longer-term investments that aren’t counted here, so it can understate how much they really have.",
  },
  total_debt_latest: {
    title: "Total debt",
    what: "Money the company has borrowed and must pay back, such as loans and bonds, including the part that is due within the next year.",
    why: "Debt has to be repaid with interest, whatever happens to the business. Too much of it can turn a bad year into a crisis.",
    read: [
      "Debt isn’t automatically bad. Many healthy companies borrow cheaply to grow.",
      "What matters is whether profits and cash comfortably cover it. Compare it with cash and with net income.",
      "Be wary when debt rises quickly while profits fall.",
    ],
    careful: "This counts loans and bonds only. Leases and some other obligations may not be included.",
  },
  net_cash_latest: {
    title: "Net cash",
    what: "Cash minus total debt.",
    why: "It is a quick test of financial strength: could the company pay off all its borrowing today with the cash it holds?",
    read: [
      "Positive: the company has more cash than debt. That is a strong, flexible position.",
      "Negative (often called “net debt”): it owes more than it holds. That is common and usually fine for steady businesses, but riskier for companies whose profits go up and down a lot.",
    ],
    careful: "Both figures come from the same balance sheet, so this is a snapshot of a single day.",
  },
  pe_ttm: {
    title: "P/E (price-to-earnings)",
    what: "The share price divided by the last 12 months of earnings per share. It tells you how many dollars investors are paying today for each $1 of yearly profit.",
    why: "It is the most common quick check of whether a stock is expensive or cheap compared with its profits.",
    read: [
      "A higher P/E means investors expect strong growth ahead, or the stock is pricey. A lower P/E means low expectations, or a possible bargain.",
      "For context, the broad US stock market has often traded at roughly 15 to 25 times earnings.",
      "Compare it with similar companies and with this company’s own history, not with a fixed rule.",
    ],
    careful: "If a company has little or no profit, P/E becomes huge or meaningless. “TTM” means the trailing 12 months, so it looks backward, not forward.",
  },
  pb: {
    title: "Price / Book",
    what: "The share price compared with the company’s “book value”: what its assets are worth on paper after subtracting everything it owes.",
    why: "It shows how much more than the accounting value of the business investors are willing to pay.",
    read: [
      "Most useful for banks, insurers and companies with lots of physical assets, where the balance sheet reflects what the business is really worth.",
      "For software and brand-driven companies, most of the value (code, patents, brand) isn’t on the balance sheet, so P/B looks very high and means less.",
    ],
    careful: "When a company buys back its own shares, book value shrinks and P/B rises, even though the business itself hasn’t changed.",
  },
  ps_ttm: {
    title: "Price / Sales",
    what: "The company’s total market value divided by its last 12 months of revenue: how many dollars investors pay for each $1 of yearly sales.",
    why: "It works even when a company isn’t profitable yet, which is when P/E can’t be used.",
    read: [
      "Only compare it with companies that keep a similar share of their sales as profit. $1 of sales is worth far more at a business that keeps 50 cents of it than at one that keeps 2 cents.",
      "A high P/S needs fast growth or high profit margins to justify it.",
    ],
    careful: "It ignores costs and debt entirely.",
  },
  gross_margin_pct: {
    title: "Gross margin",
    what: "Out of every $1 of sales, how much is left after paying the direct cost of making the product or delivering the service. Measured over the last 12 months.",
    why: "It shows pricing power. A high gross margin usually means customers pay a premium or the product is cheap to make, which is often a sign of a strong position against competitors.",
    read: [
      "It varies a lot by industry: software companies often keep 70% or more, while supermarkets and car makers often keep under 25%. Compare within the same industry.",
      "A gross margin that keeps slowly shrinking can be an early sign of rising costs or tougher competition.",
    ],
    careful: "It leaves out running costs such as salaries, research and marketing. Operating margin includes those.",
  },
  operating_margin_pct: {
    title: "Operating margin",
    what: "Out of every $1 of sales, how much is left as profit from running the business, after product costs and everyday expenses like salaries, research and marketing, but before interest and taxes. Measured over the last 12 months.",
    why: "It shows how well the core business turns sales into profit, regardless of how the company is financed.",
    read: [
      "A margin that rises as sales grow is a good sign: the business gets more efficient as it gets bigger.",
      "What counts as “good” varies widely, so compare with companies in the same industry.",
    ],
    careful: "One-off charges, such as restructuring costs, can pull it down for a while.",
  },
  roe_pct: {
    title: "ROE (return on equity)",
    what: "Yearly profit divided by the shareholders’ stake in the company (its book value). It shows how much profit the company makes from each $1 that belongs to shareholders.",
    why: "It measures how well management uses shareholders’ money. Companies that keep a high ROE for many years often have a lasting advantage.",
    read: [
      "Roughly 10 to 15% is ordinary. Consistently above 20% is strong.",
      "Check the debt too: a company can push ROE up simply by borrowing more, which also adds risk.",
    ],
    careful: "Share buybacks and past losses shrink the shareholders’ stake on paper, which can make ROE look extremely high, sometimes over 100%, without meaning much.",
  },
  market_cap_m: {
    title: "Market cap",
    what: "The value of all the company’s shares at today’s price (share price × number of shares). It is what the stock market says the whole company is worth.",
    why: "It tells you how big the company is, which affects how it tends to behave: large companies are usually steadier, while smaller ones can grow faster but swing more.",
    read: [
      "Rough size bands: under $2B is small, $2B to $10B is mid-sized, over $10B is large, and over $200B is very large.",
      "It changes every day with the share price.",
    ],
    careful: "It doesn’t include debt. Two companies worth the same on the stock market can owe very different amounts.",
  },
  beta: {
    title: "Beta",
    what: "How much the stock has tended to move compared with the overall stock market.",
    why: "It gives a rough sense of how bumpy the ride may be, and how much this holding can magnify your portfolio’s ups and downs.",
    read: [
      "1.0: moves roughly in line with the market.",
      "Above 1: swings more. 1.5 means moves about 50% bigger than the market’s, both up and down.",
      "Below 1: swings less. Near 0: mostly unrelated to the market.",
    ],
    careful: "It is based on past price moves and can change. It doesn’t capture risks specific to the company, such as a failed product.",
  },
  sales_dollar: {
    title: "Where each $1 of sales goes",
    what: "This bar splits $1 of the company’s sales over the last 12 months into three parts: what it cost to make the product or deliver the service, what it cost to run the business (salaries, research, marketing), and what was left as operating profit.",
    why: "It shows at a glance how much of every sale the company keeps. A business that keeps a large share of each dollar can afford to invest, survive price cuts and reward shareholders.",
    read: [
      "A small first part (a high gross margin) means the product is cheap to make compared with its price: a sign of pricing power.",
      "The last part is the operating margin: profit from running the business, before interest and taxes.",
      "What’s “good” varies a lot by industry, so compare with similar companies. Watch whether the profit part grows or shrinks over time.",
    ],
    careful: "Interest and taxes come out after this, so the profit that finally reaches shareholders (net income) is smaller than the last part of the bar.",
  },
  week52_range: {
    title: "52-week range",
    what: "The lowest and highest share price over the past year.",
    why: "It shows where today’s price sits compared with the past year, and how much the stock can move within a year.",
    read: [
      "Near the top of the range: the stock has been strong lately. Near the bottom: it has been weak. Either way, it is worth knowing why.",
      "A very wide range means the stock is volatile.",
    ],
    careful: "This is price history only. It says nothing about what the business is worth.",
  },
};

// The formula behind each number, plus a small worked example with round numbers.
// A part is either a fraction {num, den} or a line {expr}; `suffix` (e.g. "× 100%") follows it.
const METRIC_MATH = {
  revenue_latest: {
    formula: { lhs: "Revenue", expr: "Price × units sold, added up across everything sold" },
    example: {
      setup: "A coffee chain sells 2M cups at $5 and 500K bags of beans at $12 in a quarter.",
      steps: [{ expr: "(2M × $5) + (500K × $12)", eq: "$16M" }],
    },
  },
  net_income_latest: {
    formula: { lhs: "Net income", expr: "Revenue − all costs − interest − taxes" },
    example: {
      setup: "Sales of $100M, costs of $80M, $2M interest on loans and $3M in taxes.",
      steps: [{ expr: "$100M − $80M − $2M − $3M", eq: "$15M" }],
    },
  },
  diluted_eps_latest: {
    formula: { lhs: "Diluted EPS", num: "Net income", den: "Shares, including ones options could create" },
    example: {
      setup: "Net income of $500M. There are 400M shares, and stock options could create 25M more.",
      steps: [{ num: "$500M", den: "425M shares", eq: "$1.18 per share" }],
      note: "Without counting the options it would be $1.25: diluted EPS is the more cautious figure.",
    },
  },
  cash_latest: {
    formula: { lhs: "Cash & equivalents", expr: "Money in the bank + very safe short-term investments" },
    example: { setup: "$3B in bank accounts and $1B in 3-month Treasury bills.", steps: [{ expr: "$3B + $1B", eq: "$4B" }] },
  },
  total_debt_latest: {
    formula: { lhs: "Total debt", expr: "Debt due within a year + longer-term debt" },
    example: { setup: "$1B of loans due this year and $6B of bonds due later.", steps: [{ expr: "$1B + $6B", eq: "$7B" }] },
  },
  net_cash_latest: {
    formula: { lhs: "Net cash", expr: "Cash − total debt" },
    example: {
      setup: "$4B of cash and $7B of debt.",
      steps: [{ expr: "$4B − $7B", eq: "−$3B" }],
      note: "Negative, so the company has $3B of net debt.",
    },
  },
  pe_ttm: {
    formula: { lhs: "P/E", num: "Share price", den: "Earnings per share, last 12 months" },
    example: {
      setup: "The share price is $50 and the company earned $2.50 per share over the past year.",
      steps: [{ num: "$50", den: "$2.50", eq: "20×" }],
      note: "Investors pay $20 for each $1 of yearly profit.",
    },
  },
  pb: {
    formula: { lhs: "P/B", num: "Market cap", den: "Book value (assets − everything owed)" },
    example: {
      setup: "The company is worth $30B on the stock market. It owns $50B of assets and owes $40B.",
      steps: [
        { expr: "$50B − $40B", eq: "$10B book value" },
        { num: "$30B", den: "$10B", eq: "3.0×" },
      ],
      note: "Investors pay $3 for each $1 of net assets on paper.",
    },
  },
  ps_ttm: {
    formula: { lhs: "P/S", num: "Market cap", den: "Revenue, last 12 months" },
    example: {
      setup: "The company is worth $40B and sold $10B over the past year.",
      steps: [{ num: "$40B", den: "$10B", eq: "4.0×" }],
      note: "Investors pay $4 for each $1 of yearly sales.",
    },
  },
  gross_margin_pct: {
    formula: { lhs: "Gross margin", num: "Revenue − cost of making the product", den: "Revenue", suffix: "× 100%" },
    example: {
      setup: "Sales of $100M. Materials, factories and shipping for what was sold cost $40M.",
      steps: [{ num: "$100M − $40M", den: "$100M", suffix: "× 100%", eq: "60%" }],
      note: "60¢ of each $1 is left after making the product.",
    },
  },
  operating_margin_pct: {
    formula: { lhs: "Operating margin", num: "Operating profit", den: "Revenue", suffix: "× 100%" },
    example: {
      setup: "Sales of $100M, product costs of $40M, and $35M on salaries, research and marketing.",
      steps: [
        { expr: "$100M − $40M − $35M", eq: "$25M operating profit" },
        { num: "$25M", den: "$100M", suffix: "× 100%", eq: "25%" },
      ],
    },
  },
  roe_pct: {
    formula: { lhs: "ROE", num: "Net income, last 12 months", den: "Shareholders’ equity (book value)", suffix: "× 100%" },
    example: {
      setup: "The company earned $3B over the year. Its assets minus what it owes come to $20B.",
      steps: [{ num: "$3B", den: "$20B", suffix: "× 100%", eq: "15%" }],
      note: "15¢ of yearly profit for each $1 belonging to shareholders.",
    },
  },
  market_cap_m: {
    formula: { lhs: "Market cap", expr: "Share price × number of shares" },
    example: { setup: "The share price is $50 and there are 2B shares.", steps: [{ expr: "$50 × 2B", eq: "$100B" }] },
  },
  beta: {
    formula: { lhs: "Beta", num: "How much the stock tends to move", den: "How much the market moves", suffix: "(roughly)" },
    example: {
      setup: "Over the past few years, when the market rose 10%, this stock tended to rise about 15%, and it fell more on bad days too.",
      steps: [{ num: "15%", den: "10%", eq: "1.5" }],
      note: "The exact figure is worked out statistically from years of daily or monthly moves.",
    },
  },
  sales_dollar: {
    formula: { lhs: "$1 of sales", expr: "Making the product + running the business + operating profit" },
    example: {
      setup: "Sales of $100M. Product costs $40M, running the business costs $35M, and $25M is left.",
      steps: [{ expr: "40¢ + 35¢ + 25¢", eq: "$1" }],
      note: "Gross margin is 60% (everything except the first part). Operating margin is 25% (the last part).",
    },
  },
  week52_range: {
    formula: { lhs: "Where today sits", num: "Today − low", den: "High − low", suffix: "× 100%" },
    example: {
      setup: "Over the past year the stock ranged from $80 to $120. Today it is $110.",
      steps: [{ num: "$110 − $80", den: "$120 − $80", suffix: "× 100%", eq: "75%" }],
      note: "Three-quarters of the way from the low to the high.",
    },
  },
};

function mathPart(part, esc) {
  const core =
    part.num != null
      ? `<span class="mf-frac"><span class="mf-num">${esc(part.num)}</span><span class="mf-den">${esc(part.den)}</span></span>`
      : `<span class="mf-expr">${esc(part.expr)}</span>`;
  return core + (part.suffix ? `<span class="mf-op">${esc(part.suffix)}</span>` : "");
}

function metricMathHtml(key, esc) {
  const math = METRIC_MATH[key];
  if (!math) return "";
  const f = math.formula;
  const ex = math.example;
  const plain = (p) => (p.num != null ? `(${p.num}) ÷ (${p.den})` : p.expr) + (p.suffix ? ` ${p.suffix}` : "");
  return (
    `<h4>How it’s calculated</h4>` +
    `<div class="metric-formula" role="math" aria-label="${esc(`${f.lhs} = ${plain(f)}`)}">` +
    `<span class="mf-lhs">${esc(f.lhs)}</span><span class="mf-op">=</span>${mathPart(f, esc)}</div>` +
    (ex
      ? `<div class="metric-example"><div class="metric-example-label">Example</div>` +
        `<p>${esc(ex.setup)}</p>` +
        ex.steps
          .map(
            (s) =>
              `<div class="metric-formula is-example" role="math" aria-label="${esc(`${plain(s)} = ${s.eq}`)}">${mathPart(s, esc)}` +
              `<span class="mf-op">=</span><strong class="mf-result">${esc(s.eq)}</strong></div>`,
          )
          .join("") +
        (ex.note ? `<p class="metric-example-note">${esc(ex.note)}</p>` : "") +
        `</div>`
      : "")
  );
}

const TTM_KEYS = new Set(["pe_ttm","ps_ttm", "gross_margin_pct", "operating_margin_pct", "roe_pct"]);
const INSTANT_KEYS = new Set(["cash_latest", "total_debt_latest", "net_cash_latest"]);

// One plain sentence saying which period and source this figure comes from.
function metricPeriodText(key, m) {
  if (!m) return "";
  const source = m.source === "fmp" ? "Financial Modeling Prep" : m.source === "finnhub" ? "Finnhub" : "";
  if (m.source === "sec_xbrl") {
    const filing = m.form ? ` From the ${m.form}${m.filed ? ` filed ${formatHumanDate(m.filed)}` : ""}.` : "";
    if (INSTANT_KEYS.has(key)) return `As of ${formatHumanDate(m.period_end)}.${filing}`;
    if (m.derived_q4)
      return `Fourth quarter ended ${formatHumanDate(m.period_end)}, worked out as the full-year figure minus the first nine months.${filing}`;
    const stale = m.stale_quarter ? " A newer annual report exists, but the fourth-quarter figure couldn’t be worked out from it." : "";
    return `Quarter ended ${formatHumanDate(m.period_end)}.${filing}${stale}`;
  }
  if (TTM_KEYS.has(key)) return `Last 12 months${source ? `, from ${source}` : ""}.`;
  return source ? `From ${source}.` : "";
}

// A short reading of this company's actual figure, only where the sign says something clear.
function metricReading(key, m, ticker) {
  const v = Number(m?.value);
  if (!Number.isFinite(v)) return "";
  if (key === "net_income_latest") return v >= 0 ? `${ticker} made a profit in this quarter.` : `${ticker} lost money in this quarter.`;
  if (key === "diluted_eps_latest" && v < 0) return `${ticker} lost money per share in this quarter.`;
  if (key === "net_cash_latest")
    return v >= 0 ? `${ticker} holds more cash than debt.` : `${ticker} owes more than it holds in cash (net debt).`;
  if (key === "pe_ttm" && v <= 0) return `A zero or negative P/E means ${ticker} had no profit over the last 12 months.`;
  if (key === "beta") return v > 1.05 ? `${ticker} has tended to swing more than the market.` : v < 0.95 ? `${ticker} has tended to swing less than the market.` : `${ticker} has tended to move roughly with the market.`;
  return "";
}

function metricInfoButton(key, label, { ticker, value, detail, yoy, reading }, esc) {
  return (
    `<button type="button" class="signal-info fund-info" data-action="metric-info" data-metric="${esc(key)}"` +
    ` data-symbol="${esc(ticker)}" data-value="${esc(value)}" data-detail="${esc(detail)}"` +
    ` data-yoy="${esc(yoy || "")}" data-reading="${esc(reading || "")}"` +
    ` aria-label="${esc(`What is ${label}?`)}">i</button>`
  );
}

export function metricInfoHtml({ key, ticker, value, detail, yoy, reading }, esc) {
  const help = METRIC_HELP[key];
  if (!help) return { title: "Key number", body: `<p>No explanation is available for this number yet.</p>` };
  const yoyLine = yoy ? `<p class="metric-help-yoy">${esc(yoy)} compared with the same quarter a year earlier.</p>` : "";
  const body =
    `<div class="metric-help">` +
    `<div class="metric-help-figure"><span>${esc(ticker)}</span><strong>${esc(value)}</strong></div>` +
    `${detail ? `<p class="help metric-help-detail">${esc(detail)}</p>` : ""}` +
    yoyLine +
    `${reading ? `<p class="metric-help-reading">${esc(reading)}</p>` : ""}` +
    `<h4>What it is</h4><p>${esc(help.what)}</p>` +
    metricMathHtml(key, esc) +
    `<h4>Why it matters</h4><p>${esc(help.why)}</p>` +
    `<h4>How to read it</h4><ul>${help.read.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>` +
    `<p class="metric-help-careful"><strong>Keep in mind:</strong> ${esc(help.careful)}</p>` +
    `</div>`;
  return { title: help.title, body };
}

function metricTooltip(m, extraText = "") {
  if (!m) return "";
  const parts = [];
  if (m.source === "sec_xbrl") parts.push(`SEC ${m.form || "XBRL"}`);
  else if (m.source === "finnhub") parts.push("Finnhub");
  else if (m.source === "fmp") parts.push(`FMP${m.period_type === "annual" ? " annual" : ""}`);
  if (m.period_end) parts.push(`ended ${m.period_end}`);
  if (m.filed) parts.push(`filed ${m.filed}`);
  if (m.accession) parts.push(`accn ${m.accession}`);
  if (m.xbrl_tag) parts.push(m.xbrl_tag);
  if (m.derived_q4) parts.push("Derived Q4 (10-K minus 9M YTD)");
  if (m.note) parts.push(m.note);
  if (extraText) parts.push(extraText);
  return parts.join(" · ");
}

function stalenessBadge(fetchedAt, stale, esc, provider = "") {
  if (!fetchedAt) return `<span class="badge badge-neutral stale-badge">Not fetched yet</span>`;
  const { short, full } = formatLocalTimestamp(fetchedAt);
  const titleParts = [full, provider ? `Source: ${provider.toUpperCase()}` : ""].filter(Boolean).join(" · ");
  return stale
    ? `<span class="badge badge-warn stale-badge" title="${esc(titleParts)}">Stale · ${esc(short)}</span>`
    : `<span class="badge badge-ok stale-badge" title="${esc(titleParts)}">Updated ${esc(short)}</span>`;
}

export function renderMacroStrip({ macroNews = {}, esc, button }) {
  const items = Array.isArray(macroNews.items) ? macroNews.items : [];
  const rates = macroNews.treasury_rates || {};
  const y10 = rates.year10 != null ? `<span class="badge badge-neutral">10Y UST ${esc(rates.year10)}%</span>` : "";
  const y2 = rates.year2 != null ? `<span class="badge badge-neutral">2Y ${esc(rates.year2)}%</span>` : "";
  const preview = items.slice(0, 2);

  return (
    `<details class="card home-macro-strip">` +
    `<summary>` +
    `<span class="macro-summary-title"><strong>Macro &amp; geopolitical context</strong> ` +
    `<span class="badge badge-neutral">${items.length} headline${items.length === 1 ? "" : "s"}</span>` +
    `${y2}${y10}${stalenessBadge(macroNews.fetched_at, macroNews.stale, esc, macroNews.provider || "")}</span>` +
    `<span class="macro-summary-actions">Show all</span>` +
    `</summary>` +
    `${preview.length
      ? `<div class="home-macro-preview">${preview
          .map((item) => {
            const href = safeExternalUrl(item.url);
            const ts = formatNewsTimestamp(item.published_at, item.published);
            return (
              `<div class="home-macro-preview-row">` +
              `<span class="home-macro-preview-main"><span class="badge badge-neutral">${esc(item.topic || "macro")}</span> ` +
              `${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)}</a>` : esc(item.title)}</span>` +
              `<small class="news-date-nowrap" title="${esc(ts.full)}">${esc(ts.label)}</small>` +
              `</div>`
            );
          })
          .join("")}<div><button type="button" class="link-btn" data-view="news">All news &amp; filters →</button></div></div>`
      : ""}` +
    `<div class="macro-strip-body">` +
    `<div class="macro-toolbar">` +
    `<span class="help" title="${esc(macroNews.error || "")}">` +
    `${macroNews.error ? "Some sources didn’t respond. Showing saved headlines." : "Click a headline to open the article or expand context below."}` +
    `</span>` +
    `<div class="button-row">` +
    `<button type="button" class="pill-btn" data-view="news">Filter &amp; sort all news →</button>` +
    `${button("Refresh market & policy", "refresh-macro-news", 'title="Fetch latest Federal Reserve, Treasury, and global macro headlines"')}` +
    `${button("Ask agent about macro", "ask-macro-news")}` +
    `</div></div>` +
    `${items.length
      ? `<ul class="news-feed-list">${items
          .slice(0, 6)
          .map((item) => {
            const href = safeExternalUrl(item.url);
            const ts = formatNewsTimestamp(item.published_at, item.published);
            const ariaAsk = `Ask agent about: ${item.title}`;
            return (
              `<li class="news-feed-item">` +
              `<div class="news-feed-main">` +
              `<div class="news-feed-meta"><span class="badge badge-neutral">${esc(item.topic || "macro")}</span> ` +
              `<small class="news-date-nowrap" title="${esc(ts.full)}">${esc(item.source || "News")} · ${esc(ts.label)}</small></div>` +
              `<div class="news-feed-title">${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)} ↗</a>` : esc(item.title)}</div>` +
              `</div>` +
              `<div class="news-feed-actions news-row-ask"><button type="button" class="pill-btn" aria-label="${esc(ariaAsk)}" data-action="ask-macro-item" data-article-id="${esc(item.article_id || "")}" data-title="${esc(item.title)}" data-topic="${esc(item.topic || "macro")}" data-source="${esc(item.source || "")}" data-date="${esc(item.published || "")}" data-url="${esc(href)}">Ask agent</button></div>` +
              `</li>`
            );
          })
          .join("")}</ul>`
      : `<p class="help">No market or policy headlines fetched yet. Click <strong>Refresh market &amp; policy</strong> to pull Fed/Treasury and global headlines.</p>`}` +
    `</div></details>`
  );
}

export function renderBriefMarketSummary({ ticker, newsData = {}, fundData = {}, esc }) {
  const items = Array.isArray(newsData.items) ? newsData.items : [];
  const metrics = fundData.metrics || {};
  const parts = [];
  if (items.length) {
    const latestDate = items[0]?.published ? formatHumanDate(items[0].published) : "";
    const latestLabel = latestDate ? (latestDate === "Today" || latestDate === "Yesterday" ? latestDate.toLowerCase() : latestDate) : "";
    parts.push(`${items.length} headline${items.length === 1 ? "" : "s"}${latestLabel ? ` · latest ${latestLabel}` : ""}`);
  } else {
    parts.push("No cached headlines");
  }
  const rev = metrics.revenue_latest;
  if (rev && rev.value != null) {
    const revYoy = metrics.revenue_yoy_pct;
    const yoyTxt = revYoy && revYoy.value != null ? ` (${formatMetricValue("revenue_yoy_pct", revYoy)} YoY)` : "";
    parts.push(`Revenue ${formatMetricValue("revenue_latest", rev)}${yoyTxt}`);
  }
  if (metrics.pe_ttm && metrics.pe_ttm.value != null) {
    parts.push(`P/E ${formatMetricValue("pe_ttm", metrics.pe_ttm)}`);
  }
  return (
    `<div class="brief-market-summary" role="region" aria-label="Latest market snapshot">` +
    `<span class="brief-market-summary-copy">${esc(parts.join(" · "))}</span>` +
    `<button type="button" class="link-btn" data-tab="market">Market tab for ${esc(ticker)} →</button>` +
    `</div>`
  );
}

// ---- Key numbers: calm charts built from plain HTML (no chart library) ----

function shortMonth(iso) {
  const dt = new Date(`${String(iso || "").slice(0, 10)}T12:00:00`);
  if (Number.isNaN(dt.getTime())) return "";
  return `${dt.toLocaleDateString(undefined, { month: "short" })} ’${String(dt.getFullYear()).slice(2)}`;
}

function yoyLine(yoy) {
  const v = Number(yoy?.value);
  if (!Number.isFinite(v)) return "";
  const pct = trimNumber(Math.abs(v), Math.abs(v) >= 10 ? 0 : 1);
  const cls = v > 0 ? "is-up" : v < 0 ? "is-down" : "";
  return `<div class="kn-yoy ${cls}">${v > 0 ? "+" : v < 0 ? "−" : ""}${pct}% vs same quarter last year</div>`;
}

// Index of the bar a year before the latest one, so the eye can check the YoY figure.
function yearAgoIndex(history) {
  const last = history[history.length - 1];
  if (!last?.period_end) return -1;
  const lastDt = new Date(last.period_end);
  return history.findIndex((h) => {
    if (!h.period_end) return false;
    const days = (lastDt - new Date(h.period_end)) / 86400000;
    return days >= 340 && days <= 390;
  });
}

// Hover/focus card attributes for any chart mark. The card itself is drawn by installKnTooltip().
function tipAttrs({ title, value = "", lines = [] }, esc) {
  const kept = lines.filter(Boolean);
  return (
    ` tabindex="0" data-kn-tip="${esc(title)}" data-kn-tip-value="${esc(value)}" data-kn-tip-lines="${esc(kept.join("\n"))}"` +
    ` aria-label="${esc([title, value, ...kept].filter(Boolean).join(". "))}"`
  );
}

// "Up 4.2% from the previous quarter", or the earlier figure itself when a % change would mislead
// (the earlier value was zero or a loss).
function changeLine(now, before, fromText, fmt) {
  if (before == null || !Number.isFinite(before) || !Number.isFinite(now)) return "";
  if (before > 0 && now >= 0) {
    const pct = ((now - before) / before) * 100;
    if (Math.abs(pct) < 0.05) return `Unchanged ${fromText}`;
    return `${pct > 0 ? "Up" : "Down"} ${trimNumber(Math.abs(pct), Math.abs(pct) >= 10 ? 0 : 1)}% ${fromText}`;
  }
  return `${fromText.replace(/^from the /, "The ").replace(/^./, (c) => c.toUpperCase())} was ${fmt(before)}`;
}

function quarterTip(key, m, history, i, yearAgo, esc) {
  const h = history[i];
  if (h.value == null) {
    return tipAttrs(
      {
        title: "No figure for this quarter",
        lines: [
          key === "diluted_eps_latest"
            ? "Companies don’t report fourth-quarter EPS on its own, and it can’t be worked out from the yearly figure."
            : "The company didn’t report this figure for this quarter.",
        ],
      },
      esc,
    );
  }
  const fmt = (v) => formatMetricValue(key, { ...m, value: v });
  const now = Number(h.value);
  const prev = i > 0 && history[i - 1].value != null ? Number(history[i - 1].value) : null;
  const own = h.period_end ? new Date(h.period_end) : null;
  const ago = own
    ? history.find((x) => {
        if (!x.period_end || x.value == null) return false;
        const days = (own - new Date(x.period_end)) / 86400000;
        return days >= 340 && days <= 390;
      })
    : null;
  const tag = i === history.length - 1 ? "Latest quarter" : i === yearAgo ? "Same quarter last year: compare it with the blue bar" : "";
  return tipAttrs(
    {
      title: `Quarter ended ${formatHumanDate(h.period_end)}`,
      value: fmt(now),
      lines: [
        tag,
        changeLine(now, prev, "from the previous quarter", fmt),
        changeLine(now, ago ? Number(ago.value) : null, "from the same quarter a year earlier", fmt),
        now < 0 ? "A loss for this quarter" : "",
        h.derived_q4 ? "Worked out as the full-year figure minus the first nine months" : "",
      ],
    },
    esc,
  );
}

function quarterBars(key, m, esc) {
  const history = Array.isArray(m.history) ? m.history : [];
  const values = history.map((h) => (h.value == null ? null : Number(h.value)));
  if (values.filter((v) => v != null).length < 2) return "";
  const top = Math.max(0, ...values.filter((v) => v != null));
  const bottom = Math.min(0, ...values.filter((v) => v != null));
  const range = top - bottom || 1;
  const zero = (top / range) * 100; // distance of the zero line from the top, in %
  const yearAgo = yearAgoIndex(history);
  const bars = history
    .map((h, i) => {
      const tip = quarterTip(key, m, history, i, yearAgo, esc);
      if (h.value == null) return `<span class="kn-bar-slot is-gap"${tip}></span>`;
      const v = Number(h.value);
      const size = Math.max((Math.abs(v) / range) * 100, 2);
      const cls = i === history.length - 1 ? "is-latest" : i === yearAgo ? "is-year-ago" : "";
      const pos = v >= 0 ? `bottom:${100 - zero}%;height:${size}%` : `top:${zero}%;height:${size}%`;
      return `<span class="kn-bar-slot"${tip}><span class="kn-bar ${cls}${v < 0 ? " is-negative" : ""}" style="${pos}"></span></span>`;
    })
    .join("");
  const first = history.find((h) => h.period_end);
  const last = history[history.length - 1];
  const zeroLine = bottom < 0 ? `<span class="kn-zero" style="top:${zero}%"></span>` : "";
  return (
    `<div class="kn-bars" role="img" aria-label="${esc(`Last ${history.length} quarters, latest ${formatMetricValue(key, m)}`)}">${zeroLine}${bars}</div>` +
    `<div class="kn-axis"><span>${esc(shortMonth(first?.period_end))}</span><span>${esc(shortMonth(last?.period_end))}</span></div>`
  );
}

// Year-on-year change from the bar history, for numbers the backend doesn't compute it for.
function yoyFromHistory(m) {
  const history = Array.isArray(m.history) ? m.history : [];
  const idx = yearAgoIndex(history);
  if (idx < 0) return null;
  const now = Number(history[history.length - 1].value);
  const before = Number(history[idx].value);
  if (!Number.isFinite(now) || !Number.isFinite(before) || before === 0) return null;
  return { value: ((now - before) / Math.abs(before)) * 100, unit: "%" };
}

function growthTile(key, label, m, yoyMetric, ticker, esc) {
  const yoy = yoyMetric && yoyMetric.value != null ? yoyMetric : yoyFromHistory(m);
  const flag = m.derived_q4 ? "Q4 worked out from the annual report" : m.stale_quarter ? "Latest quarter not yet available" : "";
  return (
    `<div class="kn-tile">` +
    `<div class="kn-label"><span>${esc(label)}</span>` +
    `${metricInfoButton(key, label, { ticker, value: formatMetricValue(key, m), detail: metricPeriodText(key, m), yoy: yoy && yoy.value != null ? formatMetricValue(`${key}_yoy`, yoy) : "", reading: metricReading(key, m, ticker) }, esc)}</div>` +
    `<div class="kn-value">${esc(formatMetricValue(key, m))}</div>` +
    `${yoyLine(yoy)}` +
    `${quarterBars(key, m, esc)}` +
    `${flag ? `<div class="kn-note">${esc(flag)}</div>` : ""}` +
    `</div>`
  );
}

function salesDollar(metrics, ticker, esc) {
  const gross = Number(metrics.gross_margin_pct?.value);
  const op = Number(metrics.operating_margin_pct?.value);
  if (!Number.isFinite(gross) || !Number.isFinite(op) || op < 0 || op > gross || gross > 100) return "";
  const cents = (p) => `${Math.round(p)}¢`;
  const parts = [
    ["kn-seg-cost", "Making the product", 100 - gross, [
      "What it costs to make or deliver what was sold",
      `Gross margin ${trimNumber(gross, 1)}%: the ${cents(gross)} left over after this`,
    ]],
    ["kn-seg-run", "Running the business", gross - op, [
      "Research, sales, marketing and admin",
      "Spent whether or not a given sale happens",
    ]],
    ["kn-seg-profit", "Operating profit", op, [
      `Operating margin ${trimNumber(op, 1)}%`,
      "Kept from each $1 before interest and taxes",
    ]],
  ];
  const src = metrics.gross_margin_pct?.source === "fmp" ? "Financial Modeling Prep" : "Finnhub";
  return (
    `<div class="kn-section">` +
    `<div class="kn-section-head"><span>Where each $1 of sales goes · last 12 months</span>` +
    `${metricInfoButton("sales_dollar", "where each dollar of sales goes", { ticker, value: `${cents(op)} profit per $1`, detail: `Last 12 months, from ${src}. Gross margin ${trimNumber(gross, 1)}%, operating margin ${trimNumber(op, 1)}%.` }, esc)}</div>` +
    `<div class="kn-panel">` +
    `<div class="kn-seg" role="group" aria-label="Where each $1 of sales goes">` +
    parts.map(([cls, l, p, lines]) => (p > 0 ? `<span class="${cls}" style="flex-grow:${p}"${tipAttrs({ title: l, value: `${cents(p)} of each $1`, lines }, esc)}></span>` : "")).join("") +
    `</div>` +
    `<div class="kn-legend">${parts.map(([cls, l, p]) => `<span><i class="kn-sw ${cls}"></i>${esc(l)} <strong>${cents(p)}</strong></span>`).join("")}</div>` +
    `</div></div>`
  );
}

function strength(metrics, ticker, esc) {
  const cash = metrics.cash_latest;
  const debt = metrics.total_debt_latest;
  const net = metrics.net_cash_latest;
  if (!cash || cash.value == null) return "";
  const rows = [["Cash", cash, "kn-fill-cash"], ...(debt && debt.value != null ? [["Debt", debt, "kn-fill-debt"]] : [])];
  const top = Math.max(...rows.map(([, m]) => Math.abs(Number(m.value)))) || 1;
  const asOf = `As of ${formatHumanDate(cash.period_end)}`;
  const c = Math.abs(Number(cash.value));
  const d = debt && debt.value != null ? Math.abs(Number(debt.value)) : null;
  const ratio = (a, b) => `${trimNumber(a / b, a / b >= 10 ? 0 : 1)}×`;
  const rowTip = (l) => {
    if (l === "Cash") {
      return [
        asOf,
        "Cash and short-term investments the company can use quickly",
        d ? (c >= d ? `${ratio(c, d)} its debt` : `Covers ${trimNumber((c / d) * 100, 0)}% of its debt`) : "",
      ];
    }
    return [
      asOf,
      "Money borrowed that must be paid back, short- and long-term",
      d && c ? (d >= c ? `${ratio(d, c)} its cash` : `Cash could pay it off ${ratio(c, d)} over`) : "",
    ];
  };
  const infoKey = net && net.value != null ? "net_cash_latest" : "cash_latest";
  const infoM = net && net.value != null ? net : cash;
  return (
    `<div class="kn-section">` +
    `<div class="kn-section-head"><span>Financial strength · ${esc(formatHumanDate(cash.period_end))}</span>` +
    `${metricInfoButton(infoKey, infoKey === "net_cash_latest" ? "net cash" : "cash", { ticker, value: formatMetricValue(infoKey, infoM), detail: metricPeriodText(infoKey, infoM), reading: metricReading(infoKey, infoM, ticker) }, esc)}</div>` +
    `<div class="kn-panel">` +
    `<div class="kn-hbars">${rows
      .map(([l, m, cls]) => {
        const shown = formatMetricValue(l === "Cash" ? "cash_latest" : "total_debt_latest", m);
        return `<span>${l}</span><span class="kn-htrack"${tipAttrs({ title: l, value: shown, lines: rowTip(l) }, esc)}><span class="${cls}" style="width:${Math.max((Math.abs(Number(m.value)) / top) * 100, 2)}%"></span></span><strong>${esc(shown)}</strong>`;
      })
      .join("")}</div>` +
    `${net && net.value != null ? `<div class="kn-caption">Net cash <strong>${esc(formatMetricValue("net_cash_latest", net))}</strong> · ${Number(net.value) >= 0 ? "more cash than debt" : "more debt than cash"}</div>` : ""}` +
    `</div></div>`
  );
}

// A plain-words reading under each valuation number, so "16.2×" says what it means without opening the (i).
function statGloss(key, m) {
  const v = Number(m?.value);
  if (!Number.isFinite(v)) return "";
  const dollars = (x) => (x >= 10 ? `$${Math.round(x)}` : `$${x.toFixed(1)}`);
  const cents = (pct) => `${Math.round(pct)}¢`;
  const times = (x) => `${(Math.round(x * 10) / 10).toString()}×`;
  if (key === "pe_ttm") return v > 0 ? `${dollars(v)} per $1 of yearly profit` : "No profit in the last year";
  if (key === "ps_ttm") return `${dollars(v)} per $1 of yearly sales`;
  if (key === "pb") return `${times(v)} what it owns, minus what it owes`;
  if (key === "roe_pct") return v >= 0 ? `${cents(v)} profit per $1 of owners’ money` : "Losing money on owners’ money";
  if (key === "market_cap_m") return "What all its shares are worth";
  if (key === "beta") return v > 1.05 ? `Swings ${times(v)} as much as the market` : v < 0.95 ? "Swings less than the market" : "Moves about with the market";
  if (key === "gross_margin_pct") return `Keeps ${cents(v)} of each $1 of sales after making the product`;
  if (key === "operating_margin_pct") return `Keeps ${cents(v)} of each $1 of sales after running costs`;
  return "";
}

function statCell(key, label, m, ticker, esc) {
  const gloss = statGloss(key, m);
  return (
    `<div class="kn-stat" title="${esc(metricTooltip(m))}">` +
    `<dt>${esc(label)}${metricInfoButton(key, label, { ticker, value: formatMetricValue(key, m), detail: metricPeriodText(key, m), reading: metricReading(key, m, ticker) }, esc)}</dt>` +
    `<dd><strong>${esc(formatMetricValue(key, m))}</strong>${gloss ? `<small>${esc(gloss)}</small>` : ""}</dd>` +
    `</div>`
  );
}

function smallTile(key, label, m, ticker, esc) {
  return (
    `<div class="kn-tile kn-tile-small" title="${esc(metricTooltip(m))}">` +
    `<div class="kn-label"><span>${esc(label)}</span>` +
    `${metricInfoButton(key, label, { ticker, value: formatMetricValue(key, m), detail: metricPeriodText(key, m), reading: metricReading(key, m, ticker) }, esc)}</div>` +
    `<div class="kn-value">${esc(formatMetricValue(key, m))}</div>` +
    `</div>`
  );
}

const GROWTH_KEYS = [
  ["revenue_latest", "Revenue", "revenue_yoy_pct"],
  ["net_income_latest", "Net income", null],
  ["diluted_eps_latest", "Diluted EPS", "eps_yoy_pct"],
];
const VALUATION_KEYS = [
  ["pe_ttm", "P/E"],
  ["ps_ttm", "Price / sales"],
  ["pb", "Price / book"],
  ["roe_pct", "ROE"],
  ["market_cap_m", "Market cap"],
  ["beta", "Beta"],
];

function sourceFreshnessBadges(fundData, esc) {
  const sources = fundData?.sources && typeof fundData.sources === "object" ? fundData.sources : {};
  const badges = [];
  const sec = sources.sec_xbrl;
  if (sec && typeof sec === "object") {
    if (sec.status === "error") {
      badges.push(`<span class="badge badge-warn stale-badge" title="${esc(sec.error || "SEC request failed")}">SEC unavailable</span>`);
    } else if (sec.fetched_at) {
      const t = formatLocalTimestamp(sec.fetched_at);
      badges.push(`<span class="badge badge-ok stale-badge" title="${esc(t.full)}">SEC filings ${esc(t.short)}</span>`);
    }
  }
  for (const [key, label] of [["finnhub", "Finnhub"], ["fmp", "FMP"]]) {
    const info = sources[key];
    if (!info || typeof info !== "object") continue;
    if (info.status === "rate_limited") {
      badges.push(`<span class="badge badge-warn stale-badge" title="${esc(info.error || "Rate limited")}">${esc(label)} rate-limited</span>`);
    } else if (info.status === "unavailable_on_plan") {
      badges.push(`<span class="badge badge-neutral stale-badge" title="${esc(info.note || "Unavailable on current plan")}">${esc(label)} plan limit</span>`);
    } else if (info.status === "error") {
      badges.push(`<span class="badge badge-warn stale-badge" title="${esc(info.error || "Provider failed")}">${esc(label)} unavailable</span>`);
    } else if (info.fetched_at) {
      const t = formatLocalTimestamp(info.fetched_at);
      badges.push(`<span class="badge badge-ok stale-badge" title="${esc(t.full)}">Ratios (${esc(label)}) ${esc(t.short)}</span>`);
    }
  }
  if (badges.length) return badges.join(" ");
  return stalenessBadge(fundData?.fetched_at, fundData?.stale, esc);
}

export function renderKeyNumbersCard({ ticker, fundData, price, esc, button }) {
  if (fundData == null) return metricsCardSkeleton({ heading: "Key numbers", statusText: "Loading saved numbers…" });
  const metrics = fundData.metrics || {};
  const has = (k) => metrics[k] && metrics[k].value != null;
  const growth = GROWTH_KEYS.filter(([k]) => has(k));
  const ref = growth.map(([k]) => metrics[k]).find((m) => m.source === "sec_xbrl");
  const secUrl = safeExternalUrl(fundData.sec_latest_url || "");
  const secCaption = ref
    ? `From the ${ref.form || "filing"} for the period ended ${formatHumanDate(ref.period_end)}`
    : "";
  const marginsAsChart = salesDollar(metrics, ticker, esc);
  const valuation = [
    ...VALUATION_KEYS,
    ...(marginsAsChart ? [] : [["gross_margin_pct", "Gross margin"], ["operating_margin_pct", "Operating margin"]]),
  ].filter(([k]) => has(k));
  const valRef = valuation.map(([k]) => metrics[k])[0];
  const valSource = valRef?.source === "fmp" ? "Financial Modeling Prep" : "Finnhub";
  const anyBars = growth.some(([k]) => (metrics[k].history || []).filter((h) => h.value != null).length >= 2);
  const strengthHtml = strength(metrics, ticker, esc);
  // The 52-week range now sits in the quote strip at the top of the page, with today's range beside it.
  const rangeHtml = "";
  const middleCount = Number(Boolean(strengthHtml)) + Number(Boolean(rangeHtml));
  const growthSection = growth.length
    ? `<div class="kn-section">` +
      `<div class="kn-section-head"><span>Growth${anyBars ? " · last 8 quarters" : ""}</span>` +
      `${secCaption ? (secUrl ? `<a href="${esc(secUrl)}" target="_blank" rel="noopener">${esc(secCaption)} ↗</a>` : `<span>${esc(secCaption)}</span>`) : ""}</div>` +
      `<div class="kn-grid kn-grid-3${growth.length < 3 ? " is-sparse" : ""}">${growth.map(([k, l, y]) => growthTile(k, l, metrics[k], y ? metrics[y] : null, ticker, esc)).join("")}</div>` +
      `${anyBars ? `<div class="kn-legend"><span><i class="kn-sw kn-seg-profit"></i>Latest quarter</span><span><i class="kn-sw kn-year-ago"></i>Same quarter last year</span></div>` : ""}` +
      `</div>`
    : "";
  const valuationSection = valuation.length
    ? `<div class="kn-section"><div class="kn-section-head"><span>Valuation and returns · ${esc(valSource)}</span></div>` +
      `<dl class="kn-stats">${valuation.map(([k, l]) => statCell(k, l, metrics[k], ticker, esc)).join("")}</dl></div>`
    : "";
  const shareGrowthAndValuation = Boolean(growth.length && growth.length <= 2 && !anyBars && valuation.length && valuation.length <= 4);

  const body = [
    shareGrowthAndValuation
      ? `<div class="kn-grid kn-grid-2 kn-compact-pair">${growthSection}${valuationSection}</div>`
      : growthSection,
    marginsAsChart,
    middleCount ? `<div class="kn-grid kn-grid-2${middleCount === 1 ? " is-single" : ""}">${strengthHtml}${rangeHtml}</div>` : "",
    shareGrowthAndValuation ? "" : valuationSection,
  ].join("");

  const empty = !growth.length && !valuation.length && !has("cash_latest") && !has("week52_low");
  return (
    `<section class="card market-card market-fund-card">` +
    `<div class="card-header"><div><h3>Key numbers</h3>` +
    `<p class="help key-freshness-row">${sourceFreshnessBadges(fundData, esc)}</p></div>` +
    `<div class="button-row">` +
    `${button("Ask agent", "ask-fundamentals", `data-symbol="${esc(ticker)}" aria-label="${esc(`Ask agent about ${ticker} key numbers`)}"`)}` +
    `</div></div>` +
    `${fundData.error ? `<p class="help" title="${esc(fundData.error)}">Some sources didn’t respond. Showing saved figures.</p>` : ""}` +
    (empty
      ? `<p class="help">No company figures saved for ${esc(ticker)} yet. Click <strong>Refresh ${esc(ticker)}</strong> after adding your SEC contact or a data provider key.</p>`
      : body) +
    `</section>`
  );
}

export function renderTickerNewsCard({ ticker, newsData = {}, esc }) {
  if (newsData == null) return listCardSkeleton({ heading: "Latest news", statusText: "Loading saved news…", rows: 3, cls: "market-card market-news-card" });
  const items = Array.isArray(newsData.items) ? newsData.items : [];
  return (
    `<section class="card market-card market-news-card">` +
    `<div class="card-header"><div><h3>Latest news</h3>` +
    `<p class="help">${stalenessBadge(newsData.fetched_at, newsData.stale, esc, newsData.provider || "")}</p></div>` +
    `</div>` +
    `${newsData.error ? `<p class="help" title="${esc(newsData.error)}">Some sources didn’t respond. Showing saved headlines.</p>` : ""}` +
    `${items.length
      ? `<ul class="news-feed-list" id="tickerMarketNewsList">${items
          .map((item) => renderNewsCardRow(item, { esc, contextTicker: ticker, includeDirect: true }))
          .join("")}</ul>` +
        `${newsData.has_more ? `<div class="news-load-more-wrap"><button type="button" class="pill-btn" id="tickerNewsLoadMore" data-cursor="${esc(newsData.next_cursor || "")}">Show more (${Math.max(0, Number(newsData.total_matching || 0) - items.length)} remaining)</button></div>` : ""}`
      : `<p class="help">No dated headlines cached yet. Use <strong>Refresh ${esc(ticker)}</strong> at the top to fetch recent stories.</p>`}` +
    `</section>`
  );
}

export function renderTickerMarketPanel({ ticker, newsData = {}, fundData = {}, price = null, quote = null, money = null, esc, button }) {
  const index = ticker.startsWith("^");
  const fundCard = index ? "" : renderKeyNumbersCard({ ticker, fundData, price, esc, button });
  const newsCard = renderTickerNewsCard({ ticker, newsData, esc });

  // Filled by following-ui.js (ticker-activity.js) once the page is on screen.
  const activityCard = index ? "" : `<section class="card market-card ticker-activity" data-ticker-activity="${esc(ticker)}" aria-label="${esc(`Insiders, funds and Congress trading ${ticker}`)}"></section>`;
  // Filled by price-performance.js once prices load.
  const priceCard = pricePerformanceSlot(ticker, esc);
  const stripCard = money ? quoteStripCard({ ticker, quote, esc, money }) : "";
  return `${stripCard}${priceCard}<div class="market-grid">${fundCard}${newsCard}</div>${activityCard}`;
}

// One shared hover/focus card for every chart mark carrying data-kn-tip (Key numbers card).
// Built with textContent only, anchored to the visible mark (bar, segment, dot) rather than its hit area.
function installKnTooltip() {
  if (typeof document === "undefined" || window.__knTooltip) return;
  window.__knTooltip = true;
  let card = null;
  let current = null;
  const ensure = () => {
    if (card) return card;
    card = document.createElement("div");
    card.className = "kn-tooltip";
    card.setAttribute("role", "tooltip");
    card.hidden = true;
    document.body.appendChild(card);
    return card;
  };
  const hide = () => {
    current = null;
    if (card) card.hidden = true;
  };
  const show = (el) => {
    if (el === current) return;
    current = el;
    const box = ensure();
    box.replaceChildren();
    const add = (cls, text) => {
      if (!text) return;
      const row = document.createElement("div");
      row.className = cls;
      row.textContent = text;
      box.appendChild(row);
    };
    add("kn-tooltip-title", el.dataset.knTip);
    add("kn-tooltip-value", el.dataset.knTipValue);
    (el.dataset.knTipLines || "").split("\n").forEach((line) => add("kn-tooltip-line", line));
    box.hidden = false;
    const anchor = el.querySelector(".kn-bar, .kn-range-dot") || el;
    const r = anchor.getBoundingClientRect();
    const b = box.getBoundingClientRect();
    const gap = 8;
    let left = r.left + r.width / 2 - b.width / 2;
    left = Math.min(Math.max(left, 8), window.innerWidth - b.width - 8);
    let top = r.top - b.height - gap;
    if (top < 8) top = r.bottom + gap;
    box.style.left = `${Math.round(left)}px`;
    box.style.top = `${Math.round(top)}px`;
  };
  document.addEventListener("pointerover", (e) => {
    const el = e.target.closest?.("[data-kn-tip]");
    if (el) show(el);
    else if (current) hide();
  });
  document.addEventListener("pointerout", (e) => {
    if (!e.relatedTarget) hide();
  });
  document.addEventListener("focusin", (e) => {
    const el = e.target.closest?.("[data-kn-tip]");
    if (el) show(el);
  });
  document.addEventListener("focusout", (e) => {
    if (e.target.closest?.("[data-kn-tip]")) hide();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") hide();
  });
  window.addEventListener("scroll", hide, true);
  window.addEventListener("resize", hide);
}

installKnTooltip();
