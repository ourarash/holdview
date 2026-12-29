import {Schema} from "./vendor/pm/prosemirror-model.js";
import {EditorState, TextSelection} from "./vendor/pm/prosemirror-state.js";
import {EditorView} from "./vendor/pm/prosemirror-view.js";
import {keymap} from "./vendor/pm/prosemirror-keymap.js";
import {history, undo, redo, closeHistory} from "./vendor/pm/prosemirror-history.js";
import {baseKeymap, toggleMark} from "./vendor/pm/prosemirror-commands.js";
import {inputRules, wrappingInputRule, textblockTypeInputRule} from "./vendor/pm/prosemirror-inputrules.js";
import {splitListItem, liftListItem, sinkListItem} from "./vendor/pm/prosemirror-schema-list.js";
import {
  schema as mdBaseSchema,
  MarkdownParser,
  MarkdownSerializer,
  defaultMarkdownParser,
  defaultMarkdownSerializer,
} from "./vendor/pm/prosemirror-markdown.js";

// Extend ProseMirror's standard Markdown schema with atomic inline @file / $skill pills.
const schema = new Schema({
  nodes: mdBaseSchema.spec.nodes.addBefore("text", "mention", {
    group: "inline",
    inline: true,
    atom: true,
    attrs: {token: {}, kind: {}, path: {}},
    leafText: node => node.attrs.token,
    toDOM: node => ["span", {"class": "chat-inline-mention", "data-mention-kind": node.attrs.kind}, node.attrs.token],
  }),
  marks: mdBaseSchema.spec.marks,
});

const mdParser = new MarkdownParser(schema, defaultMarkdownParser.tokenizer, defaultMarkdownParser.tokens);
const mdSerializer = new MarkdownSerializer(
  {
    ...defaultMarkdownSerializer.nodes,
    mention(state, node) {
      state.write(node.attrs.token);
    },
  },
  defaultMarkdownSerializer.marks,
);

const serializeDoc = doc => {
  let out = mdSerializer.serialize(doc).replace(/\u00a0/g, " ");
  const lastBlock = doc.lastChild;
  const lastLeaf = lastBlock?.isTextblock ? lastBlock.lastChild : null;
  if (lastLeaf?.isText && / $/.test(lastLeaf.text) && !/ $/.test(out)) out += " ";
  return out;
};

