import { checkSources } from "./claim-sources.js";
import { directionLabel, typeLabel, duration, outcomeLabel, resultRule, scoreReason, entryBasis, intervalLabel, stopSummary } from "./claims-language.js";
const pct = (v) =>
  v == null
    ? "Unavailable"
    : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(2)}%`;
const points = (value) => value == null ? "Not scored yet" : `${Number(value) > 0 ? "+" : ""}${Number(value).toFixed(2)} pp`;
const count = (n, singular, plural = singular + "s") => `${n} ${n === 1 ? singular : plural}`;
function recordState(p) {
  if (p.average_excess_pct != null) return { label: `${points(p.average_excess_pct)} vs SPY`, note: `Average of ${count(p.scored_independent, "completed distinct call")}.` };
  if (!p.total) return { label: "No calls logged yet", note: "Log a testable call to start tracking results." };
  if (!p.scorable) return { label: "No predictions to score", note: p.unscorable_reasons?.map(scoreReason).join(" ") || "These posts have no measurable price prediction." };
  if (p.pending_reasons?.length) return { label: "Waiting for price data", note: scoreReason(p.pending_reasons[0]) };
  return { label: "No completed calls yet", note: p.next_due ? `First result after ${p.next_due}, once matching prices are available.` : "The logged calls are still being tracked. Results appear after their tracking windows end." };
}
const status = (score, esc, direction, evaluation = "") => score.status === "Open"
  ? `<button type="button" class="claim-status claim-tracking" data-claim-info="tracking" data-track-evaluation="${esc(evaluation)}" aria-label="Explain tracking status">${outcomeLabel(score)} ⓘ</button>` :
  `<span class="claim-status ${score.status === "Hit" ? "positive" : score.status === "Miss" ? "negative" : ""}">${esc(outcomeLabel(score, direction))}</span>`;
const evidenceStatus = (value, esc) => `<span class="claim-status ${value === "Supported" ? "positive" : value === "Contradicted" ? "negative" : ""}">${esc({Supported:"Source supports it",Contradicted:"Source conflicts",Unverifiable:"Needs evidence"}[value] || value)}</span>`;
const info = (name, key, esc) =>
  `<button class="claim-info" data-claim-info="${esc(key)}" aria-label="Explain ${esc(name)}">i</button>`;
const authorButton = (r, esc) =>
  `<button class="text-button" data-claim-person="${esc(r.person_id || r.id)}">${esc(r.author)}</button>`;
const source = (r, esc) =>
  r.url
    ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.platform)} ↗</a>`
    : "Saved text or screenshot";
const horizon = (r) =>
  `${duration(r.horizon_count, r.horizon_unit)}${r.vague ? " · author gave no timeframe" : " · stated by author"}`;
