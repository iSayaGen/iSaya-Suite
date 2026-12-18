// The editor of the Page: CodeMirror with Live Preview, on the bytes of one file (decision 0003). Knows nothing of the server.
//
// EDITOR_KEYS                   the keys CodeMirror gives: what the shortcut list shows, and a test holds this list to the real keymap
// editorExtensions(base, opts)  everything but the view, so tests can use a real EditorState. opts: {live, save, done, onUpdate, margins, extensions}
// createEditor(parent, base, opts)   an EditorView in `parent`; opts.state: go on with this state, which an editor left before
// blockAt(state, pos)           {end, inside}: the end of the block around pos, and whether pos lies in a block at all
// newBlock, continueMarkup      commands, exported for the tests
import {EditorSelection, EditorState, EditorView, GFM, Language, Prec, Text, commonmarkLanguage, defaultKeymap, deleteMarkupBackward, drawSelection, dropCursor,
  history, historyKeymap, indentWithTab, insertNewlineContinueMarkupCommand, insertNewlineKeepIndent, keymap, search, searchKeymap,
  } from "../vendor/isaya-vendor.js";
import {byteExtensions} from "./editor-bytes.js";
import {frontEnd} from "./live-model.js";
import {livePreview} from "./live-preview.js";
import {fullTree, nextBlock, prevBlock} from "./structure.js";
import {WikiLink} from "./markdown.js";

// commonmarkLanguage for its language data: toggleComment and the list commands look for that. The same extensions as `parser` in
// markdown.js, so the editor and the read view agree on every block.
export const markdownLanguage = new Language(commonmarkLanguage.data, commonmarkLanguage.parser.configure([GFM, WikiLink]), [], "markdown");

// Left out of the default keymaps:
//   Mod-Alt-\ and Mod-Alt-g: on a German keyboard AltGr is Ctrl+Alt, so AltGr+ß, the way to type \, would run a command instead.
//   Ctrl-m: switches Tab off without showing it, and Tab belongs to the editor.
const LEFT_OUT = new Set(["Mod-Alt-\\", "Mod-Alt-g", "Ctrl-m"]);
const bound = list => list.filter(binding => !LEFT_OUT.has(binding.key));

// Enter with a list or a quote: CodeMirror's continuation, without what it does to bytes the user did not touch. It renumbers the list
// below, and takes trailing spaces in front of the cursor away; neither is what a person asked for with Enter.
export function continueMarkup({state, dispatch}) {
  if (state.selection.ranges.length > 1) return false;
  const pos = state.selection.main.head;
  const line = state.doc.lineAt(pos);
  let tr = null;
  insertNewlineContinueMarkupCommand({nonTightLists: false})({state, dispatch: found => { tr = found; }});
  if (!tr) return false;
  const changes = [];
  let moved = 0;
  tr.changes.iterChanges((fromA, toA, fromB, toB, inserted) => {
    if (fromA > line.to) return; // a renumbered line below
    const gone = state.sliceDoc(fromA, toA);
    const trailing = toA === pos && inserted.lines > 1 && !gone.trim() && state.sliceDoc(line.from, fromA).trim();
    if (trailing) moved = gone.length;
    changes.push({from: trailing ? toA : fromA, to: toA, insert: inserted});
  }, true);
  dispatch(state.update({changes, selection: EditorSelection.cursor(tr.newSelection.main.head + moved), scrollIntoView: true, userEvent: "input"}));
  return true;
}

// The block around a position: {end, inside}. `end` is the end of its last line, and for a position between blocks the end of that line.
// `inside` says the position lies in a block (front matter, or a top-level node of the tree) and not in the gap between two blocks.
// Lists, quotes, fenced code and tables are one block each. Used by Shift+Enter and by the inserts.
export function blockAt(state, head) {
  const {doc} = state;
  const front = frontEnd(doc);
  if (head <= front) return {end: front, inside: true};
  let end = doc.lineAt(head).to;
  let inside = false;
  for (let node = fullTree(state).topNode.firstChild; node; node = node.nextSibling) {
    if (node.from <= head && head <= node.to) {
      end = doc.lineAt(node.to).to;
      inside = true;
    }
  }
  return {end, inside};
}