const LOOKS_LIKE_MARKDOWN = /(^|\n)\s*(#{1,6}\s|[-*+]\s|\d+\.\s|>\s|```)|\*\*[^*\n]+\*\*|`[^`\n]+`/m;

function parseToDoc(value) {
  const text = String(value ?? "");
  if (!text) return schema.node("doc", null, [schema.node("paragraph")]);
  try {
    let parsed = mdParser.parse(text);
    if (!parsed || !parsed.childCount) return schema.node("doc", null, [schema.node("paragraph")]);
    if (/[^\n] $/.test(text) && parsed.lastChild?.isTextblock) {
      const last = parsed.lastChild;
      const lastInline = last.lastChild;
      if (lastInline?.isText && !/ $/.test(lastInline.text)) {
        const merged = schema.text(lastInline.text + " ", lastInline.marks);
        const updated = last.copy(last.content.replaceChild(last.childCount - 1, merged));
        parsed = parsed.copy(parsed.content.replaceChild(parsed.childCount - 1, updated));
      } else if (!lastInline?.isText) {
        const updated = last.copy(last.content.append(schema.text(" ")));
        parsed = parsed.copy(parsed.content.replaceChild(parsed.childCount - 1, updated));
      }
    }
    return parsed;
  } catch {
    return schema.node("doc", null, [schema.node("paragraph", null, text ? [schema.text(text)] : null)]);
  }
}

function buildInputRules() {
  const rules = [];
  if (schema.nodes.bullet_list) rules.push(wrappingInputRule(/^\s*([-+*])\s$/, schema.nodes.bullet_list));
  if (schema.nodes.ordered_list) rules.push(wrappingInputRule(/^(\d+)\.\s$/, schema.nodes.ordered_list, m => ({order: +m[1]}), (m, n) => n.childCount + n.attrs.order === +m[1]));
  if (schema.nodes.blockquote) rules.push(wrappingInputRule(/^\s*>\s$/, schema.nodes.blockquote));
  if (schema.nodes.heading) rules.push(textblockTypeInputRule(/^(#{1,3})\s$/, schema.nodes.heading, m => ({level: m[1].length})));
  if (schema.nodes.code_block) rules.push(textblockTypeInputRule(/^```$/, schema.nodes.code_block));
  return inputRules({rules});
}

function insertHardBreak(state, dispatch) {
  const hb = schema.nodes.hard_break;
  if (!hb) return false;
  if (dispatch) dispatch(state.tr.replaceSelectionWith(hb.create()).scrollIntoView());
  return true;
}

// Keep the existing textarea as the form value (serialized as clean Markdown).
// ProseMirror provides rich-text editing (bold, italic, code, lists, headings,
// blockquotes), inline atomic @file/$skill mentions, clipboard handling and history.
export function setupMentionEditor(input) {
  if (input.mentionEditor) return input.mentionEditor;
  const groups = new Map();
  const keyHandlers = [];
  const pasteHandlers = [];
  const host = document.createElement("div");
  host.className = "chat-mention-editor-host";
  input.before(host);
  const valueProperty = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value");
  const nativeValue = () => valueProperty.get.call(input);
  const writeValue = value => valueProperty.set.call(input, value);
  const initial = nativeValue();
  const style = getComputedStyle(input);

  const plugins = [
    history(),
    buildInputRules(),
    keymap({
      "Mod-z": undo,
      "Mod-y": redo,
      "Mod-Shift-z": redo,
      "Mod-b": toggleMark(schema.marks.strong),
      "Mod-i": toggleMark(schema.marks.em),
      "Mod-e": toggleMark(schema.marks.code),
      "Tab": sinkListItem(schema.nodes.list_item),
      "Shift-Tab": liftListItem(schema.nodes.list_item),
    }),
    keymap(baseKeymap),
  ];

  const view = new EditorView(host, {
    state: EditorState.create({schema, doc: parseToDoc(initial), plugins}),
    attributes: {
      id: input.id + "Editor",
      role: "textbox",
      "aria-label": input.getAttribute("aria-label") || "Message",
      "aria-multiline": "true",
      "aria-placeholder": input.placeholder,
      "class": "chat-inline-editor",
      "data-placeholder": input.placeholder,
    },
    dispatchTransaction(tr) {
      view.updateState(view.state.apply(tr));
      if (tr.docChanged) {
        normalize();
        writeValue(serializeDoc(view.state.doc));
        input.dispatchEvent(new Event("input", {bubbles: true}));
      }
    },
    nodeViews: {
      mention(node, editor, getPos) {
        const dom = document.createElement("span");
        dom.className = "chat-inline-mention " + (node.attrs.kind === "skill" ? "chat-skill-chip" : "chat-mention-chip");
        dom.contentEditable = "false";
        dom.dataset.mentionKind = node.attrs.kind;
        dom.title = node.attrs.path;
        const label = document.createElement("span");
        label.textContent = node.attrs.token;
        const remove = document.createElement("button");
        remove.type = "button";
        remove.tabIndex = -1;
        remove.textContent = "×";
        remove.setAttribute("aria-label", "Remove " + node.attrs.token);
        remove.dataset[node.attrs.kind === "skill" ? "removeSkill" : "removeMention"] = "";
        remove.onmousedown = event => event.preventDefault();
        remove.onclick = event => {
          event.preventDefault();
          event.stopPropagation();
          const pos = getPos();
          editor.dispatch(closeHistory(editor.state.tr).delete(pos, pos + node.nodeSize));
          editor.focus();
        };
        dom.append(label, remove);
        return {dom, stopEvent: event => event.target === remove};
      },
    },
    handlePaste(editor, event) {
      for (const handler of pasteHandlers) if (handler(event)) return true;
      const text = event.clipboardData?.getData("text/plain");
      if (text == null) return false;
      if (LOOKS_LIKE_MARKDOWN.test(text)) {
        event.preventDefault();
        const doc = parseToDoc(text);
        const tr = editor.state.tr.replaceSelection(doc.slice(0, doc.content.size));
        editor.dispatch(tr.scrollIntoView());
        return true;
      }
      event.preventDefault();
      editor.dispatch(editor.state.tr.insertText(text));
      return true;
    },
    handleKeyDown(editor, event) {
      for (const handler of keyHandlers) handler(event);
      if (event.defaultPrevented) return true;
      if (event.key === "Enter" && event.shiftKey) {
        if (splitListItem(schema.nodes.list_item)(editor.state, editor.dispatch)) return true;
        if (insertHardBreak(editor.state, editor.dispatch)) return true;
        return true;
      }
      if (event.isComposing || !editor.state.selection.empty || !["Backspace", "Delete"].includes(event.key)) return false;
      const {$from} = editor.state.selection;
      const node = event.key === "Backspace" ? $from.nodeBefore : $from.nodeAfter;
      if (node?.type.name !== "mention") return false;
      const from = event.key === "Backspace" ? $from.pos - node.nodeSize : $from.pos;
      editor.dispatch(closeHistory(editor.state.tr).delete(from, from + node.nodeSize));
      return true;
    },
    clipboardTextSerializer: slice => {
      const wrap = schema.node("doc", null, slice.content);
      return serializeDoc(wrap);
    },
  });
  for (const name of ["font", "lineHeight", "padding", "minHeight", "maxHeight", "border", "borderRadius", "background", "color"])
    view.dom.style[name] = style[name];
  input.classList.add("chat-input-source");
  input.tabIndex = -1;
  input.setAttribute("aria-hidden", "true");
  input.removeAttribute("aria-label");

  // Offset helpers map between visible flat text (with @file/$skill tokens) and doc positions.
  function walkLeaves(cb) {
    let seenBlock = false;
    view.state.doc.descendants((node, pos) => {
      if (node.isTextblock) {
        if (seenBlock) cb(null, pos, "\n");
        seenBlock = true;
      } else if (node.isText) {
        cb(node, pos, node.text);
      } else if (node.type.name === "mention") {
        cb(node, pos, node.attrs.token);
      } else if (node.type.name === "hard_break") {
        cb(node, pos, "\n");
      }
      return true;
    });
  }
  function toDoc(offset, end = false) {
    let text = 0, result = null;
    walkLeaves((node, pos, chunk) => {
      const length = chunk.length;
      if (result === null && offset >= text && offset <= text + length) {
        if (!node) result = pos;
        else if (node.isText) result = pos + offset - text;
        else result = pos + (offset === text + length || (end && offset > text) ? node.nodeSize : 0);
      }
      text += length;
    });
    if (result !== null) return Math.min(result, view.state.doc.content.size);
    if (offset === 0) return Math.min(1, view.state.doc.content.size);
    return Math.max(1, view.state.doc.content.size - 1);
  }
  function toText(targetPos) {
    let result = 0;
    walkLeaves((node, pos, chunk) => {
      if (pos < targetPos) {
        result += node?.isText ? Math.min(targetPos - pos, chunk.length) : chunk.length;
      }
    });
    return result;
  }
  function normalize() {
    const candidates = [...groups.values()].flat().sort((a, b) => b.token.length - a.token.length);
    if (!candidates.length) return;
    const changes = [];
    view.state.doc.descendants((node, pos) => {
      if (!node.isText) return;
      let start = 0;
      while (start < node.text.length) {
        const candidate = candidates.find(c => {
          if (!node.text.startsWith(c.token, start)) return false;
          if (start > 0 && /[\w\\$@]/.test(node.text[start - 1])) return false;
          const endOffset = start + c.token.length;
          const nextChar = endOffset < node.text.length ? node.text[endOffset] : (view.state.doc.resolve(pos + endOffset).nodeAfter?.text?.[0] || "");
          return /[\s.,;:!?)\]]/.test(nextChar);
        });
        if (candidate) {
          changes.push({from: pos + start, to: pos + start + candidate.token.length, candidate});
          start += candidate.token.length;
        } else start++;
      }
    });
    if (!changes.length) return;
    const tr = view.state.tr;
    for (const change of changes.sort((a, b) => b.from - a.from))
      tr.replaceWith(change.from, change.to, schema.nodes.mention.create(change.candidate));
    view.updateState(view.state.apply(tr.setMeta("addToHistory", false)));
  }
  function setText(value) {
    value = String(value ?? "");
    if (serializeDoc(view.state.doc) === value) return;
    const doc = parseToDoc(value);
    const endPos = Math.max(1, doc.content.size - 1);
    const sel = TextSelection.near(doc.resolve(Math.min(endPos, doc.content.size)), -1);
    view.updateState(EditorState.create({schema, doc, plugins: view.state.plugins, selection: sel}));
    normalize();
    const saved = serializeDoc(view.state.doc);
    writeValue(value.endsWith(" ") && !saved.endsWith(" ") ? saved + " " : saved);
    input.dispatchEvent(new Event("change", {bubbles: true}));
  }
  Object.defineProperty(input, "value", {get: () => serializeDoc(view.state.doc), set: setText});
  Object.defineProperty(input, "selectionStart", {
    get: () => toText(view.state.selection.from),
    set: value => input.setSelectionRange(value, input.selectionEnd),
  });
  Object.defineProperty(input, "selectionEnd", {
    get: () => toText(view.state.selection.to),
    set: value => input.setSelectionRange(input.selectionStart, value),
  });
  input.setSelectionRange = (start, end = start) => {
    const from = Math.min(toDoc(start), view.state.doc.content.size);
    const to = Math.min(toDoc(end, true), view.state.doc.content.size);
    try {
      view.dispatch(view.state.tr.setSelection(TextSelection.near(view.state.doc.resolve(from))));
      if (to !== from) {
        view.dispatch(view.state.tr.setSelection(TextSelection.between(view.state.doc.resolve(from), view.state.doc.resolve(to))));
      }
    } catch {}
  };
  input.setRangeText = (replacement, start = input.selectionStart, end = input.selectionEnd) => {
    const tr = view.state.tr.insertText(replacement, toDoc(start), toDoc(end, true));
    view.dispatch(tr.scrollIntoView());
  };
  input.focus = () => view.focus();
  view.dom.addEventListener("blur", () => input.dispatchEvent(new FocusEvent("blur")));
  input.addEventListener("input", () => {
    // Browser autofill and existing integrations can still write the form field.
    if (nativeValue() !== serializeDoc(view.state.doc)) setText(nativeValue());
  });
  view.dom.addEventListener("input", event => {
    if (event.isComposing || view.composing) return;
    queueMicrotask(() => input.dispatchEvent(new Event("input", {bubbles: true})));
  });
  const syncAttributes = () => {
    view.setProps({editable: () => !input.disabled && !input.readOnly});
    view.dom.setAttribute("aria-disabled", String(input.disabled));
    view.dom.dataset.placeholder = input.placeholder;
    for (const name of ["aria-expanded", "aria-controls", "aria-autocomplete", "aria-activedescendant"]) {
      if (input.hasAttribute(name)) view.dom.setAttribute(name, input.getAttribute(name));
      else view.dom.removeAttribute(name);
    }
  };
  new MutationObserver(syncAttributes).observe(input, {
    attributes: true,
    attributeFilter: ["disabled", "readonly", "placeholder", "aria-expanded", "aria-controls", "aria-autocomplete", "aria-activedescendant"],
  });
  syncAttributes();
  input.mentionEditor = {
    view,
    setMentions(group, mentions) { groups.set(group, mentions); normalize(); },
    mentions() {
      const items = [];
      view.state.doc.descendants(node => {
        if (node.type.name === "mention") items.push(node.attrs);
      });
      return items;
    },
    textBeforeCursor() {
      const sel = view.state.selection;
      if (!sel.empty) return null;
      const {$from} = sel;
      return $from.parent.textBetween(0, $from.parentOffset, "", node => node.attrs.token || "");
    },
    replaceBeforeCursor(deleteBefore, replacement, suffixRegex = null) {
      const sel = view.state.selection;
      if (!sel.empty) return;
      const {$from} = sel;
      const from = Math.max($from.start(), $from.pos - deleteBefore);
      let to = $from.pos;
      if (suffixRegex) {
        const after = $from.parent.textBetween($from.parentOffset, $from.parent.content.size, "", node => node.attrs.token || "");
        const m = after.match(suffixRegex);
        if (m) to = Math.min($from.end(), $from.pos + m[0].length);
      }
      const tr = view.state.tr.insertText(replacement, from, to).scrollIntoView();
      view.dispatch(tr);
    },
    onKeyDown(handler) { keyHandlers.push(handler); input.addEventListener("keydown", handler); },
    onPaste(handler) { pasteHandlers.push(handler); input.addEventListener("paste", handler); },
    focus: () => view.focus(),
  };
  return input.mentionEditor;
}
