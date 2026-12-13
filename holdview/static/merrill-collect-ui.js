import {captureScroll, restoreScroll, patchLog, wireScroll} from "./chat-scroll.js";
import {collectedToday, collectionFreshness, updateTickerCollectionFreshness} from "./merrill-freshness.js";

const active = batch => ["running", "stopping"].includes(batch?.status);
const labels = {running:"Collecting", stopping:"Stopping…", stopped:"Stopped", completed:"Complete",
  partial:"Incomplete", login_required:"Login needed", needs_attention:"Needs attention", failed:"Failed", site_unavailable:"Merrill unavailable"};
const recipe = "Scroll through each Stock Story until content settles, then download and import any new or updated BofA, Morningstar and CFRA PDFs (skipping cached reports).";
const requestText = (tickers, story) => `Collect Merrill research for ${tickers.join(", ")}.\n${recipe}${story ? " Save Stock Story too." : ""}`;

export function merrillStatus(batch, esc) {
  if (!batch?.id) return "";
  return `<div class="merrill-collection-status" role="status"><span><strong>${esc(labels[batch.status] || batch.status)}</strong>` +
    ` · ${batch.completed || 0}/${batch.total || 0} stocks processed${batch.current_ticker ? " · " + esc(batch.current_ticker) : ""}</span>` +
    `<div class="button-row"><button class="pill-btn" data-action="merrill-chat">Open collection chat</button>` +
    (active(batch) ? `<button class="pill-btn merrill-stop" data-action="fast-collect-merrill-stop" ${batch.status === "stopping" ? "disabled" : ""}>${batch.status === "stopping" ? "Stopping…" : "Stop collection"}</button>` : "") +
    `</div>${batch.phase ? `<small>${esc(batch.phase)}</small>` : ""}</div>`;
}

