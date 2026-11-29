const pct = (v) =>
  v == null
    ? "Unavailable"
    : `${Number(v) > 0 ? "+" : ""}${Number(v).toFixed(2)}%`;
const status = (s, esc) =>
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
  `${r.horizon_count} ${r.horizon_unit}${r.vague ? " · default, vague" : ""}`;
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
    <span class="claim-card-heading"><strong>${esc(r.ticker || "No ticker")} · ${esc(r.direction)}${r.target ? " → " + esc(r.target) + (r.target_kind === "percent" ? "%" : " USD") : ""}</strong>
    ${status(r.score.status, esc)}</span><span class="claim-quote-preview">${esc(r.quote)}</span></button>
    <div class="claim-card-meta">${authorButton(r, esc)} ${source(r, esc)}</div>
    <div class="claim-card-meta"><span>${esc(r.type)} · ${horizon(r)}</span>${r.score.status === "Open" ? progress(r) : pct(r.score.excess_pct)}</div>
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
    `<h3>People you track</h3><p class="help">Logged by you: may not include all their calls.</p><div class="claim-list">` +
    (data.people
      .map(
        (
          p,
        ) => `<button class="claim-list-card claim-person-card" data-claim-person="${esc(p.id)}">
      <span class="claim-card-heading"><strong>${esc(p.author)} · ${esc(p.platform)}</strong><span>${pct(p.average_excess_pct)} vs SPY</span></span>
      <span>${p.total} claims · ${p.scorable} scorable · ${p.independent} independent · ${p.unscorable} unscorable</span>
      <small>${p.hits}/${p.scored_independent} completed independent hits${p.too_few ? " · Too few to trust" : ""}</small>
      <small>${esc(p.coverage)}</small></button>`,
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
    const label = `${d.date} · ${d.ticker || "No ticker"} · ${d.status} · ${pct(d.excess_pct)}`;
    const attrs = `tabindex="0" role="button" aria-label="${esc(label)}" data-claim-detail="${esc(d.claim_id)}"`;
    if (d.scored || (d.status === "Open" && d.value != null))
      return `<circle ${attrs} cx="${x(d)}" cy="${y(Number(d.value))}" r="5"
      fill="${d.scored ? (d.status === "Hit" ? "var(--text-success)" : "var(--text-danger)") : "var(--surface-card)"}"
      stroke="${d.scored ? "none" : "var(--secondary)"}" stroke-width="2"><title>${esc(label)}</title></circle>`;
    return `<path ${attrs} d="M ${x(d)} ${y(0) - 4} v 8" stroke="var(--text-muted)" stroke-width="2"><title>${esc(label)}</title></path>`;
  };
  return `<section class="card claim-person-chart"><h3>Cumulative excess vs SPY ${info("cumulative chart", "chart", esc)}</h3>
    <p class="help">Completed independent calls only · percentage points, not a portfolio return.</p>
    <svg viewBox="0 0 ${width} ${height}" role="group" aria-label="Person claim outcomes">
      <line x1="${left}" y1="${y(0)}" x2="${width - right}" y2="${y(0)}" stroke="var(--border-strong)" stroke-dasharray="4 4"/>
      <text x="4" y="${y(0) + 4}">0%</text><text x="4" y="${top + 5}">${high.toFixed(1)}%</text>
      <text x="4" y="${height - bottom}">${low.toFixed(1)}%</text>
      <path class="claim-scored-line" d="${line}" fill="none" stroke="var(--secondary)" stroke-width="2"/>
      ${pts.map(mark).join("")}
      ${pts.length ? `<text x="${left}" y="${height - 10}">${esc(pts[0].date)}</text><text x="${width - right}" y="${height - 10}" text-anchor="end">${esc(pts.at(-1).date)}</text>` : ""}
    </svg><div class="claim-chart-legend"><span style="color:var(--text-success)">●</span> Hit · <span style="color:var(--text-danger)">●</span> Miss · ○ Open (interim) · | Unscorable / repeated / unavailable</div>
    ${!pts.some((d) => d.scored) ? '<p class="help">No completed independent calls yet; there is no cumulative line.</p>' : ""}</section>`;
}
export function personPage(data, id, esc) {
  const p = data.people.find((p) => p.id === id);
  if (!p) return "<p>Person unavailable.</p>";
  const rows = data.claims.filter((r) => r.person_id === id);
  return `<button class="text-button" data-claim-tab="people">← All people</button><h2>${esc(p.author)} <small>${esc(p.platform)}</small></h2>
    <p class="help">${esc(p.coverage)} ${info("coverage", "samples", esc)}</p>
    ${personChart(p, esc)}<section class="card"><div class="claim-kpis">
      <div><small>Claims</small><strong>${p.total}</strong><span>${p.scorable} scorable · ${p.independent} independent</span></div>
      <div><small>Hit rate vs SPY</small><strong>${p.hits}/${p.scored_independent}</strong><span>Completed independent calls</span></div>
      <div><small>Average excess</small><strong>${pct(p.average_excess_pct)}</strong></div>
      <div><small>Average max drawdown · daily closes</small><strong>${pct(p.average_drawdown_pct)}</strong></div></div>
      <p class="help">${p.vague} vague · ${p.unscorable} unscorable · ${p.too_few ? "Too few to trust (< 20 completed independent calls)" : "Historical sample; selection bias remains"} ${info("sample sizes", "samples", esc)}</p>
      <p class="help">Coverage: ${esc(p.from?.slice(0, 10) || "Unavailable")} to ${esc(p.through?.slice(0, 10) || "Unavailable")}</p>
      <p>By type: ${Object.entries(p.by_type)
        .map(([k, v]) => `${k} ${v.hits}/${v.scored_independent}`)
        .join(" · ")}</p>
      <p>Your agents on these calls: ${p.agents.map((a) => `${esc(a.name)} ${a.hits}/${a.scored_independent} independent hits`).join(" · ") || "Not evaluated yet"}</p>
      <p class="help">Agent outcomes begin when evaluated; they are not backdated to the original post.</p>
      <p class="help">Linked handles: ${p.handles.map((h) => `${esc(h.author)} (${esc(h.platform)})`).join(" · ")}</p>
      <button class="text-button" data-claim-add data-person="${esc(id)}">Log a claim from another handle of this person</button></section>
    <div class="claim-page-actions"><h3>Calls</h3><label>Sort <select id="claimPersonSort"><option value="newest">Newest first</option><option value="excess">Excess return</option></select></label></div>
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
  ) => `<div class="claim-rank-row"><strong>${name}</strong><span>${pct(p.average_excess_pct)}</span>
    <span>${p.hits}/${p.scored_independent} hits · ${p.scorable} raw / ${p.independent} independent</span></div>`;
  return `<div class="claim-page-actions"><h3>Track records ${info("rankings", "samples", esc)}</h3><label>Sort <select id="claimRankSort">
    <option value="excess" ${sort === "excess" ? "selected" : ""}>Average excess</option><option value="hits" ${sort === "hits" ? "selected" : ""}>Hit rate</option>
    <option value="samples" ${sort === "samples" ? "selected" : ""}>Completed calls</option></select></label></div>
    <section class="card"><h3>Baselines</h3>${data.agents.map((a) => row(a, esc(a.name)) + `<p class="help">${esc(a.note)} ${a.too_few ? "Too few to trust." : ""}</p>`).join("")}
    <div class="claim-rank-row"><strong>Doing nothing (SPY)</strong><span>0.00% excess</span><span>Benchmark · no sample count</span></div>
    ${!data.agents.length ? '<p class="help">Agents appear after your first claim evaluation.</p>' : ""}</section>
    <section class="card"><h3>Ranked callers</h3>${ranked.map((p) => row(p, authorButton(p, esc))).join("") || '<p class="help">Nobody has 20 completed independent calls yet.</p>'}
      <details class="claim-too-few"><summary>Too few to rank (${few.length})</summary>${few.map((p) => row(p, authorButton(p, esc))).join("")}</details></section>
    <p class="help">Logged by you: may not include all their calls. Different evaluation times and samples are not a controlled head-to-head experiment.</p>`;
}
export function claimDetail(r, esc) {
  const evaluations = r.evaluations,
    s = r.score;
  const checks = evaluations.flatMap((e) => e.checks);
  return `<div class="claim-page-actions"><button class="text-button" data-claim-tab="claims">← All claims</button>
    <button class="claim-info" data-claim-info="provenance" aria-label="Claim details">i</button></div>
    <section class="card claim-verdict"><blockquote>${esc(r.quote)}</blockquote><div class="claim-verdict-line">
      <span>Agents: ${evaluations.length ? evaluations.map((e) => `${esc(e.agent)} ${esc(e.stance)}`).join(" · ") : "Not evaluated"}</span>
      <span>${authorButton(r, esc)} ${r.person.hits}/${r.person.scored_independent} vs SPY${r.person.too_few ? " · too few to trust" : ""}</span>
      <strong>${pct(s.excess_pct)} vs SPY</strong><small>As of ${esc(s.as_of || "unavailable")}</small>${s.status === "Open" ? progress(r) : ""}${status(s.status, esc)}
      <span>${checks.filter((c) => c.verdict === "Contradicted").length} contradicted · ${checks.filter((c) => c.verdict === "Unverifiable").length} unverifiable · ${evaluations.reduce((n, e) => n + e.hype.length, 0)} hype</span>
    </div>${s.target_from_entry_pct != null ? `<p class="help">Target: ${pct(s.target_from_entry_pct)} from entry · ${pct(s.target_to_go_pct)} to go · ${s.target_touched == null ? "Touch coverage unavailable" : s.target_touched ? "Touched" : "Not touched in available bars"}</p>` : ""}
    ${r.stop != null ? `<p class="help">Stop: ${esc(s.stop_status)}</p>` : ""}
    ${r.benchmark && r.benchmark !== "SPY" ? `<p class="help">Stated benchmark ${esc(r.benchmark)}: ${pct(s.stated_excess_pct)} excess · ${s.stated_hit == null ? "Unavailable" : s.stated_hit ? "Hit" : "Miss"}. Main track record uses SPY consistently.</p>` : ""}
    ${s.reason ? `<p class="help">${esc(s.reason)}</p>` : ""}</section>
    <section class="card claim-for-you ${r.portfolio.conflict ? "has-conflict" : ""}"><div><strong>For you${r.ticker ? " (" + esc(r.ticker) + ")" : ""}:</strong>
      ${esc(r.portfolio.text)}<p class="help">${r.portfolio.tax.map((t) => esc(t.text)).join(" · ")}</p></div>
      <div class="button-row"><button class="pill-btn" data-claim-watch="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Watch</button>
      <button class="pill-btn" data-claim-brief="${esc(r.ticker)}" ${r.ticker ? "" : "disabled"}>Open brief →</button></div></section>
    <div class="claim-page-actions"><h3>Claim check</h3><button class="pill-btn" data-claim-evaluate="${esc(r.root_id)}">${evaluations.length ? "Evaluate again" : "Evaluate"}</button></div>
    <div class="claim-detail-grid"><section class="card">${
      evaluations
        .map(
          (
            e,
          ) => `<article class="claim-evaluation"><h3>${esc(e.agent)} · ${esc(e.stance)}</h3>
      ${e.checks
        .map(
          (
            c,
          ) => `<div class="claim-check">${status(c.verdict, esc)}<div><p>${esc(c.explanation)}</p><small>${esc(c.kind)} · ${esc(c.quote)}</small>
      <p>${c.sources.map((url) => (/^https?:\/\//.test(url) ? `<a href="${esc(url)}" target="_blank" rel="noopener">Source ↗</a>` : url.startsWith("research/") ? `<a href="${esc(url)}">Source</a>` : `<button class="text-button" data-file="${esc(url)}">Source</button>`)).join(" · ")}</p></div></div>`,
        )
        .join("")}
      <h4>Technical check</h4><p>${esc(e.technical_read || "Unavailable")}</p><h4>Agent rationale</h4><p>${esc(e.reason)}</p>
      <p class="help">${e.horizon_count} ${esc(e.horizon_unit)} · stance starts ${esc(new Date(e.created).toLocaleString())}</p>
      ${e.score ? `<p class="help">Agent outcome: ${status(e.score.status, esc)} · ${pct(e.score.excess_pct)} vs SPY · as of ${esc(e.score.as_of || "unavailable")}. ${esc(e.score.reason || "")}</p>` : ""}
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
