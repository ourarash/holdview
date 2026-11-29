import { entryBasis, scoreReason, stopSummary } from "./claims-language.js";
// Contextual explanations: one concept, one example, and optional detail.
export function claimHelp(key, { detail, person, sort = "excess", esc, pct }) {
  const section = (title, body) => `<section><h3>${title}</h3>${body}</section>`;
  const example = (body) => `<div class="claim-help-example"><small>Example</small>${body}</div>`;
  if (key === "tracking") return { title: detail?.source_agent ? "Tracking the agent’s view" : "Tracking this claim", html:
    '<p class="claim-help-lead">The final price-performance result is still pending.</p>' +
    (detail ? section("When does it finish?", `<p>The tracking window ends <strong>${esc(detail.score.due)}</strong>. ${detail.vague ? "The author gave no timeframe, so Holdview uses its stated default." : "This follows the recorded timeframe."}</p>`) : "") +
    section("What can I see now?", '<p>The latest price result is an interim reading. The AI’s Agree, Disagree or Unsure assessment is shown separately.</p>') +
    (detail?.score.reason ? section("What is missing?", `<p>${esc(scoreReason(detail.score.reason))}</p>`) : '<p class="help">A final result also needs stock and SPY prices for the same trading days through the end of the period.</p>') };
  if (key === "sorting" && sort === "hits") return { title: "Success rate vs SPY", html:
    '<p class="claim-help-lead">The share of finished predictions that worked in the predicted direction.</p>' +
    example('<p>If 3 of 5 finished predictions succeeded, the success rate is <strong>60%</strong>.</p>') +
    '<p>A prediction expecting a rise succeeds if the stock beats SPY. A prediction expecting a fall, or saying to avoid a stock, succeeds if the stock lags SPY. A tie is not a success.</p><p class="help">Repeats and unfinished predictions do not increase the count.</p>' };
  if (key === "sorting" && sort === "samples") return { title: "Number of finished calls", html:
    '<p class="claim-help-lead">Sorts by how many predictions have a final price result.</p>' +
    example('<p>A person with 25 finished predictions appears above someone with 10, regardless of which person did better.</p>') +
    '<p>Repeating the same prediction during an overlapping period counts once. This sort measures the amount of history, not its quality.</p>' };
  if (key === "outcomes" || key === "sorting") return { title: key === "sorting" ? "Average result vs SPY" : "Compared with SPY", html:
    '<p class="claim-help-lead">SPY tracks the S&P 500. It is the comparison used here.</p>' +
    example('<div class="claim-help-math"><span>Stock <strong>+8%</strong></span><span>SPY <strong>+5%</strong></span><span>Stock’s lead <strong>+3 percentage points</strong></span></div>') +
    section("How to read the number", '<p>Positive means the call did better than the comparison; negative means it did worse. “pp” is short for percentage points.</p>') +
    section("What counts as success?", '<p>A prediction expecting a rise succeeds if the stock beats SPY. A prediction expecting a fall, or saying to avoid a stock, succeeds if the stock lags SPY. A tie is not a success.</p>') +
    section("How is the average calculated?", '<p>Add the results from finished predictions, then divide by their count. Overlapping repeats count once. Unfinished predictions stay out of the average.</p>') +
    '<p class="help">These are scores for a prediction. They are not trade profits or an AI confidence rating.</p>' };
  if (key === "evidence") return { title: "What the evidence labels mean", html:
    '<p class="claim-help-lead">These labels describe the AI’s check against the sources supplied.</p>' +
    section("Source supports it", '<p>The AI found evidence that agrees with the statement.</p>') +
    section("Source conflicts", '<p>The AI found evidence that disagrees with the statement.</p>') +
    section("Needs evidence", '<p>The supplied sources do not settle the statement. It has not been proved true or false.</p>') +
    example('<p>A post says revenue doubled. Without the earnings release, this needs evidence. A release showing 10% growth would conflict with the statement.</p>') +
    '<p class="help">The original post shows what the author said. Checking whether it is true requires other evidence. The diagram counts checks, not confidence.</p>' };
  if (key === "drawdown") return { title: "Worst drop during a call", html:
    '<p class="claim-help-lead">The biggest fall from an earlier high during the tracking window.</p>' +
    example('<p>For a prediction expecting a rise, the price rises to $100, then falls to $80. Its worst drop from that high is 20%.</p>') +
    '<p>Holdview uses daily closing prices, so moves within a trading day can be larger. The People page averages this measure across finished predictions.</p><p class="help">For a prediction expecting a fall or saying to avoid a stock, a rising price works against the prediction. This measures the prediction’s price path, not an actual trade.</p>' };
  if (key === "chart") return { title: "Reading the track-record chart", html:
    '<p class="claim-help-lead">The solid line adds up results from finished, distinct calls.</p>' +
    example('<div class="claim-help-math"><span>First call <strong>+2 pp</strong></span><span>Next call <strong>−1 pp</strong></span><span>Line ends at <strong>+1 pp</strong></span></div>') +
    section("What do the marks mean?", '<ul><li><strong>Filled dots:</strong> finished predictions; green for success, red for failure.</li><li><strong>Hollow dots:</strong> predictions still being tracked. They do not extend the line.</li><li><strong>Small grey ticks:</strong> repeated predictions or ones without a price result.</li></ul>') +
    '<p class="help">This adds percentage-point results. It is not the return of an invested portfolio.</p>' };
  if (key === "samples") return { title: "How the track record is counted", html:
    '<p class="claim-help-lead">Finished, distinct calls count toward the author’s track record.</p>' +
    example('<p>The same person posts three bullish NVDA calls before the first one finishes.</p><div class="claim-help-count"><strong>3 posts</strong><span>→</span><strong>1 distinct call</strong></div><p>Repeating the prediction does not create three separate results.</p>') +
    section("Which results count?", `<p>${person?.scored_independent ? `${person.scored_independent} distinct predictions have finished.` : "Predictions still being tracked do not enter the averages."} ${person?.next_due ? `The next tracking period ends ${esc(person.next_due)}.` : ""}</p>`) +
    section("What does a small sample mean?", '<p>Fewer than 20 finished, distinct calls gives too little history to judge reliably. The record also only includes posts you chose to log.</p>') };
  if (key === "provenance" && detail) {
    const rows = [
      ["Post captured", new Date(detail.capture.created).toLocaleString()],
      ["Starting price", detail.score.entry ? entryBasis(detail.score.entry.basis) : scoreReason(detail.score.reason) || "Waiting for a starting price"],
      ["Models used", detail.evaluations.map((e) => e.agent + " · " + e.model).join("; ") || "No evaluation yet"],
      ["Worst decline", detail.score.max_drawdown_pct == null ? "Not available yet" : pct(detail.score.max_drawdown_pct)],
      ["Exit threshold (stop)", detail.score.entry ? stopSummary(detail.score.stop_status) : "No price check yet"],
      ["Saved versions", detail.revisions.length + " (including the original)"],
    ];
    return { title: "Saved evidence and calculation details", html: '<p>These details describe the saved snapshot used for this result.</p><dl class="claim-help-facts">' +
      rows.map(([label, value]) => `<dt>${label}</dt><dd>${esc(value)}</dd>`).join("") + '</dl>' +
      (detail.url ? `<p><a href="${esc(detail.url)}" target="_blank" rel="noopener">Open original post ↗</a></p>` : "") +
      '<p class="help">Worst decline uses daily closing prices from the start of tracking. Moves within a day are not measured.</p>' };
  }
  return { title: "About this track record", html: '<p>Claims records the predictions you log. People and Leaderboard summarize the ones with completed results.</p><p>Use the explanation next to a metric for its definition and an example.</p>' };
}
