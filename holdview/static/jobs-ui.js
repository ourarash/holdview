import { renderJobReviewers } from "./job-review.js";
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
}) {
  function jobActivity() {
    const byId = new Map(state.data.jobs.map((job) => [job.id, job]));
    for (const review of state.data.reviews.filter((record) => ["review", "claim_extract", "claim_evaluate"].includes(record.kind))) {
      const id = review.path.match(/-(\d{8}T\d{12}Z-[a-f0-9]+)\.md$/)?.[1];
      if (id && !byId.has(id)) byId.set(id, { ...review, id, status: "completed" });
    }
    const jobs = [...byId.values()]
      .filter((j) => ["review", "overview", "brief", "digest", "claim_extract", "claim_evaluate"].includes(j.kind))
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
              "".concat(esc(({claim_extract:"Read public call",claim_evaluate:"Evaluate claim"})[j.kind] || j.kind)) +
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
    const viewSeq = (state.jobViewSeq = (state.jobViewSeq || 0) + 1);
    state.job = job.id;
    state.view = "job";
    stopChart();
    writeRoute({ view: "job", id: job.id });
    $("#mainContent").innerHTML =
      `<div class="card"><div class="job-strip"><h2>` +
      `${esc(job.kind)}` +
      ` · ` +
      `${esc(job.ticker || job.agent)}` +
      `</h2><div class="button-row">` +
      `${button("Home", "home")}` +
      `${button("Stop", "stop-job", `data-id="${job.id}"`)}` +
      `</div></div><div id="jobStatus" class="job-status progress-pulse">Starting…</div><p` +
      ` id="reviewStages" class="help" aria-live="polite"></p><div id="jobReviewers"` +
      ` class="job-reviewers"></div><details class="metadata job-activity-log"><summary>Technical` +
      ` activity</summary><p>These events record tool use. Search queries and results were not` +
      ` recorded here; read the reviewers’ responses for findings and source links.</p><pre` +
      ` id="jobProgress" class="help"></pre></details><details class="job-live-draft" ` +
      `${job.kind === "review" ? "hidden" : ""}` +
      `><summary>Live draft · may change</summary><div id="jobDraft"` +
      ` class="markdown"></div></details></div>`;
    await pollJob(job.id, (j) => {
      const target = $("#jobStatus");
      if (target && state.job === j.id && state.jobViewSeq === viewSeq) {
        target.textContent = j.status === "failed" ? j.error : j.status;
        if (j.kind === "review") {
          renderJobReviewers($("#jobReviewers"), j, { esc, button, markdown });
          const done = new Set(j.models.map((m) => m.role));
          $("#reviewStages").textContent = ["bull", "bear", "risk", "synthesis"]
            .map(
              (role) =>
                (role === "synthesis" ? "Decision summary" : role[0].toUpperCase() + role.slice(1)) +
                ": " +
                (done.has(role)
                  ? "Done"
                  : j.status === "cancelled"
                    ? "Stopped"
                    : ["failed", "completed"].includes(j.status)
                      ? "Not completed"
                      : j.status === "queued" || (role === "synthesis" && done.size < 3)
                        ? "Waiting"
                        : "Working"),
            )
            .join(" · ");
        }
        target.classList.toggle("progress-pulse", ["running", "queued"].includes(j.status));
        $("#jobProgress").textContent = j.progress.join("\n");
        if (j.kind !== "review")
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
                      : button("Open saved result", "file", `data-path="${esc(j.path)}"`)
                  }` +
                  `</p>`
              : "",
          );
        }
      }
    });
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
