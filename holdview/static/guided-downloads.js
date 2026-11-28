const statusLabels = {
  missing: "To get",
  received: "Received ✓",
  needs_check: "Needs a check",
  confirm_pdf: "Confirm PDF first",
};
export function guidedChecklist({ inbox, esc, button }) {
  const guidance = inbox.guidance;
  if (!guidance) return "";
  return (
    `<section class="guided-downloads" aria-label="Download checklist"><h3>Download checklist</h3>` +
    "".concat(
      guidance.items
        .map(
          (item) =>
            `<div class="triage-row" data-checklist-id="` +
            "".concat(esc(item.id)) +
            `"><div><strong>` +
            "".concat(esc(item.label)) +
            `</strong>` +
            "".concat(item.files.length ? `<small>${esc(item.files.join(" · "))}</small>` : "") +
            `</div><span class="badge ` +
            "".concat(item.status === "received" ? "badge-success" : "badge-neutral") +
            `">` +
            "".concat(esc(statusLabels[item.status])) +
            `</span></div>`,
        )
        .join("") || '<p class="help">No routine exports are missing.</p>',
    ) +
    `<p class="help">Received files still need the import preview below. PDFs need your confirmation` +
    ` before they count as evidence.</p><div class="button-row">` +
    `${guidance.playbooks
      .filter((book) => !book.error)
      .map((book) =>
        button(
          "Copy instructions for Claude · " + esc(book.title),
          "copy-download-instructions",
          `data-site="${esc(book.site)}"`,
        ),
      )
      .join("")}` +
    `</div><div id="copiedDownloadInstructions"></div><details class="metadata"><summary>Site` +
    ` playbooks</summary><p class="help">Edit the local steps and specific page allowlist. New sites` +
    ` start in inbox-only mode.</p>` +
    "".concat(
      guidance.playbooks
        .map(
          (book) =>
            `<div class="triage-row"><span>` +
            "".concat(esc(book.title)) +
            ` · ` +
            "".concat(esc(book.guided_navigation)) +
            "".concat(book.error ? `<small>${esc(book.error)}</small>` : "") +
            `</span>` +
            "".concat(button("Edit playbook", "edit", `data-path="${esc(book.path)}"`)) +
            `</div>`,
        )
        .join(""),
    ) +
    `${button("Add site playbook", "new-playbook")}` +
    `</details></section>`
  );
}

export async function copyInstructions({ api, site, esc, toast }) {
  const result = await api("/api/downloads/instructions", { site });
  let copied = false;
  try {
    await navigator.clipboard.writeText(result.text);
    copied = true;
  } catch {
    const area = document.createElement("textarea");
    area.value = result.text;
    area.style.cssText = "position:fixed;opacity:0";
    document.querySelector("#modalBody").append(area);
    area.select();
    copied = document.execCommand("copy");
    area.remove();
  }
  const panel = document.querySelector("#copiedDownloadInstructions");
  if (panel)
    panel.innerHTML =
      `<details open><summary>` +
      `${copied ? "Copied instructions" : "Select and copy these instructions"}` +
      `</summary><textarea readonly aria-label="Download instructions" rows="12">` +
      `${esc(result.text)}` +
      `</textarea></details>`;
  toast(copied ? "Copied · paste into Claude with browser access" : "Instructions ready to copy");
}
