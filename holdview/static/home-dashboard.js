// Four Home anchors: evidence, the current session, balances, and recent runs.
import { followingHome } from "./following-ui.js";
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
    `<details class="snapshot-details" ` +
    `${p.changes.length ? "open" : ""}` +
    `><summary>What changed` +
    `${p.changes.length ? " · " + p.changes.length : ""}` +
    `</summary><p class="help">Compared with the previous distinct positions for each account; share` +
    ` changes aren't assumed to be trades.</p>` +
    "".concat(
      p.changes.length
        ? `<div class="table-wrap"><table><thead><tr><th>Ticker</th><th>Change</th><th>Account</th></tr></` +
            `thead><tbody>` +
            "".concat(
              p.changes
                .map(
                  (c) =>
                    `<tr><td><button class="ticker-link" data-ticker="` +
                    "".concat(esc(c.ticker)) +
                    `">` +
                    "".concat(esc(c.ticker)) +
                    `</button></td><td>` +
                    "".concat(esc(c.detail)) +
                    `</td><td>` +
                    "".concat(esc(c.account)) +
                    `</td></tr>`,
                )
                .join(""),
            ) +
            `</tbody></table></div>`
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
    `${button("Refresh all", "refresh-all")}` +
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
  return (
    snapshot(`${coverage}${changes}`, {compact:true}) +
    `<details class="card home-session" open><summary>Review holdings · ${queue.filter(q=>q.status!=="decided").length} flagged</summary>${session}</details>` +
    (evidence ? `<details class="card home-documents"><summary>Documents to add or update</summary>${evidence}</details>` : "") +
    (inbox ? `<details class="card"><summary>New files to import</summary>${inbox}</details>` : "") +
    followingHome(state, esc) +
    (recent ? `<details class="card recent-runs"><summary>Recent runs</summary>${recent}</details>` : "")
  );
}
