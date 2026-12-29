const readers = new WeakMap();

export function registerPassageReader(element, source) {
  if (element && source.path) readers.set(element, source);
}

function readerFor(node) {
  let element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
  if (element?.closest("button,input,textarea,select,[contenteditable]")) return null;
  while (element && !readers.has(element)) element = element.parentElement;
  return element;
}

function sameRange(a, b) {
  return a && b && a.startContainer === b.startContainer && a.startOffset === b.startOffset &&
    a.endContainer === b.endContainer && a.endOffset === b.endOffset;
}

export function setupPassageActions(ask) {
  const action = document.createElement("button");
  action.type = "button";
  action.className = "pill-btn passage-action";
  action.textContent = "Ask about this passage";
  action.hidden = true;
  document.body.append(action);

  let choice, dismissedRange, frame, selecting = false;
  function hide(dismiss = false) {
    if (dismiss && choice) dismissedRange = choice.range;
    choice = null;
    action.hidden = true;
  }
  function sync() {
    frame = null;
    if (selecting) return;
    const selection = window.getSelection();
    if (!selection?.rangeCount || selection.isCollapsed) {
      if (document.activeElement !== action || !choice?.root.isConnected) {
        dismissedRange = null;
        hide();
      }
      return;
    }
    const root = readerFor(selection.anchorNode);
    const dialog = root?.closest("dialog");
    if (!root || readerFor(selection.focusNode) !== root ||
        (dialog && !dialog.open) || (!dialog && document.querySelector("dialog[open]"))) {
      hide();
      return;
    }
    const range = selection.getRangeAt(0);
    const text = selection.toString().trim();
    if (!text || sameRange(range, dismissedRange)) {
      hide();
      return;
    }
    dismissedRange = null;
    const viewport = window.visualViewport;
    const pane = (dialog || root.closest(".main-area"))?.getBoundingClientRect();
    const left = Math.max(viewport?.offsetLeft || 0, pane?.left || 0);
    const right = Math.min((viewport?.offsetLeft || 0) + (viewport?.width ?? innerWidth), pane?.right ?? innerWidth);
    const top = Math.max(viewport?.offsetTop || 0, pane?.top || 0);
    const bottom = Math.min((viewport?.offsetTop || 0) + (viewport?.height ?? innerHeight), pane?.bottom ?? innerHeight);
    const visibleRects = [...range.getClientRects()].filter((r) => r.width && r.height &&
      r.bottom > top && r.top < bottom && r.right > left && r.left < right);
    if (!visibleRects.length) {
      hide();
      return;
    }

    choice = { root, dialog, source: readers.get(root), range: range.cloneRange(), text };
    const parent = dialog || document.body;
    if (action.parentElement !== parent) parent.append(action);
    action.hidden = false;
    const gap = 6, width = action.offsetWidth, height = action.offsetHeight;
    const below = visibleRects.at(-1).bottom + gap;
    const fitsBelow = below + height <= bottom - gap;
    const anchor = fitsBelow ? visibleRects.at(-1) : visibleRects[0];
    const y = fitsBelow ? below : anchor.top - height - gap;
    action.style.left = Math.max(left + gap, Math.min(anchor.left, right - width - gap)) + "px";
    action.style.top = Math.max(top + gap, Math.min(y, bottom - height - gap)) + "px";
  }
  function schedule() {
    if (frame == null) frame = requestAnimationFrame(sync);
  }
  document.addEventListener("selectionchange", schedule);
  window.addEventListener("scroll", schedule, true);
  window.addEventListener("resize", schedule);
  window.visualViewport?.addEventListener("resize", schedule);
  window.visualViewport?.addEventListener("scroll", schedule);
  document.addEventListener("pointerdown", (event) => {
    if (event.target === action) {
      event.preventDefault();
      return;
    }
    const inReader = Boolean(readerFor(event.target));
    hide(!inReader);
    if (inReader) dismissedRange = null;
    selecting = event.pointerType === "mouse" && event.button === 0;
  }, true);
  for (const eventName of ["pointerup", "pointercancel"]) {
    document.addEventListener(eventName, () => {
      selecting = false;
      schedule();
    }, true);
  }
  document.addEventListener("keydown", (event) => {
    if (action.hidden || !choice || event.defaultPrevented) return;
    const focused = document.activeElement;
    if (focused !== action && focused !== document.body && !choice.root.contains(focused) &&
        !choice.dialog?.contains(focused)) return;
    if (event.key === "Escape") {
      event.preventDefault();
      hide(true);
    } else if (event.key === "Tab" && !event.shiftKey && focused !== action) {
      event.preventDefault();
      action.focus({ preventScroll: true });
    }
  });
  action.addEventListener("click", () => {
    if (!choice?.root.isConnected || (choice.dialog && !choice.dialog.open)) return hide();
    const selected = choice;
    hide(true);
    ask(selected);
  });
}
