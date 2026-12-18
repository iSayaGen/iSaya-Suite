// The three panels: Tree view, Map width, fold, pin and F focus.
//
// layout.setTreeView(v)  simple, cascade, lanes or table. Anything but simple is wide.
// layout.setMapWide(b)   Map Normal or Wide
// layout.fold(side)      side is "tree" or "map".  layout.unfold(side).  layout.toggleFold(side).
// layout.pin(side)       turns the pin on or off
// layout.toggleFocus()   F: only the Page, and back to exactly what was there
// layout.setPopped(b)    the Page is in a window of its own (popout.js): its column is a thin rail, and the other two share the rest.
//                        Not saved: a reloaded window asks the pop-out, and F, folds and pins go on working as before.
// layout.state()         {tree, treeFold, mapFold, mapWide, treePin, mapPin, focus, stacked, gliding, popped}
// layout.onChange(fn)    fn(state) on every change, and again when the columns have stopped gliding (gliding: false).
//                        The columns move for about half a second; a canvas should follow them with a ResizeObserver.
// layout.init()          once, from main.js
//
// The rules:
// - When one side goes wide, the other side folds, unless it is pinned. A pinned side keeps its mode.
// - A wide Tree and a wide Map exclude each other, and what was folded automatically comes back.
// - Stacked (1100 px or narrower) nothing folds by itself.
import {bindKey} from "./keys.js";
import {note} from "./ui.js";

const STORE_KEY = "isaya-md-layout";
const VIEWS = ["simple", "cascade", "lanes", "table"];
const GLIDE_MS = 560; // the .5 s column transition, and a moment to settle
const FLAGS = ["treeFold", "mapFold", "mapWide", "treeAuto", "mapAuto"];
const PINS = ["treePin", "mapPin"];
const RAIL = "34px";

const L = {tree: "simple", treeFold: false, mapFold: false, mapWide: false, treeAuto: false, mapAuto: false, treePin: false, mapPin: false, focus: null};
let listeners = [];
let gliding = false;
let glideTimer;
let els = null;
let popped = false;

const stacked = () => matchMedia("(max-width:1100px)").matches; // panels under each other: widths never change, so nothing needs to fold
const snapshot = () => ({tree: L.tree, ...Object.fromEntries(FLAGS.map(k => [k, L[k]]))});

function cleanSnapshot(raw) {
  if (!raw || typeof raw !== "object" || !VIEWS.includes(raw.tree) || !FLAGS.every(k => typeof raw[k] === "boolean")) return null;
  return {tree: raw.tree, ...Object.fromEntries(FLAGS.map(k => [k, raw[k]]))};
}

function load() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) || "null");
    if (!raw) return;
    if (VIEWS.includes(raw.tree)) L.tree = raw.tree;
    for (const k of [...FLAGS, ...PINS]) if (typeof raw[k] === "boolean") L[k] = raw[k];
    L.focus = cleanSnapshot(raw.focus);
  } catch { /* no storage, or nothing usable in it: the defaults are fine */ }
}

function save() {
  try { localStorage.setItem(STORE_KEY, JSON.stringify(L)); } catch { /* the layout just is not remembered */ }
}

export function columns() {
  const treeWide = L.tree !== "simple" && !L.treeFold;
  return [L.treeFold ? RAIL : treeWide ? "minmax(0,2fr)" : "minmax(240px,.85fr)",
    popped ? RAIL : treeWide || L.mapWide ? "minmax(460px,1.5fr)" : "minmax(0,2.2fr)",
    L.mapFold ? RAIL : L.mapWide ? "minmax(0,1.7fr)" : "minmax(260px,.95fr)"].join(" ");
}

function state() {
  const {tree, treeFold, mapFold, mapWide, treePin, mapPin} = L;
  return {tree, treeFold, mapFold, mapWide, treePin, mapPin, focus: !!L.focus, stacked: stacked(), gliding, popped};
}

function tell() {
  const now = state();
  for (const fn of [...listeners]) fn(now);
}

function paint() {
  if (!els) return;
  els.shell.style.gridTemplateColumns = columns();
  els.tree.classList.toggle("folded", L.treeFold);
  els.tree.dataset.view = L.tree;
  els.map.classList.toggle("folded", L.mapFold);
  els.page?.classList.toggle("folded", popped);
  els.map.classList.toggle("wide", L.mapWide);
  for (const b of document.querySelectorAll("[data-tv]")) b.classList.toggle("on", b.dataset.tv === L.tree);
  for (const b of document.querySelectorAll("[data-mw]")) b.classList.toggle("on", (b.dataset.mw === "1") === L.mapWide);
  for (const b of document.querySelectorAll("[data-pin]")) {
    const on = b.dataset.pin === "tree" ? L.treePin : L.mapPin;
    b.classList.toggle("on", on);
    b.setAttribute("aria-pressed", on);
  }
}

function apply() {
  paint();
  save();
  gliding = true;
  tell();
  clearTimeout(glideTimer);
  glideTimer = setTimeout(() => { gliding = false; tell(); }, GLIDE_MS);
}

