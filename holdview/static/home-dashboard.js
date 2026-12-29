import { reviewBatchSummary } from "./weekly-ui.js";
import { readableCoverage, reviewQueueSummary, reviewRules } from './review-explanations.js';
import { todayCards } from './today-layout.js';
// Home in three tabs: Today (balances, what changed, what needs you), News (filings, insider trades, macro),
// and To do (files and documents you can add). The top navigation already has a Portfolio page, so balances
// live on Today rather than a second Portfolio tab.
export const HOME_TABS = ["today", "news", "todo"];

export { insiderTradesCard } from "./insider-trades.js";
import { insiderTradesCard } from "./insider-trades.js";
const FIRST_ROWS = 5;
import { filingButtons } from "./filing-reader.js";
import { marketOutlookCard } from "./market-outlook.js";
import { portfolioMoversCard } from "./portfolio-movers.js";
import { accountScopeBar, currentScope } from "./account-scope.js";
import { formatHumanDate, formatNewsTimestamp, renderMacroStrip, safeExternalUrl } from "./market-panels.js";
export function homeDashboard({
  state,
  esc,
  button,
  queueRows,
  snapshot,
  accountCards,
  inbox,
  weekly,
  overview,
  evidence,
  recent,
  findings = "",
}) {
  const p = state.data.portfolio,
    selected = new Set(p.session.selected);
  if (!p.holdings.length && !state.data.research.length)
    return (
      `<div data-market-outlook>${marketOutlookCard(state.data.market_outlook, esc)}</div>` + evidence +
      (`<section class="card empty-state"><h2>Your investment workspace</h2><p>Search for a ticker,` +
        ` import your positions, or bring in a research PDF.</p><div class="button-row">` +
        `${button("Import positions or PDFs", "import", "", true)}` +
        `${button("Research a ticker", "brief")}` +
        `${button("Edit investment policy", "policy")}` +
        `${button("Get fresh data", "fresh-data")}` +
        `</div></section>`) +
      `<div id="homeInbox">${inbox || ""}</div>`
    );
  const hasBriefing = [...(state.data.jobs || []), ...(state.data.reviews || [])].some(r => r.kind === "portfolio_briefing");
  const queue = p.queue.filter((q) => q.needs_attention);
  const firstRows = (rows) =>
    queueRows(rows.slice(0, FIRST_ROWS)) +
    (rows.length > FIRST_ROWS
      ? `<details class="home-more-rows"><summary>Show ${rows.length - FIRST_ROWS} more</summary>${queueRows(rows.slice(FIRST_ROWS))}</details>`
      : "");
  const chosen = p.queue.filter((q) => selected.has(q.ticker));
  const outside = queue.filter((q) => !selected.has(q.ticker) && q.status !== "decided");
  const caught = chosen.length > 0 && chosen.every((q) => q.status === "decided") && !outside.length;
  const done = chosen.filter((q) => q.status === "decided").length;
  const milestones = [];
  for (const h of p.holdings)
    for (const lot of h.lots || [])
      if (lot.reconciled && lot.term === "short" && lot.days_to_long_term > 0 && lot.long_term_on)
        milestones.push({
          date: lot.long_term_on,
          label: `${h.ticker} lot becomes long-term on ${lot.long_term_on}`,
        });
  for (const item of state.data.calendar || [])
    if (item.status === "confirmed" && item.date >= p.session.date)
      milestones.push({ date: item.date, label: `${item.ticker} earnings on ${item.date}` });
  milestones.sort((a, b) => a.date.localeCompare(b.date));
  const coverage = readableCoverage(p, currentScope(state), esc);
  const session =
    `<section class="card session-queue" aria-label="Weekly session"><div` +
    ` class="card-header"><div><h2>Holdings to review</h2>` +
    `${
      !state.data.setup.policy_known
        ? `<button class="badge badge-neutral policy-unknown" data-action="setup" data-settings-tab="goals" title="Investing` +
          ` preferences are optional. Set them to assess fit with your plans.">Goals unset · Set goals` +
          ` →</button>`
        : ""
    }` +
    `<p class="card-subtitle">` +
    `${
      caught
        ? "Your selected holdings have recorded decisions."
        : reviewQueueSummary(p)
    }` +
    `</p></div><div class="button-row">` +
    `${!hasBriefing ? button("Run briefing", "portfolio-briefing", 'title="Analyze all accounts, risks and tax sequencing"') : ""}${
      (() => {
        const batch = reviewBatchSummary(state.data);
        if (batch.running) {
          return `<button type="button" class="pill-btn" data-action="view-running-batch" title="A weekly review batch is already running below.">Review running…</button>`;
        }
        const tip = batch.next.length
          ? `Start background AI reviews for up to 5 holdings needing review: ${batch.next.map((q) => q.ticker).join(", ")}${batch.eligible.length > batch.next.length ? ` (${batch.eligible.length - batch.next.length} more queued)` : ""}`
          : "No holdings currently need a new review.";
        return `<button type="button" class="pill-btn" data-action="review-all" title="${esc(tip)}"${batch.next.length ? "" : " disabled"}>Review all</button>`;
      })()
    }` +
    `${button("Review next", "weekly", "", !caught)}` +
    `</div></div>` +
    `` +
    reviewRules(p) +
    `<div id="weeklyPanel">` +
    `${weekly}` +
    `</div>` +
    `${overview}` +
    "".concat(
      caught
        ? `<div class="caught-up"><h3>Caught up for this session</h3><p>` +
            "".concat(
              milestones.length
                ? "Next up: " + esc(milestones[0].label)
                : "No confirmed upcoming milestone is recorded.",
            ) +
            `</p><details><summary>Show completed holdings (` +
            "".concat(chosen.length) +
            `)</summary>` +
            "".concat(queueRows(chosen)) +
            `</details></div>`
        : `<div class="queue-progress"><span>` +
            "".concat(done) +
            ` of ` +
            "".concat(chosen.length) +
            ` selected holdings decided</span><div class="queue-track" role="progressbar"` +
            ` aria-label="Decisions completed" aria-valuenow="` +
            "".concat(done) +
            `" aria-valuemin="0" aria-valuemax="` +
            "".concat(chosen.length || 1) +
            `"><span style="width:` +
            "".concat(chosen.length ? (100 * done) / chosen.length : 0) +
            `%"></span></div></div><h3>Needs a look · Session queue</h3><p class="help">Not yet reviewed: ` +
            "".concat(p.session.remaining) +
            ` holdings. This session focuses on your selection and current triggers.</p>` +
            "".concat(firstRows(queue.filter((q) => q.status !== "decided"))) +
            "".concat(
              queue.some((q) => q.status === "decided")
                ? `<details><summary>Decided this session</summary>${queueRows(queue.filter((q) => q.status === "decided"))}</details>`
                : "",
            ),
    ) +
    `<details class="quiet-holdings"><summary>Quiet holdings · ${p.queue.filter(q=>!q.needs_attention&&!q.watchlist).length}</summary>` +
    `<p class="help hv-quiet-explanation">These holdings have no current review trigger and are outside this session’s first-review batch. Some may never have been reviewed. Open any holding whenever you want to review it.</p>` +
    `${p.queue.filter(q=>!q.needs_attention&&!q.watchlist).map(q=>button(q.ticker+" · Review anyway","ticker",`data-symbol="${esc(q.ticker)}"`)).join("")||"<p class=\"help\">No quiet holdings in this session.</p>"}` +
    `${p.queue.some(q=>!q.needs_attention&&q.quiet_triggers?.length)?`<p class="help hv-quiet-explanation">Routine updates on positions below ${esc(String(p.settings.minor_position_pct))}% of the portfolio may stay here; saved rule breaches still appear in the main queue.</p>`:""}` +
    `</details></section>`;
  const radar = state.data.home_radar || {};
  const jobsBriefing = [...(state.data.jobs || [])]
    .filter((j) => j.kind === "portfolio_briefing")
    .sort((a, b) => (b.created || "").localeCompare(a.created || ""))[0];
  const savedBriefing = [...(state.data.reviews || [])]
    .filter((r) => r.kind === "portfolio_briefing")
    .sort((a, b) => (b.created || "").localeCompare(a.created || ""))[0];
  const latestBriefingJob = jobsBriefing || (savedBriefing ? { ...savedBriefing, status: "completed" } : null);
  const pb = latestBriefingJob?.portfolio_briefing;
  const activeBriefing = latestBriefingJob && ["queued", "running"].includes(latestBriefingJob.status);
  const briefingCard = !hasBriefing ? "" :
    `<section class="card portfolio-briefing-card" aria-label="Portfolio Analyst Briefing"><div class="card-header"><div>` +
    `<h2>${esc(pb?.title || "Portfolio Analyst Briefing")}</h2>` +
    `<p class="card-subtitle${activeBriefing ? " shimmer-text" : ""}">${esc(pb?.summary || (activeBriefing ? "Analyzing all holdings, caps, sectors, and tax lots…" : "Get one plain-English view across all accounts, risks, and tax sequencing."))}</p>` +
    `</div><div class="button-row">` +
    `${latestBriefingJob?.path ? button("Open full brief", "file", `data-path="${esc(latestBriefingJob.path)}"`) : ""}` +
    `${activeBriefing ? button("View progress", "show-job", `data-id="${esc(latestBriefingJob.id)}"`, true) : button(pb ? "Update briefing" : "Run briefing", "portfolio-briefing", "", !pb)}` +
    `</div></div>` +
    `${pb && (pb.healthy || pb.risk || pb.sequencing) ? `<div class="briefing-grid"><div class="briefing-box"><h3>What's working</h3><p>${esc(pb.healthy || "—")}</p></div><div class="briefing-box"><h3>Main risks</h3><p>${esc(pb.risk || "—")}</p></div><div class="briefing-box"><h3>Smartest sequencing</h3><p>${esc(pb.sequencing || "—")}</p></div></div>` : ""}` +
    `${pb?.priorities?.length ? `<div class="briefing-priorities">${pb.priorities.map((pr) => `<button class="briefing-priority-chip" data-ticker="${esc(pr.ticker)}" title="${esc(pr.reason || "")}"><strong>${esc(pr.ticker)}</strong> <span>${esc(pr.hint || pr.reason || "")}</span></button>`).join("")}</div>` : ""}` +
    `</section>`;

  const tail = radar.tail;
  // Plain names for SEC form codes, so "8-K" says what it is.
  const FORM_NAMES = {
    "10-Q": "Quarterly report", "10-K": "Annual report", "8-K": "Major event report", "6-K": "Foreign company report",
    "20-F": "Annual report (foreign company)", "4": "Insider trade", "S-1": "Share offering", "S-3": "Share offering",
    "SC 13D": "Large stake disclosed", "SC 13G": "Large stake disclosed", "DEF 14A": "Shareholder meeting proxy",
  };
  const rawChanged = radar.what_changed?.length ? radar.what_changed : radar.feed || [];
  const changedItems = [...rawChanged]
    .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
    .map((item) => item.kind === "filing"
      ? { ...item, title: `${item.label || FORM_NAMES[item.badge] || "Filing"} (${item.form || item.badge})`, badge: "SEC filing" }
      : item);
  const filingRow = (item) => {
    const hd = formatHumanDate(item.date);
    const flag = item.serious ? `<span class="badge filing-serious" title="This kind of filing can change the case for owning the stock">Important</span> ` : "";
    return `<li class="home-filing${item.routine ? " is-routine" : ""}"><span class="home-filing-main"><span><button class="ticker-link" data-ticker="${esc(item.ticker)}">${esc(item.ticker)}</button> ` +
      `<span class="badge badge-neutral catalyst-badge">SEC filing</span> ${flag}<strong>${esc(item.title)}</strong></span>` +
      (item.numbers ? `<span class="filing-numbers">${esc(item.numbers)}</span>` : "") +
      (item.routine ? `<span class="help">Paperwork: usually nothing to act on.</span>` : "") +
      `</span><span class="home-filing-side">${filingButtons({ accession: item.accession, ticker: item.ticker, label: item.label, form: item.form || item.badge }, esc)}` +
      `<small class="news-date-nowrap" title="${esc(item.date || "")}">${esc(hd)}</small></span></li>`;
  };
  const feedHelp =
    `<p class="help home-feed-help">Company filings with the SEC and news about stocks you own, newest first. ` +
    `Each filing says what it is about; <b>Read</b> opens a clean copy here and <b>Summarize</b> asks an agent what changed for you.` +
    `</p>`;
  const catalystHeading = radar.has_visit_watermark
    ? `Filings &amp; news for your holdings <span class="help catalyst-since-note">· Since your last visit</span>`
    : `Filings &amp; news for your holdings`;
  const moveContextHtml = Array.isArray(radar.move_context) && radar.move_context.length
    ? `<div class="move-context-list">${radar.move_context
        .map(
          (mc) =>
            `<div class="move-context-card">` +
            `<div class="move-context-head"><button class="ticker-link" data-ticker="${esc(mc.ticker)}" data-tab="market">${esc(mc.label)}</button></div>` +
            `<ul class="home-radar-list">${(mc.items || [])
              .map((mi) => {
                const href = safeExternalUrl(mi.url);
                const ts = formatNewsTimestamp(mi.published_at, mi.published);
                return `<li><span>${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(mi.title)} ↗</a>` : esc(mi.title)}</span><small class="news-date-nowrap">${esc(mi.source || "News")} · ${esc(ts.label)}</small></li>`;
              })
              .join("")}</ul>` +
            `</div>`,
        )
        .join("")}</div>`
    : "";
  const catalystsCard = radar.risk_checks
    ? `<section class="card home-catalysts"><div class="radar-card-head"><h3>${catalystHeading}</h3><button type="button" class="link-btn" data-view="news">All news &amp; filters →</button></div>` +
      feedHelp +
      `${moveContextHtml}` +
      `${changedItems.length ? `<ul class="home-radar-list">${changedItems.map((item) => { if (item.kind === "filing" && item.accession) return filingRow(item); const href = safeExternalUrl(item.url); const hd = formatHumanDate(item.date); const badge = item.kind === "news" && item.extra_count > 0 ? `<button type="button" class="badge badge-neutral catalyst-badge badge-link" data-ticker="${esc(item.ticker)}" data-tab="market" title="View all ${esc(item.ticker)} news">${esc(item.badge)}</button>` : `<span class="badge badge-neutral catalyst-badge">${esc(item.badge || item.kind)}</span>`; return `<li><span><button class="ticker-link" data-ticker="${esc(item.ticker)}">${esc(item.ticker)}</button> ${badge} ${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)}</a>` : esc(item.title)}</span><small class="news-date-nowrap" title="${esc(item.date || "")}">${esc(hd)}</small></li>`; }).join("")}</ul>` : `<p class="help">No new position changes, filings, or dated news captured yet.</p>`}` +
      `</section>`
    : "";
  const upcomingCard = radar.risk_checks
    ? `<section class="card home-upcoming"><h3>Next 30 days · Tax &amp; calendar radar</h3>` +
      `${radar.upcoming_30d?.length ? `<ul class="home-radar-list">${radar.upcoming_30d.map((u) => { const badgeText = u.kind === "earnings" ? `${formatHumanDate(u.date)} · ${u.status === "confirmed" ? "Confirmed" : "Estimated"}` : u.badge; return `<li><span><button class="ticker-link" data-ticker="${esc(u.ticker)}">${esc(u.ticker)}</button> ${esc(u.title)}</span><span class="badge ${u.status === "estimated" ? "badge-neutral" : "badge-ok"}" title="${esc(u.date || "")}">${esc(badgeText)}</span></li>`; }).join("")}</ul>` : `<p class="help">No lot flips, upcoming earnings, or journal re-checks in the next 30 days.</p>`}` +
      `${tail && tail.count ? `<p class="help" style="margin-top:10px">Long tail: <strong>${tail.count} positions</strong> under 1.5% weight (${tail.weight_pct}% total; top 5 = ${tail.top5_weight_pct}%). <button class="link-btn" data-action="portfolio-filter" data-filter="tail">View long-tail →</button></p>` : ""}` +
      `</section>`
    : "";
  const macroStrip = radar.macro_news ? renderMacroStrip({ macroNews: radar.macro_news, esc, button }) : "";

  const tab = HOME_TABS.includes(state.homeTab) ? state.homeTab : "today";
  const flagged = queue.filter((q) => q.status !== "decided").length;
  const newsCount = radar.has_visit_watermark ? changedItems.length : 0;
  // The To do count is what its sections themselves report: files waiting plus documents requested.
  const filesWaiting = Number(String(inbox || "").match(/(\d+) new files? waiting/)?.[1] || 0);
  const docsRequested = Number(String(evidence || "").match(/Documents to add or update · (\d+)/)?.[1] || 0);
  const todoCount = filesWaiting + docsRequested;
  const labels = {
    today: ["Today", flagged, `${flagged} holding${flagged === 1 ? "" : "s"} to review`],
    news: ["News", newsCount, `${newsCount} new since your last visit`],
    todo: ["To do", todoCount, `${todoCount} item${todoCount === 1 ? "" : "s"} to do`],
  };
  const nav =
    `<nav class="ws-subtabs home-tabs" aria-label="Home sections">` +
    HOME_TABS.map((key) => {
      const [label, count, meaning] = labels[key];
      // A bare number badge next to the name, so the count never reads as a second tab.
      return `<button data-action="home-tab" data-mode="${key}" class="${key === tab ? "active" : ""}"` +
        ` aria-current="${key === tab ? "page" : "false"}"${count ? ` title="${esc(meaning)}"` : ""}>${label}` +
        `${count ? `<small class="home-tab-count" aria-label="${esc(meaning)}">${esc(String(count))}</small>` : ""}</button>`;
    }).join("") +
    `</nav>`;
  const todoParts =
    `<div id="homeInbox">${inbox ? `<details class="card" open><summary>Files to import</summary>${inbox}</details>` : ""}</div>` +
    (evidence ? `<details class="card home-documents" open><summary>Documents the research asked for</summary>${evidence}</details>` : "");
  const history = recent ? `<details class="card recent-runs"><summary>Recent agent runs (history)</summary>${recent}</details>` : "";
  const panels = {
    today:
      `<div data-market-outlook>${marketOutlookCard(state.data.market_outlook, esc)}</div>` +
      accountScopeBar(state, esc) +
      todayCards({
        movers: `<div data-portfolio-movers>${portfolioMoversCard(state, esc, currentScope(state))}</div>`,
        snapshot: snapshot(coverage, { compact: true }),
        review: `<details class="card home-session" open><summary>Daily review · ${flagged} holdings</summary>${session}</details>`,
      }) +
      `<div data-home-findings>${findings}</div>` +
      upcomingCard + briefingCard,
    news: (catalystsCard + insiderTradesCard(state, esc) + macroStrip.replace('<details class="card home-macro-strip">', '<details class="card home-macro-strip" open>')) || `<section class="card"><p class="help">No catalysts or headlines captured yet.</p></section>`,
    todo: ((inbox || evidence) ? todoParts : `<div id="homeInbox"><section class="card"><p class="help">Nothing to do: no files waiting and no documents requested.</p></section></div>`) + history,
  };
  return nav + `<div class="home-tab-panel" data-home-tab="${tab}">${panels[tab]}</div>`;
}
