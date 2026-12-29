// The dock can also be opened by a contextual discussion or command search.
export function setupWorkspaceChrome() {
  const shell = document.querySelector("#appShell");
  const panel = document.querySelector("#discussPanel");
  const launcher = document.querySelector("#agentsLauncher");
  const options = document.querySelector(".workspace-options");
  const optionsButton = options.querySelector("summary");
  const focusAgent = () => {
    if (panel.dataset.threadScope === 'case') {
      (matchMedia('(max-width: 760px)').matches ? document.querySelector('[data-thread-scope="case"]') : document.querySelector('#caseThreadPane textarea'))?.focus({preventScroll: true});
      return;
    }
    // Show conversations on phones without immediately raising the keyboard.
    const target = matchMedia("(max-width: 760px)").matches
      ? panel.querySelector('[role="tab"][aria-selected="true"]')
      : panel.querySelector('section:not([hidden]) textarea');
    target?.focus({ preventScroll: true });
  };
  const DOCK_KEY = "holdview-dock-open";
  const phone = () => matchMedia("(max-width: 760px)").matches;
  // Reopen the agents panel after a reload if it was open; on phones it covers the page, so it always starts closed.
  try { if (!phone() && localStorage.getItem(DOCK_KEY) === "1") shell.classList.remove("dock-closed"); } catch {}
  const sync = () => {
    const open = !shell.classList.contains("dock-closed");
    launcher.setAttribute("aria-expanded", String(open));
    launcher.title = open ? "Hide agents" : "Show agents";
    if (!phone()) try { localStorage.setItem(DOCK_KEY, open ? "1" : "0"); } catch {}
  };
  const toggleAgents = () => {
    const closing = !shell.classList.contains("dock-closed");
    shell.classList.toggle("dock-closed");
    sync();
    if (closing) launcher.focus({ preventScroll: true });
    else focusAgent();
  };
  const openAgents = () => {
    shell.classList.remove("dock-closed");
    sync();
    focusAgent();
  };
  new MutationObserver(sync).observe(shell, { attributes: true, attributeFilter: ["class"] });
  document.addEventListener("click", (event) => {
    if (!options.open) return;
    if (!options.contains(event.target)) options.open = false;
    else if (event.target.closest("button[data-action]")) {
      options.open = false;
      optionsButton.focus({ preventScroll: true });
    }
  });
  // Capture before the agent popover handler so Escape dismisses one layer.
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (options.open) {
      options.open = false;
      optionsButton.focus({ preventScroll: true });
      event.preventDefault();
      return;
    }
    if (shell.classList.contains("dock-closed")) return;
    if (!document.querySelector("#privacyOverlay").hidden || document.querySelector("dialog[open]")) return;
    if (!panel.contains(event.target) && event.target !== launcher) return;
    if (panel.querySelector('.discuss-model-picker:not([hidden]), .discuss-context-menu:not([hidden]), .discuss-send-menu:not([hidden]), .discuss-history-menu:not([hidden]), .discuss-prompt-context:not([hidden]), .research-mention-menu:not([hidden]), .chat-skill-menu:not([hidden]), .message-bubble-actions > details[open], .chat-save-menu[open]')) return;
    event.preventDefault();
    toggleAgents();
  }, true);
  sync();
  return { toggleAgents, openAgents };
}
