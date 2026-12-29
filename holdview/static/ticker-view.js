import { mountPricePerformance } from "./price-performance.js";
import { listCardSkeleton } from "./skeletons.js";
import { priceExpectationsCard } from "./price-expectations.js";
import { holdingFiles } from "./holding-files.js";
import { freshnessNotice } from "./file-freshness.js";
import { bindBriefChange, briefChangeCard } from "./brief-change-ui.js";
import { reviewView } from "./review-ui.js";
import { evidencePanel } from "./evidence-ui.js";
import { briefReader, bindBriefReader, refreshBriefLive } from "./brief-reader.js";
import { rememberBriefPosition } from "./brief-position.js";
import { latestCaptureFigures } from "./brief-stances.js";
import { whoElseSlot } from "./who-else.js";
import { optionCards, bindOptionCards } from "./option-cards.js";
import { registerPassageReader } from "./passage-actions.js";
import { bindSearchPassages } from "./search-passage.js";
import {
  renderBriefMarketSummary,
  renderKeyNumbersCard,
  renderNewsCardRow,
  renderSkeletonCard,
  renderTickerMarketPanel,
  renderTickerNewsCard,
  wireNewsCardActions,
} from "./market-panels.js";
export function setupTickerView({
  state,
  $,
  esc,
  money,
  button,
  api,
  toast,
  showError,
  modal,
  markdown,
  journalCard,
  washView,
  focusLabel,
  renderChart,
  loadPublicClaims,
  onApplyOption,
  onDiscussOptions,
  onJobDone,
}) {
  function watchActiveJob(activeJob) {
    clearTimeout(state._tickerJobTimer);
    if (!activeJob) return;
    const { id, kind, ticker } = activeJob;
    state._tickerJobTimer = setTimeout(async () => {
      if (state.view !== "ticker" || state.ticker !== ticker || state.tab !== kind) return;
      try {
        const latest = await api("/api/job?id=" + encodeURIComponent(id));
        if (state.view !== "ticker" || state.ticker !== ticker || state.tab !== kind) return;
        const idx = (state.data.jobs || []).findIndex((j) => j.id === id);
        const wasActive = idx >= 0 && ["queued", "running"].includes(state.data.jobs[idx].status);
        if (idx >= 0) state.data.jobs[idx] = latest;
        if (!["queued", "running"].includes(latest.status)) {
          if (wasActive) await onJobDone?.(latest);
          return;
        }
      } catch {}
      watchActiveJob(activeJob);
    }, 1500);
  }
  function runningBanner(job, label, summary) {
    if (!job) return "";
    const isPanel = job.depth === "panel";
    const modeNote = isPanel
      ? `Multi-agent pass (${["bull", "bear", "risk"].map((r) => job.agent_calls?.[r]?.agent || "").filter(Boolean).join(", ") || "panel"})`
      : `Single agent (${job.agent || "agent"})`;
    return (
      `<div class="callout running-research-banner" role="status" aria-live="polite">` +
      `<div class="running-research-copy"><strong class="progress-pulse"><span class="shimmer-text">${esc(label)}</span></strong>` +
      `<p class="help">${esc(summary || `${modeNote} · Live progress is streaming in the agent panel. This view updates automatically when finished.`)}</p></div>` +
      `<div class="button-row">${button("View progress", "show-job", `data-id="${esc(job.id)}"`)}${button("Stop run", "stop-job", `data-id="${esc(job.id)}"`)}</div>` +
      `</div>`
    );
  }
  async function loadTickerTab() {
    const target = $("#tickerContent");
    if (!target) return;
    const activeJob = (state.data.jobs || []).find(
      (j) => j.kind === state.tab && j.ticker === state.ticker && ["queued", "running"].includes(j.status),
    );
    watchActiveJob(activeJob);
    if (state.tab === "review") {
      let review = state.data.reviews.find(
        (r) =>
          r.kind === "review" &&
          r.ticker === state.ticker &&
          (!state.reviewPath || r.path === state.reviewPath),
      );
      if (review && review.body == null && !activeJob) {
        const curTicker = state.ticker;
        const targetPath = review.path;
        target.innerHTML = renderSkeletonCard({ title: `Saved ${esc(curTicker)} review`, rows: 5 });
        try {
          const loaded = await api(`/api/state/section?name=review_body&path=${encodeURIComponent(targetPath)}`);
          if (!target.isConnected || state.view !== "ticker" || state.ticker !== curTicker || state.tab !== "review") return;
          review.body = loaded.body || "";
        } catch {
          review.body = review.body || "";
        }
      }
      target.innerHTML =
        runningBanner(activeJob, `Running ${state.ticker} review…`) +
        freshnessNotice(
          state.data.files.find((f) => f.path === review?.path),
          { esc, button },
        ) +
        reviewView({
          review,
          activeJob,
          sources: state.data.web_sources,
          evidence: evidencePanel({ data: state.data, esc, button, money, ticker: state.ticker }),
          decisionSaved: state.lastDecisionTicker === state.ticker,
          ticker: state.ticker,
          markdown,
          esc,
          button,
          money,
        });
      if (review?.body) {
        registerPassageReader(target.querySelector(".review-view"), {
          path: review.path, ticker: review.ticker, label: `${review.ticker} review`, body: review.body,
        });
      }
      if (review?.options?.length) {
        bindOptionCards(target, {
          options: review.options,
          esc,
          onApplyOption: (opt) => onApplyOption?.(state.ticker, opt, review.path),
          onDiscussOptions: (opts) => onDiscussOptions?.(state.ticker, opts, { path: review.path, evidence: review.evidence, jobId: review.job_id }),
        });
      }
      const past = state.data.journal.filter((j) => j.ticker === state.ticker);
      if (past.length)
        target.innerHTML += `<div class="card"><h2>Past decisions and what happened</h2>${past.map(journalCard).join("")}</div>`;
    } else if (state.tab === "brief") {
      const path = `briefs/${state.ticker}.md`;
      const search = state.briefSearch?.path === path ? state.briefSearch : null;
      const f = state.data.files.find((f) => f.path === path) || (search && { path });
      const latestReview = state.data.reviews.find((r) => r.kind === "review" && r.ticker === state.ticker);
      const docCoverage = evidencePanel({ data: state.data, esc, button, money, ticker: state.ticker });
      const pastDecisions = state.data.journal.filter((j) => j.ticker === state.ticker);
      const unifiedExtras =
        `<div id="briefMarketStrip" style="margin-top:16px"><div class="brief-market-summary" aria-busy="true"><span class="skeleton-line med"></span></div></div><div id="briefExpectations"></div>` +
        // With a brief, the who-else line sits under the brief's own summary instead.
        (f ? "" : whoElseSlot(state, state.ticker, esc, "who-else brief-who-else")) +
        (latestReview
          ? `<div class="triage-row" style="margin-top:16px"><div><strong>Dated review snapshot</strong><small>${esc(latestReview.created?.slice(0, 10) || "")} · Multi-agent review saved separately</small></div><button type="button" class="pill-btn" data-tab="review">Open past review →</button></div>`
          : "") +
        (docCoverage
          ? `<details class="review-document-coverage"><summary>Missing evidence &amp; source coverage for ${esc(state.ticker)}</summary>${docCoverage}</details>`
          : "") +
        (pastDecisions.length
          ? `<details class="card" style="margin-top:14px"><summary>Past decisions &amp; what happened (${pastDecisions.length})</summary>${pastDecisions.map(journalCard).join("")}</details>`
          : "");
      if (f) {
        const data = await api("/api/file?path=" + encodeURIComponent(f.path));
        const pending = state.data.brief_changes?.find((c) => c.path === f.path);
        const change = pending ? await api("/api/brief/change?id=" + encodeURIComponent(pending.id)) : null;
        if (!target.isConnected || state.view !== 'ticker' || state.tab !== "brief" || f.path !== `briefs/${state.ticker}.md`) return;
        const options = data.metadata?.options || [];
        const savedAt = data.metadata?.updated || data.metadata?.created || f.sort_date;
        // The file itself can be newer than the saved catalog shown at startup.
        const staleUnknownDate = f.freshness_label === 'Date unknown' && Number.isFinite(Date.parse(savedAt));
        const cleanMarkdown = String(data.content || "").replace(/```holdview-signal-claims[\s\S]*?(?:```|$)/g, "").trim();
        const previousMatch = search?.revealed && target.querySelector(".search-passage-highlight");
        const restoreFocus = previousMatch && document.activeElement === previousMatch;
        if (previousMatch) rememberBriefPosition();
        target.innerHTML =
          `<div class="card">` +
          `${runningBanner(activeJob, `Updating ${state.ticker} brief…`)}` +
          `${freshnessNotice(staleUnknownDate ? null : f, { esc, button })}` +
          `${briefChangeCard(change, { esc, button })}` +
          `<div class="button-row">` +
          `${button(focusLabel(), "focus")}` +
          `${button("Edit brief", "edit", `data-path="${esc(f.path)}"`)}` +
          `${button("Continue in chat →","chat-artifact",`data-path="${esc(f.path)}"`)}` +
          `${activeJob ? `<button type="button" class="pill-btn" disabled><span class="shimmer-text">Updating brief…</span></button>` : button("Update with agent", "brief", `data-symbol="${state.ticker}"`)}` +
          (data.metadata?.job_id ? button("View agent threads", "show-job", `data-id="${esc(data.metadata.job_id)}"`) : "") +
          `</div>` +
          briefReader({
            html: markdown(cleanMarkdown, search?.passage),
            ticker: state.ticker,
            saved: savedAt,
            evidence: data.metadata?.evidence,
            figures: data.metadata?.source_figures,
            overview: data.metadata?.brief_overview,
            signal: state.data.signals?.[state.ticker],
            capture: latestCaptureFigures(state.data.web_sources, state.ticker),
            briefPrice: data.metadata?.brief_price,
            whoElse: whoElseSlot(state, state.ticker, esc, "who-else brief-who-else"),
            readingKey: state.data.workspace + "::" + f.path,
            version: data.hash,
            afterOverview: optionCards({ options, ticker: state.ticker, esc, money }),
            esc,
          }) +
          `${unifiedExtras}` +
          `</div>`;
        const reader = target.querySelector(".brief-reader");
        const jump = Boolean(search && !search.revealed && reader.querySelector("[data-search-initial]"));
        bindBriefReader(reader, { restoreScroll: !jump });
        bindBriefChange(target);
        registerPassageReader(reader, {
          path: f.path, hash: data.source_hash || data.hash, ticker: state.ticker, label: `${state.ticker} brief`,
        });
        if (search) bindSearchPassages(reader, {
          jump,
          focus: jump || restoreFocus,
          activeMatch: search.version === data.hash ? search.activeMatch : undefined,
          onMatch: (position) => {
            search.revealed = true;
            search.activeMatch = position;
            search.version = data.hash;
          },
        });
        if (!state.data.signals?.[state.ticker] && document.body.dataset.signalsLoading === "1") {
          // Signals arrive after the page; fill in the price-signal row then, without redrawing the brief.
          const ticker = state.ticker, html = markdown(cleanMarkdown);
          const watch = new MutationObserver(() => {
            if (document.body.dataset.signalsLoading === "1") return;
            watch.disconnect();
            const signal = state.data.signals?.[ticker];
            if (signal && target.isConnected && state.ticker === ticker && state.tab === "brief")
              refreshBriefLive(target, { html, saved: savedAt, signal, capture: latestCaptureFigures(state.data.web_sources, ticker), briefPrice: data.metadata?.brief_price, esc });
          });
          watch.observe(document.body, { attributes: true, attributeFilter: ["data-signals-loading"] });
        }
        if (options.length) {
          bindOptionCards(target, {
            options,
            esc,
            onApplyOption: (opt) => onApplyOption?.(state.ticker, opt, f.path),
            onDiscussOptions: (opts) => onDiscussOptions?.(state.ticker, opts, { path: f.path, evidence: data.metadata?.evidence, jobId: data.metadata?.job_id }),
          });
        }
      } else if (activeJob) {
        target.innerHTML =
          `<div class="card">` +
          `${runningBanner(activeJob, `Building your ${state.ticker} brief…`)}` +
          `<h2>Your ${esc(state.ticker)} research note</h2>` +
          `<p>Your selected agent${activeJob.depth === "panel" ? "s are" : " is"} currently reading the frozen sources and drafting this brief in the right panel. There is no need to start another run — this tab will display the finished brief automatically.</p>` +
          `<div class="button-row"><button type="button" class="pill-btn" disabled><span class="shimmer-text">Brief already running…</span></button>${button("View live progress", "show-job", `data-id="${esc(activeJob.id)}"`)}</div>` +
          `${unifiedExtras}` +
          `</div>`;
      } else if (state.data.deferred?.includes('files')) {
        target.innerHTML = listCardSkeleton({ statusText: 'Loading saved brief…', rows: 4, attrs: 'data-files-loading' });
      } else
        target.innerHTML =
          `<div class="card"><h2>Your ` +
          `${esc(state.ticker)}` +
          ` research note</h2><p>A brief is a saved explanation of the business — combining Bull, Bear, and Risk agent perspectives, an at-a-glance bottom-line summary, checkable decision options, and full source-linked notes in one place.</p><p><strong>What happens next:</strong> choose sources and an AI agent in the next window. Click <b>Start brief</b> to research ` +
          `${esc(state.ticker)}` +
          ` and save everything here.</p>` +
          `<div class="button-row">${button("Choose sources & create brief", "brief", `data-symbol="${state.ticker}"`, true)}</div>` +
          `${unifiedExtras}` +
          `</div>`;
      const stripEl = target.querySelector("#briefMarketStrip");
      const curTicker = state.ticker;
      if (stripEl) {
        Promise.all([
          api(`/api/news?ticker=${encodeURIComponent(curTicker)}`).catch(() => ({})),
          api(`/api/fundamentals?ticker=${encodeURIComponent(curTicker)}`).catch(() => ({})),
        ]).then(([newsData, fundData]) => {
          if (!stripEl.isConnected || state.view !== "ticker" || state.ticker !== curTicker || state.tab !== "brief") return;
          stripEl.innerHTML = renderBriefMarketSummary({ ticker: curTicker, newsData, fundData, esc });
          const expectations = target.querySelector("#briefExpectations");
          if (expectations) expectations.innerHTML = priceExpectationsCard(fundData.price_expectations, { esc, button });
        });
      }
    } else if (state.tab === "market") {
      const curTicker = state.ticker;
      const current = () => target.isConnected && state.view === "ticker" && state.ticker === curTicker && state.tab === "market";
      const index = curTicker.startsWith("^");
      const holding = state.data?.portfolio?.holdings?.find((h) => h.ticker === curTicker);
      const price = state.tickerQuotes?.[curTicker]?.price ?? holding?.quote?.price ?? holding?.price ?? null;
      const quote = state.tickerQuotes?.[curTicker] || holding?.quote || null;
      target.innerHTML = renderTickerMarketPanel({ ticker: curTicker, newsData: null, fundData: null, price, quote, money, esc, button });
      const perf = target.querySelector("[data-price-perf]");
      const initialData = curTicker === "^VIX" ? { rows: (state.data.market_outlook?.vix?.points || []).map((p) => ({ date: p.date, close: p.close })) } : null;
      if (perf) mountPricePerformance(perf, { api, ticker: curTicker, holding, esc, initialData });
      wireNewsCardActions(target, { api, esc, modal, showError, toast });
      const loads = [];
      if (!index) loads.push(api(`/api/fundamentals?ticker=${encodeURIComponent(curTicker)}`)
        .catch(() => ({}))
        .then((fundData) => {
          if (!current()) return;
          const card = target.querySelector(".market-fund-card");
          const latestPrice = state.tickerQuotes?.[curTicker]?.price ?? price;
          if (card) card.outerHTML = renderKeyNumbersCard({ ticker: curTicker, fundData, price: latestPrice, esc, button });
        }));
      loads.push(api(`/api/news?ticker=${encodeURIComponent(curTicker)}&limit=10`)
        .catch(() => ({}))
        .then((newsData) => {
          if (!current()) return;
          const card = target.querySelector(".market-news-card");
          if (card) card.outerHTML = renderTickerNewsCard({ ticker: curTicker, newsData, esc });
          let loadedCount = Array.isArray(newsData.items) ? newsData.items.length : 0;
          const moreBtn = target.querySelector("#tickerNewsLoadMore");
          moreBtn?.addEventListener("click", async () => {
            const cursor = moreBtn.dataset.cursor || "";
            if (!cursor) return;
            moreBtn.disabled = true;
            try {
              const next = await api(`/api/news?ticker=${encodeURIComponent(curTicker)}&limit=10&cursor=${encodeURIComponent(cursor)}`);
              if (!target.isConnected || state.view !== "ticker" || state.ticker !== curTicker || state.tab !== "market") return;
              const list = target.querySelector("#tickerMarketNewsList");
              const rows = Array.isArray(next.items) ? next.items : [];
              if (list) {
                if (next.expired) {
                  list.innerHTML = rows.map((item) => renderNewsCardRow(item, { esc, contextTicker: curTicker, includeDirect: true })).join("");
                  loadedCount = rows.length;
                } else if (rows.length) {
                  const seenIds = new Set(
                    Array.from(list.querySelectorAll("[data-article-id]"))
                      .map((el) => el.dataset.articleId)
                      .filter(Boolean),
                  );
                  const deduped = rows.filter((item) => !item.article_id || !seenIds.has(item.article_id));
                  if (deduped.length) {
                    list.insertAdjacentHTML("beforeend", deduped.map((item) => renderNewsCardRow(item, { esc, contextTicker: curTicker, includeDirect: true })).join(""));
                    loadedCount += deduped.length;
                  }
                }
              }
              if (next.has_more && next.next_cursor) {
                moreBtn.dataset.cursor = next.next_cursor;
                const rem = Math.max(0, Number(next.total_matching || 0) - loadedCount);
                moreBtn.textContent = `Show more (${rem} remaining)`;
                moreBtn.disabled = false;
              } else {
                moreBtn.closest(".news-load-more-wrap")?.remove();
              }
            } catch (err) {
              if (showError) showError(err);
              moreBtn.disabled = false;
            }
          });
        }));
      await Promise.allSettled(loads);
    } else if (state.tab === "files") {
      target.innerHTML = holdingFiles({ files: state.data.files, ticker: state.ticker, esc, button, sort: state.filesSort, direction: state.filesDirection });
    } else if (state.tab === "lots") {
      const h = state.data.portfolio.holdings.find((h) => h.ticker === state.ticker);
      target.innerHTML =
        `<div class="card"><h2>Lots & tax · ` +
        `${esc(state.ticker)}` +
        `</h2><p class="help">Long-term starts after more than one year. Dates use the imported` +
        ` acquisition date; adjusted/tacked holding periods must be reflected in your source data.</p>` +
        "".concat(
          h
            ? `<div class="table-wrap"><table><thead><tr><th>Account</th><th>Lot</th><th>Acquired</th><th>Shar` +
                `es</th><th>Basis (total)</th><th>Gain/loss</th><th>Term</th><th>Long-term` +
                ` on</th><th>Reconciled</th></tr></thead><tbody>` +
                "".concat(
                  h.lots
                    .map(
                      (l, index) =>
                        `<tr class="` +
                        "".concat(
                          l.term === "short" && l.days_to_long_term != null && l.days_to_long_term <= 30
                            ? "lot-soon"
                            : "",
                        ) +
                        `"><td>` +
                        "".concat(esc(l.account_label || l.account)) +
                        `</td><td><span title="` +
                        "".concat(esc(l.lot_id)) +
                        `">Lot ` +
                        "".concat(index + 1) +
                        `</span></td><td>` +
                        "".concat(l.acquired) +
                        (l.origin ? `<small class="lot-origin" title="${esc(l.origin_detail || "")}"><b>${esc(l.origin)}</b> · ${esc(l.origin_detail || "")}</small>` : "") +
                        `</td><td>` +
                        "".concat(l.shares) +
                        `</td><td>` +
                        "".concat(money(l.cost_basis, 2)) +
                        `</td><td>` +
                        "".concat(money(l.gain, 2)) +
                        `</td><td>` +
                        `${esc(l.term === "long" ? "Long" : l.term === "short" ? "Short" : l.term || "Unavailable")}` +
                        `</td><td>` +
                        `${
                          l.account_type === "IRA" || /\bIRA\b/i.test(l.account_label || l.account || "")
                            ? "Tax-advantaged (IRA)"
                            : l.long_term_on
                              ? l.long_term_on +
                                (l.term === "short" ? " · in " + l.days_to_long_term + " days" : "")
                              : "Unavailable"
                        }` +
                        `</td><td>` +
                        "".concat(l.reconciled ? "Yes" : "Unavailable / stale") +
                        `</td></tr>`,
                    )
                    .join(""),
                ) +
                `</tbody></table></div>`
            : "<p>No imported position.</p>",
        ) +
        `${h && !h.lots.length ? '<div class="callout">Lot-level tax checks need a lots export.</div>' : ""}` +
        `</div>` +
        `${washView(state.ticker)}`;
    } else if (state.tab === "journal")
      target.innerHTML =
        `<div class="card"><div class="card-header"><h2>Decisions · ` +
        `${esc(state.ticker)}` +
        `</h2></div></div>` +
        (state.data.journal
          .filter((j) => j.ticker === state.ticker)
          .map(journalCard)
          .join("") || '<div class="card"><p>No decisions yet.</p></div>');
    else await renderChart(target);
    if (["brief", "lots"].includes(state.tab)) await loadPublicClaims?.(target, state.ticker);
  }

  return { loadTickerTab };
}
