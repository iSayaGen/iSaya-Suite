// The Tree: Simple, Cascade, Lanes and Table over the same file list. Owns #treeBody.
//
// One search box for every view (focus.query). Arms (decision 0004) and quick open go through the focus channel, so the Tree
// only draws what focus says. The views themselves are in tree-views.js, the logic in tree-logic.js, quick open in quickopen.js.
//
// onNewClick(fn)   sets what the + in the search field does.
// addQuickEntry    see quickopen.js.
// mount(el)        once, from main.js.
import {getFocus, onFocus, setFocus} from "./focus.js";
import {bindKey} from "./keys.js";
import {layout} from "./layout.js";
import {initQuick, toggleQuick} from "./quickopen.js";
import {inArm, matches} from "./select.js";
import {store} from "./store.js";
import {changes, onChanges} from "./changes.js";
import {buildSimple, cascadeOf, firstDir, hasCode, laneFilter, laneMode, keysForArm, keysForFiles, keysTo, normalizeCascade, openKeys, sourceNote, tableScope} from "./tree-logic.js";
import {cascadeView, drawWires, el, lanesView, line, simpleView, tableView} from "./tree-views.js";
import {note} from "./ui.js";

export {addQuickEntry} from "./quickopen.js";

const STORE_KEY = "isaya-md-tree";
const FILTERS = ["all", "code", "workspaces", "workbench", "library", "other"];
const MARK_KEYS = ["file", "arm", "query", "lens", "peek"];
const DEFAULT_OPEN = ["sec:code", "sec:workspaces", "src:workbench", "src:library", "sec:other"];
const FOLD_VERSION = 2; // fold keys changed with the Code and Workspaces sections (decision 0021): older folds are dropped once
const CLOCK_MS = 60000;

const S = {
  open: new Set(DEFAULT_OPEN), shut: new Set(), filter: "all", scope: null, sort: {key: "mtime", dir: -1},
  want: {src: null, mid: null}, // the Cascade's own choice
  lanes: {mode: "all", marks: true}, // the Lanes chips: All, By agents, By you; and the marks for what changed since the last visit
  transient: false, // the last draw opened or selected something only for a peek
  pending: null, // a file to reveal as soon as the list has it
};
let newHandler = () => note("+ New comes in a later step");
let root;
let search;
let none;
let tv;
let foot;

export function onNewClick(fn) {
  newHandler = fn;
}

// ---- remembered state (the page works without it) ----

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORE_KEY) || "{}") || {};
    const current = saved.folds === FOLD_VERSION;
    if (current && Array.isArray(saved.open)) S.open = new Set(saved.open.filter(k => typeof k === "string"));
    if (current && Array.isArray(saved.shut)) S.shut = new Set(saved.shut.filter(k => typeof k === "string"));
    if (FILTERS.includes(saved.filter)) S.filter = saved.filter;
    if (saved.scope === "library" || saved.scope === "all") S.scope = saved.scope;
    if (saved.lanes) S.lanes = {mode: laneMode(saved.lanes.mode), marks: saved.lanes.marks !== false};
    return !!saved.hidden;
  } catch {
    return false;
  }
}

function save() {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify({folds: FOLD_VERSION, open: [...S.open], shut: [...S.shut], filter: S.filter, scope: S.scope, lanes: S.lanes, hidden: store.showHidden}));
  } catch { /* no storage: nothing is remembered */ }
}

// ---- drawing ----

const visible = id => (id ? store.visible().find(f => f.id === id) : undefined);

function draw() {
  const view = layout.state().tree;
  const files = store.visible();
  const now = Date.now();
  const f = getFocus();
  const peeked = visible(f.peek);
  S.transient = false;
  tv.dataset.v = view;
  const parts = [];
  if (!store.loaded) {
    tv.replaceChildren(line("Reading your files…"));
    foot.replaceChildren();
    return;
  }
  const projects = store.status?.projects;
  if (projects && projects.state !== "on" && projects.reason) parts.push(line(projects.reason));
  if (!files.length && view !== "simple") parts.push(line("No files to show yet."));

  if (view === "simple") {
    const nodes = buildSimple(files, store.sources, S.filter);
    const open = new Set(S.open);
    const shut = new Set(S.shut);
    const text = (f.lens.trim() ? f.lens : f.query).trim();
    const more = [...(text ? keysForFiles(nodes, x => matches(x, text)) : []), ...(peeked ? keysTo(nodes, peeked.id) || [] : [])];
    // a hit or a peeked file never hides in a closed folder or group, but nothing stays open because of it
    if (openKeys(open, shut, more)) S.transient = true;
    parts.push(simpleView({nodes, open, shut, filter: S.filter, code: hasCode(store.sources), other: files.some(x => x.section === "other"), hiddenCount: store.files.filter(x => x.hidden).length, showHidden: store.showHidden}));
  } else if (view === "cascade") {
    const want = peeked ? cascadeOf(peeked) : S.want;
    if (peeked) {
      const now2 = normalizeCascade(files, S.want);
      const there = normalizeCascade(files, want);
      S.transient = now2.src !== there.src || now2.mid !== there.mid;
    }
    parts.push(cascadeView({files, sources: store.sources, want}));
  } else if (view === "lanes") {
    parts.push(lanesView({files: laneFilter(files, changes, S.lanes.mode), sources: store.sources, now, mode: S.lanes.mode, marks: S.lanes.marks, changes}));
  } else {
    const library = files.filter(x => x.source === "library");
    parts.push(tableView({
      files, now, sort: S.sort, scope: tableScope(files, S.scope),
      libraryNote: sourceNote("library", store.sources, library.length),
    }));
  }
  tv.replaceChildren(...parts);
  foot.replaceChildren(...(store.truncated ? [line("The file limit was reached: some files are not listed.")] : []));
  if (view === "cascade") drawWires(tv.querySelector(".casc"));
  mark();
}

