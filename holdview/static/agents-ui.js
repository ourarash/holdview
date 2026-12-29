import {readableMessage} from "./message-reading.js";
import {chatPrompts, promptCards} from "./chat-prompts.js";
import {captureScroll, restoreScroll, patchLog, wireScroll} from "./chat-scroll.js";
import {setupChatContext} from "./chat-context-ui.js";
import { sizeText } from "./ui-format.js";
import { renderChatModelOptions } from "./proseview-model-picker.js";
import {setupResearchThreads} from "./research-threads.js";
import {setupMerrillCollect} from "./merrill-collect-ui.js";
import {setupSkillMentions} from "./chat-skills.js";
import {setupChatImages, imageMarkup} from "./chat-images.js";
import {listCardSkeleton} from "./skeletons.js";

// Proseview's dock, composer, model controls and Group surfaces, wired to
// Holdview's file-backed research jobs rather than manuscript editing.
export function setupAgentUI(host) {
  const { state, api, esc, markdown, modal, toast, refresh, pollJob, renderContexts } = host;
  const $ = (s) => document.querySelector(s),
    $$ = (s) => [...document.querySelectorAll(s)];
  const inspectContext=setupChatContext({...host,openFile:host.openFile});
  const names = { codex: "Codex", claude: "Claude", agy: "Agy" };
  const fresh = (model = "", effort = "") => ({
    id: crypto.randomUUID(),
    history: [],
    messages: [],
    queue: [],
    promoteNow: false,
    busy: false,
    draft: "",
    model,
    effort,
    job: "",
    title: "",
  });
  const makeGroup = () => ({
    ...fresh(),
    participants: [
      { name: "Analyst", agent: "codex", model: "", effort: "" },
      { name: "Challenger", agent: "claude", model: "", effort: "" },
    ],
    source: null,
  });
  const makeScope = (caseInfo = null) => ({
    caseInfo,
    restored: false,
    chats: Object.fromEntries(Object.keys(names).map((a) => [a, fresh()])),
    group: makeGroup(),
  });
  const scopes = new Map([["global", makeScope()]]);
  let scopeKey = "global",
    activeCase = null;
  let chats = scopes.get("global").chats;
  let group = scopes.get("global").group;
  const setGroupSession = (next) => {
    group = next;
    scopes.get(scopeKey).group = next;
  };
  let active = "codex",
    modelTarget = null,
    restored = false;
  const catalogs = {},
    catalogRequests = {};
  const panel = $(".agent-dock");
  const contextPreview = $("#discussPromptContext");
  let contextPreviewRequest = 0;
  let researchThreads;
  let merrillCollect;
  const current = () => (active === "group" ? group : chats[active]);
  const chatSkills = setupSkillMentions({input: $("#chatInput"), api, esc,
    getDraft: () => chats[active] || chats.codex, enabled: () => !!chats[active]});
  const groupSkills = setupSkillMentions({input: $("#groupInput"), api, esc,
    getDraft: () => group, enabled: () => true});
  const chatImages = setupChatImages({input: $('#chatInput'), api, esc, toast, getDraft: () => chats[active] || chats.codex});
  const groupImages = setupChatImages({input: $('#groupInput'), api, esc, toast, getDraft: () => group});
  const activeCaseInfo = () => (scopeKey.startsWith("case:") ? scopes.get(scopeKey)?.caseInfo || activeCase : null);
  const expandedContextTrigger = () => panel.querySelector('[data-agent-action="prompt-context"][aria-expanded="true"]');
  function closePromptContext() {
    contextPreview.hidden = true;
    expandedContextTrigger()?.setAttribute("aria-expanded", "false");
  }
  function hidePopovers() {
    chatSkills.hide(); groupSkills.hide();
    closePromptContext();
    for (const id of ["discussModelPicker", "discussSendMenu", "discussContextPicker", "discussHistoryMenu"]) {
      const el = $("#" + id);
      if (el) el.hidden = true;
    }
    $$(".group-model-picker").forEach((e) => (e.hidden = true));
    $$(".discuss-model-chip,.discuss-send-more-btn,.discuss-context-button,[data-agent-action='history']").forEach((e) =>
      e.setAttribute("aria-expanded", "false"),
    );
    modelTarget = null;
  }
  function replyActions(message, copyCaseId) {
    const source = esc(message.source);
    const index = message.messageIndex;
    const copyButton = `<button type="button" class="${copyCaseId ? "chat-reply-action" : "pill-btn"}"
      data-copy-chat="${source}" data-message="${index}"${copyCaseId ? ` data-copy-case="${esc(copyCaseId)}"` : ""}>Copy as comment</button>`;
    const cases = (state.findings?.cases || []).filter((c) => c.status === "open")
      .map((c) => `<option value="${esc(c.id)}">${esc(c.number ? c.number + " · " + c.title : c.title)}</option>`).join("");
    return `<div class="message-bubble-actions">
      ${copyCaseId ? copyButton : `<details class="message-copy-picker">
        <summary class="chat-reply-action">Copy as comment</summary>
        <div class="chat-reply-form message-copy-form">
          <label>Case <select>${cases}<option value="">New case</option></select></label>
          ${copyButton}
        </div>
      </details>`}
      <details class="keep-finding-picker" data-keep-source="${source}" data-keep-message="${index}">
        <summary class="chat-reply-action">Keep as finding</summary>
        <form class="chat-reply-form keep-finding-form" data-keep-form>
          <label>Title <input type="text" name="title" maxlength="160" required placeholder="Short summary of this suggestion"></label>
          <label>Priority <select name="priority"><option value="P0">P0 · High</option><option value="P1" selected>P1 · Medium</option><option value="P2">P2 · Low</option></select></label>
          <label>Selected passage <textarea name="quote" required>${esc((message.text || "").trim())}</textarea></label>
          <div class="button-row">
            <button type="submit" class="pill-btn" data-keep-mode="finding">Save as finding</button>
            <button type="submit" class="pill-btn" data-keep-mode="case">Work through in a case</button>
          </div>
          <span class="keep-finding-status" role="status" aria-live="polite"></span>
        </form>
      </details>
    </div>`;
  }
  function messageCard(message, groupMessage = false, copyCaseId = "") {
    const user = message.role === "user";
    const name = user ? "Me" : message.name || names[message.agent] || "Assistant";
    const body = user
      ? `<div class="message-text markdown">${readableMessage(markdown(message.text))}</div>${imageMarkup(message.images, esc)}`
      : `<div class="markdown">${readableMessage(markdown(message.text))}</div>`;
    const status = message.status && message.status !== "completed"
      ? `<span class="message-state${["queued", "running", "responding", "waiting", "streaming"].includes(message.status) ? " shimmer-text" : ""}">${esc(message.status)}</span>`
      : "";
    return (
      `<article class="chat-message-card ` +
      `${groupMessage ? "group-turn-card " : ""}` +
      `${user ? "user is-user" : "assistant"}` +
      `"><header class="chat-message-header ` +
      `${groupMessage ? "group-turn-head" : ""}` +
      `"><span class="chat-message-name">` +
      `${esc(name)}` +
      `</span>${status}${user ? Object.entries(message.context_paths || {}).map(([role,path])=>`<button class="text-button message-context" data-turn-context="${esc(path)}">Context${role === "answer" ? "" : " · "+esc(role)}</button>`).join("") : ""}</header>` +
      `${body}` +
      (!user && !groupMessage && message.source && message.status === "completed" ? replyActions(message, copyCaseId) : "") +
      `</article>`
    );
  }
  function queuedMessageCard(item, index, total) {
    const label = index === 0 ? (total > 1 ? "Queued · Next" : "Queued") : `Queued · #${index + 1}`;
    const sending = Boolean(item.sending);
    const shortLabel = esc(item.text.slice(0, 48) || "question");
    const clockSvg =
      `<svg width="11" height="11" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">` +
      `<circle cx="8" cy="8" r="6.25"></circle><path d="M8 4.6v3.6l2.3 1.3"></path></svg>`;
    return (
      `<article class="chat-message-card user is-user is-queued" data-queued-id="${esc(item.id)}">` +
      `<header class="chat-message-header"><span class="chat-message-name">Me</span><span class="message-state"></span></header>` +
      `<div class="message-text markdown">${readableMessage(markdown(item.text))}</div>${imageMarkup(item.images, esc)}` +
      `<div class="discuss-message-queue-bar" role="status">` +
      `<span class="discuss-message-queue-status">${clockSvg}<span>${esc(sending ? "Sending…" : label)}</span></span>` +
      `<span class="discuss-message-queue-actions">` +
      `<button type="button" class="discuss-queue-action discuss-queue-promote" data-queue-action="send-now" data-queue-id="${esc(item.id)}" title="Stop the current turn and run this message now" aria-label="Send queued ${shortLabel} now"${sending ? " disabled" : ""}>${sending ? "Sending…" : "Send now"}</button>` +
      `<button type="button" class="discuss-queue-action discuss-queue-edit" data-queue-action="edit" data-queue-id="${esc(item.id)}" title="Move this queued message back to the composer" aria-label="Edit queued ${shortLabel}"${sending ? " disabled" : ""}>Edit</button>` +
      `<button type="button" class="discuss-queue-action discuss-queue-remove" data-queue-action="remove" data-queue-id="${esc(item.id)}" aria-label="Remove ${shortLabel} from queue"${sending ? " disabled" : ""}>Remove</button>` +
      `</span></div></article>`
    );
  }
  function updateChatSendControls(conversation = chats[active]) {
    const sendBtn = $("#sendChat");
    const sendNowBtn = $("#discussSendNow");
    if (!sendBtn) return;
    const busy = Boolean(conversation?.busy);
    const hasContent = Boolean($("#chatInput").value.trim() || chatImages.selection().length);
    const disabled = chatImages.pending() || !hasContent;
    sendBtn.disabled = disabled;
    sendBtn.classList.toggle("is-queue", busy);
    sendBtn.setAttribute("aria-label", busy ? "Queue" : "Send");
    sendBtn.title = busy ? "Queue message (Enter) · ⌘/Ctrl+Enter to send now" : "Send message";
    if (sendNowBtn) {
      sendNowBtn.hidden = !busy;
      sendNowBtn.disabled = disabled;
    }
  }
  function caseEmptyCard(caseInfo, selected = "") {
    const cards = [
      { id: "options", title: "Compare options", desc: "Walk through the tradeoffs, tax friction, and next steps." },
      { id: "portfolio_review", title: "Review my portfolio", desc: "Up to 5 direct, position-specific actions grounded in your holdings, findings, and cases." },
      { id: "tax_review", title: "Year-end tax & harvest review", desc: "Check 2026 realized gains, taxable loss lots, and 30-day wash-sale risks (including RSU vests)." },
    ];
    const shown = selected ? cards.filter((c) => c.id === selected) : cards;
    return (
      `<div class="discuss-empty">` +
      `<span>${selected ? "Edit the question below, then Send." : "Discuss this case across Codex, Claude, or Agy. Each tab keeps its own thread."}</span>` +
      `<div class="chat-prompt-grid">` +
      (shown.length ? shown : cards)
        .map(
          (c) =>
            `<button type="button" class="chat-prompt-card" aria-pressed="${c.id === selected}" data-case-starter="${c.id}">` +
            `<strong>${esc(c.title)}</strong><small>${esc(c.desc)}</small></button>`,
        )
        .join("") +
      `</div></div>`
    );
  }
  function renderChat() {
    if (researchThreads?.isOpen || merrillCollect?.isOpen) return;
    const conversation = chats[active];
    if (!conversation) return;
    const caseInfo = activeCaseInfo();
    const copyCaseId = caseInfo?.id || "";
    state.discussionOrigin=conversation.origin;
    queueMicrotask(renderContexts);
    const scroll=captureScroll($("#chatLog"),conversation.id,conversation.messages.map(m=>m.text).join("").length+":"+conversation.messages.length);
    if(conversation.followNext){scroll.atBottom=true;conversation.followNext=false;}
    patchLog($("#chatLog"),
      (caseInfo ? `<aside class="chat-pinned case-chat-banner"><strong>${esc(caseInfo.number ? `${caseInfo.number} · ${caseInfo.title}` : caseInfo.title)}</strong><span>Linked case thread · ${esc(names[active] || active)}</span></aside>` : "") +
      (conversation.origin ? `<aside class="chat-pinned"><button class="chat-context-origin" data-agent-action="inspect-context"><strong>${esc(conversation.origin.label || "Saved original post")}</strong><span>Inspect saved review and inputs ⓘ</span></button><p>Saved inputs keep their dates. Added sources are listed separately.</p></aside>` : "") +
      (conversation.messages.length || (conversation.queue || []).length
        ? conversation.messages.map((m,index)=>messageCard({...m,source:conversation.lastPath,messageIndex:index}, false, copyCaseId)).join("") +
          (conversation.queue || []).map((item,index,arr)=>queuedMessageCard(item,index,arr.length)).join("")
        : (caseInfo ? caseEmptyCard(caseInfo, conversation.promptCard) : promptCards(esc,conversation.promptCard,{hasContext:Boolean(conversation.origin || conversation.ticker || (state.attachments || []).some(a=>!a.viaMention))}))));
    if(conversation.lastPath && !conversation.busy && conversation.messages.at(-1)?.status!=='failed' &&
       (conversation.updatedBrief || conversation.ticker || conversation.origin?.claim_id)) {
      const actions=document.createElement("div");actions.className="chat-save-actions button-row";
      const update=state.data.brief_changes?.find((c)=>c.id===conversation.updateId);
      actions.innerHTML=conversation.updatedBrief
        ? `<button class="pill-btn" data-open-chat-update>${conversation.updatedBrief.startsWith('briefs/')?'Open updated brief':'Review proposed update'}</button>${update?.can_undo?'<button class="pill-btn" data-undo-chat-update>Undo brief update</button>':''}<span class="help">${conversation.updateUndone?'Update undone.':'Saved from your request. The earlier brief is preserved.'}</span>`
        : (conversation.ticker ? `<details class="chat-save-menu">
            <summary class="chat-reply-action">Save to research</summary>
            <div class="workspace-options-menu">
              <button type="button" data-save-chat="review">Save updated review</button>
              <button type="button" data-save-chat="brief">Apply answer to brief</button>
            </div>
          </details>` : "") +
          (conversation.origin?.claim_id ? '<button class="pill-btn" data-record-chat>Record new stance</button>' : "");
      actions.onclick=async(e)=>{
        if(e.target.closest('[data-open-chat-update]'))return host.openFile?.(conversation.updatedBrief);
        if(e.target.closest('[data-undo-chat-update]')) {
          e.target.disabled=true;
          try {await api('/api/brief/change/resolve',{id:update.id,hash:update.current_hash,action:'undo'});await refresh();conversation.updateUndone=true;renderChat();toast('Brief update undone');}
          catch(error){e.target.disabled=false;toast(error.message);}return;
        }
        const control=e.target.closest('[data-save-chat],[data-record-chat]');if(!control)return;
        const savingAgent=active;
        if(control.hasAttribute('data-record-chat'))return document.dispatchEvent(new CustomEvent('holdview-record-stance',{detail:{id:conversation.origin.claim_id,path:conversation.lastPath}}));
        const menu = control.closest(".chat-save-menu");
        menu.open = false;
        menu.querySelector("summary").focus({ preventScroll: true });
        for (const button of menu.querySelectorAll("button")) button.disabled = true;
        try { const answer=await api('/api/file?path='+encodeURIComponent(conversation.lastPath));
          let result=await api('/api/discussion/save',{path:conversation.lastPath,hash:answer.hash,ticker:conversation.ticker,kind:control.dataset.saveChat});
          if(result.id) {
            conversation.busy=true;conversation.job=result.id;
            conversation.progress='Preparing the brief’s visual summary';
            renderChat();busyTab(savingAgent,true);
            result=await pollJob(result.id,(job)=>{
              conversation.progress=job.source_figures?.status==='working'?job.source_figures.message:'Preparing the brief’s visual summary and checking sources';
              if(current()===conversation)renderChat();
            });
            if(result.status!=='completed')throw Error(result.error || 'The brief could not be saved. Your chat answer is preserved.');
            conversation.lastPath=result.chat_result.path;conversation.origin=result.chat_result.origin;
            conversation.updatedBrief=result.chat_result.updated_brief;conversation.updateId=result.id;conversation.updateUndone=false;
            conversation.attachments=[];
            const receipt={role:'assistant',agent:savingAgent,text:result.chat_result.text};
            conversation.messages.push({...receipt,status:'completed'});conversation.history.push(receipt);
            if(current()===conversation){state.discussionOrigin=conversation.origin;state.attachments=[];}
            result={path:result.path};
          }
          await refresh(false);toast(control.dataset.saveChat==='brief'?(result.path.startsWith('briefs/')?'Brief updated · open Brief to compare or Undo':'The brief changed; a separate proposal was saved'):'New review saved; the earlier review is unchanged');
          if(current()===conversation)host.openFile?.(result.path);
        }catch(error){toast(error.message);}finally{conversation.busy=false;busyTab(savingAgent,false);if(current()===conversation)renderChat();}
      };
      $("#chatLog").append(actions);
    }
    updateChatSendControls(conversation);
    const queuedCount = (conversation.queue || []).length;
    $("#chatLog").setAttribute("aria-busy", String(conversation.busy));
    $("#agentStatus").textContent = conversation.busy ? (queuedCount ? `Working · ${queuedCount} queued` : "Working") : "Ready";
    $("#agentStatus").classList.toggle("shimmer-text", conversation.busy);
    $("#discussTurnStatus").hidden = !conversation.busy;
    $("#discussTurnState").textContent = (conversation.progress || "Reading the supplied evidence") + (queuedCount ? ` · ${queuedCount} queued` : "");
    $("#discussTurnState").classList.toggle("shimmer-text", conversation.busy);
    updateModelChip();
    updateContextLabel();
    restoreScroll($("#chatLog"),scroll,$("#chatNewActivity"));
  }
  function updateContextLabel() {
    const contextButton = $("#discussSees");
    const label = $("#discussSeesLabel");
    const caseInfo = activeCaseInfo();
    if (caseInfo) {
      label.textContent = "Case · " + (caseInfo.number || caseInfo.title);
      contextButton.title = "Prompt context: case details, comments, linked finding facts, policy, portfolio";
      return;
    }
    const ticker = draftMarketContext(current(), caseInfo, active === "group").ticker;
    label.textContent = current().origin ? "Saved context" : ticker ? "Holding context" : "Context";
    contextButton.title =
      "Prompt context: policy, snapshot" +
      (ticker ? ", " + ticker : "") +
      (state.attachments.length ? ", " + state.attachments.length + " attached sources" : "");
  }
  function switchTab(agent) {
    if (![...Object.keys(names), "group"].includes(agent)) return;
    merrillCollect?.close();
    if (!researchThreads?.isOpen) {
      if (active === "group") group.draft = $("#groupInput").value;
      else {chats[active].draft = $("#chatInput").value;chats[active].attachments=state.attachments;}
    }
    hidePopovers();
    active = agent;
    state.agent = agent;
    if(agent!=="group" && !researchThreads?.isOpen){state.attachments=chats[agent].attachments || [];state.discussionOrigin=chats[agent].origin;queueMicrotask(renderContexts);}
    $$("[role=tab][data-agent]").forEach((b) => {
      const on = b.dataset.agent === agent;
      b.classList.toggle("active", on);
      b.setAttribute("aria-selected", String(on));
    });
    if (researchThreads?.isOpen) {researchThreads.select(agent); return;}
    $("#agentChatPane").hidden = agent === "group";
    $("#sceneGroupPane").hidden = agent !== "group";
    if (agent === "group") {
      $("#groupInput").value = group.draft;
      renderGroup();
    } else {
      $("#chatInput").value = chats[agent].draft;
      autoSizeChatInput();
      renderChat();
    }
    chatSkills.sync(); groupSkills.sync(); chatImages.sync(); groupImages.sync();
  }
  function openGroup() {
    if (researchThreads?.isOpen) leaveResearch();
    $("#appShell").classList.remove("dock-closed");
    switchTab("group");
    $("#groupInput").focus();
  }
  async function loadCatalog(agent) {
    if (catalogs[agent]) return catalogs[agent];
    if (!catalogRequests[agent])
      catalogRequests[agent] = api("/api/agents/models?agent=" + encodeURIComponent(agent))
        .then((r) => (catalogs[agent] = r.catalog))
        .finally(() => delete catalogRequests[agent]);
    return catalogRequests[agent];
  }
  function fallbackCatalog(agent) {
    return {
      agent,
      models: [],
      default: {
        model: "",
        label: "Default",
        effort: "",
        source: names[agent] + " CLI settings",
      },
    };
  }
  function modelLabel(agent, selection) {
    const catalog = catalogs[agent],
      row = catalog?.models.find((m) => m.id === selection.model);
    return selection.model ? row?.label || selection.model : catalog?.default.label || "Default";
  }
  function updateModelChip() {
    if (active === "group") return;
    const selection = chats[active],
      catalog = catalogs[active];
    $("#discussModelName").textContent = modelLabel(active, selection);
    const effort =
      selection.effort ||
      (selection.model
        ? catalog?.models.find((m) => m.id === selection.model)?.default_effort
        : catalog?.default.effort) ||
      "";
    $("#discussModelEffort").textContent = effort;
    $("#discussModelSeparator").hidden = !effort;
    const chip = $("#discussModelChip");
    chip.dataset.inherited = String(!selection.model && !selection.effort);
    chip.disabled = selection.busy;
    chip.setAttribute("aria-label", "Choose a model");
    chip.title = selection.model
      ? "Model pinned to this conversation"
      : "Follow " + names[active] + " CLI settings";
  }
  function modelPanelHtml(prefix) {
    return (
      `<div class="discuss-model-picker-head"><strong>Model</strong><span>Applies from your next` +
      ` message</span></div><div id="` +
      `${prefix}` +
      `List" class="discuss-model-list" role="radiogroup" aria-label="Model"></div><div` +
      ` class="discuss-model-effort-head"><strong>Reasoning effort</strong><span id="` +
      `${prefix}` +
      `Desc"></span></div><div id="` +
      `${prefix}` +
      `Efforts" class="discuss-model-efforts" role="group" aria-label="Reasoning effort"></div><p id="` +
      `${prefix}` +
      `Foot" class="discuss-model-foot"></p>`
    );
  }
  async function openModelPicker(target = null) {
    const isGroup = target !== null,
      selection = isGroup ? group.participants[target] : chats[active],
      agent = isGroup ? selection.agent : active;
    if ((isGroup ? group : selection).busy) return;
    const element = isGroup ? $("#groupModelPicker" + target) : $("#discussModelPicker");
    const opening = element.hidden;
    hidePopovers();
    if (!opening) return;
    modelTarget = { target, selection, agent };
    // Repainting options detaches the clicked button. Keep its original click
    // inside the popup so the document's outside-click handler does not close it.
    element.onclick = (event) => event.stopPropagation();
    element.hidden = false;
    const chip = isGroup ? $("#groupModelChip" + target) : $("#discussModelChip");
    chip.setAttribute("aria-expanded", "true");
    const prefix = isGroup ? "groupModel" + target : "discussModel";
    if (isGroup) element.innerHTML = modelPanelHtml(prefix);
    else {
      $("#discussModelList").innerHTML = '<p class="help shimmer-text">Loading models from ' + names[agent] + "…</p>";
    }
    let note = "";
    try {
      await loadCatalog(agent);
    } catch (error) {
      note = error.message + " Follow CLI settings to continue.";
    }
    if (modelTarget?.selection !== selection) return;
    function paint() {
      const catalog = catalogs[agent] || fallbackCatalog(agent);
      renderChatModelOptions({
        catalog,
        selection,
        agentLabel: names[agent],
        list: $("#" + prefix + "List"),
        efforts: $("#" + prefix + "Efforts"),
        description: $("#" + prefix + (isGroup ? "Desc" : "EffortDesc")),
        foot: $("#" + prefix + "Foot"),
        note,
        chooseModel(id) {
          selection.model = id;
          const row = catalog.models.find((m) => m.id === id);
          selection.effort = id ? row?.default_effort || "" : "";
          paint();
          if (isGroup) updateGroupModelChip(target);
          else updateModelChip();
        },
        chooseEffort(id) {
          selection.effort = id;
          paint();
          if (isGroup) updateGroupModelChip(target);
          else updateModelChip();
        },
      });
    }
    paint();
    if (isGroup) updateGroupModelChip(target);
    else updateModelChip();
  }
  function updateGroupModelChip(i) {
    const p = group.participants[i],
      el = $("#groupModelChip" + i);
    if (el) {
      el.querySelector(".discuss-model-name").textContent = modelLabel(p.agent, p);
      el.title = p.name + " · " + names[p.agent] + (p.effort ? " · " + p.effort : "");
      el.disabled = group.busy;
    }
  }
  function renderGroupModels() {
    $("#groupModelControls").innerHTML = group.participants
      .map(
        (p, i) =>
          `<div class="group-model-control"><button id="groupModelChip` +
          `${i}` +
          `" type="button" class="discuss-model-chip group-model-chip" data-agent-action="group-model"` +
          ` data-seat="` +
          `${i}` +
          `" aria-label="Model for ` +
          `${esc(p.name)}` +
          `" aria-haspopup="dialog" aria-expanded="false" ` +
          `${group.busy ? "disabled" : ""}` +
          `><span>` +
          `${esc(p.name)}` +
          `</span><span class="discuss-model-sep">·</span><span class="discuss-model-name">` +
          `${esc(modelLabel(p.agent, p))}` +
          `</span><span class="discuss-model-caret">▾</span></button><div id="groupModelPicker` +
          `${i}` +
          `" class="discuss-model-picker group-model-picker" role="dialog" aria-label="Choose ` +
          `${esc(p.name)}` +
          ` model" hidden></div></div>`,
      )
      .join("");
  }
  function participantPicker() {
    return (
      `<div class="group-participant-picker">` +
      "".concat(
        group.participants
          .map(
            (p, i) =>
              `<label class="group-participant-choice">Participant ` +
              "".concat(i + 1) +
              `<input data-profile-name="` +
              "".concat(i) +
              `" aria-label="Participant ` +
              "".concat(i + 1) +
              ` name" value="` +
              "".concat(esc(p.name)) +
              `" maxlength="60" ` +
              "".concat(group.busy ? "disabled" : "") +
              `><select data-profile-agent="` +
              "".concat(i) +
              `" aria-label="Participant ` +
              "".concat(i + 1) +
              ` agent" ` +
              "".concat(group.busy ? "disabled" : "") +
              `>` +
              "".concat(
                Object.keys(names)
                  .map((a) => `<option value="${a}" ${a === p.agent ? "selected" : ""}>${names[a]}</option>`)
                  .join(""),
              ) +
              `</select></label>`,
          )
          .join(""),
      ) +
      `</div><label class="group-participant-count">Participants <select id="groupCount"` +
      ` aria-label="Number of participants" ` +
      `${group.busy ? "disabled" : ""}` +
      `><option value="2" ` +
      `${group.participants.length === 2 ? "selected" : ""}` +
      `>2 assistants</option><option value="3" ` +
      `${group.participants.length === 3 ? "selected" : ""}` +
      `>3 assistants</option></select></label>`
    );
  }
  function renderGroup() {
    groupSkills.refresh();
    if (researchThreads?.isOpen || merrillCollect?.isOpen) return;
    const scroll=captureScroll($("#groupBody"),group.id,group.messages.map(m=>m.text).join("").length+":"+group.messages.length);
    const target = $("#groupTargetSelect"),
      previous = target.value;
    target.innerHTML =
      '<option value="all">Group (all participants)</option>' +
      group.participants.map((p, i) => `<option value="${i + 1}">${esc(p.name)} only</option>`).join("");
    target.value = [...target.options].some((o) => o.value === previous) ? previous : "all";
    $("#groupHeaderSummary").textContent = group.participants
      .map((p) => p.name + " · " + names[p.agent])
      .join(" / ");
    $("#agentStatus").textContent = group.busy ? "Working" : "Ready";
    $("#agentStatus").classList.toggle("shimmer-text", group.busy);
    $("#groupStop").hidden = !group.busy;
    $("#groupSendBtn").disabled = group.busy || groupImages.pending() || !($('#groupInput').value.trim() || groupImages.selection().length);
    $('#groupBody').setAttribute('aria-busy', String(group.busy));
    $("#groupConnectionStatus").textContent = group.busy
      ? group.progress || "Participants are reading the same evidence"
      : "One turn per invited participant, then a recap.";
    $("#groupConnectionStatus").classList.toggle("shimmer-text", group.busy);
    const source = group.source
      ? `<details class="group-turn-card chat-message-card is-context"><summary>From ` +
        `${esc(group.source.agent)}` +
        ` · ` +
        `${group.source.messages.length}` +
        ` messages</summary>` +
        `${group.source.messages.map((m) => messageCard(m, true)).join("")}` +
        `</details>`
      : "";
    const empty =
      `<div class="discuss-empty group-empty"><strong>What should we discuss?</strong><span>Choose` +
      ` participants, then type a message or choose a discussion starter.</span>` +
      `${participantPicker()}` +
      `<div class="group-preset-cards"><button type="button" class="group-preset-card"` +
      ` data-agent-action="preset" data-preset="second"><strong>Second opinion</strong><small>Evaluate` +
      ` the existing answer and preserve disagreements.</small></button><button type="button"` +
      ` class="group-preset-card" data-agent-action="preset" data-preset="thesis"><strong>Test the` +
      ` thesis</strong><small>Challenge the strongest case for holding this` +
      ` investment.</small></button><button type="button" class="group-preset-card"` +
      ` data-agent-action="preset" data-preset="risk"><strong>Portfolio fit</strong><small>Discuss` +
      ` concentration, account placement and the trade-offs.</small></button></div></div>`;
    patchLog($("#groupBody"),source + (group.messages.length ? group.messages.map((m) => messageCard(m, true)).join("") : empty));
    $("#groupSourceContext").hidden = false;
    $("#groupSourceContext").innerHTML = $("#agentContexts").innerHTML;
    renderGroupModels();
    restoreScroll($("#groupBody"),scroll,$("#groupNewActivity"));
  }
  function busyTab(agent, busy) {
    if (researchThreads?.isOpen) return;
    const tab = $(`[role=tab][data-agent="${agent}"]`);
    if (tab) {
      tab.classList.toggle("is-running", busy);
      tab.title = busy ? "Working in background" : "";
    }
  }
  function draftMarketContext(conversation, caseInfo, groupChat = false) {
    const viewTicker = !caseInfo && state.view === "ticker" ? state.ticker : "";
    const ticker = groupChat
      ? (viewTicker || conversation.ticker || "")
      : (conversation.portfolioWide ? "" : conversation.ticker || viewTicker);
    const chart = !caseInfo && ticker && state.chartContext?.ticker === ticker &&
      (state.chartPinned || (state.view === "ticker" && state.tab === "chart")) ? state.chartContext : null;
    return { ticker, chart };
  }
  function captureChatDraft(turnScope, turnCase, conversation) {
    const images = chatImages.selection();
    const question = $("#chatInput").value.trim() || (images.length ? 'Please review the attached image(s).' : '');
    if (!question || chatImages.pending()) return null;
    const skills = chatSkills.selection();
    const sendAttachments = state.attachments.map((a) => {
      const copy = { ...a };
      delete copy.viaMention;
      delete copy.mentionToken;
      return copy;
    });
    state.attachments = state.attachments.filter((a) => !a.viaMention);
    conversation.attachments = state.attachments;
    const item = {
      id: crypto.randomUUID(),
      text: question,
      skills,
      images: images.map((img) => ({ ...img })),
      attachments: sendAttachments,
      ...draftMarketContext(conversation, turnCase),
      promptCard: conversation.promptCard || "",
      origin: conversation.origin,
    };
    conversation.lastDraft = {text: question, skillMentions: skills, images, attachments: sendAttachments.map(a => ({...a}))};
    conversation.draft = "";
    $("#chatInput").value = "";
    autoSizeChatInput();
    conversation.skillMentions = []; chatSkills.sync();
    conversation.images = []; chatImages.sync();
    return item;
  }
  async function promoteQueuedItem(turnScopeKey, agent, id) {
    const turnScope = scopes.get(turnScopeKey);
    const conversation = turnScope?.chats?.[agent];
    if (!conversation) return;
    conversation.queue = conversation.queue || [];
    const idx = conversation.queue.findIndex((item) => item.id === id);
    if (idx === -1) return;
    const [item] = conversation.queue.splice(idx, 1);
    item.sending = true;
    conversation.queue.unshift(item);
    conversation.promoteNow = true;
    if (scopeKey === turnScopeKey && active === agent) renderChat();
    if (conversation.job) {
      await api("/api/jobs/stop", { id: conversation.job }).catch(() => {});
    }
    if (!conversation.busy) {
      drainChatQueue(turnScopeKey, agent);
    }
  }
  function drainChatQueue(turnScopeKey, agent) {
    const turnScope = scopes.get(turnScopeKey);
    const turnCase = turnScopeKey.startsWith("case:") ? turnScope?.caseInfo : null;
    const conversation = turnScope?.chats?.[agent];
    if (!conversation || conversation.busy || !(conversation.queue || []).length) return;
    const next = conversation.queue.shift();
    delete next.sending;
    conversation.promoteNow = false;
    runChatTurn(turnScopeKey, turnScope, turnCase, agent, conversation, next);
  }
  async function runChatTurn(turnScopeKey, turnScope, turnCase, agent, conversation, item) {
    const history = [...conversation.history];
    const question = item.text;
    const images = item.images || [];
    conversation.history.push({ role: "user", text: question, images });
    conversation.messages.push({ role: "user", text: question, images });
    const sentUser = conversation.messages.at(-1), historyUser = conversation.history.at(-1);
    conversation.followNext = true;
    const reply = { role: "assistant", agent, status: "running", text: "" };
    conversation.messages.push(reply);
    conversation.title ||= (turnCase ? turnCase.title : question.slice(0, 90));
    conversation.busy = true;
    conversation.progress = turnCase ? 'Reading the case and portfolio…' : 'Opening named sources and preparing your request';
    if (scopeKey === turnScopeKey && active === agent) renderChat();
    busyTab(agent, true);
    let finalStatus = "";
    try {
      const job = await api("/api/jobs", {
        kind: "chat",
        agent,
        ...(turnCase ? { case: turnCase.id, web: false } : { web: true }),
        conversation_id: conversation.id,
        title: conversation.title,
        model: conversation.model,
        effort: conversation.effort,
        ticker: item.ticker,
        discussion_origin: item.origin,
        discussion_previous: item.origin ? conversation.lastPath : undefined,
        prompt_card: item.promptCard || "",
        chart: item.chart,
        question,
        skills: item.skills || [],
        images,
        attachments: item.attachments || [],
        history,
      });
      conversation.job = job.id;
      (state.data.jobs = state.data.jobs || []).push(job);
      const result = await pollJob(job.id, (j) => {
        const updating = j.kind === 'brief' && j.requested_in_chat;
        reply.text = j.error || (updating ? j.chat_result?.text || `Updating your ${j.ticker} brief${j.imported_sources?.length?' using '+j.imported_sources.map(s=>s.supplied_name).join(', '):''}.\n\n${j.source_figures?.status==='working'?j.source_figures.message:j.agent_calls?.answer?.status==='completed'?'The draft is ready; finishing its sources and presentation.':'Reading the sources and preparing the updated brief.'}` : j.text || j.drafts.answer || "");
        reply.status = j.status;
        conversation.progress = readableActivity(j.progress.at(-1));
        sentUser.context_paths = j.context_paths || {}; historyUser.context_paths = j.context_paths || {};
        if (scopeKey === turnScopeKey && active === agent) {
          renderChat();
        }
      });
      Object.assign(job, result);
      finalStatus = result.status || "";
      if (result.status === "completed") {
        conversation.lastPath = result.chat_result?.path || result.path;
        conversation.updatedBrief = ''; conversation.updateId = ''; conversation.updateUndone = false;
        if (result.chat_result) {
          conversation.origin = result.chat_result.origin;
          conversation.ticker = result.ticker;
          conversation.updatedBrief = result.chat_result.updated_brief;
          conversation.updateId = result.id;
          conversation.attachments = []; // Already frozen into this saved discussion's original inputs.
          if (scopeKey === turnScopeKey && active === agent) { state.discussionOrigin = conversation.origin; state.attachments = conversation.attachments; }
        }
        conversation.history.push({
          role: "assistant",
          agent,
          text: result.chat_result?.text || result.text,
        });
        if (turnCase) host.onCaseReply?.(turnCase.id);
      }
      await refresh(false);
    } catch (error) {
      reply.text = error.message;
      reply.status = "failed";
      finalStatus = "failed";
    } finally {
      conversation.busy = false;
      conversation.job = "";
      const shouldDrain = (conversation.queue || []).length && (conversation.promoteNow || finalStatus === "completed");
      if (shouldDrain) {
        drainChatQueue(turnScopeKey, agent);
      } else {
        conversation.promoteNow = false;
        if (scopeKey === turnScopeKey) {
          busyTab(agent, false);
          if (active === agent) renderChat();
        }
      }
    }
  }
  async function submitChat(event, { mode = "queue" } = {}) {
    event?.preventDefault();
    const agent = active;
    if (agent === "group") return;
    const turnScopeKey = scopeKey,
      turnScope = scopes.get(turnScopeKey),
      turnCase = turnScopeKey.startsWith("case:") ? turnScope?.caseInfo : null;
    const conversation = turnScope.chats[agent];
    const questionPreview = $("#chatInput").value.trim();
    if (/^\/claim(?:\s|$)/i.test(questionPreview) && !conversation.busy) {
      $("#chatInput").value = "";
      document.dispatchEvent(new CustomEvent("holdview-add-claim", {detail: questionPreview.replace(/^\/claim\s*/i, "")}));
      return;
    }
    const item = captureChatDraft(turnScope, turnCase, conversation);
    if (!item) return;
    hidePopovers();
    if (conversation.busy) {
      conversation.queue = conversation.queue || [];
      conversation.queue.push(item);
      conversation.followNext = true;
      if (mode === "now") {
        await promoteQueuedItem(turnScopeKey, agent, item.id);
      } else {
        renderChat();
      }
      return;
    }
    await runChatTurn(turnScopeKey, turnScope, turnCase, agent, conversation, item);
  }
  function selectedRecipients(question) {
    const selected = $("#groupTargetSelect").value;
    if (selected !== "all") return [Number(selected)];
    const mentioned = [];
    group.participants.forEach((p, i) => {
      const handles = [p.name.replace(/[^\w-]/g, ""), p.agent];
      if (
        handles.some(
          (h) =>
            h &&
            new RegExp(
              "(?:^|\\s)@" + h.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?=$|[\\s.,;:!?])",
              "i",
            ).test(question),
        )
      )
        mentioned.push(i + 1);
    });
    return mentioned.length ? mentioned : group.participants.map((_, i) => i + 1);
  }
  async function submitGroup(event) {
    event.preventDefault();
    const images = groupImages.selection();
    const question = $("#groupInput").value.trim() || (images.length ? 'Please review the attached image(s).' : '');
    if (!question || group.busy || groupImages.pending()) return;
    hidePopovers();
    const turnScopeKey = scopeKey,
      turnScope = scopes.get(turnScopeKey),
      turnCase = turnScopeKey.startsWith("case:") ? turnScope?.caseInfo : null;
    const session = turnScope.group,
      recipients = selectedRecipients(question);
    const history = [...(session.source?.messages || []), ...session.history].slice(-30);
    const skills = groupSkills.selection();
    session.lastDraft = {text: question, skillMentions: skills, images, attachments: state.attachments.map(a => ({...a}))};
    session.messages.push({ role: "user", text: question, images });
    session.history.push({ role: "user", text: question, images });
    session.title ||= (turnCase ? turnCase.title : question.slice(0, 90));
    session.busy = true;
    session.draft = "";
    $("#groupInput").value = "";
    session.skillMentions = []; groupSkills.sync();
    session.images = []; groupImages.sync();
    const replies = recipients.map((seat) => ({
      role: "assistant",
      agent: session.participants[seat - 1].agent,
      name: session.participants[seat - 1].name,
      seat,
      status: "waiting",
      text: "",
    }));
    if (recipients.length > 1)
      replies.push({
        role: "assistant",
        agent: session.participants[0].agent,
        name: "Recap",
        status: "waiting",
        text: "",
      });
    session.messages.push(...replies);
    renderGroup();
    busyTab("group", true);
    try {
      const job = await api("/api/jobs", {
        kind: "group",
        agent: session.participants[0].agent,
        ...(turnCase ? { case: turnCase.id, web: false } : { web: true }),
        conversation_id: session.id,
        title: session.title,
        ...draftMarketContext(session, turnCase, true),
        question,
        skills,
        images,
        participants: session.participants.map((p) => ({ ...p })),
        recipients,
        attachments: state.attachments.map((a) => ({ ...a })),
        history,
      });
      session.job = job.id;
      (state.data.jobs = state.data.jobs || []).push(job);
      const result = await pollJob(job.id, (j) => {
        for (const r of replies) {
          const key = r.seat ? "seat " + r.seat : "recap";
          r.text = j.drafts[key] || "";
          r.status = r.text
            ? j.status === "completed"
              ? "completed"
              : "responding"
            : j.status === "failed"
              ? "failed"
              : "waiting";
        }
        session.progress = j.error || readableActivity(j.progress.at(-1));
        const user=session.messages.findLast(m=>m.role==="user");
        if(user){user.context_paths=j.context_paths || {};session.history.findLast(m=>m.role==="user").context_paths=j.context_paths || {};}
        if (j.error) replies.at(-1).text = j.error;
        if (scopeKey === turnScopeKey && active === "group") {
          renderGroup();
        }
      });
      Object.assign(job, result);
      if (result.status === "completed") {
        session.history.push(...result.turns.map((t) => ({ ...t })));
        for (let i = 0; i < replies.length; i++)
          Object.assign(replies[i], result.turns[i], { status: "completed" });
        if (turnCase) host.onCaseReply?.(turnCase.id);
      }
      await refresh(false);
    } catch (error) {
      replies.at(-1).text = error.message;
      replies.at(-1).status = "failed";
    } finally {
      session.busy = false;
      if (scopeKey === turnScopeKey) {
        busyTab("group", false);
        if (active === "group") renderGroup();
      }
    }
  }
  function forkToGroup() {
    const source = chats[active];
    if (!source || source.busy || !source.history.some((m) => m.role === "assistant")) {
      toast("Finish an agent reply before sending this conversation to Group");
      return;
    }
    if (group.busy) {
      toast("Stop the current Group turn before opening another discussion");
      return;
    }
    setGroupSession({
      ...fresh(),
      participants: [
        {
          name: names[active],
          agent: active,
          model: source.model,
          effort: source.effort,
        },
        {
          name: "Second opinion",
          agent: active === "claude" ? "codex" : "claude",
          model: "",
          effort: "",
        },
      ],
      source: { agent: names[active], messages: source.history.slice(-10) },
    });
    openGroup();
    $("#groupInput").value =
      "Give a second opinion on the answer above. Where do you agree, disagree, or need more evidence?";
    group.draft = $("#groupInput").value;
  }
  function newConversation() {
    merrillCollect?.close();
    if (researchThreads?.isOpen) leaveResearch();
    const session = current();
    if (session.busy) {
      toast("Stop the current turn before starting a new conversation");
      return;
    }
    hidePopovers();
    if (active === "group")
      setGroupSession({
        ...fresh(),
        participants: session.participants.map((p) => ({ ...p })),
        source: null,
      });
    else chats[active] = fresh();
    state.attachments = [];
    renderContexts();
    if (active === "group") {
      $("#groupInput").value = "";
      renderGroup();
    } else {
      $("#chatInput").value = "";
      renderChat();
    }
  }
  async function historyDialog() {
    if (merrillCollect?.isOpen) switchTab(active);
    if (researchThreads?.isOpen) return researchThreads.history();
    const menu = $("#discussHistoryMenu");
    const trigger = panel.querySelector('[data-agent-action="history"]');
    if (!menu) return;
    const opening = menu.hidden;
    hidePopovers();
    if (!opening) return;
    const kind = active === "group" ? "group" : "chat",
      agent = active,
      caseInfo = activeCaseInfo();
    menu.hidden = false;
    trigger?.setAttribute("aria-expanded", "true");
    menu.innerHTML = `
      <div class="discuss-history-head">
        <strong id="discussHistoryTitle">${caseInfo ? "Case thread history" : "Conversation history"}</strong>
        ${caseInfo ? "" : '<button type="button" class="text-button discuss-history-runs" id="researchRunHistory">Research runs</button>'}
      </div>
      <div class="discuss-history-search">
        <input type="search" aria-label="Search conversations" aria-describedby="discussHistoryKeys" placeholder="Search conversations…">
        <span id="discussHistoryKeys" class="sr-only">Use the arrow keys to choose a conversation and Enter to open it.</span>
      </div>
      <div class="agent-history-list" aria-busy="true">
        ${listCardSkeleton({ rows: 2, attrs: 'aria-label="Loading saved conversations"' })}
      </div>
      <span class="sr-only" role="status"></span>`;
    const search = menu.querySelector("input");
    const list = menu.querySelector(".agent-history-list");
    const announcement = menu.querySelector('[role="status"]');
    const isOpen = () => search.isConnected && !menu.hidden;
    const optionSelector = "[data-history-index]";
    const highlight = (option) => {
      list.querySelector(".is-highlighted")?.classList.remove("is-highlighted");
      option?.closest(".agent-history-item").classList.add("is-highlighted");
    };
    menu.querySelector("#researchRunHistory")?.addEventListener("click", () => {
      hidePopovers();
      researchThreads.history();
    });
    menu.onkeydown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        const cancel = list.querySelector("[data-history-cancel]");
        if (cancel) cancel.click();
        else {
          hidePopovers();
          trigger?.focus({ preventScroll: true });
        }
        return;
      }
      if (event.target !== search || event.isComposing) return;
      const options = [...list.querySelectorAll(optionSelector)];
      if (!options.length) return;
      const index = options.indexOf(list.querySelector(".is-highlighted " + optionSelector));
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        const step = event.key === "ArrowDown" ? 1 : -1;
        const next = index < 0 ? (step === 1 ? 0 : options.length - 1) : (index + step + options.length) % options.length;
        const option = options[next];
        highlight(option);
        option.scrollIntoView({ block: "nearest" });
        announcement.textContent = option.querySelector(".discuss-history-title").textContent.trim();
      } else if (event.key === "Enter") {
        event.preventDefault();
        options[Math.max(0, index)].click();
      }
    };
    menu.onclick = (event) => event.stopPropagation();
    search.focus({ preventScroll: true });
    try {
      const result = await api("/api/conversations?kind=" + kind + (caseInfo ? "&case=" + encodeURIComponent(caseInfo.id) : ""));
      if (!isOpen()) return;
      list.removeAttribute("aria-busy");
      let rows = result.conversations.filter((r) => kind === "group" || r.agent === agent)
        .map((record) => ({
          record,
          searchText: [record.title, record.ticker, ...record.messages.map((message) => message.text)].join("\n").toLowerCase(),
        }));
      const renderHistoryRows = (armedIndex = null) => {
        const terms = search.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
        const matches = rows.map((row, index) => ({ ...row, index }))
          .filter(({ searchText }) => terms.every((word) => searchText.includes(word)));
        const scrollTop = list.scrollTop;
        list.innerHTML = matches.map(({ record: r, index }) => `
          <div class="agent-history-item${armedIndex === index ? " is-confirming" : ""}">
            <button type="button" class="agent-history-row" data-history-index="${index}">
              <span class="discuss-history-title">
                ${r.ticker ? `<span class="ticker-pill small">${esc(r.ticker)}</span>` : ""}
                <strong>${esc(r.title)}</strong>
              </span>
              <small>${esc(new Date(r.created).toLocaleString())} · ${esc(kind === "group" ? "Group" : names[r.agent])}</small>
            </button>
            ${armedIndex === index
              ? `<div class="history-delete-confirm"><button type="button" class="history-confirm-btn" data-history-confirm="${index}">Delete</button><button type="button" class="history-cancel-btn" data-history-cancel="${index}">Cancel</button></div>`
              : `<button type="button" class="history-delete-btn" data-history-delete="${index}" aria-label="Delete ${esc(r.title)}" title="Archive conversation">×</button>`}
          </div>`).join("") || `<p class="discuss-history-empty">${terms.length ? "No matching conversations." : "No saved conversations yet."}</p>`;
        list.scrollTop = scrollTop;
        if (terms.length) highlight(list.querySelector(optionSelector));
        announcement.textContent = matches.length
          ? `${matches.length} conversation${matches.length === 1 ? "" : "s"}`
          : list.textContent.trim();
      };
      renderHistoryRows();
      search.oninput = () => {
        renderHistoryRows();
        list.scrollTop = 0;
      };
      menu.onclick = async (event) => {
        event.stopPropagation();
        const delBtn = event.target.closest("[data-history-delete]");
        if (delBtn) {
          renderHistoryRows(Number(delBtn.dataset.historyDelete));
          list.querySelector("[data-history-cancel]")?.focus({ preventScroll: true });
          return;
        }
        const cancelBtn = event.target.closest("[data-history-cancel]");
        if (cancelBtn) {
          renderHistoryRows();
          list.querySelector(`[data-history-delete="${cancelBtn.dataset.historyCancel}"]`)?.focus({ preventScroll: true });
          return;
        }
        const confirmBtn = event.target.closest("[data-history-confirm]");
        if (confirmBtn) {
          const idx = Number(confirmBtn.dataset.historyConfirm);
          const r = rows[idx]?.record;
          if (!r) return;
          confirmBtn.disabled = true;
          try {
            await api("/api/conversations/delete", {
              id: r.id,
              kind,
              ...(caseInfo ? { case: caseInfo.id } : {}),
            });
            rows = rows.filter(({ record }) => record !== r);
            if (kind === "group" && group.id === r.id) {
              setGroupSession({ ...makeGroup() });
              renderGroup();
            } else if (kind === "chat" && chats[agent]?.id === r.id) {
              chats[agent] = fresh(chats[agent].model, chats[agent].effort);
              renderChat();
            }
            if (isOpen()) {
              renderHistoryRows();
              search.focus({ preventScroll: true });
            }
            toast("Conversation moved to archive");
          } catch (error) {
            confirmBtn.disabled = false;
            toast(error.message);
          }
          return;
        }
        const b = event.target.closest(optionSelector);
        if (!b) return;
        const r = rows[Number(b.dataset.historyIndex)].record;
        if (current().busy) {
          toast("Stop the current turn before opening a saved conversation");
          return;
        }
        const restored = {
          ...fresh(r.model, r.effort),
          id: r.id,
          title: r.title, origin: r.discussion_origin, ticker: r.ticker, lastPath: r.path, attachments: r.attachments || [], updatedBrief: r.updated_brief || '', updateId: r.update_id || '',
          history: r.messages.map((m) => ({ ...m })),
          messages: r.messages.map((m) => ({ ...m, status: "completed" })),
        };
        if (kind === "group") {
          setGroupSession({
            ...restored,
            participants: r.participants.length ? r.participants : group.participants,
            source: null,
          });
          group.participants = group.participants.map((p) =>
            typeof p === "string" ? { agent: p, name: names[p], model: "", effort: "" } : p,
          );
        } else chats[agent] = restored;
        hidePopovers();
        switchTab(agent);
        $(kind === "group" ? "#groupInput" : "#chatInput").focus();
      };
    } catch (error) {
      if (isOpen()) {
        list.removeAttribute("aria-busy");
        list.innerHTML = `<p class="discuss-history-empty" role="alert">${esc(error.message)}</p>`;
      }
    }
  }
  function renderContextPicker() {
    const q = (mentionRange ? $("#chatInput").value.slice(mentionRange.start + 1, $("#chatInput").selectionStart) : $("#contextSearch").value).toLowerCase();
    $("#discussContextOptions").innerHTML =
      (state.data?.files || [])
        .filter(
          (f) =>
            ["md", "txt", "pdf", "csv"].includes(f.type) &&
            !f.path.includes("evidence-") &&
            (f.path+" "+(f.title || "")).toLowerCase().includes(q),
        )
        .slice(0, 60)
        .map(
          (f, index) =>
            `<button type="button" class="discuss-context-option" data-agent-context="` +
            `${esc(f.path)}` +
            `" id="contextOption${index}" role="option" aria-selected="${index === 0}"><span class="discuss-context-option-icon">` +
            `${f.type === "pdf" ? "▣" : "▤"}` +
            `</span><span class="discuss-context-option-path">` +
            `${esc(f.title || f.name)}<small>${esc(f.date || "Date not recorded")} · ${sizeText(f.size)}</small>` +
            `</span></button>`,
        )
        .join("") || '<p class="discuss-context-empty">No matching files</p>';
  }
  let mentionRange = null;
  function renderMentionChips() {
    const text = $("#chatInput")?.value || "";
    const items = (state.attachments || [])
      .map((a, i) => ({ a, i }))
      .filter(({ a }) => a.viaMention && (!a.mentionToken || text.includes(a.mentionToken)));
    if (items.length !== (state.attachments || []).filter((a) => a.viaMention).length) {
      state.attachments = (state.attachments || []).filter((a) => !a.viaMention || !a.mentionToken || text.includes(a.mentionToken));
      if (active !== "group") chats[active].attachments = state.attachments;
    }
    $("#chatInput").mentionEditor?.setMentions("files", items.map(({a}) => ({
      token: a.mentionToken || '@' + (a.label || a.path.split('/').pop()), kind: "file", path: a.path,
    })));
  }
  function toggleContext(fromMention = null) {
    const picker = $("#discussContextPicker"),
      opening = picker.hidden || Boolean(fromMention);
    hidePopovers();
    if (!opening) { mentionRange = null; return; }
    mentionRange = fromMention;
    picker.hidden = false;
    $("#contextSearch").value = "";
    $("#contextSearch").hidden = Boolean(fromMention);
    renderContextPicker();
    if (!fromMention) $("#contextSearch").focus();
  }
  function readableActivity(value="") {
    if(/webSearch|web_search/i.test(value))return "Searching public sources";
    if(/webFetch|web_fetch/i.test(value))return "Reading a public source";
    return value.replace(/^(answer|seat \d+|recap):\s*/,"") || "Reading the supplied evidence";
  }
  function promptContextData(caseInfo = activeCaseInfo()) {
    const conversation = current();
    return {
      ...draftMarketContext(conversation, caseInfo, active === "group"),
      case: caseInfo?.id,
      discussion_origin: conversation.origin,
      discussion_previous: conversation.origin ? conversation.lastPath : undefined,
      agent: active,
      model: conversation.model,
      attachments: state.attachments,
    };
  }
  function promptContext() {
    const trigger = expandedContextTrigger();
    hidePopovers();
    trigger?.focus({ preventScroll: true });
    return inspectContext(promptContextData());
  }
  function contextSources(label, sources, empty = "") {
    return `<h3>${label}</h3>` + (sources.length ? `<ul>${sources.map((source) =>
      `<li>${esc(source.name)}${source.page || source.selection ? ` <small>${source.page ? `· p. ${esc(source.page)}` : ""}${source.selection ? " · passage" : ""}</small>` : ""}</li>`,
    ).join("")}</ul>` : `<p>${empty}</p>`);
  }
  async function togglePromptContext(trigger) {
    const opening = contextPreview.hidden;
    hidePopovers();
    if (!opening) return;
    const caseInfo = activeCaseInfo();
    const data = promptContextData(caseInfo);
    const scopeLabel = caseInfo ? "Case" : data.ticker ? "Ticker" : "Scope";
    const scopeName = caseInfo ? [caseInfo.number, caseInfo.title].filter(Boolean).join(" · ") : data.ticker || "Portfolio";
    const scope = `<dt>${scopeLabel}</dt><dd>${esc(scopeName)}</dd>`;
    const extraSources = (active === "group" ? groupImages : chatImages).selection();
    if (data.chart) extraSources.push({ name: `${data.chart.ticker} chart · ${data.chart.interval}` });

    const body = $("#discussPromptContextBody");
    const request = ++contextPreviewRequest;
    trigger.closest(".discuss-composer-area,.group-composer").append(contextPreview);
    body.innerHTML = `<dl>${scope}</dl>${listCardSkeleton({ rows: 2, attrs: 'aria-label="Loading context preview"' })}`;
    body.setAttribute("aria-busy", "true");
    contextPreview.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    contextPreview.querySelector("button").focus({ preventScroll: true });

    try {
      const preview = await api("/api/discussion/context", { ...data, preview: true });
      if (contextPreview.hidden || request !== contextPreviewRequest) return;
      const dates = preview.positions_dates;
      const date = dates.length > 1 ? `${dates[0]} – ${dates.at(-1)}` : dates[0] || "Not recorded";
      body.innerHTML = `<dl>${scope}<dt>Positions as of</dt><dd>${esc(date)}</dd></dl>` +
        contextSources("Attached sources", [...preview.attached_sources, ...extraSources], "No sources attached.") +
        (preview.original_sources.length ? contextSources("From saved research", preview.original_sources) : "");
    } catch (error) {
      if (contextPreview.hidden || request !== contextPreviewRequest) return;
      const attachments = data.attachments.map((item) => ({ ...item, name: item.label || item.path?.split("/").pop() }));
      body.innerHTML = `<dl>${scope}<dt>Positions as of</dt><dd>Unavailable</dd></dl>` +
        contextSources("Attached sources", [...attachments, ...extraSources], "No sources attached.") +
        `<p role="status">${esc(error.message)}</p>`;
    } finally {
      if (request === contextPreviewRequest) body.removeAttribute("aria-busy");
    }
  }
  document.addEventListener('selectionchange',()=>{
    if(!getSelection()?.isCollapsed)return;
    const log=active==='group'?$("#groupBody"):$("#chatLog");
    if(log._deferred){log._deferred=false;active==='group'?renderGroup():renderChat();}
  });
  wireScroll($("#chatLog"),$("#chatNewActivity"));
  wireScroll($("#groupBody"),$("#groupNewActivity"));
  const keptByMessage = new Map();
  const selectedQuotes = new WeakMap();
  function selectedReplyText(details) {
    const body = details.closest(".chat-message-card")?.querySelector(".markdown");
    const selection = window.getSelection();
    if (!selection || selection.isCollapsed || !body?.contains(selection.anchorNode) ||
        !body.contains(selection.focusNode)) return "";
    return selection.toString().trim();
  }
  panel.addEventListener("pointerdown", (event) => {
    const summary = event.target.closest(".keep-finding-picker:not([open]) > summary");
    if (event.button !== 0 || !summary) return;
    const details = summary.parentElement;
    // The browser clears the page selection when the summary receives focus.
    selectedQuotes.set(details, selectedReplyText(details));
  });
  panel.addEventListener("toggle", (event) => {
    const details = event.target;
    if (!details?.classList?.contains("keep-finding-picker") || !details.open) return;
    const selectedText = selectedQuotes.get(details) || selectedReplyText(details);
    selectedQuotes.delete(details);
    const quoteInput = details.querySelector('textarea[name="quote"]');
    const titleInput = details.querySelector('input[name="title"]');
    if (selectedText && quoteInput) quoteInput.value = selectedText;
    if (titleInput && !titleInput.value.trim()) {
      const first = (quoteInput?.value || "").split("\n").map((l) => l.replace(/^#+\s*|^\*\s*|^-\s*|^\d+\.\s*/, "").trim()).find(Boolean) || "";
      titleInput.value = first.slice(0, 90);
    }
  }, true);
  panel.addEventListener("submit", async (event) => {
    const form = event.target.closest("[data-keep-form]");
    if (!form) return;
    event.preventDefault();
    const details = form.closest(".keep-finding-picker");
    const statusEl = form.querySelector(".keep-finding-status");
    const mode = event.submitter?.dataset?.keepMode || "finding";
    const key = `${details.dataset.keepSource}:${details.dataset.keepMessage}`;
    const title = form.elements.title.value.trim();
    const priority = form.elements.priority.value;
    const quote = form.elements.quote.value.trim();
    if (!title || !quote) return;
    const buttons = [...form.querySelectorAll("button[type=submit]")];
    buttons.forEach((b) => (b.disabled = true));
    if (statusEl) statusEl.textContent = mode === "case" ? "Saving finding and opening case…" : "Saving as finding…";
    try {
      const existing = keptByMessage.get(key);
      if (mode === "case" && existing && existing.quote === quote) {
        const created = await api("/api/cases/create", { finding: existing.id, title });
        await host.onFindingsChanged?.();
        if (statusEl) statusEl.textContent = "Case opened.";
        toast("Opened case from saved suggestion");
        details.open = false;
        if (host.openCase) await host.openCase(created.id);
        return;
      }
      const res = await api("/api/findings/add", {
        title,
        priority,
        quote,
        source: details.dataset.keepSource,
        message: Number(details.dataset.keepMessage),
        create_case: mode === "case",
      });
      if (res.finding?.id) keptByMessage.set(key, { id: res.finding.id, quote });
      await host.onFindingsChanged?.(res);
      if (mode === "case" && res.case?.id) {
        if (statusEl) statusEl.textContent = "Saved and opened case.";
        toast("Saved Agent suggestion and opened case");
        details.open = false;
        if (host.openCase) await host.openCase(res.case.id);
      } else {
        if (statusEl) statusEl.textContent = "Saved to Findings as Agent suggestion.";
        toast("Saved as Agent suggestion");
        details.open = false;
      }
    } catch (error) {
      if (statusEl) statusEl.textContent = error.message;
      toast(error.message);
    } finally {
      buttons.forEach((b) => (b.disabled = false));
    }
  });
  panel.addEventListener("click", (event) => {
    const t = event.target.closest("button");
    if (!t) return;
    if (t.dataset.queueAction && active !== "group") {
      const id = t.dataset.queueId;
      const conversation = chats[active];
      const queue = conversation?.queue || [];
      const idx = queue.findIndex((item) => item.id === id);
      if (idx === -1) return;
      if (t.dataset.queueAction === "send-now") {
        promoteQueuedItem(scopeKey, active, id);
      } else if (t.dataset.queueAction === "remove") {
        queue.splice(idx, 1);
        renderChat();
        toast("Removed from queue");
      } else if (t.dataset.queueAction === "edit") {
        const [item] = queue.splice(idx, 1);
        const existing = $("#chatInput").value.trim();
        const restored = existing ? `${item.text}\n\n${existing}` : item.text;
        conversation.draft = restored;
        conversation.skillMentions = [...(conversation.skillMentions || []), ...(item.skills || [])];
        conversation.images = [...(item.images || []).map((img) => ({ ...img })), ...(conversation.images || [])];
        if (item.attachments?.length) {
          const seen = new Set(state.attachments.map((a) => `${a.path}:${a.page || ""}`));
          for (const a of item.attachments) {
            const key = `${a.path}:${a.page || ""}`;
            if (!seen.has(key)) { state.attachments.push({ ...a }); seen.add(key); }
          }
          conversation.attachments = state.attachments;
        }
        $("#chatInput").value = restored;
        chatSkills.sync();
        chatImages.sync();
        renderContexts();
        autoSizeChatInput();
        renderChat();
        $("#chatInput").focus({ preventScroll: true });
      }
      return;
    }
    if (t.dataset.caseStarter && active !== "group") {
      const picked = t.dataset.caseStarter;
      chats[active].promptCard = picked;
      if (picked === "portfolio_review" || picked === "tax_review") {
        const prompt = chatPrompts.find((p) => p.id === picked)?.question || "";
        chats[active].ticker = "";
        chats[active].portfolioWide = true;
        chats[active].draft = prompt;
        $("#chatInput").value = prompt;
        autoSizeChatInput();
        renderChat();
        $("#chatInput").focus({ preventScroll: true });
        return;
      }
      const prompt = "Walk me through the options for this case, the tax tradeoffs, and help me reach a plan or conclusion.";
      chats[active].draft = prompt;
      $("#chatInput").value = prompt;
      autoSizeChatInput();
      renderChat();
      $("#chatInput").focus({ preventScroll: true });
      return;
    }
    if(t.dataset.chatPrompt){
      const prompt=chatPrompts.find(p=>p.id===t.dataset.chatPrompt);if(!prompt || active==="group")return;
      const owner=active,conversation=chats[owner],previous=$("#chatInput").value,previousCard=conversation.promptCard;
      conversation.promptCard=prompt.id;conversation.draft=prompt.question;
      if(prompt.portfolioWide){conversation.ticker="";conversation.portfolioWide=true;}
      $("#chatInput").value=prompt.question;autoSizeChatInput();renderChat();$("#chatInput").focus({preventScroll:true});
      toast("Question loaded · edit it, then Send",()=>{
        if(chats[owner]!==conversation || conversation.busy)return;
        conversation.draft=previous;conversation.promptCard=previousCard;
        if(active===owner){$("#chatInput").value=previous;autoSizeChatInput();renderChat();}
      });
      return;
    }
    if(t.dataset.turnContext){inspectContext({context_path:t.dataset.turnContext}).catch(e=>toast(e.message));return;}
    if (t.dataset.agent) {
      event.preventDefault();
      event.stopPropagation();
      switchTab(t.dataset.agent);
      return;
    }
    if (t.dataset.agentContext) {
      event.preventDefault();
      event.stopPropagation();
      const path = t.dataset.agentContext;
      const f = state.data.research.find((d) => d.path === path);
      const label = path.split("/").pop();
      const viaMention = mentionRange !== null;
      const range = mentionRange;
      mentionRange = null;
      if (viaMention) {
        const input = $("#chatInput");
        const token = `@${label}`;
        const before = input.value.slice(0, range.start);
        const inserted = token + " ";
        input.setRangeText(inserted, range.start, Math.max(range.start + 1, input.selectionStart), "end");
        const caret = before.length + inserted.length;
        input.focus();
        input.setSelectionRange(caret, caret);
        if (active !== "group") chats[active].draft = input.value;
        if (!state.attachments.some((a) => a.path === path && !a.page)) {
          state.attachments.push({ path, label, viaMention: true, mentionToken: token, ...(f ? { hash: f.hash } : {}) });
        }
      } else if (!state.attachments.some((a) => a.path === path && !a.page)) {
        state.attachments.push({ path, ...(f ? { hash: f.hash } : {}) });
      }
      hidePopovers();
      renderContexts();
      renderMentionChips();
      updateContextLabel();
      return;
    }
    if(t.dataset.agentAction === "inspect-context"){promptContext().catch(e=>toast(e.message));return;}
    if (t.dataset.agentAction === undefined) return;
    event.preventDefault();
    event.stopPropagation();
    const action = t.dataset.agentAction;
    if (action === "new") newConversation();
    else if (action === "history") historyDialog();
    else if (action === "model") openModelPicker();
    else if (action === "group-model") openModelPicker(Number(t.dataset.seat));
    else if (action === "context") toggleContext();
    else if (action === "prompt-context") togglePromptContext(t);
    else if (action === "open-context-inspector") promptContext();
    else if (action === "group-context") {
      modal(
        "Group evidence",
        `<p class="help">The Group receives your policy, snapshot, journal and these explicit` +
          ` sources.</p>` +
          `${
            state.attachments
              .map((a) => "<p>" + esc(a.path) + (a.page ? " p." + a.page : "") + "</p>")
              .join("") ||
            "<p>No extra files attached. Attach a PDF/page/passage from the reader, or add a file below.</p>"
          }` +
          `<div class="file-list">` +
          `${(state.data?.files || [])
            .filter((f) => ["md", "txt", "pdf"].includes(f.type) && !f.path.includes("evidence-"))
            .slice(0, 30)
            .map(
              (f) =>
                `<button type="button" class="file-card" data-group-attach="${esc(f.path)}">${esc(f.path)}</button>`,
            )
            .join("")}` +
          `</div>`,
      );
      $("#modalBody").onclick = (e) => {
        const b = e.target.closest("[data-group-attach]");
        if (!b) return;
        const path = b.dataset.groupAttach;
        const report = state.data.research.find((d) => d.path === path);
        if (!state.attachments.some((a) => a.path === path && !a.page))
          state.attachments.push({
            path,
            ...(report ? { hash: report.hash } : {}),
          });
        renderContexts();
        renderGroup();
        $("#modal").close();
      };
    } else if (action === "send-menu") {
      const menu = $("#discussSendMenu"),
        opening = menu.hidden;
      hidePopovers();
      menu.hidden = !opening;
      t.setAttribute("aria-expanded", String(opening));
      menu.querySelector("button").disabled =
        chats[active].busy || !chats[active].history.some((m) => m.role === "assistant");
    } else if (action === "fork") {
      hidePopovers();
      forkToGroup();
    } else if (action === "send-now") {
      submitChat(null, { mode: "now" });
    } else if (action === "stop") {
      const job = current().job;
      if (job) api("/api/jobs/stop", { id: job }).catch((e) => toast(e.message));
    } else if (action === "participants") {
      if (group.busy) {
        toast("Wait for the current turn before changing participants");
        return;
      }
      modal("Group participants", participantPicker());
      wireParticipantPicker($("#modalBody"));
    } else if (action === "preset") {
      const prompts = {
        second:
          "Give a second opinion on the evidence and current thesis. Preserve meaningful disagreements.",
        thesis:
          "What is the strongest evidence against holding this investment, and what would invalidate the thesis?",
        risk: "Does this investment fit my portfolio policy, account placement and concentration limits?",
      };
      $("#groupInput").value = prompts[t.dataset.preset];
      group.draft = $("#groupInput").value;
      $("#groupInput").focus();
    }
  });
  function wireParticipantPicker(container) {
    container.onchange = (event) => {
      const t = event.target;
      if (t.dataset.profileAgent !== undefined) {
        const p = group.participants[Number(t.dataset.profileAgent)];
        p.agent = t.value;
        p.model = "";
        p.effort = "";
      } else if (t.dataset.profileName !== undefined) {
        group.participants[Number(t.dataset.profileName)].name = t.value.trim() || "Participant";
      } else if (t.id === "groupCount") {
        const n = Number(t.value);
        if (n === 3 && group.participants.length === 2)
          group.participants.push({
            name: "Risk",
            agent: "agy",
            model: "",
            effort: "",
          });
        if (n === 2) group.participants = group.participants.slice(0, 2);
        if (container === $("#modalBody")) {
          container.innerHTML = participantPicker();
          wireParticipantPicker(container);
        }
      }
      renderGroup();
    };
  }
  wireParticipantPicker($("#groupBody"));
  $("#chatForm").onsubmit = submitChat;
  $("#groupForm").onsubmit = submitGroup;
  for (const id of ["chatInput", "groupInput"]) {
    const updateSend = () => {
      if (id === 'groupInput') {
        const pictures = groupImages;
        $('#groupSendBtn').disabled = Boolean(group?.busy) || pictures.pending() || !($('#' + id).value.trim() || pictures.selection().length);
      } else {
        updateChatSendControls();
      }
    };
    $('#' + id).addEventListener('input', updateSend);
    $('#' + id).addEventListener('change', updateSend);
  }
  for (const id of ["chatInput", "groupInput"])
    $("#" + id).mentionEditor.onKeyDown((e) => {
      if ((id === "chatInput" ? chatSkills : groupSkills).keydown(e)) return;
      if (id === "chatInput" && mentionRange && !$("#discussContextPicker").hidden) {
        const options = [...$("#discussContextOptions").querySelectorAll('[role="option"]')];
        const selected = Math.max(0, options.findIndex(b => b.getAttribute('aria-selected') === 'true'));
        if (['ArrowUp', 'ArrowDown'].includes(e.key)) {
          e.preventDefault();
          const next = (selected + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
          options.forEach((b, i) => b.setAttribute('aria-selected', String(i === next)));
          options[next]?.scrollIntoView({block:'nearest'}); return;
        }
        if (e.key === 'Enter' || e.key === 'Tab' && !e.shiftKey) {
          e.preventDefault(); options[selected]?.click(); return;
        }
        if (e.key === 'Escape') {e.preventDefault();e.stopPropagation();hidePopovers();mentionRange=null;return;}
      }
      const session = id === 'groupInput' ? group : chats[active];
      if (e.key === 'ArrowUp' && !$('#' + id).value && !session?.busy) {
        const draft = session?.lastDraft || {text: session?.history.findLast(m => m.role === 'user')?.text};
        if (draft.text) {
          e.preventDefault();
          session.skillMentions = draft.skillMentions || [];
          session.images = (draft.images || []).map(image => ({...image}));
          if (draft.attachments) state.attachments = draft.attachments.map(a => ({...a}));
          $('#' + id).value = draft.text;
          (id === 'groupInput' ? groupSkills : chatSkills).sync();
          (id === 'groupInput' ? groupImages : chatImages).sync();
          if (id === 'chatInput') {renderContexts(); autoSizeChatInput();}
          return;
        }
      }
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        if (id === "chatInput") submitChat(null, { mode: (e.metaKey || e.ctrlKey) && session?.busy ? "now" : "queue" });
        else $("#groupForm").requestSubmit();
      } else if (e.key === "@" && id === "chatInput") {
        const input = $('#' + id);
        const caret = input.selectionStart ?? input.value.length;
        setTimeout(() => {
          toggleContext({ start: caret, end: caret + 1 });
        }, 0);
      }
    });
  const chatPane = $("#agentChatPane");
  const chatInput = $("#chatInput");
  const chatEditor = chatInput.mentionEditor?.view.dom || chatInput;
  const chatResizer = $("#chatInputResizer");
  const minComposerHeight = parseFloat(getComputedStyle(chatEditor).minHeight);
  let manualComposerHeight = null;
  function autoSizeChatInput() {
    if (!chatPane.clientHeight) return;
    const log = $("#chatLog");
    const following = log.scrollHeight - log.scrollTop - log.clientHeight <= 8;
    const maxManual = Math.max(minComposerHeight, Math.min(Math.round(chatPane.clientHeight * 0.55), 560));
    const maxAuto = Math.max(minComposerHeight, Math.min(Math.round(chatPane.clientHeight * 0.4), 360));
    const maxHeight = manualComposerHeight === null ? maxAuto : maxManual;
    chatEditor.style.maxHeight = maxHeight + "px";
    if (manualComposerHeight === null) chatEditor.style.height = "auto";
    const height = Math.max(minComposerHeight, Math.min(manualComposerHeight ?? chatEditor.scrollHeight, maxHeight));
    chatEditor.style.height = height + "px";
    chatResizer.setAttribute("aria-valuemin", minComposerHeight);
    chatResizer.setAttribute("aria-valuemax", maxManual);
    chatResizer.setAttribute("aria-valuenow", height);
    if (following) log.scrollTop = log.scrollHeight;
  }
  let composerDrag;
  chatResizer.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || !event.isPrimary) return;
    event.preventDefault();
    const height = chatEditor.offsetHeight;
    composerDrag = { y: event.clientY, height, scale: chatEditor.getBoundingClientRect().height / height };
    chatResizer.setPointerCapture(event.pointerId);
    chatResizer.classList.add("is-dragging");
  });
  chatResizer.addEventListener("pointermove", (event) => {
    if (!composerDrag || !event.isPrimary) return;
    manualComposerHeight = Math.round(composerDrag.height + (composerDrag.y - event.clientY) / composerDrag.scale);
    autoSizeChatInput();
  });
  chatResizer.addEventListener("lostpointercapture", () => {
    composerDrag = null;
    chatResizer.classList.remove("is-dragging");
    if (manualComposerHeight !== null) manualComposerHeight = chatEditor.offsetHeight;
  });
  chatResizer.addEventListener("dblclick", () => {
    manualComposerHeight = null;
    autoSizeChatInput();
  });
  chatResizer.addEventListener("keydown", (event) => {
    if (event.key === "ArrowUp") manualComposerHeight = chatEditor.offsetHeight + 12;
    else if (event.key === "ArrowDown") manualComposerHeight = chatEditor.offsetHeight - 12;
    else if (event.key === "Enter") manualComposerHeight = null;
    else return;
    event.preventDefault();
    autoSizeChatInput();
    if (manualComposerHeight !== null) manualComposerHeight = chatEditor.offsetHeight;
  });
  new ResizeObserver(autoSizeChatInput).observe(chatPane);
  chatInput.addEventListener("change", autoSizeChatInput);
  $("#chatInput").addEventListener("input", () => {
    renderMentionChips(); autoSizeChatInput();
    if (mentionRange && !$("#discussContextPicker").hidden) {
      const input = $("#chatInput");
      if (input.value[mentionRange.start] !== '@' || input.selectionStart <= mentionRange.start) {
        hidePopovers(); mentionRange = null;
      } else {mentionRange.end = input.selectionStart; renderContextPicker();}
    }
  });
  $("#chatInput").addEventListener("paste", () => queueMicrotask(autoSizeChatInput));
  $("#contextSearch").oninput = renderContextPicker;
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const trigger = expandedContextTrigger();
    hidePopovers();
    if (trigger) {
      e.preventDefault();
      trigger.focus({ preventScroll: true });
    }
  });
  document.addEventListener("click", (e) => {
    if (!contextPreview.hidden && !e.target.closest(".discuss-prompt-context,[data-agent-action='prompt-context']")) {
      closePromptContext();
    }
  }, true);
  document.addEventListener("click", (e) => {
    if (
      !e.target.closest(
        ".discuss-model-wrap,.group-model-control,.discuss-context-menu,.discuss-context-button,.discuss-send-actions,.discuss-history-wrap,.discuss-prompt-context,.chat-skill-anchor,.chat-skill-controls,.chat-skill-chips",
      )
    )
      hidePopovers();
  });
  function leaveResearch() {
    researchThreads.close();
    $("#chatInput").value = chats[active]?.draft || "";
    $("#groupInput").value = group.draft;
    if (active !== "group") state.attachments = chats[active].attachments || [];
    switchTab(active);
    for (const agent of Object.keys(names)) busyTab(agent, chats[agent].busy);
    busyTab("group", group.busy);
  }
  researchThreads = setupResearchThreads({
    ...host, selectTab:switchTab, leave:leaveResearch, onComplete:host.onResearchComplete,
    beforeOpen() {
      merrillCollect?.close();
      if (researchThreads.isOpen) return;
      if (active === "group") group.draft = $("#groupInput").value;
      else {chats[active].draft = $("#chatInput").value;chats[active].attachments=state.attachments;}
      hidePopovers();
    },
  });
  merrillCollect = setupMerrillCollect({
    ...host,
    beforeCollectionOpen() {
      if (researchThreads.isOpen) leaveResearch();
      switchTab("codex");
    },
    afterCollectionClose() {switchTab("codex");},
  });
  function saveActiveDraft() {
    if (researchThreads?.isOpen || merrillCollect?.isOpen) return;
    if (active === "group") group.draft = $("#groupInput").value;
    else {
      chats[active].draft = $("#chatInput").value;
      chats[active].attachments = state.attachments;
    }
  }
  function updateScopeSwitch() {
    const switcher = $("#caseThreadSwitch"),
      inCase = scopeKey.startsWith("case:");
    panel.dataset.threadScope = inCase ? "case" : "global";
    if (!switcher) return;
    switcher.hidden = !activeCase;
    switcher.querySelectorAll("[data-thread-scope]").forEach((btn) => {
      const on = btn.dataset.threadScope === (inCase ? "case" : "global");
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    });
  }
  function applyScope(nextKey) {
    if (scopeKey === nextKey) {
      updateScopeSwitch();
      return;
    }
    saveActiveDraft();
    hidePopovers();
    scopeKey = nextKey;
    const s = scopes.get(nextKey);
    chats = s.chats;
    group = s.group;
    state.attachments = active === "group" ? [] : chats[active].attachments || [];
    state.discussionOrigin = active === "group" ? null : chats[active].origin;
    updateScopeSwitch();
    if (!researchThreads?.isOpen && !merrillCollect?.isOpen) {
      $("#chatInput").value = chats[active === "group" ? "codex" : active]?.draft || "";
      autoSizeChatInput();
      $("#groupInput").value = group.draft || "";
      chatSkills.sync(); groupSkills.sync(); chatImages.sync(); groupImages.sync();
      renderContexts();
      if (active === "group") renderGroup();
      else renderChat();
      for (const agent of Object.keys(names)) busyTab(agent, chats[agent].busy);
      busyTab("group", group.busy);
    }
  }
  function applyRestoredRows(targetScope, kind, records) {
    if (kind === "group") {
      const r = records[0];
      if (!r || targetScope.group.messages.length || targetScope.group.busy) return;
      targetScope.group = {
        ...fresh(r.model, r.effort),
        id: r.id,
        title: r.title,
        lastPath: r.path,
        attachments: r.attachments || [],
        history: r.messages.map((m) => ({ ...m })),
        messages: r.messages.map((m) => ({ ...m, status: "completed" })),
        participants: r.participants?.length
          ? r.participants.map((p) => (typeof p === "string" ? { agent: p, name: names[p], model: "", effort: "" } : p))
          : targetScope.group.participants,
        source: null,
      };
      if (scopes.get(scopeKey) === targetScope) group = targetScope.group;
      return;
    }
    for (const a of Object.keys(names)) {
      const r = records.find((x) => x.agent === a);
      if (r && !targetScope.chats[a].messages.length && !targetScope.chats[a].busy) {
        targetScope.chats[a] = {
          ...fresh(r.model, r.effort),
          id: r.id,
          title: r.title,
          origin: r.discussion_origin,
          ticker: r.ticker,
          lastPath: r.path,
          attachments: r.attachments || [],
          updatedBrief: r.updated_brief || "",
          updateId: r.update_id || "",
          history: r.messages.map((m) => ({ ...m })),
          messages: r.messages.map((m) => ({ ...m, status: "completed" })),
        };
      }
    }
  }
  async function loadCaseScope(caseInfo) {
    const key = "case:" + caseInfo.id,
      targetScope = scopes.get(key);
    if (!targetScope || targetScope.restored) return;
    targetScope.restored = true;
    try {
      const [chatData, groupData] = await Promise.all([
        api("/api/conversations?kind=chat&case=" + encodeURIComponent(caseInfo.id)),
        api("/api/conversations?kind=group&case=" + encodeURIComponent(caseInfo.id)),
      ]);
      applyRestoredRows(targetScope, "chat", chatData.conversations || []);
      applyRestoredRows(targetScope, "group", groupData.conversations || []);
      if (scopeKey === key && !researchThreads?.isOpen && !merrillCollect?.isOpen) {
        if (active === "group") renderGroup();
        else renderChat();
      }
    } catch {
      targetScope.restored = false;
    }
  }
  function setThreadScope(mode) {
    if (mode === "case" && activeCase) applyScope("case:" + activeCase.id);
    else applyScope("global");
  }
  function setCase(caseInfo) {
    if (!caseInfo) {
      activeCase = null;
      applyScope("global");
      return;
    }
    const isNew = activeCase?.id !== caseInfo.id;
    activeCase = caseInfo;
    const key = "case:" + caseInfo.id;
    if (!scopes.has(key)) scopes.set(key, makeScope(caseInfo));
    else scopes.get(key).caseInfo = caseInfo;
    if (isNew) {
      if (researchThreads?.isOpen) leaveResearch();
      merrillCollect?.close();
      applyScope(key);
      $("#appShell").classList.remove("dock-closed");
      loadCaseScope(caseInfo);
    } else {
      updateScopeSwitch();
      updateContextLabel();
      const banner = scopeKey === key && panel.querySelector(".case-chat-banner strong");
      if (banner) banner.textContent = caseInfo.number ? `${caseInfo.number} · ${caseInfo.title}` : caseInfo.title;
    }
  }
  $("#caseThreadSwitch")?.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-thread-scope]");
    if (!btn) return;
    setThreadScope(btn.dataset.threadScope);
  });
  panel.querySelector('[role="tablist"]').addEventListener("keydown", event => {
    if (!["ArrowLeft","ArrowRight","Home","End"].includes(event.key)) return;
    const tabs = [...Object.keys(names),"group"], index = tabs.indexOf(active);
    const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs.at(-1) : tabs[(index + (event.key === "ArrowRight" ? 1 : 3)) % tabs.length];
    event.preventDefault(); switchTab(next); panel.querySelector('[data-agent="' + next + '"]').focus();
  });
  switchTab("codex");
  return {
    openGroup,
    inspectContext,
    collectMerrill(ticker = "") {merrillCollect.choose({ticker});},
    openMerrill() {return merrillCollect.open();},
    stopMerrill() {return merrillCollect.open().then(() => merrillCollect.stop());},
    openResearch(job) {
      researchThreads.open(job);
    },
    async discuss({origin,agent="codex",model="",effort="",ticker="",question="",start=false}) {
      if (researchThreads.isOpen) leaveResearch();
      if(chats[agent]?.busy){toast("Finish or stop this agent’s current reply first");return;}
      switchTab(agent);chats[agent]={...fresh(model,effort),origin,ticker};
      state.attachments=[];chats[agent].attachments=state.attachments;
      $("#appShell").classList.remove("dock-closed");renderContexts();renderChat();
      $("#chatInput").value=question;chats[agent].draft=question;
      if(start)await submitChat({preventDefault(){}});
      else $("#chatInput").focus({preventScroll:true});
    },
    debate(question) {
      if (researchThreads.isOpen) leaveResearch();
      if (group.busy) {
        toast("Finish the current Group turn first");
        return;
      }
      setGroupSession({ ...fresh(), participants: group.participants, source: null });
      openGroup();
      group.draft = question;
      $("#groupInput").value = question;
    },
    switchTab,
    setCase,
    setThreadScope,
    compose(text, options = {}) {
      if (merrillCollect?.isOpen) switchTab(active);
      if (researchThreads.isOpen) leaveResearch();
      const input = active === "group" ? $("#groupInput") : $("#chatInput");
      const draft = options.preserveDraft && input.value.trim() ? input.value : text;
      const targetTicker = options?.ticker ? String(options.ticker).toUpperCase() : "";
      if (active === "group") {
        group.draft = draft;
        if (options?.clearTicker) { group.ticker = ""; group.portfolioWide = true; }
        else if (targetTicker) { group.ticker = targetTicker; group.portfolioWide = false; }
      } else {
        chats[active].draft = draft;
        if (options?.clearTicker) { chats[active].ticker = ""; chats[active].portfolioWide = true; }
        else if (targetTicker) { chats[active].ticker = targetTicker; chats[active].portfolioWide = false; }
      }
      input.value = draft;
      if (input.id === "chatInput") autoSizeChatInput();
      input.focus();
      renderContexts();
    },
    currentTicker() {
      return (current()?.ticker || "").trim();
    },
    refreshContext() {
      updateContextLabel();
      renderMentionChips();
      if (active === "group") renderGroup();
    },
    async restore() {
      if (restored) return;
      restored = true;
      try {
        const result = await api("/api/conversations?kind=chat");
        applyRestoredRows(scopes.get("global"), "chat", result.conversations || []);
        if (scopeKey === "global" && active !== "group") renderChat();
      } catch {}
      if (!researchThreads.isOpen) await researchThreads.restore();
      merrillCollect.restore();
    },
  };
}
