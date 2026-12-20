import {readableMessage} from "./message-reading.js";
import {chatPrompts, promptCards} from "./chat-prompts.js";
import {captureScroll, restoreScroll, patchLog, wireScroll} from "./chat-scroll.js";
import {setupChatContext} from "./chat-context-ui.js";
import { sizeText } from "./ui-format.js";
import { renderChatModelOptions } from "./proseview-model-picker.js";
import {setupResearchThreads} from "./research-threads.js";
import {setupMerrillCollect} from "./merrill-collect-ui.js";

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
  let researchThreads;
  let merrillCollect;
  const current = () => (active === "group" ? group : chats[active]);
  const activeCaseInfo = () => (scopeKey.startsWith("case:") ? scopes.get(scopeKey)?.caseInfo || activeCase : null);
  function hidePopovers() {
    for (const id of ["discussModelPicker", "discussSendMenu", "discussContextPicker"])
      $("#" + id).hidden = true;
    $$(".group-model-picker").forEach((e) => (e.hidden = true));
    $$(".discuss-model-chip,.discuss-send-more-btn,.discuss-context-button").forEach((e) =>
      e.setAttribute("aria-expanded", "false"),
    );
    modelTarget = null;
  }
  function messageCard(message, groupMessage = false, copyCaseId = "") {
    const user = message.role === "user";
    const name = user ? "Me" : message.name || names[message.agent] || "Assistant";
    const body = user
      ? `<div class="message-text">${esc(message.text)}</div>`
      : `<div class="markdown">${readableMessage(markdown(message.text))}</div>`;
    const copyControl = !user && !groupMessage && message.source && message.status === 'completed'
      ? (copyCaseId
          ? `<div class="message-copy-row"><button class="pill-btn" data-copy-chat="${esc(message.source)}" data-message="${message.messageIndex}" data-copy-case="${esc(copyCaseId)}">Copy as comment</button></div>`
          : `<details class="message-copy-picker"><summary>Copy as comment</summary><label>Case <select>${(state.findings?.cases||[]).filter(c=>c.status==='open').map(c=>`<option value="${esc(c.id)}">${esc(c.number ? c.number+' · '+c.title : c.title)}</option>`).join('')}<option value="">New case</option></select></label><button class="pill-btn" data-copy-chat="${esc(message.source)}" data-message="${message.messageIndex}">Copy as comment</button></details>`)
      : '';
    return (
      `<article class="chat-message-card ` +
      `${groupMessage ? "group-turn-card " : ""}` +
      `${user ? "user is-user" : ""}` +
      `"><header class="chat-message-header ` +
      `${groupMessage ? "group-turn-head" : ""}` +
      `"><span class="chat-message-name">` +
      `${esc(name)}` +
      `</span><span class="message-state${["queued", "running", "responding", "waiting", "streaming"].includes(message.status) ? " shimmer-text" : ""}">` +
      `${esc(message.status || "")}` +
      `</span>${user ? Object.entries(message.context_paths || {}).map(([role,path])=>`<button class="text-button message-context" data-turn-context="${esc(path)}">Context${role === "answer" ? "" : " · "+esc(role)}</button>`).join("") : ""}</header>` +
      `${body}` +
      `${copyControl}` +
      `</article>`
    );
  }
  function caseEmptyCard(caseInfo) {
    return (
      `<div class="discuss-empty"><strong>${esc(caseInfo.number ? `${caseInfo.number} · ${caseInfo.title}` : caseInfo.title)}</strong>` +
      `<span>Discuss options across Codex, Claude, or Agy. Each tab keeps its own thread for this case.</span>` +
      `<div class="chat-prompt-cards"><button type="button" class="chat-prompt-card" data-case-starter="options">` +
      `<strong>Compare options</strong><small>Walk through the tradeoffs, tax friction, and next steps.</small></button></div></div>`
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
      (conversation.messages.length ? conversation.messages.map((m,index)=>messageCard({...m,source:conversation.lastPath,messageIndex:index}, false, copyCaseId)).join("") : (caseInfo ? caseEmptyCard(caseInfo) : promptCards(esc,conversation.promptCard))));
    if(conversation.lastPath && !conversation.busy && conversation.messages.at(-1)?.status!=='failed') {
      const actions=document.createElement("div");actions.className="chat-save-actions button-row";
      const update=state.data.brief_changes?.find((c)=>c.id===conversation.updateId);
      actions.innerHTML=conversation.updatedBrief
        ? `<button class="pill-btn" data-open-chat-update>${conversation.updatedBrief.startsWith('briefs/')?'Open updated brief':'Review proposed update'}</button>${update?.can_undo?'<button class="pill-btn" data-undo-chat-update>Undo brief update</button>':''}<span class="help">${conversation.updateUndone?'Update undone.':'Saved from your request. The earlier brief is preserved.'}</span>`
        : (conversation.ticker?'<button class="pill-btn" data-save-chat="review">Save updated review</button><button class="pill-btn" data-save-chat="brief">Apply answer to brief</button>':'')+(conversation.origin?.claim_id?'<button class="pill-btn" data-record-chat>Record new stance</button>':'')+'<span class="help">Discussion is saved automatically. These actions create a separate research record.</span>';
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
        control.disabled=true;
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
        }catch(error){toast(error.message);}finally{conversation.busy=false;busyTab(savingAgent,false);control.disabled=false;if(current()===conversation)renderChat();}
      };
      $("#chatLog").append(actions);
    }
    $("#sendChat").disabled = conversation.busy;
    $("#chatLog").setAttribute("aria-busy", String(conversation.busy));
    $("#agentStatus").textContent = conversation.busy ? "Working" : "Ready";
    $("#agentStatus").classList.toggle("shimmer-text", conversation.busy);
    $("#discussTurnStatus").hidden = !conversation.busy;
    $("#discussTurnState").textContent = conversation.progress || "Reading the supplied evidence";
    $("#discussTurnState").classList.toggle("shimmer-text", conversation.busy);
    updateModelChip();
    updateContextLabel();
    restoreScroll($("#chatLog"),scroll,$("#chatNewActivity"));
  }
  function updateContextLabel() {
    const caseInfo = activeCaseInfo();
    if (caseInfo) {
      $("#discussSees").textContent = "Case · " + (caseInfo.number || caseInfo.title);
      $("#discussSees").title = "Prompt context: case details, comments, linked finding facts, policy, portfolio";
      return;
    }
    $("#discussSees").textContent = current().origin ? "Saved inputs + added sources" : (current().ticker || (state.view==="ticker" && state.ticker)) ? "Holding context" : "Portfolio";
    $("#discussSees").title =
      "Prompt context: policy, snapshot" +
      (state.ticker ? ", " + state.ticker : "") +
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
      renderChat();
    }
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
    $("#groupSendBtn").disabled = group.busy;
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
  async function submitChat(event) {
    event.preventDefault();
    const agent = active;
    if (agent === "group") return;
    const turnScopeKey = scopeKey,
      turnScope = scopes.get(turnScopeKey),
      turnCase = turnScopeKey.startsWith("case:") ? turnScope?.caseInfo : null;
    const conversation = turnScope.chats[agent],
      question = $("#chatInput").value.trim();
    if (!question || conversation.busy) return;
    if (/^\/claim(?:\s|$)/i.test(question)) {
      $("#chatInput").value = "";
      document.dispatchEvent(new CustomEvent("holdview-add-claim", {detail: question.replace(/^\/claim\s*/i, "")}));
      return;
    }
    hidePopovers();
    const history = [...conversation.history];
    conversation.history.push({ role: "user", text: question });
    conversation.messages.push({ role: "user", text: question });
    const sentUser=conversation.messages.at(-1), historyUser=conversation.history.at(-1);
    conversation.followNext=true;
    const reply = { role: "assistant", agent, status: "running", text: "" };
    conversation.messages.push(reply);
    conversation.title ||= (turnCase ? turnCase.title : question.slice(0, 90));
    conversation.busy = true;
    conversation.progress=turnCase ? 'Reading the case and portfolio…' : 'Opening named sources and preparing your request';
    conversation.draft = "";
    $("#chatInput").value = "";
    renderChat();
    busyTab(agent, true);
    try {
      const job = await api("/api/jobs", {
        kind: "chat",
        agent,
        ...(turnCase ? { case: turnCase.id, web: false } : { web: true }),
        conversation_id: conversation.id,
        title: conversation.title,
        model: conversation.model,
        effort: conversation.effort,
        ticker: conversation.ticker || (!turnCase && state.view === "ticker" ? state.ticker : ""),
        discussion_origin: conversation.origin,
        discussion_previous:conversation.origin?conversation.lastPath:undefined,
        prompt_card:conversation.promptCard || "",
        chart:
          !turnCase && state.chartContext &&
          ((state.view === "ticker" && state.tab === "chart") ||
            (state.chartPinned && state.chartContext.ticker === (conversation.ticker || state.ticker)))
            ? state.chartContext
            : null,
        question,
        attachments: state.attachments.map((a) => ({ ...a })),
        history,
      });
      conversation.job = job.id;
      (state.data.jobs = state.data.jobs || []).push(job);
      const result = await pollJob(job.id, (j) => {
        const updating=j.kind==='brief' && j.requested_in_chat;
        reply.text = j.error || (updating ? j.chat_result?.text || `Updating your ${j.ticker} brief${j.imported_sources?.length?' using '+j.imported_sources.map(s=>s.supplied_name).join(', '):''}.\n\n${j.source_figures?.status==='working'?j.source_figures.message:j.agent_calls?.answer?.status==='completed'?'The draft is ready; finishing its sources and presentation.':'Reading the sources and preparing the updated brief.'}` : j.text || j.drafts.answer || "");
        reply.status = j.status;
        conversation.progress = readableActivity(j.progress.at(-1));
        sentUser.context_paths=j.context_paths || {};historyUser.context_paths=j.context_paths || {};
        if (scopeKey === turnScopeKey && active === agent) {
          renderChat();
        }
      });
      Object.assign(job, result);
      if (result.status === "completed") {
        conversation.lastPath=result.chat_result?.path || result.path;
        conversation.updatedBrief='';conversation.updateId='';conversation.updateUndone=false;
        if(result.chat_result) {
          conversation.origin=result.chat_result.origin;
          conversation.ticker=result.ticker;
          conversation.updatedBrief=result.chat_result.updated_brief;
          conversation.updateId=result.id;
          conversation.attachments=[]; // Already frozen into this saved discussion's original inputs.
          if(scopeKey===turnScopeKey && active===agent){state.discussionOrigin=conversation.origin;state.attachments=conversation.attachments;}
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
    } finally {
      conversation.busy = false;
      if (scopeKey === turnScopeKey) {
        busyTab(agent, false);
        if (active === agent) renderChat();
      }
    }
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
    const question = $("#groupInput").value.trim();
    if (!question || group.busy) return;
    hidePopovers();
    const turnScopeKey = scopeKey,
      turnScope = scopes.get(turnScopeKey),
      turnCase = turnScopeKey.startsWith("case:") ? turnScope?.caseInfo : null;
    const session = turnScope.group,
      recipients = selectedRecipients(question);
    const history = [...(session.source?.messages || []), ...session.history].slice(-30);
    session.messages.push({ role: "user", text: question });
    session.history.push({ role: "user", text: question });
    session.title ||= (turnCase ? turnCase.title : question.slice(0, 90));
    session.busy = true;
    session.draft = "";
    $("#groupInput").value = "";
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
        ticker: !turnCase && state.view === "ticker" ? state.ticker : (session.ticker || ""),
        chart:
          !turnCase && state.chartContext &&
          ((state.view === "ticker" && state.tab === "chart") ||
            (state.chartPinned && state.chartContext.ticker === state.ticker))
            ? state.chartContext
            : null,
        question,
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
    const kind = active === "group" ? "group" : "chat",
      agent = active,
      caseInfo = activeCaseInfo();
    modal(caseInfo ? "Case thread history" : "Conversation history", '<p class="help shimmer-text">Loading saved conversations…</p>');
    try {
      const result = await api("/api/conversations?kind=" + kind + (caseInfo ? "&case=" + encodeURIComponent(caseInfo.id) : ""));
      const rows = result.conversations.filter((r) => kind === "group" || r.agent === agent);
      $("#modalBody").innerHTML =
        (caseInfo ? '' : '<button class="pill-btn" id="researchRunHistory">Research runs</button>') +
        '<div class="agent-history-list">' +
        "".concat(
          rows
            .map(
              (r, i) =>
                `<button type="button" class="agent-history-row" data-history-index="` +
                "".concat(i) +
                `"><strong>` +
                "".concat(esc(r.title)) +
                `</strong><small>` +
                "".concat(esc(new Date(r.created).toLocaleString())) +
                ` · ` +
                "".concat(esc(kind === "group" ? "Group" : names[r.agent])) +
                `</small></button>`,
            )
            .join("") || '<p class="muted">No saved conversations yet.</p>',
        ) +
        `</div>`;
      $("#modalBody").onclick = (event) => {
        if (event.target.closest("#researchRunHistory")) {researchThreads.history();return;}
        const b = event.target.closest("[data-history-index]");
        if (!b) return;
        const r = rows[Number(b.dataset.historyIndex)];
        if (current().busy) {
          toast("Stop the current turn before opening a saved conversation");
          return;
        }
        const restored = {
          ...fresh(r.model, r.effort),
          id: r.id,
          title: r.title, origin:r.discussion_origin, ticker:r.ticker, lastPath:r.path, attachments:r.attachments || [],updatedBrief:r.updated_brief || '',updateId:r.update_id || '',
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
        $("#modal").close();
        switchTab(agent);
      };
    } catch (error) {
      $("#modalBody").textContent = error.message;
    }
  }
  function renderContextPicker() {
    const q = $("#contextSearch").value.toLowerCase();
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
          (f) =>
            `<button type="button" class="discuss-context-option" data-agent-context="` +
            `${esc(f.path)}` +
            `" role="option"><span class="discuss-context-option-icon">` +
            `${f.type === "pdf" ? "▣" : "▤"}` +
            `</span><span class="discuss-context-option-path">` +
            `${esc(f.title || f.name)}<small>${esc(f.date || "Date not recorded")} · ${sizeText(f.size)}</small>` +
            `</span></button>`,
        )
        .join("") || '<p class="discuss-context-empty">No matching files</p>';
  }
  function toggleContext() {
    const picker = $("#discussContextPicker"),
      opening = picker.hidden;
    hidePopovers();
    if (!opening) return;
    picker.hidden = false;
    $("#contextSearch").value = "";
    renderContextPicker();
    $("#contextSearch").focus();
  }
  function readableActivity(value="") {
    if(/webSearch|web_search/i.test(value))return "Searching public sources";
    if(/webFetch|web_fetch/i.test(value))return "Reading a public source";
    return value.replace(/^(answer|seat \d+|recap):\s*/,"") || "Reading the supplied evidence";
  }
  function promptContext() {
    const c=current();
    return inspectContext({discussion_origin:c.origin,discussion_previous:c.origin?c.lastPath:undefined,ticker:c.ticker || (state.view==="ticker"?state.ticker:""),agent:active,model:c.model,chart:state.chartContext && ((state.view==="ticker" && state.tab==="chart") || (state.chartPinned && state.chartContext.ticker===(c.ticker || state.ticker)))?state.chartContext:undefined,attachments:state.attachments});
  }
  document.addEventListener('selectionchange',()=>{
    if(!getSelection()?.isCollapsed)return;
    const log=active==='group'?$("#groupBody"):$("#chatLog");
    if(log._deferred){log._deferred=false;active==='group'?renderGroup():renderChat();}
  });
  wireScroll($("#chatLog"),$("#chatNewActivity"));
  wireScroll($("#groupBody"),$("#groupNewActivity"));
  panel.addEventListener("click", (event) => {
    const t = event.target.closest("button");
    if (!t) return;
    if (t.dataset.caseStarter && active !== "group") {
      const prompt = "Walk me through the options for this case, the tax tradeoffs, and help me reach a plan or conclusion.";
      chats[active].draft = prompt;
      $("#chatInput").value = prompt;
      $("#chatInput").focus({ preventScroll: true });
      return;
    }
    if(t.dataset.chatPrompt){
      const prompt=chatPrompts.find(p=>p.id===t.dataset.chatPrompt);if(!prompt || active==="group")return;
      const owner=active,conversation=chats[owner],previous=$("#chatInput").value,previousCard=conversation.promptCard;
      const mark=()=>document.querySelectorAll('[data-chat-prompt]').forEach(card=>card.setAttribute('aria-pressed',String(card.dataset.chatPrompt===conversation.promptCard)));
      conversation.promptCard=prompt.id;conversation.draft=prompt.question;mark();
      $("#chatInput").value=prompt.question;$("#chatInput").focus({preventScroll:true});
      toast("Question loaded · edit it, then Send",()=>{
        if(chats[owner]!==conversation || conversation.busy)return;
        conversation.draft=previous;conversation.promptCard=previousCard;
        if(active===owner){$("#chatInput").value=previous;mark();}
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
      if (!state.attachments.some((a) => a.path === path && !a.page))
        state.attachments.push({ path, ...(f ? { hash: f.hash } : {}) });
      hidePopovers();
      renderContexts();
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
    else if (action === "prompt-context") promptContext();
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
  for (const id of ["chatInput", "groupInput"])
    $("#" + id).addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        (id === "chatInput" ? $("#chatForm") : $("#groupForm")).requestSubmit();
      } else if (e.key === "@" && id === "chatInput") {
        setTimeout(() => {
          toggleContext();
        }, 0);
      }
    });
  $("#contextSearch").oninput = renderContextPicker;
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") hidePopovers();
  });
  document.addEventListener("click", (e) => {
    if (
      !e.target.closest(
        ".discuss-model-wrap,.group-model-control,.discuss-context-menu,.discuss-context-button,.discuss-send-actions",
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
    scopeKey = nextKey;
    const s = scopes.get(nextKey);
    chats = s.chats;
    group = s.group;
    state.attachments = active === "group" ? [] : chats[active].attachments || [];
    state.discussionOrigin = active === "group" ? null : chats[active].origin;
    updateScopeSwitch();
    if (!researchThreads?.isOpen && !merrillCollect?.isOpen) {
      $("#chatInput").value = chats[active === "group" ? "codex" : active]?.draft || "";
      $("#groupInput").value = group.draft || "";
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
      const targetTicker = options?.ticker ? String(options.ticker).toUpperCase() : "";
      if (active === "group") {
        group.draft = text;
        if (targetTicker) group.ticker = targetTicker;
      } else {
        chats[active].draft = text;
        if (targetTicker) chats[active].ticker = targetTicker;
      }
      const input = active === "group" ? $("#groupInput") : $("#chatInput");
      input.value = text;
      input.focus();
      renderContexts();
    },
    currentTicker() {
      return (current()?.ticker || "").trim();
    },
    refreshContext() {
      updateContextLabel();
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