// Open file, search hits, the lit arm and the peeked file: classes only, no rebuild.
function mark() {
  if (!tv) return;
  const f = getFocus();
  const text = (f.lens.trim() ? f.lens : f.query).trim();
  const arm = f.arm;
  root.classList.toggle("q", !!text);
  for (const node of tv.querySelectorAll("[data-file]")) {
    const id = node.dataset.file;
    const file = store.byId.get(id);
    const hit = !!text && !!file && matches(file, text);
    node.classList.toggle("hit", hit);
    node.classList.toggle("sel", id === f.file);
    node.classList.toggle("peek", id === f.peek);
    node.classList.toggle("inarm", !!arm && !!file && inArm(file, arm));
    if (id === f.file) node.setAttribute("aria-current", "true"); else node.removeAttribute("aria-current");
  }
  for (const node of tv.querySelectorAll("[data-arm]")) node.classList.toggle("arm", node.dataset.arm === arm);
  const empty = !!text && store.loaded && !store.visible().some(file => matches(file, text));
  none.hidden = !empty;
  none.textContent = empty ? `No file matches "${text}".` : "";
}

function scrollTo(selector) {
  tv.querySelector(selector)?.scrollIntoView({block: "nearest"});
}

// Unfolds down to a file, selects it in the Cascade, and scrolls to it.
function reveal(id, force = false) {
  const files = store.visible();
  const file = files.find(x => x.id === id);
  if (!file) { S.pending = id || null; if (force) draw(); return; }
  S.pending = null;
  let changed = force || S.transient;
  let keys = keysTo(buildSimple(files, store.sources, S.filter), id);
  if (!keys) { // the source chip hides it
    S.filter = "all";
    keys = keysTo(buildSimple(files, store.sources, "all"), id) || [];
    changed = true;
  }
  if (openKeys(S.open, S.shut, keys)) changed = true;
  const want = cascadeOf(file);
  if (S.want.src !== want.src || S.want.mid !== want.mid) { S.want = want; changed = true; }
  if (changed) { save(); draw(); } else mark();
  scrollTo("[data-file].sel");
}

// ---- events ----

// `shown`: what the caret shows now, which may differ from the saved sets during a search.
function toggleOpen(key, shown) {
  if (shown) { S.open.delete(key); S.shut.add(key); } else openKeys(S.open, S.shut, [key]);
  save();
  draw();
}

function toggleArm(id) {
  setFocus({arm: getFocus().arm === id ? null : id});
}

function onClick(e) {
  const t = e.target;
  const folder = t.closest("[data-fold]");
  if (folder) return toggleOpen(folder.dataset.fold, folder.getAttribute("aria-expanded") === "true");
  const column = t.closest("[data-csrc], [data-cmid]");
  if (column) {
    const files = store.visible();
    const now = normalizeCascade(files, S.want);
    S.want = column.dataset.csrc ? {src: column.dataset.csrc, mid: null} : {src: now.src, mid: column.dataset.cmid};
    if (column.dataset.arm) toggleArm(column.dataset.arm);
    return draw();
  }
  const jump = t.closest("[data-reveal]"); // "→ code" / "→ workspace": light the other place and bring it into view
  if (jump) {
    const target = jump.dataset.reveal;
    if (S.filter !== "all") { S.filter = "all"; save(); }
    unfoldArm(target);
    setFocus({arm: target});
    draw();
    return scrollTo(`.tree [data-arm="${CSS.escape(target)}"]:not([data-reveal])`);
  }
  const arm = t.closest("[data-arm]");
  if (arm) return toggleArm(arm.dataset.arm);
  const file = t.closest("[data-file]");
  if (file) return setFocus({file: file.dataset.file});
  const filter = t.closest("[data-filter]");
  if (filter) { S.filter = filter.dataset.filter; save(); return draw(); }
  if (t.closest("[data-hidden]")) { store.setShowHidden(!store.showHidden); return save(); }
  const sort = t.closest("[data-sort]");
  if (sort) {
    const key = sort.dataset.sort;
    S.sort = S.sort.key === key ? {key, dir: -S.sort.dir} : {key, dir: firstDir(key)};
    return draw();
  }
  const lmode = t.closest("[data-lmode]");
  if (lmode) { S.lanes = {...S.lanes, mode: laneMode(lmode.dataset.lmode)}; save(); return draw(); }
  if (t.closest("[data-lmarks]")) { S.lanes = {...S.lanes, marks: !S.lanes.marks}; save(); return draw(); }
  const scope = t.closest("[data-scope]");
  if (scope) { S.scope = scope.dataset.scope; save(); draw(); }
}

