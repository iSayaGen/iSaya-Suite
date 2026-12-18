// The promise of the editor: a save changes only the bytes the user changed. Each case runs a real EditorState and asserts the
// exact text that would be sent.
import assert from "node:assert/strict";
import {test} from "node:test";

import {EditorSelection, EditorState, deleteCharBackward, history, redo, undo} from "../../static/vendor/isaya-vendor.js";
import {baseOf, byteExtensions, docPos, eolOf, givesBack, isDirty, keptDisk, markSent, openText, refusal, reloadSpec, saved, textOffset, textToSave,
  unmarkSent} from "../../static/js/editor-bytes.js";

const FILES = {
  lf: {text: "one\ntwo\nthree\n", eol: "lf", at: 5, one: "one\ntXwo\nthree\n"},
  crlf: {text: "one\r\ntwo\r\nthree\r\n", eol: "crlf", at: 5, one: "one\r\ntXwo\r\nthree\r\n"},
  mixed: {text: "one\r\ntwo\nthree\rfour\n", eol: "mixed", at: 5, one: "one\r\ntXwo\nthree\rfour\n"},
  "no final newline": {text: "one\ntwo", eol: "lf", at: 5, one: "one\ntXwo"},
  "one line": {text: "one", eol: "none", at: 1, one: "oXne"},
  empty: {text: "", eol: "none", at: 0, one: "X"},
  "non-ASCII": {text: "käse 😀 ü\r\nзаметка\r\n", eol: "crlf", at: 8, one: "käse 😀 Xü\r\nзаметка\r\n"},
  "BOM stays out of the text": {text: "after a bom\n", eol: "lf", at: 1, one: "aXfter a bom\n"},
};

function open(text, extra = []) {
  const base = openText(text);
  return EditorState.create({doc: base.doc, extensions: [byteExtensions(base), history(), EditorState.allowMultipleSelections.of(true), extra]});
}

const apply = (state, spec) => state.update(spec).state;
function run(state, command) {
  let next = state;
  command({state, dispatch: tr => { next = tr.state; }});
  return next;
}

const paste = (state, text) => apply(state, {...state.replaceSelection(state.toText(text)), userEvent: "input.paste"});
const noBreakInLines = state => { for (const lines = state.doc.iterLines(); !lines.next().done;) assert.doesNotMatch(lines.value, /[\r\n]/); };

for (const [name, file] of Object.entries(FILES)) {
  test(`${name}: opens, gives back every byte, and a save without an edit sends them all`, () => {
    assert.equal(eolOf(file.text), file.eol);
    assert.equal(refusal({...file, readonly: false}), null);
    const state = open(file.text);
    noBreakInLines(state);
    assert.ok(givesBack(state));
    assert.equal(isDirty(state), false);
    assert.equal(textToSave(state), file.text);
  });

  test(`${name}: a one character edit changes one character`, () => {
    const state = apply(open(file.text), {changes: {from: file.at, insert: "X"}});
    assert.equal(isDirty(state), true);
    assert.equal(textToSave(state), file.one);
  });

  test(`${name}: an edit and its undo send the original again, and leave nothing to save`, () => {
    const state = run(apply(open(file.text), {changes: {from: file.at, insert: "X"}}), undo);
    assert.equal(isDirty(state), false);
    assert.equal(textToSave(state), file.text);
  });
}

test("a CRLF file with a pasted LF block: every new line ending is CRLF, and the cursor ends after the paste", () => {
  const state = paste(apply(open("one\r\ntwo\r\n"), {selection: {anchor: 3}}), "\nfirst\nsecond\n");
  noBreakInLines(state);
  assert.equal(textToSave(state), "one\r\nfirst\r\nsecond\r\n\r\ntwo\r\n");
  assert.equal(state.doc.lineAt(state.selection.main.head).number, 4);
});

