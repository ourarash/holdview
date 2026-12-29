import {schema, defaultMarkdownParser, defaultMarkdownSerializer} from "./vendor/pm/prosemirror-markdown.js";
import {EditorState} from "./vendor/pm/prosemirror-state.js";
import {EditorView} from "./vendor/pm/prosemirror-view.js";
import {keymap} from "./vendor/pm/prosemirror-keymap.js";
import {history, undo, redo} from "./vendor/pm/prosemirror-history.js";
import {baseKeymap, toggleMark, setBlockType, wrapIn, chainCommands} from "./vendor/pm/prosemirror-commands.js";
import {wrapInList, splitListItem, liftListItem, sinkListItem} from "./vendor/pm/prosemirror-schema-list.js";
import {inputRules, wrappingInputRule, textblockTypeInputRule} from "./vendor/pm/prosemirror-inputrules.js";
import {markdownSourceBlocks, serializeKeepingSource} from "./proseview-markdown.js";

// Use the document editor's existing Markdown stack and source-preserving saving.
export function setupInlineMarkdownEditor(input, label = "Description") {
  const required = input.required;
  input.required = false;
  input.setAttribute("aria-label", label + " Markdown");
  const root = document.createElement("div");
  root.className = "inline-markdown-editor";
  root.innerHTML = `<div class="editor-modes" role="group" aria-label="${label} format"><button type="button" data-mode="rich" aria-pressed="true">Rich text</button><button type="button" data-mode="source" aria-pressed="false">Markdown</button></div><div class="inline-markdown-tools" role="toolbar" aria-label="${label} formatting"></div><div class="inline-markdown-rich"></div>`;
  input.before(root);
  root.append(input);
  const host = root.querySelector(".inline-markdown-rich"), toolbar = root.querySelector("[role=toolbar]");
  const tools = [];
  let mode = "rich", disabled = false, original, initialDoc, sourceBlocks;
  const parse = (text) => {
    original = text;
    initialDoc = defaultMarkdownParser.parse(text);
    sourceBlocks = markdownSourceBlocks(defaultMarkdownParser.tokenizer, text, initialDoc, defaultMarkdownSerializer);
    return initialDoc;
  };
  const plugins = [
    inputRules({rules: [
      wrappingInputRule(/^\s*([-+*])\s$/, schema.nodes.bullet_list),
      wrappingInputRule(/^(\d+)\.\s$/, schema.nodes.ordered_list, (m) => ({order: +m[1]})),
      wrappingInputRule(/^>\s$/, schema.nodes.blockquote),
      textblockTypeInputRule(/^(#{1,6})\s$/, schema.nodes.heading, (m) => ({level: m[1].length})),
    ]}),
    history(),
    keymap({
      "Mod-z": undo, "Mod-Shift-z": redo, "Mod-y": redo,
      "Mod-b": toggleMark(schema.marks.strong), "Mod-i": toggleMark(schema.marks.em),
      "Mod-`": toggleMark(schema.marks.code),
      Enter: chainCommands(splitListItem(schema.nodes.list_item), baseKeymap.Enter),
      Tab: sinkListItem(schema.nodes.list_item), "Shift-Tab": liftListItem(schema.nodes.list_item),
    }), keymap(baseKeymap),
  ];
  const serialize = () => view.state.doc.eq(initialDoc) ? original : serializeKeepingSource(sourceBlocks, view.state.doc, defaultMarkdownSerializer);
  const view = new EditorView(host, {
    state: EditorState.create({doc: parse(input.value), plugins}),
    editable: () => !disabled,
    attributes: {role: "textbox", "aria-label": label, "aria-multiline": "true", spellcheck: "true"},
    handleKeyDown(_view, event) {
      if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
        event.preventDefault();
        if (!disabled) input.form.requestSubmit();
        return true;
      }
      return false;
    },
    dispatchTransaction(transaction) {
      view.updateState(view.state.apply(transaction));
      if (transaction.docChanged) {
        input.value = serialize();
        input.dispatchEvent(new Event("input", {bubbles: true}));
      }
      updateTools();
    },
  });
  if (required) {
    input.setAttribute("aria-required", "true");
    view.dom.setAttribute("aria-required", "true");
  }
  if (input.placeholder) view.dom.dataset.placeholder = input.placeholder;
  if (input.id) view.dom.id = input.id + "Rich";
  const commands = [
    ["Bold", "<b>B</b>", toggleMark(schema.marks.strong), schema.marks.strong],
    ["Italic", "<i>I</i>", toggleMark(schema.marks.em), schema.marks.em],
    ["Inline code", "&lt;/&gt;", toggleMark(schema.marks.code), schema.marks.code],
    ["Heading", "H2", setBlockType(schema.nodes.heading, {level: 2})],
    ["Paragraph", "¶", setBlockType(schema.nodes.paragraph)],
    ["Bullet list", "• List", wrapInList(schema.nodes.bullet_list)],
    ["Numbered list", "1. List", wrapInList(schema.nodes.ordered_list)],
    ["Quote", "❞", wrapIn(schema.nodes.blockquote)],
    ["Undo", "↶", undo], ["Redo", "↷", redo],
  ];
  for (const [name, html, command, mark] of commands) {
    const button = document.createElement("button");
    button.type = "button"; button.className = "editor-format-btn";
    button.setAttribute("aria-label", name); button.title = name; button.innerHTML = html;
    button.onmousedown = (event) => event.preventDefault();
    button.onclick = () => { if (!disabled) command(view.state, view.dispatch, view); view.focus(); };
    toolbar.append(button);
    tools.push({button, command, mark});
  }
  function updateTools() {
    for (const {button, command, mark} of tools) {
      button.disabled = disabled || !command(view.state);
      if (mark) {
        const {from, to, empty, $from} = view.state.selection;
        const active = empty ? mark.isInSet(view.state.storedMarks || $from.marks()) : view.state.doc.rangeHasMark(from, to, mark);
        button.setAttribute("aria-pressed", String(Boolean(active)));
      }
    }
  }
  const focus = () => mode === "rich" ? view.focus() : input.focus();
  const setValue = (text) => {
    input.value = text;
    if (view.isDestroyed) return;
    view.updateState(EditorState.create({doc: parse(text), plugins}));
    updateTools();
  };
  root.querySelectorAll("[data-mode]").forEach((button) => {
    button.onclick = () => {
      const next = button.dataset.mode;
      if (disabled || mode === next) return;
      if (next === "rich" && input.value !== serialize()) setValue(input.value);
      mode = next;
      input.required = required && next === "source";
      host.hidden = next !== "rich"; toolbar.hidden = next !== "rich"; input.hidden = next === "rich";
      root.querySelectorAll("[data-mode]").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      focus();
    };
  });
  input.hidden = true;
  updateTools();
  return {
    focus, setValue,
    setSaving(saving) {
      if (view.isDestroyed) return;
      disabled = saving; input.readOnly = saving;
      view.setProps({editable: () => !disabled});
      root.querySelectorAll("[data-mode]").forEach((button) => (button.disabled = saving));
      updateTools();
    },
    destroy: () => { if (!view.isDestroyed) view.destroy(); },
  };
}
