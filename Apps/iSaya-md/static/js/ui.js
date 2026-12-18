// Shared pieces of the page: note, toast, undo bar, popup and the state bar. Text always goes in as text, never as HTML.
//
// note(text)                               a small label at the bottom, 2.6 s
// toast({title, text, wait, onClick})      top centre, 7 s. wait: true = "needs you": yellow, clickable, 12 s. Returns close.
// undo(text, fn, ms)                       a bar with Undo, 6 s unless ms says otherwise
// popup({title, body})                     body is a string or a node. Closes with the cross, Esc or a click outside. Returns close.
// stateLine(key, text, code)               a line in the state bar under the top bar, with an optional command. No text removes it.
import {bindKey} from "./keys.js";

const NOTE_MS = 2600;
const TOAST_MS = 7000;
const TOAST_WAIT_MS = 12000;
const UNDO_MS = 6000;

const $ = id => document.getElementById(id);
const popups = [];
const stateLines = new Map();
let noteTimer;
let undoTimer;

export function note(text) {
  const el = $("note");
  el.textContent = text;
  el.classList.add("on");
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => el.classList.remove("on"), NOTE_MS);
}

export function toast({title, text, wait = false, onClick}) {
  const el = document.createElement("div");
  el.className = wait ? "toast wait" : "toast";
  const head = document.createElement("b");
  const line = document.createElement("div");
  head.textContent = title;
  line.textContent = text;
  el.append(head, line);
  const close = () => { clearTimeout(timer); el.remove(); };
  const timer = setTimeout(close, wait ? TOAST_WAIT_MS : TOAST_MS);
  if (wait || onClick) el.addEventListener("click", () => { close(); onClick?.(); });
  $("toasts").append(el);
  return close;
}

export function undo(text, fn, ms = UNDO_MS) {
  const bar = $("undo");
  $("undoText").textContent = text;
  bar.classList.add("on");
  clearTimeout(undoTimer);
  const hide = () => bar.classList.remove("on");
  undoTimer = setTimeout(hide, ms);
  $("undoBtn").onclick = () => { clearTimeout(undoTimer); hide(); fn(); };
}

export function popup({title, body}) {
  const win = document.createElement("div");
  win.className = "popwin";
  win.tabIndex = -1;
  win.setAttribute("role", "dialog");
  win.setAttribute("aria-label", title);

  const head = document.createElement("div");
  head.className = "pw-h";
  const name = document.createElement("b");
  name.textContent = title;
  const cross = document.createElement("button");
  cross.className = "pw-x";
  cross.title = "Close (Esc)";
  cross.textContent = "✕";
  head.append(name, cross);

  const content = document.createElement("div");
  content.className = "pw-b";
  content.append(body); // a string becomes a text node

  const before = document.activeElement;
  const close = () => {
    const at = popups.indexOf(close);
    if (at < 0) return;
    popups.splice(at, 1);
    win.remove();
    before?.focus?.();
  };
  cross.addEventListener("click", close);
  win.append(head, content);
  $("popups").append(win);
  popups.push(close);
  win.focus();
  return close;
}

export function stateLine(key, text, code) {
  if (text) stateLines.set(key, {text, code});
  else stateLines.delete(key);
  const bar = $("stateBar");
  bar.replaceChildren(...[...stateLines.values()].map(line => {
    const row = document.createElement("div");
    const words = document.createElement("span");
    words.textContent = line.text;
    row.append(words);
    if (line.code) {
      const command = document.createElement("code");
      command.textContent = line.code;
      row.append(command);
    }
    return row;
  }));
  bar.hidden = !stateLines.size;
}

// Esc and the click outside, for every popup. Once, from main.js.
export function init() {
  bindKey("escape", () => popups.at(-1)(), {when: () => popups.length > 0, typing: true});
  addEventListener("pointerdown", e => {
    if (popups.length && !e.target.closest(".popwin, .toast, .undo")) popups.at(-1)();
  });
}