test("an LF file with a pasted CRLF block loses the \\r, and the cursor still ends after the paste", () => {
  const state = paste(apply(open("one\ntwo\n"), {selection: {anchor: 3}}), "\r\nfirst\r\nlast");
  noBreakInLines(state);
  assert.equal(textToSave(state), "one\nfirst\nlast\ntwo\n");
  assert.equal(state.selection.main.head, "one\nfirst\nlast".length);
});

test("text with a lone CR or mixed breaks becomes the file's ending, in plain changes as well as in pastes", () => {
  for (const [file, want] of [["a\nb\n", "a\nx\ny\nz\nb\n"], ["a\r\nb\r\n", "a\r\nx\r\ny\r\nz\r\nb\r\n"]]) {
    const state = apply(open(file), {changes: {from: 2, insert: "x\ny\r\nz\r"}});
    noBreakInLines(state);
    assert.equal(textToSave(state), want);
  }
});

test("a filtered paste is one undo step, and undo gives the file back", () => {
  const pasted = paste(apply(open("one\r\ntwo\r\n"), {selection: {anchor: 3}}), "x\ny");
  assert.equal(textToSave(pasted), "onex\r\ny\r\ntwo\r\n");
  const state = run(pasted, undo);
  assert.equal(isDirty(state), false);
  assert.equal(textToSave(state), "one\r\ntwo\r\n");
  assert.equal(textToSave(run(state, redo)), "onex\r\ny\r\ntwo\r\n");
});

test("the filter keeps what the transaction said about itself", () => {
  const state = open("a\r\n");
  const tr = state.update({changes: {from: 0, insert: "x\ny"}, userEvent: "input.paste", scrollIntoView: true});
  assert.ok(tr.isUserEvent("input.paste"));
  assert.ok(tr.scrollIntoView);
  assert.equal(tr.state.doc.lines, 3);
});

test("several cursors with a line break each", () => {
  const start = apply(open("a\r\nb\r\n"), {selection: EditorSelection.create([EditorSelection.cursor(1), EditorSelection.cursor(3)])});
  const state = apply(start, start.replaceSelection("-\n-"));
  assert.equal(textToSave(state), "a-\r\n-\r\nb-\r\n-\r\n");
});

// ---- mixed line endings

const MIXED = "one\r\ntwo\nthree\rfour\n";

test("mixed: no \\r reaches the document", () => {
  const state = open(MIXED);
  assert.equal(state.doc.lines, 5);
  assert.equal(state.lineBreak, "\n");
  noBreakInLines(state);
});

test("mixed: a new line takes the most common ending, and the other lines keep theirs", () => {
  const start = open("one\r\ntwo\nthree\nfour\n");
  assert.equal(textToSave(apply(start, {changes: {from: 8, insert: "\n"}})), "one\r\ntwo\n\nthree\nfour\n");
  const crlfWins = open("a\r\nb\r\nc\n");
  assert.equal(crlfWins.lineBreak, "\r\n");
  assert.equal(textToSave(apply(crlfWins, {changes: {from: 1, insert: "\n"}})), "a\r\n\r\nb\r\nc\n");
});

test("mixed: joining two lines takes away that line ending, and only that one", () => {
  const backspace = run(apply(open(MIXED), {selection: {anchor: 4}}), deleteCharBackward);
  assert.equal(textToSave(backspace), "onetwo\nthree\rfour\n");
  const del = apply(open(MIXED), {changes: {from: 7, to: 8}});
  assert.equal(textToSave(del), "one\r\ntwothree\rfour\n");
});

test("mixed: undo brings back the exact line ending that was deleted", () => {
  const state = run(apply(open(MIXED), {changes: {from: 3, to: 8}}), undo);
  assert.equal(isDirty(state), false);
  assert.equal(textToSave(state), MIXED);
});

test("mixed: an edit after an undone deletion keeps every ending", () => {
  const undone = run(apply(open(MIXED), {changes: {from: 3, to: 8}}), undo);
  assert.equal(textToSave(apply(undone, {changes: {from: 0, insert: "X"}})), `X${MIXED}`);
});

