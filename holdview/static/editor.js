// Proseview's ProseMirror stack and lossless Markdown saving, hosted by Holdview.
import {
  schema,
  defaultMarkdownParser,
  defaultMarkdownSerializer,
} from "./vendor/pm/prosemirror-markdown.js";
import { Schema } from "./vendor/pm/prosemirror-model.js";
import { EditorState, TextSelection } from "./vendor/pm/prosemirror-state.js";
import { EditorView } from "./vendor/pm/prosemirror-view.js";
import { keymap } from "./vendor/pm/prosemirror-keymap.js";
import { history, undo, redo } from "./vendor/pm/prosemirror-history.js";
import {
  baseKeymap,
  toggleMark,
  setBlockType,
  wrapIn,
  chainCommands,
} from "./vendor/pm/prosemirror-commands.js";
import {
  wrapInList,
  splitListItem,
  liftListItem,
  sinkListItem,
} from "./vendor/pm/prosemirror-schema-list.js";
import {
  inputRules,
  wrappingInputRule,
  textblockTypeInputRule,
} from "./vendor/pm/prosemirror-inputrules.js";
import {
  markdownSourceBlocks,
  serializeKeepingSource,
} from "./proseview-markdown.js";

export function openEditor({ path, data, modal, esc, api, afterSave, toast }) {
  const plain = path.toLowerCase().endsWith(".txt");
  const plainSchema = new Schema({
    nodes: {
      doc: { content: "paragraph+" },
      paragraph: {
        content: "inline*",
        code: true,
        whitespace: "pre",
        parseDOM: [{ tag: "p" }, { tag: "div" }],
        toDOM: () => ["p", 0],
      },
      text: { group: "inline" },
      hard_break: {
        inline: true,
        group: "inline",
        selectable: false,
        parseDOM: [{ tag: "br" }],
        toDOM: () => ["br"],
        leafText: () => "\n",
      },
    },
    marks: {},
  });
  const original = data.content;
  let prefix = "",
    sourceBlocks = null,
    initialDoc = null,
    mode = "rich",
    dirty = false,
    view,
    saving = false;
  function parse(value) {
    if (plain)
      return plainSchema.node(
        "doc",
        null,
        value
          .split("\n")
          .map((line) =>
            plainSchema.node(
              "paragraph",
              null,
              line ? plainSchema.text(line) : null,
            ),
          ),
      );
    const head = /^(---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$))/.exec(value);
    prefix = head?.[0] || "";
    const body = value.slice(prefix.length),
      doc = defaultMarkdownParser.parse(body);
    sourceBlocks = markdownSourceBlocks(
      defaultMarkdownParser.tokenizer,
      body,
      doc,
      defaultMarkdownSerializer,
    );
    return doc;
  }
  const doc = parse(original);
  initialDoc = doc;
  modal(
    "Edit " + path,
    `<div class="document-editor"><div class="editor-topline"><div class="editor-modes" role="tablist" aria-label="Editor mode"><button type="button" role="tab" aria-selected="true" data-editor-mode="rich">${plain ? "Text" : "Rich text"}</button><button type="button" role="tab" aria-selected="false" data-editor-mode="source">Source</button></div><span id="editorWordCount" class="editor-word-count"></span><button type="button" class="editor-tool" data-editor-command="find" aria-label="Find and replace">Find / replace</button></div><div class="editor-format-bar" role="toolbar" aria-label="Text formatting">${(plain
      ? [
          ["undo", "Undo", "↶"],
          ["redo", "Redo", "↷"],
        ]
      : [
          ["undo", "Undo", "↶"],
          ["redo", "Redo", "↷"],
          ["bold", "Bold", "<b>B</b>"],
          ["italic", "Italic", "<i>I</i>"],
          ["code", "Inline code", "&lt;/&gt;"],
          ["h1", "Heading 1", "H1"],
          ["h2", "Heading 2", "H2"],
          ["paragraph", "Paragraph", "¶"],
          ["bullet", "Bullet list", "• List"],
          ["ordered", "Numbered list", "1. List"],
          ["quote", "Block quote", "❞"],
          ["link", "Insert link", "Link"],
        ]
    )
      .map(
        ([cmd, label, text]) =>
          `<button type="button" class="editor-format-btn" data-editor-command="${cmd}" aria-label="${label}" title="${label}">${text}</button>`,
      )
      .join(
        "",
      )}</div><div id="editorFindBar" class="editor-find-bar" hidden><input id="editorFind" aria-label="Find text" placeholder="Find text"><input id="editorReplace" aria-label="Replace with" placeholder="Replace with"><button type="button" data-editor-command="next">Next</button><button type="button" data-editor-command="replace">Replace</button><button type="button" data-editor-command="replace-all">Replace all</button><span id="editorFindStatus" role="status"></span></div><div id="editorLinkBar" class="editor-find-bar" hidden><input id="editorLink" aria-label="Link URL" placeholder="https://…"><button type="button" data-editor-command="apply-link">Apply link</button></div><p id="editorFrontmatterHint" class="editor-frontmatter-hint" ${prefix ? "" : "hidden"}>YAML frontmatter is preserved. Use Source to edit policy settings.</p><div id="proseEditorHost" class="prose-editor-host ${plain ? "plain-text-editor" : ""}"></div><textarea id="editorSource" class="editor-source" aria-label="File content" spellcheck="false" hidden></textarea><div class="editor-save-bar"><span id="editorSaveStatus" role="status">No unsaved changes</span><span class="editor-save-hint">⌘/Ctrl S to save · dated revisions · concurrent edits checked</span><button type="button" class="pill-btn" data-editor-command="cancel">Cancel</button><button type="button" class="primary-pill" id="editorSave" data-editor-command="save" disabled>Save changes</button></div><div id="editorError" role="alert"></div></div>`,
  );
  const $ = (s) => document.querySelector(s),
    dialog = $("#modal"),
    root = $(".document-editor");
  dialog.classList.add("editor-dialog");
  function content() {
    if (mode === "source") return $("#editorSource").value;
    if (plain)
      return view.state.doc.textBetween(
        0,
        view.state.doc.content.size,
        "\n",
        "\n",
      );
    if (
      view.state.doc.eq(initialDoc) &&
      prefix ===
        (/^(---\r?\n[\s\S]*?\r?\n---(?:\r?\n|$))/.exec(original)?.[0] || "")
    )
      return original;
    return (
      prefix +
      serializeKeepingSource(
        sourceBlocks,
        view.state.doc,
        defaultMarkdownSerializer,
      )
    );
  }
  function update() {
    dirty = content() !== original;
    $("#editorSave").disabled = !dirty || saving;
    $("#editorSaveStatus").textContent = saving
      ? "Saving…"
      : dirty
        ? "Unsaved changes"
        : "No unsaved changes";
    const text =
      mode === "source" ? $("#editorSource").value : view.state.doc.textContent;
    $("#editorWordCount").textContent =
      (text.trim().match(/\S+/g) || []).length.toLocaleString() + " words";
  }
  async function save() {
    if (saving || !dirty) return;
    saving = true;
    update();
    $("#editorError").textContent = "";
    try {
      await api("/api/files/save", {
        path,
        content: content(),
        hash: data.hash,
      });
      dirty = false;
      dialog.close();
      await afterSave(path);
      toast("Saved");
    } catch (error) {
      $("#editorError").textContent = error.message;
    } finally {
      saving = false;
      if (dialog.open) update();
    }
  }
  const bindings = {
    "Mod-z": undo,
    "Mod-y": redo,
    "Mod-Shift-z": redo,
    "Mod-s": () => {
      save();
      return true;
    },
    "Mod-f": () => {
      showFind();
      return true;
    },
  };
  if (plain)
    bindings.Enter = (state, dispatch) => {
      dispatch(state.tr.insertText("\n"));
      return true;
    };
  else
    Object.assign(bindings, {
      "Mod-b": toggleMark(schema.marks.strong),
      "Mod-i": toggleMark(schema.marks.em),
      "Mod-`": toggleMark(schema.marks.code),
      Enter: chainCommands(
        splitListItem(schema.nodes.list_item),
        baseKeymap.Enter,
      ),
      Tab: sinkListItem(schema.nodes.list_item),
      "Shift-Tab": liftListItem(schema.nodes.list_item),
    });
  const plugins = [history(), keymap(bindings), keymap(baseKeymap)];
  if (!plain)
    plugins.unshift(
      inputRules({
        rules: [
          wrappingInputRule(/^\s*([-+*])\s$/, schema.nodes.bullet_list),
          wrappingInputRule(
            /^(\d+)\.\s$/,
            schema.nodes.ordered_list,
            (match) => ({ order: +match[1] }),
          ),
          wrappingInputRule(/^>\s$/, schema.nodes.blockquote),
          textblockTypeInputRule(
            /^(#{1,6})\s$/,
            schema.nodes.heading,
            (match) => ({ level: match[1].length }),
          ),
        ],
      }),
    );
  view = new EditorView($("#proseEditorHost"), {
    state: EditorState.create({ doc, plugins }),
    attributes: {
      role: "textbox",
      "aria-label": "File content",
      "aria-multiline": "true",
      spellcheck: "true",
    },
    dispatchTransaction(tr) {
      view.updateState(view.state.apply(tr));
      update();
    },
  });
  function switchMode(next) {
    if (mode === next) return;
    if (next === "source") $("#editorSource").value = content();
    else {
      const nextDoc = parse($("#editorSource").value);
      view.dispatch(
        view.state.tr.replaceWith(
          0,
          view.state.doc.content.size,
          nextDoc.content,
        ),
      );
    }
    mode = next;
    $("#proseEditorHost").hidden = next === "source";
    $("#editorSource").hidden = next !== "source";
    root
      .querySelectorAll("[data-editor-mode]")
      .forEach((b) =>
        b.setAttribute("aria-selected", String(b.dataset.editorMode === next)),
      );
    root
      .querySelectorAll(".editor-format-btn")
      .forEach((b) => (b.disabled = next === "source"));
    update();
    (next === "source" ? $("#editorSource") : view).focus();
  }
  function matches() {
    const query = $("#editorFind").value.toLowerCase(),
      output = [];
    if (!query) return output;
    if (mode === "source") {
      const text = $("#editorSource").value.toLowerCase();
      for (
        let at = text.indexOf(query);
        at >= 0;
        at = text.indexOf(query, at + query.length)
      )
        output.push({ from: at, to: at + query.length });
    } else
      view.state.doc.descendants((node, pos) => {
        if (!node.isText) return;
        const text = node.text.toLowerCase();
        for (
          let at = text.indexOf(query);
          at >= 0;
          at = text.indexOf(query, at + query.length)
        )
          output.push({ from: pos + at, to: pos + at + query.length });
      });
    return output;
  }
  function showFind() {
    $("#editorFindBar").hidden = false;
    $("#editorFind").focus();
  }
  function findNext() {
    const all = matches();
    $("#editorFindStatus").textContent = all.length + " matches";
    if (!all.length) return;
    const end =
      mode === "source"
        ? $("#editorSource").selectionEnd
        : view.state.selection.to;
    const found = all.find((m) => m.from >= end) || all[0];
    if (mode === "source") {
      $("#editorSource").focus();
      $("#editorSource").setSelectionRange(found.from, found.to);
    } else
      view.dispatch(
        view.state.tr
          .setSelection(
            TextSelection.create(view.state.doc, found.from, found.to),
          )
          .scrollIntoView(),
      );
  }
  function replace(all) {
    let found = matches();
    if (!all) {
      const from =
        mode === "source"
          ? $("#editorSource").selectionStart
          : view.state.selection.from;
      const to =
        mode === "source"
          ? $("#editorSource").selectionEnd
          : view.state.selection.to;
      found = found.filter((m) => m.from === from && m.to === to);
    }
    const replacement = $("#editorReplace").value;
    if (mode === "source") {
      for (const m of found.reverse()) {
        $("#editorSource").setRangeText(replacement, m.from, m.to, "end");
      }
      update();
    } else {
      let tr = view.state.tr;
      for (const m of found.reverse())
        tr = tr.insertText(replacement, m.from, m.to);
      view.dispatch(tr);
    }
    $("#editorFindStatus").textContent = found.length + " replaced";
  }
  function discard() {
    return !dirty || window.confirm("Discard unsaved changes to " + path + "?");
  }
  root.addEventListener("mousedown", (e) => {
    if (e.target.closest(".editor-format-btn")) e.preventDefault();
  });
  root.addEventListener("click", (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    e.stopPropagation();
    if (button.dataset.editorMode) return switchMode(button.dataset.editorMode);
    const command = button.dataset.editorCommand;
    if (command === "save") return save();
    if (command === "cancel") {
      if (discard()) {
        dirty = false;
        dialog.close();
      }
      return;
    }
    if (command === "find") return showFind();
    if (command === "next") return findNext();
    if (command === "replace" || command === "replace-all")
      return replace(command === "replace-all");
    if (command === "link") {
      $("#editorLinkBar").hidden = false;
      $("#editorLink").focus();
      return;
    }
    if (command === "apply-link") {
      const href = $("#editorLink").value.trim();
      if (!/^(https?:\/\/|mailto:|#)/i.test(href)) {
        $("#editorError").textContent =
          "Use an HTTPS/HTTP link, mailto address or page anchor.";
        return;
      }
      toggleMark(schema.marks.link, { href })(view.state, view.dispatch);
      $("#editorLinkBar").hidden = true;
      view.focus();
      return;
    }
    const commands = {
      undo,
      redo,
      bold: !plain && toggleMark(schema.marks.strong),
      italic: !plain && toggleMark(schema.marks.em),
      code: !plain && toggleMark(schema.marks.code),
      h1: !plain && setBlockType(schema.nodes.heading, { level: 1 }),
      h2: !plain && setBlockType(schema.nodes.heading, { level: 2 }),
      paragraph: !plain && setBlockType(schema.nodes.paragraph),
      bullet: !plain && wrapInList(schema.nodes.bullet_list),
      ordered: !plain && wrapInList(schema.nodes.ordered_list),
      quote: !plain && wrapIn(schema.nodes.blockquote),
    };
    if (commands[command]) {
      commands[command](view.state, view.dispatch);
      view.focus();
    }
  });
  $("#editorSource").oninput = update;
  $("#editorSource").onkeydown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "s") {
      e.preventDefault();
      save();
    }
  };
  $("#editorFind").onkeydown = (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      findNext();
    }
  };
  function guardClick(e) {
    if (!dirty) return;
    const button = e.target.closest("button,a");
    if (!button || root.contains(button)) return;
    if (
      (!dialog.contains(button) || button.dataset.action === "close-modal") &&
      !discard()
    ) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }
  function cancel(e) {
    if (!discard()) e.preventDefault();
  }
  function beforeUnload(e) {
    if (dirty) {
      e.preventDefault();
      e.returnValue = "";
    }
  }
  function guardShortcut(e) {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k" && dirty) {
      if (!discard()) {
        e.preventDefault();
        e.stopImmediatePropagation();
      } else {
        dirty = false;
        dialog.close();
      }
    }
  }
  function guardBackdrop(e) {
    if (e.target === dialog && dirty && !discard()) {
      e.preventDefault();
      e.stopImmediatePropagation();
    }
  }
  document.addEventListener("click", guardClick, true);
  document.addEventListener("keydown", guardShortcut, true);
  dialog.addEventListener("click", guardBackdrop, true);
  dialog.addEventListener("cancel", cancel);
  window.addEventListener("beforeunload", beforeUnload);
  dialog.addEventListener(
    "close",
    () => {
      view.destroy();
      dialog.classList.remove("editor-dialog");
      document.removeEventListener("click", guardClick, true);
      document.removeEventListener("keydown", guardShortcut, true);
      dialog.removeEventListener("click", guardBackdrop, true);
      dialog.removeEventListener("cancel", cancel);
      window.removeEventListener("beforeunload", beforeUnload);
    },
    { once: true },
  );
  update();
  view.focus();
}
