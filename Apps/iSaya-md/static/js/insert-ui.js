// The insert bar, the "/" menu and the menus of Code ▾ and Callout ▾. What each one inserts is decided in insert.js; this file is the DOM.
// Every text goes in through textContent. Clicking the bar never moves the cursor (mousedown is cancelled), and the focus returns to the
// editor after each action.
//
// ui = createInsertUi({doc, view, note, shortcuts})
//   doc         the Page's .doc: the bar goes at its end, and --ibar-h on it holds the bar's height
//   view()      the EditorView being edited, or null
//   note(text)  the small label at the bottom
//   shortcuts() opens the shortcut list
// ui.extensions     for createEditor: the "/" key
// ui.active(on)     Edit began or ended; ending closes every menu
// ui.sync(update)   from the editor's update listener: shows + Row and + Column in the table the cursor is in, keeps an open menu's place
// ui.height()       how much of the bottom edge the bar covers, for the scroll margin
import {EditorView, Prec} from "../vendor/isaya-vendor.js";
import {addColumn, addRow, blockInsert, boldSpec, calloutItems, codeItems, linkSpec, menuKey, menuOpen, slashAllowed, slashItems, snippet, typedSpec} from "./insert.js";
import {inTable} from "./structure.js";

const FOLDED = "isaya-md-insert-folded";
const GAP = 12; // px: how far the bar floats above the bottom edge
const EDGE = 8; // px: how close a menu may come to the window's edge
const TABLE_INSET = 6; // px: how far + Row and + Column sit from the table box's top right corner