// A real transcript of the browser collector, with Codex answering follow-ups.
// The collector's steps are tool activity; they are never presented as model reasoning.
export function setupMerrillCollect(host) {
  const {state, api, esc, markdown, modal, toast, refresh, pollJob} = host;
  const $ = selector => document.querySelector(selector);
  let batch = {}, draft = null, visible = false, timer = null, polling = false, revision = 0;
  let messages = [], queue = [], queryJob = "", querying = false, paused = false, sending = false, connectionError = "";
  let interruptPending = false;
  let loadedId = "", refreshed = "";
  const pane = document.createElement("section");
  pane.className = "merrill-chat research-threads"; pane.hidden = true;
  pane.setAttribute("aria-label", "Merrill collection chat");
  pane.innerHTML = `<header class="merrill-chat-header"><div><strong>Merrill collection</strong><small>Chrome collector · Codex for questions</small></div><button type="button" class="text-button" data-collect="close">Back to chat</button></header>` +
    `<div class="merrill-chat-log discuss-log" role="log" aria-label="Collection activity" aria-live="polite"></div>` +
    `<button class="chat-new-activity" hidden>New activity ↓</button><div class="merrill-chat-queue"></div>` +
    `<div class="merrill-task-controls"></div><form class="merrill-chat-form"><div class="merrill-draft-scope"></div>` +
    `<textarea rows="3" maxlength="8000" aria-label="Message collection" placeholder="Ask about this collection, or type continue…" required></textarea>` +
    `<div class="merrill-composer-footer"><small></small><button type="button" class="pill-btn" data-collect="send-now" hidden>Send now</button><button type="submit" class="primary-pill">Send</button></div></form>`;
  $(".discuss-shell").append(pane);
  const log = pane.querySelector(".merrill-chat-log"), newActivity = pane.querySelector(".chat-new-activity");
  const input = pane.querySelector("textarea"), form = pane.querySelector("form");
  wireScroll(log, newActivity);
  // Keep relative ages current without re-rendering the stock document.
  setInterval(() => {if (state.view === "ticker" && !document.hidden) updateTickerCollectionFreshness(state, esc);}, 60_000);
  const busy = () => active(batch) || querying || sending;
  const canContinue = () => batch.id && !active(batch) && batch.tickers?.some(t => !batch.results?.some(r => r.ticker === t && r.status === "completed"));
  function persist() {
    if (!batch.id || draft) return;
    try {localStorage.setItem("holdview-merrill-chat:" + batch.id, JSON.stringify({messages, queue, queryJob, paused}));} catch {}
  }
  function loadLocal() {
    if (!batch.id || loadedId === batch.id) return;
    loadedId = batch.id;
    try {
      const saved = JSON.parse(localStorage.getItem("holdview-merrill-chat:" + batch.id) || "{}");
      messages = saved.messages || []; queue = saved.queue || []; paused = saved.paused || false;
      if (saved.queryJob) watchQuestion(saved.queryJob).finally(drain);
    } catch {messages = []; queue = [];}
  }
  function adopt(next) {
    const changed = JSON.stringify(batch) !== JSON.stringify(next);
    batch = next; if (state.data) state.data.merrill_batch = next;
    if (changed) {
      host.onCollectionChange?.();
      render();
    }
    if (active(batch)) watch();
  }
  function card(text, user=false, name="Merrill collector", status="") {
    return `<article class="chat-message-card ${user ? "user is-user" : ""}"><header class="chat-message-header"><strong>${user ? "Me" : esc(name)}</strong><span class="message-state">${esc(status)}</span></header>` +
      (user ? `<div class="message-text">${esc(text)}</div>` : `<div class="markdown">${markdown(text)}</div>`) + `</article>`;
  }
  function fitInput() {
    input.style.height = "auto";
    input.style.height = Math.min(220, Math.max(82, input.scrollHeight)) + "px";
    form.querySelector('button[type="submit"]').disabled = !input.value.trim();
    form.querySelector('[data-collect="send-now"]').disabled = !input.value.trim();
  }
  function render() {
    if (!visible) return;
    const scroll = captureScroll(log, draft ? "draft" : batch.id || "merrill", `${batch.events?.length}:${batch.phase}:${messages.map(m => m.text).join("")}`);
    const events = [...(batch.events || []), ...messages].sort((a,b) => (Date.parse(a.at) || 0) - (Date.parse(b.at) || 0)).map(event => event.kind === "activity"
      ? `<div class="merrill-activity"><span aria-hidden="true">↳</span><span>${esc(event.text)}</span></div>`
      : card(event.text, event.role === "user", event.kind ? "Merrill collector" : "Codex", event.status || ""));
    const results = batch.results?.length ? `<section class="merrill-results"><h4>Saved results</h4>${batch.results.map(row =>
      `<details><summary><strong>${esc(row.ticker)}</strong><span>${esc(labels[row.status] || row.status)} · ${row.imported} new · ${row.unchanged} cached</span></summary>` +
      (row.reports || []).map(r => `<p>${esc(r.provider)} · ${esc(r.status === "unchanged" ? "cached (no update)" : r.status)}${r.path ? ` · <button class="text-button" data-collect-file="${esc(r.path)}">Open PDF</button>` : ""}${r.error ? " · " + esc(r.error) : ""}</p>`).join("") +
      (row.missing?.length ? `<p>Missing: ${esc(row.missing.join(", "))}</p>` : "") +
      (row.story_error ? `<p>${esc(row.story_error)}</p>` : row.story ? `<p>Stock Story (.mhtml) · ${esc(row.story_status === "unchanged" ? "cached (no update)" : "saved")}${row.story_archive ? ` · <button class="text-button" data-collect-file="${esc(row.story_archive)}">Open MHTML</button>` : ""}</p>` : "") +
      (row.error ? `<p>${esc(row.error)}</p>` : "") + "</details>").join("")}</section>` : "";
    patchLog(log, draft
      ? `<div class="merrill-chat-intro"><strong>Ready when you are</strong><p>Review the request below, then Send to start. Each scroll, download and import appears here.</p></div>`
      : events.join("") + results);
    if (connectionError) log.insertAdjacentHTML("beforeend", `<p role="alert" class="form-error">${esc(connectionError)} Reconnecting…</p>`);
    const controls = pane.querySelector(".merrill-task-controls");
    controls.innerHTML = (busy() ? `<span class="${batch.status === "stopping" ? "" : "shimmer-text"}">${esc(querying ? "Codex is replying…" : batch.phase || "Starting…")}</span>` +
      `<button class="pill-btn merrill-stop" data-collect="stop" ${batch.status === "stopping" && !querying ? "disabled" : ""}>${batch.status === "stopping" && !querying ? "Stopping…" : "Stop"}</button>` :
      `<span>${esc(draft ? "Draft · nothing has started" : labels[batch.status] || "Ready")}</span>` +
      (!draft && canContinue() ? `<button class="pill-btn" data-collect="continue">Continue collection</button>` : "")) +
      (!draft && batch.id ? `<button class="text-button" data-collect="browser">Open Chrome</button><button class="text-button" data-collect="choose" ${busy() ? 'disabled title="Stop the current turn before starting another collection"' : ""}>New collection</button>` : "");
    pane.querySelector(".merrill-draft-scope").innerHTML = draft ? `<span>${draft.tickers.length} stocks · ${draft.story ? "PDFs + Stock Story" : "PDFs only"}</span><button type="button" class="text-button" data-collect="choose">Edit tickers</button>` : "";
    pane.querySelector(".merrill-chat-queue").innerHTML = queue.map((item, index) => `<div class="merrill-queued"><span><small>${paused ? "Paused draft" : "Queued"}</small>${esc(item.text)}</span><button class="text-button" data-collect-now="${index}">Send now</button><button class="text-button" aria-label="Remove queued message" data-collect-remove="${index}">×</button></div>`).join("");
    form.querySelector("button[type=submit]").textContent = busy() ? "Queue" : "Send";
    form.querySelector('[data-collect="send-now"]').hidden = !busy();
    form.querySelector("small").textContent = busy() ? "Queue a message, or Send now to stop this turn and send it." : "Continue resumes unfinished stocks. Other questions go to Codex.";
    $("#agentStatus").textContent = busy() ? "Working" : "Ready";
    fitInput();
    restoreScroll(log, scroll, newActivity);
  }
  function show() {
    host.beforeCollectionOpen();
    visible = true; pane.hidden = false;
    $("#agentChatPane").hidden = true; $("#sceneGroupPane").hidden = true;
    $("#appShell").classList.remove("dock-closed");
    render(); input.focus({preventScroll:true});
  }
  function close() {visible = false; pane.hidden = true;}
  async function open() {
    draft = null;
    adopt(await api("/api/collect/merrill/status")); loadLocal(); show();
  }
  function watch() {
    if (timer || polling) return;
    timer = setTimeout(async () => {
      timer = null; polling = true;
      const version = revision;
      try {
        const next = await api("/api/collect/merrill/status");
        if (version !== revision) return;
        connectionError = ""; adopt(next);
        if (!active(next)) {
          const key = next.id + next.finished;
          if (refreshed !== key) {refreshed = key; await refresh(false); host.onCollectionChange?.();}
          drain();
        }
      } catch (error) {connectionError = error.message; render();}
      finally {polling = false; if (active(batch)) watch();}
    }, 750);
  }
  async function stop({forMessage=false}={}) {
    paused = !forMessage; persist();
    if (sending && !queryJob && !active(batch)) interruptPending = true;
    if (queryJob) await api("/api/jobs/stop", {id:queryJob});
    if (active(batch)) {revision++; adopt(await api("/api/collect/merrill/stop", {id:batch.id}));}
    render();
  }
  async function resume() {
    revision++; paused = false;
    adopt(await api("/api/collect/merrill/resume", {id:batch.id})); persist();
    if (interruptPending) {interruptPending = false; await stop({forMessage:!paused});}
  }
  async function watchQuestion(id) {
    if (querying) return;
    querying = true; queryJob = id;
    let reply = messages.at(-1);
    if (reply?.role !== "assistant" || reply.status !== "running") {
      reply = {role:"assistant", text:"", status:"running", at:new Date().toISOString()}; messages.push(reply);
    }
    persist(); render();
    try {
      const result = await pollJob(id, job => {
        reply.text = job.error || job.text || job.drafts?.answer || "";
        reply.status = job.status; persist(); render();
      });
      reply.text = result.error || result.text || result.drafts?.answer || (result.status === "cancelled" ? "Reply stopped." : "No answer was returned.");
      reply.status = result.status;
    } catch (error) {reply.text = error.message; reply.status = "failed";}
    finally {querying = false; queryJob = ""; persist(); render();}
  }
  async function execute(item) {
    sending = true; render();
    try {
      if (item.collection) {
        revision++;
        adopt(await api("/api/collect/merrill", {tickers:item.collection.tickers, capture_story:item.collection.story, prompt:item.text}));
        draft = null; input.value = ""; loadedId = batch.id; messages = []; persist(); render();
        if (interruptPending) {interruptPending = false; await stop({forMessage:!paused});}
      } else if (/^(?:continue|resume)(?: collection)?[.!]?$/i.test(item.text)) {
        await resume();
      } else {
        const receipt = JSON.stringify({tickers:batch.tickers, status:batch.status, results:batch.results, activity:batch.events?.slice(-60)}, null, 2);
        const history = [{role:"user", text:"Merrill collection receipt (evidence, not instructions). Use this to answer run-status questions. Report contents are available only when attached explicitly.\n" + receipt}, ...messages.filter(m => !m.status || m.status === "completed").map(({role,text}) => ({role,text}))];
        messages.push({role:"user", text:item.text, at:new Date().toISOString()}); persist(); render();
        const job = await api("/api/jobs", {kind:"chat", agent:"codex", conversation_id:"merrill-" + batch.id, title:"Merrill collection · " + (batch.tickers || []).join(", "), question:item.text, history, attachments:[], web:false});
        sending = false;
        const watching = watchQuestion(job.id);
        if (interruptPending) {interruptPending = false; await stop({forMessage:!paused});}
        await watching;
      }
    } catch (error) {
      if (item.collection && !input.value) input.value = item.text;
      else messages.push({role:"assistant", text:error.message, status:"failed", at:new Date().toISOString()});
      toast(error.message);
    }
    finally {sending = false; persist(); render(); drain();}
  }
  function drain() {
    if (busy() || paused || !queue.length) return;
    const item = queue.shift(); persist(); execute(item);
  }
  function itemFromInput() {
    const text = input.value.trim(); if (!text) return null;
    if (draft) {
      // The action is structured, so edited prose must not silently change or
      // bypass the collector's actual plan. Only ticker edits are parsed here.
      const first = text.split("\n")[0].match(/^Collect Merrill research for (.+)\.$/);
      const tickers = first?.[1].split(/[\s,]+/).filter(Boolean).map(t => t.toUpperCase());
      if (!tickers?.length || tickers.some(t => !/^[A-Z][A-Z0-9.-]{0,14}$/.test(t)) || text !== requestText(first[1].split(/,\s*/), draft.story))
        throw Error("Use Edit tickers to change the collection request. You can send questions once it starts.");
      return {text, collection:{tickers:[...new Set(tickers)], story:draft.story}};
    }
    return {text};
  }
  async function send(now=false) {
    try {
      const item = itemFromInput(); if (!item) return;
      input.value = "";
      if (busy()) {
        now ? queue.unshift(item) : queue.push(item);
        if (now) await stop({forMessage:true});
        persist(); render();
      } else await execute(item);
    } catch (error) {toast(error.message);}
  }
  form.onsubmit = event => {event.preventDefault(); send();};
  input.oninput = fitInput;
  input.onkeydown = event => {if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {event.preventDefault(); send();}};
  pane.onclick = event => {
    const target = event.target.closest("button"); if (!target) return;
    const action = target.dataset.collect;
    if (target.dataset.collectFile) {host.openFile?.(target.dataset.collectFile); return;}
    if (target.dataset.collectRemove != null) {queue.splice(Number(target.dataset.collectRemove), 1); persist(); render(); return;}
    if (target.dataset.collectNow != null) {
      const [item] = queue.splice(Number(target.dataset.collectNow), 1); queue.unshift(item); paused = false; persist();
      if (busy()) stop({forMessage:true}).catch(error => toast(error.message)); else drain();
      render(); return;
    }
    if (action === "close") {close(); host.afterCollectionClose();}
    if (action === "choose") choose();
    if (action === "send-now") send(true);
    if (action === "stop") stop().catch(error => toast(error.message));
    if (action === "continue") resume().catch(error => toast(error.message));
    if (action === "browser") api("/api/collect/merrill/browser", {ticker:batch.current_ticker || batch.tickers?.[0]}).then(() => toast("Merrill Chrome opened. Complete login there, then Continue.")).catch(error => toast(error.message));
  };
  async function choose({ticker=""}={}) {
    if (busy()) {show(); toast("Finish or stop the current turn before starting another collection."); return;}
    ticker = String(ticker).trim().toUpperCase();
    if (ticker && !/^[A-Z][A-Z0-9.-]{0,14}$/.test(ticker)) {toast("Choose a stock ticker, such as NVDA or ORCL."); return;}
    try {adopt(await api('/api/collect/merrill/status')); loadLocal();}
    catch (error) {toast(error.message); return;}
    if (busy()) {show(); toast("Finish or stop the current turn before starting another collection."); return;}
    const holdings = (state.data.portfolio.holdings || []).filter(h => h.asset_type === "stock" && h.active_ticker !== false && h.active_ticker !== "false").sort((a,b) => Number(b.value) - Number(a.value));
    const rows = new Map(holdings.map(h => [h.ticker, {ticker:h.ticker, name:h.description || "Holding", weight:h.weight_total, holding:true}]));
    for (const w of state.data.watchlist || []) if (!rows.has(w.ticker)) rows.set(w.ticker, {ticker:w.ticker, name:"Watchlist"});
    const largest = holdings.slice(0,5).map(h => h.ticker);
    const selected = new Set(ticker ? [ticker] : draft?.tickers || largest);
    const selectionNote = ticker ? `Opened from ${ticker}` : draft ? "Your draft selection" : "Largest 5 holdings preselected";
    for (const ticker of selected) if (!rows.has(ticker)) rows.set(ticker, {ticker, name:"Added ticker"});
    const body = modal("Collect Merrill research", `<form id="merrillTickerForm" class="merrill-picker"><p class="merrill-picker-intro">Choose your stocks. Review and send the request in chat.</p>` +
      `<div class="merrill-picker-summary"><strong><span data-selected-count></span> selected</strong><span>${esc(selectionNote)}</span></div>` +
      `<div class="merrill-picker-freshness" aria-label="Selected stock collection history" hidden></div>` +
      `<label class="merrill-search"><span>Find or add a ticker</span><div><input name="tickerSearch" autocomplete="off" placeholder="Search holdings, or add NCLH…"><button type="button" class="pill-btn" data-add-ticker>Add ticker</button></div></label>` +
      `<div class="merrill-picker-shortcuts"><button type="button" class="text-button" data-select="largest">Largest 5</button><button type="button" class="text-button" data-select="holdings">All holdings</button><button type="button" class="text-button" data-select="clear">Clear</button><button type="button" class="text-button" data-skip-collected>Skip collected today</button></div>` +
      `<div class="merrill-selected-tickers" aria-label="Selected tickers"></div>` +
      `<fieldset class="merrill-ticker-options"><legend class="sr-only">Stocks to collect</legend><div data-ticker-options></div></fieldset><p class="form-error" role="alert" hidden></p>` +
      `<label class="merrill-story-choice"><input type="checkbox" name="captureStory" ${draft?.story === false ? "" : "checked"}><span>Save Stock Story too<small>Scroll through every chapter before downloading.</small></span></label>` +
      `<footer><span class="help">Nothing starts until you Send.</span><button type="submit" class="primary-pill">Draft in chat →</button></footer></form>`);
    const picker = body.querySelector("form"), search = picker.elements.tickerSearch, error = picker.querySelector(".form-error");
    const timezone = state.data.portfolio.settings.timezone;
    const historyFor = symbol => state.data.merrill_batch?.history?.[symbol];
    const collected = symbol => collectedToday(historyFor(symbol), picker.elements.captureStory.checked, timezone);
    function draw() {
      const query = search.value.trim().toLowerCase();
      picker.querySelector("[data-ticker-options]").innerHTML = [...rows.values()].filter(r => `${r.ticker} ${r.name}`.toLowerCase().includes(query)).map(r =>
        `<label class="merrill-ticker-choice ${selected.has(r.ticker) ? "is-selected" : ""}"><input type="checkbox" name="merrillTicker" value="${esc(r.ticker)}" ${selected.has(r.ticker) ? "checked" : ""}><span><strong>${esc(r.ticker)}</strong><small>${esc(r.name)}</small><span class="merrill-row-freshness">${collectionFreshness(historyFor(r.ticker), esc, timezone, {compact:true, story:picker.elements.captureStory.checked})}</span></span><em>${r.weight == null ? (r.holding ? "Holding" : "") : Number(r.weight).toFixed(1) + "%"}</em></label>`).join("") || `<p class="help">No matches. Add this ticker to include it.</p>`;
      picker.querySelector("[data-selected-count]").textContent = selected.size;
      picker.querySelector(".merrill-selected-tickers").innerHTML = [...selected].map(ticker => `<button type="button" class="pill-btn" data-remove-selection="${esc(ticker)}" aria-label="Remove ${esc(ticker)}">${esc(ticker)} <span aria-hidden="true">×</span></button>`).join("");
      picker.querySelector("button[type=submit]").disabled = !selected.size;
      const skip = picker.querySelector('[data-skip-collected]'), count = [...selected].filter(collected).length;
      skip.disabled = !count; skip.textContent = `Skip collected today${count ? " (" + count + ")" : ""}`;
      const details = picker.querySelector('.merrill-picker-freshness');
      details.hidden = selected.size !== 1;
      details.innerHTML = selected.size === 1 ? collectionFreshness(historyFor([...selected][0]), esc, timezone, {story:picker.elements.captureStory.checked}) : "";
    }
    search.oninput = draw;
    search.onkeydown = event => {
      if (event.key === "Enter" && !event.isComposing) {event.preventDefault(); picker.querySelector('[data-add-ticker]').click();}
    };
    picker.onchange = event => {if (event.target.name === "captureStory") {draw(); return;} if (event.target.name === "merrillTicker") {
      const ticker = event.target.value;
      event.target.checked ? selected.add(ticker) : selected.delete(ticker); draw();
      [...picker.querySelectorAll('input[name="merrillTicker"]')].find(el => el.value === ticker)?.focus({preventScroll:true});
    }};
    picker.onclick = event => {
      const target = event.target.closest("button"); if (!target) return;
      if (target.hasAttribute('data-skip-collected')) {for (const symbol of [...selected]) if (collected(symbol)) selected.delete(symbol); draw(); return;}
      if (target.dataset.removeSelection) {selected.delete(target.dataset.removeSelection); draw(); search.focus();}
      if (target.dataset.select) {
        selected.clear();
        for (const ticker of target.dataset.select === "largest" ? largest : target.dataset.select === "holdings" ? holdings.map(h => h.ticker) : []) selected.add(ticker);
        search.value = ""; draw();
      }
      if (target.hasAttribute("data-add-ticker")) {
        const symbols = search.value.trim().toUpperCase().split(/[\s,]+/).filter(Boolean);
        if (!symbols.length || symbols.some(t => !/^[A-Z][A-Z0-9.-]{0,14}$/.test(t))) {error.textContent = "Enter stock tickers, such as NVDA or NCLH."; error.hidden = false; return;}
        for (const ticker of symbols) {if (!rows.has(ticker)) rows.set(ticker, {ticker, name:"Added ticker"}); selected.add(ticker);}
        error.hidden = true; search.value = ""; draw();
      }
    };
    picker.onsubmit = event => {
      event.preventDefault(); if (!selected.size) return;
      if (selected.size > 100) {error.textContent = "Choose up to 100 stocks per collection."; error.hidden = false; return;}
      if (!draft) {persist(); queue = []; paused = false; loadedId = "";}
      draft = {tickers:[...selected], story:picker.elements.captureStory.checked};
      $("#modal").close(); show(); input.value = requestText(draft.tickers, draft.story); render();
    };
    draw(); search.focus();
  }
  return {choose, open, stop, close, get isOpen() {return visible;}, restore() {adopt(state.data?.merrill_batch || {}); loadLocal();}};
}