function autoFold(side) { // the other side folds while one side is wide, unless it is pinned
  if (stacked()) return;
  if (side === "map" && !L.mapPin && !L.mapFold) { L.mapFold = true; L.mapAuto = true; }
  if (side === "tree" && !L.treePin && !L.treeFold) { L.treeFold = true; L.treeAuto = true; }
}

function autoRestore(side) {
  if (side === "map" && L.mapAuto) { L.mapFold = false; L.mapAuto = false; }
  if (side === "tree" && L.treeAuto) { L.treeFold = false; L.treeAuto = false; }
}

function setTreeView(view) {
  if (!VIEWS.includes(view)) return;
  L.focus = null; // the person changed the layout by hand, so there is nothing left to go back to
  L.tree = view;
  if (view !== "simple") {
    L.treeFold = false;
    L.treeAuto = false;
    if (!stacked() && L.mapWide && !L.mapPin) L.mapWide = false;
    autoFold("map");
  } else {
    autoRestore("map");
  }
  apply();
}

function setMapWide(wide) {
  L.focus = null;
  L.mapWide = !!wide;
  if (L.mapWide) {
    L.mapFold = false;
    L.mapAuto = false;
    if (!stacked() && L.tree !== "simple" && !L.treePin) L.tree = "simple"; // a wide Map and a wide Tree exclude each other
    autoFold("tree");
  } else {
    autoRestore("tree");
  }
  apply();
}

function fold(side) {
  L.focus = null;
  if (side === "tree") { L.treeFold = true; L.treeAuto = false; } else { L.mapFold = true; L.mapAuto = false; }
  apply();
}

function unfold(side) {
  L.focus = null;
  if (side === "tree") {
    L.treeFold = false;
    L.treeAuto = false;
    if (!stacked() && L.mapWide && L.tree !== "simple" && !L.mapPin) L.mapWide = false;
  } else {
    L.mapFold = false;
    L.mapAuto = false;
    if (!stacked() && L.tree !== "simple" && !L.treePin && L.mapWide) L.tree = "simple";
  }
  apply();
}

function toggleFold(side) {
  (L[`${side}Fold`] ? unfold : fold)(side);
}

function pin(side) {
  if (side === "tree") {
    L.treePin = !L.treePin;
    note(L.treePin ? "Tree pinned: it stays open when the Map goes Wide" : "Tree unpinned: it folds while the Map is Wide");
  } else {
    L.mapPin = !L.mapPin;
    note(L.mapPin ? "Map pinned: it stays open during Cascade, Lanes and Table" : "Map unpinned: it folds during Cascade, Lanes and Table");
  }
  apply();
}

function setPopped(on) {
  if (popped === !!on) return;
  if (on && L.focus) toggleFocus(); // Focus is "only the Page": with the Page gone it would leave three rails
  popped = !!on;
  paint();
  gliding = true;
  tell();
  clearTimeout(glideTimer);
  glideTimer = setTimeout(() => { gliding = false; tell(); }, GLIDE_MS);
}

function toggleFocus() {
  if (popped) return;
  if (L.focus) {
    Object.assign(L, L.focus, {focus: null});
    apply();
  } else if (L.treeFold && L.mapFold) {
    unfold("tree");
    unfold("map");
  } else {
    L.focus = snapshot();
    Object.assign(L, {treeFold: true, mapFold: true, treeAuto: false, mapAuto: false});
    apply();
  }
}

// Only "tree" and "map" name a panel. Other parts use data-fold for their own folding (Tree folders, Pick up boxes and cards), and
// fold() reads anything but "tree" as the Map, so without this check a click there folded the Map, pinned or not.
const SIDES = ["tree", "map"];

function onClick(e) {
  const hit = name => e.target.closest?.(`[data-${name}]`);
  const side = name => { const b = hit(name); return b && SIDES.includes(b.dataset[name]) ? b.dataset[name] : null; };
  let b, s;
  if ((b = hit("tv"))) setTreeView(b.dataset.tv);
  else if ((b = hit("mw"))) setMapWide(b.dataset.mw === "1");
  else if ((s = side("pin"))) pin(s);
  else if ((s = side("fold"))) fold(s);
  else if ((s = side("unfold"))) unfold(s);
}

function init() {
  els = {shell: document.getElementById("shell"), tree: document.getElementById("pTree"), page: document.getElementById("pPage"), map: document.getElementById("pMap")};
  load();
  els.shell.classList.add("still"); // the saved layout appears at once; only later changes glide
  paint();
  requestAnimationFrame(() => requestAnimationFrame(() => els.shell.classList.remove("still")));
  document.addEventListener("click", onClick);
  matchMedia("(max-width:1100px)").addEventListener("change", tell);
  VIEWS.forEach((view, i) => bindKey(String(i + 1), () => setTreeView(view)));
  bindKey("w", () => setMapWide(!L.mapWide));
  bindKey("[", () => toggleFold("tree"));
  bindKey("]", () => toggleFold("map"));
  bindKey("f", toggleFocus);
}

export const layout = {
  init, setTreeView, setMapWide, fold, unfold, toggleFold, pin, toggleFocus, setPopped, state,
  onChange(fn) {
    listeners.push(fn);
    return () => { listeners = listeners.filter(f => f !== fn); };
  },
};
