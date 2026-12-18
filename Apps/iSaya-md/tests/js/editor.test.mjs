// The commands and keys of the editor, on real EditorState objects: what each key does to the bytes.
import assert from "node:assert/strict";
import {test} from "node:test";

import {EditorState, ensureSyntaxTree, insertNewlineKeepIndent, toggleComment} from "../../static/vendor/isaya-vendor.js";
import {EDITOR_KEYS, continueMarkup, editorExtensions, editorKeymap, markdownLanguage, newBlock} from "../../static/js/editor.js";
import {openText, textToSave} from "../../static/js/editor-bytes.js";
import {parser} from "../../static/js/markdown.js";

const LIVE = {ctx: {}, final: html => html};

function open(text, cursor) {
  const base = openText(text);
  const state = EditorState.create({doc: base.doc, selection: {anchor: cursor ?? base.doc.length}, extensions: editorExtensions(base, {live: LIVE})});
  ensureSyntaxTree(state, state.doc.length, 1000);
  return state;
}

function run(state, command) {
  let next = state;
  const done = command({state, dispatch: tr => { next = tr.state; }});
  return {done, state: next, text: textToSave(next)};
}

const names = tree => {
  const found = [];
  tree.iterate({enter: node => { found.push(`${node.name}:${node.from}-${node.to}`); }});
  return found;
};

test("the editor's language reads a file as the read view's parser does", () => {
  const text = "# T\n\n- [ ] a\n- b [[x|y]]\n\n> [!NOTE] t\n> u\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```py\nx\n```\n\n~~s~~ <b>h</b>\n";
  assert.deepEqual(names(markdownLanguage.parser.parse(text)), names(parser.parse(text)));
});

test("the language data reaches the commands: a comment wraps in <!-- -->", () => {
  const state = open("text\n", 1);
  assert.equal(run(state, toggleComment).text, "<!-- text -->\n");
});

test("Enter after a list item continues the list", () => {
  assert.equal(run(open("- one"), continueMarkup).text, "- one\n- ");
  assert.equal(run(open("- [ ] one"), continueMarkup).text, "- [ ] one\n- [ ] ");
  assert.equal(run(open("> quote"), continueMarkup).text, "> quote\n> ");
  assert.equal(run(open("  - nested"), continueMarkup).text, "  - nested\n  - ");
});

test("Enter after a list item keeps a CRLF file CRLF", () => {
  assert.equal(run(open("- one\r\n- two\r\n", 5), continueMarkup).text, "- one\r\n- \r\n- two\r\n");
});

test("Enter in an ordered list numbers the new item, and never touches the lines below", () => {
  const {state, text} = run(open("1. one\n2. two\n3. three\n", 6), continueMarkup);
  assert.equal(text, "1. one\n2. \n2. two\n3. three\n");
  assert.equal(state.selection.main.head, 10);
});

test("Enter leaves spaces in front of the cursor alone", () => {
  const {state, text} = run(open("- one  "), continueMarkup);
  assert.equal(text, "- one  \n- ");
  assert.equal(state.selection.main.head, text.length);
});

test("Enter on an empty item ends the list: the person takes the marker away", () => {
  assert.equal(run(open("- one\n- "), continueMarkup).text, "- one\n");
});

test("Enter outside a list is left to the plain command", () => {
  assert.equal(run(open("text"), continueMarkup).done, false);
  assert.equal(run(open("```\ncode\n```\n", 8), continueMarkup).done, false);
});

test("the plain Enter only inserts: spaces around the cursor stay", () => {
  assert.equal(run(open("ab  cd", 3), insertNewlineKeepIndent).text, "ab \n cd");
  assert.equal(run(open("   ", 3), insertNewlineKeepIndent).text, "   \n   ");
  assert.equal(run(open("    code\r\n", 8), insertNewlineKeepIndent).text, "    code\r\n    \r\n");
});

test("Shift+Enter leaves a paragraph and starts a block below, with a blank line between", () => {
  const {state, text} = run(open("first\nsecond\n\nnext\n", 2), newBlock);
  assert.equal(text, "first\nsecond\n\n\n\nnext\n");
  assert.equal(state.doc.lineAt(state.selection.main.head).number, 4);
});

test("Shift+Enter at the end of a file", () => {
  assert.equal(run(open("para"), newBlock).text, "para\n\n");
  assert.equal(run(open("para\n", 2), newBlock).text, "para\n\n");
  assert.equal(run(open("para\r\n", 2), newBlock).text, "para\r\n\r\n");
});

test("Shift+Enter leaves a list and a code box as a whole", () => {
  const list = run(open("- one\n- two\n\nnext\n", 2), newBlock);
  assert.equal(list.text, "- one\n- two\n\n\n\nnext\n");
  assert.equal(list.state.doc.lineAt(list.state.selection.main.head).number, 4);
  const code = run(open("```\na\n\nb\n```\n\nnext\n", 5), newBlock);
  assert.equal(code.text, "```\na\n\nb\n```\n\n\n\nnext\n");
});

test("Shift+Enter above a block that follows at once keeps the two apart", () => {
  const {state, text} = run(open("# Title\nnext\n", 2), newBlock);
  assert.equal(text, "# Title\n\n\n\nnext\n");
  assert.equal(state.doc.lineAt(state.selection.main.head).number, 3);
});

test("Shift+Enter in front matter goes below it", () => {
  assert.equal(run(open("---\na: 1\n---\n\ntext\n", 5), newBlock).text, "---\na: 1\n---\n\n\n\ntext\n");
});

test("every key in the shortcut list is really bound", () => {
  const bound = new Set(editorKeymap().map(binding => binding.key));
  for (const {keys, cm} of EDITOR_KEYS) for (const key of cm) assert.ok(bound.has(key), `${keys}: ${key}`);
});

test("Alt Enter is Done, Ctrl S is Save, and Ctrl Enter keeps CodeMirror's own meaning", () => {
  const save = () => true;
  const done = () => true;
  const map = editorKeymap(save, done);
  const first = key => map.find(binding => binding.key === key);
  assert.equal(first("Mod-s").run, save);
  assert.equal(first("Alt-Enter").run, done);
  assert.equal(map.filter(binding => binding.key === "Alt-Enter").length, 1, "it takes no key CodeMirror uses");
  assert.notEqual(first("Mod-Enter").run, done);
});

test("Shift keys in the list are real, through the binding's shift command", () => {
  const map = editorKeymap();
  assert.ok(map.find(binding => binding.key === "F3").shift);
  assert.ok(map.find(binding => binding.key === "Tab").shift);
});

test("AltGr keeps its signs: on a German keyboard it reports Ctrl+Alt", () => {
  const bound = editorKeymap().map(binding => binding.key);
  assert.ok(!bound.includes("Mod-Alt-\\"));
  assert.ok(!bound.includes("Mod-Alt-g"));
});

test("Tab stays with the editor, and Ctrl M cannot switch that off", () => {
  const bound = editorKeymap().map(binding => binding.key);
  assert.ok(bound.includes("Tab"));
  assert.ok(!bound.includes("Ctrl-m"));
});
