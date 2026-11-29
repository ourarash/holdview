import { checkSources } from "./claim-sources.js";
const pct = (v) =>
  v == null
    ? "Unavailable"
    : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(2)}%`;
const points = (value) => value == null ? "Not scored yet" : `${Number(value) > 0 ? "+" : ""}${Number(value).toFixed(2)} pp`;
const count = (n, singular, plural = singular + "s") => `${n} ${n === 1 ? singular : plural}`;
function recordState(p) {
  if (p.average_excess_pct != null) return { label: `${points(p.average_excess_pct)} vs SPY`, note: `Average of ${count(p.scored_independent, "completed distinct call")}.` };
  if (!p.total) return { label: "No calls logged yet", note: "Log a testable call to start tracking results." };
  if (!p.scorable) return { label: "No testable predictions yet", note: p.unscorable_reasons?.join(" ").replace("Unsure stance is not scored", "The agent chose Unsure, so there is no directional prediction to score.") || "These posts have no measurable directional result." };
  if (p.pending_reasons?.length) return { label: "Waiting for price data", note: p.pending_reasons[0] };
  return { label: "No completed calls yet", note: p.next_due ? `First result after ${p.next_due}, once matching prices are available.` : "The logged calls are still being tracked. Results appear after their tracking windows end." };
}
const status = (s, esc, evaluation = "") => s === "Open"
  ? `<button type="button" class="claim-status claim-tracking" data-claim-info="tracking" data-track-evaluation="${esc(evaluation)}" aria-label="Explain tracking status">Tracking ⓘ</button>` :
  `<span class="claim-status ${["Hit", "Supported"].includes(s) ? "positive" : ["Miss", "Contradicted"].includes(s) ? "negative" : ""}">${esc(s)}</span>`;
const info = (name, key, esc) =>
  `<button class="claim-info" data-claim-info="${esc(key)}" aria-label="Explain ${esc(name)}">i</button>`;
const authorButton = (r, esc) =>
  `<button class="text-button" data-claim-person="${esc(r.person_id || r.id)}">${esc(r.author)}</button>`;
const source = (r, esc) =>
  r.url
    ? `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.platform)} ↗</a>`
    : "Pasted capture";
const horizon = (r) =>
  `${r.horizon_count} ${Number(r.horizon_count) === 1 ? r.horizon_unit.replace(/s$/, "") : r.horizon_unit}${r.vague ? " · timeframe assumed" : ""}`;
function progress(r) {
  const start = new Date(r.posted_at),
    end = new Date(r.score.due + "T23:59:59Z");
  const total = Math.max(1, Math.ceil((end - start) / 86400000));
  const elapsed = Math.max(
    0,
    Math.min(total, Math.floor((Date.now() - start) / 86400000)),
  );
  return `<span class="claim-progress"><span><span style="width:${(elapsed / total) * 100}%"></span></span>day ${elapsed} of ${total}</span>`;
}
function card(r, esc) {
  return `<article class="claim-list-card"><button class="claim-card-open" data-claim-detail="${esc(r.root_id)}">
    <span class="claim-card-heading"><strong>${esc(r.ticker || "No ticker")} · ${esc({Long:"Bullish",Short:"Bearish",Avoid:"Avoid",Neutral:"No clear direction"}[r.direction] || r.direction)}${r.target ? " → " + esc(r.target) + (r.target_kind === "percent" ? "%" : " USD") : ""}</strong>
    <span class="claim-status ${r.score.status === "Hit" ? "positive" : r.score.status === "Miss" ? "negative" : ""}">${esc(r.score.status === "Open" ? "Tracking" : r.score.status)}</span></span><span class="claim-quote-preview">${esc(r.quote)}</span></button>
    <div class="claim-card-meta">${authorButton(r, esc)} ${source(r, esc)}</div>
    <div class="claim-card-meta"><span>${esc(r.type)} · ${horizon(r)}</span>${r.score.status === "Open" ? progress(r) : points(r.score.excess_pct)}</div>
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
    <button class="primary-pill claim-add" data-claim-add>+ Claim</button></header>${body}
    <nav class="claim-bottom-nav" aria-label="Claim tracker mobile">${buttons}<button data-claim-add>+ Claim</button></nav></section>`;
}
export function claimsList(data, esc) {
  const open = data.claims.filter((r) => r.score.status === "Open");
  const soon = (r) =>
    new Date(r.score.due + "T23:59:59Z") - Date.now() <= 7 * 86400000;
  const sections = [
    ["Open", open.filter((r) => !soon(r))],
    ["Resolving soon", open.filter(soon)],
    [
      "Recently scored",
      data.claims.filter((r) => ["Hit", "Miss"].includes(r.score.status)),
    ],
    ["Unscorable", data.claims.filter((r) => r.score.status === "Unscorable")],
  ];
  return (
    `<div class="claim-page-actions"><p class="help">Test public stock calls against SPY and your agents’ reads.</p>
    <button class="pill-btn" data-claim-refresh>Refresh prices & outcomes</button></div>` +
    (data.claims.length
      ? sections
          .filter(([, rs]) => rs.length)
          .map(
            ([name, rs]) =>
              `<section class="claim-section"><h3>${name} <small>${rs.length}</small></h3><div class="claim-list">${rs.map((r) => card(r, esc)).join("")}</div></section>`,
          )
          .join("")
      : `<section class="card"><h3>Keep a call you want to test</h3><p>Paste a post link, text or screenshot. Check the extracted call before logging it.</p>
      <p class="help">Claims are research evidence. Nothing here places a trade.</p><button class="pill-btn" data-claim-add>Add your first claim</button></section>`)
  );
}
export function peopleList(data, esc) {
  return (
    `<div class="claim-page-actions"><h3>People you track</h3>${data.people.some((p) => p.pending_reasons?.length) ? '<button class="pill-btn" data-claim-refresh>Refresh missing prices</button>' : ""}</div><p class="help">Logged by you: may not include all their calls.</p><div class="claim-list">` +
    (data.people
      .map(
        (
          p,
        ) => `<button class="claim-list-card claim-person-card" data-claim-person="${esc(p.id)}">
      <span class="claim-card-heading"><strong>${esc(p.author)} · ${esc(p.platform)}</strong><span>${esc(recordState(p).label)}</span></span>
      <span>${count(p.total, "claim")} logged · ${p.scored_independent} completed · ${p.tracking || 0} tracking${p.unscorable ? ` · ${p.unscorable} unscored` : ""}</span>
      <small>${esc(recordState(p).note)}</small>
      ${p.scored_independent ? `<small>${p.hits} of ${p.scored_independent} completed calls were hits${p.too_few ? " · Small sample" : ""}</small>` : ""}
      </button>`,
      )
      .join("") ||
      "<p>No people yet. Logging a claim adds its author here.</p>") +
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
    const label = `${d.date} · ${d.ticker || "No ticker"} · ${d.status === "Open" ? "Tracking" : d.status} · ${points(d.excess_pct)}`;
    const attrs = `tabindex="0" role="button" aria-label="${esc(label)}" data-claim-detail="${esc(d.claim_id)}"`;
    if (d.scored || (d.status === "Open" && d.value != null))
      return `<circle ${attrs} cx="${x(d)}" cy="${y(Number(d.value))}" r="5"
      fill="${d.scored ? (d.status === "Hit" ? "var(--text-success)" : "var(--text-danger)") : "var(--surface-card)"}"
      stroke="${d.scored ? "none" : "var(--secondary)"}" stroke-width="2"><title>${esc(label)}</title></circle>`;
    return `<path ${attrs} d="M ${x(d)} ${y(0) - 4} v 8" stroke="var(--text-muted)" stroke-width="2"><title>${esc(label)}</title></path>`;
  };
  return `<section class="card claim-person-chart"><h3>Cumulative excess vs SPY ${info("cumulative chart", "chart", esc)}</h3>
    <p class="help">Finished, distinct calls only · results in percentage points.</p>
    <svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Person claim outcomes">
      <line x1="${left}" y1="${y(0)}" x2="${width - right}" y2="${y(0)}" stroke="var(--border-strong)" stroke-dasharray="4 4"/>
      <text x="4" y="${y(0) + 4}">0 pp</text><text x="4" y="${top + 5}">${high.toFixed(1)} pp</text>
      <text x="4" y="${height - bottom}">${low.toFixed(1)} pp</text>
      <path class="claim-scored-line" d="${line}" fill="none" stroke="var(--secondary)" stroke-width="2"/>
      ${pts.map(mark).join("")}
      ${pts.length ? `<text x="${left}" y="${height - 10}">${esc(pts[0].date)}</text><text x="${width - right}" y="${height - 10}" text-anchor="end">${esc(pts.at(-1).date)}</text>` : ""}
    </svg><div class="claim-chart-legend"><span style="color:var(--text-success)">●</span> Hit · <span style="color:var(--text-danger)">●</span> Miss · ○ Tracking (interim) · | Unscored / repeated / missing data</div>
    ${!pts.some((d) => d.scored) ? '<p class="help">The line starts after the first finished, distinct call.</p>' : ""}</section>`;
}
export function personPage(data, id, esc) {
  const p = data.people.find((p) => p.id === id);
  if (!p) return "<p>Person unavailable.</p>";
  const rows = data.claims.filter((r) => r.person_id === id);
  return `<button class="text-button" data-claim-tab="people">← All people</button><h2>${esc(p.author)} <small>${esc(p.platform)}</small></h2>
    <p class="help">${esc(p.coverage)} ${info("coverage", "samples", esc)}</p>
    ${personChart(p, esc)}<section class="card"><div class="claim-kpis">
      <div><small>Claims</small><strong>${p.total}</strong><span>${count(p.scorable, "testable post")} · ${count(p.independent, "distinct call")}</span></div>
      <div><small>Hit rate vs SPY</small><strong>${p.scored_independent ? `${p.hits} of ${p.scored_independent}` : "Not scored yet"}</strong><span>Completed distinct calls</span></div>
      <div><small>Average result vs SPY</small><strong>${points(p.average_excess_pct)}</strong></div>
      <div><small>Average worst drop ${info("worst drop", "drawdown", esc)}</small><strong>${p.average_drawdown_pct == null ? "Not scored yet" : pct(p.average_drawdown_pct)}</strong><span>Using daily closing prices</span></div></div>
      <p class="claim-record-note">${esc(recordState(p).label)}. ${esc(recordState(p).note)}</p>
      ${p.pending_reasons?.length ? '<button class="pill-btn" data-claim-refresh>Refresh missing prices</button>' : ""}
      <p class="help">${count(p.vague, "assumed timeframe")} · ${count(p.unscorable, "unscored call")} · ${p.too_few ? "Small sample — fewer than 20 finished, distinct calls" : "Results only cover the posts you logged"} ${info("sample sizes", "samples", esc)}</p>
      <p class="help">Coverage: ${esc(p.from?.slice(0, 10) || "Unavailable")} to ${esc(p.through?.slice(0, 10) || "Unavailable")}</p>
      <p>By type: ${Object.entries(p.by_type).filter(([,v]) => v.total)
        .map(([k, v]) => `${k}: ${v.scored_independent ? `${v.hits} of ${v.scored_independent} hits` : "still tracking or unscored"}`)
        .join(" · ")}</p>
      <p>Your agents on these calls: ${p.agents.map((a) => `${esc(a.name)}: ${a.scored_independent ? `${a.hits} of ${a.scored_independent} hits` : "no completed directional results"}`).join(" · ") || "Not evaluated yet"}</p>
      <p class="help">Agent outcomes begin when evaluated; they are not backdated to the original post.</p>
      <p class="help">Linked handles: ${p.handles.map((h) => `${esc(h.author)} (${esc(h.platform)})`).join(" · ")}</p>
      <button class="text-button" data-claim-add data-person="${esc(id)}">Log a claim from another handle of this person</button></section>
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
  ) => `<div class="claim-rank-row"><strong>${name}</strong><span>${esc(recordState(p).label)}</span>
    <span>${p.scored_independent ? `${p.hits} of ${p.scored_independent} hits · ` : ""}${count(p.scorable, "testable post")} / ${count(p.independent, "distinct call")}</span></div>
    ${p.average_excess_pct == null ? `<p class="help">${esc(recordState(p).note)}</p>` : ""}`;
  return `<div class="claim-page-actions"><h3>Track records ${info("rankings", "samples", esc)}</h3><label>Sort <select id="claimRankSort">
    <option value="excess" ${sort === "excess" ? "selected" : ""}>Average result vs SPY</option><option value="hits" ${sort === "hits" ? "selected" : ""}>Success rate vs SPY</option>
    <option value="samples" ${sort === "samples" ? "selected" : ""}>Number of finished calls</option></select></label>${info("sorting metrics", "outcomes", esc)}</div>
    <section class="card"><h3>Baselines</h3>${data.agents.map((a) => row(a, esc(a.name)) + `<p class="help">${esc(a.note)} ${a.too_few ? "Too few to trust." : ""}</p>`).join("")}
    <div class="claim-rank-row"><strong>Doing nothing (SPY)</strong><span>0.00 pp</span><span>Comparison baseline</span></div>
    ${!data.agents.length ? '<p class="help">Agents appear after your first claim evaluation.</p>' : ""}</section>
    <section class="card"><h3>Ranked callers</h3>${ranked.map((p) => row(p, authorButton(p, esc))).join("") || '<p class="help">Nobody has 20 completed independent calls yet.</p>'}
      <details class="claim-too-few"><summary>Too few to rank (${few.length})</summary>${few.map((p) => row(p, authorButton(p, esc))).join("")}</details></section>
    <p class="help">Logged by you: may not include all their calls. Different evaluation times and samples are not a controlled head-to-head experiment.</p>`;
}
function evidenceChart(checks, esc) {
  const groups = [["Supported", "Supported", "var(--text-success)"], ["Contradicted", "Contradicted", "var(--text-danger)"], ["Unverifiable", "Needs evidence", "var(--secondary)"]];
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
  return `<section class="card claim-evidence-chart" aria-label="Evidence coverage"><div><h3>Evidence check</h3>
    <p class="help">Counts of the AI’s checks. Click a category to inspect it.</p>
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
export function claimDetail(r, esc) {
  const evaluations = r.evaluations,
    s = r.score;
  const checks = evaluations.flatMap((e) => e.checks);
  return `<div class="claim-page-actions"><button class="text-button" data-claim-tab="claims">← All claims</button>
    <button class="claim-info" data-claim-info="provenance" aria-label="Claim details">i</button></div>
    <section class="card claim-verdict"><div class="card-header"><h2>AI assessment</h2><button class="${evaluations.length ? "pill-btn" : "primary-pill"}" data-claim-evaluate="${esc(r.root_id)}">${evaluations.length ? "Evaluate again" : "Evaluate"}</button></div>
      ${evaluations.length ? evaluations.map((e) => `<div class="claim-ai-takeaway"><strong>${esc(e.agent)} · ${esc(e.stance)}</strong>
        <p>${esc({Agree:"The agent supports the author’s direction.",Disagree:"The agent takes the opposite view.",Unsure:"The agent has not backed or rejected this claim."}[e.stance])}</p>
        <details><summary>Why this verdict</summary><p>${esc(e.reason)}</p></details></div>`).join("") : '<p>Not evaluated yet. Choose Evaluate for an AI assessment.</p>'}
      <blockquote>${esc(r.quote)}</blockquote><div class="claim-card-meta">${authorButton(r, esc)}
      <span>Author’s record: ${r.person.scored_independent ? `${r.person.hits}/${r.person.scored_independent} completed independent hits` : "No completed calls yet"}${r.person.too_few ? " · too few to trust" : ""}</span></div>
    </section>
    <section class="card claim-outcome"><div class="claim-card-heading"><h3>Performance so far</h3>${status(s.status, esc)}</div>
      <div class="claim-kpis"><div><small>${esc(r.ticker)} return</small><strong>${pct(s.return_pct)}</strong></div>
      <div><small>SPY return</small><strong>${pct(s.benchmark_pct)}</strong></div>
      <div><small>Relative result vs SPY ${info("relative result", "outcomes", esc)}</small><strong>${s.excess_pct == null ? "Unavailable" : `${Number(s.excess_pct)>0?"+":""}${Number(s.excess_pct).toFixed(2)} pp`}</strong></div></div>
      <p class="help">${s.status === "Open" ? `Still tracking · ends ${esc(s.due)}` : `Tracking period ends ${esc(s.due)}`} · ${r.vague ? "Default timeframe; the author did not state one" : "Author’s stated timeframe"}</p>
      ${s.status === "Open" ? progress(r) : ""}<p class="help">Price data as of ${esc(s.as_of || "unavailable")}. This measures the call’s price performance; the AI assessment is above.</p>
      ${s.target_from_entry_pct != null ? `<p class="help">Target: ${pct(s.target_from_entry_pct)} from entry · ${pct(s.target_to_go_pct)} to go · ${s.target_touched == null ? "Touch coverage unavailable" : s.target_touched ? "Touched" : "Not touched in available bars"}</p>` : ""}
      ${r.stop != null ? `<p class="help">Stop: ${esc(s.stop_status)}</p>` : ""}
      ${r.benchmark && r.benchmark !== "SPY" ? `<p class="help">Stated benchmark ${esc(r.benchmark)}: ${pct(s.stated_excess_pct)} excess. Main track record uses SPY.</p>` : ""}
      ${s.reason ? `<p class="help">${esc(s.reason)}</p>` : ""}
    </section>
    ${evaluations.length ? evidenceChart(checks, esc) : ""}
    <section class="card claim-for-you ${r.portfolio.conflict ? "has-conflict" : ""}"><div><strong>For you${r.ticker ? " (" + esc(r.ticker) + ")" : ""}:</strong>
      ${esc(r.portfolio.text)}<p class="help">${r.portfolio.tax.map((t) => esc(t.text)).join(" · ")}</p></div>
      <div class="button-row"><button class="pill-btn" data-claim-watch="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Watch</button>
      <button class="pill-btn" data-claim-brief="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Open brief →</button></div></section>
    <div class="claim-page-actions"><h3>Detailed checks</h3></div>
    <div class="claim-detail-grid"><section class="card">${
      evaluations
        .map(
          (e, ei) => `<article class="claim-evaluation"><h3>${esc(e.agent)} · ${esc(e.stance)}</h3>
      ${e.checks
        .map(
          (c, ci) => `<div class="claim-check" data-check-verdict="${esc(c.verdict)}">${status(c.verdict, esc)}<div><p>${esc(c.explanation)}</p><small>${esc(c.kind)} · ${esc(c.quote)}</small>
      <p>${checkSources(c, r, ei, ci, esc)}</p></div></div>`,
        )
        .join("")}
      <h4>Technical check</h4><p>${esc(e.technical_read || "Unavailable")}</p><h4>Agent rationale</h4><p>${esc(e.reason)}</p>
      <p class="help">${e.horizon_count} ${esc(e.horizon_unit)} · stance starts ${esc(new Date(e.created).toLocaleString())}</p>
      ${e.score ? e.stance === "Unsure" ? '<p class="help">No performance score: the agent chose Unsure and made no directional prediction.</p>' :
        e.score.excess_pct == null ? `<p class="help">${status(e.score.status, esc, e.id)} ${esc(e.score.reason || "Waiting for the first price result.")}</p>` :
        `<p class="help">Agent’s price result: ${status(e.score.status, esc, e.id)} · ${points(e.score.excess_pct)} vs SPY · as of ${esc(e.score.as_of)}.</p>` : ""}
      <h4>Hype markers</h4><p>${e.hype.length ? e.hype.map((h) => "“" + esc(h) + "”").join(" · ") : "No quoted hype markers recorded."}</p></article>`,
        )
        .join("") ||
      '<p class="help">Choose Evaluate to compare the captured post with your saved facts and historical indicators.</p>'
    }</section>
      <section class="card claim-original"><h3>Original post</h3><dl>
      <dt>Author</dt><dd>${esc(r.author)} · ${esc(r.platform)}</dd><dt>Posted</dt><dd>${esc(new Date(r.posted_at).toLocaleString())}</dd>
      <dt>Call</dt><dd>${esc(r.ticker || "No ticker")} · ${esc(r.direction)}</dd><dt>Target</dt><dd>${r.target == null ? "Not stated" : esc(r.target) + (r.target_kind === "percent" ? "%" : " USD")}</dd>
      <dt>Horizon</dt><dd>${horizon(r)}</dd><dt>Entry</dt><dd>${s.entry ? esc(s.entry.at) + " · " + esc(s.entry.basis) : "Unavailable"}</dd>
      </dl><div class="button-row">${source(r, esc)} ${r.capture.image ? `<button class="pill-btn" data-claim-screenshot="${esc(r.capture_id)}">View screenshot</button>` : "<small>Screenshot not supplied</small>"}</div>
      <p class="help">${r.options_mode === "underlying" ? "Options claim — underlying only" : ""}</p>
      <button class="text-button" data-claim-correct="${esc(r.root_id)}">Correct saved fields</button></section></div>`;
}
export { pct, card };