function progress(r) {
  const start = new Date(r.posted_at),
    end = new Date(r.score.due + "T23:59:59Z");
  const total = Math.max(1, Math.ceil((end - start) / 86400000));
  const elapsed = Math.max(
    0,
    Math.min(total, Math.floor((Date.now() - start) / 86400000)),
  );
  return `<span class="claim-progress"><span><span style="width:${(elapsed / total) * 100}%"></span></span>${elapsed} of ${total} days elapsed</span>`;
}
function card(r, esc) {
  return `<article class="claim-list-card"><button class="claim-card-open" data-claim-detail="${esc(r.root_id)}">
    <span class="claim-card-heading"><strong>${esc(r.ticker || "No stock symbol")} · ${esc(directionLabel(r.direction))}${r.target ? " · Target: " + (r.target_kind === "percent" ? esc(r.target) + "%" : "$" + esc(r.target)) : ""}</strong>
    <span class="claim-status ${r.score.status === "Hit" ? "positive" : r.score.status === "Miss" ? "negative" : ""}">${esc(outcomeLabel(r.score, r.direction))}</span></span><span class="claim-quote-preview">${esc(r.quote)}</span></button>
    <div class="claim-card-meta">${authorButton(r, esc)} ${source(r, esc)}</div>
    <div class="claim-card-meta"><span>${esc(typeLabel(r.type))} · ${horizon(r)}</span>${r.score.status === "Open" && !r.score.reason ? progress(r) : r.score.excess_pct == null ? "" : points(r.score.excess_pct) + " vs SPY"}</div>
    ${r.score.reason ? `<p class="help claim-card-reason">${esc(scoreReason(r.score.reason))}</p>` : ""}
  </article>`;
}
export function trackerShell(tab, body, esc) {
  const buttons = ["Claims", "People", "Leaderboard"]
    .map(
      (name) =>
        `<button class="${tab === name.toLowerCase() ? "active" : ""}" data-claim-tab="${name.toLowerCase()}">${name}</button>`,
    )
    .join("");
  return `<section class="claim-tracker"><header class="claim-toolbar"><h2>Claim tracker</h2><nav aria-label="Claim tracker">${buttons}</nav>
    <button class="primary-pill claim-add" data-claim-add>+ Add claim</button></header>
    <p class="help claim-intro">Save public stock predictions. Check their evidence and compare results with SPY, a fund that follows the S&amp;P 500.</p>${body}
    <nav class="claim-bottom-nav" aria-label="Claim tracker mobile">${buttons}<button data-claim-add>+ Add claim</button></nav></section>`;
}
export function claimsList(data, esc) {
  const open = data.claims.filter((r) => r.score.status === "Open");
  const soon = (r) =>
    new Date(r.score.due + "T23:59:59Z") - Date.now() <= 7 * 86400000;
  const sections = [
    ["Still tracking", open.filter((r) => !r.score.reason && !soon(r))],
    ["Tracking ends within 7 days", open.filter((r) => !r.score.reason && soon(r))],
    ["Waiting for price data", open.filter((r) => r.score.reason)],
    [
      "Finished predictions",
      data.claims.filter((r) => ["Hit", "Miss"].includes(r.score.status)),
    ],
    ["No price prediction to score", data.claims.filter((r) => r.score.status === "Unscorable")],
  ];
  return (
    `<div class="claim-page-actions"><p class="help">The AI checks the evidence. Price tracking measures what happened afterward.</p>
    <button class="pill-btn" data-claim-refresh>Update prices & results</button></div>` +
    (data.claims.length
      ? sections
          .filter(([, rs]) => rs.length)
          .map(
            ([name, rs]) =>
              `<section class="claim-section"><h3>${name} <small>${rs.length}</small></h3><div class="claim-list">${rs.map((r) => card(r, esc)).join("")}</div></section>`,
          )
          .join("")
      : `<section class="card"><h3>Save a stock prediction to check</h3><p>Paste a post link, text or screenshot. The AI finds the prediction; you check it before saving.</p>
      <button class="pill-btn" data-claim-add>Add your first claim</button></section>`)
  );
}
export function peopleList(data, esc) {
  return (
    `<div class="claim-page-actions"><h3>People you track</h3>${data.people.some((p) => p.pending_reasons?.length) ? '<button class="pill-btn" data-claim-refresh>Refresh missing prices</button>' : ""}</div><p class="help">Only claims saved in Holdview count here. The author’s other articles have not been imported automatically.</p><div class="claim-list">` +
    (data.people
      .map(
        (
          p,
        ) => `<button class="claim-list-card claim-person-card" data-claim-person="${esc(p.id)}">
      <span class="claim-card-heading"><strong>${esc(p.author)} · ${esc(p.platform)}</strong><span>${esc(recordState(p).label)}</span></span>
      <span>${count(p.total, "claim")} logged · ${p.scored_independent} completed · ${p.tracking || 0} tracking${p.unscorable ? ` · ${p.unscorable} unscored` : ""}</span>
      <small>${esc(recordState(p).note)}</small>
      ${p.scored_independent ? `<small>${p.hits} of ${p.scored_independent} finished predictions succeeded${p.too_few ? " · Fewer than 20 finished predictions" : ""}</small>` : ""}
      </button>`,
      )
      .join("") ||
      "<p>No people tracked yet. Save a claim to add its author here.</p>") +
    "</div>"
  );
}
export function personChart(p, esc) {
  const pts = p.points,
    width = Math.min(740, Math.max(280, window.innerWidth - 95)),
    height = 220,
    left = 55,
    right = 20,
    top = 20,
    bottom = 40;
  const nums = pts.filter((d) => d.value != null).map((d) => Number(d.value));
  const low = Math.min(-2, ...nums),
    high = Math.max(2, ...nums),
    span = high - low;
  const stamps = pts.map((d) => new Date(d.date).getTime());
  const first = Math.min(...stamps),
    last = Math.max(...stamps);
  const x = (d) =>
    left +
    (last === first ? 0.5 : (new Date(d.date) - first) / (last - first)) *
      (width - left - right);
  const y = (v) => top + ((high - v) / span) * (height - top - bottom);
  const line = pts
    .filter((d) => d.scored)
    .map((d, i) => `${i ? "L" : "M"} ${x(d)} ${y(Number(d.value))}`)
    .join(" ");
  const mark = (d) => {
    const label = `${d.date} · ${d.ticker || "No stock symbol"} · ${outcomeLabel({status:d.status})} · ${points(d.excess_pct)}`;
    const attrs = `tabindex="0" role="button" aria-label="${esc(label)}" data-claim-detail="${esc(d.claim_id)}"`;
    if (d.scored || (d.status === "Open" && d.value != null))
      return `<circle ${attrs} cx="${x(d)}" cy="${y(Number(d.value))}" r="5"
      fill="${d.scored ? (d.status === "Hit" ? "var(--text-success)" : "var(--text-danger)") : "var(--surface-card)"}"
      stroke="${d.scored ? "none" : "var(--secondary)"}" stroke-width="2"><title>${esc(label)}</title></circle>`;
    return `<path ${attrs} d="M ${x(d)} ${y(0) - 4} v 8" stroke="var(--text-muted)" stroke-width="2"><title>${esc(label)}</title></path>`;
  };
  return `<section class="card claim-person-chart"><h3>Results added over time ${info("results chart", "chart", esc)}</h3>
    <p class="help">Adds each finished prediction’s result vs SPY. Overlapping repeats count once.</p>
    <svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Person claim outcomes">
      <line x1="${left}" y1="${y(0)}" x2="${width - right}" y2="${y(0)}" stroke="var(--border-strong)" stroke-dasharray="4 4"/>
      <text x="4" y="${y(0) + 4}">0 pp</text><text x="4" y="${top + 5}">${high.toFixed(1)} pp</text>
      <text x="4" y="${height - bottom}">${low.toFixed(1)} pp</text>
      <path class="claim-scored-line" d="${line}" fill="none" stroke="var(--secondary)" stroke-width="2"/>
      ${pts.map(mark).join("")}
      ${pts.length ? `<text x="${left}" y="${height - 10}">${esc(pts[0].date)}</text><text x="${width - right}" y="${height - 10}" text-anchor="end">${esc(pts.at(-1).date)}</text>` : ""}
    </svg><div class="claim-chart-legend"><span><i style="color:var(--text-success)">●</i> Successful prediction</span><span><i style="color:var(--text-danger)">●</i> Unsuccessful prediction</span><span>○ Still tracking</span><span>| Repeated or no result</span></div>
    ${!pts.some((d) => d.scored) ? '<p class="help">The line starts after the first finished, distinct call.</p>' : ""}</section>`;
}
export function personPage(data, id, esc) {
  const p = data.people.find((p) => p.id === id);
  if (!p) return '<section class="card"><h3>This person is no longer in the saved records</h3><button class="pill-btn" data-claim-tab="people">Back to People</button></section>';
  const rows = data.claims.filter((r) => r.person_id === id);
  return `<button class="text-button" data-claim-tab="people">← All people</button><h2>${esc(p.author)} <small>${esc(p.platform)}</small></h2>
    <p class="help">History saved in Holdview: ${count(p.total,"claim")}. The author’s other articles have not been imported automatically.</p>
    <button class="text-button" data-claim-add data-person="${esc(id)}">Add an earlier prediction to this record</button>
    ${personChart(p, esc)}<section class="card"><div class="claim-kpis">
      <div><small>Posts saved</small><strong>${p.total}</strong><span>${count(p.independent, "distinct prediction")}; repeats count once</span></div>
      <div><small>Successful predictions ${info("successful predictions", "outcomes", esc)}</small><strong>${p.scored_independent ? `${p.hits} of ${p.scored_independent}` : "Not scored yet"}</strong><span>Finished predictions only</span></div>
      <div><small>Average result vs SPY ${info("average result", "outcomes", esc)}</small><strong>${points(p.average_excess_pct)}</strong><span>pp = percentage points</span></div>
      <div><small>Average worst drop ${info("worst drop", "drawdown", esc)}</small><strong>${p.average_drawdown_pct == null ? "Not scored yet" : pct(p.average_drawdown_pct)}</strong><span>Using daily closing prices</span></div></div>
      <p class="claim-record-note">${esc(recordState(p).label)}. ${esc(recordState(p).note)}</p>
      ${p.pending_reasons?.length ? '<button class="pill-btn" data-claim-refresh>Refresh missing prices</button>' : ""}
      <p class="help">${p.too_few ? "Fewer than 20 finished predictions — too little history to judge reliably." : "The record only reflects posts you saved."} ${info("sample sizes", "samples", esc)}</p>
      <details class="claim-record-details"><summary>How this record is counted</summary>
        <p>Overlapping posts from this person about the same stock and direction count as one prediction.</p>
        <ul><li>${p.vague} posts used a default tracking period because the author gave no timeframe.</li>
        <li>${p.unscorable} posts have no price prediction that can be scored.</li>
        <li>Saved post dates: ${esc(p.from?.slice(0, 10) || "No posts saved")} to ${esc(p.through?.slice(0, 10) || "No posts saved")}.</li></ul>
      </details>
      <details class="claim-record-details"><summary>Results by topic and agent</summary>
        <ul>${Object.entries(p.by_type).filter(([,v]) => v.total).map(([k,v]) =>
          `<li><strong>${esc(typeLabel(k))}:</strong> ${v.scored_independent ? `${v.hits} of ${v.scored_independent} finished predictions succeeded` : "No finished predictions to score yet"}.</li>`).join("")}</ul>
        <h4>Your agents on these posts</h4><ul>${p.agents.map((a) =>
          `<li><strong>${esc(a.name)}:</strong> ${esc(recordState(a).label)}. ${esc(recordState(a).note)}</li>`).join("") || "<li>No AI evaluations yet.</li>"}</ul>
        <p class="help">Each agent’s price tracking starts when its answer arrives, not when the original post was published.</p>
      </details>
      <details class="claim-record-details"><summary>Accounts linked to this person</summary>
        <ul>${p.handles.map((h) => `<li>${esc(h.author)} on ${esc(h.platform)}</li>`).join("")}</ul>
        <button class="text-button" data-claim-add data-person="${esc(id)}">Save a claim from another account of this person</button>
      </details></section>
    <div class="claim-page-actions"><h3>Calls</h3><label>Sort <select id="claimPersonSort"><option value="newest">Newest first</option><option value="excess">Result vs SPY</option></select></label></div>
    <div class="claim-list" id="claimPersonCalls">${rows.map((r) => card(r, esc)).join("")}</div>`;
}
export function leaderboard(data, esc, sort = "excess") {
  const key =
    sort === "hits"
      ? "hit_rate_pct"
      : sort === "samples"
        ? "scored_independent"
        : "average_excess_pct";
  const ranked = data.people
    .filter((p) => !p.too_few)
    .sort((a, b) => Number(b[key] ?? -Infinity) - Number(a[key] ?? -Infinity));
  const few = data.people.filter((p) => p.too_few);
  const row = (
    p,
    name,
  ) => `<div class="claim-rank-row"><strong>${name}</strong><div>
    <span>${esc(sort === "samples" ? count(p.scored_independent, "finished prediction") : sort === "hits" && p.scored_independent ? `${Number(p.hit_rate_pct).toFixed(0)}% successful` : recordState(p).label)}</span>
    <small>${p.scored_independent ? `${p.hits} of ${p.scored_independent} finished predictions succeeded` : esc(recordState(p).note)}</small>
    </div></div>`;
  return `<div class="claim-page-actions"><h3>Track records ${info("rankings", "samples", esc)}</h3><label>Sort <select id="claimRankSort">
    <option value="excess" ${sort === "excess" ? "selected" : ""}>Average result vs SPY</option><option value="hits" ${sort === "hits" ? "selected" : ""}>Success rate vs SPY</option>
    <option value="samples" ${sort === "samples" ? "selected" : ""}>Number of finished calls</option></select></label>${info("sorting metrics", "sorting", esc)}</div>
    <p class="help">Only finished predictions enter averages and success rates. Overlapping repeats count once.</p>
    <section class="card"><h3>Your agents</h3>${data.agents.map((a) => row(a, esc(a.name))).join("")}
    ${!data.agents.length ? '<p class="help">Agents appear after your first claim evaluation.</p>' : ""}</section>
    <section class="card"><h3>People with 20+ finished predictions</h3>${ranked.map((p) => row(p, authorButton(p, esc))).join("") || '<p class="help">No one has enough finished predictions to rank yet.</p>'}
      ${few.length ? `<details class="claim-too-few"><summary>Still building a record (${few.length})</summary>${few.map((p) => row(p, authorButton(p, esc))).join("")}</details>` : ""}</section>
    <p class="help">Based on the posts you saved. People and agents may have different posts and starting dates, so their records are not directly comparable.</p>`;
}
function evidenceChart(checks, esc) {
  const groups = [["Supported", "Source supports it", "var(--text-success)"], ["Contradicted", "Source conflicts", "var(--text-danger)"], ["Unverifiable", "Needs evidence", "var(--secondary)"]];
  let offset = 0;
  const circumference = 2 * Math.PI * 43;
  const arcs = groups.map(([key,,color]) => {
    const count = checks.filter((c) => c.verdict === key).length;
    const length = checks.length ? count / checks.length * circumference : 0;
    const circle = `<circle cx="60" cy="60" r="43" fill="none" stroke="${color}" stroke-width="9" stroke-dasharray="${length} ${circumference}" stroke-dashoffset="${-offset}"/>`;
    offset += length;
    return circle;
  }).join("");
  const unknown = checks.filter((c) => c.verdict === "Unverifiable").length;
  return `<section class="card claim-evidence-chart" aria-label="Evidence coverage"><div><h3>Evidence check ${info("evidence labels", "evidence", esc)}</h3>
    <p class="help">Does the supplied evidence support what the post says? Choose a category to see the checks.</p>
    <div class="claim-evidence-layout"><svg viewBox="0 0 120 120" role="img" aria-label="${checks.length} checks; ${unknown} need evidence">
      <circle cx="60" cy="60" r="43" fill="none" stroke="var(--border)" stroke-width="9"/><g transform="rotate(-90 60 60)">${arcs}</g>
      <text x="60" y="59" text-anchor="middle">${checks.length}</text><text class="claim-ring-caption" x="60" y="76" text-anchor="middle">checks</text></svg>
      <div class="claim-check-filters">${groups.map(([key,label,color]) => `<button type="button" data-check-filter="${key}" aria-pressed="false"><i style="background:${color}"></i><strong>${checks.filter((c) => c.verdict === key).length}</strong> ${label}</button>`).join("")}
      <button type="button" class="text-button" data-check-filter="all" aria-pressed="true">Show all checks</button></div></div>
      ${unknown ? `<p>${unknown === checks.length ? "None of these checks is confirmed from the supplied evidence." : `${unknown} ${unknown === 1 ? "check still needs" : "checks still need"} confirmation.`} “Needs evidence” means unconfirmed from the sources provided.</p>` : ""}
      ${!checks.length ? '<p class="help">Run an evaluation to populate this chart.</p>' : ""}
      <div class="button-row"><button class="pill-btn" data-claim-evaluate-add-sources>Add sources & evaluate</button><button class="text-button" data-claim-research>Research in chat</button></div>
    </div></section>`;
}
function researchSummary(e, esc) {
  const research = e.research || {}, sources = research.sources || [];
  const coverage = e.source_coverage?.length ? `<details class="claim-record-details"><summary>Reports checked (${e.source_coverage.length})</summary><ul>${e.source_coverage.map((r) => `<li>
    <a href="/#${new URLSearchParams({view:"file",path:r.path})}" target="_blank" rel="noopener">${esc(r.name)} ↗</a>
    <p class="help">${r.coverage?.mode === "excerpts" ? `Exact excerpts used. PDF pages included: ${esc(r.coverage.included_pages.join(", ") || "selected passage")} of ${r.coverage.total_pages || "unknown"}. Other text was omitted from this evaluation.` : "Full selected report text supplied."}</p></li>`).join("")}</ul></details>` : "";
  if (!research.requested) return '<p class="claim-record-note">No web research was run for this evaluation. It checked only the evidence already supplied.</p><button class="text-button" data-claim-evaluate-add-sources>Research & evaluate again</button>' + coverage;
  return `<div class="claim-research-summary"><strong>${sources.length ? count(sources.length,"outside source") + " saved for this evaluation" : research.status === "failed" ? "Research could not finish; no outside sources were saved" : "Research ran, but no readable outside sources were saved"}</strong>
    ${!sources.length ? '<p class="help">The assessment may still be limited. You can add a report or try research again.</p>' : ""}
    <details class="claim-record-details"><summary>Sources and research details</summary>
      <ul>${sources.map((s) => `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.url)}</a><small>Saved ${esc(new Date(s.captured).toLocaleString())}</small></li>`).join("")}</ul>
      <p class="help">${research.search_observed ? "The agent used web search or fetched pages." : "The agent did not report a search event."} Sources above were separately opened and saved by Holdview.</p>
      ${research.failures?.length ? `<h4>Sources that could not be read</h4><ul>${research.failures.map((f) => `<li>${esc(f.url || "Source research")}<p class="help">${esc(f.reason)}</p></li>`).join("")}</ul>` : ""}
    </details>${coverage}</div>`;
}
export function claimDetail(r, esc) {
  const evaluations = [...new Map([...r.evaluations].sort((a,b) => a.created.localeCompare(b.created)).map((e) => [e.agent,e])).values()],
    s = r.score;
  const checks = evaluations.flatMap((e) => e.checks);
  return `<div class="claim-page-actions"><button class="text-button" data-claim-tab="claims">← All claims</button>
    <button class="claim-info" data-claim-info="provenance" aria-label="Claim details">i</button></div>
    <section class="card claim-verdict"><div class="card-header"><h2>AI assessment</h2><button class="primary-pill" data-claim-chat="${esc(r.root_id)}">${evaluations.length?"Continue in chat →":"Evaluate in chat"}</button><button class="${evaluations.length ? "pill-btn" : "primary-pill"}" data-claim-evaluate="${esc(r.root_id)}">${evaluations.length ? "Evaluate again" : "Evaluate"}</button></div>
      ${evaluations.length ? evaluations.map((e) => `<div class="claim-ai-takeaway"><strong>${esc(e.agent)} · ${esc(e.stance)}</strong>
        <p>${esc({Agree:"The agent supports the author’s direction.",Disagree:"The agent takes the opposite view.",Unsure:"The agent has not backed or rejected this claim."}[e.stance])}</p>
        <details><summary>Why this verdict</summary><p>${esc(e.reason)}</p></details>
        ${researchSummary(e,esc)}</div>`).join("") : '<p>Not evaluated yet. Choose Evaluate for an AI assessment.</p>'}
      <blockquote>${esc(r.quote)}</blockquote><div class="claim-card-meta">${authorButton(r, esc)}
      <span>History saved in Holdview: ${count(r.person.total,"claim")} · ${r.person.scored_independent} finished</span></div>
      <p class="help">This is not the author’s full article history. ${r.person.next_due ? `The next saved prediction finishes tracking on ${esc(r.person.next_due)}.` : ""}</p>
      ${r.evaluations.length > evaluations.length ? `<details class="claim-record-details"><summary>Earlier evaluations (${r.evaluations.length-evaluations.length})</summary>${r.evaluations.filter((e) => !evaluations.includes(e)).map((e) => `<p>${esc(e.agent)} · ${esc(e.stance)} · ${esc(new Date(e.created).toLocaleString())}</p><p class="help">${esc(e.reason)}</p>`).join("")}</details>` : ""}
    </section>
    <section class="card claim-outcome"><div class="claim-card-heading"><h3>${s.status === "Unscorable" ? "Price tracking" : ["Hit","Miss"].includes(s.status) ? "Final price result" : "Performance so far"}</h3>${status(s, esc, r.direction)}</div>
      ${s.status === "Unscorable" ? `<p>${esc(scoreReason(s.reason))}</p><p class="help">You can still use the saved post and AI evidence check.</p>` :
      `<div class="claim-kpis"><div><small>${esc(r.ticker)} price change</small><strong>${s.return_pct == null ? "Prices needed" : pct(s.return_pct)}</strong></div>
      <div><small>SPY price change</small><strong>${s.benchmark_pct == null ? "Prices needed" : pct(s.benchmark_pct)}</strong></div>
      <div><small>Prediction result vs SPY ${info("relative result", "outcomes", esc)}</small><strong>${s.excess_pct == null ? "Not calculated" : points(s.excess_pct)}</strong></div></div>
      <p class="help">${esc(resultRule(r.direction, r.ticker))} pp = percentage points.</p>
      <p class="help">Tracking period: ${horizon(r)}. End date: ${esc(s.due)}.</p>
      ${s.status === "Open" && !s.reason ? progress(r) : ""}
      ${s.reason ? `<p class="claim-record-note">${esc(scoreReason(s.reason))}</p><button class="pill-btn" data-claim-refresh>Update prices & results</button>` : ""}
      ${s.as_of ? `<p class="help">Prices through ${esc(s.as_of)}. This is the price result; the AI’s evidence assessment is separate.</p>` : ""}
      ${r.target != null || r.stop != null || r.benchmark !== "SPY" ? `<details class="claim-record-details"><summary>Target, stop and other comparisons</summary>
        ${r.target != null ? `<p><strong>Author’s target:</strong> ${r.target_kind === "percent" ? esc(r.target) + "%" : "$" + esc(r.target)}. ${s.target_from_entry_pct == null ? "Price history is needed to check it." : s.target_touched == null ? "The available prices cannot establish whether it was reached." : s.target_touched ? "The price reached it in the trading days checked." : "The price has not reached it in the trading days checked."}</p>` : ""}
        ${r.stop != null ? `<p><strong>Author’s stop price:</strong> $${esc(r.stop)}. ${s.entry ? esc(stopSummary(s.stop_status)) : "Price history is needed to check it."}</p><p class="help">A stop is the author’s stated exit threshold. This records price movements; it does not place an order.</p>` : ""}
        ${s.event_coverage ? '<p class="help">The first day’s high and low are excluded because they include time before price tracking began.</p>' : ""}
        ${r.benchmark && r.benchmark !== "SPY" ? `<p><strong>Author’s comparison:</strong> ${esc(r.benchmark)}. ${s.stated_excess_pct == null ? "Matching price history is needed." : points(s.stated_excess_pct) + " in the predicted direction."} The main record always uses SPY.</p>` : ""}
      </details>` : ""}`}
    </section>
    ${evaluations.length ? evidenceChart(checks, esc) : ""}
    <section class="card claim-for-you ${r.portfolio.conflict ? "has-conflict" : ""}"><div><strong>For you${r.ticker ? " (" + esc(r.ticker) + ")" : ""}:</strong>
      ${esc(r.portfolio.text)}<p class="help">${r.portfolio.tax.map((t) => esc(t.text)).join(" · ")}</p></div>
      <div class="button-row"><button class="pill-btn" data-claim-watch="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Watch</button>
      <button class="pill-btn" data-claim-brief="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Open company research →</button></div></section>
    <div class="claim-page-actions"><h3>Detailed checks</h3></div>
    <div class="claim-detail-grid"><section class="card">${
      evaluations
        .map(
          (e, ei) => `<article class="claim-evaluation"><h3>${esc(e.agent)} · ${esc(e.stance)}</h3>
      ${e.checks
        .map(
          (c, ci) => `<div class="claim-check" data-check-verdict="${esc(c.verdict)}">${evidenceStatus(c.verdict, esc)}<div>
      <blockquote><small>From the post · ${esc({Fact:"Factual statement","Analyst opinion":"Author’s opinion",Inference:"Interpretation"}[c.kind] || c.kind)}</small><p>${esc(c.quote)}</p></blockquote>
      <p>${esc(c.explanation)}</p>
      <p>${checkSources(c, r, r.evaluations.indexOf(e), ci, esc)}</p></div></div>`,
        )
        .join("")}
      <details class="claim-record-details"><summary>Chart comparison and AI tracking</summary>
      <h4>What the chart showed at the time</h4><p>${esc(e.technical_read || "No historical chart comparison was saved.")}</p>
      <p class="help">${esc(e.agent)} · ${esc(e.model)} · Answer saved ${esc(new Date(e.created).toLocaleString())}.</p>
      <p class="help">The agent chose ${duration(e.horizon_count,e.horizon_unit)} to track its view, starting when this answer arrived.</p>
      ${e.score ? e.stance === "Unsure" ? '<p class="help">No performance score: the agent chose Unsure and made no directional prediction.</p>' :
        e.score.excess_pct == null ? `<p class="help">${status(e.score, esc, null, e.id)} ${esc(scoreReason(e.score.reason) || "Waiting for the first price result.")}</p>` :
        `<p class="help">Agent’s price result: ${status(e.score, esc, null, e.id)} · ${points(e.score.excess_pct)} vs SPY · prices through ${esc(e.score.as_of)}.</p>` : ""}</details>
      ${e.hype.length ? `<details class="claim-record-details"><summary>Promotional wording (${e.hype.length} quotes)</summary><p class="help">Wording the AI flagged as promotional. These quotes do not establish whether the prediction is correct.</p><ul>${e.hype.map((h) => "<li>“" + esc(h) + "”</li>").join("")}</ul></details>` : ""}</article>`,
        )
        .join("") ||
      '<p class="help">Choose Evaluate to check the saved post against the reports and facts you provide.</p>'
    }</section>
      <section class="card claim-original"><h3>Original post</h3><dl>
      <dt>Author</dt><dd>${esc(r.author)} · ${esc(r.platform)}</dd><dt>Posted</dt><dd>${esc(new Date(r.posted_at).toLocaleString())}</dd>
      <dt>Prediction</dt><dd>${esc(r.ticker || "No stock symbol")} · ${esc(directionLabel(r.direction))}</dd><dt>Price target</dt><dd>${r.target == null ? "Not stated" : (r.target_kind === "percent" ? esc(r.target) + "%" : "$" + esc(r.target))}</dd>
      <dt>Tracking period</dt><dd>${horizon(r)}</dd><dt>Chart interval</dt><dd>${intervalLabel(r.chart_interval)}</dd>
      <dt>Price tracking starts</dt><dd>${s.entry ? esc(new Date(s.entry.at).toLocaleString()) + "<br>" + esc(entryBasis(s.entry.basis)) : esc(scoreReason(s.reason) || "Waiting for a starting price.")}</dd>
      </dl><div class="button-row">${source(r, esc)} ${r.capture.image ? `<button class="pill-btn" data-claim-screenshot="${esc(r.capture_id)}">View screenshot</button>` : "<small>Screenshot not supplied</small>"}</div>
      ${r.options_mode === "underlying" ? '<p class="help">Tracking the stock price only. Option prices and leverage are excluded.</p>' : ""}
      <button class="text-button" data-claim-correct="${esc(r.root_id)}">Correct claim details</button></section></div>`;
}
export { pct, card };