test("mixed: retyping a selection keeps the endings of what stayed the same", () => {
  const state = apply(open(MIXED), {changes: {from: 0, to: 13, insert: "one\ntWo\nthree"}});
  assert.equal(textToSave(state), "one\r\ntWo\nthree\rfour\n");
});

test("mixed: a line moved by delete and insert stays correct line by line", () => {
  const state = apply(open(MIXED), {changes: [{from: 4, to: 8}, {from: 14, insert: "two\n"}]});
  assert.equal(textToSave(state).replace(/\r\n?/g, "\n"), "one\nthree\ntwo\nfour\n");
  assert.equal(textToSave(state), "one\r\nthree\rtwo\nfour\n");
});

test("mixed: lone CR only", () => {
  const state = open("a\rb\rc");
  assert.equal(state.lineBreak, "\r");
  assert.equal(textToSave(apply(state, {changes: {from: 1, insert: "\n"}})), "a\r\rb\rc");
});

test("a file with only one kind left after a save keeps working", () => {
  let state = open("a\nb\nc\r\n");
  state = apply(state, {changes: {from: 4, to: 6}});
  const text = textToSave(state);
  assert.equal(text, "a\nb\n");
  state = apply(state, {effects: [markSent.of(null)]});
  state = apply(state, {effects: [saved.of({text, doc: state.doc})]});
  assert.equal(textToSave(apply(state, {changes: {from: 0, insert: "X"}})), "Xa\nb\n");
});

// ---- the guard

test("a file whose reported line endings do not match its text is refused", () => {
  assert.match(refusal({text: "a\r\nb\n", eol: "lf", readonly: false}), /line endings/);
  assert.match(refusal({text: "a\nb\n", eol: "crlf", readonly: false}), /line endings/);
});

test("read-only and non-UTF-8 files are refused with their reason", () => {
  assert.match(refusal({text: "a", eol: "none", readonly: true, encoding: "utf-8"}), /read-only/);
  assert.match(refusal({text: "a", eol: "none", readonly: true, encoding: "other"}), /UTF-8/);
});

test("the guard says no when the document would not give the file back", () => {
  const base = openText("a\r\nb\r\n");
  const wrong = EditorState.create({doc: openText("a\r\nc\r\n").doc, extensions: byteExtensions(base)});
  assert.equal(givesBack(wrong), false);
  const mixed = openText(MIXED);
  const wrongMixed = EditorState.create({doc: openText("one\ntwo\n").doc, extensions: byteExtensions(mixed)});
  assert.equal(givesBack(wrongMixed), false);
});

test("textToSave refuses a document that does not match the tracked changes", () => {
  const base = openText("a\nb\n");
  const state = EditorState.create({doc: openText("a\nc\n").doc, extensions: byteExtensions(base)});
  assert.equal(textToSave(state), null);
});

test("textToSave refuses a stray line ending in a file that had one kind", () => {
  const state = open("a\nb\n");
  const smuggled = state.update({changes: {from: 0, insert: state.toText("x\ry")}, filter: false}).state;
  assert.equal(textToSave(smuggled), null);
});

// ---- saving while typing, and the disk

test("what was typed while a save was on its way stays unsaved, and later saves carry it", () => {
  let state = apply(open("one\r\ntwo\r\n"), {changes: {from: 0, insert: "A"}});
  const sent = textToSave(state);
  state = apply(state, {effects: markSent.of(null)});
  const doc = state.doc;
  state = apply(state, {changes: {from: state.doc.length, insert: "B"}});
  state = apply(state, {effects: saved.of({text: sent, doc})});
  assert.equal(isDirty(state), true);
  assert.equal(baseOf(state).text, "Aone\r\ntwo\r\n");
  assert.equal(textToSave(state), "Aone\r\ntwo\r\nB");
});

