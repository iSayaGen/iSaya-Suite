// The shortcut list with a tiny fake page: rows, sections, editing order, and the open/close keys.
import assert from "node:assert/strict";
import {test} from "node:test";

class El {
  constructor(tag) { this.tag = tag; this.children = []; this.attrs = {}; this.className = ""; this.textContent = ""; }
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(k, v) { this.attrs[k] = v; }
  addEventListener() {}
  focus() {}
  remove() { this.gone = true; popups.children = popups.children.filter(c => c !== this); }
}
const popups = new El("div");
let onKeydown;
globalThis.addEventListener = (type, fn) => { if (type === "keydown") onKeydown = fn; };
globalThis.document = {
  createElement: tag => new El(tag),
  getElementById: () => popups,
  querySelector: sel => (sel.startsWith(".popwin[") ? popups.children.find(c => c.attrs["aria-label"] === "Keyboard shortcuts") : null),
  activeElement: null,
};

const {addShortcut, setEditing, visibleSections, buildBody, start} = await import("../../static/js/shortcuts.js");

const titles = () => visibleSections().map(s => s.title);
const press = (key, extra = {}) => {
  let prevented = false;
  onKeydown({key, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false, getModifierState: () => false,
    target: {closest: () => null}, preventDefault: () => { prevented = true; }, ...extra});
  return prevented;
};

test("empty sections are not shown", () => {
  assert.deepEqual(titles(), ["Reading and the app"]);
});

test("addShortcut adds a row to its section, and rejects an unknown one", () => {
  addShortcut({section: "Editing · iSaya md", keys: "⇧ Enter", text: "<b>Leave the block</b>"});
  assert.deepEqual(titles(), ["Reading and the app", "Editing · iSaya md"]);
  assert.throws(() => addShortcut({section: "Nope", keys: "X", text: "y"}));
});

test("while editing, the editing sections come first, with the mode line", () => {
  addShortcut({section: "Editing · CodeMirror's own", keys: "Ctrl Z", text: "Undo"});
  setEditing(true);
  assert.deepEqual(titles(), ["Editing · iSaya md", "Editing · CodeMirror's own", "Reading and the app"]);
  assert.equal(buildBody().children[0].className, "kmode");
  setEditing(false);
  assert.deepEqual(titles()[0], "Reading and the app");
  assert.notEqual(buildBody().children[0].className, "kmode");
});

test("text goes in as text, never as HTML", () => {
  const rows = buildBody().children[1].children[1].children;
  assert.equal(rows.at(-1).textContent, "<b>Leave the block</b>");
  assert.equal(rows.at(-2).tag, "kbd");
});

test("? opens, ? closes; Ctrl ? and F1 work while typing", () => {
  start();
  const open = () => popups.children.length;
  assert.equal(press("?", {shiftKey: true}), true);
  assert.equal(open(), 1);
  press("?", {shiftKey: true});
  assert.equal(open(), 0);
  const typing = {target: {closest: () => ({}), isContentEditable: false}};
  press("?", {shiftKey: true, ...typing});
  assert.equal(open(), 0, "a plain ? is ignored while typing");
  press("?", {ctrlKey: true, shiftKey: true, ...typing});
  assert.equal(open(), 1);
  press("F1", typing);
  assert.equal(open(), 0);
  press("F1");
  assert.equal(open(), 1);
});

test("in the pop-out the keys of panels that are not there are left out, the rest stays", async () => {
  const {setPopped} = await import("../../static/js/shortcuts.js");
  setEditing(false);
  setPopped(true);
  const keys = visibleSections().flatMap(s => s.rows.map(r => r.keys));
  for (const gone of ["Ctrl K", "/", "1 – 4", "W", "[", "]", "F"]) assert.ok(!keys.includes(gone), gone);
  for (const kept of ["?", "Esc"]) assert.ok(keys.includes(kept), kept);
  setPopped(false);
  assert.ok(visibleSections().flatMap(s => s.rows.map(r => r.keys)).includes("Ctrl K"));
});