function make(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function foldedBefore() {
  try { return localStorage.getItem(FOLDED) === "1"; } catch { return false; }
}

function rememberFold(on) {
  try { localStorage.setItem(FOLDED, on ? "1" : "0"); } catch { /* the bar works without it */ }
}

// [act, label, title]; null is a divider line.
const ENTRIES = [
  ["h2", "H2", "Heading 2"], ["h3", "H3", "Heading 3"], ["bold", "B", "Bold: wraps the selection in **…**"], null,
  ["list", "• List", "Bulleted list"], ["check", "☐ Checklist", "Checklist"], ["link", "[[Link]]", "Link to a file: [[file-name]]"], null,
  ["table", "▦ Table", "Table"], ["code", "Code ▾", "Code block, with a language"], ["callout", "Callout ▾", "Callout: Note, Tip, Important, Warning, Caution"], ["hr", "Divider", "Divider line"],
];

export function createInsertUi({doc, view, note, shortcuts}) {
  const bar = make("div", "ibar");
  bar.hidden = true;
  bar.setAttribute("role", "toolbar");
  bar.setAttribute("aria-label", "Insert");
  const buttons = new Map();
  const button = (act, label, title) => {
    const el = make("button", "ib", label);
    el.type = "button";
    el.title = title;
    el.dataset.act = act;
    if (act === "bold") el.classList.add("ibb");
    buttons.set(act, el);
    return el;
  };
  for (const entry of ENTRIES) bar.append(entry ? button(...entry) : make("span", "ibsep"));
  const keys = button("keys", "?", "Shortcuts (Ctrl ?)");
  keys.classList.add("ibq");
  const fold = button("fold", "–", "Fold the insert bar");
  fold.classList.add("ibhide");
  bar.append(keys, fold);
  // + Row and + Column sit in the top right corner of the table the cursor is in, where a code box has its language, and where they stay put while
  // rows are added. They stand outside the editor, so nothing moves for them, and CodeMirror's own layout never has to count them.
  const atTable = make("div", "tblacts");
  atTable.hidden = true;
  for (const [act, label, title] of [["row", "+ Row", "A row below this one"], ["col", "+ Column", "A column to the right of this one"]]) {
    const el = make("button", "ib", label);
    el.type = "button";
    el.title = title;
    el.dataset.act = act;
    atTable.append(el);
  }
  doc.append(bar, atTable);

  let folded = foldedBefore();
  let on = false;
  let menu = null; // {el, model, at, owner, view}
  let suppress = null;

  const sizeObserver = new ResizeObserver(() => doc.style.setProperty("--ibar-h", on ? `${bar.offsetHeight}px` : "0px"));
  sizeObserver.observe(bar);

  function paintFold() {
    bar.classList.toggle("min", folded);
    fold.textContent = folded ? "Insert ▴" : "–";
    fold.title = folded ? "Show the insert bar" : "Fold the insert bar";
  }

  // ---- the menu

  function closeMenu() {
    if (!menu) return null;
    const closed = menu;
    menu = null;
    closed.el.remove();
    document.removeEventListener("pointerdown", outside, true);
    removeEventListener("resize", place);
    removeEventListener("scroll", place, true);
    return closed;
  }

  // A close puts what was typed into the document, at the place the menu opened.
  function closeWith(text, view) {
    const closed = closeMenu();
    if (!closed || !view) return;
    const spec = typedSpec(view.state, closed.at, text);
    if (spec) view.dispatch(spec);
    view.focus();
  }

  function outside(e) {
    if (!menu || menu.el.contains(e.target)) return;
    const owner = menu.owner;
    if (owner?.contains(e.target)) { // the button that opened it: this click closes it, and must not open it again
      suppress = owner;
      setTimeout(() => { suppress = null; }, 400);
    }
    closeWith(menu.model.slash ? `/${menu.model.filter}` : "", menu.view);
  }

  function paintMenu() {
    const {model, el} = menu;
    const rows = [];
    if (model.slash) rows.push(make("div", "imh", `/${model.filter}`));
    if (!model.items.length) rows.push(make("div", "ime", model.filter ? `No insert matches "${model.filter}". Enter keeps it as text.` : "Nothing to insert"));
    model.items.forEach((item, i) => {
      const row = make("div", i === model.sel ? "imi on" : "imi");
      row.setAttribute("role", "option");
      row.dataset.index = String(i);
      row.append(make("span", "", item.label), make("code", "", item.sign));
      rows.push(row);
    });
    el.replaceChildren(...rows);
    el.querySelector(".imi.on")?.scrollIntoView({block: "nearest"});
    place();
  }

  // Under the cursor or the button, or above it when there is no room below. Always inside the window.
  function place() {
    if (!menu) return;
    const {el, anchor} = menu;
    const spot = anchor();
    el.style.maxHeight = `${Math.max(120, innerHeight - 2 * EDGE)}px`;
    const width = el.offsetWidth;
    const height = el.offsetHeight;
    const roomBelow = innerHeight - spot.bottom - EDGE;
    const top = height <= roomBelow || spot.top - height - EDGE < 0 ? spot.bottom + 4 : spot.top - height - 4;
    el.style.left = `${Math.max(EDGE, Math.min(spot.left, innerWidth - width - EDGE))}px`;
    el.style.top = `${Math.max(EDGE, Math.min(top, innerHeight - height - EDGE))}px`;
  }

  function openMenu({items, slash, owner, anchor, view: v}) {
    closeMenu();
    const el = make("div", "imenu");
    el.setAttribute("role", "listbox");
    el.addEventListener("mousedown", e => e.preventDefault()); // the cursor stays where it was
    el.addEventListener("click", e => {
      const row = e.target.closest?.(".imi");
      if (!row || !menu) return;
      const item = menu.model.items[Number(row.dataset.index)];
      const v2 = menu.view;
      closeMenu();
      if (item) run(item, v2);
    });
    document.body.append(el);
    menu = {el, model: menuOpen(items, slash), at: v.state.selection.main.head, owner, anchor, view: v};
    document.addEventListener("pointerdown", outside, true);
    addEventListener("resize", place);
    addEventListener("scroll", place, true);
    paintMenu();
  }

  function run(item, v) {
    let spec = null;
    if (item.kind === "link") {
      const answer = linkSpec(v.state);
      spec = answer.spec ?? null;
      if (answer.note) note(answer.note);
    } else spec = blockInsert(v.state, snippet(item.kind, item.arg));
    if (spec) v.dispatch(spec);
    v.focus();
  }

  const cursorSpot = v => () => {
    const at = v.coordsAtPos(v.state.selection.main.head) ?? v.dom.getBoundingClientRect();
    return {left: at.left, top: at.top, bottom: at.bottom};
  };

  // ---- keys

  function onKey(e, v) {
    if (e.isComposing) return false;
    const altGr = !!e.getModifierState?.("AltGraph"); // on a German keyboard AltGr reports Ctrl and Alt: only the sign counts
    const ctrl = !altGr && (e.ctrlKey || e.metaKey);
    const alt = !altGr && e.altKey;
    if (menu) {
      const answer = menuKey(menu.model, {key: e.key, ctrl, alt});
      if (answer.close !== undefined) {
        if (!answer.pass) e.preventDefault();
        closeWith(answer.close, v);
        return !answer.pass;
      }
      if (answer.run) {
        e.preventDefault();
        const item = answer.run;
        closeMenu();
        run(item, v);
        return true;
      }
      if (answer.menu === menu.model) return false; // a modifier on its own
      e.preventDefault();
      menu.model = answer.menu;
      paintMenu();
      return true;
    }
    if (e.key !== "/" || ctrl || alt || e.repeat || !on || !slashAllowed(v.state)) return false;
    e.preventDefault();
    openMenu({items: slashItems(), slash: true, owner: null, anchor: cursorSpot(v), view: v});
    return true;
  }

  const extensions = Prec.highest(EditorView.domEventHandlers({keydown: onKey}));

  // ---- the bar

  function act(name) {
    const v = view();
    if (name === "fold") {
      closeMenu();
      folded = !folded;
      rememberFold(folded);
      paintFold();
      v?.focus();
      return;
    }
    if (name === "keys") {
      closeMenu();
      shortcuts();
      return;
    }
    if (!v) return;
    if (name === "code" || name === "callout") {
      const owner = buttons.get(name);
      if (menu?.owner === owner) return closeMenu();
      openMenu({items: name === "code" ? codeItems() : calloutItems(), slash: false, owner, view: v,
        anchor: () => owner.getBoundingClientRect()});
      return;
    }
    closeMenu();
    let spec = null;
    if (name === "bold" || name === "link") {
      const answer = name === "bold" ? boldSpec(v.state) : linkSpec(v.state);
      spec = answer.spec ?? null;
      if (answer.note) note(answer.note);
    } else if (name === "row") spec = addRow(v.state);
    else if (name === "col") spec = addColumn(v.state);
    else spec = blockInsert(v.state, snippet(name));
    if (spec) v.dispatch(spec);
    v.focus();
  }

  // Reads where the table is, once the editor has drawn this update. A table out of sight has no DOM, and its pair simply goes away.
  function placeAtTable(v) {
    v.requestMeasure({
      key: atTable,
      read: () => {
        const {node} = v.domAtPos(v.state.selection.main.head);
        const box = (node.nodeType === 1 ? node : node.parentElement)?.closest(".tw");
        return box ? {box: box.getBoundingClientRect(), doc: doc.getBoundingClientRect()} : null;
      },
      write: found => {
        atTable.hidden = !found || !on;
        if (!found) return;
        atTable.style.top = `${found.box.top - found.doc.top + TABLE_INSET}px`;
        atTable.style.right = `${found.doc.right - found.box.right + TABLE_INSET}px`;
      },
    });
  }

  atTable.addEventListener("mousedown", e => e.preventDefault()); // keep the cursor where it was
  atTable.addEventListener("click", e => {
    const el = e.target.closest?.("button[data-act]");
    if (el) act(el.dataset.act);
  });
  bar.addEventListener("mousedown", e => e.preventDefault()); // keep the cursor where it was
  bar.addEventListener("click", e => {
    const el = e.target.closest?.("button[data-act]");
    if (!el) return;
    if (suppress === el) {
      suppress = null;
      return;
    }
    act(el.dataset.act);
  });
  paintFold();

  return {
    extensions,

    active(next) {
      on = next;
      bar.hidden = !next;
      if (!next) {
        closeMenu();
        atTable.hidden = true;
        doc.style.setProperty("--ibar-h", "0px");
      } else doc.style.setProperty("--ibar-h", `${bar.offsetHeight}px`);
    },

    sync(update) {
      if (menu && update.docChanged) menu.at = update.changes.mapPos(menu.at, 1);
      if (!on || !(update.docChanged || update.selectionSet || update.geometryChanged)) return;
      const v = view();
      if (v && inTable(update.state, update.state.selection.main.head)) placeAtTable(v);
      else atTable.hidden = true;
    },

    height: () => on ? bar.offsetHeight + GAP + 6 : 0,
  };
}
