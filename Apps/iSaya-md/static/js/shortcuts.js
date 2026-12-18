// The keyboard shortcut list. ? opens it (not while typing); Ctrl ? and F1 open it anywhere. The same key again closes it.
//
// start()                              once, from main.js
// addShortcut({section, keys, text})   a later feature adds its row. keys: "H", "Ctrl K". A section with no rows is not shown.
// openShortcuts()                     opens the list if it is not open
// setPopped(on)                        in the pop-out the keys of panels that are not there (Tree, Map, quick open) are left out
// setEditing(on)                       while editing, the two editing sections come first, with a line saying so
// Every row is built with textContent: nothing here is HTML.
import {bindKey} from "./keys.js";
import {popup} from "./ui.js";

const TITLE = "Keyboard shortcuts";
const READING = "Reading and the app";
const OURS = "Editing · iSaya md";
const THEIRS = "Editing · CodeMirror's own";

const sections = [
  {title: READING, sub: "", rows: [
    {keys: "?", text: "This list"},
    {keys: "Ctrl K", text: "Quick open", panels: true},
    {keys: "/", text: "Search the Tree", panels: true},
    {keys: "1 – 4", text: "Tree view: Simple, Cascade, Lanes, Table", panels: true},
    {keys: "W", text: "Map: Normal or Wide", panels: true},
    {keys: "[", text: "Fold or unfold the Tree", panels: true},
    {keys: "]", text: "Fold or unfold the Map", panels: true},
    {keys: "F", text: "Focus: only the Page", panels: true},
    {keys: "Esc", text: "Close popups and menus"},
  ]},
  {title: OURS, sub: "", rows: []},
  {title: THEIRS, sub: "Built into the editor", rows: []},
];
let editing = false;
let popped = false;
let close = () => {};

export function addShortcut({section, keys, text}) {
  const target = sections.find(s => s.title === section);
  if (!target) throw new Error(`Unknown shortcut section: ${section}`);
  target.rows.push({keys, text});
}

// Opens the list (the ? in the insert bar); open already is fine.
export function openShortcuts() {
  if (!isOpen()) toggle();
}

export function setEditing(on) {
  editing = !!on;
}

export function setPopped(on) {
  popped = !!on;
}

// The sections to show, in order, without the empty ones.
export function visibleSections() {
  const [reading, ours, theirs] = sections;
  return (editing ? [ours, theirs, reading] : [reading, ours, theirs]).map(s => ({...s, rows: s.rows.filter(r => !(popped && r.panels))})).filter(s => s.rows.length);
}

function text(tag, className, value) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  el.textContent = value;
  return el;
}

export function buildBody() {
  const body = document.createElement("div");
  if (editing) body.append(text("div", "kmode", "You are editing: the editor's keys come first."));
  for (const s of visibleSections()) {
    const sec = document.createElement("div");
    sec.className = "ksec";
    const head = text("div", "ksh", s.title);
    if (s.sub) head.append(text("span", "", s.sub));
    const grid = document.createElement("div");
    grid.className = "keys";
    for (const row of s.rows) grid.append(text("kbd", "", row.keys), text("span", "", row.text));
    sec.append(head, grid);
    body.append(sec);
  }
  return body;
}

const isOpen = () => !!document.querySelector(".popwin[aria-label='Keyboard shortcuts']");

function toggle() {
  if (isOpen()) close();
  else close = popup({title: TITLE, body: buildBody()});
}

export function start() {
  bindKey("?", toggle);
  bindKey("?", toggle, {when: isOpen, typing: true}); // the popup is open: the same key closes it
  bindKey("ctrl+?", toggle, {typing: true});
  bindKey("f1", toggle, {typing: true});
}
