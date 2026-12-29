import { compactAccountScopeBar, currentScope, chooseScope, formatAccountsSummary } from "./account-scope.js";
import { badgeHoverAttrs, PRIORITY_BADGE_TIPS } from "./findings-ui.js";
import { ticketListSkeleton, caseDetailSkeleton } from "./skeletons.js";
import { setupInlineMarkdownEditor } from "./inline-markdown-editor.js";

export function setupCasesUI(host) {
  const { state, api, esc, markdown, navigate, showError, openFile, setCase, setThreadScope } = host;
  let serial = 0, creating = false, searchTimer, updateMountedCase;
  const mountedEditors = new Map();
  const markdownEditor = (input, label) => {
    if (!mountedEditors.has(input)) mountedEditors.set(input, setupInlineMarkdownEditor(input, label));
    return mountedEditors.get(input);
  };
  const clearEditors = (detachedOnly = false) => {
    for (const [input, editor] of mountedEditors) {
      if (!detachedOnly || !input.isConnected) {
        editor.destroy(); mountedEditors.delete(input);
      }
    }
  };

  function bindCmdEnter(form) {
    form.onkeydown = (event) => {
      if (event.defaultPrevented) return;
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter" && event.target.matches("input,textarea")) {
        event.preventDefault();
        if (!form.dataset.submitting) form.requestSubmit();
      }
    };
  }

  function submitting(form, busy, lockFields = false) {
    if (busy) form.dataset.submitting = "true";
    else delete form.dataset.submitting;
    form.setAttribute("aria-busy", String(busy));
    form.querySelectorAll("button").forEach((button) => {
      if (!button.closest(".inline-markdown-editor")) button.disabled = busy;
    });
    if (lockFields) form.querySelectorAll("input,textarea").forEach((field) => (field.readOnly = busy));
  }

  function caseDescriptionText(c, items) {
    let body = c.body.replace(/^# [^\n]*\n/, "").trim();
    const description = body.match(/^## Description\s*\n?([\s\S]*?)(?=\n## |$)/);
    const generated = description && c.comments.some((m) => m.author === "holdview" && m.body.includes(description[1].trim()));
    if (description) body = body.slice(description[0].length).trim();
    const leftover = body.replace(/^## Plan or conclusion\s*$/gm, "").trim();
    const text = description && (!generated || !items.length) ? description[1].trim() : "";
    const fallback = !text ? items.map((i) => i.description || i.reason).filter(Boolean).join("\n\n") : "";
    return [text || fallback, leftover].filter(Boolean).join("\n\n");
  }

  function caseDescription(c, items) {
    const content = caseDescriptionText(c, items);
    return content ? `<div class="markdown case-description-text">${markdown(content)}</div>` : `<p class="case-empty-field" data-case-edit role="button" tabindex="0">Add a description…</p>`;
  }

  const PRIORITY_LABELS = { P0: "High", P1: "Medium", P2: "Low" };
  const displayDate = (value) =>
    value
      ? new Date(value).toLocaleString(undefined, {
          dateStyle: "medium",
          timeStyle: "short",
          timeZone: state.data.portfolio.settings.timezone,
        })
      : "unavailable";

  const accountLabel = (broker, account) => {
    const info = (state.data.portfolio.snapshot.accounts || []).find(
      (x) => x.broker === broker && x.account === account,
    );
    return `${broker} · ${info?.nickname || info?.registration || account}`;
  };

  function subNav() {
    const openFindings = state.findings
      ? Object.values(state.findings.counts).reduce((sum, n) => sum + n, 0)
      : null;
    const openCases = state.findings?.cases?.filter((c) => c.status === "open").length ?? null;
    return (
      `<nav class="ticket-subnav" aria-label="Workspace tickets">` +
      `<button type="button" class="filter-pill" data-findings-open>Findings${openFindings == null ? "" : ` <small>${openFindings}</small>`}</button>` +
      `<button type="button" class="filter-pill active" data-cases-open>Cases${openCases == null ? "" : ` <small>${openCases}</small>`}</button>` +
      `</nav>`
    );
  }

  function caseSummary(c) {
    if (c.resolution) return c.resolution;
    const linked = (state.findings?.findings || []).find((i) => (c.findings || []).includes(i.id));
    if (linked?.reason) return linked.reason;
    const cleaned = String(c.body || "")
      .replace(/^# [^\n]*\n+/, "")
      .replace(/^## Description\s*\n+/, "")
      .split(/\n+## /)[0]
      .trim();
    if (cleaned && cleaned !== "Work through the question in the case thread.") return cleaned.slice(0, 180);
    return "Open case · Ready for notes and analysis";
  }

  function copyToClipboard(text, message) {
    return (navigator.clipboard?.writeText
      ? navigator.clipboard.writeText(text)
      : Promise.reject(new Error("Clipboard unavailable"))
    )
      .then(() => host.toast?.(message))
      .catch(() => showError(new Error("Could not copy to clipboard")));
  }

  function commentUrl(c, number) {
    const id = encodeURIComponent(c.number || c.id);
    return `${location.origin}${location.pathname}#view=case&case=${id}&comment=${number}`;
  }

  let commentSort = "desc";

  function commentsHtml(c, editingComment = null) {
    const numbered = c.comments
      .filter((m) => m.author !== "holdview")
      .map((m, idx) => ({ m, number: Number(m.number) || idx + 1 }));
    if (!numbered.length) {
      return '<div class="case-comments-empty">No comments yet. Write a note below, or save a reply from the agent chat.</div>';
    }
    const dir = commentSort === "asc" ? 1 : -1;
    const list = numbered.sort((a, b) => {
      const ta = Date.parse(a.m.created || "") || 0;
      const tb = Date.parse(b.m.created || "") || 0;
      if (ta !== tb) return (ta - tb) * dir;
      const ca = String(a.m.created || "");
      const cb = String(b.m.created || "");
      if (ca !== cb) return ca < cb ? -dir : dir;
      return (a.number - b.number) * dir;
    });
    return list
      .map(({ m, number }) => {
        const isAgent = m.author === "agent";
        const who = m.author === "you" ? "You" : m.agent ? m.agent[0].toUpperCase() + m.agent.slice(1) : m.author;
        const roleChip = isAgent ? `<span class="comment-role-pill">Agent</span>` : "";
        const anchorHref = `#view=case&case=${encodeURIComponent(c.number || c.id)}&comment=${number}`;
        const metaLine = isAgent
          ? `<span>${m.source ? `<button type="button" class="text-button comment-source-link" data-file="${esc(m.source)}">From chat ${esc(displayDate(m.source_created))}</button>` : `From chat ${esc(displayDate(m.source_created))}`}</span>${m.as_of ? `<span>Positions as of ${esc(m.as_of)}</span>` : ""}`
          : "";
        const copyMenu =
          `<details class="page-copy comment-copy-menu">` +
          `<summary class="comment-icon-btn" aria-label="Copy comment #${number}" title="Copy path or URL">` +
          `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="13" rx="2" /><path d="M16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h3" /></svg>` +
          `</summary>` +
          `<div class="workspace-options-menu" role="group" aria-label="Copy comment #${number}">` +
          `<button type="button" data-comment-copy="relative" data-comment-path="${esc(m.path)}" data-comment-num="${number}">Copy relative path</button>` +
          `<button type="button" data-comment-copy="absolute" data-comment-path="${esc(m.path)}" data-comment-num="${number}">Copy full path</button>` +
          `<button type="button" data-comment-copy="url" data-comment-path="${esc(m.path)}" data-comment-num="${number}">Copy URL</button>` +
          `</div></details>`;
        const authorBlock =
          `<div class="comment-author-meta">` +
          `<a class="comment-num-link" href="${anchorHref}" data-comment-link="${number}">#${number}</a>` +
          `<a class="comment-author-link" href="${anchorHref}" data-comment-link="${number}"><strong>${esc(who)}</strong></a>` +
          `${roleChip}<time>${esc(displayDate(m.created))}</time>${metaLine}</div>`;
        if (editingComment === m.path) {
          return (
            `<article class="comment-item is-editing" id="comment-${number}" data-comment-number="${number}">` +
            `<div class="comment-body-card">` +
            `<div class="comment-head">${authorBlock}${copyMenu}</div>` +
            `<form class="comment-edit-form" data-comment-edit-form="${esc(m.path)}">` +
            `<textarea id="caseEditComment${number}" name="text" rows="4" aria-label="Edit comment #${number}" required>${esc(m.body)}</textarea>` +
            `<div class="comment-composer-bar"><button class="text-button comment-delete-btn" type="button" data-comment-delete="${esc(m.path)}">Delete</button><div class="button-row"><span class="comment-hint">⌘↵ to save</span><button class="pill-btn" type="button" data-comment-edit-cancel>Cancel</button><button class="primary-pill" type="submit">Save comment</button></div></div>` +
            `</form></div></article>`
          );
        }
        return (
          `<article class="comment-item" id="comment-${number}" data-comment-number="${number}">` +
          `<div class="comment-body-card">` +
          `<div class="comment-head">${authorBlock}<div class="comment-head-actions">${copyMenu}<button class="text-button comment-edit-btn" type="button" data-comment-edit="${esc(m.path)}">Edit</button></div></div>` +
          `<div class="markdown">${markdown(m.body)}</div>` +
          `</div></article>`
        );
      })
      .join("");
  }

  function evidence(c, items) {
    const snapshots = c.comments.filter((m) => m.author === "holdview");
    if (!snapshots.length && !items.length) return "";
    return (
      `<details class="case-evidence"><summary>Evidence</summary>` +
      `${items
        .map(
          (i) =>
            `<p><button class="text-button" data-finding-open="${esc(i.id)}">View finding: ${esc(i.title)}</button></p>` +
            `${i.evidence ? `<details><summary>Current supporting data</summary><div class="markdown">${markdown(i.evidence)}</div></details>` : ""}`,
        )
        .join("")}` +
      `${snapshots
        .map(
          (m) =>
            `<details class="case-snapshot"><summary>Portfolio facts · ${esc(displayDate(m.created))}</summary><div class="markdown">${markdown(m.body)}</div></details>`,
        )
        .join("")}` +
      `</details>`
    );
  }

  function list() {
    if (creating) {
      createForm();
      return;
    }
    const root = document.querySelector("#mainContent");
    if (!state.findings) {
      root.innerHTML = ticketListSkeleton("Cases");
      host.load({ force: false }).then(() => {
        if (state.view === "cases" && !creating) list();
      }).catch((error) => {
        if (state.view !== "cases" || creating) return;
        root.innerHTML = `<section class="card" role="alert"><h1>Cases</h1><p>${esc(error.message)}</p><div class="button-row"><button class="pill-btn" data-cases-retry>Try again</button><button class="primary-pill" data-case-new>New case</button></div></section>`;
        root.querySelector("[data-cases-retry]").onclick = list;
      });
      return;
    }
    const params = new URLSearchParams(location.hash.slice(1));
    if (params.has("accounts") && state._casesRoute !== location.hash) {
      try {
        const keys = JSON.parse(params.get("accounts"));
        if (keys === null || Array.isArray(keys)) state.accountSelection = keys;
      } catch {}
    }
    const query = params.get("q") || "",
      status = params.get("status") || "",
      priority = params.get("priority") || "",
      sort = params.get("sort") || "updated";
    const scope = currentScope(state),
      accounts = new Set((scope?.accounts || []).map((a) => JSON.stringify([a.broker, a.account])));
    const cases = (state.findings?.cases || []).filter(
      (c) =>
        (!status || c.status === status) &&
        (!priority || c.priority === priority) &&
        (!c.accounts?.length || c.accounts.some((a) => accounts.has(JSON.stringify([a.broker, a.account])))) &&
        `${c.title} ${c.resolution} ${c.search_text || c.body} ${c.tickers} ${(c.accounts || []).map((a) => a.broker + " " + a.account + " " + accountLabel(a.broker, a.account))}`
          .toLowerCase()
          .includes(query.toLowerCase()),
    );
    cases.sort((a, b) =>
      sort === "priority"
        ? a.priority.localeCompare(b.priority)
        : sort === "oldest"
          ? a.created.localeCompare(b.created)
          : String(b[sort === "newest" ? "created" : "updated"]).localeCompare(
              String(a[sort === "newest" ? "created" : "updated"]),
            ),
    );
    root.innerHTML =
      `<div class="cases-page-header"><div><h1>Cases</h1>${subNav()}</div><button class="primary-pill" data-case-new aria-label="New case"><span aria-hidden="true">+</span> New case</button></div>` +
      `${compactAccountScopeBar(state, esc)}` +
      `<form id="caseFilters" class="ticket-toolbar card">` +
      `<div class="ticket-toolbar-top">` +
      `<label class="ticket-search"><span class="sr-only">Search</span><input type="search" name="q" value="${esc(query)}" placeholder="Search case ID, title, or notes…" aria-label="Search cases"></label>` +
      `<label class="ticket-inline-select"><span>Priority</span><select name="priority"><option value="">All priorities</option>${["P0", "P1", "P2"]
        .map((value) => `<option value="${value}" ${value === priority ? "selected" : ""}>${value} · ${PRIORITY_LABELS[value]}</option>`)
        .join("")}</select></label>` +
      `<label class="ticket-inline-select"><span>Sort</span><select name="sort">${[
        ["updated", "Recently updated"],
        ["priority", "Priority"],
        ["newest", "Newest"],
        ["oldest", "Oldest"],
      ]
        .map(([value, label]) => `<option value="${value}" ${sort === value ? "selected" : ""}>${label}</option>`)
        .join("")}</select></label>` +
      `</div>` +
      `<div class="ticket-toolbar-pills">` +
      `<input type="hidden" name="status" value="${esc(status)}"><div class="filter-pills" role="group" aria-label="Case status">${[
        ["", "All statuses"],
        ["open", "Open"],
        ["closed", "Closed"],
      ]
        .map(
          ([value, label]) =>
            `<button type="button" class="filter-pill ${status === value ? "active" : ""}" data-case-filter="status" data-value="${value}" aria-pressed="${status === value}">${label} <small>${(state.findings?.cases || []).filter((c) => !value || c.status === value).length}</small></button>`,
        )
        .join("")}</div></div>` +
      `</form>` +
      `<section class="card ticket-list-card">${
        cases
          .map((c) => {
            const acctText = esc(formatAccountsSummary(state, c.accounts));
            const count = Number(c.comment_count || 0);
            const commentsLabel = count ? `${count} comment${count === 1 ? "" : "s"}` : "No comments";
            const priorityTip = PRIORITY_BADGE_TIPS[c.priority];
            const statusTip = c.status === "open"
              ? ["Open case", "Active workspace thread for notes, agent discussions, and reaching a conclusion."]
              : ["Closed case", "Concluded case; stays archived unless reopened or a linked finding materially worsens."];
            return (
              `<article class="finding-row ticket-list-row">` +
              `<div class="ticket-row-main">` +
              `<div class="finding-heading">${c.number ? `<span class="case-number">${esc(c.number)}</span>` : ""}<span class="badge ${c.priority === "P0" ? "badge-warn" : "badge-neutral"}"${priorityTip ? badgeHoverAttrs(esc, priorityTip[0], priorityTip[1]) : ""}>${esc(c.priority)}</span><button class="text-button ticket-row-title" data-case-open="${esc(c.id)}"><strong>${esc(c.title)}</strong></button><span class="badge ${c.status === "open" ? "badge-info" : "badge-ok"}"${badgeHoverAttrs(esc, statusTip[0], statusTip[1])}>${c.status === "open" ? "Open" : "Closed"}</span></div>` +
              `<p class="ticket-row-summary">${esc(caseSummary(c))}</p>` +
              `<div class="ticket-row-meta">${c.tickers?.length ? `<span>${esc(c.tickers.join(", "))}</span>` : ""}${acctText ? `<span>${acctText}</span>` : ""}<span>${commentsLabel}</span><span>Updated ${esc(displayDate(c.updated))}</span></div>` +
              `</div>` +
              `</article>`
            );
          })
          .join("") || '<p class="help">No cases match these filters.</p>'
      }</section>`;
    const form = root.querySelector("#caseFilters");
    const write = () => {
      host.writeRoute({
        view: "cases",
        ...Object.fromEntries(new FormData(form)),
        accounts: JSON.stringify(state.accountSelection ?? null),
      });
      state._casesRoute = location.hash;
    };
    write();
    const submit = () => {
      write();
      list();
    };
    form.onsubmit = (e) => {
      e.preventDefault();
      clearTimeout(searchTimer);
      submit();
    };
    form.elements.priority.onchange = submit;
    form.elements.sort.onchange = submit;
    form.elements.q.oninput = () => {
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        if (form.isConnected) submit();
      }, 220);
    };
    root.querySelectorAll("[data-case-filter]").forEach(
      (button) =>
        (button.onclick = () => {
          form.elements[button.dataset.caseFilter].value = button.dataset.value;
          submit();
        }),
    );
  }

  function newCase() {
    creating = true;
    navigate("cases");
  }

  function createForm() {
    const root = document.querySelector("#mainContent");
    if (root.querySelector("#caseCreate")) return;
    root.innerHTML =
      `<section class="case-ticket case-create-page"><header class="case-ticket-header"><button class="text-button" data-case-create-cancel>← Cases</button><h1>New case</h1></header>` +
      `<form id="caseCreate" class="card"><label class="form-field">Title<input name="title" maxlength="160" required placeholder="What do you want to work through?"></label><label class="form-field">Description <span class="help">Optional</span><textarea name="description" rows="6" placeholder="Describe the issue and what you want to decide."></textarea></label><div class="button-row"><button class="primary-pill" type="submit">Create case</button><button class="pill-btn" type="button" data-case-create-cancel>Cancel</button><span role="status" aria-live="polite"></span></div></form></section>`;
    root.querySelectorAll("[data-case-create-cancel]").forEach((button) => (button.onclick = () => { creating = false; list(); }));
    const form = root.querySelector("#caseCreate");
    form.elements.title.focus();
    bindCmdEnter(form);
    form.onsubmit = async (event) => {
      event.preventDefault();
      if (form.dataset.submitting) return;
      const title = form.elements.title.value.trim();
      if (!title) {
        form.elements.title.setCustomValidity("Give the case a title.");
        form.elements.title.reportValidity();
        return;
      }
      const feedback = form.querySelector("[role=status]");
      submitting(form, true, true);
      feedback.textContent = "Creating case…";
      try {
        const c = await api("/api/cases/create", {
          title,
          description: form.elements.description.value.trim(),
        });
        host.load().catch(showError);
        if (form.isConnected) {
          creating = false;
          navigate("case", "", c.number || c.id);
        }
      } catch (error) {
        feedback.textContent = error.message;
      } finally {
        submitting(form, false, true);
      }
    };
    form.elements.title.oninput = () => form.elements.title.setCustomValidity("");
  }

  function syncThread() {
    if (state.view !== "cases") creating = false;
    const id = state.view === "case" ? state.caseId : "";
    document.querySelector("#appShell").classList.toggle("case-open", Boolean(id));
    if (!id) {
      setCase?.(null);
      clearEditors();
    }
  }

  async function render(force = false) {
    const id = state.caseId,
      ticket = ++serial,
      root = document.querySelector("#mainContent");
    syncThread();
    const mounted = root.querySelector(".case-ticket");
    if (!mounted || (mounted.dataset.caseTicket !== id && mounted.dataset.caseNumber !== id)) {
      clearEditors();
      root.innerHTML = caseDetailSkeleton();
    }
    try {
      const c = await api("/api/cases?id=" + encodeURIComponent(id));
      if (!state.findings) {
        host.load({ force: false }).then(() => {
          if (state.view === "case" && state.caseId === c.id && c.findings?.length) render();
        }).catch(() => {});
      }
      if (ticket !== serial || state.view !== "case" || state.caseId !== id) return;
      if (
        !force &&
        root.querySelector(".case-ticket")?.dataset.caseTicket === c.id &&
        (root.querySelector('form[data-dirty="true"], [data-comment-edit-form]') ||
          (root.contains(document.activeElement) && document.activeElement.matches('input,textarea,select,[contenteditable="true"]')))
      ) {
        return;
      }
      state.caseId = c.id;
      const route = new URLSearchParams(location.hash.slice(1));
      if (c.number && route.get("case") !== c.number) {
        host.writeRoute({ ...Object.fromEntries(route), view: "case", case: c.number }, true);
      }
      setCase?.({ id: c.id, number: c.number, title: c.title });
      const items = (state.findings?.findings || []).filter((i) => c.findings.includes(i.id));
      let editingComment = null;
      const commentCount = c.comments.filter((m) => m.author !== "holdview").length;
      const accountLabels = (c.accounts || []).map((a) => {
        const label = esc(accountLabel(a.broker, a.account));
        const scope = (state.data.portfolio.balance_scopes || []).find(
          (x) => x.group === "account" && x.accounts.some((b) => b.broker === a.broker && b.account === a.account),
        );
        return scope
          ? `<button class="case-chip case-chip-link" data-case-account="${esc(scope.key)}" title="Open this account in Portfolio">${label} ↗</button>`
          : `<span class="case-chip">${label}</span>`;
      });
      const statusDotClass = c.status === "open" ? "is-open" : "is-closed";
      const priorityToneClass = c.priority === "P0" ? "is-p0" : c.priority === "P2" ? "is-p2" : "is-p1";
      clearEditors();
      root.innerHTML =
        `<article class="case-ticket" data-case-ticket="${esc(c.id)}" data-case-number="${esc(c.number || "")}">` +
        `<section class="case-metadata" aria-label="Case details">` +
        `<div class="case-topbar">` +
        `<div class="case-topbar-left">` +
        `<div class="case-breadcrumb"><button class="text-button" data-cases-open>← Cases</button>${c.number ? `<span class="case-crumb-sep" aria-hidden="true">/</span><span class="case-number">${esc(c.number)}</span>` : ""}</div>` +
        `<form id="caseMetadata" class="case-props-row">` +
        `<label class="case-prop-pill case-status-pill ${statusDotClass}"><span class="case-prop-label">Status</span><span class="case-status-dot" aria-hidden="true"></span><select name="status" aria-label="Case status"><option value="open" ${c.status === "open" ? "selected" : ""}>Open</option><option value="closed" ${c.status === "closed" ? "selected" : ""}>Closed</option></select></label>` +
        `<label class="case-prop-pill case-priority-pill ${priorityToneClass}"><span class="case-prop-label">Priority</span><select name="priority" aria-label="Case priority">${[
          ["P0", "High"],
          ["P1", "Medium"],
          ["P2", "Low"],
        ]
          .map(([value, label]) => `<option value="${value}" ${c.priority === value ? "selected" : ""}>${value} · ${label}</option>`)
          .join("")}</select></label>` +
        `</form>` +
        `</div>` +
        `<button class="pill-btn case-chat-btn" data-case-chat-open>Case chat</button>` +
        `</div>` +
        `</section>` +
        `<header class="case-ticket-header">` +
        `<div class="case-title-line"><div class="case-title-heading"><h1 class="case-title">${esc(c.title)}</h1><button type="button" class="case-title-edit text-button" data-case-title-edit aria-label="Edit case title" title="Edit title"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><path d="m16 3 5 5-12 12H4v-5L16 3Z"/><path d="m13 6 5 5"/></svg></button></div><form id="caseTitle" hidden><input name="title" aria-label="Case title" value="${esc(c.title)}" maxlength="160" required><div class="button-row"><button class="primary-pill" type="submit">Save title</button><button class="pill-btn" type="button" data-case-title-cancel>Cancel</button></div></form><div class="case-prop-meta"><span id="caseUpdated">Updated ${esc(displayDate(c.updated))}</span><span role="status" id="caseMetadataStatus" aria-live="polite"></span></div></div>` +
        `${accountLabels.length || c.tickers?.length ? `<div class="case-linked-scope">${accountLabels.length ? `<div class="case-prop-group">${accountLabels.join("")}</div>` : ""}${c.tickers?.length ? `<div class="case-prop-group">${c.tickers.map((t) => `<button class="ticker-pill" data-ticker="${esc(t)}">${esc(t)}</button>`).join("")}</div>` : ""}</div>` : ""}` +
        `</header>` +
        `<section class="card case-content">` +
        `<section class="case-description">` +
        `<div class="section-heading case-description-heading"><h2>Description</h2><button type="button" class="text-button case-edit-trigger" data-case-edit aria-label="Edit case description">Edit</button></div>` +
        `<div data-case-description>${caseDescription(c, items)}</div>` +
        `<form id="caseNotes" hidden><textarea id="caseDescriptionSource" name="body" aria-label="Description Markdown" rows="8">${esc(caseDescriptionText(c, items))}</textarea><div class="button-row"><button class="primary-pill">Save description</button><button type="button" class="pill-btn" data-case-edit-cancel>Cancel</button></div></form>` +
        `</section>` +
        `${evidence(c, items)}` +
        `</section>` +
        `<section class="case-comments" aria-label="Comments">` +
        `<div class="case-comments-head"><h2>Comments</h2><span class="case-count-pill" id="caseCommentsCount">${commentCount}</span><button type="button" class="text-button comment-sort-btn" id="caseCommentSort" aria-label="Toggle comment sort order">${commentSort === "asc" ? "Oldest first" : "Newest first"}</button></div>` +
        `<div id="caseComments" class="case-comment-timeline">${commentsHtml(c)}</div>` +
        `<form id="caseComment" class="comment-composer"><textarea id="caseNewComment" name="text" rows="3" aria-label="New comment" required placeholder="Leave a comment, rationale, or follow-up…"></textarea><div class="comment-composer-bar"><span class="comment-hint">⌘↵ to post</span><button class="primary-pill" type="submit">Add comment</button></div></form>` +
        `</section>` +
        `</article>`;

      const ticketRoot = root.querySelector(".case-ticket"),
        metadata = ticketRoot.querySelector("#caseMetadata"),
        feedback = ticketRoot.querySelector("#caseMetadataStatus");
      const acceptUpdate = (updated) => {
        // A slower response must not undo a newer save from another case form.
        if (Date.parse(updated.updated) < Date.parse(c.updated)) return;
        Object.assign(c, updated);
      };
      const save = async (data) => {
        const updated = await api("/api/cases/save", { id: c.id, hash: c.hash, ...data });
        acceptUpdate(updated);
        if (metadata.isConnected) {
          metadata.elements.status.value = c.status;
          metadata.elements.priority.value = c.priority;
          const statusPill = metadata.querySelector(".case-status-pill");
          if (statusPill) {
            statusPill.classList.toggle("is-open", c.status === "open");
            statusPill.classList.toggle("is-closed", c.status === "closed");
          }
          const priorityPill = metadata.querySelector(".case-priority-pill");
          if (priorityPill) {
            priorityPill.classList.remove("is-p0", "is-p1", "is-p2");
            priorityPill.classList.add(c.priority === "P0" ? "is-p0" : c.priority === "P2" ? "is-p2" : "is-p1");
          }
          ticketRoot.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
          feedback.textContent = "Saved";
          feedback.dataset.state = "saved";
          ticketRoot.querySelector(".case-title").textContent = c.title;
          setCase?.({ id: c.id, number: c.number, title: c.title });
        }
        host.load().catch(showError);
      };
      const setMetadata = async (data) => {
        const controls = [...metadata.querySelectorAll("select")];
        controls.forEach((el) => (el.disabled = true));
        feedback.textContent = "Saving…";
        feedback.dataset.state = "saving";
        try {
          await save(data);
        } catch (error) {
          metadata.elements.status.value = c.status;
          metadata.elements.priority.value = c.priority;
          feedback.textContent = error.message;
          feedback.dataset.state = "error";
          showError(error);
        } finally {
          controls.forEach((el) => (el.disabled = false));
        }
      };
      const paintComments = () => {
        const box = ticketRoot.querySelector("#caseComments");
        if (!ticketRoot.isConnected) return;
        // Keep the actual editor node, including its draft, selection and save state.
        const editor = box.querySelector("[data-comment-edit-form]")?.closest(".comment-item");
        const focused = editor?.contains(document.activeElement) ? document.activeElement : null;
        const next = document.createElement("div");
        next.innerHTML = commentsHtml(c, editingComment);
        const replacement = next.querySelector("[data-comment-edit-form]");
        if (editor && replacement?.dataset.commentEditForm === editor.querySelector("form").dataset.commentEditForm) {
          replacement.closest(".comment-item").replaceWith(editor);
        }
        box.replaceChildren(...next.childNodes);
        clearEditors(true);
        if (focused) mountedEditors.get(editor.querySelector("textarea"))?.focus();
        const countEl = ticketRoot.querySelector("#caseCommentsCount");
        if (countEl) countEl.textContent = String(c.comments.filter((m) => m.author !== "holdview").length);
        const sortBtn = ticketRoot.querySelector("#caseCommentSort");
        if (sortBtn) sortBtn.textContent = commentSort === "asc" ? "Oldest first" : "Newest first";
        bindCommentActions();
        const targetComment = new URLSearchParams(location.hash.slice(1)).get("comment");
        if (targetComment && /^\d+$/.test(targetComment)) {
          ticketRoot.querySelector(`#comment-${targetComment}`)?.classList.add("is-targeted");
        }
      };
      const bindCommentActions = () => {
        const sortBtn = ticketRoot.querySelector("#caseCommentSort");
        if (sortBtn) {
          sortBtn.onclick = () => {
            commentSort = commentSort === "desc" ? "asc" : "desc";
            paintComments();
          };
        }
        const highlightComment = (num, scroll = true) => {
          ticketRoot.querySelectorAll(".comment-item.is-targeted").forEach((el) => el.classList.remove("is-targeted"));
          const target = ticketRoot.querySelector(`#comment-${num}`);
          if (!target) return;
          target.classList.add("is-targeted");
          if (scroll) target.scrollIntoView({ behavior: "smooth", block: "center" });
        };
        ticketRoot.querySelectorAll("[data-comment-link]").forEach((link) => {
          link.onclick = (ev) => {
            ev.preventDefault();
            const num = link.dataset.commentLink;
            const currentParams = Object.fromEntries(new URLSearchParams(location.hash.slice(1)));
            host.writeRoute({ ...currentParams, view: "case", case: c.number || c.id, comment: num }, true);
            highlightComment(num);
          };
        });
        ticketRoot.querySelectorAll("[data-comment-copy]").forEach((btn) => {
          btn.onclick = async () => {
            const menu = btn.closest("details");
            const mode = btn.dataset.commentCopy;
            const relPath = btn.dataset.commentPath;
            const num = btn.dataset.commentNum;
            if (menu) menu.open = false;
            try {
              if (mode === "relative") await copyToClipboard(relPath, "Relative path copied");
              else if (mode === "absolute") {
                const info = await api("/api/files/info?path=" + encodeURIComponent(relPath));
                await copyToClipboard(info.absolute_path, "Full path copied");
              } else if (mode === "url") {
                await copyToClipboard(commentUrl(c, num), `Comment #${num} URL copied`);
              }
            } catch (error) {
              showError(error);
            }
          };
        });
        ticketRoot.querySelectorAll("[data-comment-edit]").forEach(
          (btn) =>
            (btn.onclick = () => {
              editingComment = btn.dataset.commentEdit;
              paintComments();
              mountedEditors.get(ticketRoot.querySelector("[data-comment-edit-form] textarea"))?.focus();
            }),
        );
        ticketRoot.querySelectorAll("[data-comment-edit-cancel]").forEach(
          (btn) =>
            (btn.onclick = () => {
              editingComment = null;
              paintComments();
            }),
        );
        const deleteBtn = ticketRoot.querySelector("[data-comment-delete]");
        if (deleteBtn) {
          deleteBtn.onclick = async () => {
            const form = deleteBtn.closest("form");
            if (form.dataset.submitting) return;
            if (!deleteBtn.dataset.armed) {
              deleteBtn.dataset.armed = "1";
              deleteBtn.textContent = "Confirm delete";
              return;
            }
            const path = deleteBtn.dataset.commentDelete;
            const editor = mountedEditors.get(form.elements.text);
            submitting(form, true, true);
            editor.setSaving(true);
            try {
              const updated = await api("/api/cases/comment/delete", { id: c.id, path });
              acceptUpdate(updated);
              editingComment = null;
              paintComments();
              ticketRoot.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
              host.load().catch(showError);
              host.toast?.("Comment deleted");
            } catch (error) {
              delete deleteBtn.dataset.armed;
              deleteBtn.textContent = "Delete";
              showError(error);
            } finally {
              submitting(form, false, true);
              editor.setSaving(false);
            }
          };
        }
        const editForm = ticketRoot.querySelector("[data-comment-edit-form]");
        if (editForm) {
          const editor = markdownEditor(editForm.elements.text, editForm.elements.text.getAttribute("aria-label").replace(/ Markdown$/, ""));
          bindCmdEnter(editForm);
          editForm.onsubmit = async (ev) => {
            ev.preventDefault();
            if (editForm.dataset.submitting) return;
            const path = editForm.dataset.commentEditForm;
            const text = editForm.elements.text.value.trim();
            if (!text) { editor.focus(); return; }
            submitting(editForm, true, true);
            editor.setSaving(true);
            try {
              const updated = await api("/api/cases/comment/save", { id: c.id, path, text });
              acceptUpdate(updated);
              editingComment = null;
              paintComments();
              ticketRoot.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
              host.load().catch(showError);
            } catch (error) {
              showError(error);
            } finally {
              submitting(editForm, false, true);
              editor.setSaving(false);
            }
          };
        }
      };
      updateMountedCase = (updated) => {
        if (!ticketRoot.isConnected || updated.id !== c.id) return false;
        acceptUpdate(updated);
        paintComments();
        ticketRoot.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
        return true;
      };
      bindCommentActions();
      const targetComment = new URLSearchParams(location.hash.slice(1)).get("comment");
      if (targetComment && /^\d+$/.test(targetComment)) {
        const targetEl = ticketRoot.querySelector(`#comment-${targetComment}`);
        if (targetEl) {
          targetEl.classList.add("is-targeted");
          targetEl.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }

      metadata.onsubmit = (e) => e.preventDefault();
      metadata.onchange = (e) => setMetadata({ [e.target.name]: e.target.value });
      const titleForm = ticketRoot.querySelector("#caseTitle"), titleHeading = ticketRoot.querySelector(".case-title-heading");
      const closeTitle = () => {
        titleForm.hidden = true; titleHeading.hidden = false;
        titleForm.elements.title.value = c.title;
        titleForm.elements.title.setCustomValidity("");
        delete titleForm.dataset.dirty;
        ticketRoot.querySelector("[data-case-title-edit]").focus();
      };
      ticketRoot.querySelector("[data-case-title-edit]").onclick = () => {
        titleHeading.hidden = true; titleForm.hidden = false;
        titleForm.elements.title.focus(); titleForm.elements.title.select();
      };
      titleForm.querySelector("[data-case-title-cancel]").onclick = closeTitle;
      titleForm.elements.title.oninput = (event) => event.target.setCustomValidity("");
      bindCmdEnter(titleForm);
      titleForm.onsubmit = async (event) => {
        event.preventDefault();
        if (titleForm.dataset.submitting) return;
        const title = titleForm.elements.title.value.trim();
        if (!title) {
          titleForm.elements.title.setCustomValidity("Give the case a title.");
          titleForm.elements.title.reportValidity();
          return;
        }
        submitting(titleForm, true, true);
        try { await save({ title }); closeTitle(); }
        catch (error) { showError(error); }
        finally { submitting(titleForm, false, true); }
      };
      let descriptionEditor;
      const notes = ticketRoot.querySelector("#caseNotes"), descriptionDisplay = ticketRoot.querySelector("[data-case-description]"), descriptionEdit = ticketRoot.querySelector("button[data-case-edit]");
      const openNotes = () => {
        notes.hidden = false; descriptionDisplay.hidden = true; descriptionEdit.hidden = true;
        if (!descriptionEditor) descriptionEditor = markdownEditor(notes.elements.body, "Description");
        descriptionEditor.focus();
      };
      const closeNotes = () => {
        notes.hidden = true; descriptionDisplay.hidden = false; descriptionEdit.hidden = false;
        delete notes.dataset.dirty;
        descriptionEdit.focus();
      };
      ticketRoot.addEventListener("click", (event) => {
        if (event.target.closest("[data-case-edit]")) openNotes();
      });
      ticketRoot.addEventListener("keydown", (event) => {
        if (event.target.matches("[data-case-edit]:not(button)") && ["Enter", " "].includes(event.key)) {
          event.preventDefault();
          openNotes();
        }
      });
      ticketRoot.querySelector("[data-case-edit-cancel]").onclick = () => {
        descriptionEditor.setValue(caseDescriptionText(c, items));
        closeNotes();
      };
      bindCmdEnter(ticketRoot.querySelector("#caseComment"));
      ticketRoot.querySelectorAll("[data-case-account]").forEach(
        (button) =>
          (button.onclick = () => {
            chooseScope(state, button.dataset.caseAccount);
            state.portfolioFilter = "all";
            navigate("portfolio");
          }),
      );
      bindCmdEnter(ticketRoot.querySelector("#caseNotes"));
      ticketRoot.querySelector("#caseNotes").onsubmit = async (e) => {
        e.preventDefault();
        const form = e.target;
        if (form.dataset.submitting) return;
        submitting(form, true, true);
        descriptionEditor.setSaving(true);
        try {
          await save({ body: `# ${c.title}\n\n## Description\n\n${form.elements.body.value.trim()}\n` });
          descriptionDisplay.innerHTML = caseDescription(c, items);
          closeNotes();
        } catch (error) {
          showError(error);
        } finally {
          submitting(form, false, true);
          descriptionEditor.setSaving(false);
        }
      };
      const commentForm = ticketRoot.querySelector("#caseComment"), commentEditor = markdownEditor(commentForm.elements.text, "New comment");
      ticketRoot.querySelector("#caseComment").onsubmit = async (e) => {
        e.preventDefault();
        const form = e.target;
        if (form.dataset.submitting) return;
        if (!form.elements.text.value.trim()) { commentEditor.focus(); return; }
        const text = form.elements.text.value;
        submitting(form, true);
        try {
          const updated = await api("/api/cases/comment", { id: c.id, text });
          acceptUpdate(updated);
          if (form.elements.text.value === text) {
            commentEditor.setValue("");
            delete form.dataset.dirty;
          }
          paintComments();
          ticketRoot.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
          host.load().catch(showError);
        } catch (error) {
          showError(error);
        } finally {
          submitting(form, false);
        }
      };
      ticketRoot.querySelector("[data-case-chat-open]").onclick = () => {
        document.querySelector("#appShell").classList.remove("dock-closed");
        setThreadScope?.("case");
        document.querySelector("#chatInput")?.focus();
      };
    } catch (error) {
      if (ticket === serial && state.view === "case" && state.caseId === id) root.innerHTML = `<section class="card" role="alert">${esc(error.message)}</section>`;
    }
  }

  document.addEventListener("click", async (e) => {
    const button = e.target.closest("[data-copy-chat]");
    if (!button || button.disabled) return;
    const fromRoute = location.hash;
    try {
      button.disabled = true;
      let id = button.dataset.copyCase || button.closest("details")?.querySelector("select")?.value || "";
      let navId = id;
      if (!id) {
        const c = await api("/api/cases/create", { title: "Discussion notes" });
        id = c.id;
        navId = c.number || c.id;
      }
      const updated = await api("/api/cases/comment", {
        id,
        source: button.dataset.copyChat,
        message: Number(button.dataset.message),
      });
      const painted = updateMountedCase?.(updated);
      host.load().catch(showError);
      if (!painted && location.hash === fromRoute) navigate("case", "", navId);
      host.toast?.("Added comment to " + (updated.number || updated.title));
    } catch (error) {
      showError(error);
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && state.view === "cases" && !event.target.matches("input,textarea,[contenteditable=\"true\"]")) {
      event.preventDefault();
      document.querySelector('[aria-label="Search cases"]')?.focus();
    }
  });

  return { render, list, syncThread, newCase };
}