function onKeydown(e) {
  const row = e.target.closest?.("tr[data-file]");
  if (row && (e.key === "Enter" || e.key === " ")) {
    e.preventDefault();
    setFocus({file: row.dataset.file});
  }
}

// An arm lit anywhere (here, the Map) unfolds in Simple, so its files show.
function unfoldArm(arm) {
  if (!arm || !store.loaded) return false;
  const changed = openKeys(S.open, S.shut, keysForArm(buildSimple(store.visible(), store.sources, "all"), arm));
  if (changed) save();
  return changed;
}

function onFocusChange(state, keys) {
  if (keys.includes("query") && search.value !== state.query) search.value = state.query;
  if (!store.loaded) return;
  let redraw = false;
  if (keys.includes("arm") && unfoldArm(state.arm)) redraw = true;
  if ((keys.includes("query") || keys.includes("lens")) && layout.state().tree === "simple") redraw = true;
  if (keys.includes("peek")) {
    const wanted = state.peek ? !tv.querySelector(`[data-file="${CSS.escape(state.peek)}"]`) : S.transient;
    if (wanted) redraw = true;
  }
  if (keys.includes("file") && state.file) return reveal(state.file);
  if (redraw) draw();
  else if (keys.some(k => MARK_KEYS.includes(k))) mark();
  if (keys.includes("peek") && state.peek) scrollTo("[data-file].peek");
}

function onFiles() {
  draw();
  if (S.pending) reveal(S.pending);
}

function focusSearch() {
  if (layout.state().treeFold) layout.unfold("tree");
  search.focus();
  search.select();
  if (document.activeElement !== search) requestAnimationFrame(() => search.focus());
}

function buildSearchRow() {
  const row = el("div", "tsearch");
  search = el("input", "search", null, {placeholder: "Search names, paths, properties…", "aria-label": "Search every view", autocomplete: "off", spellcheck: "false"});
  const quick = el("button", "qokey", "Ctrl K", {title: "Quick open: Ctrl K", type: "button"});
  const add = el("button", "newbtn", "+", {title: "New file from a template", "aria-label": "New", "aria-haspopup": "menu", "aria-expanded": "false", type: "button"});
  row.append(search, quick, add);
  search.addEventListener("input", () => setFocus({query: search.value}));
  search.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    e.stopPropagation();
    if (search.value) { search.value = ""; setFocus({query: ""}); } else search.blur();
  });
  quick.addEventListener("click", toggleQuick);
  add.addEventListener("click", () => newHandler());
  return row;
}

export function mount(el0) {
  root = el0;
  const showHidden = load();
  tv = el("div", "tv");
  none = el("div", "empty tnone", null, {hidden: ""});
  foot = el("div", "tfoot");
  root.replaceChildren(buildSearchRow(), none, tv, foot);
  search.value = getFocus().query;
  S.pending = getFocus().file;
  if (showHidden) store.showHidden = true; // the first list has not arrived: nothing to announce yet

  initQuick();
  draw();
  root.addEventListener("click", onClick);
  root.addEventListener("keydown", onKeydown);
  root.addEventListener("pointerover", e => {
    setFocus({armHover: e.target.closest("[data-arm]")?.dataset.arm ?? null});
    const id = e.target.closest("[data-file]")?.dataset.file ?? null; // a file row: a light mark on the Map
    if (id) setFocus({hover: id}); else if (getFocus().hover) setFocus({hover: null});
  });
  root.addEventListener("pointerleave", () => setFocus({armHover: null, hover: null}));
  store.on("files", onFiles);
  store.on("status", draw);
  onChanges(() => { if (tv.dataset.v === "lanes") draw(); });
  onFocus(onFocusChange);
  layout.onChange(state => {
    if (state.tree !== tv.dataset.v) {
      if (getFocus().file) reveal(getFocus().file, true); else draw();
    }
  });
  if (window.ResizeObserver) {
    let queued = false;
    new ResizeObserver(() => {
      if (queued || tv.dataset.v !== "cascade") return;
      queued = true;
      requestAnimationFrame(() => { queued = false; const casc = tv.querySelector(".casc"); if (casc) drawWires(casc); });
    }).observe(tv);
  }
  setInterval(() => { if (tv.dataset.v === "lanes" || tv.dataset.v === "table") draw(); }, CLOCK_MS); // "Today" moves on at midnight
  bindKey("/", focusSearch);
}
