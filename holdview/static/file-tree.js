import { findingsTree } from "./findings-ui.js";
import { freshnessBadge } from "./file-freshness.js";

export function fileTree({ files, state, esc }) {
  const row = (file, raw = false) => {
    const fullName = raw ? file.name : file.title || file.name;
    let name = fullName, detail = "";
    if (!raw && file.group === "company") {
      for (const prefix of [`${file.tickers[0]} - `, `${file.tickers[0]} · `])
        if (name.startsWith(prefix)) name = name.slice(prefix.length);
      if (file.role === "pdf") {
        name = name.replace(/\.pdf$/i, "");
        const day = file.sort_date?.slice(0, 10);
        if (/^\d{4}-\d{2}-\d{2}$/.test(day || "")) {
          detail = day;
          for (const prefix of [`${day} - `, `Captured ${day} - `])
            if (name.startsWith(prefix)) name = name.slice(prefix.length);
          for (const suffix of [` - ${day}`, ` · ${day}`])
            if (name.endsWith(suffix)) name = name.slice(0, -suffix.length);
        }
      } else if (file.role === "review") detail = file.description || "";
    }
    return (
      `<div class="sidebar-file-row ` +
      `${file.older ? "is-older " : ""}${raw ? "" : "role-file-row"}` +
      `"><button class="tree-file" data-file="` +
      `${esc(file.path)}` +
      `" ` +
      `${!raw && file.role === "settings" ? 'data-settings-panel="true"' : ""}` +
      ` ` +
      `${["policy", "settings"].includes(file.role) ? `aria-label="${esc(fullName)}"` : !raw ? `aria-label="${esc(fullName)}${file.type === "md" ? " document" : ""}"` : ""}` +
      `><span class="tree-file-caption"><span class="tree-file-name">` +
      `${esc(name)}` +
      `</span>${detail ? `<span class="tree-file-detail">${esc(detail)}</span>` : ""}</span>${raw || file.type !== "md" || file.role === "capture" ? `<span class="tree-tag">${esc(file.type.toUpperCase())}</span>` : ""}</button>` +
      `${freshnessBadge(file, esc)}` +
      `<button class="sidebar-file-info" data-file-info="${esc(file.path)}" aria-label="About ${esc(fullName)}">i</button>` +
      `<button type="button" class="sidebar-row-more" data-file-menu="` +
      `${esc(file.path)}` +
      `" aria-label="More actions for ` +
      `${esc(fullName)}` +
      `" aria-haspopup="menu" aria-expanded="false">…</button></div>`
    );
  };
  const expanded = (key, fallback = false) =>
    state.expandedFileGroups?.has(key) ? state.expandedFileGroups.get(key) : fallback;
  const group = (key, label, content, open = false, aria = "") =>
    `<details data-tree-key="` +
    `${esc(key)}` +
    `" ` +
    `${expanded(key, open) ? "open" : ""}` +
    `><summary ` +
    `${aria ? `aria-label="${esc(aria)}"` : ""}` +
    `>` +
    `${label}` +
    `</summary>` +
    `${content}` +
    `</details>`;
  const list = (rows) => {
    const current = rows.filter((f) => !f.older),
      older = rows.filter((f) => f.older);
    return (
      current.map((f) => row(f)).join("") +
      (older.length
        ? `<details class="older-files" data-tree-key="older:` +
          `${esc(rows[0].group + ":" + rows[0].tickers.join(","))}` +
          `" ` +
          `${
            expanded("older:" + rows[0].group + ":" + rows[0].tickers.join(","), state.showOlder)
              ? "open"
              : ""
          }` +
          `><summary>Older (` +
          `${older.length}` +
          `)</summary>` +
          `${older.map((f) => row(f)).join("")}` +
          `</details>`
        : "")
    );
  };
  const homeNav = "";
  const controls = `<div class="tree-files-head"><span class="tree-files-label">Documents</span><div class="sidebar-view-switch" role="group" aria-label="File explorer view">${[
    ["role", "By role"],
    ["folders", "Folders"],
  ]
    .map(
      ([key, label]) =>
        `<button type="button" data-sidebar-mode="${key}" aria-pressed="${(state.sidebarMode || "role") === key}">${label}</button>`,
    )
    .join("")}</div></div>`;
  const topNav = homeNav + findingsTree(state, esc) + controls;
  if (state.sidebarMode === "folders") {
    const root = {};
    for (const file of files) {
      const parts = (file.location || file.path).split("/");
      let node = root;
      for (const part of parts.slice(0, -1)) node = node[part] ??= {};
      (node.$files ??= []).push(file);
    }
    function folders(node, path = "") {
      return (
        Object.keys(node)
          .filter((k) => k !== "$files")
          .sort()
          .map((name) => group("folder:" + path + name, esc(name), folders(node[name], path + name + "/")))
          .join("") + (node.$files || []).map((f) => row(f, true)).join("")
      );
    }
    return topNav + folders(root);
  }
  const session = new Set(state.data.portfolio.session.selected),
    companies = new Map();
  for (const f of files.filter((f) => f.group === "company")) {
    const symbol = f.tickers[0];
    if (!companies.has(symbol)) companies.set(symbol, []);
    companies.get(symbol).push(f);
  }
  const order = { brief: 0, review: 1, brief_proposal: 2, pdf: 3, capture_archive: 4, capture: 4 };
  const companyRows = [...companies]
    .sort(([a], [b]) => Number(session.has(b)) - Number(session.has(a)) || a.localeCompare(b))
    .map(([symbol, rows]) =>
      `<div class="tree-company-group">` + group(
        "company:" + symbol,
        esc(symbol),
        list(
          rows.sort(
            (a, b) => (order[a.role] ?? 8) - (order[b.role] ?? 8) || b.sort_date.localeCompare(a.sort_date) || Number(b.role === "capture_archive") - Number(a.role === "capture_archive"),
          ),
        ),
        false,
        "Files for " + symbol,
      ) + `<button class="tree-company-link" data-ticker="${esc(symbol)}" aria-label="Open ${esc(symbol)} workspace"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5 3h8v8M13 3 4 12"/></svg></button></div>`,
    )
    .join("");
  const research = files.filter((f) => f.group === "research");
  const subgroups = [
    ["Runs", research.filter((f) => ["overview", "digest", "weekly_batch"].includes(f.role))],
    [
      "Investigations",
      research.filter((f) => ["investigation", "signal", "brief_proposal"].includes(f.role)),
    ],
    [
      "Notes",
      research.filter(
        (f) =>
          ![
            "overview",
            "digest",
            "weekly_batch",
            "investigation",
            "signal",
            "brief_proposal",
            "pdf",
            "capture",
            "capture_archive",
          ].includes(f.role),
      ),
    ],
    ["General PDFs & .mhtml", research.filter((f) => ["pdf", "capture", "capture_archive"].includes(f.role))],
  ];
  const researchRows = subgroups
    .filter(([, rows]) => rows.length)
    .map(([label, rows]) =>
      group(
        "research:" + label,
        `${label} <span class="tree-folder-count">${rows.length}</span>`,
        list(rows.sort((a, b) => b.sort_date.localeCompare(a.sort_date))),
        ["Notes", "General PDFs & .mhtml"].includes(label),
      ),
    )
    .join("");
  const policy = files
    .filter((f) => f.group === "policy")
    .sort(
      (a, b) =>
        ({ policy: 0, settings: 2, playbook: 1 })[a.role] - { policy: 0, settings: 2, playbook: 1 }[b.role] ||
        a.title.localeCompare(b.title),
    );
  const imports = files.filter((f) => f.group === "imports");
  const importRows = [...new Set(imports.map((f) => f.broker))].sort().map((broker) => {
    const rows = imports.filter((f) => f.broker === broker).sort((a, b) => b.sort_date.localeCompare(a.sort_date));
    return group("imports:" + broker, `${esc(broker)} <span class="tree-folder-count">${rows.length}</span>`, list(rows), true);
  }).join("");
  const section = (key, title, count, bodyHtml) =>
    `<details class="tree-section-group" data-tree-key="${esc(key)}" ${expanded(key, true) ? "open" : ""}>` +
    `<summary class="tree-section-summary">${title}${count == null ? "" : ` <span class="tree-folder-count">${count}</span>`}</summary>` +
    `${bodyHtml}</details>`;
  return (
    topNav +
    (`<section class="tree-role-section" aria-label="Holdings">${section(
      "section:holdings",
      "Holdings",
      companies.size || null,
      companyRows || '<p class="tree-empty">No holding documents yet.</p>',
    )}</section><section class="tree-role-section" aria-label="Research & Notes">${section(
      "section:research",
      "Research &amp; Notes",
      research.length || null,
      researchRows || '<p class="tree-empty">Create a note or add research.</p>',
    )}</section>${imports.length ? `<section class="tree-role-section" aria-label="Imported originals"><div class="hv-imports-tree-wrap">${section(
      "section:imports",
      "Imported originals",
      null,
      importRows,
    )}<button type="button" class="text-button tree-section-action" data-action="import-history">History</button></div></section>` : ""}<section class="tree-role-section" aria-label="Policy & Setup"><h3>Policy &` +
      ` Setup</h3>` +
      `${policy.map((f) => row(f)).join("")}` +
      `</section>`) +
    (state.showDataFiles
      ? group(
          "data",
          "Workspace data",
          files
            .filter((f) => f.group === "data")
            .map((f) => row(f, true))
            .join(""),
          true,
        )
      : "")
  );
}
