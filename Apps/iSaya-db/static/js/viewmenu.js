// The View menu: a popover with "Filters: Row | Chips", "On change: Auto-refresh | Ask" (what reload.js does when the
// database changes on disk), "Relation ends: Crow's foot | 1/N" (how the diagram's lines end) and "Query box: Tab | Drawer" (where
// the query box lives). All are kept in localStorage.
import {el} from "./dom.js";
import {state} from "./state.js";

const KEY = "isaya-db.filters";
const CHANGE_KEY = "isaya-db.onchange";
const ENDS_KEY = "isaya-db.ends";
const BOX_KEY = "isaya-db.querybox";

function readPref() {
  try { return localStorage.getItem(KEY) === "chips" ? "chips" : "row"; } catch { return "row"; }
}

function readChange() {
  try { return localStorage.getItem(CHANGE_KEY) === "ask" ? "ask" : "auto"; } catch { return "auto"; }
}

function readEnds() {
  try { return localStorage.getItem(ENDS_KEY) === "labels" ? "labels" : "crow"; } catch { return "crow"; }
}

function readBox() {
  try { return localStorage.getItem(BOX_KEY) === "drawer" ? "drawer" : "tab"; } catch { return "tab"; }
}

let pref = readPref();
let box = readBox();
let ends = readEnds();
let change = readChange();

// "chips" only when the user chose it and another task registered state.filterUI.chips; otherwise "row".
export function filterMode() {
  return pref === "chips" && typeof state.filterUI.chips === "function" ? "chips" : "row";
}

// "auto" (refresh in place, the default) or "ask" (a banner with Reload).
export function onChangeMode() {
  return change;
}

// "crow" (crow's foot, the default) or "labels" (1, N, 0..1): how the diagram's lines end.
export function endsMode() {
  return ends;
}

// "tab" (a centre tab, the default) or "drawer" (slides up over the lower half of the centre): where the query box lives.
export function queryMode() {
  return box;
}

function store(key, value) {
  try { localStorage.setItem(key, value); } catch { /* the choice then lasts until the page closes */ }
}

function setPref(value) {
  pref = value;
  store(KEY, value);
  state.emit("view:change", {filters: filterMode(), onChange: change});
}

function setChange(value) {
  change = value;
  store(CHANGE_KEY, value);
  state.emit("view:change", {filters: filterMode(), onChange: change});
}

function setEnds(value) {
  ends = value;
  store(ENDS_KEY, value);
  state.emit("view:change", {filters: filterMode(), onChange: change, ends});
}

function setBox(value) {
  box = value;
  store(BOX_KEY, value);
  state.emit("view:change", {filters: filterMode(), onChange: change, querybox: box});
}

export function mountViewMenu(host) {
  const button = el("button", {class: "btn", type: "button", "aria-haspopup": "true", "aria-expanded": "false"}, "View ▾");
  let pop = null;

  const choice = (label, on, pick) => el("button", {
    class: `btn${on ? " on" : ""}`, type: "button", "aria-pressed": String(on),
    onclick: () => { pick(); close(); },
  }, label);

  function open() {
    pop = el("div", {class: "pop", role: "menu"},
      el("div", {class: "row"}, el("span", {class: "lab"}, "Filters"),
        el("div", {class: "seg"}, choice("Row", pref === "row", () => setPref("row")), choice("Chips", pref === "chips", () => setPref("chips")))),
      el("div", {class: "row"}, el("span", {class: "lab"}, "On change"),
        el("div", {class: "seg"},
          choice("Auto-refresh", change === "auto", () => setChange("auto")),
          choice("Ask", change === "ask", () => setChange("ask")))),
      el("div", {class: "row"}, el("span", {class: "lab"}, "Relation ends"),
        el("div", {class: "seg"}, choice("Crow's foot", ends === "crow", () => setEnds("crow")), choice("1/N", ends === "labels", () => setEnds("labels")))),
      el("div", {class: "row"}, el("span", {class: "lab"}, "Query box"),
        el("div", {class: "seg"}, choice("Tab", box === "tab", () => setBox("tab")), choice("Drawer", box === "drawer", () => setBox("drawer")))));
    host.append(pop);
    button.setAttribute("aria-expanded", "true");
  }

  function close() {
    pop?.remove();
    pop = null;
    button.setAttribute("aria-expanded", "false");
  }

  button.addEventListener("click", () => (pop ? close() : open()));
  document.addEventListener("click", (e) => { if (pop && !host.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pop) { close(); button.focus(); } });
  host.append(button);
}
