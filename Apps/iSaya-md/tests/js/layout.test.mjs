// The fold, pin and wide rules, with a fake window: no browser needed.
import assert from "node:assert/strict";
import {beforeEach, test} from "node:test";

let narrow = false;
globalThis.matchMedia = () => ({matches: narrow, addEventListener() {}});
let clickHandler = null; // what layout.init() listens to clicks with
globalThis.document = {getElementById: () => ({classList: {add() {}, remove() {}, toggle() {}}, style: {}, dataset: {}, setAttribute() {}, querySelectorAll: () => []}), querySelectorAll: () => [], addEventListener(type, fn) { if (type === "click") clickHandler = fn; }};
globalThis.addEventListener = () => {};

const {layout, columns} = await import("../../static/js/layout.js");

function reset() {
  narrow = false;
  if (layout.state().focus) layout.toggleFocus();
  if (layout.state().treePin) layout.pin("tree");
  if (layout.state().mapPin) layout.pin("map");
  layout.setMapWide(false);
  layout.setTreeView("simple");
  layout.unfold("tree");
  layout.unfold("map");
}

const pick = (...keys) => Object.fromEntries(keys.map(k => [k, layout.state()[k]]));
beforeEach(reset);

test("a wide Tree folds the Map, and Simple brings it back", () => {
  for (const view of ["cascade", "lanes", "table"]) {
    layout.setTreeView(view);
    assert.equal(layout.state().mapFold, true, view);
    layout.setTreeView("simple");
    assert.equal(layout.state().mapFold, false, view);
  }
});

test("a pinned Map stays open when the Tree goes wide", () => {
  layout.pin("map");
  layout.setTreeView("lanes");
  assert.equal(layout.state().mapFold, false);
});

test("a wide Map folds the Tree, and Normal brings it back", () => {
  layout.setMapWide(true);
  assert.equal(layout.state().treeFold, true);
  layout.setMapWide(false);
  assert.equal(layout.state().treeFold, false);
});

test("a pinned Tree stays open and keeps its view when the Map goes Wide", () => {
  layout.setTreeView("cascade");
  layout.pin("tree");
  layout.setMapWide(true);
  assert.deepEqual(pick("tree", "treeFold", "mapFold", "mapWide"), {tree: "cascade", treeFold: false, mapFold: false, mapWide: true});
});

test("a wide Tree and a wide Map exclude each other", () => {
  layout.setTreeView("cascade");
  layout.setMapWide(true);
  assert.deepEqual(pick("tree", "mapWide", "treeFold"), {tree: "simple", mapWide: true, treeFold: true});
  layout.setTreeView("table");
  assert.deepEqual(pick("tree", "mapWide", "treeFold", "mapFold"), {tree: "table", mapWide: false, treeFold: false, mapFold: true});
});

test("a pinned wide Map keeps its mode when the Tree goes wide", () => {
  layout.pin("map");
  layout.setMapWide(true);
  layout.setTreeView("cascade");
  assert.deepEqual(pick("tree", "mapWide", "mapFold"), {tree: "cascade", mapWide: true, mapFold: false});
});

test("a side folded by hand is not restored by the rules", () => {
  layout.fold("map");
  layout.setTreeView("cascade");
  layout.setTreeView("simple");
  assert.equal(layout.state().mapFold, true);
});

test("folding an auto-folded side by hand keeps it folded", () => {
  layout.setTreeView("cascade");
  layout.fold("map");
  layout.setTreeView("simple");
  assert.equal(layout.state().mapFold, true);
});

test("a wide Tree turns a folded Wide Map back to Normal", () => {
  layout.setMapWide(true);
  layout.fold("map");
  layout.setTreeView("cascade");
  assert.equal(layout.state().mapWide, false);
});

test("stacked: nothing folds by itself and both wide modes can live together", () => {
  narrow = true;
  layout.setTreeView("cascade");
  assert.equal(layout.state().mapFold, false);
  layout.setMapWide(true);
  assert.deepEqual(pick("tree", "mapWide", "treeFold", "mapFold", "stacked"), {tree: "cascade", mapWide: true, treeFold: false, mapFold: false, stacked: true});
});

