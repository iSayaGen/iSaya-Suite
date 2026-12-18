// The query box: one editor and one results area with two placements (a centre tab, or a drawer over the lower half of the
// centre; View ▾ chooses), a per-database history (localStorage) and named saved queries (the server's data folder, never the
// database). Only reading queries run: the server's guard decides, and says why when it refuses.
// Everything shown is built from text nodes: the query and the results come from the user and from untrusted files.
// Names get into the editor in three ways: the suggestion list at the caret, Alt+click on a table (list or diagram) and dragging a
// table from the list. A plain click on a table never touches the editor.
import {api} from "./api.js";
import {copyText, showNote, toCsv} from "./copy.js";
import {loadSchema} from "./diagram.js";
import {el, stateCard} from "./dom.js";
import {describeError, formatCount, renderCell} from "./format.js";
import {cleanHistory, firstLine, nameText, oneLine, pushHistory, tokenize, whenText} from "./sqlhl.js";
import {suggest} from "./suggest.js";
import {queryMode} from "./viewmenu.js";

const MORE = 5000;
const UNDO_MS = 6000;
const HINT_STOPPED = "Add a LIMIT or a WHERE on an indexed column.";
const WELCOME = "Write a SELECT and press Ctrl+Enter. Only reading queries run.";

const read = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* the choice then lasts until the page closes */ } };

