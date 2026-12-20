import { accountScopeBar, currentScope, chooseScope } from "./account-scope.js";

export function setupCasesUI(host) {
  const { state, api, esc, markdown, navigate, showError, openFile, setCase, setThreadScope } = host;
  let serial = 0, creating = false, searchTimer, editingComment = null;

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

  function commentsHtml(c) {
    const list = c.comments.filter((m) => m.author !== "holdview");
    if (!list.length) {
      return '<p class="help case-comments-empty">No comments yet. Add a note below or copy an answer from the agent panel.</p>';
    }
    return list
      .map((m) => {
        const who = m.author === "you" ? "You" : m.agent ? m.agent[0].toUpperCase() + m.agent.slice(1) : m.author;
        const metaLine = m.author === "agent"
          ? ` · From chat ${displayDate(m.source_created)} · positions as of ${m.as_of || "unavailable"}`
          : "";
        if (editingComment === m.path) {
          return (
            `<article class="finding-row comment-card">` +
            `<div class="comment-head"><small><strong>${esc(who)}</strong> · ${esc(displayDate(m.created))}${esc(metaLine)}</small></div>` +
            `<form class="comment-edit-form" data-comment-edit-form="${esc(m.path)}">` +
            `<textarea name="text" rows="4" required>${esc(m.body)}</textarea>` +
            `<div class="button-row"><button class="primary-pill" type="submit">Save comment</button><button class="pill-btn" type="button" data-comment-edit-cancel>Cancel</button></div>` +
            `</form></article>`
          );
        }
        return (
          `<article class="finding-row comment-card">` +
          `<div class="comment-head"><small><strong>${esc(who)}</strong> · ${esc(displayDate(m.created))}${esc(metaLine)}</small>` +
          `<button class="text-button" type="button" data-comment-edit="${esc(m.path)}">Edit</button></div>` +
          `<div class="markdown">${markdown(m.body)}</div>` +
          `</article>`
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
    const root = document.querySelector("#mainContent"),
      params = new URLSearchParams(location.hash.slice(1));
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
      `${accountScopeBar(state, esc)}` +
      `<form id="caseFilters" class="ticket-toolbar card">` +
      `<label class="ticket-search"><span>Search</span><input type="search" name="q" value="${esc(query)}" placeholder="Case ID, title, notes…" aria-label="Search cases"></label>` +
      `<input type="hidden" name="status" value="${esc(status)}"><div class="filter-pills" role="group" aria-label="Case status">${[
        ["", "All statuses"],
        ["open", "Open"],
        ["closed", "Closed"],
      ]
        .map(
          ([value, label]) =>
            `<button type="button" class="filter-pill ${status === value ? "active" : ""}" data-case-filter="status" data-value="${value}" aria-pressed="${status === value}">${label} <small>${(state.findings?.cases || []).filter((c) => !value || c.status === value).length}</small></button>`,
        )
        .join("")}</div>` +
      `<label><span>Priority</span><select name="priority"><option value="">All priorities</option>${["P0", "P1", "P2"]
        .map((value) => `<option value="${value}" ${value === priority ? "selected" : ""}>${value} · ${PRIORITY_LABELS[value]}</option>`)
        .join("")}</select></label>` +
      `<label><span>Sort</span><select name="sort">${[
        ["updated", "Recently updated"],
        ["priority", "Priority"],
        ["newest", "Newest"],
        ["oldest", "Oldest"],
      ]
        .map(([value, label]) => `<option value="${value}" ${sort === value ? "selected" : ""}>${label}</option>`)
        .join("")}</select></label>` +
      `</form>` +
      `<section class="card ticket-list-card">${
        cases
          .map((c) => {
            const acctText = (c.accounts || []).map((a) => esc(accountLabel(a.broker, a.account))).join(" · ");
            const count = Number(c.comment_count || 0);
            const commentsLabel = count ? `${count} comment${count === 1 ? "" : "s"}` : "No comments";
            return (
              `<article class="finding-row ticket-list-row">` +
              `<div class="ticket-row-main">` +
              `<div class="finding-heading">${c.number ? `<span class="case-number">${esc(c.number)}</span>` : ""}<span class="badge ${c.priority === "P0" ? "badge-warn" : "badge-neutral"}">${esc(c.priority)}</span><button class="text-button ticket-row-title" data-case-open="${esc(c.id)}"><strong>${esc(c.title)}</strong></button><span class="badge ${c.status === "open" ? "badge-info" : "badge-ok"}">${c.status === "open" ? "Open" : "Closed"}</span></div>` +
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
    form.onsubmit = async (event) => {
      event.preventDefault();
      const title = form.elements.title.value.trim();
      if (!title) {
        form.elements.title.setCustomValidity("Give the case a title.");
        form.elements.title.reportValidity();
        return;
      }
      const controls = [...form.querySelectorAll("button")],
        feedback = form.querySelector("[role=status]");
      controls.forEach((button) => (button.disabled = true));
      feedback.textContent = "Creating case…";
      try {
        const c = await api("/api/cases/create", {
          title,
          description: form.elements.description.value.trim(),
        });
        creating = false;
        host.load().catch(showError);
        navigate("case", "", c.number || c.id);
      } catch (error) {
        feedback.textContent = error.message;
        controls.forEach((button) => (button.disabled = false));
      }
    };
    form.elements.title.oninput = () => form.elements.title.setCustomValidity("");
  }

  function syncThread() {
    if (state.view !== "cases") creating = false;
    const id = state.view === "case" ? state.caseId : "";
    document.querySelector("#appShell").classList.toggle("case-open", Boolean(id));
    if (!id) setCase?.(null);
  }

  async function render() {
    const id = state.caseId,
      ticket = ++serial,
      root = document.querySelector("#mainContent");
    editingComment = null;
    syncThread();
    const mounted = root.querySelector(".case-ticket");
    if (!mounted || (mounted.dataset.caseTicket !== id && mounted.dataset.caseNumber !== id)) {
      root.innerHTML = '<section class="card">Loading case…</section>';
    }
    try {
      const [c] = await Promise.all([api("/api/cases?id=" + encodeURIComponent(id)), state.findings || host.load()]);
      if (ticket !== serial || state.view !== "case" || state.caseId !== id) return;
      state.caseId = c.id;
      const route = new URLSearchParams(location.hash.slice(1));
      if (c.number && route.get("case") !== c.number) {
        host.writeRoute({ ...Object.fromEntries(route), view: "case", case: c.number }, true);
      }
      setCase?.({ id: c.id, number: c.number, title: c.title });
      const items = (state.findings?.findings || []).filter((i) => c.findings.includes(i.id));
      let body = c.body.replace(/^# [^\n]*\n/, "").trim();
      const description = body.match(/^## Description\s*\n([\s\S]*?)(?=\n## |$)/);
      const generated =
        description && c.comments.some((m) => m.author === "holdview" && m.body.includes(description[1].trim()));
      if (description) body = body.slice(description[0].length).trim();
      const descriptionText = description && (!generated || !items.length) ? description[1].trim() : "";
      const emptyPlan = /^## Plan or conclusion\s*$/.test(body) || !body;
      const accountLabels = (c.accounts || []).map((a) => {
        const label = esc(accountLabel(a.broker, a.account));
        const scope = (state.data.portfolio.balance_scopes || []).find(
          (x) => x.group === "account" && x.accounts.some((b) => b.broker === a.broker && b.account === a.account),
        );
        return scope
          ? `<button class="text-button case-account-link" data-case-account="${esc(scope.key)}" title="Open this account in Portfolio">${label} ↗</button>`
          : label;
      });
      const tradeCandidates = items.flatMap((i) =>
        (i.trade_candidates || []).map((candidate, n) => ({ findingId: i.id, candidate, n })),
      );
      const pretradeStrip = tradeCandidates.length
        ? `<div class="case-trade-strip"><div class="button-row">${tradeCandidates
            .map(
              ({ findingId, candidate, n }) =>
                `<button class="pill-btn" data-finding-trade="${esc(findingId)}" data-candidate="${n}" data-broker="${esc(candidate.broker)}" data-account="${esc(candidate.account)}">Test in Pre-trade check → ${esc(accountLabel(candidate.broker, candidate.account))}</button>`,
            )
            .join("")}</div></div>`
        : "";
      root.innerHTML =
        `<article class="case-ticket" data-case-ticket="${esc(c.id)}" data-case-number="${esc(c.number || "")}">` +
        `<header class="case-ticket-header">` +
        `<button class="text-button" data-cases-open>← Cases</button>` +
        `<div class="section-heading"><div class="case-title-row">${c.number ? `<span class="case-number">${esc(c.number)}</span>` : ""}<h1>${esc(c.title)}</h1></div>` +
        `<button class="pill-btn" data-case-chat-open>Case chat →</button></div>` +
        `</header>` +
        `<section class="card case-content">` +
        `<section class="case-metadata" aria-label="Case details">` +
        `<div class="case-metadata-fields">` +
        `<form id="caseMetadata"><label>Status<select name="status" aria-label="Case status"><option value="open" ${c.status === "open" ? "selected" : ""}>Open</option><option value="closed" ${c.status === "closed" ? "selected" : ""}>Closed</option></select></label>` +
        `<label>Priority<select name="priority" aria-label="Case priority">${[
          ["P0", "High"],
          ["P1", "Medium"],
          ["P2", "Low"],
        ]
          .map(([value, label]) => `<option value="${value}" ${c.priority === value ? "selected" : ""}>${value} · ${label}</option>`)
          .join("")}</select></label></form>` +
        `<div class="case-account"><span>Account${accountLabels.length === 1 ? "" : "s"}</span><div>${accountLabels.join("<br>") || "Portfolio"}</div></div>` +
        `</div>` +
        `<footer class="case-metadata-footer"><span id="caseUpdated">Updated ${esc(displayDate(c.updated))}</span>${c.tickers?.length ? `<span class="case-meta-tickers">${c.tickers.map((t) => `<button class="ticker-pill" data-ticker="${esc(t)}">${esc(t)}</button>`).join("")}</span>` : ""}<span role="status" id="caseMetadataStatus" aria-live="polite"></span></footer>` +
        `</section>` +
        `<section class="case-description">` +
        `<div class="section-heading case-description-heading"><h2>Description</h2><button type="button" class="text-button" data-case-edit aria-label="Edit case description">Edit</button></div>` +
        `${descriptionText ? `<div class="markdown case-description-text">${markdown(descriptionText)}</div>` : ""}` +
        `${!descriptionText ? items.map((i) => `<div class="markdown case-description-text">${markdown(i.description || i.reason)}</div>`).join("") : ""}` +
        `${pretradeStrip}` +
        `${!emptyPlan ? `<div class="markdown case-notes-body">${markdown(body)}</div>` : ""}` +
        `${c.resolution && !body.includes(c.resolution) ? `<p class="case-conclusion-callout"><strong>Conclusion:</strong> ${esc(c.resolution)}</p>` : ""}` +
        `<form id="caseNotes" hidden><label class="form-field">Title<input name="title" value="${esc(c.title)}" required></label><label class="form-field">Description and notes<textarea name="body" rows="10">${esc(c.body)}</textarea></label><label class="form-field">Short plan or conclusion<input name="resolution" value="${esc(c.resolution)}"></label><div class="button-row"><button class="primary-pill">Save notes</button><button type="button" class="pill-btn" data-case-edit-cancel>Cancel</button></div></form>` +
        `${evidence(c, items)}` +
        `</section></section>` +
        `<section class="card case-comments" aria-label="Comments"><h2>Comments</h2><div id="caseComments">${commentsHtml(c)}</div><form id="caseComment"><label class="form-field">New comment<textarea name="text" rows="3" required placeholder="Add your notes, decision rationale, or follow-up…"></textarea></label><button class="pill-btn">Add comment</button></form></section>` +
        `</article>`;

      const metadata = root.querySelector("#caseMetadata"),
        feedback = root.querySelector("#caseMetadataStatus");
      const save = async (data, { inline = false } = {}) => {
        const updated = await api("/api/cases/save", { id: c.id, hash: c.hash, ...data });
        Object.assign(c, updated);
        if (inline) {
          if (metadata.isConnected) {
            metadata.elements.status.value = c.status;
            metadata.elements.priority.value = c.priority;
            root.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
            feedback.textContent = "Saved";
            feedback.dataset.state = "saved";
          }
          host.load().catch(showError);
          return;
        }
        await host.load();
        if (state.view === "case" && (state.caseId === c.id || state.caseId === c.number)) await render();
      };
      const setMetadata = async (data) => {
        const controls = [...metadata.querySelectorAll("select")];
        controls.forEach((el) => (el.disabled = true));
        feedback.textContent = "Saving…";
        feedback.dataset.state = "saving";
        try {
          await save(data, { inline: true });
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
        const box = root.querySelector("#caseComments");
        if (!box) return;
        box.innerHTML = commentsHtml(c);
        bindCommentActions();
      };
      const bindCommentActions = () => {
        root.querySelectorAll("[data-comment-edit]").forEach(
          (btn) =>
            (btn.onclick = () => {
              editingComment = btn.dataset.commentEdit;
              paintComments();
              root.querySelector("[data-comment-edit-form] textarea")?.focus();
            }),
        );
        root.querySelectorAll("[data-comment-edit-cancel]").forEach(
          (btn) =>
            (btn.onclick = () => {
              editingComment = null;
              paintComments();
            }),
        );
        const editForm = root.querySelector("[data-comment-edit-form]");
        if (editForm) {
          editForm.onsubmit = async (ev) => {
            ev.preventDefault();
            const path = editForm.dataset.commentEditForm;
            const text = editForm.elements.text.value.trim();
            if (!text) return;
            try {
              const updated = await api("/api/cases/comment/save", { id: c.id, path, text });
              Object.assign(c, updated);
              editingComment = null;
              paintComments();
              root.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
              host.load().catch(showError);
            } catch (error) {
              showError(error);
            }
          };
        }
      };
      bindCommentActions();

      metadata.onsubmit = (e) => e.preventDefault();
      metadata.onchange = (e) => setMetadata({ [e.target.name]: e.target.value });
      root.querySelector("[data-case-edit]").onclick = () => {
        root.querySelector("#caseNotes").hidden = false;
        root.querySelector("#caseNotes textarea").focus();
      };
      root.querySelector("[data-case-edit-cancel]").onclick = () => {
        root.querySelector("#caseNotes").hidden = true;
      };
      root.querySelectorAll("[data-case-account]").forEach(
        (button) =>
          (button.onclick = () => {
            chooseScope(state, button.dataset.caseAccount);
            state.portfolioFilter = "all";
            navigate("portfolio");
          }),
      );
      root.querySelector("#caseNotes").onsubmit = async (e) => {
        e.preventDefault();
        try {
          await save(Object.fromEntries(new FormData(e.target)));
        } catch (error) {
          showError(error);
        }
      };
      root.querySelector("#caseComment").onsubmit = async (e) => {
        e.preventDefault();
        const form = e.target;
        try {
          const updated = await api("/api/cases/comment", { id: c.id, text: form.elements.text.value });
          Object.assign(c, updated);
          form.elements.text.value = "";
          paintComments();
          root.querySelector("#caseUpdated").textContent = "Updated " + displayDate(c.updated);
          host.load().catch(showError);
        } catch (error) {
          showError(error);
        }
      };
      root.querySelector("[data-case-chat-open]").onclick = () => {
        document.querySelector("#appShell").classList.remove("dock-closed");
        setThreadScope?.("case");
        document.querySelector("#chatInput")?.focus();
      };
    } catch (error) {
      if (state.view === "case") root.innerHTML = `<section class="card" role="alert">${esc(error.message)}</section>`;
    }
  }

  document.addEventListener("click", async (e) => {
    const button = e.target.closest("[data-copy-chat]");
    if (!button) return;
    try {
      button.disabled = true;
      let id = button.dataset.copyCase || button.closest("details")?.querySelector("select")?.value || "";
      let navId = id;
      const inlineSameCase = Boolean(button.dataset.copyCase && state.view === "case" && state.caseId === id);
      if (!id) {
        const c = await api("/api/cases/create", { title: "Discussion notes" });
        id = c.id;
        navId = c.number || c.id;
      }
      await api("/api/cases/comment", {
        id,
        source: button.dataset.copyChat,
        message: Number(button.dataset.message),
      });
      await host.load();
      if (inlineSameCase) await render();
      else navigate("case", "", navId);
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