test("a failed save leaves everything as it was", () => {
  let state = apply(open("a\n"), {changes: {from: 0, insert: "X"}});
  state = apply(state, {effects: markSent.of(null)});
  state = apply(state, {effects: unmarkSent.of(null)});
  assert.equal(textToSave(state), "Xa\n");
  assert.equal(baseOf(state).text, "a\n");
});

test("undo after a save goes on working from the saved text", () => {
  let state = apply(open("a\r\nb\r\n"), {changes: {from: 0, insert: "X"}});
  const text = textToSave(state);
  state = apply(state, {effects: markSent.of(null)});
  state = apply(state, {effects: saved.of({text, doc: state.doc})});
  assert.equal(isDirty(state), false);
  state = run(state, undo);
  assert.equal(isDirty(state), true);
  assert.equal(textToSave(state), "a\r\nb\r\n");
});

test("reload is one transaction: the disk text is the base, and Ctrl Z brings the user's text back", () => {
  let state = apply(open("one\ntwo\n"), {changes: {from: 0, insert: "mine "}});
  state = apply(state, reloadSpec(state, "one\ntwo\nfrom disk\n"));
  assert.equal(isDirty(state), false);
  assert.equal(state.sliceDoc(), "one\ntwo\nfrom disk\n");
  assert.equal(textToSave(state), "one\ntwo\nfrom disk\n");
  state = run(state, undo);
  assert.equal(state.sliceDoc(), "mine one\ntwo\n");
  assert.equal(isDirty(state), true);
  assert.equal(textToSave(state), "mine one\ntwo\n");
  state = run(state, redo);
  assert.equal(isDirty(state), false);
});

test("reload of a file whose line endings changed follows the new ones, also for later lines", () => {
  let state = open("one\ntwo\n");
  state = apply(state, reloadSpec(state, "one\r\ntwo\r\nnew\r\n"));
  assert.equal(state.lineBreak, "\r\n");
  assert.equal(textToSave(state), "one\r\ntwo\r\nnew\r\n");
  assert.equal(textToSave(apply(state, {changes: {from: 3, insert: "\n"}})), "one\r\n\r\ntwo\r\nnew\r\n");
});

test("reload with only different line endings changes no text, and the bytes are the disk's", () => {
  let state = open("a\nb\n");
  state = apply(state, reloadSpec(state, "a\r\nb\r\n"));
  assert.equal(isDirty(state), false);
  assert.equal(textToSave(state), "a\r\nb\r\n");
});

test("reload of a mixed file keeps its endings, and undo of a later edit too", () => {
  let state = open("x\n");
  state = apply(state, reloadSpec(state, MIXED));
  assert.equal(textToSave(state), MIXED);
  state = run(apply(state, {changes: {from: 3, to: 8}}), undo);
  assert.equal(textToSave(state), MIXED);
});

test("reload keeps the cursor in the part that did not change", () => {
  let state = apply(open("aaa\nbbb\nccc\n"), {selection: {anchor: 1}});
  state = apply(state, reloadSpec(state, "aaa\nBBB\nccc\n"));
  assert.equal(state.selection.main.head, 1);
});

test("after Keep mine the same text has something to save", () => {
  let state = open("a\n");
  state = apply(state, {effects: keptDisk.of(null)});
  assert.equal(isDirty(state), true);
  assert.equal(textToSave(state), "a\n");
  state = apply(state, {effects: saved.of({text: "a\n", doc: state.doc})});
  assert.equal(isDirty(state), false);
});

// ---- two ways of counting

test("positions and text offsets meet in CRLF and mixed files", () => {
  for (const [text, offset, pos] of [["one\r\ntwo\r\n", 5, 4], ["one\r\ntwo\r\n", 10, 8], ["a\nb\r\nc\rd", 7, 6], ["", 0, 0]]) {
    const base = openText(text);
    assert.equal(docPos(base, offset), pos);
    assert.equal(textOffset(base, pos), offset);
  }
});

test("an offset inside a CRLF stays on its line", () => {
  assert.equal(docPos(openText("ab\r\ncd"), 3), 2);
});
