import {jobRoles, roleName, roleStatus} from "./job-review.js";
import {reviewerIdentity} from "./reviewer-info.js";
import {readableMessage} from "./message-reading.js";
import {captureScroll, restoreScroll, patchLog, wireScroll} from "./chat-scroll.js";
import {setupSkillMentions} from "./chat-skills.js";
import {setupChatImages, imageMarkup} from "./chat-images.js";

const names = {codex:"Codex", claude:"Claude", agy:"Agy", group:"Group"};
const running = job => ["queued", "running"].includes(job.status);
const authorRole = role => ["answer", "synthesis", "figures"].includes(role);
const cleanResponse = text => String(text || "").replace(/\x60{3}holdview-(?:overview|review-coverage|batch-receipt)\s*\n[\s\S]*?(?:\x60{3}|$)/g, "").trim();

// The four existing tabs can inspect a run without replacing personal chats.
export function setupResearchThreads({api, esc, markdown, modal, toast, refresh, selectTab, leave, beforeOpen, onComplete}) {
  const $ = selector => document.querySelector(selector);
  const pane = document.createElement("section");
  pane.id = "researchThreads"; pane.className = "research-threads"; pane.hidden = true;
  pane.setAttribute("aria-label", "Research run conversations");
  pane.innerHTML = '<header class="research-run-header"><strong class="research-run-title"></strong><div class="research-thread-identity"></div><div class="research-run-actions"></div></header>' +
    '<div class="research-thread-log discuss-log" role="log" aria-label="Research conversation"></div>' +
    '<button class="research-new-activity pill-btn" hidden>New activity ↓</button>' +
    '<form class="research-reply-form" aria-label="Research follow-up"><div class="research-reply-toolbar"><label>To <select aria-label="Research recipients"></select></label><span class="research-reply-status"></span></div>' +
    '<div class="research-mention-menu" role="listbox" aria-label="Mention a research agent" hidden></div>' +
    '<div><textarea id="researchReplyInput" rows="2" aria-label="Research follow-up message"></textarea></div><div class="research-reply-controls"><small></small><button type="button" class="pill-btn" data-run-action="stop-reply" hidden>Stop reply</button><button type="submit" class="primary-pill">Send</button></div></form>' +
    '<footer class="research-thread-footer"></footer>';
  $(".discuss-shell").append(pane);
  const log = pane.querySelector(".research-thread-log"), newActivity = pane.querySelector(".research-new-activity");
  wireScroll(log, newActivity);
  const positions = new Map(), cache = new Map(), drafts = new Map(), watching = new Map(), submitting = new Set(), followNext = new Set();
  const form = pane.querySelector(".research-reply-form"), inputBox = form.querySelector("textarea"), recipients = form.querySelector("select");
  let job = null, active = "group", selection = {}, generation = 0, error = "", unread = false, groupVersion = "";
  let skillMentions;
  let imageAttachments;
  const threads = () => jobRoles(job).flatMap(role => {
    const recorded = (job.threads || []).filter(t => t.role === role);
    if (recorded.length) return recorded;
    const waiting = running(job) && !job.agent_calls?.[role]?.task && !job.drafts?.[role];
    return [{id:(waiting ? "waiting-" : "legacy-") + role, role,
      agent:reviewerIdentity(job,role).agent, legacy:!waiting, waiting}];
  });
  const available = () => threads().filter(t => active === "group" ? authorRole(t.role) : !authorRole(t.role) && t.agent === active);
  const chosen = () => available().find(t => t.id === selection[active]) ||
    available().find(t => job.agent_calls?.[t.role]?.call_id === t.id) || available()[0];
  const chatKey = thread => active === "group" && thread?.role !== "figures" ? "group" : thread?.id;
  const draftKey = () => job.id + ":" + chatKey(chosen());
  const participants = () => jobRoles(job).filter(r => ["bull","bear","risk","answer","synthesis"].includes(r))
    .map(role => ({role, ...reviewerIdentity(job,role)})).filter(p => names[p.agent]);
  const participantLabel = p => (["answer","synthesis"].includes(p.role) ? "Summary author · " + names[p.agent] : names[p.agent] + " · " + roleName(p.role,job));
  const delivery = (thread, conversation) => {
    const call = job.agent_calls?.[thread?.role];
    return (!call?.call_id || call.call_id === thread?.id ? call?.input_coverage : null) || conversation?.input_coverage;
  };
  const button = (label, action, attrs="") => '<button type="button" class="pill-btn" data-run-action="' + action + '" ' + attrs + '>' + esc(label) + '</button>';
  const body = text => '<div class="markdown">' + readableMessage(markdown(cleanResponse(text))) + '</div>';
  function revealDocument(event) {
    const target = event.target.closest('a,[data-action="file"],[data-action="open-review"]');
    if (!target || !matchMedia("(max-width: 760px)").matches) return;
    if (target.tagName !== "A" || /^(research|briefs|reviews|digests)\//.test(target.getAttribute("href") || ""))
      $("#appShell").classList.add("dock-closed");
  }
  function remember() {
    localStorage.setItem("holdview-research-thread", JSON.stringify({id:job.id, active, selection}));
  }
  function status(role, thread) {
    const all = threads().filter(t => t.role === role);
    return thread && all.at(-1)?.id !== thread.id
      ? ({completed:"Done", failed:"Failed", cancelled:"Stopped"})[cache.get(thread.id)?.status] || "Earlier call"
      : roleStatus(job, role);
  }
  function requestText(thread) {
    const call = job.agent_calls?.[thread.role];
    const task = call?.call_id === thread.id || thread.legacy ? call?.task : "";
    return task?.match(/(?:Review [A-Z0-9.^-]+ from the|Create or update the Markdown|Synthesize these independent)[\s\S]*/)?.[0] ||
      (thread.role === "figures" ? "Choose and check useful excerpts from the original PDFs." : task || "The exact request is available in the saved input.");
  }
  function message(item, thread, reply=false, detail=false) {
    if (!detail && !["message","error","warning"].includes(item.kind)) return "";
    if (item.kind === "tool") {
      const kind = item.activity_kind || item.kind;
      const label = ({webSearch:"Web search", webFetch:"Read web page", dynamicToolCall:"Tool call", mcpToolCall:"Tool call"})[kind] || kind;
      const details = Object.fromEntries(Object.entries(item).filter(([k]) => !["kind","id","at","status","activity_kind"].includes(k)));
      return '<details class="research-tool"><summary><span>' + esc(label) + '</span><small>' +
        esc(item.status || "Reported") + '</small></summary><pre>' + esc(JSON.stringify(details, null, 2)) + '</pre></details>';
    }
    if (item.kind !== "message") return '<p class="research-notice ' + (item.kind === "error" ? "is-error" : "") + '">' + esc(item.text) + '</p>';
    const final = item.phase === "final_answer";
    const response = '<header class="chat-message-header"><strong>' + esc(names[thread.agent] || thread.agent) +
      (reply && active === "group" ? ' · ' + esc(["answer","synthesis"].includes(thread.role) ? "Summary" : roleName(thread.role,job)) : "") +
      '</strong><span class="message-state' + (item.status === "streaming" ? " shimmer-text" : "") + '">' + esc(final ? reply ? "Reply" : "Final response" : item.status === "streaming" ? "Writing…" : "Agent message") + '</span></header>' + body(item.text);
    return !reply && active === "group" && final && job.brief_overview?.summary
      ? '<details class="chat-message-card research-author-response"><summary>Read the complete author response</summary>' + response + '</details>'
      : '<article class="chat-message-card">' + response + '</article>';
  }
  // What an agent is doing right now, in plain words, from its latest recorded activity.
  function nowDoing(role) {
    const rows = (job.activities || []).filter(a => a.role === role && a.kind !== "message");
    if (!rows.length) return "";
    let last = rows.reduce((x, y) => ((y.at || "") >= (x.at || "") ? y : x));
    // "Agent is reading the supplied context" says less than the part it is reading.
    if (last.kind === "stage" && /reading the supplied context/i.test(last.text || "")) {
      const reading = rows.filter(a => a.kind === "batch").reduce((x, y) => (!x || (y.at || "") >= (x.at || "") ? y : x), null);
      if (reading) last = { ...reading, at: last.at };
    }
    const ago = last.at ? Math.max(0, Math.round((Date.now() - Date.parse(last.at)) / 1000)) : null;
    const when = ago == null ? "" : ago < 60 ? " · " + ago + "s ago" : " · " + Math.round(ago / 60) + " min ago";
    const source = String(last.source || "").split("/").pop().replace(/\.(pdf|md|mhtml)$/i, "")
      .replace(/^\d{4}-\d{2}-\d{2} - /, "").replace(/ - /g, " ").replace(/^[0-9a-f]{12}-[A-Z.]+-/, "").replace(/-context$/, "").replace(/-/g, " ");
    const parts = [...new Set(rows.filter(a => a.kind === "batch").map(a => a.id))];
    const done = new Set(rows.filter(a => a.kind === "batch" && a.status === "verified").map(a => a.id)).size;
    const total = Number(/\/(\d+)/.exec(last.text || "")?.[1]) || parts.length;
    let text = last.kind === "batch"
      ? "Reading " + (/^Portfolio/.test(last.source || "") ? "your portfolio and context" : source || "sources") + (total ? " · " + done + " of " + total + " parts done" : "")
      : last.kind === "progress" ? (last.text === "Thinking" ? "Thinking it over" : last.text || "Working")
      : ["webSearch", "webFetch"].includes(last.kind) ? "Searching the web"
      : ({ "Starting agent connection": "Starting up", "Connecting to the agent": "Connecting", "Agent connected": "Connected, about to start" })[last.text] || last.text || "Working";
    return text + when;
  }
  const started = () => {
    const at = Date.parse(job.started_at || job.created || "");
    if (Number.isNaN(at)) return "";
    const min = Math.max(0, Math.round((Date.now() - at) / 60000));
    return min < 1 ? "started just now" : "running " + min + " min";
  };
  function groupSummary() {
    const reviewers = jobRoles(job).filter(r => ["bull","bear","risk"].includes(r));
    const cards = reviewers.map(role => {
      const identity = reviewerIdentity(job, role);
      const st = roleStatus(job, role);
      const live = ["Working", "Connecting"].includes(st);
      const shimmer = live ? ' class="shimmer-text"' : "";
      const doing = live ? nowDoing(role) : "";
      return '<button type="button" class="research-review-card" data-run-role="' + role + '"><strong>' +
        esc(roleName(role, job)) + '</strong><span>' + esc(names[identity.agent] || identity.agent) +
        '</span><small' + shimmer + '>' + esc(st) + ' ↗</small>' +
        (doing ? '<small class="research-now">' + esc(doing) + '</small>' : "") + '</button>';
    }).join("");
    const overview = job.brief_overview;
    return '<section class="research-group-intro"><h3>Final summary' +
      (job.summary_stale_roles?.length ? ' <small class="research-summary-date" title="A reviewer was rerun after this saved summary. Open that reviewer’s tab for the new assessment.">Earlier summary</small>' : "") + '</h3>' +
      (cards ? '<div class="research-review-cards">' + cards + '</div>' : "") + '</section>' +
      (overview?.summary ? '<section class="research-synthesis"><p class="research-eyebrow">SYNTHESIS · ' + esc(names[reviewerIdentity(job, job.kind === "review" ? "synthesis" : "answer").agent] || "Author") +
        '</p><h3>' + esc(overview.title) + '</h3><p>' + esc(overview.summary) + '</p>' +
        (overview.view ? '<p class="research-view">' + esc(overview.view) + '</p>' : "") +
        [["Supporting evidence",overview.support],["Main concern",overview.concern],["The central test",overview.test]].map(([label,point]) =>
          point?.text ? '<div class="research-summary-point"><strong>' + label + '</strong><p>' + esc(point.text) + '</p></div>' : "").join("") +
        '<p class="help">From this run’s saved brief. Open the brief for its citations and full context.</p></section>' : "");
  }
  function legacyItems(thread) {
    const activities = (job.activities || []).filter(a => a.role === thread.role && a.kind !== "stage");
    const items = activities.map(a => a.kind === "message" ? {...a, phase:"commentary"} : {...a, activity_kind:a.kind, kind:"tool"});
    const final = job.drafts?.[thread.role] || (["answer","synthesis"].includes(thread.role) ? job.text : "");
    if (final) {
      const duplicate = items.findLast(i => i.kind === "message" && i.text === final);
      if (duplicate) duplicate.phase = "final_answer";
      else items.push({kind:"message", text:final, phase:"final_answer", status:"completed"});
    }
    return items;
  }
  function render() {
    if (!job) return;
    pane.hidden = false;
    $("#agentChatPane").hidden = true; $("#sceneGroupPane").hidden = true;
    const sources = new Set((job.provenance?.attachments || []).map(s => s.path)).size;
    const roles = jobRoles(job).filter(r => r !== "figures"), done = roles.filter(r => roleStatus(job, r) === "Done").length;
    const header = pane.querySelector(".research-run-header");
    const runStatus = running(job) ? done + "/" + roles.length + " ready" : job.incomplete_roles?.length ? "Review needs attention" : job.status === "completed" ? "Research ready" : job.status;
    header.dataset.status = job.incomplete_roles?.length ? "incomplete" : job.status;
    header.querySelector(".research-run-title").textContent = job.ticker;
    patchLog(header.querySelector(".research-run-actions"), '<span class="research-run-state" role="status" aria-label="' + esc(runStatus) +
      '" title="' + esc(runStatus) + '">●</span>' + button(sources + " sources", "sources", 'title="Inspect this run’s saved context and sources"') +
      button("Details", "details", 'aria-label="Conversation details" title="Request, model, recording details, and activity"'));
    const choices = available(), thread = chosen();
    header.querySelector('[data-run-action="details"]').disabled = !thread;
    const identity = pane.querySelector(".research-thread-identity");
    const optionLabel = t => {
      const peers = choices.filter(c => c.role === t.role);
      if (t.role === "answer" && job.kind === "brief" && active === "group" && peers.length === 1) return "Final brief & chat";
      if (t.role === "figures") {
        const idx = peers.indexOf(t);
        if (idx === 0) return "PDF excerpts · 1. Pick charts";
        if (idx === 1) return "PDF excerpts · 2. Verify crops";
        return "PDF excerpts · check " + (idx + 1);
      }
      return roleName(t.role, job) + (peers.length > 1 ? " · call " + (peers.indexOf(t) + 1) : "");
    };
    const options = choices.map(t => '<option value="' + esc(t.id) + '">' + esc(optionLabel(t)) + '</option>').join("");
    const selectorSignature = active + ":" + options;
    if (identity.dataset.options !== selectorSignature) {
      identity.innerHTML = choices.length > 1 ? '<select aria-label="Run conversation">' + options + '</select>' : '<strong></strong>';
      identity.dataset.options = selectorSignature;
    }
    if (thread) {
      selection[active] = thread.id;
      const select = identity.querySelector("select"); if (select) select.value = thread.id;
      else identity.querySelector("strong").textContent = roleName(thread.role, job);
      identity.title = (names[thread.agent] || thread.agent) + " · " +
        (cache.get(chatKey(thread))?.model || reviewerIdentity(job, thread.role).model) + " · " + status(thread.role, thread);
    } else {
      identity.querySelector("strong").textContent = names[active];
      identity.title = "No reviewer assigned to this agent";
    }
    $("#agentStatus").textContent = running(job) ? "Research running" : "Saved research";
    $("#agentStatus").classList.toggle("shimmer-text", running(job));
    document.querySelectorAll("[role=tab][data-agent]").forEach(tab => {
      const tabThreads = threads().filter(t => tab.dataset.agent === "group" ? authorRole(t.role) : !authorRole(t.role) && t.agent === tab.dataset.agent);
      const replying = (tab.dataset.agent === "group" ? [cache.get("group")] : tabThreads.map(t => cache.get(t.id)))
        .some(c => c?.replies?.some(r => ["queued","running"].includes(r.status)));
      tab.classList.toggle("is-running", replying || (running(job) && tabThreads.some(t => ["Working","Connecting"].includes(status(t.role,t)))));
      tab.classList.toggle("has-run-update", tab.dataset.agent === "group" && unread && active !== "group");
    });
    const conversation = cache.get(chatKey(thread));
    const items = thread ? conversation?.items || (thread.legacy ? legacyItems(thread) : []) : [];
    const coverage = thread ? delivery(thread,conversation) : null;
    const batched = !!coverage?.total;
    const finalMemo = batched ? items.findLast(item => item.id === "result" && item.phase === "final_answer") ||
      items.findLast(item => item.phase === "final_answer") : null;
    let html = active === "group" ? groupSummary() : "";
    if (thread) {
      const displayed = batched ? (coverage.status === "completed" && finalMemo ? [finalMemo] : items.filter(i => ["error","warning"].includes(i.kind))) : items;
      const messages = displayed.map(item => message(item, thread)).join("");
      if (thread.role === "figures") {
        const figWorking = job.source_figures?.status === "working";
        html += '<p class="research-notice' + (figWorking ? " shimmer-text" : "") + '">' + esc(job.source_figures?.message || "Preparing source excerpts.") + '</p>' +
          '<details class="research-tool"><summary>Selection and crop checks</summary><ul>' + (job.source_figures?.notes || []).map(note => '<li>' + esc(note) + '</li>').join("") +
          '</ul></details><details class="research-tool"><summary>Provider messages and tools</summary>' + messages + '</details>';
      } else html += messages;
      // While a long read is under way, show the notes the agent writes after each part instead of an empty pane.
      const recorded = (job.activities || []).filter(a => a.role === thread.role && a.kind === "message" && a.text).map(a => ({ ...a, phase: "commentary" }));
      const notes = batched && coverage.status !== "completed" ? (items.some(i => i.kind === "message" && i.text) ? items.filter(i => i.kind === "message" && i.text) : recorded) : [];
      if (notes.length)
        html += '<details class="research-tool research-batch-notes" open><summary>Notes so far (' + notes.length + ')</summary>' +
          notes.slice().reverse().map(item => message(item, thread)).join("") + '</details>';
      if (batched && coverage.status !== "completed") {
        const failed = ["Failed","Stopped","Not completed","Needs attention"].includes(status(thread.role,thread));
        html += '<p class="help research-waiting' + (failed ? "" : " shimmer-text") + '">' + esc(failed ?
          "Review incomplete · " + (coverage.completed || 0) + "/" + coverage.total + " batches verified" : coverage.status === "synthesizing" ?
          "All input batches verified. Preparing the review…" :
          "Reading your sources in parts · " + (coverage.completed || 0) + " of " + coverage.total + " done" + (nowDoing(thread.role) ? " · now: " + nowDoing(thread.role) : "")) + '</p>';
      } else if (!displayed.some(item => item.kind === "message")) {
        const stage = status(thread.role, thread);
        const working = ["Working", "Connecting"].includes(stage) || (stage === "Waiting" && running(job));
        const waitText = stage === "Waiting"
          ? (running(job) && ["answer", "synthesis"].includes(thread.role) && threads().some(t => ["bull", "bear", "risk"].includes(t.role) && ["Working", "Connecting", "Waiting"].includes(status(t.role, t)))
            ? "Waiting for Bull, Bear and Risk to finish, then this agent writes the brief" + (started() ? " · " + started() : "") + "."
            : "Waiting for this conversation to start.")
          : ["Working", "Connecting"].includes(stage) ? (names[thread.agent] || "The agent") + " is working · " + (nowDoing(thread.role) || "starting") + "." +
            " Its notes appear here when it writes them; some agents only reply once they finish." : "No agent messages were recorded.";
        html += '<p class="help research-waiting' + (working ? " shimmer-text" : "") + '">' + esc(waitText) + '</p>';
      }
      for (const reply of conversation?.replies || []) {
        const targetNames = (reply.targets || []).map(role => participants().find(p => p.role === role)).filter(Boolean).map(participantLabel);
        html += '<article class="chat-message-card user"><header class="chat-message-header"><strong>Me</strong><span class="message-state">' +
          esc(active === "group" ? "To " + targetNames.join(", ") : "") + '</span></header><div class="message-text">' + esc(reply.question) + '</div>' + imageMarkup(reply.images, esc) + '</article>';
        for (const turn of reply.turns || []) {
          html += (turn.items || []).map(item => message(item, turn, true)).join("");
          if (["waiting","running"].includes(turn.status)) html += '<p class="research-notice shimmer-text">' + esc(participantLabel(turn)) + ' · ' + (turn.status === "waiting" ? "Waiting…" : "Replying…") + '</p>';
          if (turn.error && !(turn.items || []).some(i => i.kind === "error" && i.text === turn.error)) html += '<p class="research-notice is-error">' + esc(participantLabel(turn) + ": " + turn.error) + '</p>';
        }
        if (reply.error && !(reply.turns || []).some(t => t.error)) html += '<p class="research-notice is-error">' + esc(reply.error) + '</p>';
      }
    } else {
      // The agent that writes the final brief or review has no reviewer pass of its own; say what it does instead.
      const authorRoleName = job.kind === "review" ? "synthesis" : "answer";
      const writes = active !== "group" && jobRoles(job).includes(authorRoleName) && reviewerIdentity(job, authorRoleName).agent === active;
      html += writes
        ? '<div class="discuss-empty"><strong>' + esc(names[active]) + ' writes the final ' + (job.kind === "review" ? "review" : "brief") + '</strong><span>' +
          (running(job) ? "It starts once Bull, Bear and Risk finish" + (started() ? " (" + started() + " so far)" : "") + ". " : "") +
          'Its work shows in the Group tab.</span></div>'
        : '<div class="discuss-empty"><strong>No part for ' + esc(names[active]) + ' in this run</strong><span>This run did not give ' + esc(names[active]) + ' a role.</span></div>';
    }
    if (job.error) html += '<p class="research-notice is-error">' + esc(job.error) + '</p>';
    if (error) html += '<p class="research-notice is-error">Updates disconnected. ' + esc(error) + '</p>' + button("Reconnect", "reconnect");
    const key = job.id + ":" + active + ":" + (thread?.id || "");
    if (log.dataset.thread && log.dataset.thread !== key) positions.set(log.dataset.thread, {top:log.scrollTop,atBottom:log._following});
    const changed = log.dataset.thread !== key;
    let scroll = captureScroll(log, key, JSON.stringify([items,conversation?.replies]) + job.status + (job.brief_overview?.summary || ""));
    if (changed) scroll = {...scroll,...(positions.get(key) || {top:0,atBottom:false}),activity:false};
    // Loading a saved transcript is not new activity. Start at its beginning.
    if (!changed && log._awaitingLoad) scroll = {...scroll,atBottom:false,activity:false};
    log._awaitingLoad = !!(thread && !thread.waiting && !cache.has(chatKey(thread)));
    if (followNext.delete(draftKey())) scroll.atBottom = true;
    patchLog(log, html); restoreScroll(log, scroll, newActivity);
    const passPath = thread && job.agent_calls?.[thread.role]?.call_id === thread.id ? job.agent_calls[thread.role].path : "";
    pane.querySelector(".research-thread-footer").innerHTML = '<div class="button-row">' +
      (passPath ? '<button type="button" class="primary-pill" data-action="file" data-path="' + esc(passPath) + '">Open ' + esc(roleName(thread.role,job).toLowerCase()) + ' review</button>' :
      job.path ? '<button type="button" class="primary-pill" data-action="' + (job.kind === "review" ? "open-review" : "file") + '" data-symbol="' + esc(job.ticker) + '" data-path="' + esc(job.path) + '">Open ' + (job.kind === "brief" ? "brief" : "review") + '</button>' : "") +
      (running(job) ? button("Stop run", "stop") : "") + button("Personal chats", "leave") + '</div>' +
      '';
    renderComposer();
    remember();
  }
  async function loadSelected(token, force=false) {
    const thread = chosen();
    if (!thread || thread.waiting) {renderComposer(); return;}
    const key = chatKey(thread);
    const signature = thread.last_event_at || thread.started_at;
    if (!force && cache.has(key) && cache.get(key)._signature === signature) return;
    const result = await api("/api/job/thread?id=" + encodeURIComponent(job.id) + "&call=" + encodeURIComponent(key));
    if (generation !== token || !job) return;
    cache.set(key, {...result, _signature:signature}); render();
    if (result.replies?.some(r => ["queued","running"].includes(r.status))) watchReplies(job.id,key,token);
  }
  async function follow(token) {
    try {
      while (job && token === generation) {
        await loadSelected(token);
        if (!running(job)) break;
        await new Promise(resolve => setTimeout(resolve, 700));
        if (!job || token !== generation) return;
        const update = await api("/api/job?id=" + encodeURIComponent(job.id));
        if (!job || token !== generation) return;
        const wasRunning = running(job);
        if (wasRunning && !running(update)) {
          await refresh(false);
          if (!job || token !== generation) return;
        }
        job = update; error = "";
        const version = JSON.stringify(threads().filter(t => authorRole(t.role)).map(t => [t.id,t.last_event_at]));
        if (groupVersion && version !== groupVersion && active !== "group") unread = true;
        groupVersion = version;
        if (wasRunning && !running(job)) onComplete?.(job);
        render();
      }
    } catch (err) {
      if (job && token === generation) {error = err.message; render();}
    }
  }
  function select(agent) {
    active = agent; if (agent === "group") unread = false;
    render(); loadSelected(generation,true).catch(err => {if(job){error=err.message;render();}});
  }
  function mentionTargets(text) {
    const mentions = [...text.matchAll(/(?:^|\s)@(all|everyone|summary|bull|bear|risk|codex|claude|agy)\b/gi)].map(m => m[1].toLowerCase());
    if (mentions.some(m => ["all","everyone"].includes(m))) return participants().map(p => p.role);
    return [...new Set(mentions.flatMap(mention => {
      if (mention === "summary") return participants().filter(p => ["answer","synthesis"].includes(p.role)).map(p => p.role);
      const role = participants().find(p => p.role === mention);
      if (role) return [role.role];
      const reviewers = participants().filter(p => p.agent === mention && !["answer","synthesis"].includes(p.role));
      return (reviewers.length ? reviewers : participants().filter(p => p.agent === mention)).map(p => p.role);
    }))];
  }
  function targets() {
    if (active !== "group") return [chosen()?.role];
    const tagged = mentionTargets(inputBox.value);
    if (tagged.length) return tagged;
    return recipients.value === "all" ? participants().map(p => p.role) : [recipients.value];
  }
  function saveDraft() {
    if (form.dataset.conversation) drafts.set(form.dataset.conversation,{...drafts.get(form.dataset.conversation),text:inputBox.value,
      target:recipients.value === "tagged" ? drafts.get(form.dataset.conversation)?.target || "all" : recipients.value});
  }
  function renderComposer() {
    const thread = chosen(), key = draftKey(), conversation = cache.get(chatKey(thread));
    if (form.dataset.conversation !== key) {
      saveDraft();
      form.dataset.conversation = key;
      inputBox.value = drafts.get(key)?.text || "";
      skillMentions?.sync();
      form.querySelector(".research-mention-menu").hidden = true;
    }
    const busy = submitting.has(key) || conversation?.replies?.some(r => ["queued","running"].includes(r.status));
    const available = !!conversation?.reply_available && thread?.role !== "figures";
    const tagged = active === "group" ? mentionTargets(inputBox.value) : [];
    recipients.parentElement.hidden = active !== "group" || thread?.role === "figures";
    const previous = drafts.get(key)?.target || recipients.value || "all";
    const options = '<option value="all">Everyone</option>' + participants().map(p => '<option value="' + p.role + '">' + esc(participantLabel(p)) + '</option>').join("") +
      (tagged.length ? '<option value="tagged">Tagged: ' + esc(tagged.map(role => participantLabel(participants().find(p => p.role === role))).join(", ")) + '</option>' : "");
    if (recipients.innerHTML !== options) recipients.innerHTML = options;
    recipients.value = tagged.length ? "tagged" : [...recipients.options].some(o => o.value === previous) ? previous : "all";
    inputBox.disabled = !available;
    inputBox.readOnly = submitting.has(key);
    inputBox.placeholder = active === "group" ? "Message the group · @agent, @Summary, or @all" : "Reply to " + (names[thread?.agent] || "this reviewer") + "…";
    imageAttachments?.sync();
    form.querySelector('[type="submit"]').disabled = !available || busy || imageAttachments?.pending() || !(inputBox.value.trim() || imageAttachments?.selection().length);
    form.querySelector('[data-run-action="stop-reply"]').hidden = !busy || submitting.has(key);
    const replyStatus = form.querySelector(".research-reply-status");
    replyStatus.textContent = busy ? "Replying…" : "";
    replyStatus.classList.toggle("shimmer-text", busy);
    form.querySelector(".research-reply-toolbar").hidden = active !== "group" && !busy;
    const composerHint = form.querySelector(".research-reply-controls small");
    composerHint.textContent = available
      ? active === "group" ? "@ to tag · Enter to send" : "Saved evidence + conversation"
      : job.agent_calls?.[thread?.role]?.status === "incomplete" ? "Incomplete review · retry from Details."
      : thread?.role === "figures" ? "Select the final brief to chat." : "Chat opens when this agent finishes.";
    composerHint.classList.toggle("shimmer-text", !available && running(job) && thread?.role !== "figures");
    skillMentions?.refresh();
  }
  async function watchReplies(parentId,key,token) {
    const watchKey = parentId + ":" + key;
    if (watching.get(watchKey) === token) return;
    watching.set(watchKey,token);
    try {
      while (job?.id === parentId && generation === token) {
        const result = await api("/api/job/thread?id=" + encodeURIComponent(parentId) + "&call=" + encodeURIComponent(key));
        if (job?.id !== parentId || generation !== token) return;
        cache.set(key,result);
        if (chatKey(chosen()) !== key && key === "group") unread=true;
        render();
        if (!result.replies?.some(r => ["queued","running"].includes(r.status))) break;
        await new Promise(resolve => setTimeout(resolve,500));
      }
    } catch (err) {if(job?.id === parentId) toast("Reply updates disconnected. Reopen the conversation to reconnect. " + err.message);}
    finally {if(watching.get(watchKey) === token) watching.delete(watchKey);}
  }
  function mentionMenu() {
    const menu = form.querySelector(".research-mention-menu");
    const match = inputBox.value.slice(0,inputBox.selectionStart).match(/(?:^|\s)@(\w*)$/);
    if (active !== "group" || !match) {menu.hidden=true;return;}
    const entries = [{token:"all",label:"Everyone"}, ...participants().map(p => {
      const duplicate = participants().filter(other => other.agent === p.agent && !["answer","synthesis"].includes(other.role)).length > 1;
      return {token:["answer","synthesis"].includes(p.role) ? "Summary" : duplicate ? p.role[0].toUpperCase()+p.role.slice(1) : names[p.agent],label:participantLabel(p)};
    })].filter(p => (p.token + " " + p.label).toLowerCase().includes(match[1].toLowerCase()));
    menu.innerHTML = entries.map(p => '<button type="button" role="option" data-research-mention="' + esc(p.token) + '"><strong>@' + esc(p.token) + '</strong><span>' + esc(p.label) + '</span></button>').join("");
    menu.hidden = !entries.length;
  }
  function composerDraft() {
      const key = draftKey();
      if (!drafts.has(key)) drafts.set(key, {});
      return drafts.get(key);
  }
  skillMentions = setupSkillMentions({input: inputBox, api, esc,
    getDraft: composerDraft,
    enabled: () => !!job && !!chosen()});
  imageAttachments = setupChatImages({input: inputBox, api, esc, toast, getDraft: composerDraft,
    enabled: () => !!job && !!chosen(), onChange: renderComposer});
  inputBox.addEventListener("input",()=>{saveDraft();renderComposer();mentionMenu();});
  recipients.addEventListener("change",()=>{
    inputBox.value = inputBox.value.replace(/(^|\s)@(all|everyone|summary|bull|bear|risk|codex|claude|agy)\b/gi,"$1").trimStart();
    saveDraft();renderComposer();
  });
  form.querySelector(".research-mention-menu").addEventListener("click",event=>{
    const button=event.target.closest("[data-research-mention]");if(!button)return;
    const end=inputBox.selectionStart, before=inputBox.value.slice(0,end), start=before.lastIndexOf("@");
    inputBox.setRangeText("@"+button.dataset.researchMention+" ",start,end,"end");
    saveDraft();renderComposer();form.querySelector(".research-mention-menu").hidden=true;inputBox.focus();
  });
  form.querySelector(".research-mention-menu").addEventListener("keydown",event=>{
    const buttons=[...event.currentTarget.querySelectorAll("button")], index=buttons.indexOf(document.activeElement);
    if(["ArrowUp","ArrowDown"].includes(event.key)) {
      event.preventDefault();buttons[(index+(event.key==="ArrowDown"?1:buttons.length-1))%buttons.length]?.focus();
    } else if(event.key==="Escape") {
      event.preventDefault();event.stopPropagation();event.currentTarget.hidden=true;inputBox.focus();
    }
  });
  inputBox.mentionEditor.onKeyDown(event=>{
    if (skillMentions.keydown(event)) return;
    const menu=form.querySelector(".research-mention-menu");
    if (event.key === "Escape") {menu.hidden=true;event.stopPropagation();return;}
    if (event.key === "ArrowDown" && !menu.hidden) {event.preventDefault();menu.querySelector("button")?.focus();return;}
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      if(!menu.hidden){menu.querySelector("button")?.click();return;}
      form.requestSubmit();
    }
  });
  form.onsubmit = async event => {
    event.preventDefault();
    const images=imageAttachments.selection();
    const thread=chosen(), key=chatKey(thread), owner=job.id, draft=draftKey(), question=inputBox.value.trim() || (images.length ? 'Please review the attached image(s).' : '');
    const conversation=cache.get(key), to=targets();
    if(!question || imageAttachments.pending() || !conversation?.reply_available || submitting.has(draft) || conversation.replies?.some(r=>["queued","running"].includes(r.status)))return;
    submitting.add(draft);renderComposer();
    try {
      const reply=await api("/api/job/thread/reply",{id:owner,call:key,question,targets:to,skills:skillMentions.selection(),images});
      if(job?.id !== owner)return;
      conversation.replies=[...(conversation.replies || []),reply];
      cache.set(key,conversation);drafts.set(draft,{text:"",target:recipients.value});
      if(draftKey() === draft) {inputBox.value="";skillMentions.sync();imageAttachments.sync();}
      followNext.add(draft);render();watchReplies(owner,key,generation);
    } catch(err) {toast(err.message);}
    finally {submitting.delete(draft);if(job?.id === owner)renderComposer();}
  };
  async function history() {
    modal("Research runs", '<p class="help shimmer-text">Loading saved runs…</p>');
    try {
      const {runs} = await api("/api/job/runs");
      $("#modalBody").innerHTML = '<div class="agent-history-list">' + (runs.map(r =>
        '<button class="agent-history-row" data-run-id="' + esc(r.id) + '"><strong>' + esc(r.ticker) + ' · ' + esc(r.kind) +
        '</strong><small>' + esc(new Date(r.created).toLocaleString()) + ' · ' + esc(r.status) + '</small></button>').join("") || '<p>No saved research runs yet.</p>') + '</div>';
      $("#modalBody").onclick = async event => {
        const control = event.target.closest("[data-run-id]"); if (!control) return;
        try {const run = await api("/api/job?id=" + encodeURIComponent(control.dataset.runId)); $("#modal").close(); open(run);}
        catch (err) {toast(err.message);}
      };
    } catch (err) {$("#modalBody").textContent = err.message;}
  }
  function sources(context=job.provenance, retained=false) {
    const rows = context?.attachments || [];
    modal((retained ? "Original review context" : "Shared research context") + " · " + job.ticker,
      '<p>' + (retained ? "This retained review keeps its original dated facts and sources." : job.reused_from ? "New calls use this run’s frozen context. Retained reviews keep their original inputs." : "Every reviewer starts with this run’s frozen context. The author also receives their responses.") + '</p><div class="markdown"><ul>' +
      rows.map(source => '<li><a href="' + esc(source.path) + (source.page ? "#page=" + Number(source.page) : "") + '">' + esc(source.name || source.path.split("/").at(-1)) +
        '</a><small class="help"> ' + esc(source.report_date || source.captured || "Date not recorded") + '</small></li>').join("") + '</ul></div>' +
      (context?.evidence ? '<button class="pill-btn" data-action="file" data-path="' + esc(context.evidence) + '">Open frozen context</button>' : "") +
      '<p><a href="/api/job/activity?id=' + encodeURIComponent(job.id) + '" download>Download recorded activity</a></p>' +
      '<details><summary>Shared instructions</summary><pre>' + esc((retained ? context?.agent_instructions : job.agent_instructions) || "Not recorded for this older run.") + '</pre></details>');
    $("#modalBody").onclick = event => {
      revealDocument(event);
      if (event.target.closest("a,[data-action=file]")) $("#modal").close();
    };
  }
  function details() {
    const thread = chosen(); if (!thread) return;
    const conversation = cache.get(chatKey(thread));
    const model = conversation?.model || reviewerIdentity(job, thread.role).model;
    const retained = job.retained_contexts?.[thread.role];
    const coverage = delivery(thread,conversation);
    const activity = (conversation?.items || (thread.legacy ? legacyItems(thread) : [])).filter(i => i.kind !== "message");
    const followUps = (conversation?.replies || []).flatMap(reply => (reply.turns || []).map(turn => {
      const items = (turn.items || []).filter(i => i.kind !== "message");
      return items.length ? '<h4>' + esc(participantLabel(turn)) + '</h4>' + items.map(item => message(item,turn,true,true)).join("") : "";
    })).join("");
    modal("Conversation details", '<p><strong>' + esc(names[thread.agent] || thread.agent) + ' · ' + esc(roleName(thread.role,job)) + '</strong></p>' +
      '<p class="help">' + esc(model) + ' · ' + esc(status(thread.role,thread)) + '</p>' +
      (thread.legacy || thread.restored_legacy ? '<p class="help">Earlier run: showing the saved request, reported activity and response. A complete conversation was not recorded.</p>' : "") +
      (retained ? '<p class="help">Retained review · ' + esc(retained.created || "earlier run") + '. Uses its original saved inputs.</p>' + button("Inspect original context","retained-sources") : "") +
      '<details class="research-request"><summary>Holdview’s request · ' + esc(roleName(thread.role,job)) + '</summary><p class="research-request-text">' + esc(requestText(thread)) + '</p></details>' +
      button("Inspect exact input","input") +
      (["bull","bear","risk"].includes(thread.role) && !running(job) ? button("Retry this reviewer","rerun-role",'title="Use this run’s original saved evidence"') : "") +
      (coverage ? '<h3>Source delivery</h3><p>' + esc((coverage.completed || 0) + "/" + coverage.total + " batches verified" +
        (coverage.source_count ? " · " + coverage.source_count + " sources" : "")) +
        '</p><details><summary>Delivery record</summary><pre>' + esc(JSON.stringify(coverage,null,2)) + '</pre></details>' : "") +
      (coverage ? '<details><summary>Source batch notes</summary>' +
        (conversation?.items || []).filter(i => i.kind === "message" && i.phase !== "final_answer").map(item => message(item,thread,false,true)).join("") + '</details>' : "") +
      '<h3>Reported activity</h3>' + (activity.length ? activity.map(item => message(item,thread,false,true)).join("") : '<p class="help">No detailed activity was recorded.</p>') + followUps);
    $("#modalBody").onclick = event => {
      const action = event.target.closest("[data-run-action]")?.dataset.runAction;
      if (action === "input") input();
      if (action === "retained-sources") sources(retained,true);
      if (action === "rerun-role") {
        event.target.disabled=true;
        api("/api/job/rerun-role",{id:job.id,role:thread.role}).then(run=>{
          $("#modal").close();open(run,{active});
        }).catch(err=>{event.target.disabled=false;toast(err.message);});
      }
    };
  }
  async function input() {
    const thread = chosen(); if (!thread) return;
    modal("Exact agent input", '<p class="help shimmer-text">Loading saved input…</p>');
    try {
      const text = thread.prompt_path ? (await api("/api/file?path=" + encodeURIComponent(thread.prompt_path))).content : job.agent_calls?.[thread.role]?.task;
      const meta = cache.get(chatKey(thread));
      const call = job.agent_calls?.[thread.role];
      const instructions = (job.retained_contexts?.[thread.role] || job).agent_instructions;
      $("#modalBody").innerHTML = '<p class="help">' + esc(names[thread.agent] || thread.agent) + ' · ' + esc(roleName(thread.role, job)) + '</p>' +
        '<p class="help">Model: ' + esc(meta?.model || reviewerIdentity(job,thread.role).model) + ' · Reasoning: ' + esc(call?.effort || "CLI default") +
        ' · Web: ' + (call?.web === false ? "off" : call?.web ? "allowed" : "not recorded") + '</p>' +
        (meta?.thread_id ? '<p class="help">Provider conversation: <code>' + esc(meta.thread_id) + '</code></p>' : "") +
        '<pre>' + esc(text || "Exact input was not recorded for this older run.") + '</pre>' +
        '<details><summary>Shared instructions sent to the agent</summary><pre>' + esc(instructions || "Not recorded for this older run.") + '</pre></details>';
    } catch (err) {$("#modalBody").textContent = err.message;}
  }
  pane.addEventListener("change", event => {
    if (!event.target.matches(".research-thread-identity select")) return;
    selection[active] = event.target.value; render(); loadSelected(generation).catch(err => toast(err.message));
  });
  pane.addEventListener("click", event => {
    revealDocument(event);
    const target = event.target.closest("[data-run-action],[data-run-role]"); if (!target) return;
    if (target.dataset.runRole) {
      const thread = threads().find(t => t.role === target.dataset.runRole); if (!thread) return;
      selection[thread.agent] = thread.id; selectTab(thread.agent); return;
    }
    const action = target.dataset.runAction;
    if (action === "leave") leave();
    else if (action === "history") history();
    else if (action === "sources") sources();
    else if (action === "details") details();
    else if (action === "retained-sources") sources(job.retained_contexts?.[chosen()?.role], true);
    else if (action === "input") input();
    else if (action === "reconnect") {error="";follow(++generation);}
    else if (action === "stop") api("/api/jobs/stop", {id:job.id}).catch(err => toast(err.message));
    else if (action === "stop-reply") {
      const reply = cache.get(chatKey(chosen()))?.replies?.find(r => ["queued","running"].includes(r.status));
      if (reply) api("/api/jobs/stop",{id:reply.id}).catch(err => toast(err.message));
    }
  });
  function open(run, saved={}) {
    beforeOpen?.();
    cache.clear();
    const route = new URLSearchParams(location.hash.slice(1));
    if (!saved.active && route.get("view") === "job" && route.get("id") === run.id) {
      try {const previous=JSON.parse(localStorage.getItem("holdview-research-thread"));if(previous?.id === run.id)saved=previous;}catch {}
    }
    job = run; active = saved.active || "group"; selection = saved.selection || {};
    error = ""; unread = false;
    groupVersion = JSON.stringify(threads().filter(t => authorRole(t.role)).map(t => [t.id,t.last_event_at]));
    pane.hidden = false; $(".agent-dock").classList.add("is-research-run");
    $("#appShell").classList.remove("dock-closed"); ++generation; selectTab(active); follow(generation);
  }
  function close() {
    generation++; job = null; pane.hidden = true; $(".agent-dock").classList.remove("is-research-run");
    document.querySelectorAll("[role=tab][data-agent]").forEach(t => {t.classList.remove("has-run-update","is-running");});
    localStorage.removeItem("holdview-research-thread");
  }
  return {open, close, select, history, get isOpen(){return !!job;}, async restore() {
    try {const saved=JSON.parse(localStorage.getItem("holdview-research-thread")); if(saved?.id) open(await api("/api/job?id="+encodeURIComponent(saved.id)),saved);}
    catch {localStorage.removeItem("holdview-research-thread");}
  }};
}
