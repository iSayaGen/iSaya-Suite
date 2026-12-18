// Ctrl K quick open: a lens over the Tree. While it is open its text is focus.lens and the arrow keys set focus.peek, so the
// Tree lights the matches and points at a file without opening it. Enter opens the file. Esc closes, and the Tree's own search
// (focus.query) was never touched, so it simply shows again.
//
// addQuickEntry({label, hint, run, first})  hint may be a function. first: true puts the entry above all others. Puts an entry above the files while the box is empty. Returns a function that removes it.
// openQuick(), closeQuick(), toggleQuick(), isQuickOpen()
// initQuick()  once, from tree.js's mount: builds the overlay and binds Ctrl K and Esc.
import {setFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {store} from "./store.js";
import {quickFiles, whereLabel} from "./tree-logic.js";
import {el, line} from "./tree-views.js";

const entries = [];
let overlay;
let input;
let list;
let items = [];
let selected = 0;
let opened = false;
let before = null;

export function addQuickEntry({label, hint = "", run, first = false}) {
  const entry = {label, hint, run};
  if (first) entries.unshift(entry); else entries.push(entry);
  return () => { const at = entries.indexOf(entry); if (at >= 0) entries.splice(at, 1); };
}

export const isQuickOpen = () => opened;

function peekOf(item) {
  return item?.file ? item.file.id : null;
}

function publish() {
  setFocus({lens: input.value, peek: peekOf(items[selected])});
}

function paint() {
  const nodes = [];
  const text = input.value.trim();
  if (!text && items.some(i => i.entry)) {
    items.forEach((item, at) => {
      if (!item.entry) return;
      const row = el("div", "qoi qopick" + (at === selected ? " on" : ""), null, {"data-at": String(at), role: "option"});
      row.append(el("span", "dot s-pick"), el("span", "nm", item.entry.label), el("span", "where", typeof item.entry.hint === "function" ? item.entry.hint() : item.entry.hint));
      nodes.push(row);
    });
  }
  const files = items.filter(i => i.file);
  if (!text && files.length) nodes.push(el("div", "qoh", "Recent changes"));
  items.forEach((item, at) => {
    if (!item.file) return;
    const row = el("div", "qoi" + (at === selected ? " on" : ""), null, {"data-at": String(at), role: "option"});
    row.append(el("i", `dot s-${item.file.source}`), el("span", "nm", item.file.name), el("span", "where", whereLabel(item.file)));
    nodes.push(row);
  });
  if (!files.length) nodes.push(line(text ? `No file matches "${text}".` : store.loaded ? "No files yet." : "Reading your files…"));
  list.replaceChildren(...nodes);
  list.querySelector(".qoi.on")?.scrollIntoView({block: "nearest"});
}

function fill() {
  const text = input.value;
  const shown = store.visible();
  items = [
    ...(text.trim() ? [] : entries.map(entry => ({entry}))),
    ...quickFiles(shown, text).map(file => ({file})),
  ];
  selected = 0;
  paint();
  publish();
}

function move(step) {
  if (!items.length) return;
  selected = (selected + step + items.length) % items.length;
  paint();
  publish();
}

function choose(at) {
  const item = items[at];
  if (!item) return;
  if (item.file) {
    setFocus({file: item.file.id, lens: "", peek: null});
    closeQuick();
  } else {
    closeQuick();
    item.entry.run?.();
  }
}

export function closeQuick() {
  if (!opened) return;
  opened = false;
  overlay.classList.remove("on");
  setFocus({lens: "", peek: null});
  const back = before;
  before = null;
  if (back?.isConnected) back.focus?.();
}

export function openQuick() {
  if (opened) return;
  opened = true;
  dispatchEvent(new CustomEvent("isaya-md:close-peek")); // the Page's Peek card gives way
  before = document.activeElement;
  input.value = "";
  overlay.classList.add("on");
  fill();
  input.focus();
}

export const toggleQuick = () => (opened ? closeQuick() : openQuick());

export function initQuick() {
  if (overlay) return;
  overlay = el("div", "qo", null, {role: "dialog", "aria-label": "Quick open"});
  const box = el("div", "qob");
  input = el("input", null, null, {placeholder: "Open a file… (name, project or property)", "aria-label": "Quick open", autocomplete: "off", spellcheck: "false"});
  list = el("div", "qol", null, {role: "listbox"});
  box.append(input, list, el("div", "qof", "Matches light up in the Tree and on the Map · ↑↓ move · Enter open · Esc close"));
  overlay.append(box);
  document.body.append(overlay);

  input.addEventListener("input", fill);
  input.addEventListener("keydown", e => {
    if (e.isComposing) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      move(e.key === "ArrowDown" ? 1 : -1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      choose(selected);
    }
  });
  list.addEventListener("click", e => {
    const row = e.target.closest("[data-at]");
    if (row) choose(+row.dataset.at);
  });
  overlay.addEventListener("pointerdown", e => { if (e.target === overlay) closeQuick(); });
  store.on("files", () => { if (opened) fill(); });

  bindKey("ctrl+k", toggleQuick, {typing: true});
  bindKey("escape", closeQuick, {when: () => opened, typing: true});
}
