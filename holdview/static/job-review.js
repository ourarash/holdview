import { reviewerInfo, reviewerIdentity } from "./reviewer-info.js";

const rendered = new WeakMap();

export function renderJobReviewers(target, job, { esc, button, markdown }) {
  if (job.kind !== "review") return;
  const models = new Set(job.models.map((model) => model.role));
  const signature = JSON.stringify([job.status, job.models, job.agent_calls, job.agent_instructions]);
  if (rendered.get(target) !== signature) {
    const expanded = new Set(
      [...target.querySelectorAll("details[open][data-info-key]")].map((detail) => detail.dataset.infoKey),
    );
    target.innerHTML = ["bull", "bear", "risk", "synthesis"]
      .map((role) => {
        const name = role === "synthesis" ? "Decision summary" : role[0].toUpperCase() + role.slice(1);
        const { agent, model } = reviewerIdentity(job, role);
        const status = models.has(role)
          ? "Done"
          : job.status === "cancelled"
            ? "Stopped"
            : ["failed", "completed"].includes(job.status)
              ? "Not completed"
              : job.status === "queued" || (role === "synthesis" && models.size < 3)
                ? "Waiting"
                : "Working";
        return (
          `<article class="job-reviewer"><div class="job-reviewer-heading"><h3>` +
          `${name}` +
          `</h3><span class="badge badge-neutral">` +
          `${status}` +
          `</span></div><p class="job-reviewer-model">` +
          `${esc(agent)}` +
          ` · ` +
          `${esc(model)}` +
          `</p>` +
          `${reviewerInfo({ record: job, role, esc, button })}` +
          `<details class="reviewer-draft" data-info-key="` +
          `${role}` +
          `-draft"><summary>` +
          `${models.has(role) ? "Read response" : "Live draft · may change"}` +
          `</summary><div data-job-draft="` +
          `${role}` +
          `" class="markdown"></div></details></article>`
        );
      })
      .join("");
    for (const detail of target.querySelectorAll("details[data-info-key]"))
      detail.open = expanded.has(detail.dataset.infoKey);
    rendered.set(target, signature);
  }
  for (const node of target.querySelectorAll("[data-job-draft]")) {
    const text = job.drafts[node.dataset.jobDraft] || "";
    if (node._draftText !== text) {
      node.innerHTML = markdown(
        text ||
          (models.has(node.dataset.jobDraft)
            ? "This response is in the saved review. Use Open review above to read it."
            : "No response yet."),
      );
      node._draftText = text;
    }
  }
}