export function install({registerTab, state, stage, drawerHost}) {
  const cur = state.current;
  const lastKey = (id) => `isaya-db.query.${id}`;
  const histKey = (id) => `isaya-db.history.${id}`;

  let sourceId = null;
  let result = null; // {columns, rows, truncated, ms, limit}
  let failure = null; // {kind, title, text, hint?, neutral?}
  let running = false;
  let runToken = 0;
  let history = [];
  let saved = []; // [{id, name, sql, updated}] of this database
  let drawerOpen = false;
  let tabHost = null;

  // ---- the editor: a textarea over a highlight layer with the same font, padding and scroll

  const hl = el("pre", {class: "qhl", "aria-hidden": "true"});
  const input = el("textarea", {
    class: "qin", spellcheck: "false", autocomplete: "off", autocapitalize: "off", wrap: "off", "aria-label": "SQL query",
    placeholder: "SELECT …",
  });
  const editor = el("div", {class: "qed"}, hl, input);

  function paint() {
    const nodes = tokenize(input.value).map((t) => (t.kind ? el("span", {class: `h-${t.kind}`}, t.text) : t.text));
    hl.replaceChildren(...nodes, "\n");
    hl.scrollTop = input.scrollTop;
    hl.scrollLeft = input.scrollLeft;
  }

  function insertText(text) {
    input.focus();
    input.setRangeText(text, input.selectionStart, input.selectionEnd, "end");
    onInput();
  }

  function onInput() {
    paint();
    if (sourceId) write(lastKey(sourceId), input.value);
  }

  input.addEventListener("input", onInput);
  input.addEventListener("scroll", () => { hl.scrollTop = input.scrollTop; hl.scrollLeft = input.scrollLeft; });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); closeSug(); run(); return; }
    if (e.key === " " && e.ctrlKey && !e.altKey && !e.metaKey) { e.preventDefault(); openSug(true); return; }
    if (sug.node) {
      const plain = !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); moveSug(e.key === "ArrowDown" ? 1 : -1); return; }
      if ((e.key === "Tab" || e.key === "Enter") && plain) { e.preventDefault(); acceptSug(); return; }
      if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeSug(); return; }
      if (["ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) closeSug();
    }
    if (e.key === "Tab" && !e.shiftKey && !e.ctrlKey && !e.altKey && !e.metaKey) { e.preventDefault(); insertText("  "); }
  });
  input.addEventListener("input", (e) => {
    if (sug.node) updateSug();
    else if (e.inputType === "insertText" && e.data) openSug(false); // typing, not a paste, a drop or a deletion
  });
  input.addEventListener("pointerdown", () => closeSug());
  input.addEventListener("blur", () => closeSug());

  // ---- suggestions: a list at the caret (kind tag, name, row count or column type), built from the schema the page already has

  const TAGS = {table: "TABLE", view: "VIEW", column: "COLUMN", function: "FUNCTION", keyword: "KEYWORD"};
  const sug = {node: null, list: null, result: null, index: 0};
  let schema = []; // the /diagram tables of the open source: {schema, name, kind, columns}
  let mirror = null;

  function loadTables(source) {
    schema = [];
    if (source) loadSchema(source).then((tables) => { if (cur.source?.id === source.id) schema = tables; }, () => {});
  }

  // Where the text before `index` ends on screen (viewport pixels), read from a hidden copy of the textarea's text.
  function caretBox(index) {
    if (!mirror) { mirror = el("div", {class: "qmirror", "aria-hidden": "true"}); document.body.append(mirror); }
    const cs = getComputedStyle(input);
    for (const p of ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "tabSize", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft"]) mirror.style[p] = cs[p];
    const mark = el("span", {}, "\u200b");
    mirror.replaceChildren(input.value.slice(0, index), mark);
    const r = input.getBoundingClientRect();
    return {x: r.left + input.clientLeft + mark.offsetLeft - input.scrollLeft, y: r.top + input.clientTop + mark.offsetTop - input.scrollTop,
      h: mark.offsetHeight || 19};
  }

  function placeSug() {
    if (!sug.node) return;
    const box = caretBox(sug.result.from);
    const node = sug.node;
    node.style.visibility = "hidden";
    const w = node.offsetWidth;
    const h = node.offsetHeight;
    const below = innerHeight - (box.y + box.h) - 8;
    const up = h > below && box.y - 8 > below; // the drawer sits low: open upwards when there is no room below
    node.style.left = `${Math.max(8, Math.min(box.x, innerWidth - w - 8))}px`;
    node.style.top = `${Math.max(8, up ? box.y - h - 2 : box.y + box.h + 2)}px`;
    node.classList.toggle("up", up);
    node.style.visibility = "";
  }

  function countText(item) {
    if (item.kind === "column") return item.type;
    if (item.kind === "function") return item.hint;
    return (item.table && state.tableCounts?.text(item.table)) || "";
  }

  function paintSug() {
    const {items} = sug.result;
    sug.list.replaceChildren(...items.map((item, i) => el("div", {
      class: `qsr${i === sug.index ? " sel" : ""}`, role: "option", id: `qsug-${i}`, "aria-selected": String(i === sug.index),
      onmousedown: (e) => e.preventDefault(), onclick: () => acceptSug(i),
    }, el("i", {class: `qk k-${item.kind}`}, TAGS[item.kind]), el("span", {class: "qn"}, item.name), el("em", {class: "qd"}, countText(item)))));
    input.setAttribute("aria-activedescendant", `qsug-${sug.index}`);
    sug.list.children[sug.index]?.scrollIntoView({block: "nearest"});
  }

  function showSug(result) {
    sug.result = result;
    sug.index = 0;
    if (!sug.node) {
      sug.list = el("div", {class: "qsl", role: "listbox", "aria-label": "Suggestions"});
      sug.node = el("div", {class: "qsug", onmousedown: (e) => e.preventDefault()}, sug.list,
        el("footer", {}, "↑↓ choose · Tab / Enter insert · Esc close"));
      document.body.append(sug.node);
      input.setAttribute("aria-expanded", "true");
    }
    paintSug();
    placeSug();
  }

  function closeSug() {
    if (!sug.node) return;
    sug.node.remove();
    sug.node = sug.list = sug.result = null;
    input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-expanded", "false");
  }

  // force: Ctrl+Space (anywhere, even with nothing typed); else only where a typed letter or a dot makes a name likely.
  function openSug(force) {
    if (!sourceId || input.selectionStart !== input.selectionEnd) return closeSug();
    const result = suggest(input.value, input.selectionStart, schema, {force});
    if (result) showSug(result);
    else closeSug();
  }

  const updateSug = () => openSug(false);

  function moveSug(step) {
    const n = sug.result.items.length;
    sug.index = (sug.index + step + n) % n;
    paintSug();
  }

  function acceptSug(i = sug.index) {
    const result = sug.result;
    const item = result?.items[i];
    if (!item) return;
    closeSug();
    input.focus();
    // a function name goes in with "(" and the caret after it; when the "(" is already there, the caret just moves past it
    const bracket = item.kind === "function" && input.value[result.to] === "(";
    input.setRangeText(bracket ? item.insert.slice(0, -1) : item.insert, result.from, result.to, "end");
    if (bracket) input.setSelectionRange(input.selectionEnd + 1, input.selectionEnd + 1);
    onInput();
  }

  input.addEventListener("scroll", placeSug);
  addEventListener("resize", () => closeSug());
  document.addEventListener("pointerdown", (e) => { if (sug.node && !sug.node.contains(e.target)) closeSug(); }, true);

  // ---- run and results

  const runButton = el("button", {class: "btn run", type: "button", title: "Run (Ctrl+Enter)", onclick: () => run()}, "Run ⌃↵");
  const status = el("span", {class: "qstatus", role: "status"});
  const results = el("div", {class: "qres"});

  async function run(limit = 500) {
    const sql = input.value;
    if (!sourceId || !sql.trim() || running) return;
    const mine = ++runToken;
    const id = sourceId;
    running = true;
    runButton.disabled = true;
    paintStatus();
    try {
      const answer = await api.post(`/api/s/${id}/query`, {sql, limit});
      if (mine !== runToken || id !== sourceId) return;
      result = {columns: answer.columns, rows: answer.rows, truncated: answer.truncated, ms: answer.ms, limit};
      failure = null;
    } catch (e) {
      if (mine !== runToken || id !== sourceId) return;
      result = null;
      failure = explain(e);
    } finally {
      if (mine === runToken) { running = false; runButton.disabled = false; }
    }
    remember(sql);
    paintResults();
    state.emit("query:result"); // a query row in the Row panel belongs to the old result
  }

  // The server's own sentence is the text. 422 refused (rose), timeout (rose + hint), 400 syntax (neutral border).
  function explain(e) {
    const code = e.body?.error || "";
    const text = e.body?.reason || e.message;
    if (code === "refused" || e.status === 422) return {kind: "bad", title: "Refused", text};
    if (code === "timeout" || e.status === 504) return {kind: "bad", title: "Stopped", text, hint: HINT_STOPPED};
    if (code === "bad_request" && e.status === 400) {
      const big = /^(This result is too large|A value in this result is larger)/.test(text);
      return {kind: big ? "bad" : "", title: big ? "Too large" : "Syntax", text, neutral: !big};
    }
    const d = describeError(e);
    return {kind: d.kind, title: d.title, text: d.text};
  }

  function paintStatus() {
    if (running) return status.replaceChildren(el("span", {class: "muted"}, "Running…"));
    if (!result) return status.replaceChildren();
    const n = result.rows.length;
    const count = `${formatCount(n)} ${n === 1 ? "row" : "rows"}`;
    const more = result.truncated
      ? result.limit < MORE
        ? [" (", el("button", {class: "qlink", type: "button", title: `Run again with up to ${formatCount(MORE)} rows`, onclick: () => run(MORE)}, "more…"), ")"]
        : [" (the first ", formatCount(MORE), ")"]
      : [];
    status.replaceChildren("● ", count, ...more, ` · ${result.ms} ms`);
  }

  function paintResults() {
    paintStatus();
    csvButton.disabled = !result;
    if (failure) {
      const card = stateCard(failure.kind, failure.title, failure.text, failure.hint && el("p", {class: "qhint"}, failure.hint));
      if (failure.neutral) card.classList.add("neutral");
      return results.replaceChildren(card);
    }
    if (!result) return results.replaceChildren(el("p", {class: "pane-text empty"}, WELCOME));
    const head = el("tr", {}, ...result.columns.map((c) => el("th", {}, el("div", {class: "hcell"}, c))));
    const shown = result;
    const pick = (index) => { // a clicked result row: the Row panel shows all its values (query:select)
      shown.selected = index;
      for (const tr of tbody.children) tr.classList.toggle("sel", tr.dataset.index === String(index));
      state.emit("query:select", {columns: shown.columns, row: shown.rows[index], index});
    };
    const body = result.rows.map((row, index) => el("tr", {data: {index: String(index)}, class: index === result.selected ? "sel" : "",
      onclick: () => pick(index)}, ...row.map((v, i) => {
      const cell = renderCell(v, result.columns[i]);
      return el("td", {class: cell.cls}, ...cell.nodes);
    })));
    const tbody = el("tbody", {}, ...body);
    const table = el("table", {class: "g"}, el("thead", {}, head), tbody);
    results.replaceChildren(...(result.rows.length ? [table] : [table, el("p", {class: "pane-text empty"}, "No rows.")]));
  }

  const csvButton = el("button", {class: "btn", type: "button", disabled: true, onclick: () => {
    if (result) copyText(toCsv(result.columns, result.rows), "Copied CSV");
  }}, "Copy CSV");

  // ---- popovers in the bar (History ▾, Saved ▾): one at a time, Esc or a click outside closes

  let openPop = null; // {pop, button}
  function closePop() {
    if (!openPop) return;
    openPop.pop.remove();
    openPop.button.setAttribute("aria-expanded", "false");
    openPop = null;
  }

  function showPop(button, wrap, pop) {
    closePop();
    wrap.append(pop);
    button.setAttribute("aria-expanded", "true");
    openPop = {pop, button};
  }

  document.addEventListener("click", (e) => { if (openPop && !openPop.pop.parentElement.contains(e.target) && !e.target.closest?.(".undo")) closePop(); });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (openPop) { const b = openPop.button; closePop(); b.focus(); } else if (drawerOpen && !document.querySelector(".pop")) setDrawer(false);
  });

  const putBack = (sql) => { input.value = sql; onInput(); input.focus(); closePop(); };

  // ---- history

  function loadHistory() {
    try { history = cleanHistory(JSON.parse(read(histKey(sourceId)) || "[]")); } catch { history = []; }
  }

  function remember(sql) {
    history = pushHistory(history, sql, Date.now());
    write(histKey(sourceId), JSON.stringify(history));
  }

  const histButton = el("button", {class: "btn", type: "button", "aria-haspopup": "true", "aria-expanded": "false"}, "History ▾");
  const histWrap = el("span", {class: "qwrap"}, histButton);

  function fillHistory(pop) {
    pop.replaceChildren(history.length
      ? el("ul", {class: "rl"}, history.map((h) => el("li", {},
        el("button", {class: "rname qrow", type: "button", title: oneLine(h.sql, 400), onclick: () => putBack(h.sql)},
          el("span", {class: "meta"}, whenText(h.at)), el("span", {class: "qsql"}, oneLine(h.sql))),
        el("button", {class: "x", type: "button", "aria-label": "Remove from history", title: "Remove from history", onclick: (e) => {
          e.stopPropagation();
          history = history.filter((x) => x !== h);
          write(histKey(sourceId), JSON.stringify(history));
          fillHistory(pop);
        }}, "✕"))))
      : el("p", {class: "empty"}, "No runs yet. The last 20 queries of this database appear here."));
  }

  histButton.addEventListener("click", () => {
    if (openPop?.button === histButton) return closePop();
    const pop = el("div", {class: "pop qpop", role: "menu"});
    fillHistory(pop);
    showPop(histButton, histWrap, pop);
  });

  // ---- saved queries

  const savedButton = el("button", {class: "btn", type: "button", "aria-haspopup": "true", "aria-expanded": "false"}, "Saved ▾");
  const savedWrap = el("span", {class: "qwrap"}, savedButton);
  let undoBar = null;
  let undoTimer = null;

  const savedPath = (tail = "") => `/api/s/${sourceId}/queries${tail}`;
  const refuse = (e) => showNote(e.body?.reason || describeError(e).text, "bad");

  async function loadSaved() {
    const id = sourceId;
    try {
      const list = await api.get(savedPath());
      if (id === sourceId) saved = Array.isArray(list) ? list : [];
      return true;
    } catch (e) {
      if (id === sourceId) saved = [];
      return e;
    }
  }

  function clearUndo() {
    clearTimeout(undoTimer);
    undoBar?.remove();
    undoBar = null;
  }

  function showUndo(item) {
    clearUndo();
    const id = sourceId;
    undoBar = el("div", {class: "undo", role: "status"}, el("span", {}, `Deleted “${item.name}”`),
      el("button", {class: "btn", type: "button", onclick: async () => {
        clearUndo();
        try {
          await api.post(savedPath("/save"), {name: item.name, sql: item.sql, id: item.id});
        } catch (e) { return refuse(e); }
        if (id !== sourceId) return;
        await loadSaved();
        if (openPop?.button === savedButton) fillSaved(openPop.pop);
      }}, "Undo"));
    document.body.append(undoBar);
    undoTimer = setTimeout(clearUndo, UNDO_MS);
  }

  async function remove(item, pop) {
    try {
      await api.post(savedPath("/delete"), {id: item.id});
    } catch (e) { return refuse(e); }
    saved = saved.filter((s) => s.id !== item.id);
    fillSaved(pop);
    showUndo(item);
  }

  function savedRow(item, pop) {
    const open = el("button", {class: "rname qrow stack", type: "button", title: oneLine(item.sql, 400), onclick: () => putBack(item.sql)},
      el("span", {class: "n"}, item.name), el("span", {class: "meta"}, firstLine(item.sql)));
    const li = el("li", {}, open,
      el("button", {class: "x", type: "button", "aria-label": `Rename ${item.name}`, title: "Rename", onclick: (e) => { e.stopPropagation(); rename(); }}, "✎"),
      el("button", {class: "x", type: "button", "aria-label": `Delete ${item.name}`, title: "Delete", onclick: (e) => { e.stopPropagation(); remove(item, pop); }}, "✕"));

    function rename() {
      const field = el("input", {class: "in qname", type: "text", maxlength: "80", value: item.name, "aria-label": "New name", autocomplete: "off"});
      const done = async () => {
        const name = field.value.trim();
        if (!name || name === item.name) return fillSaved(pop);
        try {
          const made = await api.post(savedPath("/save"), {name, sql: item.sql, id: item.id});
          saved = saved.map((s) => (s.id === item.id ? made : s)).sort((a, b) => b.updated - a.updated);
        } catch (e) { refuse(e); }
        fillSaved(pop);
      };
      field.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Enter") { e.preventDefault(); done(); } else if (e.key === "Escape") { e.preventDefault(); fillSaved(pop); }
      });
      li.replaceChildren(field);
      field.focus();
      field.select();
    }
    return li;
  }

  function fillSaved(pop) {
    pop.replaceChildren(saved.length
      ? el("ul", {class: "rl"}, saved.map((s) => savedRow(s, pop)))
      : el("p", {class: "empty"}, "Nothing saved yet. Name a query with Save and it waits here."));
  }

  savedButton.addEventListener("click", async () => {
    if (openPop?.button === savedButton) return closePop();
    const pop = el("div", {class: "pop qpop", role: "menu"}, el("p", {class: "empty"}, "Loading…"));
    showPop(savedButton, savedWrap, pop);
    const answer = await loadSaved();
    if (openPop?.pop !== pop) return;
    if (answer !== true) return pop.replaceChildren(el("p", {class: "empty"}, answer.body?.reason || "The saved queries cannot be read."));
    fillSaved(pop);
  });

  // Save: a name field next to the button; Enter saves, Esc cancels.
  const saveButton = el("button", {class: "btn", type: "button", "aria-expanded": "false", onclick: () => toggleSave()}, "Save");
  const saveWrap = el("span", {class: "qsave"}, saveButton);
  let nameField = null;

  function toggleSave(on = !nameField) {
    nameField?.remove();
    nameField = null;
    saveButton.setAttribute("aria-expanded", String(on));
    if (!on) return;
    if (!input.value.trim()) { saveButton.setAttribute("aria-expanded", "false"); return showNote("Write a query first", "bad"); }
    const field = el("input", {class: "in qname", type: "text", maxlength: "80", placeholder: "Name this query", "aria-label": "Name of the saved query", autocomplete: "off"});
    field.addEventListener("keydown", async (e) => {
      e.stopPropagation();
      if (e.key === "Escape") { e.preventDefault(); toggleSave(false); input.focus(); }
      if (e.key !== "Enter") return;
      e.preventDefault();
      const name = field.value.trim();
      if (!name) return;
      try {
        const made = await api.post(savedPath("/save"), {name, sql: input.value});
        saved = [made, ...saved.filter((s) => s.id !== made.id)];
        toggleSave(false);
        showNote(`Saved “${made.name}”`);
      } catch (err) { refuse(err); }
    });
    nameField = field;
    saveWrap.append(field);
    field.focus();
  }

  // ---- the box

  const bar = el("div", {class: "qbar"}, runButton, status, el("span", {class: "sp"}), saveWrap, savedWrap, histWrap, csvButton);
  const root = el("div", {class: "qbox"}, editor, bar, results);

  function load(id) {
    runToken++;
    running = false;
    runButton.disabled = false;
    sourceId = id;
    result = null;
    failure = null;
    saved = [];
    closePop();
    closeSug();
    clearUndo();
    toggleSave(false);
    input.value = id ? read(lastKey(id)) || "" : "";
    loadHistory();
    paint();
    paintResults();
    setDrawer(false);
    syncButton();
  }

  // ---- placements

  const drawer = el("div", {class: "qdrawer", inert: true, "aria-label": "Query box"});
  stage.append(drawer);
  const toggle = el("button", {class: "btn", type: "button", "aria-expanded": "false", onclick: () => setDrawer(!drawerOpen)}, "Query ▴");
  drawerHost.append(toggle);

  function syncButton() {
    toggle.hidden = !(queryMode() === "drawer" && cur.source);
    toggle.textContent = drawerOpen ? "Query ▾" : "Query ▴";
    toggle.setAttribute("aria-expanded", String(drawerOpen));
  }

  function setDrawer(open) {
    open = open && queryMode() === "drawer" && !!cur.source;
    if (!open) closeSug();
    if (open === drawerOpen) return syncButton();
    drawerOpen = open;
    if (open && root.parentElement !== drawer) drawer.append(root);
    drawer.classList.toggle("open", open);
    drawer.inert = !open;
    syncButton();
    if (open) input.focus();
  }

  registerTab("query", {
    label: "Query",
    visible: () => queryMode() === "tab",
    mount(host) { tabHost = host; host.append(root); },
    unmount() { closeSug(); if (tabHost && root.parentElement === tabHost) root.remove(); tabHost = null; },
  });

  state.on("view:change", (e) => {
    if (e.querybox === undefined) return;
    closePop();
    closeSug();
    if (e.querybox === "drawer") drawer.append(root); // from the tab: the tab's unmount leaves a root that is not its own alone
    drawerOpen = false;
    drawer.classList.remove("open");
    drawer.inert = true;
    syncButton();
  });
  state.on("source:open", ({source}) => { load(source?.id ?? null); loadTables(source); });

  // ---- Alt+click on a table in the list or the diagram: its name goes in at the caret

  // names: table name parts or a column name. True when it was inserted; false when the editor is not on screen.
  state.queryBox = {
    insert(...names) {
      if (!root.isConnected || root.closest("[inert]") || root.offsetParent === null) return false;
      const before = input.value.slice(0, input.selectionStart).slice(-1); // a space first, unless one is there or a name cannot touch it
      insertText(`${before && !/[\s(.,]/.test(before) ? " " : ""}${nameText(...names)}`);
      return true;
    },
  };

  if (!root.parentElement && queryMode() === "drawer") drawer.append(root);
  load(cur.source?.id ?? null);
  loadTables(cur.source);
}
