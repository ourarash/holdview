import { sizeText, factsTable } from "./ui-format.js";
import { fileTree } from "./file-tree.js";
import { listCardSkeleton } from "./skeletons.js";

// Proseview's row actions/context-menu pattern, adapted to Holdview documents.
export function setupFilesUI({ state, api, esc, modal, toast, refresh, openFile, editFile, attach }) {
  const $ = (s) => document.querySelector(s);
  const menu = document.createElement("div");
  menu.id = "sidebarContextMenu";
  menu.className = "sidebar-action-menu sidebar-context-menu";
  menu.role = "menu";
  menu.hidden = true;
  document.body.append(menu);
  let anchor, pendingRender = false;
  function close() {
    menu.hidden = true;
    anchor?.setAttribute("aria-expanded", "false");
    if (pendingRender) {
      pendingRender = false;
      queueMicrotask(() => render());
    }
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
    const info = await api("/api/files/info?path=" + encodeURIComponent(file.path)),
      report = state.data.research.find((d) => d.path === file.path);
    modal(
      info.report ? "Rename report" : "Rename file",
      `<form id="renameFileForm"><label class="form-field">` +
        `${info.report ? "Report title" : "Filename"}` +
        `<input name="name" aria-label="New filename" value="` +
        `${esc(report?.name || file.name)}` +
        `" required></label>` +
        `${
          info.report
            ? '<p class="help">The original PDF path and saved page citations stay stable; this changes its displayed title.</p>'
            : ""
        }` +
        `<button type="submit" class="primary-pill">Rename</button><div class="form-error" role="alert"` +
        ` hidden></div></form>`,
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
      `<form id="newNoteForm"><label class="form-field">Filename<input name="name" aria-label="Note` +
        ` filename" value="` +
        `${esc(name)}` +
        `" required></label><p class="help">Markdown (.md) or plain text (.txt), saved in` +
        ` Notes.</p><button type="submit" class="primary-pill">Create note</button><div` +
        ` class="form-error" role="alert" hidden></div></form>`,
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
  function reportDetails(file) {
    const report = state.data.research.find((r) => r.path === file.path);
    if (!report) throw Error("Choose an indexed research PDF.");
    modal(
      "Correct report details",
      `<form id="reportDetails"><p>` +
        `${esc(report.name)}` +
        `</p><p class="help">Holdview read these from the report's first page. Change them only if one is wrong:` +
        ` they decide which stock the report is filed under, its date, and which newer report replaces it.` +
        ` The PDF itself is never changed. Leave a value blank if the report doesn't state it.</p><label` +
        ` class="form-field">Ticker(s)<input name="tickers" value="` +
        `${esc(report.tickers || file.tickers?.join(",") || "")}` +
        `" placeholder="For example: ORCL"></label><label class="form-field">Report date<input` +
        ` name="report_date" type="date" value="` +
        `${esc(report.report_date || "")}` +
        `"></label><details><summary>Publisher and report series <span` +
        ` class="muted">optional</span></summary><p class="help">Used to compare like-for-like reports.` +
        ` Different report series stay separate.</p><label class="form-field">Publisher<input` +
        ` name="provider" value="` +
        `${esc(report.provider || "")}` +
        `" placeholder="For example: CFRA"></label><label class="form-field">Report series / type<input` +
        ` name="report_type" value="` +
        `${esc(report.report_type || "")}` +
        `" placeholder="For example: Stock Report"></label></details><label class="setup-confirm"><input` +
        ` name="confirmed" type="checkbox" required> I checked these details against the` +
        ` report.</label><button class="primary-pill" type="submit">Save report details</button><p` +
        ` class="form-error" role="alert" hidden></p></form>`,
    );
    const form = $("#reportDetails");
    form.onsubmit = async (e) => {
      e.preventDefault();
      const submit = form.querySelector("[type=submit]");
      submit.disabled = true;
      try {
        await api("/api/research/details", {
          ...Object.fromEntries(new FormData(form)),
          path: file.path,
          hash: report.hash,
          confirmed: form.elements.confirmed.checked,
        });
        $("#modal").close();
        await refresh();
        toast("Report details saved; PDF unchanged");
      } catch (error) {
        const node = form.querySelector(".form-error");
        node.hidden = false;
        node.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
    };
  }
  function openMenu(file, button, point) {
    close();
    anchor = button;
    button.setAttribute("aria-expanded", "true");
    const actions = [["Open", () => openFile(file.path)]];
    if (file.role === "capture_archive") actions.push(["Read extracted text", () => openFile(file.capture_context)]);
    if (file.role === "capture") actions.push(["View original page", () => openFile(file.capture_archive)]);
    if (file.report) actions.push(["Report details…", () => reportDetails(file)]);
    if (file.editable) actions.push(["Edit", () => editFile(file.path)]);
    actions.push(["Mention in chat", () => attach({ path: file.role === "capture_archive" ? file.capture_context : file.path })]);
    if (file.type !== "pdf" && file.role !== "capture_archive")
      actions.push([
        "Duplicate as note…",
        async () => {
          const data = await api("/api/file?path=" + encodeURIComponent(file.path));
          newNote(data.content, file.name.replace(/\.[^.]+$/, "") + " copy.md");
        },
      ]);
    actions.push([
      "Download",
      () => {
        const a = document.createElement("a");
        a.href = (file.role === "capture_archive" ? "/api/research/archive?path=" : "/api/files/raw?path=") + encodeURIComponent(file.path);
        a.download = state.data.research.find((d) => d.path === file.path)?.name || file.name;
        a.click();
      },
    ]);
    actions.push(
      [
        "Copy path",
        async () => copy((await api("/api/files/info?path=" + encodeURIComponent(file.path))).absolute_path),
      ],
      ["Copy relative path", () => copy(file.location || file.path)],
    );
    if (!state.data.remote?.phone && !location.hostname.endsWith(".ts.net"))
      actions.push(["Reveal in Finder", () => api("/api/files/reveal", { path: file.path })]);
    if (file.renameable || file.report)
      actions.push([file.report ? "Rename report…" : "Rename…", () => rename(file)]);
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
      Math.max(8, Math.min(point?.x || rect.right - 8, innerWidth - menu.offsetWidth - 8)) + "px";
    menu.style.top =
      Math.max(8, Math.min(point?.y || rect.bottom, innerHeight - menu.offsetHeight - 8)) + "px";
    menu.querySelector("button").focus();
  }
  function render({background = false} = {}) {
    if (background && !menu.hidden) { pendingRender = true; return; }
    pendingRender = false;
    close();
    state.expandedFileGroups ??= new Map();
    for (const group of document.querySelectorAll("#fileTree details[data-tree-key]"))
      state.expandedFileGroups.set(group.dataset.treeKey, group.open);
    state.sidebarMode ??= localStorage.getItem("holdview-sidebar-mode") || "role";
    const loading = state.data.deferred?.includes("files");
    $("#fileTree").setAttribute("aria-busy", String(Boolean(loading)));
    $("#fileTree").innerHTML = (state.data.file_scan_error ? '<p class="help" role="status">Files could not be updated. Refresh to retry.</p>' : "") +
      (loading && !state.data.files.length ? listCardSkeleton({ statusText: "Loading files…", rows: 5 }) : fileTree({ files: state.data.files, state, esc }));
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
    $("#showDataFiles").hidden = state.sidebarMode === "folders";
    if (!$("#showOlderFiles")) {
      const b = document.createElement("button");
      b.id = "showOlderFiles";
      b.className = "sidebar-footer-link";
      b.onclick = () => {
        state.showOlder = !state.showOlder;
        for (const node of document.querySelectorAll("#fileTree details.older-files")) {
          node.open = state.showOlder;
          if (state.showOlder)
            for (
              let parent = node.parentElement.closest("details");
              parent;
              parent = parent.parentElement.closest("details")
            )
              parent.open = true;
        }
        render();
      };
      $(".sidebar-footer").append(b);
    }
    const older = state.data.files.filter((f) => f.older && f.group !== "data").length;
    $("#showOlderFiles").hidden = !older || state.sidebarMode === "folders";
    $("#showOlderFiles").textContent = `${state.showOlder ? "Fold" : "Show"} older (${older})`;
    $("#showDataFiles").textContent = state.showDataFiles ? "Hide data files" : "Show data files";
  }
  $("#fileTree").addEventListener("click", (e) => {
    const mode = e.target.closest("[data-sidebar-mode]");
    if (mode) {
      e.preventDefault();
      state.sidebarMode = mode.dataset.sidebarMode;
      localStorage.setItem("holdview-sidebar-mode", state.sidebarMode);
      render();
      return;
    }
    const infoButton=e.target.closest("[data-file-info]");
    if(infoButton) {
      e.preventDefault();e.stopPropagation();
      const f=state.data.files.find((f)=>f.path===infoButton.dataset.fileInfo),report=state.data.research.find((r)=>r.path===f.path),review=state.data.reviews.find((r)=>r.path===f.path);
      const values={Type:f.role || f.type, Publisher:report?.provider || "Not recorded", Date:report?.report_date || review?.created || f.sort_date || "Not recorded", Size:sizeText(f.size)};
      if (["capture", "capture_archive"].includes(f.role) && f.sort_date.includes("T"))
        values.Date = new Intl.DateTimeFormat(undefined, {timeZone:state.data.portfolio.settings.timezone,year:"numeric",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"}).format(new Date(f.sort_date));
      if(report?.pages)values.Pages=report.pages;
      if(report)values['Original supplied filename']=report.original_name || "Not recorded for this older import";
      if(review?.agents)values.Agents=review.agents.map((a)=>a.agent+" · "+a.model).join("; ");
      modal(f.title || f.name,'<p>'+esc(f.description || review?.focus || report?.report_type || "Saved "+(f.role || "document"))+ '</p>'+factsTable(values,esc)+
        '<p>'+esc(f.freshness_reason || "No freshness change recorded.")+'</p>'+ (report?.source_url?'<p><a target="_blank" rel="noopener" href="'+esc(report.source_url)+'">Original source ↗</a></p>':"")+
        (review?.attachments?.length?'<details><summary>Sources used ('+review.attachments.length+')</summary><ul>'+review.attachments.map((a)=>'<li>'+esc(state.data.research.find((r)=>r.path===a.path)?.name || a.name || a.path)+'</li>').join("")+'</ul></details>':"")+
        '<details><summary>Filename and path</summary><p class="selectable-text">'+esc(f.location || f.path)+'</p></details><div class="button-row"><button class="pill-btn" id="fileInfoOpen">Open</button><button class="pill-btn" id="fileInfoCopy">Copy path</button>'+(report?'<button class="pill-btn" id="fileInfoEdit">Edit details</button>':"")+'</div>');
      $("#fileInfoOpen").onclick=()=>{$("#modal").close();openFile(f.path);};
      $("#fileInfoCopy").onclick=async()=>copy((await api('/api/files/info?path='+encodeURIComponent(f.path))).absolute_path);
      if(report)$("#fileInfoEdit").onclick=()=>reportDetails(f);
      return;
    }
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
    if (!menu.contains(e.target) && !e.target.closest("[data-file-menu]")) close();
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
      buttons[(index + (e.key === "ArrowDown" ? 1 : -1) + buttons.length) % buttons.length].focus();
    }
  });
  return { render, reportDetails, newNote };
}
