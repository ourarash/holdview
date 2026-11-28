// Proseview's row actions/context-menu pattern, adapted to Holdview documents.
export function setupFilesUI({
  state,
  api,
  esc,
  modal,
  toast,
  refresh,
  openFile,
  editFile,
  attach,
}) {
  const $ = (s) => document.querySelector(s);
  const menu = document.createElement("div");
  menu.id = "sidebarContextMenu";
  menu.className = "sidebar-action-menu sidebar-context-menu";
  menu.role = "menu";
  menu.hidden = true;
  document.body.append(menu);
  let anchor;
  function close() {
    menu.hidden = true;
    anchor?.setAttribute("aria-expanded", "false");
  }
  async function copy(text) {
    // Same clipboard fallback as Proseview for local/private browser contexts.
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const field = document.createElement("textarea");
      field.value = text;
      field.style.cssText = "position:fixed;opacity:0";
      document.body.append(field);
      field.select();
      const copied = document.execCommand("copy");
      field.remove();
      if (!copied) throw Error("Clipboard unavailable. Path: " + text);
    }
    toast("Copied path");
    anchor?.focus();
  }
  async function rename(file) {
    const info = await api(
        "/api/files/info?path=" + encodeURIComponent(file.path),
      ),
      report = state.data.research.find((d) => d.path === file.path);
    modal(
      info.report ? "Rename report" : "Rename file",
      `<form id="renameFileForm"><label class="form-field">${info.report ? "Report title" : "Filename"}<input name="name" aria-label="New filename" value="${esc(report?.name || file.name)}" required></label>${info.report ? '<p class="help">The original PDF path and saved page citations stay stable; this changes its displayed title.</p>' : ""}<button type="submit" class="primary-pill">Rename</button><div class="form-error" role="alert" hidden></div></form>`,
    );
    $("#renameFileForm").onsubmit = async (e) => {
      e.preventDefault();
      const form = e.target,
        button = form.querySelector("button");
      button.disabled = true;
      try {
        const result = await api("/api/files/rename", {
          path: file.path,
          name: form.elements.name.value,
          hash: info.hash,
        });
        state.attachments.forEach((a) => {
          if (a.path === file.path) a.path = result.path;
        });
        $("#modal").close();
        await refresh(false);
        render();
        if (state.file === file.path) await openFile(result.path);
        toast("Renamed");
      } catch (error) {
        form.querySelector(".form-error").hidden = false;
        form.querySelector(".form-error").textContent = error.message;
      } finally {
        button.disabled = false;
      }
    };
  }
  function newNote(content = "", name = "note.md") {
    modal(
      content ? "Duplicate as a note" : "New note",
      `<form id="newNoteForm"><label class="form-field">Filename<input name="name" aria-label="Note filename" value="${esc(name)}" required></label><p class="help">Markdown (.md) or plain text (.txt), saved in Notes.</p><button type="submit" class="primary-pill">Create note</button><div class="form-error" role="alert" hidden></div></form>`,
    );
    $("#newNoteForm").onsubmit = async (e) => {
      e.preventDefault();
      const form = e.target;
      try {
        const r = await api("/api/files/new", {
          name: form.elements.name.value,
          content,
        });
        $("#modal").close();
        await refresh(false);
        render();
        await editFile(r.path);
      } catch (error) {
        form.querySelector(".form-error").hidden = false;
        form.querySelector(".form-error").textContent = error.message;
      }
    };
  }
  function openMenu(file, button, point) {
    close();
    anchor = button;
    button.setAttribute("aria-expanded", "true");
    const actions = [["Open", () => openFile(file.path)]];
    if (file.editable) actions.push(["Edit", () => editFile(file.path)]);
    actions.push(["Mention in chat", () => attach({ path: file.path })]);
    if (file.type !== "pdf")
      actions.push([
        "Duplicate as note…",
        async () => {
          const data = await api(
            "/api/file?path=" + encodeURIComponent(file.path),
          );
          newNote(data.content, file.name.replace(/\.[^.]+$/, "") + " copy.md");
        },
      ]);
    actions.push([
      "Download",
      () => {
        const a = document.createElement("a");
        a.href = "/api/files/raw?path=" + encodeURIComponent(file.path);
        a.download =
          state.data.research.find((d) => d.path === file.path)?.name ||
          file.name;
        a.click();
      },
    ]);
    actions.push(
      [
        "Copy path",
        async () =>
          copy(
            (await api("/api/files/info?path=" + encodeURIComponent(file.path)))
              .absolute_path,
          ),
      ],
      ["Copy relative path", () => copy(file.path)],
    );
    if (!state.data.remote?.enabled)
      actions.push([
        "Reveal in Finder",
        () => api("/api/files/reveal", { path: file.path }),
      ]);
    if (file.renameable || file.report)
      actions.push([
        file.report ? "Rename report…" : "Rename…",
        () => rename(file),
      ]);
    menu.replaceChildren(
      ...actions.map(([label, action]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.role = "menuitem";
        b.className = "sidebar-menu-button";
        b.textContent = label;
        b.onclick = () => {
          close();
          Promise.resolve()
            .then(action)
            .catch((e) => toast(e.message));
        };
        return b;
      }),
    );
    menu.hidden = false;
    const rect = button.getBoundingClientRect();
    menu.style.left =
      Math.max(
        8,
        Math.min(point?.x || rect.right - 8, innerWidth - menu.offsetWidth - 8),
      ) + "px";
    menu.style.top =
      Math.max(
        8,
        Math.min(point?.y || rect.bottom, innerHeight - menu.offsetHeight - 8),
      ) + "px";
    menu.querySelector("button").focus();
  }
  function render() {
    close();
    const reports = new Map(state.data.research.map((r) => [r.path, r]));
    for (const source of state.data.web_sources || [])
      reports.set(source.context, {
        name: source.name + " · prepared source note",
      });
    const files = state.data.files.filter(
      (f) => !f.path.includes("evidence-") && !f.path.includes("history-"),
    );
    const internal = (f) =>
      f.type === "csv" ||
      ["CLAUDE.md", "settings.md", "DEMO.md"].includes(f.path) ||
      /^(snapshots|exports|prices|filings)\//.test(f.path);
    const visible = files.filter((f) => state.showDataFiles || !internal(f));
    const groups = {};
    for (const f of visible) {
      const group = internal(f)
        ? "Workspace data"
        : f.path === "AGENTS.md"
          ? "Policy"
          : !f.path.includes("/")
            ? "Notes"
            : {
                research: "Research",
                briefs: "Briefs",
                notes: "Notes",
                reviews: "Reviews",
                digests: "Digests",
                chats: "Conversations",
                journal: "Journal",
                investigations: "Investigations",
                signals: "Signals",
                sources: "Site playbooks",
              }[f.path.split("/")[0]] || "Notes";
      (groups[group] ??= []).push(f);
    }
    $("#fileTree").innerHTML = Object.entries(groups)
      .map(
        ([group, rows]) =>
          `<details ${["Research", "Briefs", "Notes", "Policy"].includes(group) ? "open" : ""}><summary>${esc(group)}<span class="tree-folder-count">${rows.length}</span></summary>${rows
            .map((f) => {
              const name = reports.get(f.path)?.name || f.name;
              return `<div class="sidebar-file-row"><button class="tree-file" data-file="${esc(f.path)}" title="${esc(name)}"><span class="tree-file-name">${esc(name)}</span><span class="tree-tag">${f.type.toUpperCase()}</span></button><button type="button" class="sidebar-row-more" data-file-menu="${esc(f.path)}" aria-label="More actions for ${esc(name)}" aria-haspopup="menu" aria-expanded="false">…</button></div>`;
            })
            .join("")}</details>`,
      )
      .join("");
    $("#workspaceLabel").textContent = state.data.workspace.split("/").pop();
    $("#workspaceLabel").title = state.data.workspace;
    if (!$("#showDataFiles")) {
      const b = document.createElement("button");
      b.id = "showDataFiles";
      b.className = "sidebar-footer-link";
      b.onclick = () => {
        state.showDataFiles = !state.showDataFiles;
        render();
      };
      $(".sidebar-footer").append(b);
    }
    $("#showDataFiles").textContent = state.showDataFiles
      ? "Hide data files"
      : "Show data files";
  }
  $("#fileTree").addEventListener("click", (e) => {
    const b = e.target.closest("[data-file-menu]");
    if (!b) return;
    e.preventDefault();
    e.stopPropagation();
    const file = state.data.files.find((f) => f.path === b.dataset.fileMenu);
    if (file) openMenu(file, b);
  });
  $("#fileTree").addEventListener("contextmenu", (e) => {
    const b = e.target.closest("[data-file]");
    if (!b) return;
    e.preventDefault();
    const file = state.data.files.find((f) => f.path === b.dataset.file);
    const anchor = b.parentElement.querySelector("[data-file-menu]");
    if (file && anchor) openMenu(file, anchor, { x: e.clientX, y: e.clientY });
  });
  document.addEventListener("click", (e) => {
    if (!menu.contains(e.target) && !e.target.closest("[data-file-menu]"))
      close();
  });
  document.addEventListener("keydown", (e) => {
    if (menu.hidden) return;
    const buttons = [...menu.querySelectorAll("button")],
      index = buttons.indexOf(document.activeElement);
    if (e.key === "Escape") {
      close();
      anchor?.focus();
    }
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      buttons[
        (index + (e.key === "ArrowDown" ? 1 : -1) + buttons.length) %
          buttons.length
      ].focus();
    }
  });
  return { render, newNote };
}