test("F shows only the Page, and F again restores exactly what was there", () => {
  layout.setTreeView("cascade"); // the Map folds by itself
  const before = layout.state();
  const grid = columns();
  layout.toggleFocus();
  assert.deepEqual(pick("treeFold", "mapFold", "focus"), {treeFold: true, mapFold: true, focus: true});
  layout.toggleFocus();
  assert.deepEqual({...layout.state(), gliding: 0}, {...before, gliding: 0});
  assert.equal(columns(), grid);
  layout.setTreeView("simple"); // the automatic fold survived the round trip
  assert.equal(layout.state().mapFold, false);
});

test("F also works on a pinned side", () => {
  layout.pin("map");
  layout.toggleFocus();
  assert.equal(layout.state().mapFold, true);
  layout.toggleFocus();
  assert.deepEqual(pick("mapFold", "mapPin"), {mapFold: false, mapPin: true});
});

test("changing the layout by hand during F drops the way back", () => {
  layout.toggleFocus();
  layout.unfold("tree");
  assert.equal(layout.state().focus, false);
  layout.toggleFocus(); // a new focus, from what is there now
  assert.deepEqual(pick("treeFold", "mapFold", "focus"), {treeFold: true, mapFold: true, focus: true});
  layout.toggleFocus();
  assert.deepEqual(pick("treeFold", "mapFold"), {treeFold: false, mapFold: true});
});

test("F with both sides folded by hand opens them", () => {
  layout.fold("tree");
  layout.fold("map");
  layout.toggleFocus();
  assert.deepEqual(pick("treeFold", "mapFold", "focus"), {treeFold: false, mapFold: false, focus: false});
});

test("a folded side is a 34 px column", () => {
  layout.fold("tree");
  assert.match(columns(), /^34px /);
  layout.unfold("tree");
  layout.fold("map");
  assert.match(columns(), / 34px$/);
});

test("onChange fires at once, and stops when asked", () => {
  const seen = [];
  const stop = layout.onChange(s => seen.push(s.tree));
  layout.setTreeView("table");
  stop();
  layout.setTreeView("simple");
  assert.deepEqual(seen, ["table"]);
});

test("an unknown view changes nothing", () => {
  layout.setTreeView("nonsense");
  assert.equal(layout.state().tree, "simple");
});

test("Focus ends when the Page leaves, and F does nothing while it is away", () => {
  layout.toggleFocus();
  layout.setPopped(true);
  assert.deepEqual(pick("focus", "treeFold", "mapFold", "popped"), {focus: false, treeFold: false, mapFold: false, popped: true});
  layout.toggleFocus();
  assert.deepEqual(pick("focus", "treeFold", "mapFold"), {focus: false, treeFold: false, mapFold: false});
  layout.setPopped(false);
});

test("a popped Page is a rail, and the other two panels keep their own rules", () => {
  layout.setPopped(true);
  assert.equal(layout.state().popped, true);
  assert.match(columns(), /^minmax\(240px,\.85fr\) 34px minmax\(260px,\.95fr\)$/);
  layout.setMapWide(true);
  assert.equal(layout.state().treeFold, true, "Wide still folds the Tree");
  layout.setPopped(false);
  assert.equal(layout.state().popped, false);
  assert.doesNotMatch(columns(), /^\S+ 34px /);
});

test("a click on a data-fold that names no panel (a Pick up box, a Tree folder) leaves the panels alone", () => {
  globalThis.requestAnimationFrame ??= () => 0;
  if (!clickHandler) layout.init();
  const click = attrs => clickHandler({target: {closest: sel => { const name = sel.slice(6, -1); return name in attrs ? {dataset: attrs} : null; }}});
  layout.pin("map");
  for (const key of ["box:backlog", "card:alpha", "proj:alpha", "workbench"]) {
    click({fold: key});
    assert.deepEqual(pick("mapFold", "treeFold", "mapPin"), {mapFold: false, treeFold: false, mapPin: true}, key);
  }
  click({pin: "box:parked"});
  assert.equal(layout.state().mapPin, true);
  click({fold: "map"});
  assert.equal(layout.state().mapFold, true);
  click({unfold: "map"});
  assert.equal(layout.state().mapFold, false);
});
