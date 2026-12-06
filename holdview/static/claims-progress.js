import { claimError } from "./claims-language.js";
// Real job state and elapsed time, without a made-up completion percentage.
export function claimProgress(root, { api, agent = "codex", model = "", kind = "claim_evaluate" }) {
  const started = Date.now();
  let latest, stopping = false;
  root.hidden = false;
  root.innerHTML = `<section class="claim-running" aria-label="Claim research progress">
    <div class="claim-running-heading"><strong class="shimmer-text" role="status" aria-live="polite">Preparing the evidence…</strong><span data-elapsed>0:00 elapsed</span></div>
    <progress aria-label="Research in progress"></progress>
    <p data-agent></p><p class="help" data-activity>Collecting the saved claim and available evidence.</p>
    <button type="button" class="pill-btn" data-stop disabled>Stop</button>
    <p class="help">You can close this window. Reopen the run from Home → Recent runs → Research activity.</p></section>`;
  const status = root.querySelector("[role=status]"), stop = root.querySelector("[data-stop]");
  const elapsed = () => {
    if (!root.isConnected) return clearInterval(timer);
    const seconds = Math.max(0, Math.floor((Date.now() - (Date.parse(latest?.created) || started)) / 1000));
    root.querySelector("[data-elapsed]").textContent = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")} elapsed`;
  };
  const timer = setInterval(elapsed, 1000);
  function update(job) {
    latest = job;
    const call = job?.active_call;
    const name = call?.agent || job?.agent || agent;
    const resolved = job?.models?.findLast((item) => item.agent === name && (!call || item.role === call.role));
    const selectedModel = call?.requested_model || resolved?.model || (!call ? model : "");
    root.querySelector("[data-agent]").textContent = `${name[0].toUpperCase() + name.slice(1)} · ${selectedModel || "Agent’s default model"}`;
    stop.disabled = !job?.id || stopping || !["queued", "running"].includes(job.status);
    const received = call ? !!job?.drafts?.[call.role]?.length : Object.values(job?.drafts || {}).some((text) => text.length);
    status.textContent = stopping ? "Stopping…" : !job ? "Preparing the evidence…" : job.status === "queued" ? "Waiting for the agent…" :
      job.stage === "research" ? "Researching outside sources…" : job.stage === "reading_sources" ? "Reading and saving sources…" :
      received ? kind === "claim_extract" ? "Receiving proposed claims…" : "Receiving the assessment…" : "Reviewing the evidence…";
    const activity = job?.progress?.at(-1);
    root.querySelector("[data-activity]").textContent = claimError(job?.error) ||
      (activity?.includes("webSearch") ? "Searching the web for original sources." : activity?.includes("webFetch") ? "Opening a source page." : activity) ||
      (received ? "A response is arriving. The result will be checked before it is saved." : job ? "No response received yet. The timer shows elapsed time, not percent complete." : "Collecting the saved claim and available evidence.");
    elapsed();
  }
  stop.onclick = async () => {
    stopping = true; update(latest);
    try { await api("/api/jobs/stop", { id: latest.id }); }
    catch (error) { stopping = false; update(latest); root.querySelector("[data-activity]").textContent = error.message; }
  };
  function finish(state, message = "") {
    clearInterval(timer);
    status.classList.remove("shimmer-text");
    stop.disabled = true;
    stop.hidden = true;
    root.querySelector("progress").hidden = true;
    status.textContent = state === "completed" ? kind === "claim_extract" ? "Prediction ready to check" : "Assessment saved" : ["stopped", "cancelled"].includes(state) ? "Stopped" : kind === "claim_extract" ? "Could not read this post" : "Could not finish the evaluation";
    root.querySelector("[data-activity]").textContent = message ? claimError(message) : ["stopped","cancelled"].includes(state)
      ? "You can start again when you’re ready." : state === "completed" ? "The saved result is ready to open." : "Try again. If this keeps happening, check the selected agent in the Agents menu.";
  }
  update(null);
  return { update, finish };
}
