import { renderJobReviewers, jobRoles, roleStatus, roleName, duration } from "./job-review.js";
export function setupJobsUI({
  state,
  $,
  esc,
  button,
  api,
  markdown,
  showError,
  refresh,
  stopChart,
  writeRoute,
  openResearchRun,
}) {
  function jobActivity() {
    const byId = new Map(state.data.jobs.map((job) => [job.id, job]));
    for (const run of state.data.research_runs || []) if (!byId.has(run.id)) byId.set(run.id, run);
    for (const review of state.data.reviews.filter((record) => ["review", "portfolio_briefing", "claim_extract", "claim_evaluate"].includes(record.kind))) {
      const id = review.path.match(/-(\d{8}T\d{12}Z-[a-f0-9]+)\.md$/)?.[1];
      if (id && !byId.has(id)) byId.set(id, { ...review, id, status: "completed" });
    }
    const jobs = [...byId.values()]
      .filter((j) => ["review", "overview", "portfolio_briefing", "brief", "digest", "claim_extract", "claim_evaluate"].includes(j.kind))
      .sort((a, b) => b.created.localeCompare(a.created))
      .slice(0, 4);
    if (!jobs.length) return "";
    return (
      `<section class="card" aria-label="Research activity"><h2>Research activity</h2>` +
      "".concat(
        jobs
          .map(
            (j) =>
              `<div class="triage-row"><div><strong>` +
              "".concat(esc(j.ticker || "Portfolio")) +
              ` · ` +
              "".concat(esc(({portfolio_briefing:"Portfolio briefing",claim_extract:"Read public call",claim_evaluate:"Evaluate claim"})[j.kind] || j.kind)) +
              `</strong><small>` +
              "".concat(esc(j.status)) +
              ` · ` +
              "".concat(
                esc(
                  new Date(j.created).toLocaleString(undefined, {
                    dateStyle: "medium",
                    timeStyle: "medium",
                    timeZone: state.data.portfolio.settings.timezone,
                  }),
                ),
              ) +
              ` · ` +
              "".concat(esc(j.agent || "Saved review") + (j.model ? " · " + esc(j.model) : "")) +
              `</small></div>` +
              "".concat(
                button(
                  ["queued", "running"].includes(j.status) ? "View progress" : "View run",
                  "show-job",
                  `data-id="${esc(j.id)}"`,
                ),
              ) +
              `</div>`,
          )
          .join(""),
      ) +
      `</section>`
    );
  }
  async function openJob(id) {
    const job = await api("/api/job?id=" + encodeURIComponent(id));
    showJob(job).catch(showError);
  }
  async function showJob(job) {
    if (job.kind?.startsWith("claim_")) {
      document.dispatchEvent(new CustomEvent("holdview-claim-job", {detail:job}));
      return;
    }
    if (["brief", "review"].includes(job.kind)) {
      await openResearchRun(job);
      return;
    }
    const viewSeq = (state.jobViewSeq = (state.jobViewSeq || 0) + 1);
    state.job = job.id;
    state.view = "job";
    stopChart();
    writeRoute({ view: "job", id: job.id });
    const perspectives = ["brief", "review"].includes(job.kind);
    $("#mainContent").innerHTML =
      `<div class="card"><div class="job-strip"><h2>` +
      `${esc(({brief:"Investment brief",review:"Holding review",portfolio_briefing:"Portfolio briefing"})[job.kind] || job.kind)}` +
      ` · ` +
      `${esc(job.ticker || job.agent)}` +
      `</h2><div class="button-row">` +
      `${button("Home", "home")}` +
      `${button("Stop", "stop-job", `data-id="${job.id}"`)}` +
      `</div></div><div id="jobStatus" class="job-status progress-pulse shimmer-text">Starting…</div><p` +
      ` id="jobTiming" class="help"></p><div id="jobCompletion" ${perspectives ? "" : "hidden"}><progress aria-label="Completed agent responses" max="4" value="0"></progress><p class="help" id="jobSummary"></p></div><p` +
      ` id="reviewStages" class="job-stage-announcement" aria-live="polite"></p><div id="jobReviewers"` +
      ` class="job-reviewers"></div><details class="metadata job-activity-log" ${perspectives ? "hidden" : ""}><summary>Technical` +
      ` activity</summary><p>These events record tool use. Search queries and results were not` +
      ` recorded here; read the reviewers’ responses for findings and source links.</p><pre` +
      ` id="jobProgress" class="help"></pre></details><details class="job-live-draft" ` +
      `${perspectives ? "hidden" : ""}` +
      `><summary>Live draft · may change</summary><div id="jobDraft"` +
      ` class="markdown"></div></details></div>`;
    try { await pollJob(job.id, (j) => {
      const target = $("#jobStatus");
      if (target && state.job === j.id && state.jobViewSeq === viewSeq) {
        target.textContent = ["failed", "interrupted"].includes(j.status) ? j.error : j.status;
        const active = ["running", "queued"].includes(j.status);
        $("#jobTiming").textContent = active ? `Elapsed ${duration(Date.now() - new Date(j.created))} · ${j.last_event_at ? `Last agent update ${duration(Date.now() - new Date(j.last_event_at))} ago.` : "Waiting for the next provider update."} You can leave this page; the run continues.` : j.finished_at ? `Finished after ${duration(new Date(j.finished_at) - new Date(j.created))}` : "Run finished. Detailed timing was not recorded for this older run.";
        if (perspectives) {
          renderJobReviewers($("#jobReviewers"), j, { esc, button, markdown });
          const roles = jobRoles(j);
          const done = roles.filter((role) => ['Done', 'Skipped', 'Needs attention'].includes(roleStatus(j, role))).length;
          $("#jobCompletion progress").max = roles.length;
          $("#jobCompletion progress").value = done;
          $("#jobCompletion progress").setAttribute('aria-label', roles.includes('figures') ? 'Completed research steps' : 'Completed agent responses');
          $("#jobSummary").textContent = `${done} of ${roles.length} ${roles.includes('figures') ? 'research steps' : 'responses'} finished.` + (j.source_figures?.status === 'working' ? ` ${j.source_figures.message}` : active && roles.includes('bull') && roleStatus(j, j.kind === 'review' ? 'synthesis' : 'answer') === 'Waiting' ? " The final writer waits for all three perspectives." : '');
          $("#reviewStages").textContent = roles.map((role) => `${roleName(role, j)}: ${roleStatus(j, role)}`).join(" · ");
        }
        target.classList.toggle("progress-pulse", active);
        target.classList.toggle("shimmer-text", active);
        $("#jobProgress").textContent = j.progress.join("\n");
        if (!perspectives)
          $("#jobDraft").innerHTML = markdown(
            j.kind === "overview"
              ? j.text || "Ranking your holdings against the frozen facts…"
              : j.text ||
                  Object.entries(j.drafts)
                    .map(([role, text]) => "## " + role + "\n\n" + text)
                    .join("\n\n"),
          );
        if (!["queued", "running"].includes(j.status)) {
          $("#mainContent [data-action=stop-job]")?.remove();
          $("#jobStatus").insertAdjacentHTML(
            "afterend",
            j.path
              ? `<p>` +
                  `${
                    j.kind === "review"
                      ? button(
                          "Open review",
                          "open-review",
                          `data-symbol="${esc(j.ticker)}" data-path="${esc(j.path)}"`,
                          true,
                        )
                      : button(j.kind === "brief" ? "Open brief" : "Open saved result", "file", `data-path="${esc(j.path)}"`)
                  }` +
                  `</p>`
              : "",
          );
        }
      }
    }); } catch (error) {
      if (state.job === job.id && state.jobViewSeq === viewSeq && $("#jobStatus")) {
        $("#jobStatus").classList.remove("progress-pulse", "shimmer-text");
        $("#jobStatus").textContent = `Progress updates disconnected. The agent may still be running. ${error.message}`;
        $("#jobStatus").insertAdjacentHTML("afterend", button("Reconnect to progress", "show-job", `data-id="${esc(job.id)}"`));
      }
      return;
    }
    await refresh(false);
  }
  async function pollJob(id, onUpdate) {
    let job;
    do {
      job = await api("/api/job?id=" + encodeURIComponent(id));
      onUpdate(job);
      if (["queued", "running"].includes(job.status)) await new Promise((r) => setTimeout(r, 400));
    } while (["queued", "running"].includes(job.status));
    return job;
  }

  return { jobActivity, openJob, showJob, pollJob };
}
