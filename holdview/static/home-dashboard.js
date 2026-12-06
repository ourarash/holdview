// Home in three tabs: Today (balances, what changed, what needs you), News (filings, insider trades, macro),
// and To do (files and documents you can add). The top navigation already has a Portfolio page, so balances
// live on Today rather than a second Portfolio tab.
export const HOME_TABS = ["today", "news", "todo"];
const SHOWN_TRADES = 8;

// Insider trades at your holdings (SEC Form 4). Non-routine trades are listed, buys first; routine ones are
// only counted. Rendered again when the deferred Following data arrives.
export function insiderTradesCard(state, esc) {
  const feed = state.data.following;
  if (!feed)
    return state.data?.deferred?.includes("following")
      ? `<section class="card home-insiders" aria-busy="true"><h3>Insider trades at your holdings</h3><p class="help">Loading…</p></section>`
      : "";
  const trades = (feed.items || []).filter((i) => i.source_kind === "insiders");
  if (!trades.length) return "";
  const when = (i) => String(i.traded || i.disclosed || "");
  const notable = trades
    .filter((i) => !i.routine && (i.type === "buy" || i.type === "sell"))
    .sort((a, b) => (a.type === b.type ? 0 : a.type === "buy" ? -1 : 1) || when(b).localeCompare(when(a)));
  const buys = notable.filter((i) => i.type === "buy").length;
  const sells = notable.length - buys;
  const routine = trades.length - notable.length;
  const role = (i) => {
    const o = i.owners?.[0] || {};
    return o.officer_title || (o.director ? "Director" : o.ten_percent ? "10% owner" : o.officer ? "Officer" : "");
  };
  const dollars = (n) => "$" + Number(n).toLocaleString([], { maximumFractionDigits: 0 });
  const row = (i) => {
    const href = safeExternalUrl(i.source_url);
    const date = esc(formatHumanDate(when(i)));
    return `<li><span><button class="ticker-link" data-ticker="${esc(i.ticker)}">${esc(i.ticker)}</button> ` +
      `<span class="insider-type" data-type="${esc(i.type)}">${i.type === "buy" ? "Bought" : "Sold"}</span> ` +
      `${esc(Number(i.shares).toLocaleString())} shares${Number(i.amount) > 0 ? " · " + esc(dollars(i.amount)) : ""} ` +
      `<small><button type="button" class="link-btn" data-follow-open data-follow-item-id="${esc(i.id)}" title="Open in Following">${esc(i.person || "")}</button>${role(i) ? ", " + esc(role(i)) : ""}${i.planned ? " · pre-planned" : ""}</small></span>` +
      `<small class="news-date-nowrap">${href ? `<a href="${esc(href)}" target="_blank" rel="noopener" title="Open the SEC filing">${date} ↗</a>` : date}</small></li>`;
  };
  const counts = [buys && `${buys} ${buys === 1 ? "buy" : "buys"}`, sells && `${sells} ${sells === 1 ? "sell" : "sells"}`].filter(Boolean).join(" · ");
  return `<section class="card home-insiders"><div class="radar-card-head"><h3>Insider trades at your holdings${counts ? ` <span class="help">· ${counts}</span>` : ""}</h3>` +
    `<button type="button" class="link-btn" data-follow-open>See all →</button></div>` +
    `<p class="help home-feed-help">Executives, directors and large owners buying or selling their own company’s stock, from SEC Form 4 filings. Buys are listed first because they are rarer.</p>` +
    (notable.length
      ? `<ul class="home-radar-list">${notable.slice(0, SHOWN_TRADES).map(row).join("")}</ul>` +
        (notable.length > SHOWN_TRADES
          ? `<details class="home-more-rows"><summary>Show ${notable.length - SHOWN_TRADES} more</summary><ul class="home-radar-list">${notable.slice(SHOWN_TRADES).map(row).join("")}</ul></details>`
          : "")
      : `<p class="help">No notable insider trades right now.</p>`) +
    (routine
      ? `<p class="help home-routine-note">${routine} routine ${routine === 1 ? "trade is" : "trades are"} not listed: pre-planned sales, option exercises, shares withheld for tax, grants and gifts.</p>`
      : "") +
    `</section>`;
}
const FIRST_ROWS = 5;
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
}) {
  const p = state.data.portfolio,
    selected = new Set(p.session.selected);
  if (!p.holdings.length && !state.data.research.length)
    return (
      evidence +
      (`<section class="card empty-state"><h2>Your investment workspace</h2><p>Search for a ticker,` +
        ` import your positions, or bring in a research PDF.</p><div class="button-row">` +
        `${button("Import positions or PDFs", "import", "", true)}` +
        `${button("Research a ticker", "brief")}` +
        `${button("Edit investment policy", "policy")}` +
        `${button("Get fresh data", "fresh-data")}` +
        `</div></section>`) +
      inbox
    );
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
  const changes =
    `<details class="snapshot-details" ${p.changes.length ? "open" : ""}><summary>What changed` +
    `${p.changes.length ? " · " + p.changes.length : ""}` +
    `</summary><p class="help">Compared with the previous distinct positions for each account; share` +
    ` changes aren't assumed to be trades.</p>` +
    "".concat(
      p.changes.length
        ? `<ul class="home-changes-list">` +
            p.changes
              .map(
                (c) =>
                  `<li><button class="ticker-link" data-ticker="${esc(c.ticker)}">${esc(c.ticker)}</button> ` +
                  `<span>${esc(c.detail)}</span> <small>${esc(c.account)}</small></li>`,
              )
              .join("") +
            `</ul>`
        : `<p class="muted">${p.baseline ? "Baseline, nothing to compare yet." : "No changes since the previous distinct positions."}</p>`,
    ) +
    `</details>`;
  const coverage = `<details class="snapshot-details"><summary class="account-freshness">Account coverage · ${p.snapshot.accounts
    .map((a) => `${a.broker} · ${a.nickname || a.registration || "Account"} ${a.as_of || "date unavailable"}`)
    .map(esc)
    .join(" · ")}</summary>${accountCards(p)}</details>`;
  const session =
    `<section class="card session-queue" aria-label="Weekly session"><div` +
    ` class="card-header"><div><h2>Holdings to review</h2>` +
    `${
      !state.data.setup.policy_known
        ? `<button class="badge badge-neutral policy-unknown" data-action="setup" title="Investing` +
          ` preferences are optional. Set them to assess fit with your plans.">Goals unset · Set goals` +
          ` →</button>`
        : ""
    }` +
    `<p class="card-subtitle">` +
    `${
      caught
        ? "Your selected holdings have recorded decisions."
        : "Refresh your evidence, then review the holdings that need a decision."
    }` +
    `</p></div><div class="button-row">` +
    `${button("Review all flagged", "review-all")}` +
    `${button("Review next", "weekly", "", !caught)}` +
    `</div></div>` +
    `` +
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
    `<details class="quiet-holdings"><summary>Quiet holdings</summary>` +
    `${
      p.queue
        .filter((q) => !q.needs_attention)
        .map((q) => button(q.ticker + " · Review anyway", "ticker", `data-symbol="${esc(q.ticker)}"`))
        .join("") || "<p>None</p>"
    }` +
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
  const taxPrefs = Object.entries(state.data.setup?.tax_preferences || {});
  const curTaxPref = state.data.setup?.tax_preference || "";
  const taxBar = taxPrefs.length
    ? `<div class="briefing-tax-bar"><span>Rebalancing preference:</span>${taxPrefs
        .map(
          ([k, label]) =>
            `<button class="filter-pill ${curTaxPref === k ? "active" : ""}" data-action="set-tax-pref" data-pref="${esc(k)}">${esc(label)}</button>`,
        )
        .join("")}</div>`
    : "";
  const activeBriefing = latestBriefingJob && ["queued", "running"].includes(latestBriefingJob.status);
  const briefingCard =
    `<section class="card portfolio-briefing-card" aria-label="Portfolio Analyst Briefing"><div class="card-header"><div>` +
    `<h2>${esc(pb?.title || "Portfolio Analyst Briefing")}</h2>` +
    `<p class="card-subtitle${activeBriefing ? " shimmer-text" : ""}">${esc(pb?.summary || (activeBriefing ? "Analyzing all holdings, caps, sectors, and tax lots…" : "Get one plain-English view across all accounts, risks, and tax sequencing."))}</p>` +
    `</div><div class="button-row">` +
    `${latestBriefingJob?.path ? button("Open full brief", "file", `data-path="${esc(latestBriefingJob.path)}"`) : ""}` +
    `${activeBriefing ? button("View progress", "show-job", `data-id="${esc(latestBriefingJob.id)}"`, true) : button(pb ? "Update briefing" : "Run briefing", "portfolio-briefing", "", !pb)}` +
    `</div></div>` +
    `${pb && (pb.healthy || pb.risk || pb.sequencing) ? `<div class="briefing-grid"><div class="briefing-box"><h3>What's working</h3><p>${esc(pb.healthy || "—")}</p></div><div class="briefing-box"><h3>Main risks</h3><p>${esc(pb.risk || "—")}</p></div><div class="briefing-box"><h3>Smartest sequencing</h3><p>${esc(pb.sequencing || "—")}</p></div></div>` : ""}` +
    `${pb?.priorities?.length ? `<div class="briefing-priorities">${pb.priorities.map((pr) => `<button class="briefing-priority-chip" data-ticker="${esc(pr.ticker)}" title="${esc(pr.reason || "")}"><strong>${esc(pr.ticker)}</strong> <span>${esc(pr.hint || pr.reason || "")}</span></button>`).join("")}</div>` : ""}` +
    `${taxBar}</section>`;

  const tail = radar.tail;
  // Plain names for SEC form codes, so "8-K" says what it is.
  const FORM_NAMES = {
    "10-Q": "Quarterly report", "10-K": "Annual report", "8-K": "Major event report", "6-K": "Foreign company report",
    "20-F": "Annual report (foreign company)", "4": "Insider trade", "S-1": "Share offering", "S-3": "Share offering",
    "SC 13D": "Large stake disclosed", "SC 13G": "Large stake disclosed", "DEF 14A": "Shareholder meeting proxy",
  };
  const FORM_HELP = {
    "10-Q": "quarterly results", "10-K": "annual results", "8-K": "a major event such as earnings, a deal or a leadership change",
    "4": "an executive or director bought or sold shares", "6-K": "news from a foreign company",
  };
  const rawChanged = radar.what_changed?.length ? radar.what_changed : radar.feed || [];
  const changedItems = [...rawChanged]
    .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
    .map((item) => item.kind === "filing" && FORM_NAMES[item.badge]
      ? { ...item, title: `${FORM_NAMES[item.badge]} (${item.badge})`, badge: "SEC filing" }
      : item);
  const formsShown = [...new Set(rawChanged.filter((i) => i.kind === "filing" && FORM_HELP[i.badge]).map((i) => i.badge))];
  const feedHelp =
    `<p class="help home-feed-help">Company filings with the SEC and news about stocks you own, newest first.` +
    (formsShown.length ? " " + formsShown.map((f) => `${f}: ${FORM_HELP[f]}`).join(" · ") + "." : "") +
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
      `${changedItems.length ? `<ul class="home-radar-list">${changedItems.map((item) => { const href = safeExternalUrl(item.url); const hd = formatHumanDate(item.date); const badge = item.kind === "news" && item.extra_count > 0 ? `<button type="button" class="badge badge-neutral catalyst-badge badge-link" data-ticker="${esc(item.ticker)}" data-tab="market" title="View all ${esc(item.ticker)} news">${esc(item.badge)}</button>` : `<span class="badge badge-neutral catalyst-badge">${esc(item.badge || item.kind)}</span>`; return `<li><span><button class="ticker-link" data-ticker="${esc(item.ticker)}">${esc(item.ticker)}</button> ${badge} ${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)}</a>` : esc(item.title)}</span><small class="news-date-nowrap" title="${esc(item.date || "")}">${esc(hd)}</small></li>`; }).join("")}</ul>` : `<p class="help">No new position changes, filings, or dated news captured yet.</p>`}` +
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
    today: ["Today", flagged ? `${flagged} to review` : ""],
    news: ["News", newsCount ? `${newsCount} new` : ""],
    todo: ["To do", todoCount ? String(todoCount) : ""],
  };
  const nav =
    `<nav class="ws-subtabs home-tabs" aria-label="Home sections">` +
    HOME_TABS.map((key) => {
      const [label, count] = labels[key];
      return `<button data-action="home-tab" data-mode="${key}" class="${key === tab ? "active" : ""}"` +
        ` aria-current="${key === tab ? "page" : "false"}">${label}${count ? `<small>${esc(count)}</small>` : ""}</button>`;
    }).join("") +
    `</nav>`;
  const todoParts =
    (inbox ? `<details class="card" open><summary>Files to import</summary>${inbox}</details>` : "") +
    (evidence ? `<details class="card home-documents" open><summary>Documents the research asked for</summary>${evidence}</details>` : "");
  const history = recent ? `<details class="card recent-runs"><summary>Recent agent runs (history)</summary>${recent}</details>` : "";
  const panels = {
    today:
      snapshot(`${coverage}${changes}`, { compact: true }) +
      `<details class="card home-session" open><summary>Daily review · ${flagged} flagged</summary>${session}</details>` +
      upcomingCard +
      briefingCard,
    news: (catalystsCard + insiderTradesCard(state, esc) + macroStrip.replace('<details class="card home-macro-strip">', '<details class="card home-macro-strip" open>')) || `<section class="card"><p class="help">No catalysts or headlines captured yet.</p></section>`,
    todo: (todoParts || `<section class="card"><p class="help">Nothing to do: no files waiting and no documents requested.</p></section>`) + history,
  };
  return nav + `<div class="home-tab-panel" data-home-tab="${tab}">${panels[tab]}</div>`;
}
