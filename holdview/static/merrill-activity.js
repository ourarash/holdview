// Turns the collector's flat activity lines into one card per stock with a
// checklist, so it is obvious what finished, what is running now and what failed.

const SUMMARY = /^([A-Z0-9.\-]+): (\w+) · (\d+) imported · (\d+) (?:cached|already saved)$/;
const RESULT = /^([A-Z0-9.\-]+) · (.+?): (.+)$/;
const DONE_WORDS = {imported:"new", saved:"new", "already saved":"saved", "cached (no update)":"saved",
  "saved for review":"review", "discarded earlier":"saved"};
const STATUS_LABELS = {completed:"Done", needs_review:"To check", partial:"Incomplete", stopped:"Stopped", login_required:"Login needed",
  needs_attention:"Needs attention", site_unavailable:"Merrill unavailable", failed:"Failed"};

function stepFor(text) {
  let m;
  if ((m = text.match(/^Opening (\S+) Stock Story in Chrome$/))) return {key:"open", label:"Open Stock Story in Chrome"};
  if ((m = text.match(/^Scrolling through (\S+)/))) return {key:"scroll", label:"Load every chapter and report link"};
  if ((m = text.match(/^Downloading (\S+) · (.+) PDF$/))) return {key:"report:" + m[2], label:m[2] + " report", running:"Downloading PDF…"};
  if ((m = text.match(/^(?:Checking|Archiving) (?:the fully scrolled )?(\S+) Stock Story/))) return {key:"report:Stock Story", label:"Stock Story page (.mhtml)", running:"Saving a copy…"};
  return null;
}

// events: activity events in time order. Returns [{ticker, steps, summary}] where
// each step is {label, detail, state:"done"|"new"|"saved"|"error"|"running"|"stopped"}.
export function groupActivity(events) {
  const groups = [];
  let group = null;
  const loose = [];
  const flushLoose = () => {
    if (loose.length) groups.push({ticker:"", loose:loose.splice(0)});
  };
  for (const {text = ""} of events) {
    const start = text.match(/^Starting (\S+)$/);
    if (start) {
      flushLoose();
      group = {ticker:start[1], steps:[], summary:null};
      groups.push(group);
      continue;
    }
    if (!group) {loose.push(text); continue;}
    const summary = text.match(SUMMARY);
    if (summary && summary[1] === group.ticker) {
      group.summary = {status:summary[2], imported:+summary[3], unchanged:+summary[4]};
      continue;
    }
    const step = stepFor(text);
    if (step) {
      const existing = group.steps.find(s => s.key === step.key);
      if (existing) Object.assign(existing, {state:"running", detail:step.running || ""});
      else group.steps.push({...step, state:"running", detail:step.running || ""});
      continue;
    }
    const result = text.match(RESULT);
    if (result && result[1] === group.ticker) {
      const key = "report:" + result[2];
      const outcome = DONE_WORDS[result[3]];
      let target = group.steps.find(s => s.key === key);
      if (!target) {
        target = {key, label:result[2] === "Stock Story" ? "Stock Story page (.mhtml)" : result[2] + " report"};
        group.steps.push(target);
      }
      target.state = outcome || "error";
      target.detail = outcome === "new" ? (result[2] === "Stock Story" ? "Saved" : "New report imported")
        : outcome === "review" ? "Saved for you to check · see below"
        : result[3] === "discarded earlier" ? "Discarded earlier · skipped"
        : outcome === "saved" ? "Already saved · no update" : result[3];
      continue;
    }
    group.steps.push({key:"note:" + group.steps.length, label:text, state:"running", detail:""});
  }
  flushLoose();
  return groups;
}

// Fill in states that can only be known from position: earlier steps finished,
// the latest step is running only while the collection is still active.
export function settleActivity(groups, {active, currentTicker}) {
  const last = groups.findLast(g => g.ticker);
  for (const group of groups) {
    if (!group.ticker) continue;
    const isLive = active && group === last && !group.summary && (!currentTicker || currentTicker === group.ticker);
    group.steps.forEach((step, index) => {
      if (step.state !== "running") return;
      const latest = index === group.steps.length - 1;
      if (isLive && latest) return;
      if (!latest || ["completed", "needs_review"].includes(group.summary?.status)) {step.state = "done"; if (step.detail?.endsWith("…")) step.detail = ""; return;}
      step.state = "stopped";
      step.detail = group.summary ? STATUS_LABELS[group.summary.status] || "Did not finish" : "Did not finish";
    });
    group.live = isLive;
  }
  return groups;
}

export function renderActivity(groups, esc) {
  const icon = {done:"✓", new:"✓", saved:"✓", error:"!", review:"?", running:"", stopped:"–"};
  return groups.map(group => {
    if (!group.ticker) return group.loose.map(text => `<div class="merrill-activity"><span aria-hidden="true">↳</span><span>${esc(text)}</span></div>`).join("");
    const s = group.summary;
    const failed = group.steps.filter(step => step.state === "error").length;
    const toCheck = group.steps.filter(step => step.state === "review").length;
    const badge = group.live ? `<span class="merrill-run-badge is-live">Working</span>`
      : s ? `<span class="merrill-run-badge is-${s.status === "completed" ? "done" : "warn"}">${esc(STATUS_LABELS[s.status] || s.status)}</span>`
      : `<span class="merrill-run-badge is-warn">Interrupted</span>`;
    const counts = s ? [s.imported ? `${s.imported} new` : "", s.unchanged ? `${s.unchanged} already saved` : "", toCheck ? `${toCheck} to check` : "", failed ? `${failed} failed` : ""].filter(Boolean).join(" · ") || (s.status === "completed" ? "Nothing new" : "") : "";
    const steps = group.steps.map(step => `<li class="merrill-step is-${step.state}"${step.state === "running" ? ' aria-current="step"' : ""}>` +
      `<span class="merrill-step-icon" aria-hidden="true">${icon[step.state] ?? ""}</span>` +
      `<span class="merrill-step-label">${esc(step.label)}</span>` +
      (step.detail ? `<span class="merrill-step-detail">${esc(step.detail)}</span>` : "") + `</li>`).join("");
    return `<section class="merrill-run${group.live ? " is-live" : ""}" data-run-ticker="${esc(group.ticker)}">` +
      `<header><strong>${esc(group.ticker)}</strong>${badge}${counts ? `<small>${esc(counts)}</small>` : ""}</header>` +
      `<ol class="merrill-steps">${steps || (!group.live ? "" : `<li class="merrill-step is-running" aria-current="step"><span class="merrill-step-icon" aria-hidden="true"></span><span class="merrill-step-label">Starting…</span></li>`)}</ol></section>`;
  }).join("");
}
