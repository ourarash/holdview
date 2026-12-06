// Four Home anchors: evidence, the current session, balances, and recent runs.
import { followingHome } from "./following-ui.js";
import { formatHumanDate, renderMacroStrip, safeExternalUrl } from "./market-panels.js";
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
            "".concat(queueRows(queue.filter((q) => q.status !== "decided"))) +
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
  const changedItems = radar.what_changed?.length ? radar.what_changed : radar.feed || [];
  const radarStrip = radar.risk_checks
    ? `<div class="home-radar-grid"><section class="card"><div class="radar-card-head"><h3>Recent catalysts</h3><button type="button" class="link-btn" data-view="news">All news &amp; filters →</button></div>` +
      `${changedItems.length ? `<ul class="home-radar-list">${changedItems.map((item) => { const href = safeExternalUrl(item.url); const hd = formatHumanDate(item.date); const badge = item.kind === "news" && item.extra_count > 0 ? `<button type="button" class="badge badge-neutral catalyst-badge badge-link" data-ticker="${esc(item.ticker)}" data-tab="market" title="View all ${esc(item.ticker)} news">${esc(item.badge)}</button>` : `<span class="badge badge-neutral catalyst-badge">${esc(item.badge || item.kind)}</span>`; return `<li><span><button class="ticker-link" data-ticker="${esc(item.ticker)}">${esc(item.ticker)}</button> ${badge} ${href ? `<a href="${esc(href)}" target="_blank" rel="noopener">${esc(item.title)}</a>` : esc(item.title)}</span><small class="news-date-nowrap" title="${esc(item.date || "")}">${esc(hd)}</small></li>`; }).join("")}</ul>` : `<p class="help">No new position changes, filings, or dated news captured yet.</p>`}` +
      `</section><section class="card"><h3>Next 30 days · Tax &amp; calendar radar</h3>` +
      `${radar.upcoming_30d?.length ? `<ul class="home-radar-list">${radar.upcoming_30d.map((u) => { const badgeText = u.kind === "earnings" ? `${formatHumanDate(u.date)} · ${u.status === "confirmed" ? "Confirmed" : "Estimated"}` : u.badge; return `<li><span><button class="ticker-link" data-ticker="${esc(u.ticker)}">${esc(u.ticker)}</button> ${esc(u.title)}</span><span class="badge ${u.status === "estimated" ? "badge-neutral" : "badge-ok"}" title="${esc(u.date || "")}">${esc(badgeText)}</span></li>`; }).join("")}</ul>` : `<p class="help">No lot flips, upcoming earnings, or journal re-checks in the next 30 days.</p>`}` +
      `${tail && tail.count ? `<p class="help" style="margin-top:10px">Long tail: <strong>${tail.count} positions</strong> under 1.5% weight (${tail.weight_pct}% total; top 5 = ${tail.top5_weight_pct}%). <button class="link-btn" data-action="portfolio-filter" data-filter="tail">View long-tail →</button></p>` : ""}` +
      `</section></div>`
    : "";
  const macroStrip = radar.macro_news ? renderMacroStrip({ macroNews: radar.macro_news, esc, button }) : "";

  return (
    snapshot(`${coverage}${changes}`, {compact:true}) +
    briefingCard +
    radarStrip +
    macroStrip +
    `<details class="card home-session" open><summary>Daily review · ${queue.filter(q=>q.status!=="decided").length} flagged</summary>${session}</details>` +
    (evidence ? `<details class="card home-documents"><summary>Missing evidence &amp; source coverage</summary>${evidence}</details>` : "") +
    (inbox ? `<details class="card"><summary>New files to import</summary>${inbox}</details>` : "") +
    followingHome(state, esc) +
    (recent ? `<details class="card recent-runs"><summary>Recent runs</summary>${recent}</details>` : "")
  );
}
