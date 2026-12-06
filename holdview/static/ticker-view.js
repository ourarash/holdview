import { holdingFiles } from "./holding-files.js";
import { freshnessNotice } from "./file-freshness.js";
import { briefChangeCard } from "./brief-change-ui.js";
import { reviewView } from "./review-ui.js";
import { evidencePanel } from "./evidence-ui.js";
import { briefReader, bindBriefReader } from "./brief-reader.js";
export function setupTickerView({
  state,
  $,
  esc,
  money,
  button,
  api,
  markdown,
  journalCard,
  washView,
  focusLabel,
  renderChart,
  loadPublicClaims,
}) {
  async function loadTickerTab() {
    const target = $("#tickerContent");
    if (!target) return;
    if (state.tab === "review") {
      const review = state.data.reviews.find(
        (r) =>
          r.kind === "review" &&
          r.ticker === state.ticker &&
          (!state.reviewPath || r.path === state.reviewPath),
      );
      target.innerHTML =
        freshnessNotice(
          state.data.files.find((f) => f.path === review?.path),
          { esc, button },
        ) +
        reviewView({
          review,
          sources: state.data.web_sources,
          evidence: evidencePanel({ data: state.data, esc, button, money, ticker: state.ticker }),
          decisionSaved: state.lastDecisionTicker === state.ticker,
          ticker: state.ticker,
          markdown,
          esc,
          button,
        });
      const past = state.data.journal.filter((j) => j.ticker === state.ticker);
      if (past.length)
        target.innerHTML += `<div class="card"><h2>Past decisions and what happened</h2>${past.map(journalCard).join("")}</div>`;
    } else if (state.tab === "brief") {
      const f = state.data.files.find((f) => f.path === `briefs/${state.ticker}.md`);
      if (f) {
        const data = await api("/api/file?path=" + encodeURIComponent(f.path));
        const pending = state.data.brief_changes?.find((c) => c.path === f.path);
        const change = pending ? await api("/api/brief/change?id=" + encodeURIComponent(pending.id)) : null;
        if (!target.isConnected || state.view !== 'ticker' || state.tab !== "brief" || f.path !== `briefs/${state.ticker}.md`) return;
        target.innerHTML =
          `<div class="card">` +
          `${freshnessNotice(f, { esc, button })}` +
          `${briefChangeCard(change, { esc, button })}` +
          `<div class="button-row">` +
          `${button(focusLabel(), "focus")}` +
          `${button("Edit brief", "edit", `data-path="${esc(f.path)}"`)}` +
          `${button("Continue in chat →","chat-artifact",`data-path="${esc(f.path)}"`)}` +
          `${button("Update with agent", "brief", `data-symbol="${state.ticker}"`)}` +
          (data.metadata?.job_id ? button("View agent threads", "show-job", `data-id="${esc(data.metadata.job_id)}"`) : "") +
          `</div>` +
          briefReader({html:markdown(data.content), ticker:state.ticker, saved:f.sort_date, evidence:data.metadata?.evidence, figures:data.metadata?.source_figures, overview:data.metadata?.brief_overview, readingKey:state.data.workspace+'::'+f.path, version:data.hash, esc}) +
          `</div>`;
        bindBriefReader(target);
      } else
        target.innerHTML =
          `<div class="card"><h2>Your ` +
          `${esc(state.ticker)}` +
          ` research note</h2><p>A brief is a saved explanation of the business: what it does, recent` +
          ` results, reasons you might own it, the main risks, and what would make you` +
          ` reconsider.</p><p><strong>What happens next:</strong> choose sources and an AI agent in the` +
          ` next window. Click <b>Start brief</b> there to have the agent research ` +
          `${esc(state.ticker)}` +
          ` and save a source-linked note in this tab. You can edit the note and update it as new` +
          ` information arrives.</p><p class="help">A holding review uses Bull, Bear and Risk agents to` +
          ` help with a decision today. A brief uses one agent to keep the research in one place.</p>` +
          `${button("Choose sources & create brief", "brief", `data-symbol="${state.ticker}"`, true)}` +
          `</div>`;
    } else if (state.tab === "files") {
      target.innerHTML = holdingFiles({ files: state.data.files, ticker: state.ticker, esc, button });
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
