// Contextual explanations: one concept, one example, and optional detail.
export function claimHelp(key, { detail, person, esc, pct }) {
  const section = (title, body) => `<section><h3>${title}</h3>${body}</section>`;
  const example = (body) => `<div class="claim-help-example"><small>Example</small>${body}</div>`;
  if (key === "tracking") return { title: detail?.source_agent ? "Tracking the agent’s view" : "Tracking this claim", html:
    '<p class="claim-help-lead">The final price-performance result is still pending.</p>' +
    (detail ? section("When does it finish?", `<p>The tracking window ends <strong>${esc(detail.score.due)}</strong>. ${detail.vague ? "The author gave no timeframe, so Holdview uses its stated default." : "This follows the recorded timeframe."}</p>`) : "") +
    section("What can I see now?", '<p>The latest price result is an interim reading. The AI’s Agree, Disagree or Unsure assessment is shown separately.</p>') +
    (detail?.score.reason ? section("What is missing?", `<p>${esc(detail.score.reason)}</p>`) : '<p class="help">A final score also needs matching stock and SPY prices through the end of the window.</p>') };
  if (key === "outcomes") return { title: "Compared with SPY", html:
    '<p class="claim-help-lead">SPY tracks the S&P 500. It is the comparison used here.</p>' +
    example('<div class="claim-help-math"><span>Stock <strong>+8%</strong></span><span>SPY <strong>+5%</strong></span><span>Stock’s lead <strong>+3 percentage points</strong></span></div>') +
    section("How to read the number", '<p>Positive means the call did better than the comparison; negative means it did worse. “pp” is short for percentage points.</p>') +
    section("What about bearish calls?", '<p>A bullish call needs the stock to beat SPY. A bearish or avoid call needs it to perform worse than SPY.</p>') +
    '<p class="help">These are scores for a prediction. They are not trade profits or an AI confidence rating.</p>' };
  if (key === "drawdown") return { title: "Worst drop during a call", html:
    '<p class="claim-help-lead">The biggest fall from an earlier high during the tracking window.</p>' +
    example('<p>A bullish call’s price rises to $100, then falls to $80. Its worst drop from that high is 20%.</p>') +
    '<p>Holdview uses daily closing prices, so moves within a trading day can be larger. The People page averages this measure across finished, distinct calls.</p><p class="help">Bearish and avoid calls follow the opposite direction. This measures the prediction’s price path, not an executed trade.</p>' };
  if (key === "chart") return { title: "Reading the track-record chart", html:
    '<p class="claim-help-lead">The solid line adds up results from finished, distinct calls.</p>' +
    example('<div class="claim-help-math"><span>First call <strong>+2 pp</strong></span><span>Next call <strong>−1 pp</strong></span><span>Line ends at <strong>+1 pp</strong></span></div>') +
    section("What do the marks mean?", '<ul><li><strong>Filled dots:</strong> finished calls; green for a hit, red for a miss.</li><li><strong>Hollow dots:</strong> calls still being tracked. They do not extend the line.</li><li><strong>Small grey ticks:</strong> repeated calls or calls without a score.</li></ul>') +
    '<p class="help">This adds percentage-point results. It is not the return of an invested portfolio.</p>' };
  if (key === "samples") return { title: "How the track record is counted", html:
    '<p class="claim-help-lead">Finished, distinct calls count toward the author’s track record.</p>' +
    example('<p>The same person posts three bullish NVDA calls before the first one finishes.</p><div class="claim-help-count"><strong>3 posts</strong><span>→</span><strong>1 distinct call</strong></div><p>Repeating the prediction does not create three separate results.</p>') +
    section("Why are there no results yet?", `<p>${person?.scored_independent ? `${person.scored_independent} distinct calls have finished.` : "Calls still being tracked do not enter the averages."} ${person?.next_due ? `The next window ends ${esc(person.next_due)}.` : ""}</p>`) +
    section("What does a small sample mean?", '<p>Fewer than 20 finished, distinct calls gives too little history to judge reliably. The record also only includes posts you chose to log.</p>') };
  if (key === "provenance" && detail) {
    const rows = [
      ["Post captured", new Date(detail.capture.created).toLocaleString()],
      ["Entry price timing", detail.score.entry?.basis || "Not available yet"],
      ["Models used", detail.evaluations.map((e) => e.agent + " · " + e.model).join("; ") || "No evaluation yet"],
      ["Worst decline", detail.score.max_drawdown_pct == null ? "Not available yet" : pct(detail.score.max_drawdown_pct)],
      ["Stop check", detail.score.stop_status],
      ["Saved revisions", detail.revisions.length],
    ];
    return { title: "Saved evidence and calculation details", html: '<p>These details describe the saved snapshot used for this result.</p><dl class="claim-help-facts">' +
      rows.map(([label, value]) => `<dt>${label}</dt><dd>${esc(value)}</dd>`).join("") + '</dl>' +
      (detail.url ? `<p><a href="${esc(detail.url)}" target="_blank" rel="noopener">Open original post ↗</a></p>` : "") +
      `<p class="help">Decline calculation: ${esc(detail.score.drawdown_basis || "No price path is available yet.")}</p>` };
  }
  return { title: "About this track record", html: '<p>Claims records the predictions you log. People and Leaderboard summarize the ones with completed results.</p><p>Use the explanation next to a metric for its definition and an example.</p>' };
}