// Shift+Enter: out of this block, into an empty one below it, with a blank line between. Lists and quotes count as one block.
export function newBlock({state, dispatch}) {
  const {doc} = state;
  const {end} = blockAt(state, state.selection.main.head);
  const next = end < doc.length ? doc.lineAt(end + 1) : null;
  const atFinalBreak = next?.number === doc.lines && !next.text;
  const breaks = atFinalBreak ? 1 : next?.text.trim() ? 3 : 2;
  const at = atFinalBreak ? doc.length : end;
  const cursor = atFinalBreak ? at + 1 : at + 2;
  dispatch(state.update({changes: {from: at, insert: Text.of(Array(breaks + 1).fill(""))}, selection: {anchor: cursor}, scrollIntoView: true, userEvent: "input"}));
  return true;
}

export const EDITOR_KEYS = [
  {keys: "Ctrl Z", cm: ["Mod-z"], text: "Undo"},
  {keys: "Ctrl Y", cm: ["Mod-y"], text: "Redo"},
  {keys: "Ctrl F", cm: ["Mod-f"], text: "Find and replace"},
  {keys: "F3", cm: ["F3"], text: "Next match"},
  {keys: "Shift F3", cm: ["F3"], text: "Previous match"},
  {keys: "Ctrl D", cm: ["Mod-d"], text: "Select the next match"},
  {keys: "Alt ↑ / ↓", cm: ["Alt-ArrowUp", "Alt-ArrowDown"], text: "Move the line"},
  {keys: "Shift Alt ↑ / ↓", cm: ["Shift-Alt-ArrowUp", "Shift-Alt-ArrowDown"], text: "Copy the line"},
  {keys: "Ctrl Shift K", cm: ["Shift-Mod-k"], text: "Delete the line"},
  {keys: "Ctrl /", cm: ["Mod-/"], text: "Comment"},
  {keys: "Tab", cm: ["Tab"], text: "Indent"},
  {keys: "Shift Tab", cm: ["Tab"], text: "Indent less"},
];

export function editorKeymap(save = () => true, done = () => true) {
  return [
    {key: "Mod-s", run: save, preventDefault: true, scope: "editor search-panel"},
    {key: "Alt-Enter", run: done, preventDefault: true, scope: "editor search-panel"}, // not Ctrl Enter: CodeMirror puts a blank line in with that
    {key: "Shift-Enter", run: newBlock},
    // Windows has no default on Ctrl ↑ / ↓ (CodeMirror's page up and down are for macOS only). Never Ctrl+Alt: that is AltGr on a German keyboard.
    {key: "Ctrl-ArrowUp", run: prevBlock, preventDefault: true},
    {key: "Ctrl-ArrowDown", run: nextBlock, preventDefault: true},
    {key: "Enter", run: continueMarkup},
    {key: "Enter", run: insertNewlineKeepIndent},
    {key: "Backspace", run: deleteMarkupBackward},
    indentWithTab,
    ...bound(historyKeymap),
    ...bound(searchKeymap),
    ...bound(defaultKeymap),
  ];
}

export function editorExtensions(base, {live, save, done, onUpdate = () => {}, margins = () => null, extensions = []}) {
  return [
    byteExtensions(base),
    markdownLanguage,
    history(),
    EditorState.allowMultipleSelections.of(true),
    EditorView.lineWrapping,
    EditorView.darkTheme.of(true),
    EditorView.contentAttributes.of({"aria-label": "Markdown source"}),
    drawSelection(),
    dropCursor(),
    search({top: true}),
    Prec.high(keymap.of(editorKeymap(save, done))),
    livePreview(live),
    EditorView.updateListener.of(onUpdate),
    EditorView.scrollMargins.of(margins),
    extensions,
  ];
}

export function createEditor(parent, base, options) {
  const view = new EditorView({parent, state: options.state ?? EditorState.create({doc: base.doc, extensions: editorExtensions(base, options)})});
  // keys.js listens on the window and cannot see what the editor did with a key, so Ctrl Shift K would also count as Ctrl K, and Esc in
  // the search panel would also leave Edit. What the editor handled ends here.
  view.dom.addEventListener("keydown", e => { if (e.defaultPrevented) e.stopPropagation(); });
  return view;
}
