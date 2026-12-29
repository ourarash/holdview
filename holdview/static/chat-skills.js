import {setupMentionEditor} from "./chat-mention-editor.js";

// The draft owns its selections so tabs stay independent.
let sharedCatalog, sharedRequest, catalogGeneration = 0;

export function setupSkillMentions({input, api, esc, getDraft, enabled}) {
  const editor = setupMentionEditor(input);
  const wrap = input.parentElement;
  wrap.classList.add("chat-skill-anchor");
  const menu = document.createElement("div");
  menu.className = "chat-skill-menu";
  menu.hidden = true;
  const listId = input.id + "Skills";
  const controls = document.createElement("div");
  controls.className = "chat-skill-controls";
  controls.innerHTML = '<button type="button" class="text-button" aria-label="Choose a skill" title="Skills ($)">$</button>';
  wrap.append(menu);
  const toolbar = input.closest('form').querySelector('.discuss-composer-action-group,.research-reply-controls');
  const contextButton = toolbar?.querySelector('.discuss-context-button');
  if (contextButton) contextButton.after(controls);
  else if (toolbar) toolbar.prepend(controls);
  else wrap.after(controls);
  const button = controls.querySelector("button");
  input.setAttribute("aria-controls", listId);
  input.setAttribute("aria-expanded", "false");
  input.setAttribute("aria-autocomplete", "list");
  let rows = [], index = 0, generation = 0;
  const namesIn = (value) => new Set([...value.matchAll(/(?:^|[^\w\\$])\$([A-Za-z](?:[A-Za-z0-9_.:-]*[A-Za-z0-9_-])?)(?![\w-])/g)].map(m => m[1]));
  function token() {
    if (!enabled()) return null;
    const before = editor?.textBeforeCursor ? editor.textBeforeCursor() : (input.selectionStart === input.selectionEnd ? input.value.slice(0, input.selectionStart) : null);
    if (before === null) return null;
    const match = before.match(/(?:^|[^\w\\$])\$([A-Za-z](?:[A-Za-z0-9_.:-]*[A-Za-z0-9_:-])?|)$/);
    return match ? {query: match[1], start: before.length - match[1].length - 1, end: before.length} : null;
  }
  function selection() {
    const names = namesIn(input.value);
    const selected = new Map((getDraft().skillMentions || []).filter(s => names.has(s.name)).map(s => [s.name, s]));
    for (const mention of editor.mentions())
      if (mention.kind === "skill") selected.set(mention.token.slice(1), {name: mention.token.slice(1), path: mention.path});
    return [...selected.values()];
  }
  function hide() {
    generation++;
    menu.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }
  function sync() {
    hide();
    refresh();
  }
  function refresh() {
    controls.hidden = !enabled();
    if (!enabled()) hide();
    renderChips();
  }
  function renderChips() {
    if (!enabled()) return;
    const selected = selection();
    const available = sharedCatalog?.skills || [];
    const unique = available.filter(s => available.filter(other => other.name === s.name).length === 1 ||
      selected.some(other => other.name === s.name && other.path === s.path));
    editor.setMentions("skills", [...unique, ...selected.filter(s => !unique.some(other => other.path === s.path))]
      .map(s => ({token: '$' + s.name, kind: "skill", path: s.path})));
  }
  async function load(force = false) {
    if (force) {sharedCatalog = null; sharedRequest = null; catalogGeneration++;}
    if (sharedCatalog) return sharedCatalog;
    const version = catalogGeneration;
    if (!sharedRequest) sharedRequest = api('/api/agents/skills?agent=group' + (force ? '&refresh=1' : '')).then(r => {
      if (version === catalogGeneration) sharedCatalog = r.catalog;
      return r.catalog;
    }).finally(() => {if (version === catalogGeneration) sharedRequest = null;});
    return sharedRequest;
  }
  function markActive() {
    menu.querySelectorAll('[role="option"]').forEach((row, i) => row.setAttribute("aria-selected", String(i === index)));
    const row = menu.querySelectorAll('[role="option"]')[index];
    if (row) {input.setAttribute("aria-activedescendant", row.id); row.scrollIntoView({block: "nearest"});}
    else input.removeAttribute("aria-activedescendant");
  }
  async function show(force = false) {
    const current = token();
    if (!current) {hide(); return;}
    const ticket = ++generation;
    rows = []; index = 0;
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
    input.removeAttribute("aria-activedescendant");
    menu.innerHTML = '<p role="status">Loading skills…</p>';
    try {
      const result = await load(force);
      renderChips();
      if (ticket !== generation || !token()) return;
      const query = current.query.toLowerCase();
      rows = result.skills.filter(s => [s.name, s.label, s.description].some(v => v?.toLowerCase().includes(query)));
      menu.innerHTML = '<div class="chat-skill-menu-heading"><strong>Skills</strong><button type="button" class="text-button" data-refresh-skills>Refresh</button></div>' +
        '<div id="' + listId + '" role="listbox" aria-label="Skills">' + rows.map((s, i) =>
          '<button type="button" role="option" tabindex="-1" id="' + listId + i + '" data-skill-index="' + i + '" aria-selected="' + (i === 0) + '" title="' + esc((s.description || s.label || s.name) + (result.skills.filter(other => other.name === s.name).length > 1 ? '\n' + s.path : '')) + '">' +
          '<strong>' + esc('$' + s.name) + '</strong><small>' + esc(s.description || s.label || '') + '</small></button>').join("") + '</div>' +
        (!rows.length ? '<p role="status">' + (result.skills.length ? 'No matching skills.' : 'No enabled skills found. Install a skill, then refresh.') + '</p>' : '') +
        (result.errors?.length ? '<p role="status">Some installed skills could not be loaded.</p>' : '');
      markActive();
    } catch (error) {
      if (ticket !== generation) return;
      menu.innerHTML = '<p role="status">Could not load skills: ' + esc(error.message) + '</p><button type="button" class="text-button" data-refresh-skills>Try again</button>';
    }
  }
  function choose(i) {
    const current = token(), skill = rows[i];
    if (!current || !skill) return;
    // Replace the rest of a partially edited mention, preserving the surrounding text.
    if (editor?.replaceBeforeCursor) {
      editor.replaceBeforeCursor(current.end - current.start, '$' + skill.name + ' ', /^[A-Za-z0-9_.:-]*/);
    } else {
      const suffix = input.value.slice(current.end).match(/^[A-Za-z0-9_.:-]*/)[0];
      input.setRangeText('$' + skill.name + ' ', current.start, current.end + suffix.length, 'end');
    }
    const draft = getDraft();
    draft.skillMentions = [...(draft.skillMentions || []).filter(s => s.name !== skill.name), {name: skill.name, path: skill.path}];
    hide();
    input.focus({preventScroll: true});
    input.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function keydown(event) {
    if (menu.hidden || event.isComposing) return false;
    if (["ArrowDown", "ArrowUp"].includes(event.key)) {
      event.preventDefault();
      if (rows.length) {index = (index + (event.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length; markActive();}
      return true;
    }
    if (event.key === "Escape") {event.preventDefault(); event.stopPropagation(); hide(); return true;}
    if (event.key === "Enter" || (event.key === "Tab" && !event.shiftKey && rows.length)) {
      event.preventDefault();
      if (rows.length) choose(index);
      return true;
    }
    return false;
  }
  input.addEventListener("input", () => {
    renderChips(); show();
    if (!sharedCatalog && namesIn(input.value).size) load().then(renderChips).catch(() => {});
  });
  input.addEventListener("click", () => {if (!menu.hidden) show();});
  input.addEventListener("keyup", e => {if (["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key) && !menu.hidden) show();});
  input.addEventListener("blur", hide);
  menu.addEventListener("mousedown", e => e.preventDefault());
  menu.addEventListener("click", e => {
    e.stopPropagation();
    const row = e.target.closest('[data-skill-index]');
    if (row) choose(Number(row.dataset.skillIndex));
    if (e.target.closest('[data-refresh-skills]')) show(true);
  });
  button.onclick = () => {
    input.focus({preventScroll: true});
    if (!token()) {
      const start = input.selectionStart;
      input.setRangeText((start && !/\s/.test(input.value[start - 1]) ? ' ' : '') + '$', start, input.selectionEnd, 'end');
      input.dispatchEvent(new Event("input", {bubbles: true}));
    } else show();
  };
  sync();
  return {selection, keydown, hide, sync, refresh};
}
